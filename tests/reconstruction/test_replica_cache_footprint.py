"""One immutable line may fill before all physical replica requests return."""
import unittest

from cost_model_ttgir.core.calendar import _replay_device_graphs
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_read_reuse import ReadScope, immutable_footprint_bound


class ReplicaCacheTests(unittest.TestCase):
    def replay(self, *, bound=128, scope=ReadScope.LAUNCH, capacity=4096, tail=27.):
        # Two virtual CTAs at t=0. Each stands for three CUs. The first
        # HBM group serves requests at 0, 10, 20. At t=30 the second
        # group can observe the first return (27), not the last (47).
        graph = ([[(1, 0.)], [(2, tail)], []], [0, 1, 1], [(), (('MEMORY_HBM', 10.),), ()])
        wire = Wire(64, tail, read_key='immutable', read_scope=scope, immutable_l2_bytes=bound)
        return _replay_device_graphs([[graph]], [2], 2, 1, 0, [{1: wire}],
                                     read_capacity=capacity, l2_rate=1./64., replicas=3)

    def test_first_shared_fill_becomes_visible_before_the_last_cta_return(self):
        complete, proof = self.replay()
        self.assertEqual(proof['stationary_read_l2_bytes'], 192)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 30., 'MEMORY_L2': 3.})
        self.assertEqual(proof['replica_read_fill_events'], 1)
        self.assertEqual(proof['replica_read_footprint_bytes_saved'], 128)
        self.assertGreaterEqual(complete, 47.)  # do not advance the first SSA join
        self.assertEqual(self.replay(bound=0)[1]['device_port_work'], {'MEMORY_HBM': 60.})
        self.assertEqual(self.replay(scope=ReadScope.CTA)[1]['device_port_work'], {'MEMORY_HBM': 60.})

    def test_no_credit_before_fill_or_when_distinct_line_budget_is_exhausted(self):
        self.assertEqual(self.replay(tail=35.)[1]['stationary_read_l2_bytes'], 0)
        self.assertEqual(self.replay(capacity=127)[1]['stationary_read_l2_bytes'], 0)
        # One certified common footprint is 128B. Two transfers of it do
        # not require two disjoint allocations in the fixed set certificate.
        self.assertEqual(self.replay(capacity=255)[1]['distinct_residency_l2_bytes'], 192)
        self.assertEqual(self.replay(capacity=256)[1]['stationary_read_l2_bytes'], 192)

    def test_byte_ceiling_covers_unknown_base_phase_and_misalignment(self):
        self.assertEqual(immutable_footprint_bound(None), 0)
        self.assertEqual(immutable_footprint_bound(('line', 0)), 0)
        self.assertEqual(immutable_footprint_bound(('global:g', (((), 0, 1),))), 64)
        self.assertEqual(immutable_footprint_bound(('global:g', (((), 0, 64),))), 128)
        self.assertEqual(immutable_footprint_bound(('global:g', (((), 0, 65), ((), 128, 193)))), 256)
