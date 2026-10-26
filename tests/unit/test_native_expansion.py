import copy
from dataclasses import replace
import unittest

from cost_model_mix.native_expansion import prepare_expansion, expanded_schedule
from cost_model_mix.native_recurrence import RecurrenceNotProven
from cost_model_mix.models.isa_reference.extract import Kernel, parse_assembly
from cost_model_mix.models.isa_reference.cfg import build_cfg, schedule_paths
from cost_model_mix.models.isa_reference.calibration import Price
from cost_model_mix.models.isa_reference.model import Region


def kernel(text):
    ins, blocks, _ = parse_assembly(text, [])
    return Kernel({}, {}, {}, [], [], ins, blocks, {}, {}, [])


def price(inst):
    if inst.kind.startswith('vmem'): return Price(10,1,'VMEM','fixture-only')
    if inst.kind in ('control','wait'): return Price(0,0,'CONTROL','fixture-only')
    return Price(2 if inst.opcode.startswith('v_') else 1,1,'VALU' if inst.opcode.startswith('v_') else 'SALU','fixture-only')


def region_for(k):
    lookups=[dict(opcode=i.opcode,count_per_wave=i.loop_weight,price=price(i).as_dict(),issued_waves=1.,active_waves=1.) for i in k.instructions]
    return Region('fixture',{}, {'VALU':123},0,0,{},lookups,[],[],active_service_demand={'VALU':123})


def source(extra='',update='s_add_i32 s0, s0, 1',bound='3'):
    return f'''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 buffer_load_dword v1, v0, s[4:7], 0 offen
 {extra}
 s_branch .LBB0_2
.LBB0_2:
 s_waitcnt vmcnt(0)
 v_add_f32 v2, v2, v1
 {update}
 s_cmp_lt_i32 s0, {bound}
 s_cbranch_scc1 .LBB0_1
.LBB0_3:
 s_endpgm
'''


class NativeExpansionTests(unittest.TestCase):
    def prepare(self, text=None):
        k=kernel(text or source());cfg=build_cfg(k.instructions)
        weighted,repetitions,proofs=prepare_expansion(k,cfg)
        return k,cfg,weighted,repetitions,proofs

    def test_exact_counts_without_mutating_original_kernel(self):
        original,cfg,k,repetitions,proofs=self.prepare()
        self.assertEqual(list(repetitions.values()),[3])
        self.assertEqual({i.loop_weight for i in original.instructions},{1.})
        self.assertTrue(all(k.instructions[i.index].loop_weight==3 for block in cfg.loop_carried[0]['blocks'] for i in cfg.blocks[block].instructions))
        self.assertTrue(all(p['prices_changed'] is False for p in proofs))

    def test_original_scheduler_matches_independently_unrolled_native_cfg(self):
        original,cfg,k,repetitions,_=self.prepare()
        region=region_for(k); result,trace=expanded_schedule(k,cfg,repetitions,[region])
        manual='''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBBu0
'''
        for i in range(3):
            after=f'.LBBu{i+1}' if i<2 else '.LBBend'
            manual+=f'''.LBBu{i}:
 buffer_load_dword v1, v0, s[4:7], 0 offen
 s_branch .LBBl{i}
.LBBl{i}:
 s_waitcnt vmcnt(0)
 v_add_f32 v2, v2, v1
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 3
 s_cbranch_scc1 {after}
'''
        manual+='''.LBBend:
 s_endpgm
'''
        explicit=kernel(manual)
        expected,_=schedule_paths(build_cfg(explicit.instructions),{i.index:price(i) for i in explicit.instructions})
        self.assertEqual(result.critical_latency,expected)
        self.assertEqual(result.resource_demand,region.resource_demand)
        self.assertEqual(result.active_service_demand,region.active_service_demand)
        self.assertEqual(result.lookups,region.lookups)
        self.assertTrue(trace['virtual_control_edges_are_unpriced_and_not_resource_work'])

    def test_body_before_header_with_fallthrough_backedge(self):
        text='''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_2
.LBB0_1:
 v_add_f32 v2, v2, v1
 s_add_i32 s0, s0, 1
 s_cmp_eq_i32 s0, 3
 s_cbranch_scc1 .LBB0_3
.LBB0_2:
 buffer_load_dword v1, v0, s[4:7], 0 offen
 s_waitcnt vmcnt(0)
 s_branch .LBB0_1
.LBB0_3:
 s_endpgm
'''
        original,cfg,k,repetitions,_=self.prepare(text)
        self.assertEqual(list(repetitions.values()),[3])
        result,trace=expanded_schedule(k,cfg,repetitions,[region_for(k)])
        self.assertGreater(result.critical_latency,20)

    def test_early_exit_is_not_a_fixed_iteration_body(self):
        with self.assertRaises(RecurrenceNotProven):
            self.prepare(source(extra='s_cmp_eq_i32 s8, 0\n s_cbranch_scc1 .LBB0_3'))

    def test_conditional_body_update_is_not_one_update_per_iteration(self):
        with self.assertRaises(RecurrenceNotProven):
            self.prepare(source(extra='s_add_i32 s0, s0, 1',update='s_mov_b32 s8, 0'))

    def test_runtime_bound_and_runtime_initialization_remain_unknown(self):
        for text in (source(bound='s9'),source().replace('s_mov_b32 s0, 0','s_load_dword s0, s[2:3], 0')):
            with self.assertRaises(RecurrenceNotProven):self.prepare(text)

    def test_scc_clobber_is_not_accepted(self):
        with self.assertRaises(RecurrenceNotProven):
            self.prepare(source().replace('s_cbranch_scc1 .LBB0_1','s_and_b32 s8, s8, 1\n s_cbranch_scc1 .LBB0_1'))

    def test_unpriced_and_missing_lookups_cannot_become_full_cost(self):
        _,cfg,k,repetitions,_=self.prepare()
        region=region_for(k); region.unknown={'unpriced':1}
        with self.assertRaises(RecurrenceNotProven):expanded_schedule(k,cfg,repetitions,[region])
        region=region_for(k);region.lookups.pop()
        with self.assertRaises(RecurrenceNotProven):expanded_schedule(k,cfg,repetitions,[region])

    def test_lookup_instruction_binding_is_exact(self):
        _,cfg,k,repetitions,_=self.prepare(); region=region_for(k)
        region.lookups[0]['opcode']='wrong'
        with self.assertRaises(RecurrenceNotProven):expanded_schedule(k,cfg,repetitions,[region])

    def test_repetition_outside_original_exact_domain_not_guessed(self):
        with self.assertRaises(RecurrenceNotProven):self.prepare(source(bound='10000'))

