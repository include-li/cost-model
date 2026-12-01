"""HCU AxisInfo hints carry a symbolic packet, not a tensor payload."""
import unittest

from cost_model_ttgir.models.ttgir.abstract_addresses import evaluate
from cost_model_ttgir.core.source import POLICY
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader


SOURCE = '''#b = #ttg.blocked<{sizePerThread = [8], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
  tt.func public @offset() {
    %c32 = arith.constant 32 : i32
    %c128 = arith.constant 128 : i32
    %pid = tt.get_program_id x : i32
    %base = arith.muli %pid, %c32 : i32
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %b = tt.splat %base : i32 -> tensor<64xi32, #b>
    %m = tt.splat %c128 : i32 -> tensor<64xi32, #b>
    %offset = arith.addi %b, %r : tensor<64xi32, #b>
    %wrapped = arith.remsi %offset, %m {tt.contiguity = dense<32> : tensor<1xi32>, tt.divisibility = dense<32> : tensor<1xi32>} : tensor<64xi32, #b>
    tt.return
  }
}'''


class AxisRemainderAddresses(unittest.TestCase):
    def result(self, source, pid):
        program = Reader(source).read()
        program.analysis_policy = dict(POLICY)
        value = next(v for v in program.values.values() if v.name == '%wrapped')
        frame = Evaluator(program, {}, (pid, 0, 0), (4,))
        return value, frame

    def test_dense_hints_prove_consecutive_values_and_alignment_not_addresses(self):
        value, e = self.result(SOURCE, Expr.symbol('program_id:0'))
        self.assertEqual(value.producer.attrs['tt.contiguity'], (32,))
        base, grouped = (evaluate(e, value, (i,)) for i in (0, 32))
        self.assertEqual(base.terms[0][1], 32)
        self.assertEqual(evaluate(e, value, (7,)), base.plus(7))
        self.assertNotEqual(base.terms, grouped.terms)  # do not alias separate groups

    def test_hint_does_not_flatten_modulo_boundary_with_literal_frames(self):
        v, e = self.result(SOURCE, 3)
        self.assertEqual(evaluate(e, v, (31,)), 127)
        self.assertEqual(evaluate(e, v, (32,)), 0)

    def test_no_guess_when_either_compiler_hint_is_missing(self):
        s = SOURCE.replace('tt.contiguity = dense<32> : tensor<1xi32>, ', '')
        v, e = self.result(s, Expr.symbol('program_id:0'))
        a, b = (evaluate(e, v, (i,)) for i in (0, 1))
        self.assertNotEqual(a.plus(1), b)
