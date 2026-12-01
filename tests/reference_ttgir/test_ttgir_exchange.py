import unittest
from cost_model_ttgir.models.ttgir.linear_layout import LayoutRegistry
from cost_model_ttgir.models.ttgir.ttgir_exchange import wave_decomposition
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout


class PureLaneContract(unittest.TestCase):
    def test_local_lane_permutation_does_not_require_a_register_swap_or_lds(self):
        source=LinearLayout((4,),((),((0,),(0,),(1,),(2,),(0,),(0,)),(),()))
        target=LinearLayout((4,),((),((1,),(2,),(0,),(0,),(0,),(0,)),(),()))
        plan=wave_decomposition(source,target,32)
        self.assertEqual(plan['mixed_transpositions'],[])
        self.assertEqual(plan['algorithm'],'swap')
        self.assertEqual(plan['shuffle_words_per_lane'],1)
        self.assertEqual(plan['select_words_per_lane'],0)
from test_ttgir_hardware import blocked

class LaneRegisterExchangeTests(unittest.TestCase):
    def pair(self,left,right,shape=(256,)):
        registry=LayoutRegistry();return registry.linear(shape,blocked(left).split(' = ',1)[1]),registry.linear(shape,blocked(right).split(' = ',1)[1])
    def test_one_mixed_swap_uses_ship_counts(self):
        a,b=self.pair(1,2);d=wave_decomposition(a,b,32)
        self.assertEqual(len(d['mixed_transpositions']),1)
        # This includes a lane-bit rotation for a blocked SPT change.
        self.assertEqual(d['algorithm'],'swap')
        self.assertEqual(d['shuffle_words_per_lane'],d['packed_words_per_lane'])
        self.assertEqual(d['select_words_per_lane'],2*d['packed_words_per_lane'])
    def test_two_mixed_swaps_use_source_shared_policy(self):
        a,b=self.pair(1,4);d=wave_decomposition(a,b,32)
        self.assertEqual(len(d['mixed_transpositions']),2)
        self.assertEqual(d['algorithm'],'warp_shared')
    def test_simple_disjoint_bit_swap_has_half_word_shuffles(self):
        r=LayoutRegistry('#a = #ttg.linear<{register = [[64]], lane = [[1],[2],[4],[8],[16],[32]], warp = [], block = []}>\n#b = #ttg.linear<{register = [[32]], lane = [[1],[2],[4],[8],[16],[64]], warp = [], block = []}>')
        d=wave_decomposition(r.linear((128,),'#a'),r.linear((128,),'#b'),32)
        self.assertEqual(d['algorithm'],'ship');self.assertEqual(d['shuffle_words_per_lane'],1)
        self.assertEqual(d['select_words_per_lane'],3)
    def test_zero_register_broadcasts_do_not_inflate_exchange(self):
        r=LayoutRegistry('#a = #ttg.linear<{register = [[0],[64]], lane = [[1],[2],[4],[8],[16],[32]], warp = [], block = []}>\n#b = #ttg.linear<{register = [[32]], lane = [[1],[2],[4],[8],[16],[64]], warp = [], block = []}>')
        d=wave_decomposition(r.linear((128,),'#a'),r.linear((128,),'#b'),32)
        self.assertEqual(d['register_bit_count'],1);self.assertEqual(d['packed_words_per_lane'],2)
    def test_64_bit_payload_splits_into_two_words(self):
        a,b=self.pair(1,2)
        small,big=wave_decomposition(a,b,32),wave_decomposition(a,b,64)
        self.assertEqual(big['packed_words_per_lane'],2*small['packed_words_per_lane'])
if __name__=='__main__':unittest.main()

class SharedRegisterVectorizationTests(unittest.TestCase):
    def test_common_logical_noncontiguous_registers_become_lds_vector_bits(self):
        from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
        from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
        from test_ttgir_hardware import PrimitiveFixture,ir
        layouts='''#a = #ttg.linear<{register = [[4,0],[8,0]], lane = [[1,0],[2,0],[0,1],[0,2],[0,4],[0,8]], warp = [[16,0]], block = []}>
#b = #ttg.linear<{register = [[4,0],[8,0]], lane = [[1,0],[2,0],[0,1],[0,2],[0,4],[16,0]], warp = [[0,8]], block = []}>'''
        text=ir('''    %x = arith.constant dense<1.0> : tensor<32x16xf32, #a>
    %y = ttg.convert_layout %x : tensor<32x16xf32, #a> -> tensor<32x16xf32, #b>
    tt.return''',layouts,warps=2)
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture());op=next(op for op in p.operations if op.opcode=='ttg.convert_layout')
        plan=h.plan(op)
        # N/M logical stride four is not global-memory contiguous, yet the
        # source-chosen shared offset basis places those registers together.
        self.assertEqual(h.layout(op.operands[0].typ).contiguous_registers(),1)
        self.assertEqual(plan.geometry[-1]['common_shared_vector_elements'],4)
        keys=[row['primitive'] for row in plan.lookups]
        self.assertIn('ds_write_b128',keys);self.assertIn('ds_read_b128',keys)
