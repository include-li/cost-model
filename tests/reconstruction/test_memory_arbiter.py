"""Aggregate HBM admission keeps in-CU order and physical work accounting."""
import unittest

from cost_model_mix.core.memory_arbiter import FairMemoryQueue, ConcurrentIngress
from cost_model_mix.core.algebra import Work
from cost_model_mix.core.calendar import replay_streaming_device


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
        from cost_model_mix.core.source_cache_replay import Wire
        work = Work(10., {'VMEM': 1., 'MEMORY_HBM': 4.}, reads=True, outputs=(1,), wire=Wire(64, 10.))
        output, p = replay_streaming_device([([work], 1.)], 4, 4, 1, fair_hbm_ingress=True)
        self.assertEqual(output, 22.)  # 4*4 backing, then 10 - 4 delivery
        self.assertEqual(p['device_port_work'], {'MEMORY_HBM': 16.})
        self.assertEqual(p['scheduled_ctas'], 4)
        self.assertIn('concurrent', p['hbm_ingress'])
