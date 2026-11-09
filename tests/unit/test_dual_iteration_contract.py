"""The exception requires actual failed proofs in both input layers."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from cost_model_mix.iterations import IterationResolver
from cost_model_mix.analysis_policy import DEFAULT_POLICY
from cost_model_mix.models.ttgir.ttgir_model import TTGIRModel
from cost_model_mix.models.ttgir.ttgir_ir import Evaluator


TTGIR='''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32, ttg.target = "hip:gfx936", "ttg.threads-per-warp" = 64 : i32} {
  tt.func public @kernel(%p: !tt.ptr<i32>, %n: i32) {
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %cap = arith.constant 64 : i32
    %loaded = tt.load %p : !tt.ptr<i32>
    %end = arith.minsi %loaded, %cap : i32
    scf.for %iv = %zero to %end step %one : i32 {
      scf.yield
    } loc(#loc1)
    tt.return
  }
}
#loc1 = loc("/synthetic/iteration.py":12:0)
'''
ASM=''' .file 1 "/synthetic" "iteration.py"
.LBB0_0:
 s_mov_b32 s0,0
 s_branch .LBB0_1
.LBB0_1:
 .loc 1 12 0
 s_add_i32 s0,s0,1
 s_cmp_lt_i32 s0,BOUND
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 s_endpgm
'''


class DualIterationContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Predictor initializes analysis modules before entering artifact-only
        # read guards. Exercise that same initialization boundary here.
        from cost_model_mix.api import Predictor
        cls.initialized_predictor=Predictor({})

    def resolve(self,temp,bound):
        root=Path(temp);tt=root/'kernel.ttgir';native=root/'kernel.amdgcn'
        tt.write_text(TTGIR);native.write_text(ASM.replace('BOUND',bound))
        typed=TTGIRModel(SimpleNamespace())
        typed.analysis_policy=dict(DEFAULT_POLICY)
        candidate=dict(id='candidate',layers={'ttgir':{'kernels':[{'ttgir':str(tt)}]},
            'isa':{'kernels':[{'ttgir':str(tt),'amdgcn':str(native)}]}})
        paths={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in (tt,native)}
        request=dict(instance={'sizes':{'n':128}},read_contract={'ttgir':{str(tt):paths[str(tt)]},'isa':paths})
        resolution=IterationResolver(typed,SimpleNamespace()).resolve(request,candidate)
        typed.iteration_resolution=resolution
        program=typed.program({'ttgir':str(tt)})
        loop=next(op for op in program.operations if op.opcode=='scf.for')
        return resolution,Evaluator(program,{'n':128}).loop_count(loop)

    def test_native_known_count_forbids_a_ttgir_midpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            resolution,(count,_)=self.resolve(temp,'3')
        self.assertIsNone(count)
        self.assertFalse(resolution.permitted_sources)

    def test_only_same_source_both_unknown_gets_the_iteration_exception(self):
        with tempfile.TemporaryDirectory() as temp:
            resolution,(count,proof)=self.resolve(temp,'s5')
        self.assertEqual(count,32)
        self.assertEqual(resolution.permitted_sources,{('/synthetic/iteration.py',12)})
        self.assertTrue(proof['dual_layer_iteration_permission']['both_layers_unknown'])

