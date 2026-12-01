"""HCU range starts, lane masks and warp coordinates are priced separately."""
from types import SimpleNamespace as NS
import unittest

from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_workitem_index import bit_diagonals, shuffle_lane_byte_setup, workitem_range


class WorkitemIndexTests(unittest.TestCase):
    def shape(self, lane, warp, register=(), *, start=0, ctas=1, count=None):
        layout = LinearLayout((1024,), tuple(tuple((v,) for v in axis) for axis in (register, lane, warp, ())))
        calls = []
        def primitive(key, kind, multiplicity, **kwargs):
            calls.append((key, multiplicity))
            waves = kwargs['waves']
            return Plan(latency=4. + (multiplicity-1)*2., demand={'VALU': waves*multiplicity*2.},
                        issue_demand={'VALU': waves*multiplicity*2.})
        hw = NS(p=NS(target='hip:gfx936', wave_size=64, warps=1<<len(warp), num_ctas=ctas),
                layout=lambda _: layout, primitive=primitive)
        op = NS(results=(NS(typ=NS(shape=layout.shape, element='i32')),), attrs={'start': start})
        return workitem_range(hw, op, (1<<len(register)) if count is None else count, hw.p.warps), calls

    def test_abi_identity_and_scaled_identity_do_not_read_lane_counter(self):
        plan, calls = self.shape((1, 2, 4, 8, 16, 32), (64, 128))
        self.assertFalse(calls)
        self.assertEqual(plan.latency, 0.)
        plan, calls = self.shape((2, 4, 8, 16, 32, 64), (128, 256))
        self.assertEqual(calls, [('v_lshlrev_b32', 1)])
        self.assertEqual(plan.demand['VALU'], 8.)

    def test_permuted_hardware_bits_materialize_and_register_offset_is_not_free(self):
        plan, calls = self.shape((2, 1, 4, 8, 16, 32), (64,), (128,))
        self.assertIn(('v_bfe_u32', 1), calls)
        self.assertIn(('v_or_b32', 2), calls)
        self.assertGreater(plan.latency, 0.)
        self.assertIsNone(self.shape((1, 2, 4, 8, 16, 32), (64,), (128,), count=1)[0])

    def test_cluster_and_mixed_layout_do_not_assume_workitem_bit_projection(self):
        self.assertIsNone(bit_diagonals((3, 2, 4, 8, 16, 32), (64,), 2))
        self.assertIsNone(self.shape((1, 2, 4, 8, 16, 32), (64,), ctas=2)[0])
        code = 'module attributes {"ttg.num-ctas" = %s : i32} {\n tt.func public @k() {\n tt.return\n }\n}'
        self.assertNotEqual(Reader(code % 1).read().semantic_key(), Reader(code % 2).read().semantic_key())

    def test_pure_shuffle_byte_index_is_shared_and_excludes_warp_bits(self):
        def primitive(key, kind, count, **kwargs):
            return Plan(latency=4., demand={'VALU': count*4.}, issue_demand={'VALU': count*4.})
        hw = NS(p=NS(target='hip:gfx936', wave_size=64, warps=4, num_ctas=1), primitive=primitive)
        witness = {'lane_permutation': [1, 0, 2, 3, 4, 5], 'mixed_transpositions': (),
                   'lane_permutation_identity': False}
        setup = shuffle_lane_byte_setup(hw, witness)
        self.assertIsNotNone(setup)
        (proof,) = setup.geometry
        def algebra(tid):
            return sum(((tid & mask) << shift) if shift >= 0 else ((tid & mask) >> -shift)
                       for shift, mask in proof['shuffle_index_bit_projection'])
        def byte_id(tid):
            lane = tid & 63
            return 4 * ((lane & ~3) | ((lane & 1) << 1) | ((lane & 2) >> 1))
        self.assertEqual([algebra(i) for i in range(256)], [byte_id(i) for i in range(256)])
        self.assertIsNone(shuffle_lane_byte_setup(hw, dict(witness, mixed_transpositions=((0, 1),))))

    def test_lane_extract_to_bit_zero_precedes_one_common_byte_shift(self):
        seen = []
        def primitive(key, kind, count, **kwargs):
            seen.append((key, count))
            return Plan(latency=4., demand={'VALU': count*4.}, issue_demand={'VALU': count*4.})
        hw = NS(p=NS(target='hip:gfx936', wave_size=64, warps=4, num_ctas=1), primitive=primitive)
        def permute(lanes):
            seen.clear()
            plan = shuffle_lane_byte_setup(hw, {'lane_permutation': lanes, 'mixed_transpositions': (),
                                                 'lane_permutation_identity': False})
            self.assertEqual(seen[-1], ('v_lshlrev_b32', 1))
            return plan.demand['VALU'], tuple(seen)
        lower, low_ops = permute([1, 0, 2, 3, 4, 5])
        higher, high_ops = permute([0, 1, 2, 3, 5, 4])
        self.assertIn(('v_bfe_u32', 1), low_ops)
        self.assertNotIn(('v_bfe_u32', 1), high_ops)
        self.assertIn(('v_or3_b32', 1), low_ops)
        self.assertIn(('v_or3_b32', 1), high_ops)
        self.assertNotIn(('v_or_b32', 2), low_ops)
        self.assertEqual(higher - lower, 4.)
