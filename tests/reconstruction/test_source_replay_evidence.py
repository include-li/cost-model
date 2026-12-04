"""Proof lifetimes and replay boundaries that must survive scoring shortcuts."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Loop, Schedule, Work
from cost_model_ttgir.core.calendar import ReplayPreparation
from cost_model_ttgir.core.hardware_contract import GFX936
from cost_model_ttgir.core.memory import from_geometry
from cost_model_ttgir.core.source_membar import local_barriers
from cost_model_ttgir.core.source_circuits import WaveCircuit
from cost_model_ttgir.core.source_stream_feed import rectangle_for_launch
from cost_model_ttgir.core.source_vmem_response import priced_return
from cost_model_ttgir.decision_facts import shadow_comparison
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.memory_access import VmemReturnGeometry
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class ReplayEvidence(unittest.TestCase):
    def test_opaque_loop_counts_deferred_wave_circuit_without_materializing(self):
        parent = Work(4., {'VALU': 2.}, inputs=(1,), outputs=(2,))
        template = (Work(4., {'VALU': 1.}, inputs=(1,), outputs=(2,)),)
        circuit = WaveCircuit(parent, 1, 2, frozenset(), template, None)
        prepared = ReplayPreparation(None, expose_loops=False)
        shape = prepared.describe([Loop([circuit], 2)], refinement=False)
        empty = prepared.describe([Loop([], 2)], refinement=False)
        self.assertEqual(shape.opaque, 1)
        self.assertEqual(shape.dispatch_units, empty.dispatch_units + 1)
        self.assertNotIn('nodes', vars(circuit))

    def test_single_wave_shared_conversion_binds_original_element_type(self):
        from cost_model_ttgir.api import Predictor
        from cost_model_ttgir.core.source import Inference
        from cost_model_ttgir.models.ttgir.ttgir_ir import Reader

        program = Reader('''#a = #ttg.linear<{register = [[64], [128], [256], [512], [1024], [2048]], lane = [[1], [2], [4], [8], [16], [32]], warp = [], block = []}>
#b = #ttg.linear<{register = [[1], [2], [4], [512], [1024], [2048]], lane = [[8], [16], [32], [64], [128], [256]], warp = [], block = []}>
module attributes {"ttg.num-warps" = 1 : i32} {
  tt.func public @exchange(%value: tensor<4096xf32, #a>) {
    %permuted = ttg.convert_layout %value : tensor<4096xf32, #a> -> tensor<4096xf32, #b>
    tt.return
  }
}''').read()
        with Predictor() as predictor:
            hw = Inference(program, predictor.model.cal)
            plan = hw.conversion(program.operations[0])
        self.assertGreater(plan.scratch_bytes, 0)
        self.assertTrue(any(row.get('warp_synchronous') for row in plan.geometry))

    def test_view_cast_keeps_raw_war_and_waw_in_storage_bytes(self):
        instance = {'tensor_shapes': {'a': {'dtype': 'fp32'}, 'b': {'dtype': 'i8'}},
                    'provenance': {'compiler_buffer_bindings': {'a': {'storage': 'x', 'offset': 4},
                                                                'b': {'storage': 'x', 'offset': 16}}}}
        geometry = [{'waves': (), 'address_ranges_complete': True,
                     'address_ranges': [{'terms': (), 'lower': 0, 'upper': 4}]}]
        regions = [from_geometry(base, geometry, instance, element_bytes=1) for base in ('a', 'b')]
        self.assertEqual(regions[0], regions[1])
        for first, second in ((True, False), (False, True), (True, True)):
            with self.subTest(first=first, second=second):
                a = Work(9., memory=regions[0], writes=first, reads=not first)
                b = Work(2., memory=regions[1], writes=second, reads=not second)
                self.assertEqual(max(Schedule().run([a, b]).finish.values()), 11.)

    def test_missing_publication_does_not_look_up_barrier_price(self):
        dispatch = [Work(4.)]
        self.assertEqual(local_barriers(dispatch, lambda: self.fail('unused barrier price')), (dispatch, ()))
        resources = {'vgpr': 4, 'num_waves': 32}
        self.assertEqual(GFX936.occupancy(resources), 1)
        self.assertLess(GFX936.max_threads_per_workgroup, 32 * GFX936.wave_size)

    def test_return_repricing_keeps_setup_phase_and_packet_admission(self):
        cal = SimpleNamespace(topology=lambda *args, **kwargs: {'factor': 1.})
        hw = SimpleNamespace(p=SimpleNamespace(warps=2), cal=cal,
                             primitive_price=lambda *args, **kwargs: Price(20., 3., 'VMEM', "probe 'L2'"))
        wave = {'active_lanes': 64, 'lines': 4, 'phase32_lines': 4}
        request = VmemReturnGeometry('buffer_load_dword', 4, None, (wave, wave), (), 2, 2., False)
        setup = Plan(latency=1., wave_demand={('VALU', 0): 4., ('VALU', 1): 4.})
        packet = {'return_geometry': request, 'address_setup': setup}
        plan = Plan(issue_packets=[packet, packet])
        self.assertEqual(priced_return(hw, plan, 'L2'), (27., "probe 'L2'"))
        self.assertIsNone(priced_return(hw, plan, 'L1'))
        plan.issue_packets.append({'retained_oob': True})
        self.assertIsNone(priced_return(hw, plan, 'L2'))

    def test_shadow_uses_only_observed_clock_witnesses(self):
        def row(point, device):
            return {'status': 'scored', 'score': point, 'comparability_key': 'same',
                    'comparison_evidence': [{'clocks': {'local': None, 'device': device}}]}

        result = {'selected_candidate': 'a', 'unjudged_layouts': {},
                  'candidate_scores': {'a': row(10., 12.), 'b': row(11., 9.), 'c': row(13., None)}}
        audit = shadow_comparison(result)
        self.assertEqual(audit['scenarios']['device']['rank_reversals_against_selection'], ['b'])
        self.assertEqual(audit['scenarios']['local']['coverage'], 0)
        self.assertEqual(result['selected_candidate'], 'a')

    def test_strided_feed_rejects_neighboring_unproved_launch_domains(self):
        cal = SimpleNamespace(vmem_strided_feed=True)
        program = SimpleNamespace(target='hip:gfx936', wave_size=64, warps=1, operations=[])
        for waves, grid, expected in ((2, (1, 4096, 1), 'wave count outside calibration'),
                                       (1, (1, 4095, 1), 'grid outside calibration'),
                                       (1, (2, 4096, 1), 'pitch or CTA stripe outside calibration'),
                                       (4, (1, 4096, 1), 'multiple or unsupported memory streams')):
            with self.subTest(waves=waves, grid=grid):
                program.warps = waves
                report = {}
                self.assertIsNone(rectangle_for_launch(cal, program, {}, grid, diagnostics=report))
                self.assertEqual(report['status'], expected)
