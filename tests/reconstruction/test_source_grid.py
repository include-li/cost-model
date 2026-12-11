"""Whole-grid service is not replicated in each individual CTA dependency."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Flow, Loop, Work
from cost_model_ttgir.core.hardware_contract import GFX936
from cost_model_ttgir.core.source import backing_read_alignment, local_services
from cost_model_ttgir.core.source_grid import AccessWindow, compose, fixed_case_memory_service
from cost_model_ttgir.core.source_launch import price_launch
from cost_model_ttgir.core.memory import Region, cache_line_coverage
from cost_model_ttgir.core.source_read_reuse import ReadScope, immutable_load_scopes, read_key
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader


PRELUDE = '''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
 tt.func public @kernel(%src: !tt.ptr<i32>, %dst: !tt.ptr<i32>) {
  %zero = arith.constant 0 : i32
  %n = arith.constant 3 : i32
  %one = arith.constant 1 : i32
  %T = arith.constant 64 : i32
  %c = tt.get_program_id x : i32
  %row = arith.muli %c, %T : i32
  %col = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
'''
BODY = '''  %last = scf.for %i = %zero to %n step %one iter_args(%pos = %row) -> (i32) : i32 {
    %off = tt.splat %pos : i32 -> tensor<64xi32, #b>
    %idx = arith.addi %off, %col : tensor<64xi32, #b>
    %v = hcug.buffer_load %src[%idx] : tensor<64xi32, #b>
    hcug.buffer_store %v, %dst[%idx] : tensor<64xi32, #b>
    %next = arith.addi %pos, %T : i32
    scf.yield %next : i32
  }
'''


class SourceGridTests(unittest.TestCase):
    def test_fixed_case_counts_reachable_accesses_without_repeating_every_loop_maximum(self):
        block = [Work(0., {'MEMORY_HBM': 4.}, source_operation=1),
                 Work(0., {'MEMORY_HBM': 2.}, source_operation=1)]
        other = [Work(0., {'MEMORY_HBM': 30.}, source_operation=2)]
        branch = Flow(((0, block, ()), (1, other, ())))
        nodes = [Work(0., {'MEMORY_HBM': 1.}), Loop([Loop([branch], 4)], 8)]
        self.assertEqual(fixed_case_memory_service(nodes, 2, {1: 5, 2: 0}), {'MEMORY_HBM': 32.})

    def prove(self, body, store='b'):
        ir = Reader(PRELUDE + body + ' tt.return\n }\n}').read()
        instance = {'provenance': {'compiler_buffer_bindings': {'src': {'storage': 'a'}, 'dst': {'storage': store}}}}
        return AccessWindow(ir, instance, (16,)).prove()

    def test_window_must_cover_all_ctas_and_carried_offsets(self):
        window = self.prove(BODY)
        self.assertEqual(window, {'load': 18 * 64 * 4 + 64, 'store': 18 * 64 * 4 + 64})
        self.assertIsNone(self.prove(BODY, store='a'))
        self.assertIsNone(self.prove(BODY.replace('%v, %dst[%idx]', '%v, %dst[%v]')))

    def test_local_channel_admission_not_scaled_by_grid_parallelism(self):
        hw = SimpleNamespace(cal=SimpleNamespace(contract=GFX936), active_cus=16)
        p = Plan(demand={'MEMORY_HBM': 32., 'LDS_MEMORY': 3., 'VMEM': 4.})
        self.assertEqual(local_services(hw, p, 4, False), {'MEMORY_HBM': 2., 'LDS_MEMORY': 3., 'VMEM': 1.})

    def test_repeated_read_proves_ssa_independence_and_disjoint_storage(self):
        def reads(body, output):
            ir = Reader(PRELUDE + body + ' tt.return\n }\n}').read()
            instance = {'provenance': {'compiler_buffer_bindings': {'src': {'storage': 'A'},
                                                                    'dst': {'storage': output}}}}
            return immutable_load_scopes(ir, instance)

        same = BODY.replace('%src[%idx]', '%src[%col]')
        independent_loop_index = BODY.replace('tt.splat %pos', 'tt.splat %i')
        self.assertEqual(list(reads(same, 'B').values()), [ReadScope.LAUNCH])
        self.assertEqual(list(reads(independent_loop_index, 'B').values()), [ReadScope.ITERATION])
        private = BODY.replace('tt.splat %pos', 'tt.splat %row')
        self.assertEqual(list(reads(private, 'B').values()), [ReadScope.CTA])
        self.assertEqual(list(reads(BODY, 'B').values()), [ReadScope.CTA | ReadScope.ITERATION])
        shared_carry = BODY.replace('iter_args(%pos = %row)', 'iter_args(%pos = %zero)')
        self.assertEqual(list(reads(shared_carry, 'B').values()), [ReadScope.ITERATION])
        invariant = shared_carry.replace('scf.yield %next', 'scf.yield %pos')
        self.assertEqual(list(reads(invariant, 'B').values()), [ReadScope.LAUNCH])
        self.assertFalse(reads(BODY.replace('arith.addi %pos, %T', 'arith.addi %pos, %pos'), 'B'))
        self.assertFalse(reads(shared_carry.replace('arith.addi %pos, %T', 'arith.addi %pos, %i'), 'B'))
        self.assertFalse(reads(shared_carry, 'A'))
        self.assertFalse(reads(same, 'A'))

    def test_tensor_offset_carry_keeps_shared_iteration_identity_but_not_payload_steps(self):
        body = '''  %step = arith.constant dense<64> : tensor<64xi32, #b>
  %last = scf.for %i = %zero to %n step %one iter_args(%pos = %col) -> (tensor<64xi32, #b>) : i32 {
    %v = hcug.buffer_load %src[%pos] : tensor<64xi32, #b>
    hcug.buffer_store %v, %dst[%pos] : tensor<64xi32, #b>
    %next = arith.addi %pos, %step : tensor<64xi32, #b>
    scf.yield %next : tensor<64xi32, #b>
  }
'''
        instance = {'provenance': {'compiler_buffer_bindings': {'src': {'storage': 'A'},
                                                                'dst': {'storage': 'B'}}}}

        def scope(text):
            program = Reader(PRELUDE + text + ' tt.return\n }\n}').read()
            return list(immutable_load_scopes(program, instance, grid=(256,)).values())

        self.assertEqual(scope(body), [ReadScope.ITERATION])
        self.assertEqual(scope(body.replace('%pos, %step', '%pos, %v')), [])

    def test_plain_global_load_can_share_complete_immutable_spans_across_sites(self):
        body = BODY.replace('    %v = hcug.buffer_load %src[%idx] : tensor<64xi32, #b>',
            '    %base = tt.splat %src : !tt.ptr<i32> -> tensor<64x!tt.ptr<i32>, #b>\n'
            '    %addr = tt.addptr %base, %idx : tensor<64x!tt.ptr<i32>, #b>, tensor<64xi32, #b>\n'
            '    %v = tt.load %addr : tensor<64x!tt.ptr<i32>, #b>\n'
            '    %again = tt.load %addr : tensor<64x!tt.ptr<i32>, #b>').replace('tt.splat %pos', 'tt.splat %row')
        ir = Reader(PRELUDE + body + ' tt.return\n }\n}').read()
        instance = {'provenance': {'compiler_buffer_bindings': {'src': {'storage': 'A'},
                                                                'dst': {'storage': 'B'}}}}
        first, second = [op for op in ir.operations if op.opcode == 'tt.load']
        self.assertEqual(first.operands[0].typ.address_space, 1)
        self.assertEqual(first.operands[0].typ.shape, (64,))
        scopes = immutable_load_scopes(ir, instance)
        self.assertEqual(scopes, {first.uid: ReadScope.CTA, second.uid: ReadScope.CTA})
        span = Region('global:A', (((('program_id:0', 256),), 0, 256),), True)
        self.assertEqual(read_key(first, span, (), scopes), read_key(second, span, (), scopes))
        self.assertIsNotNone(read_key(first, span, (), scopes))
        self.assertIsNone(read_key(second, span, ({'unknown_control': True},), scopes))
        instance['provenance']['compiler_buffer_bindings']['dst']['storage'] = 'A'
        self.assertEqual(immutable_load_scopes(ir, instance), {})

    def test_subline_equivalence_holds_for_every_allowed_address_phase(self):
        affine = (('program_id:0', 32),)
        left, right = ((affine, 0, 4),), ((affine, 12, 16),)
        self.assertEqual(cache_line_coverage(left, 16), cache_line_coverage(right, 16))
        self.assertNotEqual(cache_line_coverage(left, 8), cache_line_coverage(right, 8))
        # With a one-dword ABI view, the formal's 16B alignment only proves
        # 4B alignment for the storage origin used by physical cache keys.
        formal = SimpleNamespace(typ=SimpleNamespace(loaded=lambda: SimpleNamespace(bytes=4)), alignment=16)
        binding = {'offset': 1}
        hw = SimpleNamespace(arguments={'%ptr': formal}, instance={'provenance': {
            'compiler_buffer_bindings': {'ptr': binding}}})
        self.assertEqual(backing_read_alignment(hw, '%ptr'), 4)
        self.assertNotEqual(cache_line_coverage(left, 4), cache_line_coverage(right, 4))

    def test_opaque_memory_scenarios_keep_exclusive_paths_and_known_lane_work(self):
        from cost_model_ttgir.core.algebra import Flow, work_totals
        from cost_model_ttgir.core.source_grid import proved_backing_service
        from cost_model_ttgir.models.memory_service import BackingCharge

        maybe = Work(3., {'MEMORY_HBM': 20.}, reads=True, backing_charges=(
            BackingCharge('MEMORY_HBM', 128, scenario_only_bytes=64),))
        smaller = Work(2., {'MEMORY_L2': 5.}, reads=True)
        common = Work(1., {'MEMORY_HBM': 2.}, reads=True)
        nodes = [Flow(((0, [maybe], ()), (1, [smaller], ()), (2, [common], (0, 1))))]
        self.assertEqual(work_totals(nodes), {'MEMORY_HBM': 22., 'MEMORY_L2': 5.})
        self.assertEqual(work_totals(nodes, measure=proved_backing_service, min_paths=True),
                         {'MEMORY_HBM': 2.})
        self.assertEqual(proved_backing_service(maybe), {'MEMORY_HBM': 10.})

    def test_footprint_fit_cannot_reprice_the_device_without_completion_order(self):
        channel = SimpleNamespace(bound=lambda n, op, cache, *args: ('MEMORY_'+cache, n*(.1 if cache=='HBM' else .02), {}))
        cal = SimpleNamespace(cache_knees={'platform_ends': [16, 1024]}, contract=GFX936,
                              memory_service_contract=channel)
        read = Work(3., {'MEMORY_HBM': 5.}, reads=True)
        write = Work(1., {'MEMORY_HBM': 2.}, writes=True)
        domains = [([Loop([read], 4), write], .5), ([read, write], .5)]
        score, proof = compose(cal, domains, (16,), 80., None)
        self.assertEqual(score, 232.)
        score, proof = compose(cal, domains, (16,), 80., {'load': 128, 'store': 64})
        self.assertEqual(score, 232.)
        self.assertTrue(proof['launch_footprint']['fits'])
        self.assertEqual(proof['grid_memory_service_ticks'], {'MEMORY_HBM': 232.})

        # Both CTAs admit cold packets to the same port even though their
        # possible address span fits. A footprint is not an arrived fill.
        one = [Work(30., {'MEMORY_HBM': 5.}, reads=True)]
        _, score, _, proof = price_launch(cal, [(one, 1.)], (2,), 2, 1, {'load': 128})
        self.assertEqual(score, 35.)
        self.assertEqual(proof['source_device_replay']['mode'], 'streaming_device_ports')
        self.assertEqual(proof['grid_memory_service_ticks'], {'MEMORY_HBM': 10.})
