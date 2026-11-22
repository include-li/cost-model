"""The source fence is the compiler's LDS queue wait, not an all-device drain."""
import unittest

from cost_model_mix.core.algebra import Flow, Loop, Schedule, Work, walk
from cost_model_mix.core.memory import Region
from cost_model_mix.core.source_membar import local_barriers, only_transient_lds
from cost_model_mix.models.ttgir.ttgir_ir import Reader


def access(buffer, store, line):
    return Work(4., reads=not store, writes=store, source=line,
                shared_allocations=(buffer,), request='lgkm')


class SourceLocalMembar(unittest.TestCase):
    def test_header_merges_backedge_and_inserted_sites_are_static(self):
        loop = Loop([access('shared:42', False, 2), access('shared:42', True, 3)], 4)
        nodes, sites = local_barriers([loop], 19.)
        self.assertEqual({s['line'] for s in sites}, {2, 3})
        self.assertEqual([w.barrier for w in nodes[0].body], [True, False, True, False])
        self.assertTrue(all(w.waits == (('lgkm', 0),) for w in walk(nodes) if w.barrier))
        single, s = local_barriers([Loop(loop.body, 1)], 19.)
        self.assertEqual([x['line'] for x in s], [3])
        self.assertEqual(len(single[0].body), 3)

    def test_disjoint_roots_do_not_imply_allocator_reuse(self):
        nodes = [access('shared:1', True, 1), access('shared:2', False, 2)]
        self.assertEqual(local_barriers(nodes, 19.), (nodes, ()))
        nodes.insert(1, Work(17., barrier=True, source=7))
        nodes.append(access('shared:1', False, 8))
        self.assertEqual(local_barriers(nodes, 19.), (nodes, ()))

    def test_path_join_preserves_pending_effects(self):
        flow = Flow((('l', [access('shared:1', True, 1)], ()),
                     ('r', [access('shared:2', True, 2)], ()),
                     ('join', [access('shared:1', False, 3)], ('l', 'r'))))
        graph, sites = local_barriers([flow], 17.)
        self.assertEqual([site['line'] for site in sites], [3])
        self.assertTrue(graph[0].blocks[2][1][0].barrier)

    def test_scratch_reuse_publishes_between_conversions_and_across_backedge(self):
        first = Work(1., scratch_begin=True, source=7)
        last = Work(4., {'LDS_MEMORY': 2.}, request='lgkm', scratch_end=True, source=7)
        other = Work(1., scratch_begin=True, source=12)
        graph, sites = local_barriers([first, last, other], 19.)
        self.assertEqual([w.source for w in graph if w.barrier], [12])
        self.assertEqual(sites[0]['kind'], 'transient_scratch_reuse')
        graph, sites = local_barriers([Loop([first, last], 3)], 19.)
        self.assertEqual([w.source for w in graph[0].body if w.barrier], [7])
        self.assertEqual(len(sites), 1)

    def test_explicit_lds_pointer_excludes_the_scratch_at_zero_proof(self):
        def program(declaration):
            return Reader('module {\n tt.func public @k(' + declaration + ') {\n tt.return\n }\n}').read()
        self.assertTrue(only_transient_lds(program('%p: !tt.ptr<i32>')))
        self.assertFalse(only_transient_lds(program('%p: !tt.ptr<i32, 3>')))

    def test_lds_publication_reclaims_only_shared_alias_history(self):
        a = Region('shared:a')
        b = Region('global:b')
        nodes = [Work(30., {'LDS_MEMORY': 2.}, memory=a, reads=True),
                 Work(100., {'MEMORY_HBM': 1.}, memory=b, reads=True),
                 Work(3., barrier=True, barrier_scope='lds_publication', waits=(('lgkm', 0),)),
                 Work(4., outputs=('after',))]
        state = Schedule().run(nodes)
        self.assertEqual(max(state.values['after'].values()), 37.)
        self.assertEqual(max(state.finish.values()), 100.)
        self.assertEqual(set(state.reads), {b})

    def test_waits_for_lds_not_for_valu_writeback_or_vm_response(self):
        nodes = [Work(90., {'VALU': 2.}), Work(40., {'LGKM': 1.}, request='lgkm'),
                 Work(200., {'VMEM': 2.}, request='vmem'),
                 Work(4., barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication', gate=True),
                 Work(0., outputs=('after',))]
        s = Schedule().run(nodes)
        self.assertEqual(max(s.values['after'].values()), 44.)
        self.assertEqual(max(s.finish.values()), 200.)
