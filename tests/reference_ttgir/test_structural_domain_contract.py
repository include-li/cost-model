"""Launch classes must agree with actual coordinates and exact populations."""
import unittest
from cost_model_ttgir.models.grid_domain import launch_classes,DomainError
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator,known
from test_ttgir_hardware import ir,blocked


BODY='''    %x = tt.get_program_id x : i32
    %y = tt.get_program_id y : i32
    %tile = arith.constant 8 : i32
    %stride = arith.constant 16 : i32
    %start = arith.muli %y, %tile : i32
    %r = tt.make_range {start = 0 : i32, end = 8 : i32} : tensor<8xi32, #b>
    %s = tt.splat %start : i32 -> tensor<8xi32, #b>
    %offset = arith.addi %r, %s : tensor<8xi32, #b>
    %limit = tt.splat %n : i32 -> tensor<8xi32, #b>
    %mask = arith.cmpi slt, %offset, %limit : tensor<8xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<8x!tt.ptr<i32>, #b>
    %ptr = tt.addptr %base, %offset : tensor<8x!tt.ptr<i32>, #b>, tensor<8xi32, #b>
    %v = tt.load %ptr, %mask : tensor<8x!tt.ptr<i32>, #b>
    tt.return'''


TASK='''    %x = tt.get_program_id x : i32
    %y = tt.get_program_id y : i32
    %zero = arith.constant 0 : i32
    %four = arith.constant 4 : i32
    %eight = arith.constant 8 : i32
    %stride_a = arith.constant 16 : i64
    %stride_b = arith.constant 32 : i64
    %tag = arith.cmpi eq, %y, %zero : i32
    %limit = arith.select %tag, %eight, %four : i32
    %weight = arith.select %tag, %a, %b : !tt.ptr<i32>
    %x64 = arith.extsi %x : i32 to i64
    %begin = scf.if %tag -> (i32) {
      %row = arith.muli %x64, %stride_a : i64
      %idx = arith.trunci %row : i64 to i32
      scf.yield %idx : i32
    } else {
      %row = arith.muli %x64, %stride_b : i64
      %idx = arith.trunci %row : i64 to i32
      scf.yield %idx : i32
    }
    %r = tt.make_range {start = 0 : i32, end = 8 : i32} : tensor<8xi32, #b>
    %t = tt.splat %limit : i32 -> tensor<8xi32, #b>
    %mask = arith.cmpi slt, %r, %t : tensor<8xi32, #b>
    %s = tt.splat %begin : i32 -> tensor<8xi32, #b>
    %offset = arith.addi %r, %s : tensor<8xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<8x!tt.ptr<i32>, #b>
    %ptr = tt.addptr %base, %offset : tensor<8x!tt.ptr<i32>, #b>, tensor<8xi32, #b>
    %v = tt.load %ptr, %mask : tensor<8x!tt.ptr<i32>, #b>
    %w = hcug.buffer_load %weight[%r], %mask : tensor<8xi32, #b>
    tt.return'''


