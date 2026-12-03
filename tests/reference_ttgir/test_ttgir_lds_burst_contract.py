import unittest
from types import SimpleNamespace
from unittest import mock
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_memory_contracts import lds_independent_burst_price
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

class LDSBurstFixture(PrimitiveFixture):
    def rows(self,table,**conditions):
        if table=='global_cache_lds/current/lds_core_performance.csv' and conditions=={'instruction':'ds_read_b32','bank_conflict':1}:
            return [{'instruction':'ds_read_b32','width_bytes':'4','bank_conflict':'1','issue_batch_medians':'{"1":28,"2":44,"4":76,"8":140,"16":492}',
                     'issue_initial_interval_cycles':'16','issue_steady_slope_cycles':'36'}]
        return []
    def price(self,inst,**kwargs):
        if inst.kind=='lds_load':return Price(33.8515625,36,'LGKM','global_cache_lds/current/lds_core_performance.csv:ds_read_b32:conflict=1')
        return super().price(inst,**kwargs)

class IndependentLDSBurstContractTests(unittest.TestCase):
    def price(self,n):return lds_independent_burst_price(LDSBurstFixture(),Price(34,36,'LGKM','lds_core:conflict=1'),'ds_read_b32',4,n)
    def test_one_request_uses_low_load_interval_not_queue_backpressure(self):
        price,proof=self.price(1);self.assertEqual(price.interval,16);self.assertEqual(price.latency,34);self.assertEqual(proof['issue_span_after_first'],0)
    def test_short_burst_matches_measured_issue_increment(self):
        price,proof=self.price(4);self.assertEqual(price.interval,16);self.assertEqual(proof['issue_span_after_first'],48)
    def test_long_burst_retains_measured_backpressure(self):
        price,proof=self.price(16);self.assertEqual(proof['issue_span_after_first'],464);self.assertEqual(price.interval,30)
        self.assertFalse(proof['beyond_measured_burst_extrapolation'])
    def test_interpolation_between_measured_lengths_is_explicit(self):
        price,proof=self.price(3);self.assertEqual(proof['issue_span_after_first'],32);self.assertEqual(price.interval,16)
    def test_extrapolation_cannot_be_hidden_as_measured(self):
        price,proof=self.price(20);self.assertTrue(proof['beyond_measured_burst_extrapolation']);self.assertEqual(proof['issue_span_after_first'],608)
    def test_missing_contract_preserves_old_family_price(self):
        old=Price(34,36,'LGKM','synthetic');new,proof=lds_independent_burst_price(LDSBurstFixture(),old,'ds_read_b64',8,1)
        self.assertIs(old,new);self.assertIsNone(proof)
    def test_primitive_latency_is_one_completion_tail_plus_issue_span(self):
        h=HardwareInference(Reader(ir('    tt.return',blocked())).read(),LDSBurstFixture())
        p=h.primitive('ds_read_b32','lds_load',4,4)
        self.assertEqual(p.demand['LGKM'],64);self.assertEqual(p.latency,33.8515625+48)


