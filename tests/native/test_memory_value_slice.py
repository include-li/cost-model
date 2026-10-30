import unittest
from cost_model_mix.models.native.geometry import analyze_memory,memory_value_slice


class MemorySliceTests(unittest.TestCase):
    def compare(self,text):
        a=analyze_memory(text,2,include_execution=True)
        b=analyze_memory(text,2,include_execution=True,use_value_slice=False)
        self.assertEqual(a,b)

    def test_global_payload_is_not_an_address_fact(self):
        text='''define void @k(ptr %p, ptr %out) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %ptr = getelementptr float, ptr %p, i32 %tid
 %value = load float, ptr %ptr
 %exp = call float @llvm.exp.f32(float %value)
 %dst = getelementptr float, ptr %out, i32 %tid
 store float %exp, ptr %dst
 ret void
}'''
        self.assertNotIn('%exp',memory_value_slice(text));self.compare(text)

    def test_shared_payload_and_loaded_index_remain_live(self):
        text='''define void @k(ptr %p, ptr %out, ptr addrspace(3) %scratch) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %ptr = getelementptr i32, ptr %p, i32 %tid
 %index = load i32, ptr %ptr
 %next = add i32 %index, 3
 store i32 %next, ptr addrspace(3) %scratch
 %restored = load i32, ptr addrspace(3) %scratch
 %dst = getelementptr i32, ptr %out, i32 %restored
 store i32 %tid, ptr %dst
 ret void
}'''
        self.assertIn('%next',memory_value_slice(text));self.assertIn('%index',memory_value_slice(text));self.compare(text)

    def test_branch_conditions_keep_their_full_value_closure(self):
        text='''define void @k(ptr %p, ptr %out) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %limited = and i32 %tid, 1
 %cond = icmp eq i32 %limited, 0
 br i1 %cond, label %yes, label %no
yes:
 store i32 %tid, ptr %out
 br label %no
no:
 ret void
}'''
        self.assertIn('%limited',memory_value_slice(text));self.compare(text)

    def test_raw_buffer_store_payload_not_descriptor_or_offset_removed(self):
        text='''define void @k(ptr %p) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %res = call ptr @llvm.amdgcn.make.buffer.rsrc.p0(ptr %p, i16 0, i32 2147483646, i32 0)
 %payload = call float @llvm.exp.f32(float 0.0)
 %off = mul i32 %tid, 4
 call void @llvm.amdgcn.raw.ptr.buffer.store.f32(float %payload, ptr %res, i32 %off, i32 0, i32 0)
 ret void
}'''
        live=memory_value_slice(text);self.assertNotIn('%payload',live);self.assertIn('%res',live);self.assertIn('%off',live);self.compare(text)

class SharedPayloadDemandTests(unittest.TestCase):
    def test_shared_result_used_only_as_output_payload_is_not_geometry_work(self):
        text='''define void @k(ptr %p, ptr %out, ptr addrspace(3) %scratch) {
entry:
 %value = load float, ptr %p
 %exp = call float @llvm.exp.f32(float %value)
 store float %exp, ptr addrspace(3) %scratch
 %restored = load float, ptr addrspace(3) %scratch
 store float %restored, ptr %out
 ret void
}'''
        live=memory_value_slice(text)
        self.assertNotIn('%exp',live);self.assertNotIn('%restored',live)
        self.assertEqual(analyze_memory(text,4,include_execution=True),analyze_memory(text,4,include_execution=True,use_value_slice=False))

