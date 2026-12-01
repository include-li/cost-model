"""Independent cache-pressure proof: repeated transfers are not new lines."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import replay_streaming_device
from cost_model_ttgir.core.source_cache_replay import Wire, common_line_budget, common_line_key
from cost_model_ttgir.core.source_read_reuse import ReadScope


def read(key, lhs, rhs, *, common=True, bound=64):
    wire = Wire(64, 8., read_key=key, read_scope=ReadScope.LAUNCH if common else ReadScope.CTA,
                immutable_l2_bytes=64 if common else 0, l2_line_bound=bound)
    return Work(8., {'MEMORY_HBM': 4.}, inputs=(lhs,), outputs=(rhs,), reads=True, wire=wire)


class DistinctResidencyTests(unittest.TestCase):
    def replay(self, final=True, unknown=None, *, capacity=256):
        nodes = [read('static-A', 'initial', 0)]
        for i in range(8):
            nodes.append(read('static-B', i, i + 1))
        position = 8
        if unknown is not None:
            region = Wire(64, 8., l2_line_bound=unknown)
            nodes.append(Work(8., {'MEMORY_HBM': 4.}, inputs=(position,), outputs=(position + 1,), writes=True, wire=region))
            position += 1
        if final:
            nodes.append(read('static-A', position, 'end'))
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 16):
            return replay_streaming_device([(nodes, 1.)], 2, 2, 1, read_capacity=capacity, l2_rate=1./64.)

    def test_whole_common_set_reserves_lines_not_a_access_count(self):
        _, proof = self.replay()
        self.assertEqual(proof['resident_common_lines_reserved_bytes'], 128)
        self.assertEqual(proof['distinct_residency_l2_bytes'], 128)
        # There are still two physical requests for every hot/cold group.
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 16., 'MEMORY_L2': 16.})

    def test_all_unknown_lines_by_replica_still_pollute_and_unbound_declines(self):
        _, missing = self.replay(unknown=0)
        self.assertNotIn('resident_common_lines_reserved_bytes', missing)
        _, pressure = self.replay(unknown=128)
        self.assertEqual(pressure['resident_common_lines_reserved_bytes'], 128)
        self.assertEqual(pressure['distinct_residency_l2_bytes'], 0)
        _, no_room = self.replay(capacity=128)
        self.assertNotIn('resident_common_lines_reserved_bytes', no_room)

    def test_sample_id_collision_does_not_turn_a_private_row_into_common(self):
        shared = read('same-numeric-identity', 0, 1).wire
        private = replace(shared, read_scope=ReadScope.CTA, l2_line_bound=128)
        self.assertIsNone(common_line_key(private))
        self.assertEqual(common_line_budget([{0: shared, 1: private}], 512), (frozenset({'same-numeric-identity'}), 448))
        self.assertEqual(common_line_budget([{0: shared, 1: replace(private, l2_line_bound=0)}], 512), (frozenset(), 512))
