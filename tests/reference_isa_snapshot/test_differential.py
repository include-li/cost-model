import unittest
from types import SimpleNamespace
from cost_model_mix.models.isa_reference.extract import parse_assembly
from cost_model_mix.models.isa_reference.model import safe_common_prefix,native_semantic_token
class DifferentialCancellationTests(unittest.TestCase):
    def make(self,code):return SimpleNamespace(instructions=parse_assembly(code,[])[0])
    def test_completed_common_prefix_cancels(self):
        prefix='s_mov_b32 s4, 7\nv_add_f32 v1, v0, v0\n'
        b=self.make(prefix+'ds_bpermute_b32 v2, v0, v1\n');c=self.make(prefix+'v_mov_b32 v2, v1\n')
        x,y,why=safe_common_prefix(b,c,True);self.assertEqual((x,y),(2,2));self.assertTrue(why['cancelled_prefix'])
    def test_outstanding_memory_is_context(self):
        prefix='buffer_load_dword v1, v0, s[0:3], 0 offen\n'
        b=self.make(prefix+'v_add_f32 v2,v1,v1');c=self.make(prefix+'v_mul_f32 v2,v1,v1')
        self.assertEqual(safe_common_prefix(b,c,True)[:2],(0,0))
    def test_wave_resource_change_disables_safe_cancellation(self):
        b=self.make('s_mov_b32 s1,7\nv_add_f32 v2,v2,v2');c=self.make('s_mov_b32 s3,7\nv_mul_f32 v4,v4,v4')
        self.assertEqual(safe_common_prefix(b,c,False)[:2],(0,0))
    def test_register_and_filename_independence(self):
        a=self.make('v_mul_f32 v1,v2,2.0');b=self.make('v_mul_f32 v8,v9,2.0');c=self.make('v_mul_f32 v8,v9,3.0')
        self.assertEqual(native_semantic_token(a.instructions[0]),native_semantic_token(b.instructions[0]));self.assertNotEqual(native_semantic_token(a.instructions[0]),native_semantic_token(c.instructions[0]))
if __name__=='__main__':unittest.main()

class PrefixValueCorrespondenceTests(unittest.TestCase):
    def make(self,code):return SimpleNamespace(instructions=parse_assembly(code,[])[0])
    def test_alpha_defined_values_are_safe(self):
        b=self.make('v_mov_b32 v1, 7\nv_add_f32 v2,v1,v1\nv_mul_f32 v3,v2,v2')
        c=self.make('v_mov_b32 v5, 7\nv_add_f32 v8,v5,v5\nv_add_f32 v9,v8,v8')
        self.assertEqual(safe_common_prefix(b,c,True)[:2],(2,2))
    def test_live_in_roots_cannot_be_arbitrarily_renamed(self):
        b=self.make('v_add_f32 v1,v0,v0\nv_mul_f32 v2,v1,v1');c=self.make('v_add_f32 v4,v7,v7\nv_add_f32 v5,v4,v4')
        self.assertEqual(safe_common_prefix(b,c,True)[:2],(0,0))
    def test_input_aliases_are_semantics(self):
        b=self.make('v_mov_b32 v1, 7\nv_mov_b32 v2, 8\nv_add_f32 v3,v1,v1');c=self.make('v_mov_b32 v5, 7\nv_mov_b32 v6, 8\nv_add_f32 v7,v5,v6')
        self.assertEqual(safe_common_prefix(b,c,True)[:2],(2,2))

class CausalLatencyEnvelopeTests(unittest.TestCase):
    def test_other_waves_do_not_divide_a_raw_chain_latency(self):
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Region,Context
        model=DifferentialModel(SimpleNamespace())
        region=Region('x',{}, {'VALU':32.},80.,0.,{},[],[],[])
        one=Context(1,1,1,1,80,[]);many=Context(1,8,8,8,640,[])
        a,why_a=model._envelope(region,one);b,why_b=model._envelope(region,many)
        self.assertEqual(a,80.);self.assertEqual(b,80.);self.assertEqual(why_b['dependency_exposed'],80.)
    def test_drained_ds_permute_does_not_retain_completed_prefix(self):
        make=lambda s:SimpleNamespace(instructions=parse_assembly(s,[])[0])
        prefix='ds_bpermute_b32 v1,v0,v0\ns_waitcnt lgkmcnt(0)\n'
        a=make(prefix+'v_add_f32 v2,v1,v1');b=make(prefix+'v_mul_f32 v2,v1,v1')
        self.assertEqual(safe_common_prefix(a,b,True)[:2],(2,2))

class DifferentialStreamTests(unittest.TestCase):
    def test_large_stream_can_trade_tail_latency_for_service(self):
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Region,Context
        model=DifferentialModel(SimpleNamespace());b=Region('b',{}, {'VALU':40},100,0,{},[],[],[]);c=Region('c',{}, {'VALU':20},120,0,{},[],[],[])
        small=Context(1,1,1,1,80,[]);large=Context(1,8,10,8,800,[])
        self.assertGreater(model.stream_delta(b,c,small,small)[0],0)
        self.assertLess(model.stream_delta(b,c,large,large)[0],0)
    def test_same_behavior_has_zero_delta_for_any_stream_length(self):
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Region,Context
        model=DifferentialModel(SimpleNamespace());r=Region('r',{}, {'VALU':40},100,0,{},[],[],[]);ctx=Context(1,8,1000,8,80000,[]);self.assertEqual(model.stream_delta(r,r,ctx,ctx)[0],0)
