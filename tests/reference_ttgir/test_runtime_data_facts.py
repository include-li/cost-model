import unittest
from types import SimpleNamespace
from unittest import mock
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Pointer
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.runtime_facts import RuntimeFacts
from cost_model_ttgir.models.ttgir.runtime_estimates import coordinate_axes,runtime_dependent
from cost_model_ttgir.models.ttgir.predicate_estimates import compile_literal, uniform_compile_literal, evaluator_estimates,PredicateFacts
from cost_model_ttgir.models.ttgir.runtime_geometry import PriorSignature
from cost_model_ttgir.models.ttgir.runtime_atomics import estimate_cohort
from cost_model_ttgir.models.ttgir.ttgir_atomic_contracts import AtomicCohort
from cost_model_ttgir.models.ttgir.ttgir_atomic_contracts import AtomicContracts,DEFAULT_ASSET
import json
from test_ttgir_hardware import ir,blocked,PrimitiveFixture


MASK='''    %zero = arith.constant 0 : i32
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %data = tt.load %flag : !tt.ptr<i32>
    %on = arith.cmpi ne, %data, %zero : i32
    %mask = tt.splat %on : i1 -> tensor<64xi1, #b>
    %value = hcug.buffer_load %p[%r], %mask : tensor<64xbf16, #b>
    tt.return'''


