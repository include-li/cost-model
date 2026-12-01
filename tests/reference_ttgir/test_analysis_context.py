import unittest
from types import SimpleNamespace
from unittest import mock
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.execution import execution_scope
from cost_model_ttgir.models.ttgir.analysis_context import frame_facts,program_facts
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference,Plan
from cost_model_ttgir.models.ttgir.ttgir_model import TTGIRModel
from cost_model_ttgir.models.ttgir.plan_reuse import PlanTemplate
from cost_model_ttgir.models.ttgir.predicate_estimates import evaluator_estimates,compile_identity
from test_ttgir_hardware import ir,blocked,PrimitiveFixture


class ContextBoundaries(unittest.TestCase):
    def test_whole_model_retains_address_estimate_decisions_in_both_output_modes(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %index = hcug.buffer_load %indices[%r] : tensor<64xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<64x!tt.ptr<i32>, #b>
    %pointer = tt.addptr %base, %index : tensor<64x!tt.ptr<i32>, #b>, tensor<64xi32, #b>
    %value = tt.load %pointer : tensor<64x!tt.ptr<i32>, #b>
    hcug.buffer_store %value, %out[%r] : tensor<64xi32, #b>
    tt.return'''
        results=[]
        for mode in ('fast','evidence'):
            p=Reader(ir(body,blocked(),args='%p: !tt.ptr<i32>, %indices: !tt.ptr<i32>, %out: !tt.ptr<i32>')).read()
            p.analysis_policy=dict(DEFAULT_POLICY)
            model=TTGIRModel(PrimitiveFixture(),assess_backend=False)
            with execution_scope(mode),model.analysis_scope():
                region,_=model.regions(p,{},SimpleNamespace(grid_shape=(1,)))
            self.assertFalse(region.decision_facts.runtime_estimates)
            self.assertTrue(region.decision_facts.runtime_bounds)
            self.assertTrue(any(item['kind']=='runtime-data structural address/value abstraction'
                                for item in region.decision_facts.approximations))
            results.append((region.resource_demand,region.critical_latency))
        self.assertEqual(*results)

    def test_frame_caches_invalidate_together_after_binding_and_epoch_changes(self):
        p=Reader(ir('    %z = arith.constant 0 : i32\n    %on = arith.cmpi ne, %n, %z : i32\n    tt.return',blocked(),args='%n: i32')).read()
        p.analysis_policy=dict(DEFAULT_POLICY)
        e=Evaluator(p);values={v.name:v for v in p.values.values()}
        n,on=values['%n'],values['%on'];e.bindings[n.uid]=0
        first=frame_facts(e);first.intervals['sentinel']='old'
        self.assertEqual(evaluator_estimates(e).literal(on,()),0)
        e.bindings[n.uid]=1
        second=frame_facts(e)
        self.assertIsNot(first,second)
        self.assertFalse(second.intervals)
        self.assertEqual(evaluator_estimates(e).literal(on,()),1)
        e.evaluation_epoch=((123,1),)
        self.assertIsNot(second,frame_facts(e))
        self.assertIs(program_facts(p),program_facts(p))

    def test_exact_mechanism_reuse_is_independent_of_sampling_and_priors(self):
        layouts=blocked(1,4)+'\n'+blocked(4,4).replace('#b =','#d =',1)
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %data = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %a = ttg.convert_layout %data : tensor<256xi32, #b> -> tensor<256xi32, #d>
    %b = ttg.convert_layout %data : tensor<256xi32, #b> -> tensor<256xi32, #d>
    tt.return'''
        p=Reader(ir(body,layouts,warps=4,args='%p: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY,sample_loop_geometry=False,runtime_data_estimates=False)
        h=HardwareInference(p,PrimitiveFixture());ops=[op for op in p.operations if op.opcode=='ttg.convert_layout']
        with execution_scope('fast'):
            a=h.plan(ops[0])
            with mock.patch.object(h,'conversion',side_effect=AssertionError('exact mechanism rebuilt')):
                b=h.plan(ops[1])
        self.assertEqual(a.demand,b.demand)

    def test_template_rebinds_provenance_without_mutating_the_shared_proof(self):
        source=Plan(memory_base='old',geometry=[{'base':'old','backend_choice':{'ttgir_line':7}}])
        template=PlanTemplate(source,('proof warning',))
        hw=SimpleNamespace(warnings=[])
        bound=template.instantiate(hw,SimpleNamespace(source_line=91),base='new')
        self.assertEqual(bound.memory_base,'new')
        self.assertEqual(bound.geometry[0]['backend_choice']['ttgir_line'],91)
        self.assertEqual(source.geometry[0]['backend_choice']['ttgir_line'],7)
        self.assertEqual(hw.warnings,['proof warning'])
