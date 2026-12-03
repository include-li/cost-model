import unittest
from dataclasses import asdict
from unittest.mock import patch
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.execution import execution_scope
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import ir,PrimitiveFixture

class SourcePinnedReductionScratchTests(unittest.TestCase):
    def plan(self,shape=(16,32),threads=(16,4),warps=(1,4),element='f32',return_hardware=False):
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
        program=Reader(ir(body,layout,warps=__import__('math').prod(warps))).read()
        if return_hardware:program.analysis_policy=dict(DEFAULT_POLICY)
        hardware=HardwareInference(program,PrimitiveFixture())
        if return_hardware:return hardware
        return hardware.plan(next(op for op in hardware.p.operations if op.opcode=='tt.reduce'))

    def test_fused_dpp_retains_all_waves_issue_work(self):
        hw = self.plan(shape=(16, 512), threads=(1, 64), warps=(8, 1), return_hardware=True)
        hw.cal.packet_geometry = True
        op = next(o for o in hw.p.operations if o.opcode == 'tt.reduce')
        plan = hw.plan(op)
        self.assertEqual(sum(row['primitive'] == 'dpp_fused_arith.addf' for row in plan.lookups), 5)
        self.assertEqual(plan.demand, plan.issue_demand)
        for port, amount in plan.issue_demand.items():
            for wave in range(8):
                self.assertAlmostEqual(plan.wave_demand[port, wave], amount / 8)

    def test_reduction_cache_reuses_mechanism_but_binds_backend_and_element_width(self):
        calibration=PrimitiveFixture()
        with execution_scope('fast'):
            first=None
            for index,(element,witness) in enumerate((('f32','separate_dpp'),('f32','separate_dpp'),('f32','fused_dpp'),('i16','separate_dpp'))):
                h=self.plan(element=element,return_hardware=True);h.cal=calibration;h.backend_scenario=witness
                op=next(op for op in h.p.operations if op.opcode=='tt.reduce')
                if index==1:
                    with patch.object(h,'reduction',side_effect=AssertionError('pure reduction geometry recomputed')):actual=h.plan(op)
                    self.assertEqual(asdict(actual),asdict(first))
                else:
                    with patch.object(h,'reduction',wraps=h.reduction) as calculation:actual=h.plan(op)
                    self.assertEqual(calculation.call_count,1)
                if index==0:first=actual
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
    def test_i1_scratch_uses_byte_addressed_load_store(self):
        p=self.plan(element='i1');g=self.phase(p,'partial_read')[0]
        self.assertFalse(p.unknown)
        self.assertEqual(g['width'],1);self.assertEqual(g['logical_element_bits'],1)
        self.assertEqual(p.scratch_bytes,64)
        keys={row['primitive'] for row in p.lookups}
        self.assertIn('ds_read_u8',keys);self.assertIn('ds_write_b8',keys)
    def test_i16_scratch_uses_halfword_load_store(self):
        p=self.plan(element='i16');g=self.phase(p,'partial_read')[0]
        self.assertFalse(p.unknown);self.assertEqual(g['width'],2)
        self.assertEqual(p.scratch_bytes,128)
        keys={row['primitive'] for row in p.lookups}
        self.assertIn('ds_read_u16',keys);self.assertIn('ds_write_b16',keys)
