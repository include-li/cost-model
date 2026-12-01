"""TTGIR-only LDS proofs, independent of the six measured operator results."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Schedule, Work
from cost_model_ttgir.core.hardware import Hardware
from cost_model_ttgir.core.memory import from_geometry, may_alias
from cost_model_ttgir.core.source_prefetch import preserves_scratch_lifetime
from cost_model_ttgir.models.bank_conflicts import phase_bound
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader, parse_type, memdesc_index_stride
from cost_model_ttgir.models.ttgir.ttgir_local_lds import address_map, packet_layout
from cost_model_ttgir.models.ttgir.ttgir_shared_liveness import live_shared, shared_analysis


class SourceLDS(unittest.TestCase):
    def program(self, body):
        return Reader('''#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [1, 0]}>
#sm = #ttg.shared_memory
#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
 tt.func public @f() {
''' + body + '\n tt.return\n }\n}').read()

    def peak(self, body):
        live, largest = live_shared(self.program(body))
        return max(live.values()), largest

    def test_local_alloc_last_use_not_end_of_function(self):
        self.assertEqual(self.peak('''
%a = ttg.local_alloc : () -> !ttg.memdesc<64xi32, #s, #sm, mutable>
%av = ttg.local_load %a : !ttg.memdesc<64xi32, #s, #sm, mutable> -> tensor<64xi32, #b>
%b = ttg.local_alloc : () -> !ttg.memdesc<64xi32, #s, #sm, mutable>
%bv = ttg.local_load %b : !ttg.memdesc<64xi32, #s, #sm, mutable> -> tensor<64xi32, #b>
'''), (256, 256))

    def test_indexed_view_keeps_parent_allocation_live(self):
        self.assertEqual(self.peak('''
%zero = arith.constant 0 : i32
%a = ttg.local_alloc : () -> !ttg.memdesc<2x64xi32, #s, #sm, mutable>
%v = ttg.memdesc_index %a[%zero] : !ttg.memdesc<2x64xi32, #s, #sm, mutable> -> !ttg.memdesc<64xi32, #s, #sm, mutable>
%b = ttg.local_alloc : () -> !ttg.memdesc<64xi32, #s, #sm, mutable>
%av = ttg.local_load %v : !ttg.memdesc<64xi32, #s, #sm, mutable> -> tensor<64xi32, #b>
%bv = ttg.local_load %b : !ttg.memdesc<64xi32, #s, #sm, mutable> -> tensor<64xi32, #b>
'''), (768, 512))

    def test_motion_may_cross_dead_allocation_but_not_its_live_alias(self):
        prefix = '''
%v = arith.constant dense<0> : tensor<64xi32, #b>
%c = ttg.convert_layout %v : tensor<64xi32, #b> -> tensor<64xi32, #b>
%a = ttg.local_alloc : () -> !ttg.memdesc<64xi32, #s, #sm, mutable>
'''
        load = '%x = ttg.local_load %a : !ttg.memdesc<64xi32, #s, #sm, mutable> -> tensor<64xi32, #b>\n'
        target = '%z = arith.addi %v, %v : tensor<64xi32, #b>\n'
        for code, expected in ((prefix + load + target, True), (prefix + target + load, False)):
            p = self.program(code)
            cvt = next(op for op in p.operations if op.opcode == 'ttg.convert_layout')
            end = next(op for op in p.operations if op.opcode == 'arith.addi')
            crossed = p.operations[p.operations.index(cvt)+1:p.operations.index(end)]
            self.assertEqual(preserves_scratch_lifetime(SimpleNamespace(p=p), cvt, end, crossed), expected)

    def test_carry_preserves_whole_stage_alignment_and_allocation(self):
        p = self.program('''
%zero = arith.constant 0 : i32
%one = arith.constant 1 : i32
%two = arith.constant 2 : i32
%a = ttg.local_alloc : () -> !ttg.memdesc<2x64xi32, #s, #sm, mutable>
%v = ttg.memdesc_index %a[%zero] : !ttg.memdesc<2x64xi32, #s, #sm, mutable> -> !ttg.memdesc<64xi32, #s, #sm, mutable>
%r = scf.for %iv = %zero to %two step %one iter_args(%carry = %v) -> (!ttg.memdesc<64xi32, #s, #sm, mutable>) {
  %w = ttg.memdesc_index %a[%iv] : !ttg.memdesc<2x64xi32, #s, #sm, mutable> -> !ttg.memdesc<64xi32, #s, #sm, mutable>
  scf.yield %w : !ttg.memdesc<64xi32, #s, #sm, mutable>
}
''')
        facts = shared_analysis(p).descriptors
        values = {v.name: v.uid for v in p.values.values()}
        for name in ('%v', '%w', '%carry', '%r'):
            self.assertEqual(facts[values[name]].base, f'shared:{values["%a"]}')
            self.assertEqual(facts[values[name]].alignment, 16)

    def test_descriptor_phi_keeps_unknown_origins_and_offset_grains(self):
        p = self.program('''
%zero = arith.constant 0 : i32
%a = ttg.local_alloc : () -> !ttg.memdesc<2x6xbf16, #s, #sm, mutable>
%v = ttg.memdesc_index %a[%zero] : !ttg.memdesc<2x6xbf16, #s, #sm, mutable> -> !ttg.memdesc<6xbf16, #s, #sm, mutable>
%external = tt.call @unknown() : () -> !ttg.memdesc<6xbf16, #s, #sm, mutable>
%t = arith.constant true : i1
%r = scf.if %t -> (!ttg.memdesc<6xbf16, #s, #sm, mutable>) {
  scf.yield %v : !ttg.memdesc<6xbf16, #s, #sm, mutable>
} else {
  scf.yield %external : !ttg.memdesc<6xbf16, #s, #sm, mutable>
}
''')
        facts = shared_analysis(p).descriptors
        values = {v.name: v.uid for v in p.values.values()}
        self.assertEqual(facts[values['%v']].alignment, 4)
        self.assertEqual(facts[values['%r']].base, 'shared:?')
        self.assertEqual(facts[values['%r']].alignment, 1)

    def test_sliced_backing_shape_is_not_a_plain_stage_address(self):
        p = self.program('')
        source = parse_type('!ttg.memdesc<2x64xi32, #s, #sm, mutable, 4x128>')
        result = parse_type('!ttg.memdesc<64xi32, #s, #sm, mutable, 4x128>')
        self.assertEqual(result.allocation_shape, (4, 128))
        self.assertIsNone(memdesc_index_stride(p, source, result))

    def test_vector_bits_are_composed_shared_addresses(self):
        mapping = address_map(self.program('').layouts, (8, 8), '#s')
        # Register bit 0 advances a *row*, bit 1 advances the contiguous
        # column in LDS. The lowering can permute them but cannot pack rows.
        ll = LinearLayout((8, 8), (((1, 0), (0, 1), (0, 0)), ((0, 2),), (), ()))
        layout = packet_layout(ll, mapping, (8, 8), 4, 16)
        self.assertEqual((layout.width, layout.registers), (8, (0, 1)))
        self.assertEqual(packet_layout(ll, mapping, (8, 8), 4, 4).width, 4)
        bad = LinearLayout((8, 8), (ll.bases[0], ((2, 1),), (), ()))
        self.assertEqual(packet_layout(bad, mapping, (8, 8), 4, 16).width, 4)

    def test_active_phases_include_empty_half_and_read_multicast(self):
        cal = SimpleNamespace(rows=lambda *a, **k: [{'width_bytes': 4,
                         'phase_groups': str([list(range(32)), list(range(32, 64))])}])
        rows = [dict(active=lane < 32, unknown=False, constant=0) for lane in range(64)]
        proof = phase_bound(cal, 'ds_read_b32', {'lds_lane_offsets': rows})
        self.assertEqual(proof['phase_degrees_per_wave'], ((1, 0),))
        self.assertEqual(proof['factor'], 1)
        rows[1]['constant'] = 128
        self.assertEqual(phase_bound(cal, 'ds_read_b32', {'lds_lane_offsets': rows})['phase_degrees_per_wave'], ((2, 0),))

    def test_phase_service_separates_lgkm_enqueue_and_bank_work(self):
        opcode = 'ds_read_b32'
        profile = {'bank_profiles': {str(k): {} for k in (1, 2, 4, 8)}}
        cal = SimpleNamespace(independent_calibration=SimpleNamespace(native_lds={opcode: profile}))
        hw = Hardware(cal)
        def price(inst, conflict):
            return Price(30 + 2 * conflict, 4., 'LGKM', 'synthetic phase profiles',
                         service_interval=2. * conflict, service_resource='LDS_MEMORY')
        with patch.object(hw, 'price', side_effect=price):
            skewed = hw.source_lds_price(SimpleNamespace(opcode=opcode), (1, 3))
            uniform = hw.source_lds_price(SimpleNamespace(opcode=opcode), (2, 2))
            high = hw.source_lds_price(SimpleNamespace(opcode=opcode), (16, 16))
        self.assertEqual(skewed.service_interval, uniform.service_interval)
        self.assertEqual(high.interval, 4.)
        self.assertEqual(high.service_interval, 32.)

    def test_queued_lds_batch_gets_one_service_and_return_tail(self):
        load = lambda latency, output: Work(latency, {'LDS_MEMORY': 24.}, outputs=(output,),
                                              issue={'LDS_MEMORY': 24., 'LGKM': 4.}, lds_completion_tail=12.)
        state = Schedule().run([load(60., 0), load(60., 1)])
        self.assertEqual(max(state.values[1].values()), 64.)  # issue once; not service start + 60
        self.assertEqual(max(state.ports['LDS_MEMORY'].values()), 48.)

    def test_named_shared_slices_do_not_falsely_serialize(self):
        a = from_geometry('shared:3', [{'lds_region_span': ((('i', 512),), 0, 128)}], {})
        b = from_geometry('shared:3', [{'lds_region_span': ((('i', 512),), 128, 256)}], {})
        self.assertFalse(may_alias(a, b))
        self.assertTrue(may_alias(a, from_geometry('shared:?', [], {})))
