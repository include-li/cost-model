"""A shared quotient is real SSA, not independent remainder latency."""
from types import SimpleNamespace as NS
from unittest import TestCase

from cost_model_ttgir.models.ttgir.ttgir_division import order_integer_quotients, quotient_groups
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader


_IR = '''
module attributes {"ttg.num-warps" = 16 : i32} {
  tt.func public @mod_pair(%a:i64, %b:i64) {
    %rem = arith.remsi %a, %b : i64
    PLACEHOLDER
    %div = arith.divsi %a, %b : i64
    %again = arith.remsi %a, %b : i64
    tt.return
  }
}
'''


class IntegerQuotient(TestCase):
    def setup(self, separator=''):
        program=Reader(_IR.replace('PLACEHOLDER', separator)).read()
        groups=quotient_groups(program.root)
        return program, groups

    def test_quotient_precedes_correction_and_duplicate_uses_original_result(self):
        p, g = self.setup()
        hw = NS(integer_division_quotients=g, symbolic=Evaluator(p,symbolic_runtime=True))
        order = order_integer_quotients(hw,p.root.operations)
        self.assertEqual([o.opcode for o in order], ['arith.divsi','arith.remsi','arith.remsi','tt.return'])
        self.assertIs(g[order[2].uid]['rem'][0], order[1])
        self.assertIs(g[order[1].uid]['div'][0],order[0])

    def test_effect_boundary_does_not_move_or_share_the_pair(self):
        p, g = self.setup('gpu.barrier')
        hw = NS(integer_division_quotients=g, symbolic=Evaluator(p,symbolic_runtime=True))
        order = order_integer_quotients(hw,p.root.operations)
        self.assertEqual([o.opcode for o in order], ['arith.remsi','gpu.barrier','arith.divsi','arith.remsi','tt.return'])
        self.assertFalse(g[order[0].uid]['div'])
        self.assertIs(g[order[-2].uid]['div'][0], order[-3])
