import unittest
from cost_model_mix.core.algebra import Work, Loop, Flow, Schedule, kernel_cost, phases
from cost_model_mix.selection import select
from cost_model_mix.execution import fast_prediction
from cost_model_mix.core.source import check_control
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.scoring import Unscorable
from cost_model_mix.core.hardware import CacheReuse
from types import SimpleNamespace


def request(n=3):
    return {'id': 'test', 'candidates': [dict(id=str(i), layout_identity=str(i), layers={}) for i in range(n)]}


def good(value):
    return {'status': 'scored', 'score': value, 'comparability_key': 'same'}


class SelectionContract(unittest.TestCase):
    def choose(self, source, native):
        seen = []
        def score(candidate, layer):
            seen.append((layer, candidate['id']))
            return (source if layer == 'ttgir' else native).get(candidate['id'], {'status': 'unscorable', 'score': None})
        result = select(request(), score)
        self.assertEqual(len(seen), len(set(seen)))
        return result

    def test_unique_and_no_unknown_stays_in_source(self):
        result = self.choose({str(i): good(i) for i in range(3)}, {})
        self.assertEqual(result['selected_candidate'], '0')
        self.assertEqual(result['calls']['isa'], 0)

    def test_uncertified_ownership_alternative_refines_complete_pool(self):
        source = {str(i): dict(good(i), refinement_key='same') for i in range(3)}
        source['1']['native_refinement_required'] = True  # not the TTGIR minimum
        result = self.choose(source, {'0': good(9), '1': good(2), '2': good(1)})
        self.assertEqual(result['selected_candidate'], '2')
        self.assertEqual(result['promotions'][0]['reason'], 'ownership_sensitive_lowering')
        self.assertEqual(result['calls']['isa'], 3)

    def test_exact_ties_and_partial_native_failure(self):
        result = self.choose({'0': good(1), '1': good(1), '2': good(2)}, {'1': good(8)})
        self.assertEqual(result['selected_candidate'], '1')
        self.assertEqual(result['selection_layer'], 'isa')
        self.assertEqual(result['calls']['isa'], 2)
        self.assertIn('0', result['unjudged_layouts'])

    def test_no_native_result_does_not_restore_source(self):
        result = self.choose({'0': good(1), '1': good(1), '2': good(2)}, {})
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(result['calls']['isa'], 2)

    def test_layer_choices_use_stable_layout_identity_before_refinement(self):
        req = request()
        req['candidates'][0]['layout_identity'] = 'last'
        req['candidates'][1]['layout_identity'] = 'first'
        def score(candidate, layer):
            return good(([1, 1, 2] if layer == 'ttgir' else [1, 2, 3])[int(candidate['id'])])
        both = select(req, score)
        source = select(req, score, mode='ttgir-only')
        self.assertEqual(both['layer_choices'], {'ttgir': '1', 'isa': '0'})
        self.assertEqual(source['selected_candidate'], both['layer_choices']['ttgir'])
        self.assertEqual(fast_prediction(both)['layer_choices'], both['layer_choices'])

    def test_near_scores_are_not_ties(self):
        result = self.choose({'0': good(1), '1': good(1 + 1e-12), '2': good(2)}, {})
        self.assertEqual(result['calls']['isa'], 0)

    def test_late_runtime_control_discards_earlier_result(self):
        result = self.choose({'0': good(1), '1': {'status': 'unscorable', 'failure_scope': 'operator', 'reason_code': 'runtime_data_dependent_control'}}, {})
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(result['calls']['isa'], 0)
        self.assertEqual(len(result['unjudged_layouts']), 3)

    def test_candidate_control_does_not_stop_other_candidates(self):
        result = self.choose({'0': good(1), '1': {'status': 'unscorable', 'failure_scope': 'stage',
                              'reason_code': 'runtime_data_dependent_control'}, '2': good(3)}, {'0': good(2)})
        self.assertEqual(result['selected_candidate'], '0')
        self.assertNotIn('operator_stop', result)

    def test_fast_preserves_every_score_and_failure(self):
        full = self.choose({'0': good(1), '1': good(1), '2': good(2)}, {'1': good(8)})
        fast = fast_prediction(full)
        for layer, rows in full['candidate_scores'].items():
            self.assertEqual(set(rows), set(fast['candidate_scores'][layer]))
            for cid, row in rows.items():
                self.assertEqual(row.get('score'), fast['candidate_scores'][layer][cid].get('score'))


