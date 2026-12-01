"""Finite SSA/geometry/epoch invariants, never measured operator winners."""
from types import SimpleNamespace
import copy
import unittest

from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator,SSAValueBinding,known
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference,Plan
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler,Schedule
from cost_model_ttgir.models.ttgir.ttgir_finite_loops import classify_loop,TransferBudget
from test_ttgir_hardware import ir,blocked,PrimitiveFixture


def example(count=4,start=0,step=1,limit=2,predicate='slt',carry=False):
    header='''    %begin = arith.constant '''+str(start)+''' : i32
    %end = arith.constant '''+str(start+count*step)+''' : i32
    %step = arith.constant '''+str(step)+''' : i32
    %limit = arith.constant '''+str(limit)+''' : i32
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %fallback = arith.constant 0.0 : f32
'''
    opening='    %result = scf.for %i = %begin to %end step %step iter_args(%acc = %zero) -> (i32) : i32 {\n' if carry else '    scf.for %i = %begin to %end step %step : i32 {\n'
    operand='%acc' if carry else '%i'
    body='''      %mask = arith.cmpi '''+predicate+', '+operand+''', %limit : i32
      %x = tt.load %p, %mask, %fallback : !tt.ptr<f32>
'''
    if carry:body+='''      %next = arith.addi %acc, %one : i32
      scf.yield %next : i32
'''
    else:body+='      scf.yield\n'
    tail='    tt.return'
    if carry:tail='''    %ptr = tt.addptr %p, %result : !tt.ptr<f32>, i32
    %after = tt.load %ptr : !tt.ptr<f32>
    tt.return'''
    return Reader(ir(header+opening+body+'    }\n'+tail,blocked(),args='%p: !tt.ptr<f32>')).read()


def unrolled(count=4,start=0,step=1,limit=2):
    body='''    %limit = arith.constant '''+str(limit)+''' : i32
    %fallback = arith.constant 0.0 : f32
'''
    for i in range(count):
        body+='    %i'+str(i)+' = arith.constant '+str(start+i*step)+' : i32\n'
        body+='    %m'+str(i)+' = arith.cmpi slt, %i'+str(i)+', %limit : i32\n'
        body+='    %x'+str(i)+' = tt.load %p, %m'+str(i)+', %fallback : !tt.ptr<f32>\n'
    return Reader(ir(body+'    tt.return',blocked(),args='%p: !tt.ptr<f32>')).read()


def schedule(p,component=True,initial=None):
    h=HardwareInference(p,PrimitiveFixture());s=IRDependencyScheduler(h,component_scheduling=component).schedule(p.root,initial_state=initial)
    return h,s


