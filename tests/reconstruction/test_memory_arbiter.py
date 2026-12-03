"""Aggregate HBM admission keeps in-CU order and physical work accounting."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.memory_arbiter import FairMemoryQueue, ConcurrentIngress
from cost_model_ttgir.core.algebra import Flow, Work
from cost_model_ttgir.core.calendar import (
    admission_groups, balanced_refill_population, can_reuse_or_retime, prebind_request, replay, replay_streaming_device,
)
from cost_model_ttgir.core.dispatch import WavePlacement


class MemoryArbiterTests(unittest.TestCase):
    def test_payload_size_changes_order_across_issuers_not_within_one_issuer(self):
        queue = FairMemoryQueue(lambda req: req[0], lambda req: req[1])
        large = (0, 10., 'large')
        same = (0, 1., 'same CU')
        independent = (1, 4., 'other CU')
        for req in (large, same, independent):
            queue.append(req)
        self.assertEqual(queue.popleft(), independent)
        queue.resolve(True)
        self.assertEqual(queue.popleft(), large)
        queue.resolve(True)
        self.assertEqual(queue.popleft(), same)
        queue.resolve(True)
        self.assertFalse(queue)
        self.assertEqual(queue.finish, {0: 11., 1: 4.})

    def test_pending_fill_retarget_and_port_retry_do_not_spend_hbm_work(self):
        queue = FairMemoryQueue(lambda req: req[0], lambda req: req[1])
        shared = (0, 1., 'shared fill race')
        local = (0, 2., 'same CU')
        other = (1, 3., 'different CU')
        for req in (shared, local, other):
            queue.append(req)
        self.assertEqual(queue.popleft(), shared)
        queue.appendleft(shared)
        queue.resolve(False)
        self.assertEqual(queue.popleft(), shared)
        queue.resolve(False)  # the other issuer's existing L2 fill won
        self.assertFalse(queue.finish)
        self.assertEqual(queue.popleft(), local)
        queue.resolve(True)
        self.assertEqual(queue.popleft(), other)
        queue.resolve(True)
        self.assertEqual(queue.finish, {0: 2., 1: 3.})

    def test_issuer_arbitration_does_not_require_a_shared_cache_fill(self):
        read = Work(15., {'MEMORY_HBM': 6.}, reads=True, outputs=('ready',))
        write = Work(20., {'MEMORY_HBM': 7.}, ('ready',), writes=True)
        domains = [([read, write], 1.)]
        _, base = replay_streaming_device(domains, 8, 4, 2)
        _, fair = replay_streaming_device(domains, 8, 4, 2, fair_hbm_ingress=True)
        self.assertNotIn('hbm_ingress', base)
        self.assertIn('hbm_ingress', fair)
        self.assertEqual(fair['scheduled_ctas'], 8)
        self.assertEqual(fair['device_port_work'], {'MEMORY_HBM': 104.})
        self.assertEqual(fair['device_port_work'], base['device_port_work'])


class ConcurrentIngressTests(unittest.TestCase):
    def test_same_wave_revisits_its_simd_after_a_full_cu_rotation(self):
        place = WavePlacement(4, 2, 2., wave_dispatch_quantum=1., shared_scalar_issue=True)
        read = Work(1., {'VMEM': 1.}, logical_wave=0, wave_services=(('VMEM', 0, 1.),))
        alu = Work(1., {'VALU': 1.}, logical_wave=0, wave_services=(('VALU', 0, 1.),))
        sibling = replace(alu, logical_wave=1, wave_services=(('VALU', 1, 1.),))
        self.assertEqual(replay([([read, alu], 1.)], 1, 1, placement=place)[0], 5.)
        self.assertEqual(replay([([read, sibling], 1.)], 1, 1, placement=place)[0], 1.)

    def test_scalar_and_memory_dispatch_can_overlap_on_distinct_waves(self):
        place = WavePlacement(4, 8, 4., wave_dispatch_quantum=1., shared_scalar_issue=True)
        scalar = Work(1., {'SALU': 1.}, logical_wave=0, wave_services=(('SALU', 0, 1.),))
        read = Work(1., {'VMEM': 1.}, logical_wave=4, wave_services=(('VMEM', 4, 1.),))
        same = replace(read, logical_wave=0, wave_services=(('VMEM', 0, 1.),))
        self.assertEqual(replay([([scalar, read], 1.)], 1, 1, placement=place)[0], 1.)
        self.assertEqual(replay([([scalar, same], 1.)], 1, 1, placement=place)[0], 5.)

    def test_scalar_burst_result_waits_for_each_revisit(self):
        place = WavePlacement(4, 1, 1., wave_dispatch_quantum=1., shared_scalar_issue=True)
        scalar = Work(3., {'SALU': 3.}, logical_wave=0, wave_services=(('SALU', 0, 3.),),
                      scalar_instructions=3)
        read = Work(1., {'VMEM': 1.}, logical_wave=0, wave_services=(('VMEM', 0, 1.),))
        self.assertEqual(replay([([scalar], 1.)], 1, 1, placement=place)[0], 9.)
        self.assertEqual(replay([([scalar, read], 1.)], 1, 1, placement=place)[0], 13.)

    def test_cold_reply_can_have_delivery_with_no_resident_read_identity(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        wire = Wire(64, 60.).with_buffer_reply(PLAIN_BUFFER, 20., 12.)
        request = prebind_request('MEMORY_HBM', 12., wire, 1, 0, True, 1./64., frozenset())
        self.assertEqual(request.cold_return_after_transport, 20.)
        self.assertIsNone(request.read_token)
        self.assertIsNone(request.hot)
        self.assertFalse(request.join_pending)

    def test_scalar_issue_service_is_shared_by_the_cu(self):
        place = WavePlacement(4, 2, 4., wave_dispatch_quantum=1., shared_scalar_issue=True)
        lanes = place.lanes((('SALU', 0, 1.), ('SALU', 1, 1.),
                             ('VALU', 0, 4.), ('VALU', 1, 4.)))
        self.assertEqual(dict(place.ports({'SALU': .5, 'VALU': 2.}, lanes)),
                         {'SALU': 2., ('VALU', 0): 4., ('VALU', 1): 4.})
        self.assertEqual(place.ports({'SALU': .5}, {}), (('SALU', 2.),))
        self.assertEqual(place.issue_floor({'SALU': 1., 'VALU': 4.}, lanes),
                         {'SALU': 2., 'VALU': 4.})
        groups = admission_groups({'VMEM': 2.}, place,
                                  place.lanes((('VMEM', 0, 4.), ('VMEM', 1, 4.))), (0, 1))
        self.assertEqual(groups, (((('VMEM', 0), 4.), ('DISPATCH_VMEM', 1.)),
                                  ((('VMEM', 1), 4.), ('DISPATCH_VMEM', 1.))))

    def test_void_guard_keeps_active_path_and_branch_clock(self):
        guard = Work(5., {'SALU': 1.}, in_order=True, gate=True)
        write = Work(3., {'MEMORY_HBM': 1.}, writes=True)
        flow = Flow((('guard', [guard], ()), ('bypass', [], ('guard',)),
                     ('active', [write], ('guard',))))
        score, proof = replay([([flow], 1.)], 4, 2)
        reference, _ = replay([([guard, write], 1.)], 4, 2)
        self.assertEqual(score, reference)
        self.assertEqual(proof['opaque_control_scopes'], 0)
        alternative = replace(flow, blocks=(flow.blocks[0], ('other', [write], ('guard',)), flow.blocks[2]))
        _, proof = replay([([alternative], 1.)], 4, 2)
        self.assertEqual(proof['opaque_control_scopes'], 1)
        score, _ = replay_streaming_device([([flow], 1.)], 4, 4, 1, fair_hbm_ingress=True)
        self.assertIsNone(score)

    def test_store_ack_overlaps_backing_but_does_not_publish_early(self):
        from cost_model_ttgir.core.source_cache_replay import Wire

        work = Work(10., {'VMEM': 1., 'MEMORY_HBM': 4.}, writes=True, wire=Wire(64, 10.))
        args = dict(blocks=4, compute_units=4, resident=1, fair_hbm_ingress=True)
        elapsed, _ = replay_streaming_device([([work], 1.)], **args)
        overlapped, proof = replay_streaming_device([([replace(work, vmem_store_ack=True)], 1.)], **args)
        self.assertEqual(elapsed, 22.)
        self.assertEqual(overlapped, 16.)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 16.})

    def test_budgeted_first_window_preserves_all_physical_requests(self):
        place = WavePlacement(4, 1, 1., max_ctas_per_cu=2)
        write = Work(3., {'MEMORY_HBM': 1.}, writes=True)
        args = dict(placement=place, fair_hbm_ingress=True, allow_cohorts=True)
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 24):
            score, proof = replay_streaming_device([([write], 1.)], 14, 8, 2, **args)
        self.assertGreaterEqual(score, 14.)
        self.assertEqual(proof['balanced_cu_refill_groups'], ((2, 1), (6, 2)))
        self.assertEqual(proof['scheduled_ctas'], 14)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 14.})
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 24):
            score, proof = replay_streaming_device([([write], 1.)], 14, 8, 2, allow_cu_share=True, **args)
        self.assertIsNone(score)
        self.assertEqual(proof['reason_code'], 'per_cu_share')
        self.assertEqual(proof['balanced_cu_refill_groups'], ((2, 1), (6, 2)))

    def test_share_clock_requires_no_potential_reuse_or_cold_retiming(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        wire = Wire(64, 100., read_key='private', read_scope=ReadScope.CTA)
        bind = lambda raw: prebind_request('MEMORY_HBM', 12., raw, 1, 0, True, 1./64., frozenset())
        private = bind(wire)
        self.assertFalse(can_reuse_or_retime(((private,),)))
        self.assertTrue(can_reuse_or_retime(((private, private),)))
        self.assertTrue(can_reuse_or_retime(((bind(replace(wire, read_scope=ReadScope.LAUNCH)),),)))
        self.assertTrue(can_reuse_or_retime(((bind(wire.with_buffer_reply(PLAIN_BUFFER, 30., 12.)),),)))

    def test_unequal_groups_arbitrate_by_physical_cu_not_virtual_actor(self):
        channel = ConcurrentIngress((3, 1))
        channel.enqueue(0., 0, 4., 'three CUs')
        channel.enqueue(0., 1, 2., 'one CU')
        self.assertEqual(channel.complete(), (8., 'one CU'))
        self.assertEqual(channel.complete(), (14., 'three CUs'))
        self.assertFalse(channel)

    def test_balanced_refill_conserves_physical_ctas_and_hbm_work(self):
        place = WavePlacement(4, 1, 1., max_ctas_per_cu=2)
        work = Work(3., {'MEMORY_HBM': 1.}, writes=True)
        domains = [([work], 1.)]
        score, detail = replay_streaming_device(domains, 30, 8, 2, placement=place, fair_hbm_ingress=True)
        self.assertGreaterEqual(score, 30.)
        self.assertEqual(detail['balanced_cu_refill_groups'], ((2, 3), (6, 4)))
        self.assertEqual(detail['active_cus'], 8)
        self.assertEqual(detail['scheduled_ctas'], 30)
        self.assertEqual(detail['device_port_work'], {'MEMORY_HBM': 30.})
        self.assertLess(detail['reference_replay_events'], detail['reference_dispatch_events'] // 2)
        self.assertIsNone(balanced_refill_population([12, 18], 8, 2, 2))
        self.assertIsNone(balanced_refill_population([14], 8, 2, 2))

    def test_calibrated_l2_intake_preserves_uniform_refills(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        place = WavePlacement(4, 1, 1., max_ctas_per_cu=2)
        wire = Wire(64, 8., read_key=('global:weights', (((), 0, 64),)), read_scope=ReadScope.LAUNCH,
                    immutable_l2_bytes=64, l2_feed_ticks=.5)
        work = Work(8., {'MEMORY_HBM': 3.}, reads=True, wire=wire)
        _, detail = replay_streaming_device([([work], 1.)], 30, 8, 2, placement=place,
                                            read_capacity=4096, l2_rate=.25, fair_hbm_ingress=True)
        self.assertEqual(detail['identical_cu_replicas'], 2)
        self.assertNotIn('balanced_cu_refill_groups', detail)
        self.assertIn('paced L2', detail['balanced_refill_unavailable'])
        self.assertGreater(detail['buffer_l2_feed_ticks'], 0.)
        self.assertEqual(detail['scheduled_ctas'], 30)
        private = replace(work, wire=replace(wire, read_scope=ReadScope.CTA))
        _, detail = replay_streaming_device([([private], 1.)], 30, 8, 2, placement=place,
                                            read_capacity=4096, l2_rate=.25, fair_hbm_ingress=True)
        self.assertEqual(detail['balanced_cu_refill_groups'], ((2, 3), (6, 4)))
        self.assertNotIn('balanced_refill_unavailable', detail)

    def test_balanced_drains_preserve_the_two_physical_population_totals(self):
        place = WavePlacement(4, 1, 1., max_ctas_per_cu=2)
        domains = [([Work(3., {'MEMORY_HBM': 1.}, writes=True)], 1.)]
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 54):
            _, detail = replay_streaming_device(domains, 218, 20, 2, allow_cohorts=True,
                                                placement=place, fair_hbm_ingress=True)
        self.assertEqual(detail['balanced_cu_refill_groups'], ((2, 10), (18, 11)))
        self.assertEqual(detail['mode'], 'drained_streaming_device_cohorts')
        self.assertEqual(detail['active_cus'], 20)
        self.assertEqual(detail['scheduled_ctas'], 218)
        self.assertEqual(detail['device_port_work'], {'MEMORY_HBM': 218.})
        self.assertLessEqual(detail['reference_replay_events'], 54)

    def test_new_issuer_shares_remaining_service_not_the_completed_prefix(self):
        channel = ConcurrentIngress()
        channel.enqueue(0., 0, 10., 'long')
        channel.enqueue(2., 1, 3., 'short')
        channel.enqueue(3., 0, 1., 'next same CU')
        self.assertEqual(channel.complete(), (8., 'short'))
        self.assertEqual(channel.complete(), (13., 'long'))
        self.assertEqual(channel.complete(), (14., 'next same CU'))
        self.assertFalse(channel)
        channel.enqueue(100., 0, 1., 'after idle')
        self.assertEqual(channel.complete(), (101., 'after idle'))

    def test_cu_streaming_returns_after_charged_work_and_preserves_port_total(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        work = Work(10., {'VMEM': 1., 'MEMORY_HBM': 4.}, reads=True, outputs=(1,), wire=Wire(64, 10.))
        output, p = replay_streaming_device([([work], 1.)], 4, 4, 1, fair_hbm_ingress=True)
        self.assertEqual(output, 22.)  # 4*4 backing, then 10 - 4 delivery
        self.assertEqual(p['device_port_work'], {'MEMORY_HBM': 16.})
        self.assertEqual(p['scheduled_ctas'], 4)
        self.assertIn('concurrent', p['hbm_ingress'])

    def test_private_raw_read_joins_actual_byte_completion_and_idle_raw(self):
        from cost_model_ttgir.core.dispatch import WavePlacement
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        wire = Wire(64, 100., read_key='private', read_scope=ReadScope.CTA,
                    report_kind=PLAIN_BUFFER, l2_reply_ticks=30., cold_delivery_ticks=30.)
        read = Work(100., {'VMEM': 1., 'MEMORY_HBM': 12.}, outputs=(1,), reads=True, wire=wire)
        kwargs = dict(placement=WavePlacement(4, 1, 1.), read_capacity=4096,
                      l2_rate=1./64., fair_hbm_ingress=True)

        early, _ = replay_streaming_device([([read], 1.)], 4, 4, 1, **kwargs)
        self.assertEqual(early, 100.)  # 48 byte ticks + 30 does not lower idle RAW
        slow, p = replay_streaming_device([([read], 1.)], 8, 8, 1, **kwargs)
        self.assertEqual(slow, 126.)  # 96 byte ticks + 30 is now critical
        self.assertEqual(p['overlapped_cold_read_responses'], 8)
        self.assertEqual(p['device_port_work'], {'MEMORY_HBM': 96.})
        self.assertEqual(p['l2_response_retimed_reads'], 0)  # no implicit cross-CTA cache hit

        unproved = replace(read, wire=replace(wire, cold_delivery_ticks=None))
        old, _ = replay_streaming_device([([unproved], 1.)], 8, 8, 1, **kwargs)
        self.assertEqual(old, 184.)
        opaque = replace(read, wire=replace(wire, report_kind=''))
        self.assertEqual(replay_streaming_device([([opaque], 1.)], 8, 8, 1, **kwargs)[0], old)

        hit = replace(read, inputs=(1,), outputs=(2,))
        second, p = replay_streaming_device([([read, hit], 1.)], 4, 4, 1, **kwargs)
        self.assertEqual(second, 133.)  # completed first raw at t=100, then four L2 admissions
        self.assertEqual(p['device_port_work'], {'MEMORY_HBM': 48., 'MEMORY_L2': 4.})
        self.assertEqual(p['l2_response_retimed_reads'], 4)

    def test_shared_immutable_fill_does_not_change_transport_arbitration(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        wire = Wire(64, 10., read_key=('global:weights', (((), 0, 64),)),
                    read_scope=ReadScope.LAUNCH, immutable_l2_bytes=64, report_kind=PLAIN_BUFFER)
        read = Work(10., {'VMEM': 1., 'MEMORY_HBM': 4.}, reads=True, outputs=(1,), wire=wire)
        # There are still four VMEM returns. Only one request fills the
        # identical immutable lines; waiters pay L2 after publication.
        args = dict(read_capacity=4096, l2_rate=1./64., fair_hbm_ingress=True)
        elapsed, proof = replay_streaming_device([([read], 1.)], 4, 4, 1, **args)
        self.assertGreaterEqual(elapsed, 13.)
        self.assertEqual(proof['exact_pending_fill_waits'], 3)
        self.assertEqual(proof['scheduled_ctas'], 4)
        self.assertIn('concurrent', proof['hbm_ingress'])
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 4., 'MEMORY_L2': 3.})
        # Without retained capacity, the bytes must actually use HBM.
        small = dict(args, read_capacity=64)
        _, proof = replay_streaming_device([([read], 1.)], 4, 4, 1, **small)
        self.assertNotIn('exact_pending_fill_waits', proof)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 16.})

    def test_replicated_cold_return_anchors_after_transport_of_all_cus(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        wire = Wire(64, 100., read_key='immutable', read_scope=ReadScope.LAUNCH)
        wire = wire.with_buffer_reply(PLAIN_BUFFER, 30., 12.)
        read = Work(100., {'VMEM': 1., 'MEMORY_HBM': 12.}, outputs=(1,), reads=True, wire=wire)
        old = replace(read, wire=replace(wire, cold_delivery_ticks=None))
        place = WavePlacement(4, 1, 1., max_ctas_per_cu=2)
        args = dict(placement=place, read_capacity=1, l2_rate=1./64., fair_hbm_ingress=True,
                    allow_cohorts=True)
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 32):
            elapsed, proof = replay_streaming_device([([read], 1.)], 14, 8, 2, **args)
            reference, _ = replay_streaming_device([([old], 1.)], 14, 8, 2, **args)
        self.assertLess(elapsed, reference)
        self.assertGreaterEqual(elapsed, 14 * 12. + 30.)
        self.assertGreater(proof['overlapped_cold_read_responses'], 0)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 168.})

    def test_private_affine_fills_wait_only_in_the_same_cta(self):
        from cost_model_ttgir.core.source_cache_replay import Wire
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_relative_reads import PrivateReadProjection
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        line = (((('program_id:0', 64),), 0, 64),)
        wire = Wire(64, 100., read_key='representative', read_scope=ReadScope.CTA,
                    report_kind=PLAIN_BUFFER, private_projection=PrivateReadProjection('global:in', line, 64, ()))
        read = Work(100., {'VMEM': 1., 'MEMORY_HBM': 4.}, reads=True, outputs=(1,), wire=wire)
        duplicate = replace(read, outputs=(2,))
        args = dict(read_capacity=4096, l2_rate=1./64., fair_hbm_ingress=True)
        _, proof = replay_streaming_device([([read, duplicate], 1.)], 4, 4, 1, **args)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 16., 'MEMORY_L2': 4.})
        self.assertEqual(proof['exact_pending_fill_waits'], 4)
        unprojected = replace(wire, private_projection=None)
        _, proof = replay_streaming_device([([replace(read, wire=unprojected),
                                               replace(duplicate, wire=unprojected)], 1.)], 4, 4, 1, **args)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 32.})
        self.assertNotIn('exact_pending_fill_waits', proof)
