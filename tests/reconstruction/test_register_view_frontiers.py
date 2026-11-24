from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Schedule, Work, proved_expansion, work_totals
from cost_model_mix.core.source_device_packets import expose_packets
from cost_model_mix.core.source_view_frontier import expose_register_views, reshape_slots, view_registers
from cost_model_mix.models.ttgir.linear_layout import LinearLayout


FLAT = LinearLayout((128,), (((1,),), tuple((2 << i,) for i in range(6)), (), ()))
PAIRED = LinearLayout((64, 2), (((0, 1),), tuple((1 << i, 0) for i in range(6)), (), ()))
HALF = LinearLayout((64,), ((), tuple((1 << i,) for i in range(6)), (), ()))


class RegisterViewFrontiers(unittest.TestCase):
    def test_hcu_pack_uses_tuple_positions_even_when_logical_lanes_are_relabelled(self):
        permuted = LinearLayout((128,), (FLAT.bases[0], (FLAT.bases[1][1], FLAT.bases[1][0], *FLAT.bases[1][2:]), (), ()))
        self.assertIsNone(view_registers(FLAT,permuted,None))
        self.assertEqual(reshape_slots(FLAT,permuted),(0,1))
        repeated = LinearLayout((128,), (FLAT.bases[0], ((0,), *FLAT.bases[1][1:]), (), ()))
        self.assertIsNone(reshape_slots(FLAT,repeated))

    def test_packed_read_split_releases_first_field_without_waiting_for_second(self):
        a, b, c, d = (SimpleNamespace(uid=uid, typ=layout) for uid, layout in
                      [('packed', FLAT), ('view', PAIRED), ('first', HALF), ('second', HALF)])
        load = SimpleNamespace(uid=1, opcode='hcug.buffer_load', results=(a,))
        reshape = SimpleNamespace(uid=2, opcode='tt.reshape', operands=(a,), results=(b,))
        split = SimpleNamespace(uid=3, opcode='tt.split', operands=(b,), results=(c, d))
        hw = SimpleNamespace(p=SimpleNamespace(operations=(load, reshape, split)), layout=lambda v: v)
        packets = tuple(Work(ticks, {'VMEM': 1.}, reads=True, outputs=(('device-packet', 1, i),))
                        for i, ticks in enumerate((10., 40.)))
        whole = Work(41., {'VMEM': 2.}, outputs=('packed',), reads=True, source=7)
        plan = SimpleNamespace(lds_packet_stream=None, packet_quota=SimpleNamespace(by_packet=(64, 64)),
                               issue_packets=tuple({'register_group': i, 'vector_elements': 1} for i in range(2)))
        whole.device_expansion = proved_expansion(whole, (*packets, Work(0., inputs=tuple(p.outputs[0] for p in packets),
                                                                         outputs=whole.outputs)), 'vmem_requests')
        whole.source_lowering = load, plan
        nodes = [whole, Work(0., inputs=('packed',), outputs=('view',), source_operation=2),
                 Work(0., inputs=('view',), outputs=('first', 'second'), source_operation=3),
                 Work(8., inputs=('first',), outputs=('consumed',))]
        qualified = expose_register_views(hw, nodes, [], None)
        expanded, _ = expose_packets([(qualified, 1.)])
        clocks = Schedule().run(expanded[0][0]).values
        self.assertEqual(work_totals(expanded[0][0]), whole.services)
        self.assertEqual(max(clocks['first'].values()), 10.)
        self.assertEqual(max(clocks['consumed'].values()), 18.)
        self.assertEqual(max(clocks['packed'].values()), 41.)
        self.assertEqual(max(clocks['second'].values()), 41.)

    def test_a_lane_remap_cannot_consume_a_register_only_packet(self):
        moved = LinearLayout((64,), ((), ((2,), (1,), (4,), (8,), (16,), (32,)), (), ()))
        self.assertIsNone(view_registers(PAIRED, moved, 0))
