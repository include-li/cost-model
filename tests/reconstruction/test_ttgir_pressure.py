"""Simulated packed register lifetime independently of any operator labels."""
import unittest

from cost_model_mix.models.ttgir.ttgir_pressure import SpillEvent, packed_register_trace


class TTGIRPressure(unittest.TestCase):
    def test_definitions_only_spill_the_excess_with_a_later_use(self):
        ops = [(10, (), (1,)), (11, (), (2,)), (12, (2,), ()), (13, (1,), ())]
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3}, 4), {
            11: SpillEvent(after=((1, 2),)), 13: SpillEvent(reloads=((1, 2),))})
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3}, 6), {})

    def test_read_only_backing_is_not_written_twice(self):
        ops = [(10, (), (1,)), (11, (), (2,)), (12, (2,), ()), (13, (1,), ()),
               (14, (), (3,)), (15, (3,), ()), (16, (1,), ())]
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3, 3:3}, 4), {
            11: SpillEvent(after=((1, 2),)), 13: SpillEvent(reloads=((1, 2),)),
            16: SpillEvent(reloads=((1, 2),))})

    def test_unused_virtual_result_does_not_use_slots(self):
        self.assertEqual(packed_register_trace([(1, (), (5,))], {5:100}, 4), {})
