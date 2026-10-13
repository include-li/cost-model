import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cost_model_mix.models.ttgir.calibration import Price
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_mix.models.ttgir.ttgir_model import TTGIRDifferentialModel, IRDependencyScheduler

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT/'logs/ttgir-only/tmp'


class PrimitiveFixture:
    # These synthetic primitive contracts test equations/mechanisms, not
    # measured operator ordering. The real calibration is never fitted here.
    device = {'compute_units':80,'max_blocks_per_cu':16,'max_waves_per_cu':40,'vgpr_words_per_cu':196608,'lds_bytes_per_cu':65536,'allocation_granule_vgpr':4}
    hashes = {'fixture':'synthetic independent primitive equations'}
    cache_knees = {'boundaries':[65536,1048576],'source':'fixture capacity knees'}
    def price(self,inst,cache='L2',conflict=1):
        family = 'VMEM' if inst.kind.startswith('vmem') else 'MATRIX' if inst.kind == 'matrix' else 'LGKM' if inst.kind.startswith('lds') or inst.kind == 'shuffle' else 'SFU' if inst.kind == 'sfu' else 'VALU'
        latency = 100 if family == 'VMEM' else 16 if family == 'MATRIX' else 20 if family == 'LGKM' else 4
        return Price(latency*conflict,1*conflict,family,'independent test fixture','synthetic')
    def barrier(self,waves): return Price(12,12,'SYNC','test barrier','synthetic')
    def topology(self,*args,**kwargs): return {'factor':1.,'evidence':'synthetic'}
    def phase_conflict(self,*args,**kwargs): return {'factor':1,'evidence':'synthetic'}


