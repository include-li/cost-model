import unittest
from cost_model_mix.models.native.geometry import Expr,LaneAnalyzer,Access
class GeometryTests(unittest.TestCase):
    def test_affine_group_and_known_alignment(self):
        a=Expr.symbol('index').times(128).plus(Expr(3))
        self.assertEqual(a.plus(a.times(-1)).known(),0)
    def test_contiguous_offsets(self):
        a=Access('vmem_load',4,'%a',[Expr(i*4) for i in range(64)],[True]*64,'entry','%v','test')
        self.assertEqual(a.geometry()['waves'][0]['lines'],4)
    def test_symbolic_common_translation_covers_exact_affine_byte_phases(self):
        for stride in (1,4,64,128):
            offsets=[Expr.symbol('index').times(stride).plus(Expr(lane*4)) for lane in range(64)]
            access=Access('vmem_load',4,'%a',offsets,[True]*64,'entry','%v','test')
            result=access.geometry()['waves'][0]
            exact=max(len({byte//64 for lane in range(64)
                           for byte in range(value*stride+lane*4,value*stride+lane*4+4)})
                      for value in range(64))
            self.assertEqual(result['lines'],exact)
            self.assertTrue(result['symbolic_phase_bound'])

    def test_symbolic_launch_coordinate_remains_a_native_symbol(self):
        from cost_model_mix.models.grid_domain import coordinates
        text='''define void @k(ptr addrspace(1) %a) {
entry:
%pid = call i32 @llvm.amdgcn.workgroup.id.x()
%tid = call i32 @llvm.amdgcn.workitem.id.x()
%offset = add i32 %pid, %tid
%p = getelementptr i32, ptr addrspace(1) %a, i32 %offset
%v = load i32, ptr addrspace(1) %p
ret void
}'''
        access=LaneAnalyzer(text,program_ids=coordinates(None,(8,))).run()[0]
        self.assertTrue(access.geometry()['waves'][0]['symbolic_phase_bound'])
    def test_broadcast_loaded_index_group(self):
        ir='''define void @k(ptr addrspace(1) %a, ptr addrspace(1) %idx) {
entry:
%tid = call i32 @llvm.amdgcn.workitem.id.x()
%ip = getelementptr i32, ptr addrspace(1) %idx, i32 0
%i = load i32, ptr addrspace(1) %ip
%base = mul i32 %i, 128
%off = add i32 %base, %tid
%p = getelementptr i32, ptr addrspace(1) %a, i32 %off
%v = load i32, ptr addrspace(1) %p
ret void
}'''
        rows=LaneAnalyzer(ir).run();g=rows[-1].geometry()['waves'][0]
        self.assertEqual(g['groups'],1);self.assertEqual(g['lines'],4)
    def test_masked_wave(self):
        ir='''define void @k(ptr addrspace(1) %a) {
entry:
%tid = call i32 @llvm.amdgcn.workitem.id.x()
%c = icmp ult i32 %tid, 16
br i1 %c, label %yes, label %end
yes:
%p = getelementptr i32, ptr addrspace(1) %a, i32 %tid
%v = load i32, ptr addrspace(1) %p
br label %end
end:
ret void
}'''
        a=LaneAnalyzer(ir).run()[0]
        self.assertEqual(a.geometry()['waves'][0]['active_lanes'],16)
if __name__=='__main__':unittest.main()

class BufferIntrinsicTests(unittest.TestCase):
    def test_void_store_and_vector_width(self):
        text='''define void @k(ptr addrspace(1) %a) {
entry:
%tid = call i32 @llvm.amdgcn.workitem.id.x()
%off = shl i32 %tid, 4
%desc = bitcast ptr addrspace(1) %a to <4 x i32>
%x = call <4 x i32> @llvm.amdgcn.raw.buffer.load.v4i32(<4 x i32> %desc, i32 %off, i32 0, i32 0)
call void @llvm.amdgcn.raw.buffer.store.v4i32(<4 x i32> %x, <4 x i32> %desc, i32 %off, i32 0, i32 0)
ret void
}'''
        rows=LaneAnalyzer(text).run();self.assertEqual([r.kind for r in rows],['vmem_load','vmem_store']);self.assertEqual([r.width for r in rows],[16,16]);self.assertEqual(rows[1].geometry()['waves'][0]['lines'],16)
    def test_compact_vector_size(self):
        from cost_model_mix.models.native.geometry import size_of
        self.assertEqual(size_of('v4i32'),16);self.assertEqual(size_of('v2bf16'),4)

