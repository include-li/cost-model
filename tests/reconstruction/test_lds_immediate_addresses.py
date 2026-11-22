"""Proof boundaries for one LDS base VGPR and an instruction offset."""
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Work
from cost_model_mix.core.source_lds_address import share_lds_read_bases
from cost_model_mix.models.ttgir.ttgir_demand import ElementDemand
from cost_model_mix.models.ttgir.ttgir_ir import Evaluator, Reader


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

    def test_dynamic_index_or_nonplain_load_cannot_share_the_proof(self):
        for text in (PROGRAM.replace('%smem, %c3', '%smem, %i'),
                     PROGRAM.replace('maxPhase = 1', 'maxPhase = 2'),
                     PROGRAM.replace('tt.load %q :', 'tt.load %q {isVolatile = true} :')):
            old, lowered, evidence = self.lower(text)
            self.assertEqual(lowered, old)
            self.assertEqual(evidence, [])
