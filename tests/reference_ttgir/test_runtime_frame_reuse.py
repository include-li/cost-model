from dataclasses import asdict
import unittest
from unittest.mock import patch
from cost_model_ttgir.models.ttgir.runtime_facts import RuntimeFacts,AffineBinding,interval
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator,SSAValueBinding,known
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import ir,blocked,copy_ir,PrimitiveFixture
from test_ttgir_geometry_reuse import BODY as TRANSLATION_BODY
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.execution import execution_scope,memory_facts,packet_facts
from cost_model_ttgir.models.ttgir.expression_reuse import memory_fact_key
from cost_model_ttgir.models.ttgir.runtime_geometry import memory_prior,PriorSignature
from cost_model_ttgir.models.ttgir.ttgir_atomic_contracts import AtomicCohort
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class SyntheticAtomicCalibration(PrimitiveFixture):
    def atomic_burst_contract(self,key,count,waves,unique,scene):
        price=Price(10.,1.,'LDS_ATOMIC_SHARED','independent synthetic atomic equation','synthetic')
        return AtomicCohort(price,10.+count*waves,count*waves,{'source':'independent synthetic atomic equation'})


class RuntimeFrameTests(unittest.TestCase):
    def atomic_candidate(self,extra=False,domain=32):
        layouts=blocked()+'\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>\n#smem = #ttg.shared_memory'
        body='''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<128xi32, #b>
    %one = arith.constant dense<1> : tensor<128xi32, #b>
    %mask = arith.constant dense<'''+str(domain-1)+'''> : tensor<128xi32, #b>
'''+('    %changed = arith.xori %x, %one : tensor<128xi32, #b>\n' if extra else '')+'''    %offset = arith.andi '''+('%changed' if extra else '%x')+''', %mask : tensor<128xi32, #b>
    %allocation = ttg.local_alloc : () -> !ttg.memdesc<128xi32, #s, #smem, mutable>
    %pointer = "tle.local_pointers"(%allocation, %offset) : (!ttg.memdesc<128xi32, #s, #smem, mutable>, tensor<128xi32, #b>) -> tensor<128x!tt.ptr<i32, 3>, #b>
    %returned = tt.atomic_rmw add, relaxed, cta, %pointer, %one : (tensor<128x!tt.ptr<i32, 3>, #b>, tensor<128xi32, #b>) -> tensor<128xi32, #b>
    tt.return'''
        p=Reader(ir(body,layouts,args='%p: !tt.ptr<i32>')).read();p.analysis_policy=dict(DEFAULT_POLICY)
        return p

    def test_atomic_prior_reuses_its_certified_law_and_keeps_domain_and_base(self):
        programs=[self.atomic_candidate(),self.atomic_candidate(extra=True),self.atomic_candidate(domain=64)]
        calibration=SyntheticAtomicCalibration();references=[]
        for p in programs:
            h=HardwareInference(p,calibration);h.mechanism_facts={}
            references.append(h.plan(next(op for op in p.operations if op.opcode=='tt.atomic_rmw')))
        with execution_scope('fast'):
            for index,p in enumerate(programs):
                h=HardwareInference(p,calibration);h.mechanism_facts={};op=next(op for op in p.operations if op.opcode=='tt.atomic_rmw')
                if index==1:
                    with patch.object(h,'memory',side_effect=AssertionError('certified law was recomputed')):actual=h.plan(op)
                else:
                    with patch.object(h,'memory',wraps=h.memory) as calculation:actual=h.plan(op)
                    self.assertEqual(calculation.call_count,1)
                self.assertEqual(asdict(actual),asdict(references[index]))

    def test_failed_atomic_summary_never_enters_the_coarse_prior_cache(self):
        p=self.atomic_candidate();h=HardwareInference(p,SyntheticAtomicCalibration());h.mechanism_facts={}
        op=next(op for op in p.operations if op.opcode=='tt.atomic_rmw')
        with execution_scope('fast'),patch.object(h,'memory',return_value=Plan(latency=7.,demand={'VALU':1.})) as calculation:
            h.plan(op);h.plan(op)
            self.assertEqual(calculation.call_count,2);self.assertFalse(memory_facts())

    def test_unavailable_predicate_laws_reuse_geometry_without_reusing_payloads(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %zero = arith.constant dense<0> : tensor<256xi32, #b>
    %one = arith.constant dense<1> : tensor<256xi32, #b>
    EXTRA
    %mask = arith.cmpi slt, INPUT, %zero : tensor<256xi32, #b>
    %target = hcug.buffer_load %out[%r], %mask : tensor<256xi32, #b>
    tt.return'''
        calibration=PrimitiveFixture();programs=[];references=[]
        for extra,input_name in (('', '%x'),('%changed = arith.xori %x, %one : tensor<256xi32, #b>','%changed')):
            p=Reader(ir(body.replace('EXTRA',extra).replace('INPUT',input_name),blocked(4),args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>')).read();p.analysis_policy=dict(DEFAULT_POLICY)
            programs.append(p);h=HardwareInference(p,calibration);h.mechanism_facts={}
            references.append(h.plan(next(op for op in p.operations if op.results and op.results[0].name=='%target')))
        with execution_scope('fast'):
            for index,p in enumerate(programs):
                h=HardwareInference(p,calibration);h.mechanism_facts={};op=next(op for op in p.operations if op.results and op.results[0].name=='%target')
                if index:
                    with patch.object(h,'memory',side_effect=AssertionError('unavailable numeric DAG escaped law factoring')):actual=h.plan(op)
                else:actual=h.plan(op)
                self.assertEqual(asdict(actual),asdict(references[index]))

    def test_slice_node_identity_tracks_immutable_frames_rather_than_python_objects(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<64xi32, #b>
    %three = arith.constant dense<3> : tensor<64xi32, #b>
    %q = arith.divui %x, %three : tensor<64xi32, #b>
    tt.return'''
        p=Reader(ir(body,blocked(),args='%p: !tt.ptr<i32>')).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture());values={v.name:v for v in p.values.values()}
        binding=SSAValueBinding(h.eval,values['%x'])
        evaluators=[Evaluator(p,bindings={values['%x'].uid:binding},evaluation_epoch=epoch) for epoch in ((),(),((77,1),))]
        same=PriorSignature(local_slice=True);different=PriorSignature(local_slice=True)
        same_roots=tuple(same.value(e,values['%q']) for e in evaluators[:2])
        different_roots=tuple(different.value(e,values['%q']) for e in (evaluators[0],evaluators[2]))
        self.assertEqual(*same_roots);self.assertNotEqual(*different_roots)

    def test_equal_loop_bounds_do_not_identify_distinct_induction_variables(self):
        body='''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant 16 : i32
    scf.for %i = %zero to %end step %one {
      scf.yield
    }
    scf.for %j = %zero to %end step %one {
      scf.yield
    }
    tt.return'''
        p=Reader(ir(body,blocked())).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture());signature=PriorSignature(local_slice=True)
        roots=[signature.value(h.symbolic,op.induction) for op in p.operations if op.opcode=='scf.for']
        self.assertNotEqual(*roots)

    def test_shared_allocation_base_is_rebound_and_shared_encoding_is_not_ignored(self):
        layouts=blocked()+'\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>\n#smem = #ttg.shared_memory'
        body='''    %zero = arith.constant 0 : i32
    %allocation = ttg.local_alloc : () -> !ttg.memdesc<16xi32, #s, #smem, mutable>
    %pointer = "tle.local_pointers"(%allocation, %zero) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %loaded = tt.load %pointer : !tt.ptr<i32, 3>
    tt.return'''
        calibration=PrimitiveFixture();first_base=None
        with execution_scope('fast'):
            for index,(text,encoding) in enumerate(((body,layouts),(body.replace('    %allocation =','    %unused = arith.constant 17 : i32\n    %allocation ='),layouts),(body,layouts.replace('vec = 1','vec = 2')))):
                p=Reader(ir(text,encoding)).read();p.analysis_policy=dict(DEFAULT_POLICY)
                h=HardwareInference(p,calibration);h.mechanism_facts={};op=next(op for op in p.operations if op.opcode=='tt.load')
                reference=HardwareInference(p,calibration).plan(op)
                if index==1:
                    with patch.object(h,'memory',side_effect=AssertionError('base identity prevented geometry reuse')):actual=h.plan(op)
                    self.assertNotEqual(actual.memory_base,first_base)
                else:
                    with patch.object(h,'memory',wraps=h.memory) as calculation:actual=h.plan(op)
                    self.assertEqual(calculation.call_count,1)
                if index==0:first_base=actual.memory_base
                self.assertEqual(asdict(actual),asdict(reference))

    def test_memory_slice_retains_same_versus_distinct_unavailable_values(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %other = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %offset = arith.addi %x, SECOND : tensor<256xi32, #b>
    %target = hcug.buffer_load %out[%offset] : tensor<256xi32, #b>
    tt.return'''
        keys=[]
        for second in ('%x','%other'):
            p=Reader(ir(body.replace('SECOND',second),blocked(),args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>')).read();p.analysis_policy=dict(DEFAULT_POLICY)
            h=HardwareInference(p,PrimitiveFixture());op=next(op for op in p.operations if op.results and op.results[0].name=='%target')
            keys.append(memory_prior(h,op)[0])
        self.assertNotEqual(*keys)

    def test_memory_slice_ignores_unrelated_ssa_numbering_and_logical_layout_aliases(self):
        a=self.candidate();text=a.text.replace('    %r =','    %unused = arith.constant 733 : i32\n    %r =')
        # Insert a logical alias in the address path as well as an unrelated
        # operation; both change the full graph but preserve this memory.
        text=text.replace('    %x =','    %r2 = ttg.convert_layout %r : tensor<256xi32, #b> -> tensor<256xi32, #b>\n    %x =').replace('%p[%r]','%p[%r2]')
        b=Reader(text).read();b.analysis_policy=dict(DEFAULT_POLICY)
        self.assertNotEqual(memory_fact_key(a),memory_fact_key(b));calibration=PrimitiveFixture()
        with execution_scope('fast'):
            for index,p in enumerate((a,b)):
                h=HardwareInference(p,calibration);h.mechanism_facts={}
                op=next(op for op in p.operations if op.opcode=='hcug.buffer_load')
                if index:
                    reference=HardwareInference(p,calibration).plan(op)
                    with patch.object(h,'memory',side_effect=AssertionError('unrelated SSA invalidated slice')):actual=h.plan(op)
                    self.assertEqual(asdict(actual),asdict(reference))
                else:h.plan(op)

    def test_compiler_unknown_mask_and_bound_true_mask_keep_separate_certificates(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %bound = tt.splat %n : i32 -> tensor<256xi32, #b>
    %mask = arith.cmpi ult, %r, %bound : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    tt.return'''
        fixed=body.replace('tt.splat %n : i32 -> tensor<256xi32, #b>','arith.constant dense<1024> : tensor<256xi32, #b>')
        keys=[]
        for text in (body,fixed):
            p=Reader(ir(text,blocked(4),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %n: i32')).read();p.analysis_policy=dict(DEFAULT_POLICY)
            h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':1024}})
            keys.append(memory_prior(h,next(op for op in p.operations if op.opcode=='hcug.buffer_load'))[0])
        self.assertNotEqual(*keys)

    def candidate(self,other_spt=1,load_spt=4,alignment=16):
        layouts=blocked(load_spt)+'\n#other = #ttg.blocked<{sizePerThread = ['+str(other_spt)+'], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>'
        text=copy_ir(load_spt).replace(blocked(load_spt),layouts).replace('    tt.return','''    %copy = ttg.convert_layout %x : tensor<256xbf16, #b> -> tensor<256xbf16, #b>
    %view = ttg.convert_layout %x : tensor<256xbf16, #b> -> tensor<256xbf16, #other>
    tt.return''').replace('tt.divisibility = 16','tt.divisibility = '+str(alignment))
        p=Reader(text).read();p.analysis_policy=dict(DEFAULT_POLICY)
        return p

    def test_memory_facts_cross_candidates_with_same_ownership_but_not_other_layouts(self):
        a,b=self.candidate(1),self.candidate(8)
        self.assertEqual(memory_fact_key(a),memory_fact_key(b))
        calibration=PrimitiveFixture()
        with execution_scope('fast'):
            first=HardwareInference(a,calibration);first.mechanism_facts={}
            load=next(op for op in a.operations if op.opcode=='hcug.buffer_load')
            expected=asdict(first.plan(load))
            second=HardwareInference(b,calibration);second.mechanism_facts={}
            load=next(op for op in b.operations if op.opcode=='hcug.buffer_load')
            with patch.object(second,'memory',side_effect=AssertionError('same geometry recomputed')):
                actual=second.plan(load)
            self.assertEqual(asdict(actual),expected)
            actual.demand['MUTATION']=91
            self.assertNotIn('MUTATION',first.plan(next(op for op in a.operations if op.opcode=='hcug.buffer_load')).demand)
            changed=self.candidate(load_spt=1)
            third=HardwareInference(changed,calibration);third.mechanism_facts={}
            with patch.object(third,'memory',wraps=third.memory) as calculation:
                third.plan(next(op for op in changed.operations if op.opcode=='hcug.buffer_load'))
            self.assertEqual(calculation.call_count,1)

    def test_graph_alignment_calibration_and_request_boundaries_cannot_share_geometry(self):
        a,b=self.candidate(),self.candidate(alignment=1)
        self.assertNotEqual(memory_fact_key(a),memory_fact_key(b))
        calibration=PrimitiveFixture()
        with execution_scope('fast'):
            self.assertFalse(memory_facts());self.assertFalse(packet_facts())
            for p,cal in ((a,calibration),(b,calibration),(self.candidate(),PrimitiveFixture())):
                h=HardwareInference(p,cal);h.mechanism_facts={}
                with patch.object(h,'memory',wraps=h.memory) as calculation:
                    h.plan(next(op for op in p.operations if op.opcode=='hcug.buffer_load'))
                self.assertEqual(calculation.call_count,1)
                self.assertTrue(memory_facts())
        self.assertIsNone(memory_facts());self.assertIsNone(packet_facts())
        with execution_scope('fast'):
            self.assertFalse(memory_facts());self.assertFalse(packet_facts())

    def test_aligned_global_translation_reuses_geometry_across_pid_and_epoch(self):
        p=Reader(ir(TRANSLATION_BODY,blocked())).read();p.analysis_policy=dict(DEFAULT_POLICY)
        facts=RuntimeFacts();load=next(op for op in p.operations if op.opcode=='tt.load')
        for pid in (0,3):
            h=HardwareInference(p,PrimitiveFixture(),pid=(pid,0,0),grid=(4,));h.runtime_facts=facts;h.eval.runtime_facts=facts
            h.eval.evaluation_epoch=((77,pid),)
            fresh=HardwareInference(p,PrimitiveFixture(),pid=(pid,0,0),grid=(4,))
            fresh.eval.evaluation_epoch=h.eval.evaluation_epoch
            if pid:
                with patch.object(h,'memory',side_effect=AssertionError('aligned translation recalculated')):plan=h.plan(load)
            else:plan=h.plan(load)
            self.assertEqual(asdict(plan),asdict(fresh.plan(load)))

    def test_exact_frames_bind_epoch_sizes_and_mutation(self):
        p=Reader(copy_ir()).read();facts=RuntimeFacts();a=Evaluator(p);b=Evaluator(p)
        self.assertEqual(facts.frame(a),facts.frame(b))
        b.evaluation_epoch=((1,0),);self.assertNotEqual(facts.frame(a),facts.frame(b))
        b.evaluation_epoch=();b.sizes['N']=1;self.assertNotEqual(facts.frame(a),facts.frame(b))
        b.sizes.clear();self.assertEqual(facts.frame(a),facts.frame(b))
    def test_witness_reuses_geometry_not_mutable_plan_containers(self):
        p=Reader(copy_ir(4)).read();facts=RuntimeFacts();values=[]
        for witness in ('separate_dpp','fused_dpp'):
            hw=HardwareInference(p,PrimitiveFixture(),backend_scenario=witness)
            hw.runtime_facts=facts;hw.eval.runtime_facts=facts
            op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
            if values:
                with patch.object(hw,'memory',side_effect=AssertionError('recomputed')):plan=hw.plan(op)
            else:plan=hw.plan(op)
            values.append(asdict(plan));plan.demand['MUTATION']=1
        self.assertEqual(values[0],values[1]);self.assertNotIn('MUTATION',values[1]['demand'])
    def test_affine_snapshot_keeps_exact_coordinates(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %step = arith.constant dense<128> : tensor<64xi32, #b>
    %n = arith.addi %r, %step : tensor<64xi32, #b>
    tt.return''',blocked())).read()
        r=next(v for v in p.values.values() if v.name=='%r');n=next(v for v in p.values.values() if v.name=='%n')
        base=Evaluator(p);e=Evaluator(p,bindings={r.uid:SSAValueBinding(base,r)})
        binding=e.snapshot_binding(n);self.assertIsInstance(binding,AffineBinding)
        for c in (0,1,63):self.assertEqual(known(binding.resolve((c,))),c+128)


class CastCertificateTests(unittest.TestCase):
    def test_no_translation_certificate_across_integer_truncation_wrap(self):
        from cost_model_ttgir.models.ttgir.runtime_facts import address_form
        for delta,expected in [(0,(0,63)),(200,None)]:
            text=ir("""    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %wide = arith.extsi %r : tensor<64xi32, #b> to tensor<64xi64, #b>
    %d = arith.constant dense<"""+str(delta)+"""> : tensor<64xi64, #b>
    %sum = arith.addi %wide, %d : tensor<64xi64, #b>
    %small = arith.trunci %sum : tensor<64xi64, #b> to tensor<64xi8, #b>
    tt.return""",blocked())
            p=Reader(text).read();value=next(v for v in p.values.values() if v.name=='%small');e=Evaluator(p)
            self.assertEqual(interval(e,value),expected)
            self.assertEqual(address_form(e,value,RuntimeFacts()) is None,expected is None)


class ReuseAdmissionTests(unittest.TestCase):
    def test_single_witness_does_not_pay_exact_frame_or_coordinate_cache_tax(self):
        p=Reader(copy_ir(4)).read();facts=RuntimeFacts(share_witnesses=False)
        hw=HardwareInference(p,PrimitiveFixture());hw.runtime_facts=facts;hw.eval.runtime_facts=facts
        op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        with patch.object(facts,'frame',side_effect=AssertionError('unnecessary frame cache')):
            plan=hw.plan(op)
            self.assertGreater(plan.demand.get('VMEM',0),0)
        self.assertFalse(facts.values)