class AlgebraContract(unittest.TestCase):
    def test_ctas_have_distinct_port_windows_with_equal_work_and_tail(self):
        from cost_model_mix.core.calendar import replay

        def chain(pieces):
            return [Work(time, {port: time}, inputs=(i,), outputs=(i + 1,))
                    for i, (port, time) in enumerate(pieces)]

        sequential = chain([('M', 4), ('C', 4)])
        pipelined = chain([('M', 2), ('C', 2)] * 2)
        self.assertEqual(phases(sequential), phases(pipelined))
        self.assertEqual(replay([(sequential, 1.)], 2, 2)[0], 12.)
        self.assertEqual(replay([(pipelined, 1.)], 2, 2)[0], 10.)

    def test_mandatory_flow_cuts_do_not_sum_exclusive_arms(self):
        from cost_model_mix.core.calendar import expose_mandatory_blocks, replay
        before = Work(2., {'M': 2.}, outputs=('x',))
        a = Work(3., {'C': 3.}, inputs=('x',), outputs=('y',))
        b = Work(5., {'C': 5.}, inputs=('x',), outputs=('y',))
        after = Work(2., {'M': 2.}, inputs=('y',))
        flow = Flow(((0, [before], ()), (1, [a], (0,)), (2, [b], (0,)), (3, [after], (1, 2))))
        nodes = expose_mandatory_blocks(flow)
        self.assertEqual(nodes, [before, Flow(((1, [a], ()), (2, [b], ()))), after])
        self.assertEqual(Schedule().run([flow]).finish, Schedule().run(nodes).finish)
        cost, facts = replay([([flow], 1.)], 2, 2)
        self.assertEqual(cost, 14.)
        self.assertEqual(facts['opaque_control_scopes'], 1)

    def test_cache_hit_requires_completed_equal_addresses_and_capacity(self):
        reuse = CacheReuse(SimpleNamespace(cache_knees={'platform_ends': [64, 1024]}))
        reuse.touch('x', 128)
        self.assertEqual(reuse.scene('x'), 'HBM')
        reuse.complete()
        self.assertEqual(reuse.scene('x'), 'L2')
        self.assertEqual(reuse.scene('different-address'), 'HBM')
        reuse.touch('y', 1024)
        self.assertEqual(reuse.scene('x'), 'HBM')
        reuse.complete()
        reuse.touch(None, 0, writes=True)
        self.assertEqual(reuse.scene('y'), 'HBM')

    def test_dependencies_and_independent_overlap(self):
        load = Work(100., {'memory': 5.}, outputs=('x',))
        independent = Work(10., {'alu': 10.}, outputs=('y',))
        dependent = Work(10., {'alu': 10.}, inputs=('x',), outputs=('z',))
        state = Schedule().run([load, independent, dependent])
        self.assertEqual(max(state.finish.values()), 110.)

    def test_loop_transfer_matches_sequential_execution(self):
        body = [Work(11., {'mem': 2.}, outputs=('load',)),
                Work(3., {'alu': 1.}, inputs=('carry', 'load'), outputs=('out',))]
        for count in (0, 1, 2, 17, 257):
            fast = Schedule().run([Loop(body, count, (('carry', 'initial', 'out', 'result'),))])
            slow = Schedule()
            for _ in range(count):
                slow.values['carry'] = slow.values.get('out', {0: 0.})
                slow.run(body)
            self.assertEqual(max(fast.finish.values()), max(slow.finish.values()), count)

    def test_backing_channel_does_not_stop_frontend_or_hide_completion(self):
        load = {'VMEM': 1., 'MEMORY_HBM': 10.}
        nodes = [Work(20., issue=load, outputs=('x',), in_order=True, request='vmem'),
                 Work(20., issue=load, outputs=('y',), in_order=True, request='vmem'),
                 Work(1., issue={'VALU': 1.}, outputs=('independent',), in_order=True),
                 Work(0., in_order=True, gate=True, waits=(('vmem', 0),)),
                 Work(2., inputs=('x', 'y'), outputs=('done',), in_order=True)]
        state = Schedule().run(nodes)
        self.assertEqual(state.values['independent'], {0: 2.})
        self.assertEqual(state.values['y'], {0: 30.})
        self.assertEqual(state.values['done'], {0: 32.})

    def test_memory_service_total_does_not_become_one_packet_dependency_tail(self):
        # A multi-wave memory instruction occupies the shared backing channel
        # for its aggregate service, but a consumer waits for the slowest
        # packet of that instruction.  The two quantities are different.
        load = Work(1., {'MEMORY_HBM': 20.},
                    issue={'MEMORY_HBM': 10.}, completion={'MEMORY_HBM': 10.},
                    outputs=('x',), in_order=True, request='vmem')
        use = Work(1., {'VALU': 1.}, inputs=('x',), outputs=('y',), in_order=True)
        state = Schedule().run([load, use])
        self.assertEqual(state.values['y'], {0: 11.})
        self.assertEqual(state.ports['MEMORY_HBM'], {0: 10.})

    def test_large_loop_has_closed_cost(self):
        body = [Work(7., {'alu': 2.}, inputs=('carry',), outputs=('out',))]
        state = Schedule().run([Loop(body, 10**9, (('carry', 'initial', 'out', 'result'),))])
        self.assertEqual(max(state.finish.values()), 7e9)

    def test_memory_order_and_barrier(self):
        nodes = [Work(40., {'mem': 2.}, writes=True, memory='shared'),
                 Work(5., {'mem': 1.}, reads=True, memory='shared', outputs=('x',)),
                 Work(3., {}, barrier=True), Work(7., {'alu': 1.})]
        self.assertEqual(max(Schedule().run(nodes).finish.values()), 55.)

    def test_mandatory_reconvergence_can_expose_one_synchronization_phase(self):
        from cost_model_mix.core.machine import linear_fragments
        rows = ((0, [Work(1., gate=True)], ()),
                (1, [Work(3., gate=True, outputs=('reg',))], (0,)),
                (2, [Work(8., gate=True, outputs=('reg',))], (0,)),
                (3, [Work(2., source='sync', gate=True)], (1, 2)),
                (4, [Work(4., inputs=('reg',))], (3,)))
        sections = linear_fragments(rows, {3})
        modeled = Schedule().run(sections)
        explicit = Schedule().run([Flow(rows)])
        self.assertEqual(modeled.finish, explicit.finish)
        self.assertEqual([p['tail'] for p in phases(sections, split_after=lambda w: w.source == 'sync')],
                         [11., 4.])

    def test_native_phase_cut_preserves_unwaited_vmem(self):
        nodes = [Work(100., outputs=('data',), request='vmem', in_order=True),
                 Work(5., source='barrier', waits=(('lgkm', 0),), in_order=True, gate=True),
                 Work(20., in_order=True),
                 Work(2., inputs=('data',), in_order=True)]
        rows = phases(nodes, split_after=lambda work: work.source == 'barrier')
        self.assertEqual([row['tail'] for row in rows], [5., 97.])
        self.assertEqual(sum(row['tail'] for row in rows), max(Schedule().run(nodes).finish.values()))

    def test_finite_pipeline_matches_explicit_rounds(self):
        rows = [{'tail': 37., 'services': {'mem': 4.}}, {'tail': 8., 'services': {'alu': 6.}}]
        for resident in (1, 2, 8):
            for blocks in (1, 3, 17, 257):
                slots = [0.] * min(resident, blocks)
                ports = {}
                remaining = blocks
                while remaining:
                    count = min(len(slots), remaining)
                    for row in rows:
                        for slot in range(count):
                            start = max([slots[slot]] + [ports.get(key, 0.) for key in row['services']])
                            for key, value in row['services'].items():
                                ports[key] = start + value
                            slots[slot] = start + max(row['tail'], max(row['services'].values()))
                    remaining -= count
                self.assertEqual(kernel_cost(rows, blocks, resident), max(slots))

    def test_residency_hides_latency_without_a_penalty_weight(self):
        rows = [{'tail': 100., 'services': {'memory': 2.}}]
        self.assertLess(kernel_cost(rows, 100, 8), kernel_cost(rows, 100, 1))


