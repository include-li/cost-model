"""Shared facts must preserve costs and obey every context/provenance boundary."""
import copy
import random
import unittest
from unittest import mock
from cost_model_mix.models.ttgir.ttgir_ir import Reader, Evaluator
from cost_model_mix.models.ttgir.expression_reuse import expression_key, ExpressionFacts
from cost_model_mix.models.ttgir.linear_layout import LinearLayout, projected_owner_pairs
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_mix.models.ttgir.ttgir_packets import RegisterPacketScheduler
from test_ttgir_hardware import ir, blocked, PrimitiveFixture, copy_ir
from test_ttgir_packet_templates import result_identity
from cost_model_mix.models.ttgir.geometry import Access,Expr,expression
from cost_model_mix.models.ttgir.mask_templates import expected_geometry
from types import SimpleNamespace
import math

BODY = '''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %bound = tt.splat %n : i32 -> tensor<256xi32, #b>
    %idx = arith.addi %r, %bound : tensor<256xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<256x!tt.ptr<i32>, #b>
    %ptr = tt.addptr %base, %idx : tensor<256x!tt.ptr<i32>, #b>, tensor<256xi32, #b>
    %data = tt.load %ptr : tensor<256x!tt.ptr<i32>, #b>
    %v = arith.addi %data, %idx : tensor<256xi32, #b>
    tt.return'''


def program(s=1, body=BODY):
    return Reader(ir(body, blocked(s), args='%p: !tt.ptr<i32>, %n: i32')).read()


def value(p, name):
    return next(v for v in p.values.values() if v.name == name)


