"""Causal effect islands and memory-value paths; no operator timing fixtures."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler, Schedule
from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
from test_ttgir_hardware import ir, blocked, PrimitiveFixture


class SegmentFixture(HardwareInference):
    def plan(self,op):
        if op.opcode=='math.exp2':
            count=1 if not op.results[0].typ.shape else self.layout(op.results[0].typ).extent('register')
            return Plan(latency=500,component_latency=500,demand={'SFU':count},lookups=[
                {'primitive':'synthetic_fallback','issued_waves':self.p.warps,'inferred_instructions_per_wave':count,
                 'price':{'resource':'SFU','latency':500}}])
        if op.opcode=='math.log2':
            return Plan(latency=5,demand={'SFU':1},lookups=[{'issued_waves':1,'inferred_instructions_per_wave':1,'price':{'resource':'SFU','latency':5}}],memory_base='shared:test')
        return super().plan(op)


def masked_program(mask='1', buffer=False):
    predicate='    %mask = arith.constant dense<'+mask+'> : tensor<64xi1, #b>\n' if mask!='opaque' else ''
    load='%x = hcug.buffer_load %p[%r], %mask, %fallback : tensor<64xf32, #b>' if buffer else '%x = tt.load %ptr, %mask, %fallback : tensor<64x!tt.ptr<f32>, #b>'
    text=ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %ptr = tt.addptr %p, %r : tensor<64x!tt.ptr<f32>, #b>, tensor<64xi32, #b>
'''+predicate+'''    %fallback = math.exp2 %a : tensor<64xf32, #b>
    '''+load+'''
    tt.return''',blocked(),args='%p: !tt.ptr<f32>, %a: tensor<64xf32, #b>'+(', %mask: tensor<64xi1, #b>' if mask=='opaque' else ''))
    return Reader(text).read()


class MaskedLoadValuePathTests(unittest.TestCase):
    def run_packet(self,program,initial=None,seeds=None):
        hw=SegmentFixture(program,PrimitiveFixture());plans={o.uid:hw.plan(o) for o in program.root.operations}
        engine=RegisterPacketScheduler(hw).build(program.root,plans,initial=initial,seeds=seeds)
        return engine,engine.run()

    def test_compile_true_load_does_not_wait_for_unused_other(self):
        for buffer in (False,True):
            p=masked_program(buffer=buffer);_,result=self.run_packet(p)
            load=next(o for o in p.operations if o.opcode in ('tt.load','hcug.buffer_load'))
            self.assertEqual(result.critical,500)  # independent fallback is still paid
            self.assertLess(result.ready[load.results[0].uid],500)

    def test_opaque_mask_retains_fallback_but_does_not_delay_issue(self):
        for buffer in (False,True):
            p=masked_program('opaque',buffer=buffer);engine,result=self.run_packet(p)
            load=next(o for o in p.operations if o.opcode in ('tt.load','hcug.buffer_load'))
            events=[e for e in engine.events if e.operation==load.uid]
            self.assertEqual(len(events),2)
            primary=next(e for e in events if e.demand)
            join=next(e for e in events if not e.demand)
            self.assertEqual(join.latency,0)
            trace={r['event']:r for r in result.trace}
            self.assertLess(trace[primary.uid]['start'],500)
            self.assertEqual(result.ready[load.results[0].uid],500)
            self.assertIn(primary.uid,join.deps)
            self.assertGreater(len(join.deps),1)

    def test_coarse_path_uses_the_same_mask_value_contract(self):
        for mask in ('1','0','opaque'):
            for buffer in (False,True):
                p=masked_program(mask,buffer=buffer);hw=SegmentFixture(p,PrimitiveFixture())
                s=IRDependencyScheduler(hw,component_scheduling=False).schedule(p.root)
                self.assertEqual(s.critical,500)
                load=next(o for o in p.operations if o.opcode in ('tt.load','hcug.buffer_load'))
                if mask=='1':self.assertLess(s.ready[load.results[0].uid],500)
                else:self.assertEqual(s.ready[load.results[0].uid],500)

    def test_compile_false_load_does_not_wait_for_unread_writer_epoch(self):
        p=masked_program('0');hw=SegmentFixture(p,PrimitiveFixture())
        incoming=Schedule(memory_store={'p':(900,123)},memory_store_paths={'p':{999:900}})
        for component in (False,True):
            s=IRDependencyScheduler(hw,component_scheduling=component).schedule(p.root,initial_state=incoming)
            load=next(o for o in p.operations if o.opcode=='tt.load')
            self.assertEqual(s.ready[load.results[0].uid],500)
            self.assertNotIn(999,s.seed_paths.get(load.results[0].uid,{}))

    def test_unknown_predicate_readiness_is_not_removed(self):
        p=masked_program('opaque');mask=next(v for v in p.arguments if v.name=='%mask')
        engine,result=self.run_packet(p,initial={mask.uid:900})
        load=next(o for o in p.operations if o.opcode=='tt.load');primary=next(e for e in engine.events if e.operation==load.uid and e.demand)
        trace=next(r for r in result.trace if r['event']==primary.uid)
        self.assertGreaterEqual(trace['start'],900)
        self.assertGreaterEqual(result.ready[load.results[0].uid],1000)

    def test_false_mask_fallback_paths_are_exported_not_loaded_index_origins(self):
        p=masked_program('0');arg=next(v for v in p.arguments if v.name=='%a')
        _,result=self.run_packet(p,seeds=[arg.uid]);load=next(o for o in p.operations if o.opcode=='tt.load')
        self.assertEqual(result.ready[load.results[0].uid],500)
        self.assertEqual(result.seed_paths[load.results[0].uid][arg.uid],500)
        self.assertEqual(result.demand.get('VMEM',0),0)

    def test_true_mask_drops_fallback_raw_origin_but_not_its_independent_work(self):
        p=masked_program('1');arg=next(v for v in p.arguments if v.name=='%a')
        _,result=self.run_packet(p,seeds=[arg.uid]);load=next(o for o in p.operations if o.opcode=='tt.load')
        self.assertNotIn(arg.uid,result.seed_paths.get(load.results[0].uid,{}))
        self.assertEqual(result.critical,500)
        self.assertEqual(result.demand['SFU'],1)

    def test_join_retains_both_unknown_branch_raw_origins(self):
        p=masked_program('opaque');a=next(v for v in p.arguments if v.name=='%a');pointer=next(v for v in p.arguments if v.name=='%p')
        _,result=self.run_packet(p,seeds=[a.uid,pointer.uid]);load=next(o for o in p.operations if o.opcode=='tt.load')
        self.assertIn(a.uid,result.seed_paths[load.results[0].uid])
        self.assertIn(pointer.uid,result.seed_paths[load.results[0].uid])


class EffectIslandTests(unittest.TestCase):
    def test_return_only_path_does_not_erase_dominating_work_path_barriers(self):
        work=Schedule(critical=100,demand={'VALU':8,'SALU':2},phase_cuts=[
            dict(source=('publication',1),finish=40,demand={'VALU':3,'SALU':1}),
            dict(source=('publication',2),finish=100,demand={'VALU':8,'SALU':2})])
        early=Schedule(critical=2,demand={'SALU':1})
        result=IRDependencyScheduler.merge_states([early,work])
        self.assertEqual([c['source'] for c in result.phase_cuts],[('publication',1),('publication',2)])
        self.assertEqual(result.demand,work.demand)
        self.assertEqual(result.critical,100)

    def test_cross_wave_collective_keeps_its_phase_boundary(self):
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xf32, #b>
    %sum = tt.reduce %x {axis = 0 : i32} ({
    ^bb0(%a: f32, %b0: f32):
      %added = arith.addf %a, %b0 : f32
      tt.reduce.return %added : f32
    }) : (tensor<256xf32, #b>) -> f32
    tt.store %out, %sum : !tt.ptr<f32>
    tt.return''',blocked(w=4),4,args='%p: !tt.ptr<f32>, %out: !tt.ptr<f32>')
        p=Reader(text).read();hw=SegmentFixture(p,PrimitiveFixture())
        result=IRDependencyScheduler(hw).schedule(p.root)
        self.assertTrue(result.phase_cuts)
        reduction=next(o for o in p.operations if o.opcode=='tt.reduce')
        self.assertIn(('publication',reduction.uid),[c['source'] for c in result.phase_cuts])
        from cost_model_ttgir.models.stream_cost import from_schedules
        phases=from_schedules([(result,1.,0)])
        self.assertGreater(len(phases),1)
        self.assertAlmostEqual(sum(c['tail'] for c in phases),result.critical)
        for family,work in result.demand.items():
            self.assertAlmostEqual(sum(c['resource_demand'].get(family,0.) for c in phases),work)

    def test_mutually_exclusive_phase_suffixes_are_not_concatenated(self):
        a=Schedule(critical=30,phase_cuts=[
            dict(source=('publication',1),finish=10,demand={'VALU':2}),
            dict(source=('publication',2),finish=30,demand={'VALU':6})])
        b=Schedule(critical=40,phase_cuts=[
            dict(source=('publication',1),finish=12,demand={'VALU':3}),
            dict(source=('publication',3),finish=40,demand={'VALU':8})])
        joined=IRDependencyScheduler.merge_states([a,b])
        self.assertEqual(len(joined.phase_cuts),1)
        self.assertEqual(joined.phase_cuts[0]['finish'],12)
        self.assertEqual(joined.phase_cuts[0]['demand'],{'VALU':3})
        self.assertEqual(joined.critical,40)

    def program(self,inside_loop=False):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
    %a = arith.addf %x, %x : tensor<256xbf16, #b>
    %b0 = arith.mulf %a, %a : tensor<256xbf16, #b>
    %marker = math.log2 %v : f32
    hcug.buffer_store %b0, %out[%r] : tensor<256xbf16, #b>
'''
        if inside_loop:
            body='''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    scf.for %i = %zero to %two step %one : i32 {
'''+body+'''      scf.yield
    }
'''
        return Reader(ir(body+'    tt.return',blocked(),args='%p: !tt.ptr<bf16>, %out: !tt.ptr<bf16>, %v: f32')).read()

    def test_pure_component_streaming_is_not_disabled_by_unrelated_shared_effect(self):
        p=self.program();h=SegmentFixture(p,PrimitiveFixture())
        coarse=IRDependencyScheduler(h,component_scheduling=False).schedule(p.root)
        hybrid=IRDependencyScheduler(h).schedule(p.root)
        self.assertEqual(coarse.demand,hybrid.demand)
        self.assertLess(hybrid.critical,coarse.critical)
        self.assertTrue(any('effect_aware_segments' in g for g in hybrid.geometry))
        self.assertTrue(any('register_component_events' in g for g in hybrid.geometry))

    def test_segmentation_does_not_invent_blanket_drain(self):
        p=self.program();h=SegmentFixture(p,PrimitiveFixture());s=IRDependencyScheduler(h).schedule(p.root)
        marker=next(o for o in p.operations if o.opcode=='math.log2')
        self.assertEqual(s.ready[marker.results[0].uid],5)
        self.assertGreater(s.critical,5)
        self.assertFalse(any(r.get('primitive')=='s_barrier' for r in s.lookups))

    def test_component_islands_inside_scf_loop_are_still_enabled(self):
        p=self.program(inside_loop=True);h=SegmentFixture(p,PrimitiveFixture());s=IRDependencyScheduler(h).schedule(p.root)
        self.assertEqual(s.loops[-1]['trip_count'],2)
        self.assertTrue(any('register_component_events' in g for g in s.geometry))
        self.assertTrue(any('effect_aware_segments' in g for g in s.geometry))

    def test_packet_writer_epoch_uses_final_packet_completion_not_coarse_time(self):
        p=self.program();h=SegmentFixture(p,PrimitiveFixture());s=IRDependencyScheduler(h).schedule(p.root)
        writer=next(o for o in p.operations if o.opcode=='hcug.buffer_store')
        self.assertEqual(s.memory_store['out'][1],writer.uid)
        # A standalone packet schedule of the writer with the inherited SSA
        # and clocks exports the same version, not an old scalar coarse guess.
        self.assertLessEqual(s.memory_store['out'][0],s.critical)
        self.assertGreater(s.memory_store['out'][0],100)

    def test_imported_global_writer_completion_constrains_next_pure_island(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<64xbf16, #b>
    tt.return''',blocked())).read();h=SegmentFixture(p,PrimitiveFixture())
        incoming=Schedule(memory_store={'p':(700,123)})
        s=IRDependencyScheduler(h).schedule(p.root,initial_state=incoming)
        load=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        self.assertGreaterEqual(s.ready[load.results[0].uid],800)
        self.assertEqual(s.memory_store['p'],(700,123))

    def test_imported_writer_raw_origin_survives_packet_read(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<64xbf16, #b>
    tt.return''',blocked())).read();h=SegmentFixture(p,PrimitiveFixture())
        incoming=Schedule(memory_store={'p':(20,123)},memory_store_paths={'p':{999:20}})
        s=IRDependencyScheduler(h).schedule(p.root,initial_state=incoming)
        load=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        self.assertEqual(s.seed_paths[load.results[0].uid][999],120)

    def test_no_unknown_opcode_gap_is_hidden_by_pure_segment(self):
        p=self.program();op=next(o for o in p.operations if o.opcode=='math.log2')
        class Unsupported(SegmentFixture):
            def plan(self,operation):
                if operation is op:return Plan(unknown={'unpriced_effect':1})
                return super().plan(operation)
        s=IRDependencyScheduler(Unsupported(p,PrimitiveFixture())).schedule(p.root)
        self.assertEqual(s.unknown,{'unpriced_effect':1})


class MemoryEffectRawTests(unittest.TestCase):
    def program(self,warps=1,count=3):
        return Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant '''+str(count)+''' : i32
    %result = scf.for %i = %zero to %end step %one iter_args(%carry = %a) -> (f32) : i32 {
      tt.store %p, %carry : !tt.ptr<f32, 3>
      %loaded = tt.load %p : !tt.ptr<f32, 3>
      scf.yield %loaded : f32
    }
    tt.return''',blocked(w=warps),warps=warps,args='%p: !tt.ptr<f32, 3>, %a: f32')).read()

    def fixture(self,p):
        class MemoryFixture(SegmentFixture):
            def plan(self,op):
                if op.opcode=='tt.store':return Plan(latency=10,demand={'LGKM':4},writes=True,memory_base='shared:test')
                if op.opcode=='tt.load':return Plan(latency=20,demand={'LGKM':4},reads=True,memory_base='shared:test')
                return super().plan(op)
        return MemoryFixture(p,PrimitiveFixture())

    def test_true_store_to_load_carried_raw_includes_memory_completion(self):
        for component in (False,True):
            p=self.program();s=IRDependencyScheduler(self.fixture(p),component_scheduling=component).schedule(p.root)
            self.assertEqual(s.loops[-1]['carried_recurrence'],30)
            self.assertEqual(s.critical,90)

    def test_cross_wave_publication_is_part_of_memory_raw(self):
        for component in (False,True):
            p=self.program(warps=4);s=IRDependencyScheduler(self.fixture(p),component_scheduling=component).schedule(p.root)
            self.assertEqual(s.loops[-1]['carried_recurrence'],42)
            self.assertEqual(s.critical,126)
            barriers=[r for r in s.lookups if r.get('primitive')=='s_barrier']
            # Finite replay exposes three fresh writer/publication epochs,
            # rather than one diagnostic primitive row multiplied by N.
            self.assertEqual(sum(row.get('executions',1) for row in barriers),3)
            self.assertEqual(len(barriers),3)

    def test_zero_trip_never_creates_memory_raw_epoch(self):
        p=self.program(warps=4,count=0);s=IRDependencyScheduler(self.fixture(p)).schedule(p.root)
        self.assertFalse(s.memory_store_paths)
        self.assertEqual(s.loops[-1]['carried_recurrence'],0)
        self.assertEqual(s.critical,0)

    def test_alternative_writer_origins_are_not_lost_at_unknown_join(self):
        a=Schedule(memory_store={'x':(10,1)},memory_store_paths={'x':{7:10}})
        b=Schedule(memory_store={'x':(20,2)},memory_store_paths={'x':{8:20}})
        state=IRDependencyScheduler.merge_states([a,b])
        self.assertEqual(state.memory_store['x'],(20,2))
        self.assertEqual(state.memory_store_paths['x'],{7:10,8:20})


if __name__=='__main__':
    unittest.main()
