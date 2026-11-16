import copy
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cost_model_mix.models.native.calibration import Price
from cost_model_mix.models.native.cfg import build_cfg, schedule_paths
from cost_model_mix.models.native.extract import Kernel, parse_assembly
from cost_model_mix.models.native.model import Context, Region
from cost_model_mix.native_recurrence import prove_native_recurrences
from cost_model_mix.native_ranking import (forward_paths, schedule_path, path_sensitive_latency,
                                         native_regions, instruction_services, RefinementLimit)
from cost_model_mix.scoring import score_plan
from cost_model_mix.scoring import Unscorable
from cost_model_mix.iterations import IterationResolution


def kernel(assembly):
    instructions, blocks, _ = parse_assembly(assembly, [])
    return Kernel({}, {}, {}, [], [], instructions, blocks, {'amdgcn': 'synthetic'}, {}, [])


def evidence(k, unknown=None):
    prices = {i.index: Price(100. if i.kind.startswith('vmem') else 1., 1.,
                           'VMEM' if i.kind.startswith('vmem') else 'SALU', 'unit') for i in k.instructions}
    lookups = [dict(opcode=i.opcode, count_per_wave=i.loop_weight,
                    issued_waves=1, active_waves=1, price=prices[i.index].as_dict()) for i in k.instructions]
    return Region('unit', {}, {'SALU': len(k.instructions)}, 1., 0., unknown or {}, lookups, [], [],
                  active_service_demand={'SALU': len(k.instructions)}), prices


