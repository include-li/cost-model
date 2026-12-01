"""A single masked buffer packet retains its emitted offset work."""
import unittest
from dataclasses import replace
from types import SimpleNamespace

from cost_model_ttgir.core.algebra import Work, work_totals
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_device_packets import expand_memory, single_masked_reply_quota
from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER
from cost_model_ttgir.models.memory_service import BackingCharge


class SingleMaskedResponseTests(unittest.TestCase):
    def test_exact_backing_bytes_and_predicate_front_are_conserved(self):
        region = Region('global:read', (((), 0, 128),), True)
        charges = {'VALU': 2., 'VMEM': 3., 'MEMORY_HBM': 4.}
        work = Work(107., charges, ('offset',), ('data',), region, reads=True, issue=charges,
                    wire=Wire(128, 107., read_key=('immutable',)),
                    backing_charges=(BackingCharge('MEMORY_HBM', 128),))
        mask = Work(7., {'VALU': 2.}, ('offset',), ('predicated_offset',), issue={'VALU': 2.})
        emitted = {'register_group': 0, 'address_setup': object(), 'transfer_latency': 100.,
                   'plan': SimpleNamespace(latency=107.)}
        plan = SimpleNamespace(packet_quota=None, issue_packets=(emitted,))
        op = SimpleNamespace(uid=42)
        reply = ((PLAIN_BUFFER, 25.),)
        actual = expand_memory(work, op, plan, (({'VALU': 2., 'VMEM': 3.}, {'VALU': 2., 'VMEM': 3.}),),
                               address_setup=(mask,), replies=reply)
        self.assertIsNotNone(actual)
        setup, raw, join = actual.nodes
        self.assertIs(setup, mask)
        self.assertEqual(raw.inputs, setup.outputs)
        self.assertEqual(raw.memory, region)
        self.assertEqual(raw.wire.bytes, 128)
        self.assertEqual(raw.wire.l2_reply_ticks, 25.)
        self.assertEqual(join.outputs, work.outputs)
        self.assertEqual(work_totals(actual.nodes), work.services)
        self.assertIsNone(single_masked_reply_quota(replace(work, wire=replace(work.wire, bytes=64)), plan, reply))
        self.assertIsNone(single_masked_reply_quota(work, plan, ((PLAIN_BUFFER, None),)))
