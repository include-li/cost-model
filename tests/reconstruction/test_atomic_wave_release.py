"""Same-word atomic wave credits preserve the shared port and LDS effects."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cost_model_mix.core.algebra import Work, work_totals
from cost_model_mix.core.calendar import replay
from cost_model_mix.core.dispatch import WavePlacement
from cost_model_mix.core.memory import Region
from cost_model_mix.core.source_atomic_packets import returning_atomic_waves
from cost_model_mix.core.source_wave_frontier import expose_wave_frontiers
from cost_model_mix.models.ttgir.ttgir_atomic_contracts import (
    ATOMIC_RESOURCE, AtomicCohort, AtomicWaveRelease, same_word_release,
)
from cost_model_mix.models.ttgir.runtime_atomics import bind_nonreturn_enqueue
from cost_model_mix.models.ttgir.ttgir_hardware import Plan


class AtomicWaveReleaseTests(unittest.TestCase):
    def test_nonreturn_exec_guard_has_its_own_issue_work_and_no_bank_cost(self):
        hw = SimpleNamespace(p=SimpleNamespace(target='hip:gfx936',wave_size=64,warps=2),symbolic=object(),
            cal=SimpleNamespace(nonreturn_atomic_enqueue_ticks=8.),
            primitive=lambda key,kind,n,waves: Plan(latency=.25,demand={'SALU':.25*n}))
        mask = SimpleNamespace(typ=SimpleNamespace(shape=(128,)))
        requests=[(2,(64.,64.)),(1,(0.,16.))]
        for literal, guard in (((False,None),2.25),((True,True),0.)):
            plan=Plan(latency=200.,demand={ATOMIC_RESOURCE:384.})
            with patch('cost_model_mix.models.ttgir.predicate_estimates.uniform_compile_literal',return_value=literal):
                bind_nonreturn_enqueue(hw,plan,'ds_add_u32',requests,mask=mask)
            self.assertEqual(plan.latency,200.)
            self.assertEqual(plan.demand[ATOMIC_RESOURCE],384.)
            self.assertEqual(plan.demand.get('SALU',0.),guard)
            self.assertEqual(plan.wave_demand.get(('SALU',1),0.),guard*2/3)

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