def ir(body,layouts,warps=1,args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<bf16> {tt.divisibility = 16 : i32}'):
    return layouts+'\nmodule attributes {"ttg.num-warps" = '+str(warps)+' : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {\n  tt.func public @fixture('+args+') {\n'+body+'\n  }\n}\n'


def blocked(s=1,w=1): return '#b = #ttg.blocked<{sizePerThread = ['+str(s)+'], threadsPerWarp = [64], warpsPerCTA = ['+str(w)+'], order = [0]}>'


def copy_ir(s=1):
    return ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
    hcug.buffer_store %x, %out[%r] : tensor<256xbf16, #b>
    tt.return''',blocked(s))


class TTGIRHardwareTests(unittest.TestCase):
    def hw(self,text): return HardwareInference(Reader(text).read(),PrimitiveFixture(),{'sizes':{'n':256}})

    def test_vector_width_is_ownership_not_tensor_count(self):
        for size,width,count in ((1,2,4),(2,4,2),(4,8,1)):
            h = self.hw(copy_ir(size)); op = next(o for o in h.p.operations if o.opcode == 'hcug.buffer_load'); p = h.plan(op)
            self.assertEqual(p.geometry[0]['width'],width)
            self.assertEqual(len(p.lookups),count)

    def test_no_assumed_vectorization_with_unaligned_pointer(self):
        h = self.hw(copy_ir(4).replace('tt.divisibility = 16','tt.divisibility = 1'))
        p = h.plan(next(o for o in h.p.operations if o.opcode == 'hcug.buffer_load'))
        self.assertEqual(p.geometry[0]['width'],2)

    def test_mask_prevents_boundary_vectorization(self):
        text = copy_ir(4).replace('    %x = hcug.buffer_load', '    %n = arith.constant dense<255> : tensor<256xi32, #b>\n    %m = arith.cmpi slt, %r, %n : tensor<256xi32, #b>\n    %x = hcug.buffer_load').replace('%p[%r] :','%p[%r], %m :')
        h = self.hw(text); p = h.plan(next(o for o in h.p.operations if o.opcode == 'hcug.buffer_load'))
        self.assertEqual(p.geometry[0]['width'],2)

    def test_memory_requests_are_not_latency_summed(self):
        h = self.hw(copy_ir(1)); p = h.plan(next(o for o in h.p.operations if o.opcode == 'hcug.buffer_load'))
        self.assertEqual(p.latency,103)
        self.assertLess(p.latency,4*100)
        self.assertEqual(p.demand['VMEM'],4)

    def test_reduction_basis_discriminates_cross_wave(self):
        template = '''    %x = arith.constant dense<1.0> : tensor<512xf32, #b>
    %s = "tt.reduce"(%x) <{axis = 0 : i32}> ({
    ^bb0(%a: f32, %b0: f32):
      %r = arith.addf %a, %b0 : f32
      tt.reduce.return %r : f32
    }) : (tensor<512xf32, #b>) -> f32
    tt.return'''
        a = self.hw(ir(template,blocked(1,2),2)); b = self.hw(ir(template,blocked(1,1),1))
        pa = a.plan(next(o for o in a.p.operations if o.opcode == 'tt.reduce')); pb = b.plan(next(o for o in b.p.operations if o.opcode == 'tt.reduce'))
        self.assertEqual(pa.geometry[-1]['cross_wave_extent'],2)
        self.assertEqual(pb.geometry[-1]['cross_wave_extent'],1)
        self.assertEqual(pa.barriers,2); self.assertEqual(pb.barriers,0)

    def test_mmac_duplicate_waves_do_not_disappear(self):
        for warps in (4,8):
            layouts = '#m = #ttg.amd_mfma<{version = 3, warpsPerCTA = ['+str(warps)+',1], instrShape = [16,16,16], mmacLayout = 1}>'
            text = ir('''    %a = arith.constant dense<1.0> : tensor<16x16xbf16, #ttg.dot_op<{opIdx = 0, parent = #m, kWidth = 4}>>
    %b0 = arith.constant dense<1.0> : tensor<16x512xbf16, #ttg.dot_op<{opIdx = 1, parent = #m, kWidth = 4}>>
    %c = arith.constant dense<0.0> : tensor<16x512xf32, #m>
    %x = tt.dot %a, %b0, %c : tensor<16x16xbf16, #ttg.dot_op<{opIdx = 0, parent = #m, kWidth = 4}>> * tensor<16x512xbf16, #ttg.dot_op<{opIdx = 1, parent = #m, kWidth = 4}>> -> tensor<16x512xf32, #m>
    tt.return''',layouts,warps)
            h = self.hw(text); p = h.plan(next(o for o in h.p.operations if o.opcode == 'tt.dot'))
            self.assertEqual(p.geometry[-1]['instructions_per_wave'],32)
            self.assertEqual(p.geometry[-1]['replicated_work_waves'],warps)
            self.assertEqual(p.demand['MATRIX'],32*warps)

    def test_true_matrix_k_recurrence(self):
        layouts = '#m = #ttg.amd_mfma<{version = 3, warpsPerCTA = [1,1], instrShape = [16,16,16], mmacLayout = 1}>'
        text = ir('''    %a = arith.constant dense<1.0> : tensor<16x64xbf16, #ttg.dot_op<{opIdx = 0, parent = #m, kWidth = 4}>>
    %b0 = arith.constant dense<1.0> : tensor<64x16xbf16, #ttg.dot_op<{opIdx = 1, parent = #m, kWidth = 4}>>
    %c = arith.constant dense<0.0> : tensor<16x16xf32, #m>
    %x = tt.dot %a, %b0, %c : tensor<16x64xbf16, #ttg.dot_op<{opIdx = 0, parent = #m, kWidth = 4}>> * tensor<64x16xbf16, #ttg.dot_op<{opIdx = 1, parent = #m, kWidth = 4}>> -> tensor<16x16xf32, #m>
    tt.return''',layouts)
        h = self.hw(text); p = h.plan(next(o for o in h.p.operations if o.opcode == 'tt.dot'))
        self.assertEqual(p.latency,4*16)

    def test_loop_repeats_service_not_every_independent_memory_latency(self):
        body = '''    %lo = arith.constant 0 : i32
    %hi = arith.constant 4 : i32
    %step = arith.constant 1 : i32
    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    scf.for %iv = %lo to %hi step %step : i32 {
      %x = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
      scf.yield
    }
    tt.return'''
        h = self.hw(ir(body,blocked())); schedule = IRDependencyScheduler(h).schedule(h.p.root)
        self.assertEqual(schedule.loops[0]['trip_count'],4)
        self.assertEqual(schedule.demand['VMEM'],16)
        self.assertLess(schedule.critical,4*100)

    def test_local_pointer_address_space_from_ttgir(self):
        text = ir('''    %alloc = ttg.local_alloc : () -> !ttg.memdesc<16xi32, #s, #smem, mutable>
    %i = arith.constant 3 : i32
    %ptr = "tle.local_pointers"(%alloc, %i) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %x = tt.load %ptr : !tt.ptr<i32, 3>
    tt.return''','#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>\n#smem = #ttg.shared_memory')
        h = self.hw(text); p = h.plan(next(o for o in h.p.operations if o.opcode == 'tt.load'))
        self.assertEqual(p.lookups[0]['kind'],'lds_load')
        self.assertTrue(p.memory_base.startswith('shared:'))

    def test_a_a_zero_and_swap_antisymmetry_without_backend_io(self):
        TMP.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            a,b = Path(tmp)/'a.ttgir',Path(tmp)/'b.ttgir'; a.write_text(copy_ir(1)); b.write_text(copy_ir(4))
            case = {'id':'opaque','baseline':{'kernels':[{'ttgir':str(a),'llir':str(Path(tmp)/'never.llir'),'amdgcn':str(Path(tmp)/'never.amdgcn'),'metadata':str(Path(tmp)/'privileged_metadata.json')}]},
                    'candidate':{'kernels':[{'ttgir':str(b),'llir':str(Path(tmp)/'never.llir'),'amdgcn':str(Path(tmp)/'never.amdgcn'),'metadata':str(Path(tmp)/'privileged_metadata.json')}]},'instance':{'sizes':{'n':256}}}
            model = TTGIRDifferentialModel(PrimitiveFixture()); original = Path.open
            def guard(path,*args,**kwargs):
                if path.suffix in ('.llir','.amdgcn','.hsaco') or path.name == 'privileged_metadata.json': raise AssertionError('Backend I/O attempted')
                return original(path,*args,**kwargs)
            with mock.patch.object(Path,'open',guard),mock.patch('cost_model_mix.models.ttgir.model.extract_kernel',side_effect=AssertionError('native fallback attempted')):
                ab = model.compare(case)
                aa = copy.deepcopy(case); aa['candidate'] = copy.deepcopy(aa['baseline']); self.assertEqual(model.compare(aa)['delta_cost'],0.)
                ba = copy.deepcopy(case); ba['baseline'],ba['candidate'] = ba['candidate'],ba['baseline']; inverse = model.compare(ba)
                self.assertAlmostEqual(ab['delta_cost'],-inverse['delta_cost'])
                self.assertLess(ab['delta_cost'],0)
                self.assertFalse(ab['backend_artifacts_read'])

    def test_file_and_winner_name_are_not_features(self):
        TMP.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            a,b = Path(tmp)/'optimized.ttgir',Path(tmp)/'rejected.ttgir'; a.write_text(copy_ir(1)); b.write_text(copy_ir(1).replace('@fixture','@slow').replace('%r','%index'))
            case = {'baseline':{'kernels':[{'ttgir':str(a)}]},'candidate':{'kernels':[{'ttgir':str(b)}]},'instance':{'sizes':{'n':256}}}
            result = TTGIRDifferentialModel(PrimitiveFixture()).compare(case)
            self.assertEqual(result['delta_cost'],0.)


if __name__ == '__main__': unittest.main()


class ScalarWaveExecutionScopeTests(unittest.TestCase):
    def hardware(self,body):
        return HardwareInference(Reader(ir(body,blocked(w=4),warps=4,args='%x: i32, %y: i32, %f: f32')).read(),PrimitiveFixture())
    def test_uniform_integer_scalar_is_one_instruction_in_each_wave(self):
        h=self.hardware("""    %r = arith.addi %x, %y : i32
    tt.return""");p=h.plan(next(op for op in h.p.operations if op.opcode=='arith.addi'))
        self.assertEqual(p.lookups[0]['issued_waves'],4);self.assertEqual(p.lookups[0]['kind'],'salu')
    def test_scalar_float_instruction_executes_in_all_waves(self):
        h=self.hardware("""    %r = arith.mulf %f, %f : f32
    tt.return""");p=h.plan(next(op for op in h.p.operations if op.opcode=='arith.mulf'))
        self.assertEqual(p.lookups[0]['issued_waves'],4);self.assertEqual(p.demand['VALU'],4)
    def test_scalar_special_function_is_not_once_per_workgroup(self):
        h=self.hardware("""    %r = math.rsqrt %f : f32
    tt.return""");p=h.plan(next(op for op in h.p.operations if op.opcode=='math.rsqrt'))
        self.assertEqual(p.lookups[0]['issued_waves'],4);self.assertEqual(p.demand['SFU'],4)