class SharedConversionBurstTests(unittest.TestCase):
    """Synthetic scratch repetitions, independent of operator timing labels."""
    def conversion(self,groups):
        from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
        from cost_model_ttgir.models.ttgir.calibration import Price
        layouts = ('#a = #ttg.blocked<{sizePerThread = [2,1], threadsPerWarp = [8,8], warpsPerCTA = [2,1], order = [0,1]}>\n'
                   '#b = #ttg.blocked<{sizePerThread = [1,2], threadsPerWarp = [8,8], warpsPerCTA = [1,2], order = [1,0]}>')
        p=Reader(ir('    %x = arith.constant dense<1.0> : tensor<32x32xf32, #a>\n'
                    '    %y = ttg.convert_layout %x : tensor<32x32xf32, #a> -> tensor<32x32xf32, #b>\n'
                    '    tt.return',layouts,warps=2)).read()
        class Fixture(LDSBurstFixture):
            def price(self,inst,**kwargs):
                if inst.kind in ('lds_load','lds_store'):
                    return Price(34,36,'LGKM','synthetic:conflict=1')
                return super().price(inst,**kwargs)
            def rows(self,table,**conditions):
                conditions=dict(conditions);conditions['instruction']='ds_read_b32'
                return super().rows(table,**conditions)
        class Exchange:
            scratch_bytes=256;bitwidth=32;vector=()
            repetition_count=max(rep for reg,vec,rep in groups)+1
            def register_groups(self,layout):return groups
            def geometry(self,*args,**kwargs):return {'width':4,'synthetic':True}
            def as_dict(self):return {'repetitions':self.repetition_count,'synthetic':True}
        h=HardwareInference(p,Fixture())
        with mock.patch('cost_model_ttgir.models.ttgir.ttgir_hardware.shared_exchange_map',return_value=Exchange()):
            return h.conversion(next(o for o in p.operations if o.opcode=='ttg.convert_layout'))

    def test_one_homogeneous_burst_per_direction_binds_wave_results(self):
        for groups in ([(0, 1, 0)], [(0, 1, 0), (1, 1, 0)]):
            plan = self.conversion(groups)
            self.assertEqual([phase.layout_scratch_wave_read for phase in plan.ordered_phases],
                             [False, False, True])
            self.assertEqual([phase.layout_scratch_wave_store for phase in plan.ordered_phases],
                             [True, False, False])
        reused = self.conversion([(0, 1, 0), (1, 1, 1)])
        self.assertFalse(any(phase.layout_scratch_wave_read or phase.layout_scratch_wave_store
                             for phase in reused.ordered_phases))

    def test_homogeneous_direction_is_one_measured_burst_not_drained_singles(self):
        p=self.conversion([(r,1,0) for r in range(16)])
        requests=[r for r in p.lookups if r['kind'].startswith('lds_')]
        self.assertEqual(len(requests),2)
        self.assertTrue(all(r['inferred_instructions_per_wave']==16 for r in requests))
        self.assertTrue(all(r['lds_burst_contract']['issue_span_after_first']==464 for r in requests))
        self.assertEqual(p.demand['LGKM'],2*2*480)

    def test_repetitions_are_not_merged_across_scratch_reuse_fences(self):
        p=self.conversion([(r,1,rep) for rep in range(2) for r in range(8)])
        keys=[r['primitive'] for r in p.lookups]
        self.assertEqual(keys,['ds_write_b32','s_barrier','ds_read_b32','s_barrier',
                               'ds_write_b32','s_barrier','ds_read_b32'])
        self.assertEqual(p.barriers,3)
        self.assertTrue(all(r['inferred_instructions_per_wave']==8 for r in p.lookups if r['kind'].startswith('lds_')))
        self.assertEqual(p.demand['LGKM'],4*2*128)
        self.assertFalse(any(r.get('lds_burst_contract',{}).get('beyond_measured_burst_extrapolation') for r in p.lookups))

    def test_different_widths_retain_separate_independent_calibration_contracts(self):
        p=self.conversion([(0,1,0),(1,2,0),(3,1,0)])
        keys=[r['primitive'] for r in p.lookups if r['kind'].startswith('lds_')]
        self.assertEqual(keys,['ds_write_b32','ds_write_b64','ds_write_b32',
                               'ds_read_b32','ds_read_b64','ds_read_b32'])
        self.assertTrue(all(r['inferred_instructions_per_wave']==1 for r in p.lookups if r['kind'].startswith('lds_')))

    def test_wave_reachable_scratch_needs_cta_publication_for_replicated_warps(self):
        h = HardwareInference(Reader(ir('    tt.return', blocked(1, 2), warps=2)).read(), LDSBurstFixture())
        old_type = SimpleNamespace(bits=32, element='f32')
        new_type = SimpleNamespace(bits=32, element='f32')
        op = SimpleNamespace(operands=(SimpleNamespace(typ=old_type),), results=(SimpleNamespace(typ=new_type),))

        def layout(registers, lanes, warp):
            return LinearLayout((512 if warp else 256,), tuple(tuple((x,) for x in axis)
                                                              for axis in (registers, lanes, (warp,), ())))

        for warp in (0, 256):
            # Two lane/register basis swaps require the pinned shared path.
            src = layout((64, 128), (1, 2, 4, 8, 16, 32), warp)
            dst = layout((1, 2), (64, 128, 4, 8, 16, 32), warp)
            with mock.patch.object(h, 'layout', side_effect=lambda typ: src if typ is old_type else dst):
                p = h.conversion(op)
            self.assertEqual(p.geometry[0]['ownership_conversion']['kind'], 'wave')
            self.assertEqual(p.geometry[1]['wave_exchange_decomposition']['algorithm'], 'warp_shared')
            self.assertEqual(p.geometry[-1]['warp_synchronous'], bool(warp))
            self.assertEqual(bool(p.barriers), not warp)
