"""Same-layout packed VMEM input frontiers for a two-arm BF16 widen/add."""
import unittest

from cost_model_mix.core.algebra import Schedule, Work, WorkExpansion, work_totals
from cost_model_mix.core.source_device_packets import expose_packets
from cost_model_mix.core.source_reduce_frontier import expose_register_reductions, paired_widen_add
from cost_model_mix.models.ttgir.calibration import Price
from cost_model_mix.models.ttgir.memory_access import PacketQuota
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_mix.models.ttgir.ttgir_ir import Reader


PROGRAM = '''#b = #ttg.blocked<{sizePerThread = [2], threadsPerWarp = [64], warpsPerCTA = [2], order = [0]}>
module attributes {"ttg.num-warps" = 2 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @join(%a: !tt.ptr<bf16>, %b: !tt.ptr<bf16>) {
    %i = tt.make_range {start = 0 : i32, end = 512 : i32} : tensor<512xi32, #b>
    %la = hcug.buffer_load %a[%i] : tensor<512xbf16, #b>
    %wa = arith.extf %la : tensor<512xbf16, #b> to tensor<512xf32, #b>
    %lb = hcug.buffer_load %b[%i] : tensor<512xbf16, #b>
    %wb = arith.extf %lb : tensor<512xbf16, #b> to tensor<512xf32, #b>
    %sum = arith.addf %wa, %wb : tensor<512xf32, #b>
    tt.return
  }
}'''


class Prices:
    device = {}

    def price(self, inst, **_):
        return Price(1., 1., 'VALU', 'fixture')


def replay(hw, op, plan, inputs, outputs):
    return Work(plan.latency, plan.demand, inputs, outputs, source=op.source_line,
                source_lowering=(op, plan))


def fixture(right_sizes=(2, 2)):
    p = Reader(PROGRAM).read()
    hw = HardwareInference(p, Prices())
    nodes = []
    for op in p.operations:
        outs = tuple(v.uid for v in op.results)
        if op.opcode == 'hcug.buffer_load':
            times, sizes = ((10., 40.), (2, 2)) if not nodes else ((50., 100.), right_sizes)
            tokens = tuple(('device-packet', op.uid, i) for i in range(len(times)))
            packets = [Work(t, reads=True, outputs=(key,)) for t, key in zip(times, tokens)]
            packets.append(Work(0., inputs=tokens, outputs=outs))
            plan = Plan(packet_quota=PacketQuota(sum(sizes), sizes),
                        issue_packets=[{'register_group': sum(sizes[:i]), 'vector_elements': n}
                                       for i, n in enumerate(sizes)])
            nodes.append(Work(max(times), outputs=outs, reads=True, source=op.source_line,
                              source_lowering=(op, plan), device_expansion=WorkExpansion('vmem_requests', tuple(packets))))
        if op.opcode in ('arith.addf', 'arith.extf'):
            key = 'v_add_f32' if op.opcode == 'arith.addf' else 'v_lshlrev_b32'
            nodes.append(replay(hw, op, hw.primitive(key, 'valu', 4), tuple(v.uid for v in op.operands), outs))
    return hw, nodes


class TwoArmPackets(unittest.TestCase):
    def test_same_groups_release_each_widen_early_and_preserve_work(self):
        hw, nodes = fixture()
        self.assertTrue(paired_widen_add(nodes[-1].source_lowering[0]))
        evidence = []
        paired = expose_register_reductions(hw, nodes, evidence, replay, None)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]['widen_packets_per_arm'], 2)
        domains, _ = expose_packets([(paired, 1.)])
        steps = domains[0][0]
        self.assertEqual(work_totals(nodes), work_totals(steps))
        expanded = Schedule()
        expanded.run(steps)
        left_group = paired[1].device_expansion.nodes[0].outputs[0]
        right_group = paired[3].device_expansion.nodes[0].outputs[0]
        self.assertLess(max(expanded.values[left_group].values()), 40.)
        self.assertLess(max(expanded.values[right_group].values()), 100.)
        old = Schedule()
        old.run(nodes)
        out = nodes[-1].outputs[0]
        self.assertLess(max(expanded.values[out].values()), max(old.values[out].values()))

    def test_different_grouping_or_intervening_pc_keeps_whole_dependencies(self):
        hw, nodes = fixture((1, 3))
        evidence = []
        self.assertEqual(expose_register_reductions(hw, nodes, evidence, replay, None), nodes)
        self.assertEqual(evidence, [])
        hw, nodes = fixture()
        nodes.insert(2, Work(1., in_order=True, gate=True))
        self.assertEqual(expose_register_reductions(hw, nodes, evidence, replay, None), nodes)
