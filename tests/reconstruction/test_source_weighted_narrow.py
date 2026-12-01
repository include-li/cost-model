"""A normalization result joins whole-scale readiness with each weight packet."""

import unittest
from cost_model_ttgir.core.source_device_packets import bind_register_results

from cost_model_ttgir.core.algebra import Schedule, Work, WorkExpansion, work_totals
from cost_model_ttgir.core.source_device_packets import expose_packets
from cost_model_ttgir.core.source_reduce_frontier import expose_register_reductions
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.memory_access import PacketQuota
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_lowering import bf16_narrow


SOURCE = '''#b = #ttg.blocked<{sizePerThread = [2], threadsPerWarp = [64], warpsPerCTA = [2], order = [0]}>
module attributes {"ttg.num-warps" = 2 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @apply(%w: !tt.ptr<bf16>, %scale: f32, %x: tensor<512xf32, #b>) {
    %i = tt.make_range {start = 0 : i32, end = 512 : i32} : tensor<512xi32, #b>
    %load = hcug.buffer_load %w[%i] : tensor<512xbf16, #b>
    %ws = arith.extf %load : tensor<512xbf16, #b> to tensor<512xf32, #b>
    %scalevec = tt.splat %scale : f32 -> tensor<512xf32, #b>
    %scaled = arith.mulf %x, %scalevec : tensor<512xf32, #b>
    %y = arith.mulf %ws, %scaled : tensor<512xf32, #b>
    %out = arith.truncf %y : tensor<512xf32, #b> to tensor<512xbf16, #b>
    tt.return
  }
}'''


class Prices:
    device = {}

    def price(self, inst, **kwargs):
        return Price(1., 1., 'VALU', 'synthetic')


def replay(hw, op, plan, inputs, outputs):
    return Work(plan.latency, plan.demand, inputs, outputs, source=op.source_line, source_lowering=(op, plan))


def fixture():
    p = Reader(SOURCE).read()
    hw = HardwareInference(p, Prices())
    nodes = []
    for op in p.operations:
        out = tuple(v.uid for v in op.results)
        if op.opcode == 'hcug.buffer_load':
            labels = tuple(('device-packet', op.uid, packet) for packet in range(2))
            parts = (Work(10., reads=True, outputs=(labels[0],)), Work(100., reads=True, outputs=(labels[1],)),
                     Work(0., inputs=labels, outputs=out))
            plan = Plan(packet_quota=PacketQuota(1024, (512, 512)), issue_packets=[
                {'register_group': first, 'vector_elements': 2} for first in (0, 2)])
            nodes.append(Work(100., outputs=out, reads=True, source=op.source_line, source_lowering=(op, plan),
                              device_expansion=bind_register_results(WorkExpansion('vmem_requests', parts), plan.issue_packets)))
        elif op.opcode in ('arith.extf', 'arith.mulf', 'arith.truncf'):
            plan = (bf16_narrow(hw, 4, hw.p.warps) if op.opcode == 'arith.truncf' else
                    hw.primitive('v_mul_f32' if op.opcode == 'arith.mulf' else 'v_lshlrev_b32', 'valu', 4))
            nodes.append(replay(hw, op, plan, tuple(v.uid for v in op.operands), out))
    return hw, nodes


class WeightedNarrow(unittest.TestCase):
    def test_first_group_can_narrow_before_second_weight_returns(self):
        hw, nodes = fixture()
        evidence = []
        fused = expose_register_reductions(hw, nodes, evidence, replay, None)
        self.assertEqual(len(fused), len(nodes) - 2)
        result = fused[-1].device_expansion
        self.assertEqual(result.kind, 'register_weighted_narrow')
        self.assertEqual(evidence[0]['result_packets'], 2)
        domains, _ = expose_packets([(fused, 1.)])
        expanded = domains[0][0]
        self.assertEqual(work_totals(expanded), work_totals(nodes))
        schedule = Schedule()
        schedule.run(expanded)
        first_result, second_result = result.nodes[-1].inputs
        self.assertLess(max(schedule.values[first_result].values()), 100.)
        self.assertGreater(max(schedule.values[second_result].values()), 100.)

    def test_second_consumer_withdraws_entire_rewrite(self):
        hw, nodes = fixture()
        hw.uses[nodes[1].outputs[0]] += 1
        self.assertEqual(expose_register_reductions(hw, nodes, [], replay, None), nodes)
