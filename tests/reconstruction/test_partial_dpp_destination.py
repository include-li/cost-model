"""Complementary ROW updates consume one another's old-dest value."""

import unittest

from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader


class Prices:
    device = {}

    def price(self, inst, **kwargs):
        if inst.kind in ('lds_load', 'lds_store'):
            return Price(48., 4., 'LGKM', 'fixture')
        if inst.kind == 'shuffle':
            return Price(7., 2., 'VALU', 'fixture')
        return Price(1., 1., 'VALU', 'fixture')

    def barrier(self, waves):
        return Price(5., 0., 'SYNC', 'fixture')

    def phase_conflict(self, opcode, geometry):
        return {'factor': 1}


def collect(waves):
    size = waves * 64
    p = Reader(f'''#b = #ttg.blocked<{{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [{waves}], order = [0]}}>
module attributes {{"ttg.num-warps" = {waves} : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"}} {{
  tt.func public @fold(%x: tensor<{size}xf32, #b>) {{
    %r = "tt.reduce"(%x) <{{axis = 0 : i32}}> ({{
      ^bb0(%a: f32, %b: f32):
        %s = arith.addf %a, %b : f32
        tt.reduce.return %s : f32
    }}) : (tensor<{size}xf32, #b>) -> f32
    tt.return
  }}
}}''').read()
    op = next(op for op in p.operations if op.opcode == 'tt.reduce')
    return HardwareInference(p, Prices()).reduction(op)


class PartialDPPOldDestination(unittest.TestCase):
    def test_row_pair_has_a_seed_and_dependent_updates(self):
        four, eight = (collect(w).ordered_phases[4] for w in (4, 8))
        self.assertNotIn('v_mov_b32', [r['primitive'] for r in four.lookups])
        self.assertEqual([r['primitive'] for r in eight.lookups[:3]],
                         ['v_mov_b32', 'v_mov_b32_dpp', 'v_add_f32'])
        # One additional physical butterfly: seed + two dependent ROWs + add.
        self.assertEqual(eight.latency - four.latency, 1. + 2. * 7. + 1.)
