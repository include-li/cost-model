"""Proof boundaries for one LDS base VGPR and an instruction offset."""
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from cost_model_ttgir.core.algebra import Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_device_packets import expose_packets
from cost_model_ttgir.core.source_lds_address import share_lds_read_bases
from cost_model_ttgir.core.source_lds_read_packing import pack_scalar_lds_reads
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_wave_frontier import expose_wave_frontiers
from cost_model_ttgir.models.ttgir.ttgir_demand import ElementDemand
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader


PROGRAM = '''#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory
module attributes {"ttg.num-warps" = 4 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @kernel(%i: i32) {
    %smem = ttg.local_alloc : () -> !ttg.memdesc<8xi32, #s, #smem, mutable>
    %c2 = arith.constant 2 : i32
    %c3 = arith.constant 3 : i32
    %p = "tle.local_pointers"(%smem, %c2) : (!ttg.memdesc<8xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %a = tt.load %p : !tt.ptr<i32, 3>
    %q = "tle.local_pointers"(%smem, %c3) : (!ttg.memdesc<8xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %b = tt.load %q : !tt.ptr<i32, 3>
    tt.return
  }
}
'''


class LDSImmediateAddresses(unittest.TestCase):
    def lower(self, text):
        program = Reader(text).read()
        symbolic = Evaluator(program, {}, symbolic_runtime=True)
        hw = SimpleNamespace(p=program, symbolic=symbolic, demand=ElementDemand(program, symbolic),
                             primitive=lambda *_a, **_kw: SimpleNamespace(unknown=(), latency=3., demand={'VALU': 3.}))
        nodes = [Work(4., {'VALU': 4.}, tuple(v.uid for v in op.operands), tuple(v.uid for v in op.results),
                      source=op.source_line, source_operation=op.uid)
                 for op in program.operations if op.opcode == 'tle.local_pointers']

        def price(_hw, op, plan, inputs, outputs):
            return Work(plan.latency, plan.demand, inputs, outputs, source=op.source_line)

        evidence = []
        result = share_lds_read_bases(hw, nodes, evidence, price)
        return nodes, result, evidence

    def test_one_base_keeps_both_pointer_dependencies(self):
        old, lowered, evidence = self.lower(PROGRAM)
        base, a, b = lowered
        self.assertEqual([site['offset_bytes'] for site in evidence], [8, 12])
        self.assertEqual(base.services, {'VALU': 3.})
        self.assertEqual(base.inputs, old[0].inputs[:1])
        for folded, prior in zip((a, b), old):
            self.assertEqual(folded.latency, 0.)
            self.assertEqual(folded.outputs, prior.outputs)
            self.assertEqual(folded.inputs, prior.inputs + base.outputs)

    def test_per_wave_read_does_not_publish_before_the_last_lds_return(self):
        program = Reader(PROGRAM.replace('num-warps" = 4', 'num-warps" = 2')).read()
        symbolic = Evaluator(program, {}, symbolic_runtime=True)
        hw = SimpleNamespace(p=program, symbolic=symbolic, demand=ElementDemand(program, symbolic))
        load = next(op for op in program.operations if op.opcode == 'tt.load')
        region = 'shared:scalar-array'
        work = Work(8., {'LGKM': 4., 'LDS_MEMORY': 6.},
                    tuple(v.uid for v in load.operands), tuple(v.uid for v in load.results),
                    memory=region, reads=True, source_operation=load.uid, request='lgkm',
                    issue={'LGKM': 4., 'LDS_MEMORY': 6.}, completion={'LDS_MEMORY': 6.},
                    lds_completion_tail=5., shared_allocations=(region,),
                    wave_services=(('LGKM', 0, 2.), ('LGKM', 1, 2.)))
        wait = Work(3., barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication')
        proof = []
        rewritten = expose_wave_frontiers(hw, [work, wait], proof, 1)
        expanded, _ = expose_packets([(rewritten, 1.)])
        self.assertEqual(len(proof), 1)
        self.assertEqual(work_totals(expanded[0][0]), work_totals([work, wait]))
        elapsed, _ = replay(expanded, 1, 1, placement=WavePlacement(1, 2, 1.))
        # Two 3-tick bank services and a 5-tick tail for the latest wave
        # result, then the 3-tick rendezvous. A result available to the
        # earlier wave cannot stand in for the full LGKM completion.
        self.assertEqual(elapsed, 14.)

    def test_four_literals_form_one_packet_only_within_the_same_read_epoch(self):
        text, suffix = PROGRAM.split('    tt.return', 1)
        for i in (0, 1):
            text += f"""    %c{i} = arith.constant {i} : i32
    %p{i} = "tle.local_pointers"(%smem, %c{i}) : (!ttg.memdesc<8xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %val{i} = tt.load %p{i} : !tt.ptr<i32, 3>
"""
        ir = Reader(text + '    tt.return' + suffix).read()
        symbolic = Evaluator(ir, {}, symbolic_runtime=True)
        hw = SimpleNamespace(p=ir, symbolic=symbolic, demand=ElementDemand(ir, symbolic))
        loads = [op for op in ir.operations if op.opcode == 'tt.load']
        region = 'shared:test'
        nodes = [Work(10., {'LGKM': 4., 'LDS_MEMORY': 8.}, tuple(v.uid for v in op.operands),
                      tuple(v.uid for v in op.results), source_operation=op.uid,
                      memory=Region(region, (((), i * 4, i * 4 + 4),), True),
                      reads=True, request='lgkm', shared_allocations=(region,))
                 for i, op in zip((2, 3, 0, 1), loads)]
        plan = SimpleNamespace(unknown=(), demand={'LGKM': 4., 'LDS_MEMORY': 12.}, lds_completion_tail=6.)

        def price(_hw, _op, p, inputs, outputs):
            return Work(18., p.demand, inputs, outputs, lds_completion_tail=p.lds_completion_tail)

        scope = 'cost_model_ttgir.core.source_lds_read_packing.'
        with patch(scope + 'packet_profiles', return_value=((), {'factor': 1})), patch(scope + 'issue_bursts', return_value=plan):
            packaged, = pack_scalar_lds_reads(hw, nodes, [], price)
            self.assertEqual(packaged.outputs, tuple(x for n in nodes for x in n.outputs))
            self.assertEqual(packaged.inputs, nodes[0].inputs)
            self.assertEqual(packaged.memory, Region(region, (((), 0, 16),), True))
            self.assertEqual(packaged.request, 'lgkm')
            barrier = Work(4., barrier=True)
            separated = [*nodes[:2], barrier, *nodes[2:]]
            self.assertEqual(pack_scalar_lds_reads(hw, separated, [], price), separated)

    def test_dynamic_index_or_nonplain_load_cannot_share_the_proof(self):
        for text in (PROGRAM.replace('%smem, %c3', '%smem, %i'),
                     PROGRAM.replace('maxPhase = 1', 'maxPhase = 2'),
                     PROGRAM.replace('tt.load %q :', 'tt.load %q {isVolatile = true} :')):
            old, lowered, evidence = self.lower(text)
            self.assertEqual(lowered, old)
            self.assertEqual(evidence, [])
