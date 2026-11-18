"""Finite source ownership may guide native loads only with full bindings."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

from cost_model_mix.models.native.geometry import analyze_memory
from cost_model_mix.models.native.ttgir_guidance import geometry_from_ttgir
from cost_model_mix.models.ttgir.ttgir_ir import Reader

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'reference_ttgir'))
from test_ttgir_hardware import PrimitiveFixture


IR='''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @test(%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}) {
  %zero = arith.constant 0 : i32
  %one = arith.constant 1 : i32
  %two = arith.constant 2 : i32
  %size = arith.constant 64 : i32
  %limit = arith.constant dense<64> : tensor<64xi32, #b>
  %other = arith.constant dense<0> : tensor<64xi32, #b>
  %lane = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
  scf.for %iv = %zero to %two step %one : i32 {
    %offset = arith.muli %iv, %size : i32
    %shift = tt.splat %offset : i32 -> tensor<64xi32, #b>
    %index = arith.addi %lane, %shift : tensor<64xi32, #b>
    %mask = arith.cmpi ult, %index, %limit : tensor<64xi32, #b>
    %value = hcug.buffer_load %p[%index], %mask, %other : tensor<64xi32, #b> loc(#load)
    scf.yield
  } loc(#loop)
  tt.return
}
}
#load = loc("kernel.py":7:4)
#loop = loc("kernel.py":8:1)
'''.replace('#load','#loc0').replace('#loop','#loc1')


class GeometryGuidance(unittest.TestCase):
    def evaluate(self,*,count=2,member=3,generated_lds=False,global_only=True,all_inactive=False):
        with tempfile.TemporaryDirectory() as directory:
            text=IR
            instance={}
            if all_inactive:
                text=text.replace('%p: !tt.ptr<i32> {tt.divisibility = 16 : i32})','%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}, %bound: i32)')
                text=text.replace('%limit = arith.constant dense<64> : tensor<64xi32, #b>','%limit = tt.splat %bound : i32 -> tensor<64xi32, #b>')
                instance={'sizes':{'bound':0}}
            path=Path(directory)/'kernel.ttgir';path.write_text(text)
            program=Reader(text).read()
            native=SimpleNamespace(ttgir_model=SimpleNamespace(cal=PrimitiveFixture(),program=lambda record:program))
            instruction=SimpleNamespace(kind='vmem_load',width=4,opcode='buffer_load_dword',operands='',source_location=('kernel.py',7,4),index=3)
            instructions=[instruction]
            if generated_lds:instructions.append(SimpleNamespace(kind='lds_store',width=8,opcode='ds_write2_b32',operands='',source_location=('generated.py',2,1),index=4))
            kernel=SimpleNamespace(paths={'ttgir':str(path)},resources={'num_waves':1},instructions=instructions,
                proved_loop_counts=[{'source_location':('kernel.py',8,1),'count':count,'instructions':frozenset((member,))}])
            return geometry_from_ttgir(native,kernel,instance,SimpleNamespace(grid_shape=(1,)),global_only=global_only)

    def test_every_iteration_class_contributes_with_its_true_cardinality(self):
        rows=self.evaluate()
        self.assertIsNotNone(rows)
        self.assertEqual(rows[0]['waves'][0]['active_lanes'],32)
        self.assertEqual(rows[0]['waves'][0]['lines'],2)

    def test_partial_unroll_and_hoisted_memory_are_not_misattributed(self):
        self.assertIsNone(self.evaluate(count=1))
        self.assertIsNone(self.evaluate(member=99))

    def test_zero_request_class_keeps_its_emitted_access_binding(self):
        rows=self.evaluate(all_inactive=True)
        self.assertIsNotNone(rows)
        self.assertTrue(rows)
        self.assertTrue(all(sum(wave['lines'] for wave in row['waves'])==0 for row in rows))

    def test_generated_lds_does_not_hide_matchable_global_ownership(self):
        self.assertIsNotNone(self.evaluate(generated_lds=True))
        self.assertIsNone(self.evaluate(generated_lds=True,global_only=False))

    def test_filtered_llvm_keeps_lds_address_data_dependencies(self):
        text='''define void @kernel(ptr %index, ptr addrspace(3) %shared) {
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %ip = getelementptr i32, ptr %index, i32 %tid
  %value = load i32, ptr %ip
  %pointer = getelementptr i32, ptr addrspace(3) %shared, i32 %value
  store i32 7, ptr addrspace(3) %pointer
  %after = load i32, ptr addrspace(3) %pointer
  ret void
}'''
        wanted=frozenset(('lds_load','lds_store','lds_atomic'))
        full=analyze_memory(text,1,include_execution=True)
        partial=analyze_memory(text,1,include_execution=True,memory_kinds=wanted)
        self.assertEqual(partial,[row for row in full if row['kind'] in wanted or row['kind']=='execution_scope'])


if __name__=='__main__':
    unittest.main()
