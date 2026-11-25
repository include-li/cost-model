"""Aggregate HBM admission keeps in-CU order and physical work accounting."""
import unittest

from cost_model_mix.core.memory_arbiter import FairMemoryQueue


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
