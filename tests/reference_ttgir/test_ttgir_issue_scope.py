"""Logical-wave FIFO equations. All toy prices are synthetic, never fitted."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler, Schedule
from cost_model_ttgir.models.ttgir.ttgir_issue_scope import ensure_scope, service_bounds, issue_capacity, assign_work
from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
from cost_model_ttgir.models.ttgir.ttgir_symbolic_loops import build_profile
from test_ttgir_hardware import ir, blocked, PrimitiveFixture


class FIFOFixture(HardwareInference):
    def plan(self, op):
        if op.opcode == 'tt.store':
            return Plan(latency=20,demand={'VMEM':20},lookups=[{'issued_waves':1,'price':{'resource':'VMEM','latency':20},'inferred_instructions_per_wave':1}],writes=True,memory_base='p')
        return super().plan(op)


def scalar_program(count=4, nested=False):
    body = '      tt.store %p, %value : !tt.ptr<bf16>\n      scf.yield'
    if nested:
        body = '''      scf.for %j = %zero to %three step %one : i32 {
        tt.store %p, %value : !tt.ptr<bf16>
        scf.yield
      }
      scf.yield'''
    return Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %three = arith.constant 3 : i32
    scf.for %iv = %zero to %n step %one : i32 {
'''+body+'''
    }
    tt.return''',blocked(w=4),warps=4,args='%p: !tt.ptr<bf16>, %value: bf16, %n: i32')).read()


class WaveWorkEquationTests(unittest.TestCase):
    def test_idle_waves_do_not_divide_one_real_fifo(self):
        self.assertEqual(service_bounds({'VMEM':20},{('VMEM',0):20},{},4)['VMEM'],20)

    def test_uniform_four_waves_keep_existing_four_stream_budget(self):
        self.assertEqual(service_bounds({'VMEM':80},{('VMEM',w):20 for w in range(4)},{},4)['VMEM'],20)

    def test_eight_full_waves_do_not_get_eight_engines(self):
        self.assertEqual(service_bounds({'VMEM':160},{('VMEM',w):20 for w in range(8)},{},8)['VMEM'],40)

    def test_disjoint_single_wave_operations_are_not_co_located(self):
        self.assertEqual(service_bounds({'VMEM':40},{('VMEM',0):20,('VMEM',1):20},{},4)['VMEM'],20)

    def test_mixed_owners_preserve_heaviest_fifo(self):
        self.assertEqual(service_bounds({'VMEM':80},{('VMEM',0):60,('VMEM',1):20},{},4)['VMEM'],60)

    def test_anonymous_owners_are_not_invented_or_added(self):
        p = scalar_program(); hw = FIFOFixture(p,PrimitiveFixture()); op = next(o for o in p.operations if o.opcode=='scf.for')
        # This is not a scalar store and has no IR owner evidence.
        plan = Plan(latency=20,demand={'VMEM':20},lookups=[{'issued_waves':1,'price':{'resource':'VMEM'}}])
        ensure_scope(hw,op,plan)
        self.assertFalse(plan.wave_demand)
        self.assertEqual(plan.wave_unknown_peak,{'VMEM':20})
        self.assertEqual(service_bounds({'VMEM':40},{},{'VMEM':20},4)['VMEM'],20)

    def test_cu_shared_atomic_scope_remains_one(self):
        for waves in (1,4,8):
            self.assertEqual(service_bounds({'LDS_RMW_CU':80},{},{},waves)['LDS_RMW_CU'],80)

    def test_distributed_budget_sums_to_original_and_never_creates_price(self):
        p=Plan(demand={'VALU':12,'VMEM':24})
        assign_work(p,{0:1,2:2})
        for family,total in p.demand.items():
            self.assertEqual(sum(value for (key,_),value in p.wave_demand.items() if key==family),total)
        self.assertEqual(p.wave_demand[('VALU',2)],8)
        self.assertNotIn(('VALU',1),p.wave_demand)


class LogicalFIFOTests(unittest.TestCase):
    def schedule(self, p, count, component):
        return IRDependencyScheduler(FIFOFixture(p,PrimitiveFixture(),{'sizes':{'n':count}}),component_scheduling=component).schedule(p.root)

    def test_loop_matches_explicit_unroll_in_both_scheduler_paths(self):
        p=scalar_program()
        for count in (0,1,2,4,17):
            flat=Reader(ir('    tt.store %p, %value : !tt.ptr<bf16>\n'*count+'    tt.return',blocked(w=4),warps=4,args='%p: !tt.ptr<bf16>, %value: bf16, %n: i32')).read()
            for component in (False,True):
                loop=self.schedule(p,count,component); unrolled=self.schedule(flat,count,component)
                self.assertEqual(loop.critical,count*20)
                self.assertEqual(loop.critical,unrolled.critical)
                if count:
                    self.assertEqual(loop.wave_clock[('VMEM',0)],count*20)
                    self.assertEqual(loop.loops[0]['iteration_resource_service'],20)
                    self.assertEqual(loop.wave_demand[('VMEM',0)],count*20)

    def test_nested_loops_preserve_actual_owner_work(self):
        p=scalar_program(nested=True)
        for component in (False,True):
            result=self.schedule(p,2,component)
            self.assertEqual(result.critical,120)
            self.assertEqual(result.wave_demand[('VMEM',0)],120)
            self.assertEqual(result.loops[-1]['iteration_resource_service'],60)

    def test_unused_wave_clock_not_shifted_even_when_same_family_used(self):
        p=scalar_program(); hw=FIFOFixture(p,PrimitiveFixture(),{'sizes':{'n':4}})
        incoming=Schedule(wave_clock={('VMEM',1):200})
        result=IRDependencyScheduler(hw,component_scheduling=False).schedule(p.root,initial_state=incoming)
        self.assertEqual(result.wave_clock[('VMEM',1)],200)
        self.assertEqual(result.wave_clock[('VMEM',0)],80)

    def test_packet_event_preserves_wave_id_and_sparse_capacity(self):
        p=Reader(ir('''    tt.store %p, %value : !tt.ptr<bf16>
    tt.store %p, %value : !tt.ptr<bf16>
    tt.return''',blocked(w=4),warps=4,args='%p: !tt.ptr<bf16>, %value: bf16')).read()
        hw=FIFOFixture(p,PrimitiveFixture());plans={o.uid:hw.plan(o) for o in p.root.operations}
        result=RegisterPacketScheduler(hw).build(p.root,plans).run()
        self.assertEqual(result.critical,40)
        self.assertEqual(result.wave_clock[('VMEM',0)],40)
        self.assertEqual(result.demand['VMEM'],40)

    def test_disjoint_wave_events_do_not_get_a_shared_wave_fifo(self):
        p=scalar_program(); hw=FIFOFixture(p,PrimitiveFixture()); engine=RegisterPacketScheduler(hw)
        engine.build(SimpleNamespace(operations=[],arguments=[],blocks={'entry':[]}),{})
        for wave in (0,1):
            engine.new_event(wave,(),{'VMEM':20},20,wave_demand={('VMEM',wave):20},capacities={'VMEM':4})
        result=engine.run()
        self.assertEqual(result.critical,25)
        self.assertEqual(result.wave_clock[('VMEM',0)],20)
        self.assertEqual(result.wave_clock[('VMEM',1)],25)

    def test_true_raw_chain_not_divided_by_wave_budget(self):
        p=scalar_program(); hw=FIFOFixture(p,PrimitiveFixture()); engine=RegisterPacketScheduler(hw)
        engine.build(SimpleNamespace(operations=[],arguments=[],blocks={'entry':[]}),{})
        first=engine.new_event(0,(),{'VALU':4},50,wave_demand={('VALU',0):4},capacities={'VALU':4})
        engine.new_event(1,(first,),{'VALU':4},50,wave_demand={('VALU',0):4},capacities={'VALU':4})
        self.assertEqual(engine.run().critical,100)


class ActualIRWaveOwnershipTests(unittest.TestCase):
    def text(self):
        return ir('''    %r = tt.make_range {start = 0 : i32, end = 512 : i32} : tensor<512xi32, #b>
    %limit = arith.constant dense<320> : tensor<512xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<512xi32, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<512xbf16, #b>
    hcug.buffer_store %x, %out[%r], %mask : tensor<512xbf16, #b>
    tt.return''',blocked(w=4),warps=4)

    def test_memory_register_groups_have_different_owners_and_exact_budgets(self):
        p=Reader(self.text()).read();hw=HardwareInference(p,PrimitiveFixture())
        op=next(o for o in p.operations if o.opcode=='hcug.buffer_load');plan=hw.plan(op)
        self.assertEqual(len(plan.issue_packets),2)
        first,second=[r['plan'] for r in plan.issue_packets]
        self.assertEqual({wave for (family,wave) in first.wave_demand if family=='VMEM'},set(range(4)))
        self.assertEqual({wave for (family,wave) in second.wave_demand if family=='VMEM'},{0})
        self.assertEqual(plan.demand['VMEM'],5)
        self.assertEqual(plan.wave_demand[('VMEM',0)],2)
        self.assertEqual(plan.wave_demand[('VMEM',1)],1)

    def test_packet_resource_work_not_evenly_split_across_unequal_requests(self):
        p=Reader(self.text()).read();hw=HardwareInference(p,PrimitiveFixture());plans={o.uid:hw.plan(o) for o in p.root.operations}
        engine=RegisterPacketScheduler(hw).build(p.root,plans)
        uid=next(o.uid for o in p.operations if o.opcode=='hcug.buffer_load')
        packets=[e for e in engine.events if e.operation==uid]
        self.assertEqual([e.demand['VMEM'] for e in packets],[4,1])
        result=engine.run()
        self.assertEqual(result.demand['VMEM'],sum(p.demand.get('VMEM',0) for p in plans.values()))

    def test_topology_service_not_mistaken_for_wave_front_issue(self):
        class TopologyFixture(PrimitiveFixture):
            def topology(self,*args,**kwargs):
                return {'factor':10.,'evidence':'synthetic independent topology-service equation'}
        p=Reader(self.text()).read();hw=HardwareInference(p,TopologyFixture());op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        plan=hw.plan(op)
        self.assertEqual(plan.demand['VMEM'],50)
        self.assertEqual(plan.issue_demand['VMEM'],5)
        self.assertEqual(sum(value for (family,_),value in plan.wave_demand.items() if family=='VMEM'),5)
        self.assertEqual(plan.wave_demand[('VMEM',0)],2)
        result=IRDependencyScheduler(hw).schedule(p.root)
        self.assertGreater(result.demand['VMEM'],result.wave_demand[('VMEM',0)])

    def test_scope_does_not_change_primitive_table_or_geometry(self):
        p=Reader(self.text()).read();hw=HardwareInference(p,PrimitiveFixture());op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        plan=hw.plan(op)
        self.assertTrue(all(row['price']['latency']==100 for row in plan.lookups if row['price']['resource']=='VMEM'))
        self.assertEqual([sum(w['active_lanes']>0 for w in g['waves']) for g in plan.geometry],[4,1])


if __name__=='__main__':
    unittest.main()
