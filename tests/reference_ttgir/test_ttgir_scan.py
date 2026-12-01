import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class TTGIRScanMechanismTests(unittest.TestCase):
    def plan(self,spt=1,waves=4,extent=512,reverse=False):
        body='''    %r = tt.make_range {start = 0 : i32, end = '''+str(extent)+''' : i32} : tensor<'''+str(extent)+'''xi32, #b>
    %x = "tt.scan"(%r) <{axis = 0 : i32, reverse = '''+str(reverse).lower()+'''}> ({
    ^bb0(%a: i32, %b0: i32):
      %sum = arith.addi %a, %b0 : i32
      tt.scan.return %sum : i32
    }) : (tensor<'''+str(extent)+'''xi32, #b>) -> tensor<'''+str(extent)+'''xi32, #b>
    tt.return'''
        p=Reader(ir(body,blocked(spt,waves),warps=waves)).read();h=HardwareInference(p,PrimitiveFixture())
        return h.plan(next(op for op in p.operations if op.opcode=='tt.scan'))
    def count(self,plan,primitive):
        return sum(row['inferred_instructions_per_wave'] for row in plan.lookups if row['primitive']==primitive)
    def test_contiguous_pair_halves_scan_chunk_exchange(self):
        a,b=self.plan(1),self.plan(2)
        self.assertEqual(a.geometry[-1]['register_chunks'],2)
        self.assertEqual(b.geometry[-1]['register_chunks'],1)
        self.assertEqual(self.count(a,'ds_read_b32'),8)
        self.assertEqual(self.count(b,'ds_read_b32'),4)
        self.assertEqual(self.count(a,'ds_write_b32'),2)
        self.assertEqual(self.count(b,'ds_write_b32'),1)
        self.assertEqual(self.count(a,'ds_bpermute_b32'),14)
        self.assertEqual(self.count(b,'ds_bpermute_b32'),7)
        self.assertEqual(a.barriers,1);self.assertEqual(b.barriers,1)
        self.assertGreater(a.demand['LGKM'],b.demand['LGKM'])
    def test_scan_uses_upward_permute_not_xor_reduction(self):
        p=self.plan(1,waves=1,extent=64)
        self.assertEqual(self.count(p,'ds_bpermute_b32'),6)
        self.assertEqual(self.count(p,'v_mov_b32_dpp'),0)
        self.assertEqual(p.barriers,0)
        self.assertEqual(p.scratch_bytes,0)
    def test_workgroup_scan_preserves_lds_publication_order_and_work(self):
        p = self.plan(waves=4, reverse=True)
        phases = [[row['kind'] for row in part.lookups] for part in p.ordered_phases]
        i = phases.index(['barrier'])
        self.assertIn('shuffle', phases[0])
        self.assertEqual(phases[i-1:i+2], [['lds_store'], ['barrier'], ['lds_load']])
        self.assertIn('shuffle', phases[-1])
        for port, work in p.demand.items():
            self.assertAlmostEqual(sum(part.demand.get(port, 0.) for part in p.ordered_phases), work)
        self.assertAlmostEqual(sum(part.latency for part in p.ordered_phases), p.latency)
    def test_single_lane_scan_has_no_cross_lane_exchange(self):
        p=self.plan(1,waves=1,extent=1)
        self.assertEqual(self.count(p,'ds_bpermute_b32'),0)
        self.assertEqual(p.barriers,0)
    def test_reverse_adds_two_flip_networks(self):
        forward,reverse=self.plan(1,waves=1,extent=64),self.plan(1,waves=1,extent=64,reverse=True)
        self.assertGreater(reverse.demand['LGKM'],forward.demand['LGKM'])
        self.assertGreater(self.count(reverse,'v_mov_b32_dpp'),0)
    def test_repetition_tiles_are_not_contiguous_thread_prefix(self):
        p=self.plan(1,waves=1,extent=128)
        self.assertEqual(p.geometry[-1]['contiguous_elements_per_thread'],1)
        self.assertEqual(p.geometry[-1]['axis_blocks'],2)
        self.assertEqual(p.geometry[-1]['register_chunks'],2)
if __name__=='__main__':unittest.main()
