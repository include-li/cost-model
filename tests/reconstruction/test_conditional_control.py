"""Finite path envelopes are not branch probabilities or summed paths."""
from collections import Counter
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Flow, Schedule, work_totals
from cost_model_mix.core.hardware import CacheReuse
from cost_model_mix.core.hardware_contract import GFX936
from cost_model_mix.models.ttgir.ttgir_hardware import Plan
from cost_model_mix.core.source import extract, check_control, _facts
from cost_model_mix.models.ttgir.ttgir_ir import Reader, Evaluator


class HardwareFixture:
    """Synthetic latencies independent of any operator or calibration file."""
    def __init__(self,program,evaluator=None):
        self.p=program;self.eval=evaluator or Evaluator(program)
        self.cal=SimpleNamespace(cache_knees={'platform_ends':[64,1024]},contract=GFX936)
        self.service_waves=program.warps
        self.cache_bytes={'HBM':0.,'L2':0.};self.instance={};self.arguments={}
        self.reuse=CacheReuse(self.cal)

    def runtime_context(self,bindings,epoch):
        return HardwareFixture(self.p,self.eval.fork(bindings,epoch))

    def plan(self,op):
        latency={'tt.load':100.,'arith.cmpi':4.,'arith.addf':10.,'arith.mulf':20.,
                 'cf.br':1.,'cf.cond_br':1.}.get(op.opcode,0.)
        resource='VMEM' if op.opcode=='tt.load' else 'VALU'
        return Plan(latency=latency,demand={resource:1.} if latency else {},
            unknown={},memory_base='',reads=False,writes=False,barriers=0,
            lookups=[{'primitive':op.opcode,'inferred_instructions_per_wave':1.,'issued_waves':1.}] if latency else [],
            geometry=[])


PREFIX='''%x = tt.load %ptr : !tt.ptr<i32>
%zero = arith.constant 0 : i32
%one = arith.constant 1.0 : f32
%pred = arith.cmpi sgt, %x, %zero : i32
'''


def program(body):
    return Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @test(%ptr: !tt.ptr<i32>) {
'''+PREFIX+body+'\ntt.return\n}\n}').read()


class ConditionalControl(unittest.TestCase):
    def analyze(self,body):
        parsed=program(body);check_control(parsed,{},(1,))
        facts=_facts(False);nodes=extract(HardwareFixture(parsed),parsed.root,facts)
        return nodes,facts,Schedule().run(nodes)

    def test_if_waits_for_predicate_and_takes_max_not_sum(self):
        nodes,facts,state=self.analyze('''%result = scf.if %pred -> (f32) {
  %a = arith.addf %one, %one : f32
  scf.yield %a : f32
} else {
  %b = arith.mulf %one, %one : f32
  scf.yield %b : f32
}
%after = arith.addf %result, %one : f32''')
        # Load + comparison + branch + max(10,20) + dependent tail.
        self.assertEqual(max(state.finish.values()),135.)
        self.assertTrue(any(isinstance(node,Flow) for node in nodes))
        self.assertEqual(work_totals(nodes)['VALU'],4.)
        self.assertEqual(len(facts['conditional_controls']),1)

    def test_empty_side_of_finite_if_is_valid(self):
        _,facts,state=self.analyze('''scf.if %pred {
  %a = arith.addf %one, %one : f32
}''')
        self.assertEqual(max(state.finish.values()),115.)
        self.assertEqual(facts['instructions']['arith.addf'],1.)

    def test_acyclic_cfg_keeps_mutually_exclusive_work_separate(self):
        nodes,facts,state=self.analyze('''cf.cond_br %pred, ^left, ^right
^left:
  %a = arith.addf %one, %one : f32
  cf.br ^exit
^right:
  %b = arith.mulf %one, %one : f32
  cf.br ^exit
^exit:''')
        self.assertIsInstance(nodes[0],Flow)
        # The unconditional edge issues after the ALU starts but overlaps
        # its independent result latency. It does not drain that result.
        self.assertEqual(max(state.finish.values()),125.)
        self.assertEqual(facts['instructions']['tt.load'],1.)
        self.assertEqual(facts['instructions']['cf.br'],1.)

    def test_static_false_branch_retains_exact_path(self):
        parsed=program('''scf.if %pred {
  %a = arith.mulf %one, %one : f32
}''')
        predicate=next(op for op in parsed.operations if op.opcode=='scf.if').operands[0]
        hardware=HardwareFixture(parsed);hardware.eval.bindings[predicate.uid]=False
        facts=_facts(False);nodes=extract(hardware,parsed.root,facts)
        self.assertFalse(facts['conditional_controls'])
        self.assertNotIn('arith.mulf',facts['instructions'])

    def test_cfg_phi_argument_waits_for_reachable_incoming_values(self):
        _,_,state=self.analyze('''cf.cond_br %pred, ^left, ^right
^left:
  %a = arith.addf %one, %one : f32
  cf.br ^join(%a : f32)
^right:
  %b = arith.mulf %one, %one : f32
  cf.br ^join(%b : f32)
^join(%chosen: f32):
  %after = arith.addf %chosen, %one : f32''')
        self.assertEqual(max(state.finish.values()),136.)


if __name__=='__main__':
    unittest.main()