class ScoringExpansionIntegrationTests(unittest.TestCase):
    def test_adapter_uses_full_recurrence_and_original_prices(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from cost_model_mix.scoring import score_plan
        from cost_model_mix.models.isa_reference.model import Context
        original=kernel(source())
        seen=[]
        def regions(k,instance,context):
            seen.append(k)
            region=region_for(k);region.resource_demand={'VALU':1};region.active_service_demand={'VALU':1}
            return [region]
        model=SimpleNamespace(context=lambda *args:Context(1,1,1,1,1,[]),_regions=regions,
            _region_service=lambda region,context:region.active_service_demand)
        with patch('cost_model_mix.scoring.extract_kernel',return_value=original):
            result=score_plan(model,{'kernels':[{'amdgcn':'fixture-only'}]},{},'isa')
        self.assertEqual(len(seen),1)
        self.assertGreater(result['score'],30)
        row=result['stages'][0]
        self.assertEqual(row['native_recurrence_proofs'][0]['repetitions'],3)
        self.assertTrue(row['native_exact_expansion']['virtual_control_edges_are_unpriced_and_not_resource_work'])
        self.assertEqual(len(row['regions'][0]['lookups']),len(original.instructions))
        self.assertTrue(all(r['price']['source']=='fixture-only' for r in row['regions'][0]['lookups']))
        self.assertEqual({i.loop_weight for i in original.instructions},{1.})


class NativeExpansionControlTests(unittest.TestCase):
    def test_forward_alternatives_stay_alternatives_not_serial_work(self):
        text=""".LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 s_cmp_eq_i32 s8, 0
 s_cbranch_scc1 .LBB0_3
.LBB0_2:
 v_add_f32 v2, v2, v1
 v_add_f32 v2, v2, v1
 s_branch .LBB0_4
.LBB0_3:
 v_add_f32 v2, v2, v1
 v_add_f32 v2, v2, v1
 s_branch .LBB0_4
.LBB0_4:
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 3
 s_cbranch_scc1 .LBB0_1
.LBB0_5:
 s_endpgm
"""
        original=kernel(text);cfg=build_cfg(original.instructions)
        k,repetitions,_=prepare_expansion(original,cfg)
        result,_=expanded_schedule(k,cfg,repetitions,[region_for(k)])
        # Removing one identical forward alternative must not remove its cost
        # from the longest path or double charge the other one.
        single=text.replace('s_cbranch_scc1 .LBB0_3','s_branch .LBB0_2')
        original=kernel(single);cfg=build_cfg(original.instructions)
        k,repetitions,_=prepare_expansion(original,cfg)
        only,_=expanded_schedule(k,cfg,repetitions,[region_for(k)])
        self.assertGreaterEqual(result.critical_latency,only.critical_latency)
        self.assertLessEqual(result.critical_latency,only.critical_latency+3)

    def test_nested_loops_not_flattened_by_a_guessed_product(self):
        text=""".LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 s_mov_b32 s1, 0
 s_branch .LBB0_2
.LBB0_2:
 s_add_i32 s1, s1, 1
 s_cmp_lt_i32 s1, 2
 s_cbranch_scc1 .LBB0_2
.LBB0_3:
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 3
 s_cbranch_scc1 .LBB0_1
 s_endpgm
"""
        k=kernel(text)
        with self.assertRaises(RecurrenceNotProven):prepare_expansion(k,build_cfg(k.instructions))


if __name__=='__main__':unittest.main()