class LaunchDomainContract(unittest.TestCase):
    def program(self,body=BODY):
        return Reader(ir(body,blocked(),args='%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}, %n: i32')).read()

    def test_second_grid_axis_has_its_actual_population(self):
        program=self.program();classes=launch_classes((64,2),program,{'sizes':{'n':10}})
        self.assertEqual(sum(row.cardinality for row in classes),128)
        self.assertEqual(sum(row.cardinality for row in classes if row.coordinates[1]==0),64)
        self.assertEqual(sum(row.cardinality for row in classes if row.coordinates[1]==1),64)

    def test_each_class_matches_every_actual_mask_in_a_small_launch(self):
        program=self.program();instance={'sizes':{'n':10}};domain=(4,2)
        classes=launch_classes(domain,program,instance)
        mask=next(value for value in program.values.values() if value.name=='%mask')
        for row in classes:
            reference=Evaluator(program,instance['sizes'],row.coordinates,domain)
            signature=[known(reference.evaluate(mask,(i,))) for i in range(8)]
            for x in range(domain[0]):
                for y in range(domain[1]):
                    xyz=(x,y,0)
                    if all(lo<=coordinate<hi and coordinate%period==residue
                           for coordinate,(lo,hi,period,residue) in zip(xyz,row.axes)):
                        evaluator=Evaluator(program,instance['sizes'],xyz,domain)
                        self.assertEqual([known(evaluator.evaluate(mask,(i,))) for i in range(8)],signature)

    def test_large_affine_launch_is_not_enumerated(self):
        classes=launch_classes((1<<20,2),self.program(),{'sizes':{'n':10}})
        self.assertEqual(sum(row.cardinality for row in classes),1<<21)
        self.assertLess(len(classes),16)

    def test_short_static_task_axis_proves_branch_addresses_and_read_scopes(self):
        from cost_model_ttgir.core.source_read_reuse import ReadScope, immutable_load_scopes
        args='%p: !tt.ptr<i32> {tt.divisibility = 64 : i32}, %a: !tt.ptr<i32>, %b: !tt.ptr<i32>'
        program=Reader(ir(TASK,blocked(),args=args)).read()
        instance={'provenance':{'compiler_buffer_bindings':{key:{'storage':key} for key in ('a','b','p')}}}
        domain=(1<<18,2)
        rows=launch_classes(domain,program,instance)
        self.assertEqual([(row.fixed_control,row.cardinality) for row in rows],
                         [(((1,y),),domain[0]) for y in range(2)])
        source,weights=(next(op for op in program.operations if op.opcode==name)
                        for name in ('tt.load','hcug.buffer_load'))
        self.assertNotIn(weights.uid,immutable_load_scopes(program,instance))
        mask=source.operands[1]
        for row,count in zip(rows,(8,4)):
            bound=Evaluator(program,{},row.coordinates,domain)
            self.assertEqual(sum(known(bound.evaluate(mask,(i,))) for i in range(8)),count)
            scopes=immutable_load_scopes(program,instance,control_pids=row.fixed_control,grid=domain)
            self.assertEqual(scopes[source.uid],ReadScope.CTA)
            self.assertEqual(scopes[weights.uid],ReadScope.LAUNCH)

    def test_static_task_axis_does_not_assume_a_wrapping_stride_is_affine(self):
        program=Reader(ir(TASK,blocked(),args='%p: !tt.ptr<i32>, %a: !tt.ptr<i32>, %b: !tt.ptr<i32>')).read()
        with self.assertRaises(DomainError):
            launch_classes((1<<28,2),program,{})

    def test_unproved_nonlinear_axis_is_not_a_midpoint_sample(self):
        body=BODY.replace('%start = arith.muli %y, %tile : i32',
                          '%square = arith.muli %y, %y : i32\n    %start = arith.muli %square, %tile : i32')
        program=self.program(body)
        from cost_model_ttgir.models.grid_domain import domain_points
        with self.assertRaises(DomainError):launch_classes((1,8),program,{'sizes':{'n':100}})
        self.assertEqual(domain_points((1,8),program,{'sizes':{'n':100}}),[(None,1.)])
        with self.assertRaises(DomainError):launch_classes((1,1<<20),program,{'sizes':{'n':100}})

    def test_nonlinear_iteration_axis_retains_every_feasible_frame(self):
        from cost_model_ttgir.models.grid_domain import iteration_classes
        from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
        from test_ttgir_hardware import PrimitiveFixture
        program=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant 6 : i32
    %limit = arith.constant 4 : i32
    scf.for %iv = %zero to %end step %one : i32 {
      %square = arith.muli %iv, %iv : i32
      %on = arith.cmpi slt, %square, %limit : i32
      scf.if %on {
        scf.yield
      }
      scf.yield
    }
    tt.return''')
        loop=next(op for op in program.operations if op.opcode=='scf.for')
        rows=iteration_classes(HardwareInference(program,PrimitiveFixture()),loop,[0,6,1],6,{})
        self.assertEqual({row['first'] for row in rows},set(range(6)))
        self.assertTrue(all(row['cardinality']==1 for row in rows))

