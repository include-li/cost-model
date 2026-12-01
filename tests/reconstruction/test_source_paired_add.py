"""Same-layout packed VMEM input frontiers for a two-arm BF16 widen/add."""
import unittest
from cost_model_ttgir.core.source_device_packets import bind_register_results

from cost_model_ttgir.core.algebra import Schedule, Work, WorkExpansion, work_totals
from cost_model_ttgir.core.source_device_packets import expose_packets
from cost_model_ttgir.core.source_packed_arithmetic import loop_pairs, packed_arithmetic
from cost_model_ttgir.core.source_reduce_frontier import expose_register_reductions, paired_widen_add
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.memory_access import PacketQuota
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader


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
        if inst.opcode in ('v_pk_add_f32', 'v_pk_mul_f32'):
            return Price(3., 5., 'VALU', 'lane_local/lane_summary.csv:' + inst.opcode)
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
                              source_lowering=(op, plan), device_expansion=bind_register_results(WorkExpansion('vmem_requests', tuple(packets)), plan.issue_packets)))
        if op.opcode in ('arith.addf', 'arith.extf'):
            key = 'v_add_f32' if op.opcode == 'arith.addf' else 'v_lshlrev_b32'
            nodes.append(replay(hw, op, hw.primitive(key, 'valu', 4), tuple(v.uid for v in op.operands), outs))
    return hw, nodes


class TwoArmPackets(unittest.TestCase):
    def test_packed_opcode_requires_matching_complete_vector_load_even_with_one_packet(self):
        hw, nodes = fixture()
        op, scalar = nodes[-1].source_lowering
        load_rows = [part.source_lowering[0] for part in nodes if part.reads]
        code = {'primitive': 'buffer_load_dwordx2', 'kind': 'vmem_load', 'issued_waves': 2,
                'inferred_instructions_per_wave': 1}
        vector = Plan(issue_packets=[{'register_group': 0, 'vector_elements': 4, 'plan': Plan(lookups=[code])}])
        packed = packed_arithmetic(hw, op, scalar, {load.uid: vector for load in load_rows})
        self.assertEqual(packed.lookups[0]['primitive'], 'v_pk_add_f32')
        self.assertEqual(packed.lookups[0]['inferred_instructions_per_wave'], 2)
        self.assertIs(packed_arithmetic(hw, op, scalar, {load_rows[0].uid: vector}), scalar)
        code['issued_waves'] = 1
        self.assertIs(packed_arithmetic(hw, op, scalar, {load.uid: vector for load in load_rows}), scalar)

    def test_packed_chain_preserves_exact_loop_carried_pair(self):
        p = Reader(PROGRAM.replace(
            '    %sum = arith.addf %wa, %wb : tensor<512xf32, #b>',
            """    %c0 = arith.constant 0 : i32
    %c8 = arith.constant 8 : i32
    %c1 = arith.constant 1 : i32
    %init = arith.constant dense<0.000000e+00> : tensor<512xf32, #b>
    %last = scf.for %iv = %c0 to %c8 step %c1 iter_args(%acc = %init) -> (tensor<512xf32, #b>) : i32 {
      %product = arith.mulf %wa, %wb : tensor<512xf32, #b>
      %sum = arith.addf %acc, %product : tensor<512xf32, #b>
      scf.yield %sum : tensor<512xf32, #b>
    }""")).read()
        hw = HardwareInference(p, Prices())
        loads = [op for op in p.operations if op.opcode == 'hcug.buffer_load']
        loop = next(op for op in p.operations if op.opcode == 'scf.for')
        mul, add, terminal = loop.regions[0].operations
        pairs = loop_pairs(loop, terminal)
        self.assertEqual(pairs, {add.results[0].uid: loop.loop_arguments[0].uid})
        code = {'primitive': 'buffer_load_dwordx2', 'kind': 'vmem_load', 'issued_waves': 2,
                'inferred_instructions_per_wave': 1}
        vector = Plan(issue_packets=[{'register_group': 0, 'vector_elements': 4, 'plan': Plan(lookups=[code])}])
        plans = {load.uid: vector for load in loads}
        carry = set()
        mul_scalar = hw.primitive('v_mul_f32', 'valu', 4)
        add_scalar = hw.primitive('v_add_f32', 'valu', 4)
        self.assertIs(packed_arithmetic(hw, add, add_scalar, plans, carry, pairs), add_scalar)
        prod = packed_arithmetic(hw, mul, mul_scalar, plans, carry)
        self.assertEqual(prod.lookups[0]['primitive'], 'v_pk_mul_f32')
        self.assertIs(packed_arithmetic(hw, add, add_scalar, plans, carry), add_scalar)
        packed = packed_arithmetic(hw, add, add_scalar, plans, carry, pairs)
        self.assertEqual(packed.lookups[0]['primitive'], 'v_pk_add_f32')
        self.assertTrue(packed.geometry[-1]['packed_fp32']['loop_carried_pair'])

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
