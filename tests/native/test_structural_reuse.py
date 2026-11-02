from dataclasses import replace
import unittest
from cost_model_mix.models.native.cfg import build_cfg
from cost_model_mix.models.native.extract import Instruction
from cost_model_mix.models.native.parsed_ir import shared_reaching_payloads
from cost_model_mix.models.native.geometry import _opaque_expression,Expr


class StructuralReuseTests(unittest.TestCase):
    def test_cfg_rebinds_weights_and_does_not_share_mutable_graph_shells(self):
        inst=Instruction(0,'s_mov_b32','s0, 0','.LBB0_0',('s0',),(),(),'salu',4)
        first=build_cfg([inst]);first.blocks[0].successors.append(999)
        second=build_cfg([replace(inst,loop_weight=7)])
        self.assertEqual(second.blocks[0].successors,[])
        self.assertEqual(second.blocks[0].instructions[0].loop_weight,7)
    def test_reaching_shared_payloads_exclude_future_stores_but_include_backedges(self):
        text='''define void @k(i32 %a, i32 %b, ptr addrspace(3) %p) {
entry:
store i32 %a, ptr addrspace(3) %p
%x = load i32, ptr addrspace(3) %p
br label %later
later:
store i32 %b, ptr addrspace(3) %p
ret void
}'''
        self.assertEqual(shared_reaching_payloads(text)['%x'],{'%a'})
        loop=text.replace('ret void','br label %entry')
        self.assertEqual(shared_reaching_payloads(loop)['%x'],{'%a','%b'})
    def test_opaque_interning_preserves_original_symbol(self):
        operands=(Expr.symbol('x'),Expr(3))
        self.assertEqual(_opaque_expression('fadd',operands),Expr.symbol('opaque:fadd:'+repr(tuple(v.key() for v in operands))))
        self.assertIs(_opaque_expression('fadd',operands),_opaque_expression('fadd',operands))


class PriceRecordTests(unittest.TestCase):
    def test_fast_record_matches_dataclass_and_mutation_does_not_change_contract(self):
        from dataclasses import asdict
        from cost_model_mix.models.native.calibration import Price
        for cycles in ((),(1.,2.),[1.,2.]):
            p=Price(3.,1.,'VMEM','fixture',issue_batch_cycles=cycles)
            first=p.as_dict();self.assertEqual(first,asdict(p));first['latency']=99
            if isinstance(first['issue_batch_cycles'],list):first['issue_batch_cycles'][0]=99
            self.assertEqual(p.as_dict(),asdict(p));self.assertEqual(p.latency,3.)


class ExactOpaqueIdentityTests(unittest.TestCase):
    def test_equal_numeric_operands_with_different_old_representations_do_not_alias(self):
        from fractions import Fraction
        for values in ((1,1.0),(0.0,-0.0),(1,Fraction(1,1))):
            nodes=[]
            for value in values:
                operand=Expr(value);actual=_opaque_expression('call',(operand,))
                expected=Expr.symbol('opaque:call:'+repr((operand.key(),)))
                self.assertEqual(actual,expected);nodes.append(actual)
            self.assertNotEqual(nodes[0],nodes[1])
