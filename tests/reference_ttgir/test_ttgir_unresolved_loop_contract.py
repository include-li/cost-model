import unittest

from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import ir, blocked, PrimitiveFixture


class UnresolvedLoopContractTests(unittest.TestCase):
    def program(self, bound='%n', body='arith.addf', suffix='', rename=False):
        text=ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %i = %zero to '''+bound+''' step %one : i32 {
      %x = '''+body+''' %a, %b0 : f32
      scf.yield
    }
'''+suffix+'''    tt.return''',blocked(),args='%n: i32, %m: i32, %a: f32, %b0: f32')
        if rename:
            for old,new in (('%zero','%c0'),('%one','%c1'),('%b0','%right'),('%a','%left'),('%n','%end'),('%m','%other'),('%i','%iv'),('%x','%value')):
                text=text.replace(old,new)
        return Reader(text).read()

    def schedule(self,program,hardware=HardwareInference):
        return IRDependencyScheduler(hardware(program,PrimitiveFixture()),component_scheduling=False).schedule(program.root)

    def key(self,p):
        return p.loop_semantic_key(next(o for o in p.operations if o.opcode=='scf.for'))

    def test_equal_none_bound_lists_do_not_align_different_runtime_formals(self):
        p,q=self.program('%n'),self.program('%m')
        self.assertNotEqual(self.key(p),self.key(q))
        self.assertNotEqual(set(self.schedule(p).unknown),set(self.schedule(q).unknown))

    def test_different_bodies_cannot_cancel_unknown_trip_counters(self):
        p,q=self.program(body='arith.addf'),self.program(body='arith.mulf')
        self.assertNotEqual(set(self.schedule(p).unknown),set(self.schedule(q).unknown))

    def test_same_ssa_contract_with_different_iteration_cost_cannot_cancel(self):
        class ChangedPrice(HardwareInference):
            def plan(self,op):
                if op.opcode=='arith.addf':return Plan(latency=50,demand={'VALU':20})
                return super().plan(op)
        p=self.program()
        self.assertNotEqual(set(self.schedule(p).unknown),set(self.schedule(p,ChangedPrice).unknown))

    def test_ssa_spelling_is_not_an_uncertainty_parameter(self):
        p,q=self.program(),self.program(rename=True)
        self.assertEqual(self.key(p),self.key(q))
        self.assertEqual(self.schedule(p).unknown,self.schedule(q).unknown)

    def test_equivalent_loop_with_unrelated_epilogue_can_cancel(self):
        p=self.program()
        q=self.program(suffix='    %after = arith.mulf %a, %b0 : f32\n')
        self.assertEqual(self.key(p),self.key(q))
        self.assertEqual(self.schedule(p).unknown,self.schedule(q).unknown)

    def test_compile_contract_reuse_does_not_bind_runtime_trip_count(self):
        p=self.program(); key=self.key(p)
        self.assertEqual(self.key(p),key)
        self.assertEqual(len(p.compile_loop_keys),1)
        s=self.schedule(p)
        self.assertIsNone(s.loops[0]['trip_count'])
        self.assertEqual(s.loops[0]['bound_evidence']['loop_contract_sha256'],key)

    def test_known_count_does_not_acquire_unresolved_penalty(self):
        p=self.program('%one')
        s=self.schedule(p)
        self.assertFalse(any(k.startswith('uninstantiated_loop:') for k in s.unknown))
        self.assertEqual(s.loops[0]['trip_count'],1)


if __name__=='__main__':
    unittest.main()
