"""Bound empty masks suppress bytes, not the raw-buffer instruction."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import replay_streaming_device
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_device_packets import expand_memory
from cost_model_ttgir.core.source_frontiers import register_packet_frontier
from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER
from cost_model_ttgir.models.memory_service import BackingCharge
from cost_model_ttgir.models.ttgir.memory_access import PacketQuota
from cost_model_ttgir.models.ttgir.ttgir_buffer_oob import retained_oob_load, store_issue_waves
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class OobBuffer(unittest.TestCase):
    def test_only_a_runtime_empty_full_wave_retains_issue_without_backing_raw(self):
        def price(key, kind, **k):
            if kind == 'vmem_load':
                return Plan(latency=500., demand={'VMEM': 5.}, issue_demand={'VMEM': 5.})
            return Plan(latency=4., demand={'VALU': 4.})
        hw = SimpleNamespace(p=SimpleNamespace(target='hip:gfx936', wave_size=64, warps=1), primitive=price)
        op = SimpleNamespace(opcode='hcug.buffer_load', operands=(None, None, None), attrs={})
        mask = {'bound_context_counts': {'known_false': 64}, 'compile_counts': {'unresolved': 64}}
        args = (hw, op, {'mask_evidence': mask}, 'buffer_load_dwordx2', 8)
        raw, setup = retained_oob_load(*args)
        self.assertEqual(raw.latency, 5.)
        self.assertEqual(setup.latency, 4.)
        self.assertFalse(raw.backing_charges)
        mask['compile_counts']['unresolved'] = 0
        self.assertIsNone(retained_oob_load(*args))
        mask['compile_counts']['unresolved'] = 64
        mask['bound_context_counts']['known_false'] = 63
        self.assertIsNone(retained_oob_load(*args))
        mask['bound_context_counts']['known_false'] = 64
        hw.p.warps = 2
        self.assertIsNone(retained_oob_load(*args))

    def test_raw_store_retains_encoder_work_for_nonowner_waves(self):
        from cost_model_ttgir.models.memory_service import packet_frontier
        from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
        layout = LinearLayout((64,), ((), tuple((2**i,) for i in range(6)), ((0,),), ()))
        hw = SimpleNamespace(p=SimpleNamespace(target='hip:gfx936', wave_size=64, warps=2))
        op = SimpleNamespace(opcode='hcug.buffer_store', attrs={})
        geometry = {'waves': [{'active_lanes': 64}, {'active_lanes': 0}]}
        self.assertEqual(store_issue_waves(hw, op, layout, 0, geometry), ((1,), True))
        ready = [0., 90.]
        cost = packet_frontier(ready, {0: 1.}, 40., {('VMEM', 0): 4., ('VMEM', 1): 5.}, issue_only=(1,))
        self.assertEqual((cost, ready), (95., [4., 95.]))
        self.assertEqual(store_issue_waves(hw, op, layout, 0, {'waves': [{'active_lanes': 0}]*2}), ((), False))

    def test_retained_slot_is_in_register_result_but_not_memory_traffic(self):
        load = SimpleNamespace(uid=4, opcode='hcug.buffer_load')
        p = Plan(packet_quota=PacketQuota(64, (64, 0)), issue_packets=[
            dict(register_group=0, vector_elements=2, plan=Plan(latency=100.)),
            dict(register_group=2, vector_elements=2, plan=Plan(latency=5.), retained_oob=True)])
        parent = Work(100., {'VMEM': 10., 'MEMORY_HBM': 3.}, outputs=(1,), counter='vmem',
                      memory='global:in', reads=True, wire=Wire(64, 100.),
                      backing_charges=(BackingCharge('MEMORY_HBM', 64),), source_lowering=(load, p))
        charges = ({'VMEM': 5.}, {'VMEM': 5.}), ({'VMEM': 5.}, {'VMEM': 5.})
        expansion = expand_memory(parent, load, p, charges)
        self.assertIsNotNone(expansion)
        zero = expansion.nodes[1]
        self.assertTrue(zero.oob_buffer_report)
        self.assertFalse(zero.reads or zero.writes or zero.wire or zero.backing_charges)
        self.assertEqual(zero.services, {'VMEM': 5.})
        _, groups = register_packet_frontier(None, replace(parent, device_expansion=expansion), None)
        self.assertEqual(groups, (((0, 1), ('device-packet', 4, 0)), ((2, 3), ('device-packet', 4, 1))))

    def test_empty_packet_keeps_older_reply_order_without_queueing_hbm(self):
        cold = Work(100., {'VMEM': 1., 'MEMORY_HBM': 4.}, outputs=('cold',), reads=True,
                    wire=Wire(64, 100., report_kind=PLAIN_BUFFER))
        empty = Work(4., {'VMEM': 1.}, outputs=('zero',), counter='vmem', oob_buffer_report=True)
        use = Work(40., inputs=('zero',))
        time, proof = replay_streaming_device([([cold, empty, use], 1.)], 1, 1, 1,
                                             placement=WavePlacement(4, 1, 1.))
        self.assertEqual(time, 140.)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 4.})
