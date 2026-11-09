import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cost_model_mix.models.native.ttgir_guidance import geometry_from_ttgir
from cost_model_mix.models.ttgir.ttgir_ir import Reader


class TTGIRGuidanceTests(unittest.TestCase):
    def fixtures(self,directory,width=2,line=7):
        text='''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @test(%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}) {
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %value = hcug.buffer_load %p[%r] : tensor<64xbf16, #b> loc(#loc0)
    tt.return
  }
}
#loc0 = loc("kernel.py":7:4)
'''
        path=Path(directory)/'kernel.ttgir';path.write_text(text);program=Reader(text).read()
        # Use the real primitive fixture; no kernel timings or winners exist.
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'reference_ttgir'))
        from test_ttgir_hardware import PrimitiveFixture
        typed=SimpleNamespace(cal=PrimitiveFixture(),program=lambda record:program)
        instruction=SimpleNamespace(kind='vmem_load',width=width,opcode='global_load_ushort',operands='',source_location=('kernel.py',line,4))
        kernel=SimpleNamespace(paths={'ttgir':str(path)},resources={'num_waves':1},instructions=[instruction])
        return SimpleNamespace(ttgir_model=typed),kernel,SimpleNamespace(grid_shape=(1,))

    def test_matching_finalized_ownership_supplies_native_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            native,kernel,context=self.fixtures(d)
            rows=geometry_from_ttgir(native,kernel,{},context)
            self.assertIsNotNone(rows);self.assertEqual(rows[0]['width'],2)
            self.assertEqual(rows[0]['waves'][0]['active_lanes'],64)
            self.assertTrue(rows[0]['ttgir_geometry_guidance']['memory_kind_width_checked'])

    def test_width_and_source_mismatch_retain_llvm_analysis(self):
        for width,line in [(4,7),(2,8)]:
            with tempfile.TemporaryDirectory() as d:
                native,kernel,context=self.fixtures(d,width,line)
                self.assertIsNone(geometry_from_ttgir(native,kernel,{},context))

    def test_known_loop_uses_one_frame_only_after_invariance_proof(self):
        for changing in (False,True):
            with tempfile.TemporaryDirectory() as d:
                native,kernel,context=self.fixtures(d)
                path=Path(kernel.paths['ttgir']);text=path.read_text()
                loop='''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant 4 : i32
    scf.for %iv = %zero to %end step %one : i32 {
'''
                load='    %value = hcug.buffer_load %p[%r] : tensor<64xbf16, #b> loc(#loc0)'
                body=load
                if changing:
                    body='''    %shift = tt.splat %iv : i32 -> tensor<64xi32, #b>
    %index = arith.addi %r, %shift : tensor<64xi32, #b>
'''+load.replace('%p[%r]','%p[%index]')
                text=text.replace(load,loop+body+'\n    scf.yield\n    }')
                path.write_text(text);program=Reader(text).read()
                native.ttgir_model.program=lambda record:program
                rows=geometry_from_ttgir(native,kernel,{},context)
                if changing:self.assertIsNone(rows)
                else:self.assertIsNotNone(rows)
