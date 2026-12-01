import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference,Plan
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

class ControlledIssueHardware(HardwareInference):
    def plan(self,op):
        if op.opcode=='arith.addf':return Plan(latency=1,demand={'VALU':20},lookups=[{'issued_waves':1,'price':{'resource':'VALU'}}])
        if op.opcode=='arith.mulf':return Plan(latency=1,demand={'VALU':1},lookups=[{'issued_waves':1,'price':{'resource':'VALU'}}])
        return super().plan(op)

class StructuredIssueScopeTests(unittest.TestCase):
    def schedule(self,body):
        program=Reader(ir(body,blocked(),args='%a: f32, %b0: f32')).read()
        return IRDependencyScheduler(ControlledIssueHardware(program,PrimitiveFixture()),component_scheduling=False).schedule(program.root)
    def test_entering_if_does_not_reset_busy_valu_issue_engine(self):
        s=self.schedule('''    %true = arith.constant true : i1
    %x = arith.addf %a, %b0 : f32
    %y = scf.if %true -> (f32) {
      %z = arith.mulf %a, %b0 : f32
      scf.yield %z : f32
    } else {
      scf.yield %a : f32
    }
    %end = arith.mulf %y, %b0 : f32
    tt.return''')
        self.assertGreaterEqual(s.critical,22)
    def test_leaving_if_preserves_child_issue_availability(self):
        s=self.schedule('''    %true = arith.constant true : i1
    %y = scf.if %true -> (f32) {
      %z = arith.addf %a, %b0 : f32
      scf.yield %z : f32
    } else {
      scf.yield %a : f32
    }
    %end = arith.mulf %a, %b0 : f32
    tt.return''')
        self.assertGreaterEqual(s.critical,21)
    def test_unrelated_resource_families_are_not_globally_serialized(self):
        # This scope fix shares per-family clocks, not a whole-block barrier.
        s=self.schedule('''    %x = arith.addf %a, %b0 : f32
    %true = arith.constant true : i1
    %y = scf.if %true -> (f32) {
      %z = math.exp2 %a : f32
      scf.yield %z : f32
    } else {
      scf.yield %a : f32
    }
    tt.return''')
        self.assertLess(s.critical,20)


class RepeatedIssueScopeTests(StructuredIssueScopeTests):
    def test_loop_exports_last_iteration_issue_clock(self):
        s=self.schedule("""    %zero = arith.constant 0 : i32
    %two = arith.constant 2 : i32
    %one = arith.constant 1 : i32
    scf.for %i = %zero to %two step %one : i32 {
      %x = arith.addf %a, %b0 : f32
      scf.yield
    }
    %end = arith.mulf %a, %b0 : f32
    tt.return""")
        self.assertGreaterEqual(s.critical,41)
        self.assertGreaterEqual(s.issue_clock['VALU'],41)

class StructuredPacketIssueScopeTests(StructuredIssueScopeTests):
    def schedule(self,body):
        from cost_model_ttgir.models.ttgir.calibration import Price
        class PacketIssueHardware(ControlledIssueHardware):
            def plan(self,op):
                plan=super().plan(op)
                for row in plan.lookups:
                    if 'latency' not in row['price']:
                        row['price']=Price(1,plan.demand['VALU'],'VALU','synthetic packet scope','synthetic').as_dict()
                        row['inferred_instructions_per_wave']=1
                return plan
        program=Reader(ir(body,blocked(),args='%a: f32, %b0: f32')).read()
        return IRDependencyScheduler(PacketIssueHardware(program,PrimitiveFixture()),component_scheduling=True).schedule(program.root)
