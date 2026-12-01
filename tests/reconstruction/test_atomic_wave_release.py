"""Same-word atomic wave credits preserve the shared port and LDS effects."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Loop, Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_atomic_packets import nonreturn_atomic_waves, returning_atomic_waves
from cost_model_ttgir.core.source_wave_frontier import expose_wave_frontiers
from cost_model_ttgir.models.ttgir.ttgir_atomic_contracts import (
    ATOMIC_RESOURCE, AtomicCohort, AtomicWaveRelease, no_return_release, same_word_release,
)
from cost_model_ttgir.models.ttgir.runtime_atomics import bind_nonreturn_enqueue
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class AtomicWaveReleaseTests(unittest.TestCase):
    def test_no_return_split_requires_one_measured_share_per_owner(self):
        one = AtomicCohort(SimpleNamespace(resource=ATOMIC_RESOURCE),15.,12.,
                           {'measured_last_issue_delta_ticks':2.})
        cal=SimpleNamespace(atomic_burst_contract=lambda *a,**k:one,nonreturn_atomic_enqueue_ticks=2.)
        whole=replace(one,completion=26.,service_work=24.)
        full=[(2,(32.,64.))]
        self.assertEqual(no_return_release(cal,whole,full,2),AtomicWaveRelease(2,1,2.,12.,2.,False,15.))
        self.assertIsNone(no_return_release(cal,whole,full*2,2))
        self.assertIsNone(no_return_release(cal,replace(whole,service_work=16.),full,2))
        self.assertIsNone(no_return_release(cal,whole,[(1,(32.,0.))],2))

    def test_no_return_admission_does_not_move_publication_before_last_wave(self):
        atom=replace(self.make_work(),latency=27.,services={ATOMIC_RESOURCE:24.,'LGKM':2.},
                     issue={ATOMIC_RESOURCE:24.,'LGKM':4.},wave_services=(('LGKM',0,2.),('LGKM',1,2.)),
                     atomic_wave_release=AtomicWaveRelease(2,1,2.,12.,2.,False,15.))
        got=nonreturn_atomic_waves(atom,2,{'ptr'})
        self.assertIsNotNone(got)
        parts=got.device_expansion.nodes
        self.assertEqual(work_totals(parts),atom.services)
        self.assertEqual([w.request for w in parts],['lgkm','lgkm',''])
        self.assertEqual(parts[0].inputs,(('wave-value','ptr',0),))
        self.assertFalse(any(v[0]=='wave-value' for w in parts for v in w.outputs if isinstance(v,tuple)))
        front=[Work(0.,outputs=(('wave-value','ptr',0),)),Work(40.,outputs=(('wave-value','ptr',1),))]
        front.append(Work(0.,inputs=(('wave-value','ptr',0),('wave-value','ptr',1)),outputs=('ptr',)))
        fence=Work(30.,barrier=True,waits=(('lgkm',0),),barrier_scope='lds_publication')
        place=WavePlacement(2,2,2.)
        self.assertEqual(replay([(front+list(parts)+[fence],1.)],1,1,placement=place)[0],85.)
        self.assertEqual(replay([(front+[atom,fence],1.)],1,1,placement=place)[0],97.)
        together=[replace(w,latency=0.) for w in front]
        self.assertEqual(replay([(together+list(parts)+[fence],1.)],1,1,placement=place)[0],56.)
        self.assertIsNone(nonreturn_atomic_waves(atom,2,set()))

    def test_loop_captures_outer_address_but_not_carried_wave_tokens(self):
        typ=SimpleNamespace(shape=(128,),layout='#blocked')
        var=lambda uid:SimpleNamespace(uid=uid,typ=typ)
        a=SimpleNamespace(uid=7,opcode='arith.addi',operands=(var(9),var(10)),results=(var(11),))
        b=SimpleNamespace(uid=8,opcode='tt.atomic_rmw',operands=(var(11),),results=(var(12),))
        hw=SimpleNamespace(p=SimpleNamespace(warps=2,operations=(a,b)))
        value=Work(4.,{'VALU':2.},(9,10),(11,),issue={'VALU':2.},source_operation=7,
                   wave_services=(('VALU',0,1.),('VALU',1,1.)))
        atom=replace(self.make_work(),inputs=(11,),outputs=(12,),source_operation=8,latency=26.,
                     services={ATOMIC_RESOURCE:24.,'LGKM':2.},issue={ATOMIC_RESOURCE:24.,'LGKM':4.},
                     wave_services=(('LGKM',0,2.),('LGKM',1,2.)),atomic_wave_release=AtomicWaveRelease(2,1,2.,12.,2.,False,15.))
        _, loop=expose_wave_frontiers(hw,[value,Loop([atom],2)],[],1)
        self.assertEqual(loop.body[0].device_expansion.nodes[0].inputs,(('wave-value',11,0),))
        _, loop=expose_wave_frontiers(hw,[value,Loop([atom],2,((11,9,12,13),))],[],1)
        self.assertIsNone(loop.body[0].device_expansion)

    def test_no_return_histogram_reserves_one_enqueue_per_proved_issuing_wave(self):
        hw = SimpleNamespace(p=SimpleNamespace(target='hip:gfx936', wave_size=64, warps=2),
                             cal=SimpleNamespace(nonreturn_atomic_enqueue_ticks=8.))
        plan = Plan(latency=180., demand={ATOMIC_RESOURCE:128.})
        bind_nonreturn_enqueue(hw, plan, 'ds_add_u32', [(1,(64.,0.)), (2,(32.,1.))])
        self.assertEqual(plan.latency,180.)
        self.assertEqual(plan.demand,{ATOMIC_RESOURCE:128., 'LGKM':24.})
        self.assertEqual(plan.wave_demand,{('LGKM',0):16., ('LGKM',1):8.})
        unproved=Plan()
        bind_nonreturn_enqueue(hw, unproved, 'ds_add_u32', [(2,(64.,0.))])
        self.assertFalse(unproved.demand)

    def test_match_existing_bill_and_reject_partial_owner_shapes(self):
        one = AtomicCohort(SimpleNamespace(resource=ATOMIC_RESOURCE), 15., 12.,
                          {'measured_last_issue_delta_ticks': 2.})
        cal = SimpleNamespace(atomic_burst_contract=lambda *a, **k: one)
        whole = replace(one, completion=54., service_work=48.)
        requests = [(2, (64., 64.)), (2, (32., 32.))]
        self.assertEqual(same_word_release(cal, whole, requests, 2), AtomicWaveRelease(2, 2, 2., 12., 6.))
        self.assertIsNone(same_word_release(cal, replace(whole, service_work=24.), requests, 2))
        self.assertIsNone(same_word_release(cal, whole, [requests[0], (1, (64., 0.))], 2))

    def make_work(self):
        region = Region('shared:72', (((), 0, 4),), True)
        return Work(51., {ATOMIC_RESOURCE: 48.}, ('ptr',), ('old',), region, reads=True, writes=True,
                    source_operation=1, issue={ATOMIC_RESOURCE: 48., 'LGKM': 4.}, request='lgkm',
                    shared_allocations=('shared:72',), relaxed_lds_atomic=True,
                    atomic_wave_release=AtomicWaveRelease(2, 2, 2., 12., 3.))

    def test_cu_bank_arbitrates_wave_arrivals_without_a_construction_barrier(self):
        atom = self.make_work()
        expansion = returning_atomic_waves(atom, 2, {'ptr'})
        self.assertIsNotNone(expansion)
        parts = expansion.device_expansion.nodes
        self.assertEqual(work_totals(parts), {ATOMIC_RESOURCE: 48., 'LGKM': 8.})
        self.assertEqual(sum(part.request == 'lgkm' for part in parts), 4)
        early = Work(60., inputs=(('wave-value', 'old', 0),))
        nodes = [Work(0., outputs=(('wave-value', 'ptr', 0),)),
                 Work(40., outputs=(('wave-value', 'ptr', 1),)), *parts, early]
        placement = WavePlacement(2, 2, 2.)
        # Wave 0 finishes two bank slots at 27, before wave 1 finishes at 67.
        # Its private consumer therefore finishes at 87 rather than 127.
        self.assertEqual(replay([(nodes, 1.)], 1, 1, placement=placement)[0], 87.)
        aliased_read = Work(30., memory=atom.memory, reads=True)
        wait = Work(30., barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication')
        for consumer in (aliased_read, wait, replace(early, latency=30., inputs=atom.outputs)):
            self.assertEqual(replay([([*nodes[:-1], consumer], 1.)], 1, 1, placement=placement)[0], 97.)

    def test_only_wave_private_ssa_consumers_get_the_return_clock(self):
        typ = SimpleNamespace(shape=(128,), layout='#blocked')
        v = lambda uid: SimpleNamespace(uid=uid, typ=typ)
        atom = SimpleNamespace(uid=1, opcode='tt.atomic_rmw', operands=(v('ptr'),), results=(v('old'),))
        use = SimpleNamespace(uid=2, opcode='arith.addi', operands=(v('old'),), results=(v('new'),))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(atom, use)))
        step = Work(3., {'VALU': 2.}, ('old',), ('new',), issue={'VALU': 2.}, source_operation=2,
                    wave_services=(('VALU', 0, 1.), ('VALU', 1, 1.)))
        expanded, user = expose_wave_frontiers(hw, [self.make_work(), step], [], 4)
        self.assertIsNotNone(expanded.device_expansion)
        self.assertEqual(user.device_expansion.nodes[1].inputs, (('wave-value', 'old', 1),))
        partial = Work(0., waits=(('lgkm', 1),))
        self.assertIsNone(expose_wave_frontiers(hw, [self.make_work(), step, partial], [], 4)[0].device_expansion)