class FiniteGeometryTransferTests(unittest.TestCase):
    def test_known_four_count_two_real_loads_matches_unrolled_work_and_coarse_order(self):
        for component in (False,True):
            _,loop=schedule(example(),component);_,flat=schedule(unrolled(),component)
            self.assertEqual(loop.demand.get('VMEM'),2)
            self.assertEqual(loop.demand,flat.demand)
            if not component:self.assertEqual(loop.critical,flat.critical)
            # A single flattened ready-priority packet DAG can reorder across
            # iterations; preserved SCF transfer keeps those region boundaries.
            # The work/geometry invariant is exact in both paths, not a claim
            # of identical backend scheduling after compiler unrolling.
            else:self.assertGreaterEqual(loop.critical,100)
            self.assertTrue(loop.loops[-1]['exact_values_and_epochs_replayed'])
            self.assertEqual([row['resource_demand'].get('VMEM',0) for row in loop.loops[-1]['finite_iteration_profiles']],[1,1,0,0])

    def test_zero_result_implicit_SCF_yield_has_the_same_transfer(self):
        p=example();implicit=Reader(p.text.replace('      scf.yield\n','')).read()
        _,a=schedule(p);_,b=schedule(implicit)
        self.assertEqual(a.demand,b.demand)
        self.assertEqual(a.critical,b.critical)
        self.assertTrue(b.loops[-1]['exact_values_and_epochs_replayed'])

    def test_first_iteration_false_is_not_repeated_as_zero_work(self):
        _,s=schedule(example(predicate='sge',limit=2))
        self.assertEqual(s.demand['VMEM'],2)
        self.assertEqual([row['resource_demand'].get('VMEM',0) for row in s.loops[-1]['finite_iteration_profiles']],[0,0,1,1])

    def test_nonzero_start_and_stride_use_actual_induction_values(self):
        for component in (False,True):
            _,s=schedule(example(count=4,start=3,step=2,limit=7),component)
            _,flat=schedule(unrolled(count=4,start=3,step=2,limit=7),component)
            self.assertEqual(s.demand,flat.demand)
            self.assertEqual([row['induction'] for row in s.loops[-1]['finite_iteration_profiles']],[3,5,7,9])

    def test_loop_carried_integer_is_rebound_not_its_init_constant(self):
        p=example(carry=True);h,s=schedule(p)
        self.assertEqual(s.demand['VMEM'],3) # two in loop + one epilogue
        loop=next(op for op in p.operations if op.opcode=='scf.for')
        self.assertEqual(known(h.eval.evaluate(loop.results[0])),4)
        ptr=next(op for op in p.root.operations if op.opcode=='tt.addptr')
        self.assertEqual(h.eval.evaluate(ptr.results[0]).offset.const,4)

    def test_zero_trip_does_not_materialize_body_or_epochs(self):
        _,s=schedule(example(count=0))
        self.assertFalse(s.demand);self.assertEqual(s.critical,0)
        self.assertEqual(s.loops[-1]['trip_count'],0)
        self.assertNotIn('finite_iteration_profiles',s.loops[-1])

    def test_tensor_carried_values_are_lazy_SSA_not_observed_contents(self):
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %three = arith.constant 3 : i32
    %zeros = arith.constant dense<0> : tensor<64xi32, #b>
    %ones = arith.constant dense<1> : tensor<64xi32, #b>
    %two = arith.constant dense<2> : tensor<64xi32, #b>
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %res = scf.for %i = %zero to %three step %one iter_args(%acc = %zeros) -> (tensor<64xi32, #b>) : i32 {
      %mask = arith.cmpi slt, %acc, %two : tensor<64xi32, #b>
      %x = hcug.buffer_load %p[%r], %mask : tensor<64xbf16, #b>
      %next = arith.addi %acc, %ones : tensor<64xi32, #b>
      scf.yield %next : tensor<64xi32, #b>
    }
    tt.return''',blocked())).read()
        h,s=schedule(p);loop=next(op for op in p.operations if op.opcode=='scf.for')
        self.assertEqual(s.demand['VMEM'],2)
        self.assertIsInstance(h.eval.bindings[loop.results[0].uid],SSAValueBinding)
        self.assertEqual(known(h.eval.evaluate(loop.results[0],(17,))),3)

    def test_nested_loop_count_can_depend_on_outer_induction(self):
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %three = arith.constant 3 : i32
    scf.for %i = %one to %three step %one : i32 {
      scf.for %j = %zero to %i step %one : i32 {
        %x = tt.load %p : !tt.ptr<bf16>
        tt.store %out, %x : !tt.ptr<bf16>
        scf.yield
      }
      scf.yield
    }
    tt.return''',blocked())).read()
        _,s=schedule(p)
        nested=[row for row in s.loops if row['ttgir_line']!=s.loops[-1]['ttgir_line']]
        self.assertEqual([row['trip_count'] for row in nested],[1,2])
        self.assertEqual(s.demand['VMEM'],6)

    def test_each_same_address_load_has_a_fresh_execution_identity(self):
        p=example(carry=True);h=HardwareInference(p,PrimitiveFixture());load=next(op for op in p.operations if op.opcode=='tt.load')
        loop=next(op for op in p.operations if op.opcode=='scf.for');arg=loop.loop_arguments[0]
        first=h.runtime_context({loop.induction.uid:0,arg.uid:0},((loop.uid,0),))
        second=h.runtime_context({loop.induction.uid:1,arg.uid:1},((loop.uid,1),))
        self.assertNotEqual(first.eval.evaluate(load.results[0]),second.eval.evaluate(load.results[0]))

    def test_known_large_varying_loop_keeps_explicit_gap_not_first_geometry_certificate(self):
        p=example(count=4);h=HardwareInference(p,PrimitiveFixture());engine=IRDependencyScheduler(h);engine.transfer_budget=TransferBudget(2)
        s=engine.schedule(p.root)
        self.assertTrue(any(k.startswith('unqualified_finite_loop_transfer:') for k in s.unknown))
        self.assertNotIn('exact_values_and_epochs_replayed',s.loops[-1])

    def test_unknown_count_never_enters_finite_replay(self):
        p=example();text=p.text.replace('%end = arith.constant 4 : i32','%end = arith.addi %n, %begin : i32').replace('(%p: !tt.ptr<f32>)','(%p: !tt.ptr<f32>, %n: i32)')
        p=Reader(text).read();_,s=schedule(p)
        self.assertIsNone(s.loops[-1]['trip_count'])
        self.assertTrue(any(k.startswith('uninstantiated_loop:') for k in s.unknown))
        self.assertNotIn('finite_iteration_profiles',s.loops[-1])

    def test_independent_compile_facts_never_use_an_iteration_binding(self):
        p=example();h=HardwareInference(p,PrimitiveFixture());loop=next(op for op in p.operations if op.opcode=='scf.for')
        derived=h.runtime_context({loop.induction.uid:3},((loop.uid,3),))
        self.assertEqual(known(derived.eval.evaluate(loop.induction)),3)
        self.assertIsNone(known(derived.symbolic.evaluate(loop.induction)))
        self.assertIs(derived.symbolic,h.symbolic)

    def test_opaque_region_results_cannot_alias_different_execution_contexts(self):
        p=Reader(ir('''    %x = scf.if %flag -> (i32) {
      scf.yield %a : i32
    } else {
      scf.yield %b0 : i32
    }
    tt.return''',blocked(),args='%flag: i1, %a: i32, %b0: i32')).read()
        value=next(o.results[0] for o in p.operations if o.opcode=='scf.if')
        first=Evaluator(p,evaluation_epoch=((1,0),));second=Evaluator(p,evaluation_epoch=((1,1),))
        self.assertNotEqual(first.evaluate(value),second.evaluate(value))

    def test_carried_float_expression_size_is_bounded_DAG_identity(self):
        p=Reader(ir('''    %r = arith.addf %a, %a : f32
    tt.return''',blocked(),args='%a: f32')).read();arg=p.arguments[0];value=next(o.results[0] for o in p.operations if o.opcode=='arith.addf')
        previous=Evaluator(p)
        for index in range(30):
            current=Evaluator(p,bindings={arg.uid:SSAValueBinding(previous,value)},evaluation_epoch=((1,index),))
            result=current.evaluate(value)
            self.assertLess(len(repr(result)),200)
            previous=current

    def test_loop_identity_hashes_shared_SSA_DAG_without_exponential_tree(self):
        body='    %zero = arith.constant 0 : i32\n    %one = arith.constant 1 : i32\n'
        previous='%n'
        for i in range(30):
            body+='    %v'+str(i)+' = arith.addi '+previous+', '+previous+' : i32\n';previous='%v'+str(i)
        body+='    scf.for %i = %zero to '+previous+' step %one : i32 {\n      scf.yield\n    }\n    tt.return'
        p=Reader(ir(body,blocked(),args='%n: i32')).read();loop=next(o for o in p.operations if o.opcode=='scf.for')
        key=p.loop_semantic_key(loop)
        self.assertEqual(len(key),64)
        self.assertLess(p.compile_loop_key_stats[loop.uid]['scoped_DAG_nodes_hashed'],100)
        q=Reader(p.text.replace('%v','%renamed').replace('%n','%bound')).read();other=next(o for o in q.operations if o.opcode=='scf.for')
        self.assertEqual(key,q.loop_semantic_key(other))

    def test_lazy_tensor_snapshot_keeps_only_frozen_reachable_facts_and_bindings(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %n0 = tt.splat %n : i32 -> tensor<64xi32, #b>
    %v = arith.addi %r, %n0 : tensor<64xi32, #b>
    %unused = arith.addi %m, %m : i32
    tt.return''',blocked(),args='%n: i32, %m: i32')).read()
        n,m=p.arguments;value=next(o.results[0] for o in p.operations if o.opcode=='arith.addi' and o.results[0].typ.shape)
        evaluator=Evaluator(p,bindings={n.uid:7,m.uid:123},evaluation_epoch=((1,0),))
        for coord in range(64):evaluator.evaluate(value,(coord,))
        evaluator.cache[(-999,())]='unrelated large analysis payload'
        binding=evaluator.snapshot_binding(value)
        self.assertIsInstance(binding,SSAValueBinding)
        self.assertNotIn((-999,()),binding.evaluator.cache)
        self.assertIn((value.uid,(17,)),binding.evaluator.cache)
        self.assertFalse(any(uid == m.uid for uid,coordinate in binding.evaluator.cache))
        self.assertEqual(set(binding.evaluator.bindings),{n.uid})
        self.assertEqual(known(binding.resolve((17,))),24)
        evaluator.bindings[n.uid]=90;evaluator.cache.clear()
        self.assertEqual(known(binding.resolve((17,))),24)

    def test_snapshot_scalar_compacts_known_and_unknown_SSA_without_cache_references(self):
        p=example(carry=True);h=HardwareInference(p,PrimitiveFixture());n=next(o.results[0] for o in p.operations if o.opcode=='arith.constant' and o.attrs.get('literal')=='4')
        bound=h.eval.snapshot_binding(n)
        self.assertEqual(bound,4)
        self.assertNotIsInstance(bound,SSAValueBinding)

    def test_independent_body_store_waits_for_loop_entry_guard(self):
        from test_ttgir_issue_scope import scalar_program,FIFOFixture
        for components in (False,True):
            p=scalar_program();h=FIFOFixture(p,PrimitiveFixture(),{'sizes':{'n':2}})
            engine=IRDependencyScheduler(h,component_scheduling=components)
            state=engine.schedule(p.root,initial_state=Schedule(control_ready=700))
            self.assertEqual(state.critical,740)
            self.assertEqual(state.wave_clock[('VMEM',0)],740)
            self.assertEqual(state.demand['VMEM'],40)

    def test_entry_guard_readiness_is_carried_without_extra_price(self):
        p=example();incoming=Schedule(ready={v.uid:0 for v in p.arguments},control_ready=700)
        _,s=schedule(p,initial=incoming)
        self.assertGreaterEqual(s.critical,800)
        self.assertEqual(s.demand['VMEM'],2)


class FiniteEpochTests(unittest.TestCase):
    def test_repeated_writer_is_a_new_version_and_new_barrier(self):
        from test_ttgir_effect_segments import MemoryEffectRawTests
        fixture=MemoryEffectRawTests();p=fixture.program(warps=4,count=3);h=fixture.fixture(p)
        s=IRDependencyScheduler(h).schedule(p.root)
        barriers=[row for row in s.lookups if row.get('primitive')=='s_barrier']
        self.assertEqual(sum(row.get('executions',1) for row in barriers),3)
        version=s.memory_store['shared:test'][1]
        self.assertIsInstance(version,tuple)
        self.assertEqual(version[1][-1][1],2)
        self.assertEqual(s.memory_visible['shared:test'],version)

    def test_shared_payload_changes_do_not_invalidate_fixed_descriptor_plan(self):
        from test_ttgir_memory_epochs import SharedVisibilityEpochTests
        layouts=blocked()+'''
#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %three = arith.constant 3 : i32
    %v = arith.constant dense<1> : tensor<64xi32, #b>
    scf.for %i = %zero to %three step %one : i32 {
      %index = tt.splat %i : i32 -> tensor<64xi32, #b>
      %value = arith.addi %v, %index : tensor<64xi32, #b>
      %desc = ttg.local_alloc %value : (tensor<64xi32, #b>) -> !ttg.memdesc<64xi32, #s, #smem, mutable>
      %loaded = ttg.local_load %desc : !ttg.memdesc<64xi32, #s, #smem, mutable> -> tensor<64xi32, #b>
      scf.yield
    }
    tt.return''',layouts)).read()
        h=HardwareInference(p,PrimitiveFixture());engine=IRDependencyScheduler(h)
        loop=next(o for o in p.operations if o.opcode=='scf.for');classification=classify_loop(engine,loop)
        self.assertTrue(classification['needs_transfer'])
        for op in p.operations:
            if op.opcode in ('ttg.local_alloc','ttg.local_load'):
                self.assertNotIn(op.uid,classification['sensitive_operations'])
        state=engine.schedule(p.root)
        self.assertTrue(state.loops[-1]['exact_values_and_epochs_replayed'])
        self.assertEqual(state.memory_store[next(iter(state.memory_store))][1][1][-1][1],2)

    def test_scalar_geometry_invariance_is_a_separate_certificate(self):
        p=example();loop=next(op for op in p.operations if op.opcode=='scf.for');engine=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture()))
        classification=classify_loop(engine,loop)
        self.assertTrue(classification['needs_transfer'])
        self.assertTrue(classification['sites'])


if __name__=='__main__':unittest.main()
