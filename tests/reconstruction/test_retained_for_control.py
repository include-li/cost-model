"""A known replay count does not delete a runtime scalar backedge."""
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Loop, Schedule, Work
from cost_model_mix.core.source_loop_control import retained_for_control
from cost_model_mix.models.ttgir.ttgir_hardware import Plan


class RetainedForTests(unittest.TestCase):
    def fixture(self):
        scalar=SimpleNamespace(element='i32',shape=())
        lit=SimpleNamespace(opcode='arith.constant')
        a=SimpleNamespace(uid=1,typ=scalar,argument=False,producer=lit)
        b=SimpleNamespace(uid=2,typ=scalar,argument=True,producer=None)
        c=SimpleNamespace(uid=3,typ=scalar,argument=False,producer=lit)
        loop=SimpleNamespace(opcode='scf.for',uid=4,bounds=(a,b,c),attrs={})
        load=SimpleNamespace(opcode='hcug.buffer_load')
        body=SimpleNamespace(operations=(load,))
        p=SimpleNamespace(warps=1,wave_size=64,target='hip:gfx936')
        hw=SimpleNamespace(p=p,primitive=lambda *a,**k:Plan(latency=1.,demand={'SALU':k['waves']}))
        def replay(hw,op,plan,ins,outs):
            return Work(plan.latency,plan.demand,ins,outs)
        return hw,loop,body,replay

    def test_fence_waits_for_issue_but_not_for_outstanding_store(self):
        hw,loop,body,price=self.fixture()
        ctl=retained_for_control(hw,loop,3,body,price)
        request=Work(100.,{'VMEM':1.,'MEMORY_HBM':1.},outputs=('tile',),source='load')
        use=Work(8.,{'VALU':1.},inputs=('tile',),outputs=('carried',),source='use')
        store=Work(200.,{'LGKM':1.,'LDS_MEMORY':1.},inputs=('tile',),request='lgkm',source='store')
        body=[request,use,store]
        normal=Schedule(trace_events=True).run(body*2)
        guarded=body+list(ctl.latch)
        kept=Schedule(trace_events=True).run(guarded*2)
        compact=Schedule().run([Loop(guarded,2)])
        loads=lambda x:[e.start for e in x.execution_events if e.source=='load' and e.resource=='VMEM']
        self.assertEqual(loads(normal),[0.,1.])
        # Later issue is gated by the branch after the 100-tick use, not
        # by either its 8-tick writeback or the 200-tick posted store.
        self.assertEqual(loads(kept),[0.,101.])
        self.assertFalse(ctl.latch[-1].waits)
        self.assertEqual(max(kept.finish.values()),max(compact.finish.values()))

    def test_multiwave_uniform_pc_counts_each_wave_without_a_barrier(self):
        hw,loop,body,price=self.fixture()
        hw.p.warps=4
        ctl=retained_for_control(hw,loop,3,body,price)
        self.assertEqual(ctl.latch[0].services, {'SALU':8.})
        self.assertEqual(ctl.latch[1].services, {'SALU':4.})
        self.assertTrue(ctl.latch[1].gate)
        self.assertFalse(ctl.latch[1].barrier)
        self.assertFalse(ctl.latch[1].waits)

    def test_compile_time_bound_or_pipeline_hint_does_not_claim_retained_pc(self):
        hw,loop,body,price=self.fixture()
        self.assertIsNotNone(retained_for_control(hw,loop,3,body,price))
        b=loop.bounds[1]
        b.argument=False;b.producer=loop.bounds[0].producer
        self.assertIsNone(retained_for_control(hw,loop,3,body,price))
        b.argument=True;b.producer=None
        loop.attrs['tt.loop_unroll_factor']=3
        self.assertIsNone(retained_for_control(hw,loop,3,body,price))
