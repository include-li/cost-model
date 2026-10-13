import unittest
from cost_model_mix.models.isa_reference.extract import parse_assembly
from cost_model_mix.models.isa_reference.cfg import build_cfg,path_critical_latency
class NativeCFGTests(unittest.TestCase):
    def test_branch_alternatives_do_not_concatenate_register_reuse(self):
        text='''s_cmp_eq_u32 s0,0
s_cbranch_scc1 .LBB0_2
v_mul_f32 v1,v0,v0
s_branch .LBB0_3
.LBB0_2:
v_add_f32 v1,v0,v0
.LBB0_3:
v_mul_f32 v2,v1,v1
s_endpgm'''
        ins,_,_=parse_assembly(text,[]);cfg=build_cfg(ins);mul=next(x for x in ins if x.opcode=='v_mul_f32' and x.defs==('v2',));sources=cfg.dependencies[mul.index]
        self.assertEqual(set(sources),{x.index for x in ins if x.defs==('v1',)})
        branch_defs=[x for x in ins if x.defs==('v1',)]
        self.assertTrue(all(not(set(cfg.dependencies[x.index])&{y.index for y in branch_defs if y.index!=x.index}) for x in branch_defs))
    def test_backward_layout_edge_is_not_always_a_loop_backedge(self):
        text='''s_branch .LBB0_2
.LBB0_1:
v_add_f32 v1,v0,v0
s_branch .LBB0_3
.LBB0_2:
s_branch .LBB0_1
.LBB0_3:
s_endpgm'''
        cfg=build_cfg(parse_assembly(text,[])[0]);self.assertEqual(cfg.backedges,[]);self.assertEqual(len(cfg.topological),len(cfg.blocks))
    def test_dominating_header_detects_forward_physical_backedge(self):
        text='''s_branch .LBB0_2
.LBB0_1:
v_add_f32 v1,v1,v0
.LBB0_2:
s_cmp_lt_u32 s0,128
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        cfg=build_cfg(parse_assembly(text,[])[0]);self.assertTrue(cfg.backedges);self.assertTrue(cfg.loop_carried)
    def test_critical_branch_uses_max_not_sum(self):
        text='''s_cmp_eq_u32 s0,0
s_cbranch_scc1 .LBB0_2
v_mul_f32 v1,v0,v0
s_branch .LBB0_3
.LBB0_2:
v_add_f32 v1,v0,v0
.LBB0_3:
v_mul_f32 v2,v1,v1
s_endpgm'''
        ins=parse_assembly(text,[])[0];cfg=build_cfg(ins);lat={x.index:(10 if x.opcode.startswith('v_') else 0) for x in ins};value,_=path_critical_latency(cfg,lat);self.assertEqual(value,20)
if __name__=='__main__':unittest.main()

class SourceMappedLoopTests(unittest.TestCase):
    def test_ir_locations_resolve_aliases(self):
        from cost_model_mix.models.isa_reference.extract import parse_loops
        text='''%c0 = arith.constant 0 : i32
