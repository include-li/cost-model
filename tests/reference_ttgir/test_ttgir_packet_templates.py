"""Packet topology reuse must rerun all dynamic readiness/effect obligations."""
import copy
import random
import unittest
from unittest import mock

from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import PrimitiveFixture,blocked,ir,copy_ir
from test_ttgir_finite_loops import example
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.execution import execution_scope
from types import SimpleNamespace
import test_runtime_frame_reuse as frame_fixtures


def result_identity(result):
    return (result.critical,result.ready,result.seed_paths,result.seed_ready,result.demand,
            result.issue_clock,result.wave_clock,result.wave_demand,result.wave_unknown_peak,
            result.memory_store,result.memory_store_paths,result.trace)


class PacketTemplateStateTests(unittest.TestCase):
    def test_portable_region_template_rebinds_aliases_and_all_incoming_state(self):
        fixture=frame_fixtures.RuntimeFrameTests();a,b=fixture.candidate(1),fixture.candidate(8)
        calibration=PrimitiveFixture()
        with execution_scope('fast'):
            for index,p in enumerate((a,b)):
                h=HardwareInference(p,calibration)
                # The first segment is unchanged; a later segment changes
                # ownership. Real scheduling splits regions at effects too.
                operations=p.root.operations[:4]
                region=SimpleNamespace(uid=900,arguments=[],operations=operations)
                plans={op.uid:h.plan(op) for op in operations}
                args={'initial':{p.arguments[0].uid:97+index*83},'control_ready':19+index*41,
                      'issue_clock':{'VMEM':37+index*13},'seed_paths':{p.arguments[0].uid:{777:31+index}},
                      'execution_epoch':((17,index),)}
                engine=RegisterPacketScheduler(h).build(region,plans,**args)
                if index:self.assertTrue(engine.template_reused)
                full=RegisterPacketScheduler(h,use_templates=False).build(region,plans,**args)
                self.assertEqual(result_identity(engine.run()),result_identity(full.run()))
                current={id(op) for op in p.operations}
                self.assertTrue(engine.aliases)
                self.assertTrue(all(id(op) in current for op in engine.aliases.values()))

    def test_recipe_scope_eviction_never_aliases_a_new_topology(self):
        p,h=self.hardware();plans={op.uid:h.plan(op) for op in p.root.operations}
        load=next(op for op in p.operations if op.opcode=='hcug.buffer_load')
        with mock.patch('cost_model_ttgir.models.ttgir.ttgir_packets.MAX_DEPENDENCY_RECIPES',2),mock.patch('cost_model_ttgir.models.ttgir.ttgir_packets.MAX_DEPENDENCY_SCOPES',2):
            for index in range(4):
                changed=copy.deepcopy(plans);changed[load.uid].latency+=index+1
                args={'initial':{p.arguments[0].uid:index*71},'control_ready':index*29,
                      'seed_paths':{p.arguments[0].uid:{777:index*13}},'execution_epoch':((17,index),)}
                engine=RegisterPacketScheduler(h).build(p.root,changed,**args)
                full=RegisterPacketScheduler(h,use_templates=False).build(p.root,changed,**args)
                self.assertEqual(result_identity(engine.run()),result_identity(full.run()))
        self.assertGreater(p.coordinate_dependency_stats['evictions'],0)
        self.assertGreater(p.coordinate_dependency_next_scope,2)

    def test_loop_recipe_reuse_rebinds_current_control_and_raw_paths(self):
        p=example(carry=True);p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture())
        cached=IRDependencyScheduler(h).schedule(p.root)
        constructor=RegisterPacketScheduler
        with mock.patch('cost_model_ttgir.models.ttgir.ttgir_model.RegisterPacketScheduler',side_effect=lambda hw:constructor(hw,use_templates=False)):
            full=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        for field in ('critical','demand','ready','seed_paths','issue_clock','wave_clock','memory_store','memory_store_paths','loops'):
            self.assertEqual(getattr(cached,field),getattr(full,field))
        self.assertGreater(p.coordinate_dependency_stats['hits'],0)

    def hardware(self):
        p=Reader(copy_ir(1)).read();return p,HardwareInference(p,PrimitiveFixture())

    def test_identical_scope_reuses_topology_not_previous_result(self):
        p,h=self.hardware();plans={op.uid:h.plan(op) for op in p.root.operations}
        cold=RegisterPacketScheduler(h).build(p.root,plans).run()
        engine=RegisterPacketScheduler(h).build(p.root,plans,control_ready=700)
        result=engine.run()
        self.assertTrue(engine.template_reused)
        self.assertGreaterEqual(result.critical,cold.critical+700)
        full=RegisterPacketScheduler(h,use_templates=False).build(p.root,plans,control_ready=700).run()
        self.assertEqual(result_identity(result),result_identity(full))

    def test_random_external_SSA_wave_resource_memory_and_RAW_states_match_uncached(self):
        p,h=self.hardware();plans={op.uid:h.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(h).build(p.root,plans).run()
        rng=random.Random(2026)
        for i in range(30):
            args={'initial':{value.uid:rng.randrange(400) for value in p.arguments},
                  'issue_clock':{'VMEM':rng.randrange(500),'VALU':rng.randrange(500)},
                  'wave_clock':{('VMEM',0):rng.randrange(500)},'control_ready':rng.randrange(500),
                  'memory_store':{'p':(rng.randrange(800),123+i)},'memory_fence_ready':{'p':rng.randrange(1000)},
                  'memory_store_paths':{'p':{999:10+i}},
                  'seed_paths':{p.arguments[0].uid:{777:30+i}},'execution_epoch':((17,i),)}
            cached_engine=RegisterPacketScheduler(h).build(p.root,plans,**args)
            cached=cached_engine.run();full=RegisterPacketScheduler(h,use_templates=False).build(p.root,plans,**args).run()
            self.assertTrue(cached_engine.template_reused)
            self.assertEqual(result_identity(cached),result_identity(full))
            self.assertEqual(cached.memory_store['out'][1][1],((17,i),))

    def test_primitive_price_changes_invalidate_template(self):
        p,h=self.hardware();plans={op.uid:h.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(h).build(p.root,plans)
        changed=copy.deepcopy(plans);op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        changed[op.uid].latency+=7
        fresh=RegisterPacketScheduler(h).build(p.root,changed)
        self.assertFalse(fresh.template_reused)
        again=RegisterPacketScheduler(h).build(p.root,changed)
        self.assertTrue(again.template_reused)
        self.assertEqual(result_identity(again.run()),result_identity(RegisterPacketScheduler(h,use_templates=False).build(p.root,changed).run()))

    def test_mask_geometry_different_request_budgets_invalidate_template(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %limit = tt.splat %n : i32 -> tensor<256xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    tt.return''',blocked(1),args='%p: !tt.ptr<bf16>, %n: i32')).read()
        a=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':256}})
        b=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':64}})
        pa={op.uid:a.plan(op) for op in p.root.operations};pb={op.uid:b.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(a).build(p.root,pa).run()
        engine=RegisterPacketScheduler(b).build(p.root,pb)
        self.assertFalse(engine.template_reused)
        self.assertEqual(result_identity(engine.run()),result_identity(RegisterPacketScheduler(b,use_templates=False).build(p.root,pb).run()))

    def test_unknown_fallback_join_is_not_removed_when_initial_other_was_zero_ready(self):
        p=Reader(ir('''    %range = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %ptr = tt.addptr %p, %range : tensor<64x!tt.ptr<f32>, #b>, tensor<64xi32, #b>
    %x = tt.load %ptr, %mask, %other : tensor<64x!tt.ptr<f32>, #b>
    tt.return''',blocked(),args='%p: !tt.ptr<f32>, %mask: tensor<64xi1, #b>, %other: tensor<64xf32, #b>')).read()
        h=HardwareInference(p,PrimitiveFixture());plans={op.uid:h.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(h).build(p.root,plans).run()
        other=next(v for v in p.arguments if v.name=='%other');load=next(op for op in p.operations if op.opcode=='tt.load')
        args={'initial':{other.uid:900},'seed_paths':{other.uid:{other.uid:20}}}
        engine=RegisterPacketScheduler(h).build(p.root,plans,**args);result=engine.run()
        full=RegisterPacketScheduler(h,use_templates=False).build(p.root,plans,**args).run()
        self.assertTrue(engine.template_reused);self.assertEqual(result_identity(result),result_identity(full))
        self.assertEqual(result.ready[load.results[0].uid],900)
        self.assertIn(other.uid,result.seed_paths[load.results[0].uid])

    def test_template_retains_no_incoming_evaluator_or_runtime_RAW_depths(self):
        p,h=self.hardware();plans={op.uid:h.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(h).build(p.root,plans,initial={p.arguments[0].uid:900},seed_paths={p.arguments[0].uid:{123:777}})
        for template in p.packet_template_cache.values():
            self.assertNotIn('hw',template);self.assertNotIn('evaluator',template)
            for event in template['events']:
                self.assertEqual(event.external_ready,0)
                self.assertEqual(event.external_seed_paths,{})
                self.assertFalse(event.seeded)

    def test_finite_loop_transfer_cached_and_uncached_are_identical(self):
        p=example(carry=True)
        cached=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        constructor=RegisterPacketScheduler
        with mock.patch('cost_model_ttgir.models.ttgir.ttgir_model.RegisterPacketScheduler',side_effect=lambda hw:constructor(hw,use_templates=False)):
            full=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        for field in ('critical','demand','ready','seed_paths','issue_clock','wave_clock','memory_store','memory_store_paths','loops'):
            self.assertEqual(getattr(cached,field),getattr(full,field))


if __name__=='__main__':unittest.main()