class UniformInterpretationTests(unittest.TestCase):
    def test_uniform_compression_and_control_slicing_match_original_lane_vectors(self):
        from cost_model_mix.models.native.geometry import LaneAnalyzer
        class Uncompressed(LaneAnalyzer):
            def broadcast(self,v):return [v]*self.n
            def compact_values(self,values):return values
        text='''define void @k(ptr %p, ptr %out, i32 %n) {
entry:
 %pid = call i32 @llvm.amdgcn.workgroup.id.x()
 %sum = add i32 %n, 7
 %offset = mul i32 %pid, 4
 %ptr = getelementptr i32, ptr %p, i32 %offset
 %index = load i32, ptr %ptr
 %cond = icmp slt i32 %index, %sum
 %chosen = select i1 %cond, i32 %index, i32 %sum
 %dst = getelementptr i32, ptr %out, i32 %chosen
 store i32 %index, ptr %dst
 ret void
}'''
        for waves in (1,2,4,8):
            for pid in (0,1,19):
                fast=LaneAnalyzer(text,waves,{'n':37},(pid,0,0),collect_execution=True,slice_values=True)
                full=Uncompressed(text,waves,{'n':37},(pid,0,0),collect_execution=True)
                a=[x.geometry() for x in fast.run()]+fast.execution_geometry()
                b=[x.geometry() for x in full.run()]+full.execution_geometry()
                self.assertEqual(a,b)

class ControlMemoryDemandTests(unittest.TestCase):
    def test_control_only_shared_payload_is_not_evaluated_as_tensor_data(self):
        from cost_model_mix.models.native.geometry import LaneAnalyzer
        class Uncompressed(LaneAnalyzer):
            def broadcast(self,v):return [v]*self.n
            def compact_values(self,v):return v
        text='''define void @k(ptr %p, ptr %out, ptr addrspace(3) %scratch) {
entry:
 %v = load float, ptr %p
 %exp = call float @llvm.exp.f32(float %v)
 store float %exp, ptr addrspace(3) %scratch
 %loaded = load float, ptr addrspace(3) %scratch
 %cond = fcmp ogt float %loaded, 0.0
 %index = select i1 %cond, i32 0, i32 1
 %dst = getelementptr i32, ptr %out, i32 %index
 store i32 7, ptr %dst
 br i1 %cond, label %yes, label %no
yes:
 store i32 1, ptr %out
 br label %no
no:
 ret void
}'''
        fast=LaneAnalyzer(text,4,collect_execution=True,slice_values=True)
        full=Uncompressed(text,4,collect_execution=True)
        a=[x.geometry() for x in fast.run()]+fast.execution_geometry()
        b=[x.geometry() for x in full.run()]+full.execution_geometry()
        self.assertEqual(a,b)
        self.assertNotIn('%exp',fast.relevant_values)
        self.assertNotIn('%loaded',fast.data_needed)
        self.assertIn('%loaded',fast.control_needed)
        self.assertFalse(fast.track_shared_data)

class ExactExpressionIdentityTests(unittest.TestCase):
    def test_cached_keys_keep_exact_representation_including_float_types(self):
        from cost_model_mix.models.native.geometry import Expr,expression
        for v in (Expr(0),Expr(-0.0),Expr(1.0,(('s',1.0),)),Expr.symbol('x'*400),Expr.symbol('ptr:%input')):
            old=repr((v.const,v.terms));self.assertEqual(v.key(),old);self.assertEqual(v.key(),old)
        self.assertEqual(expression(True).key(),repr((1,())))
        self.assertEqual(Expr(-0.0).times(1.0).key(),repr((-0.0,())))

class BufferControlDemandTests(unittest.TestCase):
    def test_buffer_control_load_stops_before_payload_expression(self):
        from cost_model_mix.models.native.geometry import LaneAnalyzer
        text='''define void @k(ptr %p, ptr %out) {
entry:
 %res = call ptr @llvm.amdgcn.make.buffer.rsrc.p0(ptr %p, i16 0, i32 2147483646, i32 0)
 %v = call i32 @llvm.amdgcn.raw.ptr.buffer.load.i32(ptr %res, i32 0, i32 0, i32 0)
 %c = icmp sgt i32 %v, 0
 %selected = select i1 %c, i32 0, i32 1
 %ptr = getelementptr i32, ptr %out, i32 %selected
 store i32 1, ptr %ptr
 ret void
}'''
        fast=LaneAnalyzer(text,4,slice_values=True);full=LaneAnalyzer(text,4)
        self.assertEqual([a.geometry() for a in fast.run()],[a.geometry() for a in full.run()])
        self.assertIn('%v',fast.control_needed);self.assertNotIn('%v',fast.data_needed)
