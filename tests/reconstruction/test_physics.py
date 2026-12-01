"""Independent semantic checks for source facts and scheduling boundaries."""
import itertools
import math
import random
import unittest
from types import SimpleNamespace
from cost_model_mix.core.algebra import Work, Loop, Flow, Schedule, kernel_cost, work_totals
from cost_model_mix.core.control import loop_bindings, condition
from cost_model_mix.core.hardware import normalized_services
from cost_model_mix.core.memory import Region, private_geometry
from cost_model_mix.core.source import check_control
from cost_model_mix.models.memory_geometry import _line_bound, wave_geometry, _relative_line_bound
from cost_model_mix.models.ttgir.geometry import Expr
from cost_model_mix.models.ttgir.ttgir_ir import Reader, Evaluator
from cost_model_mix.models.ttgir.abstract_addresses import evaluate
from cost_model_mix.models.stream_cost import Phase, resident_stream
from cost_model_mix.models.ttgir.linear_layout import LayoutRegistry
from cost_model_mix.models.bank_conflicts import phase_bound
from cost_model_mix.selection import select
from cost_model_mix.inputs import validate_request
from cost_model_mix.scoring import Unscorable


class AddressFacts(unittest.TestCase):
    def test_private_spill_interleaving_preserves_lane_coalescing(self):
        inst=SimpleNamespace(kind='scratch_load',width=4,operands='v0, off, s[0:3], 0 offset:16')
        geometry=private_geometry(inst,4)
        self.assertEqual(geometry['waves'][0]['lines'],5)
        self.assertEqual(geometry['waves'][0]['phase32_lines'],6)
        inst.operands='v0, v1, s[0:3], 0 offset:16'
        self.assertIsNone(private_geometry(inst,4))

    def test_lds_duplicate_writes_follow_pinned_compiler_rule(self):
        import json
        cal=SimpleNamespace(rows=lambda *a,**kw:[{'phase_groups':json.dumps([list(range(32))]),'width_bytes':'4'}])
        geometry={'lds_lane_offsets':[{'constant':0,'active':True,'bank_terms':[],'symbol_group':'same'} for _ in range(32)]}
        self.assertEqual(phase_bound(cal,'ds_write_b32',geometry,write_broadcast=True)['factor'],1)
        for index,row in enumerate(geometry['lds_lane_offsets']):row['constant']=index*128
        self.assertEqual(phase_bound(cal,'ds_write_b32',geometry,write_broadcast=True)['factor'],32)

    def test_line_summary_matches_complete_residue_enumeration(self):
        rng=random.Random(17)
        for _ in range(256):
            width=rng.choice((1,2,4,8,16,64,129))
            stride=rng.choice((1,2,4,8,16,32,64,128))
            offsets=sorted({rng.randrange(-512,512) for _ in range(rng.randrange(1,65))})
            expected=max(len({(off+phase+byte)//64 for off in offsets for byte in range(width)})
                         for phase in range(0,64,math.gcd(stride,64)))
            self.assertEqual(_line_bound((('unknown_base',stride),),offsets,width,64),expected)
            self.assertEqual(_line_bound((('renamed_base',stride),),[x+4096 for x in offsets],width,64),expected)

    def test_linear_layout_owner_permutation_preserves_line_footprint(self):
        registry=LayoutRegistry('''#a = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
#b = #ttg.blocked<{sizePerThread = [4], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>''')
        for name in ('#a','#b'):
            layout=registry.linear((256,),name)
            addresses=[layout.apply(reg,lane,0)[0]*4 for reg in range(layout.extent('register')) for lane in range(64)]
            self.assertEqual(len({address//64 for address in addresses}),16)
            self.assertEqual(set(addresses),set(range(0,1024,4)))

    def test_affine_carried_pointer_retains_common_translation(self):
        text='''#blocked = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @kernel(%ptr: !tt.ptr<f32>) {
  %zero = arith.constant 0 : i32
  %one = arith.constant 1 : i32
  %four = arith.constant 4 : i32
  %stride = arith.constant 128 : i32
  %lane = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #blocked>
  %base = tt.splat %ptr : !tt.ptr<f32> -> tensor<64x!tt.ptr<f32>, #blocked>
  %initial = tt.addptr %base, %lane : tensor<64x!tt.ptr<f32>, #blocked>, tensor<64xi32, #blocked>
  %result = scf.for %i = %zero to %four step %one iter_args(%carry = %initial) -> (tensor<64x!tt.ptr<f32>, #blocked>) {
    %delta = tt.splat %stride : i32 -> tensor<64xi32, #blocked>
    %next = tt.addptr %carry, %delta : tensor<64x!tt.ptr<f32>, #blocked>, tensor<64xi32, #blocked>
    scf.yield %next : tensor<64x!tt.ptr<f32>, #blocked>
  }
  tt.return
}
}'''
        program=Reader(text).read();evaluator=Evaluator(program)
        loop=next(op for op in program.operations if op.opcode=='scf.for')
        count,proof=evaluator.loop_count(loop)
        bindings,bounds,steps=loop_bindings(program,loop,evaluator,count,proof)
        self.assertEqual(steps[loop.loop_arguments[0].uid],128)
        child=evaluator.fork(bindings);child.symbol_bounds=bounds
        offsets=[evaluate(child,loop.loop_arguments[0],(lane,)).offset.times(4) for lane in range(64)]
        self.assertEqual(offsets[1].plus(offsets[0].times(-1)),Expr(4))
        self.assertEqual(wave_geometry(offsets,[True]*64,4,64,64,lambda x:x)[0]['lines'],4)

    def test_static_unreachable_payload_branch_does_not_stop_operator(self):
        program=Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @kernel(%ptr: !tt.ptr<i32>) {
 %never = arith.constant false
 cf.cond_br %never, ^dead, ^exit
^dead:
 %x = tt.load %ptr : !tt.ptr<i32>
 %zero = arith.constant 0 : i32
 %pred = arith.cmpi sgt, %x, %zero : i32
 cf.cond_br %pred, ^effect, ^exit
^effect:
 tt.store %ptr, %zero : !tt.ptr<i32>
 cf.br ^exit
^exit:
 tt.return
}
}''').read()
        check_control(program,{},(1,1,1))


class DependencySemantics(unittest.TestCase):
    def test_control_waits_for_prior_issue_not_independent_completion(self):
        state=Schedule().run([Work(100.,{'LOAD':1.},outputs=('loaded',)),
            Work(20.,{'ALU':1.},inputs=('loaded',)),
            Work(1.,{'CONTROL':1.},outputs=('branch',),in_order=True,gate=True)])
        self.assertEqual(max(state.values['branch'].values()),101.)
        self.assertEqual(max(state.finish.values()),120.)

    def test_free_ssa_view_preserves_raw_but_does_not_issue_before_a_branch(self):
        produce = Work(100., {'VALU': 1.}, outputs=('value',))
        alias = Work(0., inputs=('value',), outputs=('view',))
        for inputs, expected in (((), 1.), (('view',), 101.)):
            branch = Work(1., {'CONTROL': 1.}, inputs=inputs, outputs=('branch',), in_order=True, gate=True)
            state = Schedule().run([produce, alias, branch])
            self.assertEqual(max(state.values['branch'].values()), expected)
            self.assertEqual(max(state.values['view'].values()), 100.)

    def test_disjoint_ranges_overlap_but_real_alias_waits(self):
        a=Region('global:storage',(((),0,4),),True)
        b=Region('global:storage',(((),128,132),),True)
        c=Region('global:storage',(((),2,6),),True)
        def cost(second):
            return max(Schedule().run([Work(100.,{'memory':1.},memory=a,writes=True),
                                        Work(100.,{'memory':1.},memory=second,writes=True)]).finish.values())
        self.assertEqual(cost(b),101.)
        self.assertEqual(cost(c),200.)
        symbolic=Region('global:storage',(((('same',4),),128,132),),True)
        other=Region('global:storage',(((('same',4),),0,4),),True)
        self.assertFalse(symbolic.overlaps(other))
        self.assertTrue(symbolic.overlaps(a))

    def test_counter_queue_survives_block_boundary(self):
        load=Work(100.,{'VMEM':1.},request='vmem',in_order=True)
        wait=Work(0.,{},waits=(('vmem',0),),in_order=True,gate=True)
        compute=Work(5.,{'VALU':1.},in_order=True)
        state=Schedule({'vmem':0}).run([load])
        # A zero-cost unconditional branch changes PC/CFG placement only.
        state.run([Work(0.,{},in_order=True,gate=True)])
        state.run([wait,compute])
        self.assertEqual(max(state.finish.values()),105.)

    def test_nonzero_wait_keeps_newest_requests(self):
        nodes=[Work(10.,{'VMEM':1.},request='vmem',in_order=True),
               Work(100.,{'VMEM':1.},request='vmem',in_order=True),
               Work(0.,{},waits=(('vmem',1),),in_order=True,gate=True),
               Work(5.,{'VALU':1.},outputs=('computed',),in_order=True)]
        state=Schedule().run(nodes)
        self.assertEqual(max(state.values['computed'].values()),15.)
        self.assertEqual(max(state.finish.values()),101.)

    def test_counter_and_carried_dependency_repeat_exactly(self):
        body=[Work(100.,{'VMEM':1.},inputs=('carry',),request='vmem',in_order=True),
              Work(0.,{},waits=(('vmem',0),),in_order=True,gate=True),
              Work(5.,{'VALU':1.},outputs=('result',),in_order=True)]
        state=Schedule().run([Loop(body,1000,(('carry','entry','result','final'),))])
        self.assertEqual(max(state.values['final'].values()),105000.)

    def test_branched_loop_uses_a_transfer_not_path_enumeration(self):
        flow=Flow(((0,[Work(1.,{'ALU':1.},inputs=('carry',),outputs=('x',))],()),
                   (1,[Work(3.,{'ALU':1.},inputs=('x',),outputs=('y',))],(0,)),
                   (2,[Work(5.,{'ALU':1.},inputs=('x',),outputs=('y',))],(0,)),
                   (3,[Work(2.,{'ALU':1.},inputs=('y',),outputs=('out',))],(1,2))))
        result=Schedule().run([Loop([flow],10**6,(('carry','input','out','result'),))])
        self.assertEqual(max(result.values['result'].values()),8e6)
        self.assertEqual(work_totals([flow]),{'ALU':3.})

    def test_wave_fifo_is_not_the_shared_CU_service(self):
        plan=SimpleNamespace(demand={'VALU':4.},wave_demand={('VALU',0):4.},wave_unknown_peak={},conditional_demand={})
        self.assertEqual(normalized_services(plan,4,wave_limits=False)['VALU'],1.)
        self.assertEqual(normalized_services(plan,1)['VALU'],4.)

    def test_resident_calendar_matches_independent_event_reference(self):
        for tails in itertools.product((1.,4.,16.),repeat=3):
            rows=[{'tail':tail,'services':{resource:1.}} for tail,resource in zip(tails,('a','b','b'))]
            for blocks in (3,8,33):
                expected=resident_stream([Phase(row['tail'],row['services']) for row in rows],blocks,2)
                self.assertEqual(kernel_cost(rows,blocks,2),expected)

    def test_billion_CTA_pipeline_has_exact_period(self):
        self.assertEqual(kernel_cost([{'tail':100.,'services':{'memory':2.}}],10**9,8),12500000014.)


class PhysicalFrontier(unittest.TestCase):
    def test_legacy_baseline_label_does_not_change_the_native_frontier(self):
        request = {'schema': 'mix-request.v1', 'id': 'cohorts', 'instance': {},
                   'candidates': [{'id': cid, 'layout_identity': cid, 'layers': {}} for cid in 'abc']}
        for own_cohort in (False, True):
            def score(candidate, layer):
                index = 'abc'.index(candidate['id'])
                return {'status': 'scored', 'score': index + 1 if layer == 'ttgir' else [9, 1, 0][index],
                        'comparability_key': layer, 'refinement_key': {'waves': [4, 1, 2 if own_cohort else 4][index]}}
            expected = {'a', 'b', 'c'} if own_cohort else {'a', 'b'}
            for label in (None, 'c', 'a', 'old-baseline-not-in-pool'):
                with self.subTest(own_cohort=own_cohort, label=label):
                    payload = request if label is None else dict(request, baseline_id=label)
                    validate_request(payload, verify_hashes=False)
                    result = select(payload, score)
                    self.assertEqual(set(result['promotions'][0]['candidates']), expected)
                    self.assertEqual(result['calls'], {'ttgir': 3, 'isa': len(expected)})
                    self.assertEqual(result['selected_candidate'], 'c' if own_cohort else 'b')
                    self.assertEqual(result['candidate_scores']['ttgir']['c']['score'], 3)
