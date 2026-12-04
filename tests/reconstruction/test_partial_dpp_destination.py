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

    def test_subgroup_reuses_the_tied_destination_across_outputs(self):
        class MeasuredRows(Prices):
            packet_geometry = True

            def rows(self, table, **conditions):
                if conditions == dict(category='combo', instruction='valu_dpp_valu',
                                      pattern='quad_xor1', streams=1, waves=1):
                    return [{'ticks_per_instruction': 14.}]
                return []

            @staticmethod
            def number(row, key):
                return row[key]

        program = Reader('''#b = #ttg.blocked<{sizePerThread = [1, 1], threadsPerWarp = [16, 4], warpsPerCTA = [1, 1], order = [0, 1]}>
module attributes {"ttg.num-warps" = 1 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @fold(%x: tensor<16x16xf32, #b>) {
    %r = "tt.reduce"(%x) <{axis = 0 : i32}> ({
      ^bb0(%a: f32, %b: f32):
        %s = arith.addf %a, %b : f32
        tt.reduce.return %s : f32
    }) : (tensor<16x16xf32, #b>) -> tensor<16xf32, #ttg.slice<{dim = 0, parent = #b}>>
    tt.return
  }
}''').read()
        op = next(op for op in program.operations if op.opcode == 'tt.reduce')
        plan = HardwareInference(program, MeasuredRows()).reduction(op)
        self.assertEqual([(r['primitive'], r['inferred_instructions_per_wave']) for r in plan.lookups],
                         [('v_mov_b32', 16), ('v_mov_b32_dpp', 24), ('v_add_f32', 16)])
        self.assertEqual(plan.demand, {'VALU': 80.})
        # Four outputs, with four seeds, six RAW-spaced updates and four adds per output.
        self.assertEqual(plan.latency, 4. * (4. + 6. * (7. + 5.) + 4.))
        self.assertIsNone(plan.component_circuit)