class NativePathTests(unittest.TestCase):
    def test_deep_diamonds_use_dominance_without_enumerating_exponential_paths(self):
        lines=['.LBB0_0:']
        for index in range(16):
            start=3*index
            lines.extend([f' s_cbranch_scc1 .LBB0_{start+2}',f'.LBB0_{start+1}:',
                          ' s_nop 0',f' s_branch .LBB0_{start+3}',f'.LBB0_{start+2}:',
                          ' s_nop 0',f'.LBB0_{start+3}:'])
        lines.append(' s_endpgm')
        k=kernel('\n'.join(lines));cfg=build_cfg(k.instructions);r,_=evidence(k)
        value,trace=path_sensitive_latency(k,cfg,[r])
        self.assertEqual(trace['forward_paths'],1<<16)
        self.assertGreater(trace['dominance_joins'],0)
        self.assertLess(trace['issued_instruction_events'],1000)
        self.assertGreater(value,0)

    def test_sequential_no_branch_matches_original_scheduler(self):
        k = kernel('v_add_f32 v0, v1, v2\nv_mul_f32 v3, v0, v0\ns_endpgm\n')
        cfg = build_cfg(k.instructions)
        _, prices = evidence(k)
        result, trace = schedule_path(cfg, forward_paths(cfg)[0], prices)
        self.assertEqual(result, schedule_paths(cfg, prices)[0])
        self.assertEqual(trace['issued_instruction_events'], 3)

    def test_forward_diamond_does_not_sum_alternative_counter_queues(self):
        k = kernel('''.LBB0_0:
 s_cbranch_scc1 .LBB0_2
.LBB0_1:
 global_load_dword v0, v[2:3], off
 s_branch .LBB0_3
.LBB0_2:
 global_load_dword v4, v[6:7], off
.LBB0_3:
 s_waitcnt vmcnt(1)
 s_endpgm
''')
        cfg = build_cfg(k.instructions)
        region, prices = evidence(k)
        paths = forward_paths(cfg)
        self.assertEqual(len(paths), 2)
        for path in paths:
            _, trace = schedule_path(cfg, path, prices)
            self.assertEqual(trace['first_counter_waits'][0]['outstanding'], 1)
            self.assertEqual(trace['first_counter_waits'][0]['drained'], 0)
        latency, trace = path_sensitive_latency(k, cfg, [region])
        self.assertEqual(latency, max(schedule_path(cfg, path, prices)[0] for path in paths))
        self.assertEqual(trace['forward_paths'], 2)

    def test_reissued_requests_keep_distinct_identity_at_loop_exit(self):
        k = kernel('''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 global_load_dword v0, v[2:3], off
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 4
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 s_waitcnt vmcnt(1)
 s_endpgm
''')
        k, _ = prove_native_recurrences(k, build_cfg(k.instructions))
        cfg = build_cfg(k.instructions)
        _, prices = evidence(k)
        _, trace = schedule_path(cfg, forward_paths(cfg)[0], prices)
        self.assertEqual(trace['maximum_outstanding_requests']['vmem'], 4)
        wait = trace['first_counter_waits'][0]
        self.assertEqual((wait['outstanding'], wait['drained']), (4, 3))
        self.assertEqual(trace['issued_instruction_events'], 20)

    def test_each_loop_wait_drains_previous_iteration_state(self):
        k = kernel('''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 global_load_dword v0, v[2:3], off
 s_waitcnt vmcnt(0)
 v_add_f32 v5, v0, v5
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 3
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 s_endpgm
''')
        k, _ = prove_native_recurrences(k, build_cfg(k.instructions))
        cfg = build_cfg(k.instructions)
        _, prices = evidence(k)
        value, trace = schedule_path(cfg, forward_paths(cfg)[0], prices)
        self.assertGreaterEqual(value, 300)
        self.assertEqual([x['drained'] for x in trace['first_counter_waits']], [1, 1, 1])

    def test_enumeration_limit_does_not_return_truncated_paths(self):
        k = kernel('''.LBB0_0:
 s_cbranch_scc1 .LBB0_2
.LBB0_1:
 s_branch .LBB0_3
.LBB0_2:
 s_nop 0
.LBB0_3:
 s_endpgm
''')
        with self.assertRaises(RefinementLimit):
            forward_paths(build_cfg(k.instructions), limit=1)

    def _mixed_family_levels(self, levels):
        # Arms from different request families (vmem vs lgkm) keep distinct
        # pending-queue shapes, so monotone dominance never merges the two
        # alternatives: retained states double with every level, exactly the
        # mask-expanded branch-chain shape of the layout_002 blow-up.
        lines=['.LBB0_0:']
        for index in range(levels):
            start=3*index
            lines.extend([f' s_cbranch_scc1 .LBB0_{start+2}',f'.LBB0_{start+1}:',
                          ' global_load_dword v0, v[2:3], off',f' s_branch .LBB0_{start+3}',f'.LBB0_{start+2}:',
                          ' ds_read_b32 v1, v2',f' s_branch .LBB0_{start+3}',f'.LBB0_{start+3}:'])
        lines.append(' s_waitcnt vmcnt(0)')
        lines.append(' s_waitcnt lgkmcnt(0)')
        lines.append(' s_endpgm')
        return kernel('\n'.join(lines))

    def test_undominated_state_growth_hits_the_precision_budget_not_a_hang(self):
        k=self._mixed_family_levels(16);cfg=build_cfg(k.instructions);r,_=evidence(k)
        with self.assertRaises(RefinementLimit):
            path_sensitive_latency(k,cfg,[r])

    def test_retained_state_budget_raises_instead_of_truncating(self):
        from cost_model_mix.models.native.scheduling import run, StateBudget, MAX_RETAINED_STATES
        k=self._mixed_family_levels(3);cfg=build_cfg(k.instructions);r,prices=evidence(k)
        with patch('cost_model_mix.models.native.scheduling.MAX_RETAINED_STATES', 2):
            # The third undominated alternative must fail the whole refinement;
            # silently keeping only some states would rank a truncated model.
            with self.assertRaises(StateBudget):
                run(cfg,prices,event_budget=10**7)
        states,trace=run(cfg,prices,event_budget=10**7)
        self.assertGreater(trace['forward_paths'],2)

    def test_state_comparisons_count_against_the_issue_event_budget(self):
        from cost_model_mix.models.native.scheduling import run, StateBudget
        k=self._mixed_family_levels(2);cfg=build_cfg(k.instructions);r,prices=evidence(k)
        states,trace=run(cfg,prices,event_budget=10**7)
        used=trace['issued_instruction_events']
        self.assertGreater(trace['state_comparison_reserves'],0)
        # A budget that only covers issued instructions must fail once the
        # dominance-test work of the same schedule is charged to it.
        with self.assertRaises(StateBudget):
            run(cfg,prices,event_budget=used)

    def test_issue_budget_is_an_optional_precision_limit(self):
        k = kernel('v_add_f32 v0,v1,v2\ns_endpgm\n')
        cfg = build_cfg(k.instructions)
        _, prices = evidence(k)
        with self.assertRaises(RefinementLimit):
            schedule_path(cfg, forward_paths(cfg)[0], prices, event_budget=1)

    def test_inactive_vector_issues_no_request(self):
        k = kernel('global_load_dword v0,v[2:3],off\ns_waitcnt vmcnt(0)\ns_endpgm\n')
        cfg = build_cfg(k.instructions)
        _, prices = evidence(k)
        _, trace = schedule_path(cfg, forward_paths(cfg)[0], prices, issued={0: 0})
        self.assertEqual(trace['maximum_outstanding_requests']['vmem'], 0)

    def test_refinement_falls_back_to_original_without_changing_prices(self):
        k = kernel('v_add_f32 v0,v1,v2\ns_endpgm\n')
        r, _ = evidence(k)
        model = SimpleNamespace(_regions=lambda *a: [r])
        with patch('cost_model_mix.native_ranking.path_sensitive_latency', side_effect=RefinementLimit('unit budget')):
            _, regions, trace = native_regions(model, k, {}, Context(1, 1, 1, 1, 1, []))
        self.assertIs(regions[0], r)
        self.assertEqual(trace['scheduling']['refinement_status'], 'conservative_control_bound')
        self.assertFalse(trace['prices_changed'])

    def test_whole_path_stream_cost_does_not_mix_latency_and_service_alternatives(self):
        k = kernel(""".LBB0_0:
 s_cbranch_scc1 .LBB0_2
.LBB0_1:
 s_branch .LBB0_3
.LBB0_2:
 s_nop 0
.LBB0_3:
 s_endpgm
""")
        cfg = build_cfg(k.instructions)
        r, _ = evidence(k)
        services = {i.index: ({}, {}) for i in k.instructions}
        a = cfg.blocks[1].instructions[0].index
        b = cfg.blocks[2].instructions[0].index
        services[a] = ({'VALU': 1.}, {'VALU': 1.})
        services[b] = ({'VALU': 100.}, {'VALU': 100.})
        latency,trace=path_sensitive_latency(k,cfg,[r],services,stream_length=2)
        self.assertEqual(trace['path_resource_service'],{'VALU':100.})
        self.assertEqual(trace['worst_path_stream_score'],200.)
        self.assertLess(latency,100.)


    def test_original_topology_frontend_and_service_capacities_are_retained(self):
        k = kernel('global_load_dword v0,v[2:3],off\ns_endpgm\n')
        r, prices = evidence(k)
        p = Price(100., 1., 'VMEM', 'unit', service_interval=5., service_resource='L2')
        r.lookups[0].update(price=p.as_dict(), issued_waves=2., contributing_resource_capacity=2.)
        r.lookups[1].update(contributing_resource_capacity=1.)
        geometry = {'kind': 'vmem_load', 'width': k.instructions[0].width,
                    'waves': [{'active_lanes': 64, 'lines': 2}], 'issued_waves': 2.}
        model = SimpleNamespace(memory_geometry=lambda *a: [geometry],
                                cache_scene=lambda *a: ('L2', {}),
                                cal=SimpleNamespace(topology=lambda *a, **kw: {'factor': 2.}),
                                _active_service_capacity=lambda *a: 4.)
        profiles = instruction_services(model, k, {}, Context(2, 1, 1, 2, 1, []), [r])
        raw, service = profiles[0]
        self.assertEqual(raw, {'L2': 20., 'VMEM': 4.})
        self.assertEqual(service, {'L2': 10., 'VMEM': 1.})

    def test_proved_counts_rebuild_cfg_before_precision_schedule(self):
        k = kernel(""".LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 v_add_f32 v0,v0,v1
 s_add_i32 s0,s0,1
 s_cmp_lt_i32 s0,4
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 s_endpgm
""")
        def regions(k, *a):
            r, _ = evidence(k)
            for row in r.lookups:
                row['contributing_resource_capacity'] = 1.
            return [r]
        model = SimpleNamespace(_regions=regions, memory_geometry=lambda *a: [])
        _, _, trace = native_regions(model, k, {}, Context(1, 1, 1, 1, 1, []))
        self.assertEqual(trace['recurrence_proofs'][0]['repetitions'], 4)
        witness = trace['scheduling']['worst_path_witness']
        self.assertEqual(witness['issued_instruction_events'], 19)


class RankingSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.k = kernel('''.LBB0_0:
 s_branch .LBB0_1
.LBB0_1:
 v_add_f32 v0,v0,v1
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 s_endpgm
''')
        for inst in self.k.instructions:inst.source_location=('synthetic.py',7,0)
        self.context = Context(1, 1, 2, 1, 2, [])
        self.r, _ = evidence(self.k)
        self.model = SimpleNamespace(context=lambda *a: self.context, _regions=lambda *a: [self.r],
                                     _region_service=lambda r,c: r.active_service_demand,
                                     analysis_policy={'allow_unknown_iteration_fallback':True},
                                     iteration_resolution=IterationResolution(permitted_sources={('synthetic.py',7)}))
        self.spec = {'kernels': [{'amdgcn': 'synthetic'}]}

    def score(self):
        with patch('cost_model_mix.scoring.extract_kernel', return_value=self.k):
            return score_plan(self.model, self.spec, {}, 'isa')

    def test_q18_unknown_loop_is_disclosed_relative_ranking_not_full_cost(self):
        result = self.score()
        self.assertEqual(result['score_kind'], 'native relative ranking score')
        self.assertTrue(result['not_a_complete_elapsed_time_prediction'])
        self.assertIsNone(result['empirical_weights'])
        trace = result['stages'][0]['native_ranking']
        self.assertEqual(trace['approximations'][0]['kind'], 'original_native_recurrence')
        self.assertEqual({i.loop_weight for i in self.k.instructions}, {1.})

    def test_unknown_native_loop_without_dual_proof_is_not_estimated(self):
        self.model.iteration_resolution=None
        with self.assertRaises(Unscorable) as error:self.score()
        self.assertEqual(error.exception.code,'unproved_native_iteration_count')


    def test_missing_price_never_becomes_a_valid_native_ranking(self):
        self.r.unknown = {'unpriced_opcode': 1}
        with self.assertRaises(Unscorable) as cm:
            self.score()
        self.assertEqual(cm.exception.code, 'unpriced_or_unbound_work')

    def test_missing_nonzero_body_is_not_zero_cost(self):
        self.k.instructions = []
        with self.assertRaises(Unscorable) as cm:
            self.score()
        self.assertEqual(cm.exception.code, 'missing_native_body')

    def test_native_callgraph_is_not_silently_ignored(self):
        self.k = kernel('s_swappc_b64 s[0:1],s[2:3]\ns_endpgm\n')
        with self.assertRaises(Unscorable) as cm:
            self.score()
        self.assertEqual(cm.exception.code, 'unsupported_native_callgraph')

    def test_zero_grid_needs_no_native_body(self):
        self.k.instructions = []
        with patch('cost_model_mix.scoring._caller', return_value=[[(self.spec['kernels'][0], {}, [0])], [], []]):
            result = self.score()
        self.assertEqual(result['score'], 0)
        self.assertEqual(result['common_terms'], [])

    def test_negative_unknown_work_is_invalid_not_a_cancellation(self):
        self.r.unknown = {'bad': -1.}
        with self.assertRaises(Unscorable) as cm:
            self.score()
        self.assertEqual(cm.exception.code, 'invalid_cost_domain')

    def test_partial_multistage_result_is_diagnostic_only(self):
        with patch('cost_model_mix.scoring._caller', return_value=[[(self.spec['kernels'][0], {}, None)]*2, [], []]):
            from cost_model_mix.scoring import _native_stage
            first = dict(score=5.)
            with patch('cost_model_mix.scoring._native_stage', side_effect=[first, Unscorable('missing')]):
                with self.assertRaises(Unscorable) as cm:
                    self.score()
        self.assertEqual(cm.exception.details['diagnostic_priced_stage_total'], 5.)
        self.assertTrue(cm.exception.details['diagnostic_is_not_selection_score'])

    def test_ttgir_gaps_keep_the_strict_upper_layer_contract(self):
        with patch('cost_model_mix.scoring._ttgir_plan', side_effect=Unscorable('unqualified loop')):
            with self.assertRaises(Unscorable):
                score_plan(self.model, self.spec, {}, 'ttgir')


if __name__ == '__main__':
    unittest.main()
