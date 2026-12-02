"""Aggregate HBM admission keeps in-CU order and physical work accounting."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.memory_arbiter import FairMemoryQueue, ConcurrentIngress
from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import balanced_refill_population, replay_streaming_device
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
