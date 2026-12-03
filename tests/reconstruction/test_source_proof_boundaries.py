"""Synthetic SSA and clock counterexamples to the v31 audit findings."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Loop, Work, proved_expansion
from cost_model_ttgir.core.calendar import replay, replay_streaming_device
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.hardware_contract import GFX936
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source import SourceModel
from cost_model_ttgir.core.source_access import bind_packets
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_launch import price_launch
from cost_model_ttgir.core.source_local_reads import CausalReadWindow
from cost_model_ttgir.core.source_read_reuse import ReadScope
from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER
from cost_model_ttgir.execution import execution_scope
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.memory_access import default_cache
from cost_model_ttgir.models.ttgir.plan_reuse import PlanTemplate, physical_mechanism_key
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader


LAYOUT = '''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
'''


class PrimitiveFixture:
    device = {}
    packet_geometry = True

    def price(self, inst, **_):
        return Price(10., 1., 'VALU', 'synthetic')


def read_program():
    return Reader(LAYOUT + ''' tt.func public @copy(%p: !tt.ptr<i32> {tt.divisibility = 64 : i32}) {
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %delta = arith.constant dense<16> : tensor<64xi32, #b>
    %cg = arith.addi %r, %delta : tensor<64xi32, #b>
    %a = hcug.buffer_load %p[%r] : tensor<64xi32, #b>
    %b = hcug.buffer_load %p[%cg] : tensor<64xi32, #b>
    %c = hcug.buffer_load %p[%cg] cacheModifier = .cg : tensor<64xi32, #b>
    tt.return
 }
}''').read()


class CompactRecurrence(unittest.TestCase):
    def test_wave_latch_waits_for_own_issue_without_waiting_for_its_result(self):
        placement = WavePlacement(4, 2, 2., max_ctas_per_cu=16)
        read = Work(20., {'VMEM': 1.}, outputs=(1,), logical_wave=0, wave_services=(('VMEM', 0, 1.),))
        consumer = Work(80., {'VALU': 1.}, inputs=(1,), logical_wave=0, wave_services=(('VALU', 0, 1.),))
        branch = Work(0., loop_issue_boundary=True)
        later = Work(100., {'LGKM': 1.}, logical_wave=0, wave_services=(('LGKM', 0, 1.),))
        sibling = replace(later, logical_wave=1, wave_services=(('LGKM', 1, 1.),))
        self.assertEqual(replay([([read, consumer, later], 1.)], 1, 1, placement=placement)[0], 100.)
        self.assertEqual(replay([([read, consumer, branch, later], 1.)], 1, 1, placement=placement)[0], 121.)
        self.assertEqual(replay([([read, consumer, branch, sibling], 1.)], 1, 1, placement=placement)[0], 100.)

    def test_shared_hbm_delay_survives_compact_loop_carried_transfer(self):
        cal = SimpleNamespace(cache_knees={}, vmem_store_reload_window=0)
        placement = WavePlacement(4, 1, 1., max_ctas_per_cu=16)
        read = Work(3., {'MEMORY_HBM': 2.}, inputs=(1,), outputs=(2,), reads=True)
        consume = Work(2., inputs=(2,), outputs=(3,))
        loop = Loop([read, consume], 3, ((1, 0, 3, 4),))
        with patch('cost_model_ttgir.core.calendar._LOOP_WORK_BUDGET', 4):
            _, score, _, proof = price_launch(cal, [([loop], 1.)], (2,), 2, 1, None,
                                              placement=placement, allow_feed=False)
        self.assertEqual(score, 18.)  # Three times the shared-port reply (4) and the dependent work (2).
        self.assertEqual(proof['grid_memory_service_ticks']['MEMORY_HBM'], 12.)
        self.assertEqual(proof['replay_choice']['hbm_service_scene'], 'sustained per-CU share')


class SourceBinding(unittest.TestCase):
    def test_translated_template_never_carries_old_address_packets(self):
        p = read_program()
        a, b, explicit = (op for op in p.operations if op.opcode == 'hcug.buffer_load')
        hw = HardwareInference(p, PrimitiveFixture(), {'provenance': {'compiler_buffer_bindings': {'p': {'offset': 16}}}})
        plan = Plan(memory_base='p', issue_packets=[{'register_group': 0, 'width': 4, 'plan': Plan()}],
                    geometry=[{'waves': [{'offset_min': 0}], 'address_ranges': [{'terms': [], 'lower': 0, 'upper': 256}]}])
        first = bind_packets(hw, a, plan, 'buffer_load')
        self.assertTrue(default_cache(b))   # SSA %cg is not a cache attribute.
        self.assertFalse(default_cache(explicit))
        self.assertEqual(first.packets[0][1][0][2], 64)
        translated = PlanTemplate(replace(plan, access_packets=first), ()).instantiate(hw, b, 64, 0)
        self.assertEqual(translated.geometry[0]['address_ranges'][0]['lower'], 64)
        self.assertIsNone(translated.access_packets)
        second = bind_packets(hw, b, translated, 'buffer_load')
        self.assertEqual(second.packets[0][1][0][2], 128)
        self.assertEqual(first.packets[0][1][-1][2] + 64, second.packets[0][1][-1][2])

    def test_intrinsic_reduction_template_is_independent_of_producer_and_launch(self):
        region = ''' <{axis = 0 : i32}> ({
    ^bb0(%x: f32, %y: f32):
      %sum = arith.addf %x, %y : f32
      tt.reduce.return %sum : f32
    }) : (tensor<128xf32, #b>) -> f32
'''
        p = Reader(LAYOUT + ''' tt.func public @fold(%direct: tensor<128xf32, #b>, %narrow: tensor<128xbf16, #b>) {
    %wide = arith.extf %narrow : tensor<128xbf16, #b> to tensor<128xf32, #b>
    %a = "tt.reduce"(%direct)''' + region + '   %b = "tt.reduce"(%wide)' + region + '  tt.return\n }\n}').read()
        a, b = (op for op in p.operations if op.opcode == 'tt.reduce')
        self.assertEqual(b.operands[0].producer.opcode, 'arith.extf')
        cal = PrimitiveFixture()
        for order in ((a, b), (b, a)):
            with execution_scope('fast') as session:
                hw = HardwareInference(p, cal)
                hw.mechanism_facts = {}
                self.assertEqual(physical_mechanism_key(hw, a), physical_mechanism_key(hw, b))
                for i, op in enumerate(order):
                    hw.streaming_packet_view = bool(i)
                    self.assertIsNotNone(hw.plan(op).register_reduce_suffix)
                self.assertEqual(len(session.mechanisms), 1)

    def test_production_source_has_no_reference_scheduler(self):
        self.assertFalse(hasattr(SourceModel, 'regions'))
        self.assertFalse(hasattr(SourceModel, 'analysis_scope'))


class ReadCompletion(unittest.TestCase):
    def test_using_a_read_does_not_make_it_completed_for_an_independent_request(self):
        read = Region('global:a', (((), 0, 64),), True)
        window = CausalReadWindow()
        window.observe(1, (), ('load',), (read, 64, 17))
        window.observe(2, ('load',), ('consumer',))
        self.assertIsNone(window.price(read, ('unrelated',)))
        self.assertIsNone(window.price(Region('global:a'), ('consumer',)))
        self.assertEqual(window.price(read, ('consumer',))['source_read_lines'], [17])


class ReplayBoundary(unittest.TestCase):
    def test_stationary_reads_keep_raw_and_never_use_outstanding_misses(self):
        work = Work(8., {'MEMORY_HBM': 4.}, reads=True, outputs=('new',),
                    wire=Wire(64, 8., read_key=('weight',)))
        kw = dict(read_capacity=128, l2_rate=1. / 64)
        elapsed, hits = replay_streaming_device([([work], 1.)], 3, 1, 1, **kw)
        self.assertEqual(elapsed, 24.)
        self.assertEqual(hits['stationary_read_l2_bytes'], 128)
        self.assertEqual(hits['device_port_work'], {'MEMORY_HBM': 4., 'MEMORY_L2': 2.})
        _, overlapping = replay_streaming_device([([work], 1.)], 2, 1, 2, **kw)
        self.assertEqual(overlapping['stationary_read_l2_bytes'], 0)
        body = [replace(work, inputs=('prev',))]
        loop = Loop(body, 2, (('prev', 'init', 'new', 'last'),))
        _, distinct_iterations = replay_streaming_device([([loop], 1.)], 1, 1, 1,
                                                         expose_loops=True, **kw)
        self.assertEqual(distinct_iterations['stationary_read_l2_bytes'], 0)

    def test_pending_exact_raw_buffer_read_waits_for_shared_fill_and_still_uses_l2(self):
        wire = Wire(64, 8., read_key=('global:weights', (((), 0, 64),)),
                    read_scope=ReadScope.LAUNCH, immutable_l2_bytes=64, report_kind=PLAIN_BUFFER)
        work = Work(8., {'MEMORY_HBM': 4.}, reads=True, outputs=('data',), wire=wire)
        elapsed, proof = replay_streaming_device([([work], 1.)], 2, 1, 2,
                                                read_capacity=256, l2_rate=1. / 64)
        self.assertEqual(proof['exact_pending_fill_waits'], 1)
        self.assertEqual(proof['stationary_read_l2_bytes'], 64)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 4., 'MEMORY_L2': 1.})
        self.assertEqual(elapsed, 16.)  # fill at t=8, then unchanged unmeasured RAW
        _, small = replay_streaming_device([([work], 1.)], 2, 1, 2,
                                           read_capacity=64, l2_rate=1. / 64)
        self.assertNotIn('exact_pending_fill_waits', small)
        self.assertEqual(small['device_port_work'], {'MEMORY_HBM': 8.})

    def test_mixed_cohort_repeat_delivery_uses_fill_gate_without_double_raw(self):
        wire = Wire(128, 8., port_bytes=(('MEMORY_HBM', 64), ('MEMORY_L2', 64)))
        work = Work(8., {'MEMORY_HBM': 4., 'MEMORY_L2': 5.}, reads=True, outputs=('data',), wire=wire)
        before, bp = replay_streaming_device([([work], 1.)], 1, 1, 1)
        after, ap = replay_streaming_device([([replace(work, cache_fill_then_reuse=True)], 1.)], 1, 1, 1)
        self.assertEqual(before, 8.)
        self.assertEqual(after, 13.)  # cold RAW at 8, then exactly 5 port ticks
        self.assertEqual(bp['device_port_work'], ap['device_port_work'])

    def test_loop_invariant_private_read_retains_its_own_cta_fill(self):
        load = Work(8., {'MEMORY_HBM': 4.}, inputs=('prev',), outputs=('next',), reads=True,
                    wire=Wire(64, 8., read_key=('site',), read_scope=ReadScope.CTA))
        loop = Loop([load], 3, (('prev', 'initial', 'next', 'result'),))
        domains = [([loop], 1.)]
        options = dict(expose_loops=True, read_capacity=1024, l2_rate=1. / 64)
        # CTA two takes a fresh cold miss despite using an identical plan.
        # Within each CTA, actual loop-carried readiness proves fill order.
        _, proof = replay_streaming_device(domains, 2, 1, 1, **options)
        self.assertEqual(proof['private_read_l2_bytes'], 256)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 8., 'MEMORY_L2': 4.})
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 5):
            _, grouped = replay_streaming_device(domains, 2, 2, 1, **options)
        self.assertEqual(grouped['identical_cu_replicas'], 2)
        self.assertEqual(grouped.get('private_read_l2_bytes', 0), 0)
        self.assertEqual(grouped['device_port_work'], {'MEMORY_HBM': 24.})

    def test_a_proved_resident_read_waits_for_the_l2_port(self):
        load = Work(8., {'MEMORY_HBM': 4.}, outputs=('done',), reads=True,
                    wire=Wire(64, 8., read_key=('weight',)))
        other = Work(40., {'MEMORY_L2': 40.}, reads=True, wire=Wire(64, 40.))
        reads = [other, load, replace(load, inputs=('done',), outputs=('next',))]
        elapsed, proof = replay_streaming_device([ (reads, 1.) ], 1, 1, 1,
                                                read_capacity=512, l2_rate=1. / 64)
        self.assertEqual(elapsed, 48.)
        self.assertEqual(proof['stationary_read_l2_bytes'], 64)
        self.assertEqual(proof['device_port_work'], {'MEMORY_L2': 41., 'MEMORY_HBM': 4.})

    def test_cold_request_can_enqueue_while_older_same_cta_hit_waits_on_l2(self):
        load = Work(8., {'MEMORY_HBM': 4.}, outputs=('filled',), reads=True,
                    wire=Wire(64, 8., read_key=('weight',)))
        busy_l2 = Work(40., {'MEMORY_L2': 40.}, reads=True, wire=Wire(64, 40.))
        independent = Work(30., {'MEMORY_HBM': 4.}, inputs=('offset',), reads=True, wire=Wire(64, 30.))
        reads = [busy_l2, load, replace(load, inputs=('filled',), outputs=()),
                 Work(12., outputs=('offset',)), independent]
        elapsed, proof = replay_streaming_device([(reads, 1.)], 1, 1, 1,
                                                read_capacity=512, l2_rate=1. / 64)
        self.assertEqual(elapsed, 48.)
        self.assertEqual(proof['device_port_work'], {'MEMORY_L2': 41., 'MEMORY_HBM': 8.})

    def test_one_wave_ctas_share_a_simd_only_when_their_slots_do(self):
        # Four one-wave CTAs issue on four independent SIMDs, with no
        # quarter-duration serialization of the second through fourth CTA.
        work = Work(12., {'VALU': 2.}, issue={'VALU': 8.}, wave_services=(('VALU', 0, 8.),))
        placement = WavePlacement(4, 1, 4.)
        domains = [([work], 1.)]
        self.assertEqual(replay(domains, 4, 4, placement=placement)[0], 12.)
        self.assertEqual(replay(domains, 5, 5, placement=placement)[0], 20.)

    def test_simd_register_fragments_cannot_admit_another_wave(self):
        allocated = {'num_waves': 1, 'vgpr': 200, 'shared_bytes': 0}
        self.assertEqual(GFX936.occupancy(allocated), 15)
        self.assertEqual(GFX936.balanced_occupancy(allocated), 12)
        four_wave = dict(allocated, num_waves=4, shared_bytes=32 * 1024)
        self.assertEqual(GFX936.balanced_occupancy(four_wave), 2)

    def test_first_available_cu_refills_without_quota_on_slower_cu(self):
        domains = [([Work(latency, {'MEMORY_HBM': 1.}, reads=True)], 1. / 3)
                   for latency in (20., 2., 10.)]
        elapsed, proof = replay_streaming_device(domains, 3, 2, 1)
        self.assertEqual(elapsed, 20.)
        self.assertEqual(proof['scheduled_ctas'], 3)

    def test_steady_launch_population_does_not_depend_on_instruction_count(self):
        from cost_model_ttgir.core.dispatch import WavePlacement
        limits = WavePlacement(4, 4, 4., max_ctas_per_cu=2)
        thin = [Work(9., {'MEMORY_HBM': 8.}, reads=True)]
        wide = [Work(5., {'VALU': 2.}), Work(2., {'MEMORY_HBM': 4.}, reads=True),
                Work(3., {'MEMORY_HBM': 4.}, reads=True)]
        facts = [replay_streaming_device([(nodes, 1.)], 32, 8, resident,
                                         placement=limits)[1]
                 for nodes, resident in ((thin, 1), (wide, 2))]
        self.assertEqual([x['identical_cu_replicas'] for x in facts], [4, 4])
        self.assertEqual([x['scheduled_ctas'] for x in facts], [32, 32])
        self.assertEqual([x['device_port_work']['MEMORY_HBM'] for x in facts], [256., 256.])
        _, exact = replay_streaming_device([(wide, 1.)], 16, 8, 1, placement=limits)
        self.assertNotIn('identical_cu_replicas', exact)

    def test_refill_grouping_preserves_class_integrality_and_an_independent_issuer(self):
        from cost_model_ttgir.core.calendar import launch_window_replicas
        # Physical 80 CUs, 16 slots each. A regular large grid can keep
        # every CU occupied without requiring 80 independent CPU calendars.
        self.assertEqual(launch_window_replicas((2048,), 80, 16), 16)
        self.assertEqual(launch_window_replicas((2047, 1), 80, 16), 1)
        self.assertEqual(launch_window_replicas((1920, 128), 80, 16), 16)
        self.assertEqual(launch_window_replicas((1600,), 80, 16), 40)
        self.assertEqual(launch_window_replicas((1280,), 80, 16), 1)

    def test_identical_cu_replicas_charge_and_return_each_request(self):
        work = Work(10., {'MEMORY_HBM': 4.}, reads=True)
        domains = [([work], 1.)]
        baseline, _ = replay_streaming_device(domains, 8, 8, 1)
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 8):
            elapsed, proof = replay_streaming_device(domains, 8, 8, 1)
        self.assertEqual(elapsed, baseline)
        self.assertEqual(elapsed, 38.)
        self.assertEqual(proof['mode'], 'replicated_device_ports')
        self.assertEqual(proof['scheduled_ctas'], 8)
        self.assertLessEqual(proof['replayed_dispatch_events'], 8)

    def test_packet_events_cannot_change_replica_count_or_drop_device_work(self):
        def memory_work(packets):
            return [Work(3., {'MEMORY_HBM': 16. / packets}, reads=True) for _ in range(packets)]

        base = [(memory_work(1), 1.)]
        packets = [(memory_work(3), 1.)]
        overflow = [(memory_work(8), 1.)]
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 24):
            duration, coarse = replay_streaming_device(base, 8, 8, 1)
            _, fine = replay_streaming_device(packets, 8, 8, 1, coarse_domains=base)
            limit, fallback = replay_streaming_device(overflow, 8, 8, 1, coarse_domains=base)
            _, retained = replay_streaming_device(overflow, 8, 8, 1, coarse_domains=base,
                                                  without_wave_values=packets)
        self.assertGreater(fine['replayed_dispatch_events'], coarse['replayed_dispatch_events'])
        self.assertEqual(fine['mode'], 'streaming_device_ports')
        self.assertEqual(fine['scheduled_ctas'], 8)
        self.assertAlmostEqual(fine['device_port_work']['MEMORY_HBM'], 128.)
        self.assertEqual(fallback['mode'], fine['mode'])
        self.assertIn('device_packet_fallback', fallback)
        self.assertEqual(fallback['device_port_work'], coarse['device_port_work'])
        self.assertEqual(limit, duration)
        self.assertEqual(retained['replay_graph_detail'], 'packets')
        self.assertEqual(retained['replayed_dispatch_events'], fine['replayed_dispatch_events'])
        self.assertEqual(retained['device_port_work'], fine['device_port_work'])

    def test_known_loop_can_overlap_requests_from_initial_residents(self):
        body = [Work(5., {'MEMORY_HBM': 4.}, inputs=('prev',), outputs=('next',), reads=True)]
        chain = [Loop(body, 2, (('prev', 'seed', 'next', 'sum'),)),
                 Work(2., inputs=('sum',))]
        # Two resident CTAs issue at 0, 4, 8 and 12. The last one then
        # waits five for its own load and two for the carried-use tail.
        elapsed, proof = replay_streaming_device([(chain, 1.)], 2, 1, 2, expose_loops=True)
        self.assertEqual(elapsed, 19.)
        self.assertEqual(proof['expanded_iterations'], 2)
        with patch('cost_model_ttgir.core.calendar._LOOP_WORK_BUDGET', 2):
            elapsed, proof = replay_streaming_device([(chain, 1.)], 2, 1, 2, expose_loops=True)
        self.assertIsNone(elapsed)
        self.assertIn('opaque control', proof['reason'])

    def test_joint_replay_even_when_independent_hbm_bound_is_smaller(self):
        chain = [Work(10., outputs=('ready',)),
                 Work(5., {'MEMORY_HBM': 4.}, inputs=('ready',), reads=True)]
        cal = SimpleNamespace(cache_knees={}, contract=GFX936)
        for rate in (None, {'ticks': 4.}):
            nodes = chain[:1] + [replace(chain[1], stream_feed=rate)]
            _, score, _, proof = price_launch(cal, [(nodes, 1.)], (4,), 2, 1, None)
            self.assertEqual(proof['local_replay_ticks'], 30.)
            self.assertEqual(proof['grid_memory_service_ticks']['MEMORY_HBM'], 16.)
            self.assertEqual(proof['source_device_replay']['mode'], 'streaming_device_ports')
            self.assertEqual(score, 34.)

    def test_bounded_cohorts_preserve_launch_counts_and_joint_service(self):
        a = [Work(5., {'MEMORY_HBM': 4.}, reads=True)]
        b = [Work(6., {'MEMORY_HBM': 6.}, reads=True)]
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 80):
            cost, proof = replay_streaming_device([(a, .9), (b, .1)], 100, 2, 1, allow_cohorts=True)
        self.assertIsNotNone(cost)
        self.assertEqual(proof['mode'], 'drained_streaming_device_cohorts')
        self.assertEqual(proof['launch_classes'], [90, 10])
        self.assertEqual(proof['scheduled_ctas'], 100)
        self.assertLessEqual(proof['replayed_dispatch_events'], 80)
        self.assertGreaterEqual(cost, 420.)

    def test_repeated_full_cohort_fits_without_a_phantom_remainder(self):
        placement = WavePlacement(4, 1, 4., max_ctas_per_cu=16)
        a = [Work(5., {'MEMORY_HBM': 4.}, reads=True)]
        b = [Work(8., {'MEMORY_HBM': 7.}, reads=True)]
        domains = [(a, .75), (b, .25)]
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 96):
            cost, proof = replay_streaming_device(domains, 128, 8, 4,
                                                 allow_cohorts=True, placement=placement)
        self.assertEqual(proof['mode'], 'drained_streaming_device_cohorts')
        self.assertEqual(proof['cohort_classes'], (((24, 8), 4),))
        self.assertEqual(proof['scheduled_ctas'], 128)
        self.assertEqual(proof['reference_replay_events'], 96)
        self.assertEqual(proof['device_port_work']['MEMORY_HBM'], 608.)
        self.assertGreaterEqual(cost, 608.)
        # An actual admission budget shortfall must not fake residency.
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 95):
            cost, proof = replay_streaming_device(domains, 128, 8, 4,
                                                 allow_cohorts=True, placement=placement)
        self.assertIsNone(cost)
        self.assertEqual(proof['reason_code'], 'event_budget')

    def test_full_device_refill_retime_keeps_the_paid_byte_floor(self):
        cal = SimpleNamespace(cache_knees={}, contract=GFX936)
        domains = [([Work(20., {'MEMORY_HBM': 4.}, reads=True)], 1.)]
        placement = WavePlacement(4, 1, 1.)
        device = {'mode': 'streaming_device_ports', 'scheduled_ctas': 4,
                  'expanded_iterations': 0, 'overlapped_cold_read_responses': 4}
        # Isolate composition from the synthetic calendar. A witnessed RAW
        # retime disposes of the old cold dependency clock, not its bytes.
        target = 'cost_model_ttgir.core.source_launch.device_stream'
        for mode, reads, expected in (('streaming_device_ports', 4, 16.),
                                      ('streaming_device_ports', 0, 40.),
                                      ('drained_streaming_device_cohorts', 4, 40.)):
            with self.subTest(mode=mode, reads=reads), patch(target, return_value=(12., dict(
                    device, mode=mode, overlapped_cold_read_responses=reads))):
                _, elapsed, _, proof = price_launch(cal, domains, (4,), 2, 1, None, placement=placement)
                self.assertEqual(elapsed, expected)
                self.assertEqual(proof['grid_memory_service_ticks']['MEMORY_HBM'], 16.)

    def test_replacement_cannot_drop_effects_outputs_or_port_work(self):
        load = Work(10., {'MEMORY_HBM': 4.}, outputs=('whole',), reads=True, memory='buffer')
        self.assertIsNone(proved_expansion(load, (replace(load, reads=False),), 'bad'))
        self.assertIsNone(proved_expansion(load, (replace(load, outputs=('half',)),), 'bad'))
        self.assertIsNone(proved_expansion(load, (replace(load, services={'MEMORY_HBM': 3.}),), 'bad'))
        self.assertIsNone(proved_expansion(load, (replace(load, inputs=('missing',)),), 'bad'))
        self.assertIsNotNone(proved_expansion(load, (load,), 'same'))