%c1 = arith.constant 1 : i32
%c32 = arith.constant 32 : i32
scf.for %i = %c0 to %c32 step %c1 {
} loc(#loc2)
#loc1 = loc("/program/k.py":36:4)
#loc2 = loc(#loc1)'''
        self.assertEqual(parse_loops(text,{})[0]['source_location'],('/program/k.py',36,4))
    def test_native_loop_weight_matches_source_not_interval_order(self):
        code='''.file 1 "/program" "k.py"
s_mov_b32 s0,0
s_branch .LBB0_1
.LBB0_1:
.loc 1 36 4
v_add_f32 v1,v1,v0
s_add_i32 s0,s0,1
s_cmp_lt_u32 s0,32
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        loops=[{'trip_count':16,'source_location':('/program/k.py',24,4)},{'trip_count':32,'source_location':('/program/k.py',36,4)}]
        ins,_,_=parse_assembly(code,loops);v=next(x for x in ins if x.opcode=='v_add_f32');self.assertEqual(v.loop_weight,32)
    def test_self_loop_does_not_capture_outer_predecessors(self):
        code='''s_mov_b32 s0,0
s_branch .LBB0_1
.LBB0_1:
v_add_f32 v1,v1,v0
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        cfg=build_cfg(parse_assembly(code,[])[0]);loop=cfg.loop_carried[0];self.assertEqual(loop['blocks'],[loop['header']])

class PathSchedulingTests(unittest.TestCase):
    def test_unrelated_memory_is_not_drained_at_plain_branch(self):
        from cost_model_mix.models.isa_reference.calibration import Price
        from cost_model_mix.models.isa_reference.cfg import schedule_paths
        code='''buffer_load_dword v1,v0,s[0:3],0 offen
s_branch .LBB0_1
.LBB0_1:
buffer_load_dword v2,v0,s[0:3],4 offen
s_waitcnt vmcnt(0)
s_endpgm'''
        ins=parse_assembly(code,[])[0];cfg=build_cfg(ins);prices={x.index:Price(100,4,'VMEM','test') if x.kind=='vmem_load' else Price(0,1,'CONTROL','test') for x in ins}
        cost,trace=schedule_paths(cfg,prices);second=next(x for x in ins if x.opcode=='buffer_load_dword' and x.defs==('v2',));self.assertEqual(trace['instruction_times'][second.index]['issue'],4);self.assertEqual(cost,105)  # one final scalar/control issue slot
    def test_independent_loads_overlap_but_true_raw_chain_does_not(self):
        from cost_model_mix.models.isa_reference.calibration import Price
        from cost_model_mix.models.isa_reference.cfg import schedule_paths
        code='''buffer_load_dword v1,v0,s[0:3],0 offen
buffer_load_dword v2,v0,s[0:3],4 offen
s_waitcnt vmcnt(0)
v_add_f32 v3,v1,v2
s_endpgm'''
        ins=parse_assembly(code,[])[0];cfg=build_cfg(ins);p={x.index:Price(100,4,'VMEM','test') if x.kind=='vmem_load' else Price(4,4,'VALU','test') if x.kind=='valu' else Price(0,1,'CONTROL','test') for x in ins};cost,_=schedule_paths(cfg,p);self.assertEqual(cost,108)
    def test_oob_request_has_no_memory_latency(self):
        from cost_model_mix.models.isa_reference.calibration import Price
        from cost_model_mix.models.isa_reference.cfg import schedule_paths
        ins=parse_assembly('buffer_load_dword v1,v0,s[0:3],0 offen\ns_endpgm',[])[0];cfg=build_cfg(ins);p={0:Price(100,4,'VMEM','test'),1:Price(0,1,'CONTROL','test')};cost,_=schedule_paths(cfg,p,request_waves={0:0});self.assertEqual(cost,0)

class RecurrenceSchedulingTests(unittest.TestCase):
    def scheduled(self,text,trip):
        from cost_model_mix.models.isa_reference.calibration import Price
        from cost_model_mix.models.isa_reference.cfg import schedule_paths
        ins=parse_assembly(text,[])[0];cfg=build_cfg(ins)
        for inst in ins:
            if cfg.instruction_blocks[inst.index] in cfg.loop_carried[0]['blocks']:inst.loop_weight=trip
        prices={inst.index:Price(100,4,'VMEM','independent test') if inst.kind=='vmem_load' else Price(4,4,'VALU','independent test') if inst.kind=='valu' else Price(0,1,'CONTROL','independent test') for inst in ins}
        return schedule_paths(cfg,prices)
    def test_load_wait_loop_pays_actual_recurrence(self):
        code='''.LBB0_1:
buffer_load_dword v1,v0,s[0:3],0 offen
s_waitcnt vmcnt(0)
v_add_f32 v2,v2,v1
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        one,_=self.scheduled(code,1);three,t=self.scheduled(code,3)
        self.assertGreater(three,one+180);self.assertEqual(t['scheduled_recurrences'][0]['repetitions'],3)
    def test_independent_memory_does_not_pay_latency_per_iteration(self):
        code='''.LBB0_1:
buffer_load_dword v1,v0,s[0:3],0 offen
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        one,_=self.scheduled(code,1);three,_=self.scheduled(code,3)
        self.assertLess(three-one,15)
    def test_true_alu_recurrence_not_divided_by_issue_slots(self):
        code='''.LBB0_1:
v_add_f32 v2,v2,v0
s_cbranch_scc1 .LBB0_1
s_endpgm'''
        one,_=self.scheduled(code,1);three,_=self.scheduled(code,3)
        self.assertEqual(three-one,8)