class ControlContract(unittest.TestCase):
    def program(self, body):
        return Reader('module attributes {"ttg.num-warps" = 4 : i32} {\n'
                      'tt.func public @kernel(%ptr: !tt.ptr<i32>) {\n' + body + '\ntt.return\n}\n}').read()

    def test_finite_runtime_branch_is_not_an_operator_stop(self):
        program = self.program('%x = tt.load %ptr : !tt.ptr<i32>\n%c = arith.constant 0 : i32\n'
                               '%pred = arith.cmpi sgt, %x, %c : i32\nscf.if %pred {\n}\n')
        check_control(program, {}, (1, 1, 1))

    def test_unbounded_runtime_iteration_still_requires_a_proof(self):
        program = self.program('%x = tt.load %ptr : !tt.ptr<i32>\n%c = arith.constant 0 : i32\n'
                               '%one = arith.constant 1 : i32\nscf.for %i = %c to %x step %one : i32 {\nscf.yield\n}\n')
        with self.assertRaises(Unscorable) as raised:
            check_control(program, {}, (1, 1, 1))
        self.assertEqual(raised.exception.code, 'runtime_data_dependent_control')

    def test_runtime_address_is_not_a_control_stop(self):
        program = self.program('%x = tt.load %ptr : !tt.ptr<i32>\n%q = tt.addptr %ptr, %x : !tt.ptr<i32>, i32\n'
                               '%y = tt.load %q : !tt.ptr<i32>')
        check_control(program, {}, (1, 1, 1))
