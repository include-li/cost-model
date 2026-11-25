"""Prove LDS phase ownership and preserve bank and counter clocks."""
from dataclasses import replace
import unittest

from cost_model_mix.core.algebra import Schedule, Work
from cost_model_mix.models.ttgir.calibration import Price
from cost_model_mix.models.ttgir.linear_layout import LinearLayout
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_swizzle import shared_exchange_map


class FixturePrices:
    device = {}
    packet_geometry = True

    def __init__(self, priced_banks=True):
        self.priced_banks = priced_banks

    def price(self, inst, **kwargs):
        if inst.kind in ('lds_store', 'lds_load'):
            return Price(40., 2., 'LGKM', 'fixture',
                         service_interval=8. if self.priced_banks else None)
        resource = 'SALU' if inst.kind in ('control', 'salu') else 'VALU'
        return Price(1., 1., resource, 'fixture')

    def barrier(self, waves):
        return Price(5., 0., 'SYNC', 'fixture')

    def phase_conflict(self, opcode, geometry):
        return {'factor': 1}


def module(waves, body):
    return (f'module attributes {{"ttg.num-warps" = {waves} : i32, '
            '"ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {\n'
            + body + '\n}\n')


def conversion_plan(waves, priced_banks=True):
    # Two register/lane bit exchanges trigger HCU's shared fallback, while
    # the warp bit (if present) stays the same at both ends of the transfer.
    warp = '[[256]]' if waves == 2 else '[]'
    layout = (
        '#a = #ttg.linear<{register = [[1], [2]], lane = [[4], [8], [16], [32], [64], [128]], '
        f'warp = {warp}, block = []}}>\n'
        '#b = #ttg.linear<{register = [[64], [128]], lane = [[1], [2], [4], [8], [16], [32]], '
        f'warp = {warp}, block = []}}>\n')
    n = 256 * waves
    p = Reader(layout + module(waves, f'''tt.func public @x(%a: tensor<{n}xbf16, #a>) {{
    %x = ttg.convert_layout %a : tensor<{n}xbf16, #a> -> tensor<{n}xbf16, #b>
    tt.return
  }}''')).read()
    op = next(o for o in p.operations if o.opcode == 'ttg.convert_layout')
    return HardwareInference(p, FixturePrices(priced_banks)).conversion(op)


def reduction_plan(waves):
    layout = ('#a = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], '
              f'warpsPerCTA = [{waves}], order = [0]}}>\n')
    n = 64 * waves
    p = Reader(layout + module(waves, f'''tt.func public @x(%a: tensor<{n}xf32, #a>) {{
    %x = "tt.reduce"(%a) <{{axis = 0 : i32}}> ({{
    ^bb0(%l: f32, %r: f32):
      %s = arith.addf %l, %r : f32
      tt.reduce.return %s : f32
    }}) : (tensor<{n}xf32, #a>) -> f32
    tt.return
  }}''')).read()
    op = next(o for o in p.operations if o.opcode == 'tt.reduce')
    return HardwareInference(p, FixturePrices()).reduction(op)


class ScratchClocks(unittest.TestCase):
    def test_swizzle_tile_requires_exclusive_low_literal_register_bits(self):
        def layout(reg, lane):
            return LinearLayout((1024,), (tuple((x,) for x in reg), tuple((x,) for x in lane), (), ()))
        a = layout((1, 2, 4, 512), (8, 16, 32, 64, 128, 256))
        b = layout((64, 128, 256, 512), (1, 2, 4, 8, 16, 32))
        exchange = shared_exchange_map(a, b, 16)
        # Two low address bits exist in destination registers but also in
        # lane XOR columns. Only the common 512-coordinate basis is clean.
        self.assertEqual(exchange.address(b, (128,)), (4, 0))
        self.assertTrue(exchange.address(b, (2,))[0] & 4)
        for ll in (a, b):
            vector = exchange.direction_vector(ll)
            self.assertEqual(vector, 2)
            groups = exchange.register_groups(ll)
            self.assertEqual(len(groups), 8)
            for reg, width, _ in groups:
                self.assertTrue(all(exchange.address(ll, ll.apply(reg, lane, 0))[0] % (width * 2) == 0
                                    for lane in range(64)))
        # Without overlap the compiler can still use all contiguous bits.
        aligned = shared_exchange_map(a, a, 16)
        self.assertEqual(aligned.direction_vector(a), 8)

    def test_enqueue_edge_requires_single_wave_and_priced_bank_order(self):
        single = conversion_plan(1)
        self.assertEqual(len(single.ordered_phases), 2)
        self.assertTrue(single.ordered_phases[0].wave_lds_store_queue)
        self.assertFalse(single.ordered_phases[1].wave_lds_store_queue)
        for plan in (conversion_plan(2), conversion_plan(1, priced_banks=False)):
            self.assertFalse(any(p.wave_lds_store_queue for p in plan.ordered_phases))

    def test_enqueue_does_not_release_bank_slot_or_lgkm_counter(self):
        store = Work(50., {'LGKM': 2., 'LDS_MEMORY': 8.}, outputs=('scratch-issued',),
                     request='lgkm', source='store', lds_completion_tail=42.)
        read = Work(12., {'LGKM': 2., 'LDS_MEMORY': 3.}, inputs=store.outputs, outputs=('value',),
                    request='lgkm', source='read', lds_completion_tail=4.)
        wait = Work(0., waits=(('lgkm', 0),), outputs=('drained',))

        ordered = Schedule({'lgkm': 0}, trace_events=True)
        ordered.run([replace(store, outputs_on_issue=True), read, wait])
        old = Schedule({'lgkm': 0}, trace_events=True)
        old.run([store, read, wait])
        events = {(e.source, e.resource): e for e in ordered.execution_events}
        self.assertEqual(events['read', 'LGKM'].start, 2.)
        self.assertEqual(events['read', 'LDS_MEMORY'].start, 8.)
        self.assertEqual(max(ordered.values['value'].values()), 15.)
        self.assertEqual(max(ordered.values['drained'].values()), 50.)
        self.assertEqual(max(old.values['value'].values()), 62.)

    def test_scalar_exec_is_paid_by_all_waves_but_ds_only_by_owners(self):
        for waves in (4, 8):
            with self.subTest(waves=waves):
                plan = reduction_plan(waves)
                self.assertEqual(plan.barriers, 2)
                for part, phase, owner_count in zip((plan.ordered_phases[i] for i in (1, 3, 5)),
                                                    ('warp_partials', 'partial_read', 'partial_write'),
                                                    (waves, 1, 1)):
                    by_opcode = {l['primitive']: l['issued_waves'] for l in part.lookups}
                    self.assertEqual(by_opcode['s_cbranch_execz'], waves)
                    self.assertEqual(by_opcode['s_and_saveexec_b64'], waves)
                    self.assertEqual(next(n for k, n in by_opcode.items() if k.startswith('ds_')), owner_count)
                    self.assertIn({'scalar_reduction_exec': phase, 'control_waves': waves,
                                   'ds_waves': owner_count}, part.geometry)
                self.assertEqual([l['primitive'] for l in plan.ordered_phases[-1].lookups], ['ds_read_b32'])

    def test_only_bank_preserving_partial_dpp_needs_a_copy(self):
        for waves in (4, 8):
            combine = reduction_plan(waves).ordered_phases[4]
            n = sum(l['primitive'] == 'v_mov_b32' for l in combine.lookups)
            self.assertEqual(n, int(waves == 8))
