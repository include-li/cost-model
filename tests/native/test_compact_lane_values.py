import unittest
from cost_model_mix.models.native.geometry import LaneAnalyzer,Expr,_UniformValues


class CompactLaneValues(unittest.TestCase):
    def test_broadcast_sequence_has_full_list_semantics_without_lane_storage(self):
        value=Expr.symbol('pointer')
        compact=_UniformValues(value,1024)
        self.assertEqual(compact,[value]*1024)
        self.assertEqual(list(compact[1:10:2]),[value]*5)
        self.assertIs(compact[-1],value)
        with self.assertRaises(IndexError):compact[1024]
        self.assertFalse(_UniformValues(value,0))

    def test_repeated_lane_operations_match_complete_scalar_evaluation(self):
        h=LaneAnalyzer('',16);x=Expr.symbol('x');y=Expr.symbol('y')
        a=[x,y]*512;b=[Expr(3)]*1024
        for operation in ['add','sub','mul','and','udiv']:
            expected=[h.binary(operation,[left],[right])[0] for left,right in zip(a,b)]
            self.assertEqual(list(h.binary(operation,a,b)),expected)
        expected=[h.compare('eq',[left],[right])[0] for left,right in zip(a,b)]
        self.assertEqual(list(h.compare('eq',a,b)),expected)

    def test_geometry_is_unchanged_by_uniform_storage(self):
        text='''define amdgpu_kernel void @test(ptr %p, i32 %n) {
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %index = add i32 %tid, %n
  %address = getelementptr i32, ptr %p, i32 %index
  %value = load i32, ptr %address
  ret void
}'''
        compact=LaneAnalyzer(text,4,{'n':128});dense=LaneAnalyzer(text,4,{'n':128})
        dense.broadcast=lambda value:[value]*dense.n
        self.assertEqual([r.geometry() for r in compact.run()],[r.geometry() for r in dense.run()])

    def test_releasing_dead_values_preserves_phi_and_memory_geometry(self):
        text='''define amdgpu_kernel void @test(ptr %p, i32 %n) {
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %condition = icmp ult i32 %tid, 32
  br i1 %condition, label %left, label %right
left:
  %a = add i32 %tid, %n
  br label %join
right:
  %b = add i32 %tid, 128
  br label %join
join:
  %index = phi i32 [ %a, %left ], [ %b, %right ]
  %address = getelementptr i32, ptr %p, i32 %index
  %value = load i32, ptr %address
  ret void
}'''
        retained=LaneAnalyzer(text,4,{'n':64},collect_execution=True)
        released=LaneAnalyzer(text,4,{'n':64},collect_execution=True,retain_values=False)
        self.assertEqual([r.geometry() for r in retained.run()],[r.geometry() for r in released.run()])
        self.assertEqual(retained.execution_geometry(),released.execution_geometry())
        self.assertLess(len(released.values),len(retained.values))
