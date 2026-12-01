import unittest
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler,Schedule
from cost_model_ttgir.models.ttgir.ttgir_memory_contracts import lds_independent_burst_price,vmem_independent_burst
from test_ttgir_hardware import ir,blocked,PrimitiveFixture


class CodegenAndEntryTests(unittest.TestCase):
    def mask(self,aligned):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %limit = tt.splat %n : i32 -> tensor<256xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    hcug.buffer_store %x, %out[%r], %mask : tensor<256xbf16, #b>
    tt.return'''
        args='%p: !tt.ptr<bf16>, %out: !tt.ptr<bf16>, %n: i32'+(' {tt.divisibility = 16 : i32}' if aligned else '')
        p=Reader(ir(body,blocked(4),args=args)).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':256}})
        return h.plan(next(op for op in p.operations if op.opcode=='arith.cmpi'))

    def test_proven_vector_predicate_is_issued_once_per_register_group(self):
        self.assertEqual(self.mask(True).lookups[0]['inferred_instructions_per_wave'],1)

    def test_runtime_bound_cannot_prove_compile_mask_grouping(self):
        self.assertEqual(self.mask(False).lookups[0]['inferred_instructions_per_wave'],4)

    def test_scattered_registers_preserve_existing_broadcast_cse(self):
        body='''    %flag = tt.splat %f : i1 -> tensor<256xi1, #b>
    tt.return'''
        p=Reader(ir(body,blocked(1),args='%f: i1')).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture())
        value=next(op.results[0] for op in p.operations if op.opcode=='tt.splat')
        self.assertEqual(h.compiler_component_groups(value),1)

    def test_loop_invariant_wait_is_not_a_publication_recurrence(self):
        body='''    %c0 = arith.constant 0 : i32
    %c8 = arith.constant 8 : i32
    %c1 = arith.constant 1 : i32
    %two = arith.constant 2.0 : f32
    scf.for %i = %c0 to %c8 step %c1 : i32 {
      %value = arith.mulf %x, %two : f32
      tt.store %out, %value : !tt.ptr<f32>
      gpu.barrier
      scf.yield
    }
    tt.return'''
        text=ir(body,blocked(),args='%p: !tt.ptr<f32>, %out: !tt.ptr<f32>, %x: f32')
        costs=[]
        for wait in (0.,900.):
            p=Reader(text).read();p.analysis_policy=dict(DEFAULT_POLICY)
            h=HardwareInference(p,PrimitiveFixture())
            x=next(v for v in p.arguments if v.name=='%x')
            state=IRDependencyScheduler(h).schedule(p.root,initial_state=Schedule(ready={x.uid:wait}))
            self.assertFalse(state.unknown)
            self.assertTrue(any(r.get('trip_count')==8 for r in state.loops))
            costs.append(state.critical)
        self.assertAlmostEqual(costs[1]-costs[0],900.)

    def test_nonmonotone_finite_curve_cannot_reprice_single_issue(self):
        class Fixture(PrimitiveFixture):
            def rows(self,table,**kwargs):
                return [{'issue_batch_medians':'{"1":40,"2":216,"4":156,"8":742,"16":864}',
                         'issue_initial_interval_cycles':'176','issue_steady_slope_cycles':'53'}]
        old=Price(52.,53.,'LGKM','fixture:conflict=1')
        result,proof=lds_independent_burst_price(Fixture(),old,'ds_write_b16',2,1)
        self.assertEqual(result.interval,53.)
        self.assertIsNone(proof)
        self.assertEqual(result.evidence,'measured_steady_rate_fallback')

    def test_native_issue_and_completion_service_remain_separate(self):
        class Fixture(PrimitiveFixture):
            def price(self,inst,**kwargs):
                return Price(50.,4.,'LGKM','native primitive fixture',service_interval=6.,
                             issue_batch_cycles=((1,4.),(2,8.),(4,16.)))
        h=HardwareInference(Reader(ir('    tt.return',blocked())).read(),Fixture())
        plan=h.primitive('ds_read_b32','lds_load',4,4)
        self.assertEqual(plan.issue_demand,{'LGKM':16.})
        self.assertEqual(plan.demand,{'LGKM':16.,'LDS_MEMORY':24.})
        self.assertEqual(plan.latency,68.)
        self.assertEqual(plan.wave_demand['LDS_MEMORY',0],24.)

    def test_narrow_store_keeps_partial_word_bank_contention(self):
        import json
        from cost_model_ttgir.models.ttgir.calibration import Calibration
        cal=object.__new__(Calibration)
        phases=json.dumps([list(range(32)),list(range(32,64))])
        cal.tables={'global_cache_lds/current/lds_phase_model.csv':[
            {'instruction':'ds_write_b32','width_bytes':'4','phase_groups':phases},
            {'instruction':'ds_read_b32','width_bytes':'4','phase_groups':phases}]}
        for stride,expected in ((1,4),(4,1)):
            geometry={'lds_lane_offsets':[{'active':True,'unknown':False,'constant':lane*stride,
                       'bank_terms':[],'symbol_group':''} for lane in range(64)]}
            actual=cal.phase_conflict('ds_write_b8',geometry)
            self.assertEqual(actual['factor'],expected)
            self.assertFalse(actual['narrow_phase_directly_measured'])
        self.assertEqual(cal.phase_conflict('ds_read_u8',{'lds_lane_offsets':[
            {'active':True,'unknown':False,'constant':lane,'bank_terms':[],'symbol_group':''} for lane in range(64)]})['factor'],1)


if __name__=='__main__':unittest.main()