class RuntimeDataFacts(unittest.TestCase):
    def test_predicate_scene_preserves_correlated_events_and_known_shape_masks(self):
        base=self.proof_hardware().p.text
        extra='''    %changed = arith.xori %x, %one : tensor<1024xi32, #b>
    %other = arith.cmpi slt, %changed, %zero : tensor<1024xi32, #b>
    %duplicate = arith.cmpi slt, %x, %zero : tensor<1024xi32, #b>
    %same = arith.andi %cmp, %cmp : tensor<1024xi1, #b>
    %different = arith.andi %cmp, %other : tensor<1024xi1, #b>
    %shaped = arith.andi %cmp, %shape_mask : tensor<1024xi1, #b>
'''
        p=Reader(base.replace('    %y =',extra+'    %y =')).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture());values={v.name:v for v in p.values.values()};signature=PriorSignature(local_slice=True)
        scene=lambda name:signature.predicate_scene(h.eval,values[name])
        self.assertEqual(scene('%cmp'),scene('%duplicate'))
        self.assertNotEqual(scene('%same'),scene('%different'))
        estimates=evaluator_estimates(h.eval)
        self.assertEqual(estimates.estimate(values['%same'],(17,))[0],1.)
        self.assertEqual(estimates.estimate(values['%different'],(17,))[0],1.)
        self.assertEqual(estimates.activity(values['%same'],(17,)),1.)
        self.assertEqual(estimates.activity(values['%different'],(17,)),1.)
        self.assertEqual(estimates.estimate(values['%shaped'],(900,))[0],0.)
        self.assertNotEqual(scene('%shaped'),scene('%cmp'))

    def test_compiled_predicate_program_matches_reference_at_every_known_and_unknown_lane(self):
        for masked in (False,True):
            for policy in (False,True):
                h=self.proof_hardware(mask=masked);h.p.analysis_policy['runtime_data_estimates']=policy
                for evaluator in (h.symbolic,h.eval):
                    hardware=SimpleNamespace(eval=evaluator)
                    fast=PredicateFacts(hardware);reference=PredicateFacts(hardware);reference.compiled=False
                    for value in h.p.values.values():
                        if not value.typ.shape:continue
                        for i in range(value.typ.shape[0]):
                            coordinate=(i,)
                            self.assertEqual(fast.literal(value,coordinate),reference.literal(value,coordinate),(masked,policy,value.name,i))
                            if value.typ.element=='i1':
                                self.assertEqual(fast.estimate(value,coordinate),reference.estimate(value,coordinate),(masked,policy,value.name,i))
                                event=reference.estimate(value,coordinate)
                                self.assertEqual(fast.activity(value,coordinate),event[0] if event is not None else None,(masked,policy,value.name,i))

    def proof_hardware(self,mask=None):
        load='hcug.buffer_load %p[%r]'+(', %shape_mask, %zero' if mask else '')
        body='''    %r = tt.make_range {start = 0 : i32, end = 1024 : i32} : tensor<1024xi32, #b>
    %zero = arith.constant dense<0> : tensor<1024xi32, #b>
    %one = arith.constant dense<1> : tensor<1024xi32, #b>
    %limit = arith.constant dense<512> : tensor<1024xi32, #b>
    %shape_mask = arith.cmpi ult, %r, %limit : tensor<1024xi32, #b>
    %x = '''+load+''' : tensor<1024xi32, #b>
    %cmp = arith.cmpi slt, %x, %zero : tensor<1024xi32, #b>
    %remainder = arith.remui %x, %one : tensor<1024xi32, #b>
    %y = arith.select %cmp, %x, %r : tensor<1024xi32, #b>
    hcug.buffer_store %y, %out[%r] : tensor<1024xi32, #b>
    tt.return'''
        p=Reader(ir(body,blocked(4,4),warps=4,args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY)
        return HardwareInference(p,PrimitiveFixture())

    def test_unavailable_constant_proof_is_uniform_without_uniform_payloads(self):
        h=self.proof_hardware();values={v.name:v for v in h.p.values.values()}
        self.assertTrue(coordinate_axes(values['%cmp'],h.p))
        self.assertEqual(uniform_compile_literal(h.symbolic,values['%cmp']),(True,None))
        for coordinate in ((0,),(63,),(900,)):
            self.assertIsNone(compile_literal(h.symbolic,values['%cmp'],coordinate))
        self.assertEqual(uniform_compile_literal(h.symbolic,values['%remainder']),(True,0))

    def test_uniform_unknown_does_not_erase_a_runtime_select(self):
        demands=[]
        for policy in (False,True):
            h=self.proof_hardware();h.p.analysis_policy['runtime_data_estimates']=policy
            op=next(o for o in h.p.operations if o.opcode=='arith.select')
            plan=h.arithmetic(op)
            self.assertTrue(plan.demand)
            demands.append(plan.demand)
            if policy:
                self.assertEqual(h.compile_proof_stats.get('select_owner_queries',0),0)
                self.assertEqual(h.compile_proof_stats['select_uniform_unavailable'],1)
        self.assertEqual(*demands)

    def test_masked_load_preserves_coordinate_dependent_known_fallbacks(self):
        h=self.proof_hardware(mask=True);values={v.name:v for v in h.p.values.values()}
        self.assertEqual(uniform_compile_literal(h.symbolic,values['%x']),(False,None))
        self.assertIsNone(compile_literal(h.symbolic,values['%x'],(3,)))
        self.assertEqual(compile_literal(h.symbolic,values['%x'],(900,)),0)
        self.assertIsNone(compile_literal(h.symbolic,values['%cmp'],(3,)))
        self.assertEqual(compile_literal(h.symbolic,values['%cmp'],(900,)),0)

    def test_select_register_proof_matches_all_owners_for_lane_and_wave_choices(self):
        for limit in (2,128,512,1000):
            h=self.proof_hardware();op=next(o for o in h.p.operations if o.opcode=='arith.select')
            values={v.name:v for v in h.p.values.values()}
            values['%limit'].producer.attrs['literal']='dense<'+str(limit)+'>'
            op.operands[0]=values['%shape_mask'];layout=h.layout(op.results[0].typ)
            expected=[]
            for register in range(layout.extent('register')):
                if not layout.canonical_owner(register):continue
                selected={compile_literal(h.symbolic,op.operands[0],layout.apply(register,lane,warp)) for warp in range(h.p.warps) for lane in range(64)}
                if selected not in ({0},{1}):expected.append(register)
            self.assertEqual(h._select_registers(op,layout),tuple(expected),limit)

    def test_predicate_proofs_are_rebuilt_after_binding_size_pid_grid_or_epoch_changes(self):
        h=self.proof_hardware();evaluator=h.eval
        previous=evaluator_estimates(evaluator)
        changes=(lambda:evaluator.bindings.__setitem__(h.p.arguments[0].uid,0),
                 lambda:evaluator.sizes.__setitem__('n',7),lambda:setattr(evaluator,'pid',(1,0,0)),
                 lambda:setattr(evaluator,'grid',(9,1,1)),lambda:setattr(evaluator,'evaluation_epoch',((99,1),)))
        for change in changes:
            change();current=evaluator_estimates(evaluator)
            self.assertIsNot(previous,current);previous=current

    def test_wide_atomic_anchor_is_conditioned_without_weakening_strict_contract(self):
        contracts=AtomicContracts(json.loads(DEFAULT_ASSET.read_text()),str(DEFAULT_ASSET))
        for returning in (False,True):
            primitive='ds_add_rtn_u32' if returning else 'ds_add_u32'
            self.assertIsNone(contracts.cohort(primitive,2,8,32))
            point=contracts.routing_anchor(primitive,2,8,32)
            row=contracts.curves[(returning,8,32,'shared_wave_addresses')]
            self.assertEqual(point.completion,row['completion_medians']['2'])
            self.assertEqual(point.service_work,2*row['completion_service_cycles_per_iteration'])
            self.assertFalse(point.proof['exact_wave_scaling_certificate'])
            self.assertTrue(point.proof['condition_anchor_only'])

    def test_runtime_routing_can_use_existing_wide_address_measurements(self):
        contracts=AtomicContracts(json.loads(DEFAULT_ASSET.read_text()),str(DEFAULT_ASSET))
        class Calibration:
            atomic_burst_contract=staticmethod(contracts.cohort)
            atomic_routing_anchor=staticmethod(contracts.routing_anchor)
        value=SimpleNamespace(uid=1,runtime_data_dependent=True,producer=None,initial=None,
                              typ=SimpleNamespace(shape=(2048,),element='!tt.ptr<i32, 3>'))
        evaluator=SimpleNamespace(analysis_policy=dict(DEFAULT_POLICY),evaluate=lambda *args:Pointer('shared:99',Expr.symbol('unknown-index'),4,3))
        h=SimpleNamespace(eval=evaluator,p=SimpleNamespace(values={99:SimpleNamespace(typ=SimpleNamespace(shape=(2048,)))}),cal=Calibration())
        typ=SimpleNamespace(element='i32',shape=(2048,));op=SimpleNamespace(attrs={'predicate':'add'})
        result=estimate_cohort(h,op,typ,(value,None),None,'ds_add_u32',[(16,tuple([64]*16))]*2)
        self.assertIsNotNone(result);self.assertGreater(result.service_work,0)
        anchor=result.proof['anchors'][0]
        self.assertEqual(anchor['known_requests_per_wave'],2);self.assertEqual(anchor['encoded_owner_waves'],8)
        self.assertEqual(sum(row['encoded_owner_waves'] for row in result.proof['anchors']),16)
        self.assertEqual(anchor['unique_address_support'],[1,64])
        self.assertFalse(result.proof['routing_distribution_assumed'])

    def test_mask_prior_does_not_construct_loaded_payload_expressions(self):
        p=Reader(ir(MASK,blocked(),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %flag: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture());h.runtime_facts=RuntimeFacts()
        original=h.eval.opaque
        def opaque(kind,fields):
            if kind=='load':raise AssertionError('Unavailable payload must not be constructed for its probability prior')
            return original(kind,fields)
        with mock.patch.object(h.eval,'opaque',side_effect=opaque):
            plan=h.plan(next(op for op in p.operations if op.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.geometry[0]['waves'][0]['active_lanes'],64.)

    def test_coordinate_invariance_is_preserved_through_broadcast_and_data_ops(self):
        body=MASK.replace('    %value =','    %shift = arith.constant dense<3> : tensor<64xi32, #b>\n    %broadcast = tt.splat %data : i32 -> tensor<64xi32, #b>\n    %bits = arith.xori %broadcast, %shift : tensor<64xi32, #b>\n    %value =')
        p=Reader(ir(body,blocked(),args='%p: !tt.ptr<bf16>, %flag: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture())
        value=next(v for v in p.values.values() if v.name=='%bits')
        self.assertTrue(runtime_dependent(value));self.assertEqual(coordinate_axes(value,p),frozenset())
        self.assertEqual(h.eval.evaluate(value,(0,)),h.eval.evaluate(value,(63,)))

    def test_runtime_atomic_fit_preserves_static_requests_and_wave_count(self):
        class Calibration:
            def atomic_burst_contract(self,key,count,waves,unique,scene):
                from cost_model_ttgir.models.ttgir.calibration import Price
                price=Price(10.,1.,'LDS_ATOMIC_SHARED','independent synthetic equation')
                return AtomicCohort(price,10.+count*waves,count*waves,{'source':'independent synthetic equation'})
        value=SimpleNamespace(uid=1,runtime_data_dependent=True,producer=None,initial=None,
                              typ=SimpleNamespace(shape=(4096,),element='!tt.ptr<i32, 3>'))
        evaluator=SimpleNamespace(analysis_policy=dict(DEFAULT_POLICY),evaluate=lambda *args:Pointer('shared:99',Expr.symbol('unknown-index'),4,3))
        h=SimpleNamespace(eval=evaluator,p=SimpleNamespace(values={99:SimpleNamespace(typ=SimpleNamespace(shape=(2048,)))}),cal=Calibration())
        typ=SimpleNamespace(element='i32',shape=(4096,))
        op=SimpleNamespace(attrs={'predicate':'add'})
        result=estimate_cohort(h,op,typ,(value,None),None,'ds_add_u32',[(16,tuple([64]*16))]*4)
        self.assertEqual(result.service_work,64.)
        self.assertEqual(result.proof['anchors'][0]['known_requests_per_wave'],4)
        self.assertEqual(sum(row['encoded_owner_waves'] for row in result.proof['anchors']),16)
        value.runtime_data_dependent=False
        self.assertIsNone(estimate_cohort(h,op,typ,(value,None),None,'ds_add_u32',[(16,tuple([64]*16))]*4))
