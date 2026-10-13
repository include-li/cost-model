import unittest
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import ir,PrimitiveFixture

class SourcePinnedReductionScratchTests(unittest.TestCase):
    def plan(self,shape=(16,32),threads=(16,4),warps=(1,4),element='f32'):
        dimensions='x'.join(str(n) for n in shape);rank=len(shape)
        layout='#b = #ttg.blocked<{sizePerThread = '+str([1]*rank)+', threadsPerWarp = '+str(list(threads))+', warpsPerCTA = '+str(list(warps))+', order = '+str(list(range(rank)))+'}>'
        out_shape=shape[:-1];out_dimensions='x'.join(str(n) for n in out_shape)
        out_type='tensor<'+out_dimensions+'x'+element+', #ttg.slice<{dim = '+str(rank-1)+', parent = #b}>>' if out_shape else element
        body='''    %x = arith.constant dense<1> : tensor<'''+dimensions+'x'+element+''', #b>
    %y = "tt.reduce"(%x) <{axis = '''+str(rank-1)+''' : i32}> ({
    ^bb0(%a: '''+element+''', %b0: '''+element+'''):
      %r = '''+('arith.xori' if element.startswith('i') else 'arith.addf')+''' %a, %b0 : '''+element+'''
      tt.reduce.return %r : '''+element+'''
    }) : (tensor<'''+dimensions+'x'+element+''', #b>) -> '''+out_type+'''
    tt.return'''
        hardware=HardwareInference(Reader(ir(body,layout,warps=__import__('math').prod(warps))).read(),PrimitiveFixture())
        return hardware.plan(next(op for op in hardware.p.operations if op.opcode=='tt.reduce'))
    def phase(self,plan,name):return [g for g in plan.geometry if g.get('reduce_shared_phase')==name]
    def test_initial_partial_slots_are_axis_minor_not_conflict_free_swizzle(self):
        p=self.plan();g=self.phase(p,'warp_partials')[0]
        self.assertEqual(g['scratch_shape'],[16,4]);self.assertEqual(g['scratch_order'],[1,0])
        lanes=g['lds_lane_offsets'];self.assertEqual([entry['constant'] for entry in lanes[:16]],list(range(0,256,16)))
        self.assertEqual(sum(entry['active'] for entry in lanes),64)
    def test_partial_memory_work_issues_only_in_first_needed_wave(self):
        p=self.plan();g=self.phase(p,'partial_read')[0]
        self.assertEqual(sum(w['active_lanes']>0 for w in g['waves']),1)
        self.assertEqual(sum(entry['active'] for entry in g['lds_lane_offsets']),64)
        row=next(row for row in p.lookups if 'scratch partial_read;' in row['notes'])
        self.assertEqual(row['issued_waves'],1)
    def test_final_partial_store_was_not_omitted(self):
        p=self.plan();g=self.phase(p,'partial_write')[0]
        self.assertEqual(sum(entry['active'] for entry in g['lds_lane_offsets']),16)
        self.assertEqual([i for i,entry in enumerate(g['lds_lane_offsets']) if entry['active']],list(range(0,64,4)))
    def test_final_result_is_broadcast_to_all_owner_waves(self):
        p=self.plan();g=self.phase(p,'broadcast_result')[0]
        self.assertEqual(sum(w['active_lanes']>0 for w in g['waves']),4)
        self.assertEqual(g['lds_lane_offsets'][0]['constant'],g['lds_lane_offsets'][64]['constant'])
        self.assertEqual(p.scratch_bytes,256)
    def test_large_scratch_uses_source_rounds_not_fractional_instructions(self):
        p=self.plan(shape=(512,32))
        self.assertEqual(len(self.phase(p,'partial_read')),8)
        self.assertEqual(len(self.phase(p,'partial_write')),8)
        self.assertEqual(p.geometry[-1]['backend_choice']['eligible_steps'],16)
    def test_i64_scratch_uses_8_byte_payload(self):
        p=self.plan(element='i64');g=self.phase(p,'partial_read')[0]
        self.assertEqual(g['width'],8);self.assertEqual(p.scratch_bytes,512)
        self.assertTrue(any(row['primitive']=='ds_read_b64' for row in p.lookups))