class UnknownControlFlowTests(unittest.TestCase):
    def test_opaque_i1_value_does_not_force_then_branch_true(self):
        text='''define void @k(ptr addrspace(1) %a) {
entry:
%unknown = call i1 @unknown_predicate()
br i1 %unknown, label %then, label %else
then:
%x = load i32, ptr addrspace(1) %a
br label %end
else:
%y = load i32, ptr addrspace(1) %a
br label %end
end:
ret void
}'''
        rows=LaneAnalyzer(text).run();self.assertEqual(len(rows),2);self.assertEqual([sum(a.active) for a in rows],[64,64])

class BoundedRawPointerBufferTests(unittest.TestCase):
    def test_ptr_intrinsic_and_lowered_oob_predicate(self):
        text='''define void @k(ptr addrspace(1) %a, i32 %H) {
entry:
%tid = call i32 @llvm.amdgcn.workitem.id.x()
%desc = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %a, i16 0, i32 2147483646, i32 159744)
%mask = icmp slt i32 %tid, %H
%bytes = shl i32 %tid, 1
%off = select i1 %mask, i32 %bytes, i32 -2147483648
%x = call i16 @llvm.amdgcn.raw.ptr.buffer.load.i16(ptr addrspace(8) %desc, i32 %off, i32 0, i32 0)
call void @llvm.amdgcn.raw.ptr.buffer.store.i16(i16 %x, ptr addrspace(8) %desc, i32 %off, i32 0, i32 0)
ret void
}'''
        rows=LaneAnalyzer(text,sizes={'H':16}).run();self.assertEqual(len(rows),2);self.assertEqual([sum(x.active) for x in rows],[16,16]);g=rows[0].geometry();self.assertEqual(g['issued_waves'],1);self.assertEqual(g['out_of_bounds_lanes'],48)
    def test_all_oob_has_zero_requests_not_zero_opcode_issues(self):
        text='''define void @k(ptr addrspace(1) %a) {
entry:
%desc = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %a, i16 0, i32 2147483646, i32 159744)
%x = call i16 @llvm.amdgcn.raw.ptr.buffer.load.i16(ptr addrspace(8) %desc, i32 -2147483648, i32 0, i32 0)
ret void
}'''
        a=LaneAnalyzer(text).run()[0];self.assertEqual(sum(a.active),0);self.assertEqual(a.geometry()['issued_waves'],1)

class HalfWaveTransactionTests(unittest.TestCase):
    def test_sparse_active_lanes_touch_same_line_in_both_halfwaves(self):
        offsets=[Expr((lane//4)*4) for lane in range(64)];mask=[lane%4==0 for lane in range(64)]
        g=Access('vmem_store',4,'%out',offsets,mask,'entry','%v','test').geometry()['waves'][0]
        self.assertEqual(g['lines'],1);self.assertEqual(g['phase32_lines'],2);self.assertEqual(g['active_lanes'],16)
    def test_contiguous_halfwaves_do_not_duplicate_full_lines(self):
        g=Access('vmem_store',4,'%out',[Expr(i*4) for i in range(64)],[True]*64,'entry','%v','test').geometry()['waves'][0]
        self.assertEqual(g['lines'],4);self.assertEqual(g['phase32_lines'],4)

class UnknownPredicateMemoryTests(unittest.TestCase):
    def test_unknown_compare_does_not_abort_all_memory_extraction(self):
        from cost_model_mix.models.native.geometry import analyze_memory
        ir='''define void @k(ptr %input, ptr %output, i32 %limit) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %v = load i32, ptr %input
 %cond = icmp ult i32 %v, %limit
 %flag = and i1 %cond, true
 br i1 %flag, label %write, label %exit
write:
 store i32 %tid, ptr %output
 br label %exit
exit:
 ret void
}'''
        rows=analyze_memory(ir,1)
        self.assertEqual([r['kind'] for r in rows],['vmem_load','vmem_store'])
        self.assertTrue(rows[-1]['unknown_control'])
        self.assertEqual(rows[-1]['waves'][0]['active_lanes'],64)
    def test_conditional_shared_store_is_not_a_proven_value(self):
        from cost_model_mix.models.native.geometry import LaneAnalyzer
        ir='''define void @k(ptr %input, ptr addrspace(3) %shared, i32 %limit) {
entry:
 %v = load i32, ptr %input
 %cond = icmp ult i32 %v, %limit
 br i1 %cond, label %write, label %exit
write:
 store i32 7, ptr addrspace(3) %shared
 br label %exit
exit:
 %after = load i32, ptr addrspace(3) %shared
 ret void
}'''
        analyzer=LaneAnalyzer(ir,1);analyzer.run()
        self.assertTrue(all(v.known() is None for v in analyzer.values['%after']))