class FactReuseTests(unittest.TestCase):
    def test_combined_memory_geometry_matches_independent_line_sets(self):
        rng=random.Random(23191)
        for count in (0,1,31,32,63,64,65,127,130):
            offsets=[None if rng.randrange(9)==0 else Expr(rng.randrange(-300,600),((str(rng.randrange(3)),4),)) for _ in range(count)]
            for width in (1,2,4,8,16):
                for wave_size in (16,32,48,64):
                    active=[rng.choice((True,False,None)) for _ in range(max(0,count-3))]
                    def line_set(start,end):
                        pairs=set();unknown=0;groups=set()
                        for i in range(start,min(end,len(offsets),len(active))):
                            if not active[i]:continue
                            if offsets[i] is None:unknown+=1;continue
                            off=expression(offsets[i]);groups.add(off.terms)
                            pairs.update((off.terms,byte//64) for byte in (off.const,off.const+width-1))
                        return len(pairs)+unknown,unknown,len(groups)
                    waves=Access('vmem_load',width,'p',offsets,active,'','v','fixture').geometry(wave_size=wave_size)['waves']
                    for index,row in enumerate(waves):
                        start=index*wave_size;end=start+wave_size;lines,unknown,groups=line_set(start,end)
                        minimum=min([expression(x).const for x in offsets[start:end] if x is not None] or [0])
                        self.assertEqual(row,{'active_lanes':sum(bool(x) for x in active[start:end]),'lines':lines,
                            'phase32_lines':sum(line_set(i,i+32)[0] for i in range(start,end,32)),
                            'groups':groups,'unknown_lanes':unknown,'offset_min':minimum})

    def test_combined_expected_lines_preserve_broadcast_event_union(self):
        rng=random.Random(1171);count=130;width=8
        offsets=[None if i%19==0 else Expr((i%64)*4,((str(i%3),8),)) for i in range(count)]
        active=[rng.randrange(5)!=0 for _ in range(count)];active[0]=True
        group_p={g:rng.choice((0.,0.25,0.5,0.75,1.)) for g in range(12)};group_p[0]=0.5
        groups=[rng.randrange(12) for _ in range(count)];groups[0]=0
        events=[(group_p[g],('event',g)) for g in groups]
        hw=SimpleNamespace(eval=SimpleNamespace(analysis_policy={'runtime_data_estimates':True,'unknown_predicate_probability':0.5}))
        mask=SimpleNamespace(runtime_data_dependent=True);predicates=SimpleNamespace(estimate=lambda value,c:events[c[0]])
        base=Access('vmem_load',width,'p',offsets,active,'','v','fixture').geometry()
        with mock.patch('cost_model_mix.models.ttgir.predicate_estimates.estimates',return_value=predicates):
            actual=expected_geometry(hw,mask,[(i,) for i in range(count)],offsets,active,width,base)
        def probability(start,end):
            lines={}
            for i in range(start,min(end,count)):
                p,identity=events[i]
                if not active[i] or not p:continue
                keys=[('unknown',i)] if offsets[i] is None else [(offsets[i].terms,byte//64) for byte in (offsets[i].const,offsets[i].const+width-1)]
                for key in keys:lines.setdefault(key,set()).add(groups[i])
            return sum(1.-math.prod(1.-group_p[g] for g in ids) for ids in lines.values())
        for wave,row in enumerate(actual['waves']):
            start=wave*64;end=min(start+64,count)
            self.assertEqual(row['lines'],probability(start,end))
            self.assertEqual(row['phase32_lines'],sum(probability(i,min(i+32,end)) for i in range(start,end,32)))
            self.assertEqual(row['active_lanes'],sum(events[i][0] for i in range(start,end) if active[i]))

    def test_only_logical_SSA_not_layout_identity_is_shared(self):
        a,b=program(1),program(4)
        self.assertEqual(expression_key(a),expression_key(b))
        self.assertNotEqual(a.semantic_key(),b.semantic_key())
        for text in (BODY.replace('end = 256','end = 128'),
                     BODY.replace('arith.addi %r','arith.subi %r'),
                     BODY.replace('%n : i32 ->','%n : f32 ->')):
            self.assertNotEqual(expression_key(a),expression_key(program(body=text)))

    def test_layout_candidates_reuse_immutable_values_but_not_runtime_bindings(self):
        a,b=program(1),program(4);family=ExpressionFacts(expression_key(a))
        a.expression_facts=b.expression_facts=family
        first=Evaluator(a,{'n':11});second=Evaluator(b,{'n':11})
        expected=first.evaluate(value(a,'%ptr'),(73,))
        self.assertEqual(expected,second.evaluate(value(b,'%ptr'),(73,)))
        self.assertGreater(family.hits,0)
        n=value(b,'%n');second.bindings[n.uid]=91;second.cache.clear()
        self.assertNotEqual(expected,second.evaluate(value(b,'%ptr'),(73,)))
        third=Evaluator(a,{'n':11})
        self.assertEqual(expected,third.evaluate(value(a,'%ptr'),(73,)))
        bound=Evaluator(b,{'n':11},bindings={n.uid:91},evaluation_epoch=((9,1),))
        self.assertIsNone(bound.family_cache)

    def test_pid_grid_sizes_and_load_epoch_are_not_aliased(self):
        p=program();p.expression_facts=ExpressionFacts(expression_key(p))
        base=Evaluator(p,{'n':1});different=Evaluator(p,{'n':2})
        self.assertNotEqual(base.evaluate(value(p,'%ptr'),(17,)),different.evaluate(value(p,'%ptr'),(17,)))
        for pid,grid in [((1,0,0),(1,1,1)),((0,0,0),(2,1,1))]:
            other=Evaluator(p,{'n':1},pid,grid)
            self.assertIsNot(base.family_cache,other.family_cache)
        a=Evaluator(p,{'n':1},evaluation_epoch=((5,0),))
        b=Evaluator(p,{'n':1},evaluation_epoch=((5,1),))
        self.assertNotEqual(a.evaluate(value(p,'%data'),(3,)),b.evaluate(value(p,'%data'),(3,)))

    def test_affine_component_proof_matches_exhaustive_owners(self):
        for s in (1,2,4,8):
            p=program(s);h=HardwareInference(p,PrimitiveFixture())
            for name in ('%idx','%ptr','%data','%v'):
                v=value(p,name)
                for ignore in (False,True):
                    actual=h.compiler_component_groups(v,ignore)
                    h.component_group_cache.clear()
                    with mock.patch('cost_model_mix.models.ttgir.expression_reuse.coordinate_constancy',return_value=(False,False)):
                        expected=h.compiler_component_groups(v,ignore)
                    self.assertEqual(actual,expected,(s,name,ignore))
                    h.component_group_cache.clear()

    def test_factored_GF2_coordinates_match_sparse_definition(self):
        rng=random.Random(341)
        for rank in (0,1,2,4):
            shape=(16,)*rank
            for _ in range(8):
                bases=tuple(tuple(tuple(rng.randrange(16) for _ in range(rank)) for _ in range(n)) for n in (5,6,2,0))
                ll=LinearLayout(shape,bases)
                for _ in range(70):
                    ids=[rng.randrange(-2,140) for _ in range(4)];expected=[0]*rank
                    for n,axis in zip(ids,bases):
                        for i,basis in enumerate(axis):
                            if n & (1<<i):
                                for d,x in enumerate(basis):expected[d]^=x
                    self.assertEqual(ll.apply(*ids),tuple(expected))

    def test_projected_owners_cover_the_complete_image_with_overlapping_bases(self):
        rng=random.Random(7281)
        for _ in range(12):
            ll=LinearLayout((16,16),tuple(tuple(tuple(rng.randrange(16) for _ in range(2)) for _ in range(n)) for n in (3,6,2,0)))
            for axes in ((),(0,),(1,),(0,1)):
                for waves in (1,2,3,4):
                    owners=projected_owner_pairs(ll,axes,waves)
                    self.assertEqual(len(owners),len(set(tuple(ll.apply(lane=l,warp=w)[d] for d in axes) for w,l in owners)))
                    for register in (0,3,7):
                        actual={tuple(ll.apply(register,l,w)[d] for d in axes) for w,l in owners}
                        expected={tuple(ll.apply(register,l,w)[d] for d in axes) for w in range(waves) for l in range(64)}
                        self.assertEqual(actual,expected,(axes,waves,register))

    def test_dependency_recipes_rebind_after_prices_and_readiness_change(self):
        p=program(2);h=HardwareInference(p,PrimitiveFixture());plans={op.uid:h.plan(op) for op in p.root.operations}
        RegisterPacketScheduler(h).build(p.root,plans).run()
        changed=copy.deepcopy(plans)
        op=next(op for op in p.operations if op.opcode=='arith.addi' and op.results[0].name=='%v')
        changed[op.uid].latency+=13
        args={'initial':{p.arguments[0].uid:127,p.arguments[1].uid:923},'seed_paths':{p.arguments[0].uid:{777:25}},'control_ready':57}
        engine=RegisterPacketScheduler(h).build(p.root,changed,**args)
        self.assertFalse(engine.template_reused)
        reference=RegisterPacketScheduler(h,use_templates=False).build(p.root,changed,**args)
        self.assertEqual(result_identity(engine.run()),result_identity(reference.run()))

    def test_direct_owner_union_matches_full_lane_enumeration(self):
        for s in (1,2,4,8):
            p=program(s);h=HardwareInference(p,PrimitiveFixture());plans={op.uid:h.plan(op) for op in p.root.operations}
            args={'initial':{p.arguments[0].uid:213,p.arguments[1].uid:99},'seed_paths':{p.arguments[0].uid:{500:19}}}
            fast=RegisterPacketScheduler(h).build(p.root,plans,**args).run()
            full=RegisterPacketScheduler(h,use_templates=False).build(p.root,plans,**args).run()
            self.assertEqual(result_identity(fast),result_identity(full))


if __name__=='__main__':unittest.main()