if __name__=='__main__':unittest.main()

class VariantPhysicalContextTests(unittest.TestCase):
    def test_identical_native_is_not_cancelled_for_different_physical_shapes(self):
        from unittest.mock import patch
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Context
        kernel=SimpleNamespace(hashes={'amdgcn':'same'},resources={},instructions=[],warnings=[])
        model=DifferentialModel(SimpleNamespace());model.context=lambda *args:Context(4,1,1,4,80,[],(80,))
        seen=[];model._regions=lambda k,i,c:seen.append(i) or []
        b={'sizes':{'N':32},'tensor_shapes':{'X':{'shape':[2,16]}}};c={'sizes':{'N':32},'tensor_shapes':{'X':{'shape':[16,2]}}}
        with patch('cost_model_mix.models.isa_reference.model.extract_kernel',return_value=kernel):result=model.compare_kernels({}, {}, b,candidate_instance=c)
        self.assertEqual(seen,[b,c]);self.assertNotIn('cancelled',result)

class SourceStageAlignmentTests(unittest.TestCase):
    def test_removed_physical_copy_not_zipped_with_gemm(self):
        from cost_model_mix.models.isa_reference.model import align_source_stages
        b=[{'kernel_symbol':'transpose'},{'kernel_symbol':'gemm_012345abcd'}];c=[{'kernel_symbol':'gemm_765432abef'}]
        self.assertEqual(align_source_stages(b,c),[(0,None),(1,0)])
    def test_unmatched_rename_is_added_removed_not_false_equivalence(self):
        from cost_model_mix.models.isa_reference.model import align_source_stages
        self.assertEqual(align_source_stages([{'kernel_symbol':'a'}],[{'kernel_symbol':'b'}]),[(0,None),(None,0)])
    def test_removed_stage_full_cost_is_differential_work(self):
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Region,Context
        m=DifferentialModel(SimpleNamespace());r=Region('x',{}, {'VALU':20.},100.,0.,{},[],[],[]);ctx=Context(4,4,3,12,240,[],(240,))
        delta,_=m.stream_delta(r,None,ctx,ctx)
        self.assertLess(delta,-100)

class ActiveCUOccupancyTests(unittest.TestCase):
    def setUp(self):
        from cost_model_mix.models.isa_reference.model import DifferentialModel
        self.model=DifferentialModel(SimpleNamespace(device={'compute_units':80,'wave_size':64,'vgpr_words_per_cu':196608,'lds_bytes_per_cu':65536,'max_waves_per_cu':40,'max_blocks_per_cu':16}))
        self.kernel=SimpleNamespace(resources={'num_waves':4,'wavefront_size':64,'vgpr':32,'shared_bytes':0})
    def test_one_cta_has_four_whole_waves_on_one_active_cu(self):
        c=self.model.context(self.kernel,{},(1,));self.assertEqual(c.effective_waves,4);self.assertEqual(c.active_compute_units_estimate,1);self.assertEqual(c.incoming_blocks,1/80)
    def test_large_grid_uses_all_cus_and_resident_streams(self):
        c=self.model.context(self.kernel,{},(160,));self.assertEqual(c.effective_waves,8);self.assertEqual(c.active_compute_units_estimate,80)
    def test_verified_zero_grid_has_no_executing_waves(self):
        c=self.model.context(self.kernel,{},(0,));self.assertEqual(c.effective_waves,0);self.assertEqual(c.active_compute_units_estimate,0)

class InventoryIsNotEquivalenceTests(unittest.TestCase):
    def test_same_opcodes_but_changed_dependency_graph_is_not_cancelled(self):
        from unittest.mock import patch
        from cost_model_mix.models.isa_reference.model import DifferentialModel,Context,Region
        b=SimpleNamespace(hashes={'amdgcn':'b'},resources={},instructions=[],warnings=[]);c=SimpleNamespace(hashes={'amdgcn':'c'},resources={},instructions=[],warnings=[])
        model=DifferentialModel(SimpleNamespace());ctx=Context(4,1,1,4,80,[],(80,));model.context=lambda *args:ctx
        rb=Region('same inventory',{}, {'VALU':4.},100.,0.,{},[],[],[]);rc=Region('same inventory',{}, {'VALU':4.},20.,0.,{},[],[],[])
        model._regions=lambda kernel,*args:[rb if kernel is b else rc]
        with patch('cost_model_mix.models.isa_reference.model.extract_kernel',side_effect=[b,c]):d=model.compare_kernels({}, {}, {'sizes':{'N':80}})
        self.assertEqual(d['delta'],-80.);self.assertFalse(d['regions'][0]['cancelled'])
