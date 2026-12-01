"""A replicated output store needs the actually emitting wave's value."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Schedule, Work, work_totals
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_wave_frontier import owner_store


class WaveOwnerStoreTests(unittest.TestCase):
    def fixture(self):
        ty = SimpleNamespace(shape=(8,),layout='#linear')
        data = SimpleNamespace(uid=10,typ=ty)
        base = SimpleNamespace(uid=11,typ=SimpleNamespace(shape=(),layout=None))
        offset = SimpleNamespace(uid=12,typ=ty)
        op = SimpleNamespace(opcode='hcug.buffer_store',operands=(data,base,offset),attrs={})
        hw = SimpleNamespace(layout=lambda ty: SimpleNamespace(bases=((),(),((0,),),())))
        store = Work(40.,{'VMEM':2.,'MEMORY_HBM':8.},(10,11,12),(),writes=True,
                     memory=Region('global:out',(((),0,32),),True),
                     wave_services=(('VMEM',0,2.),),wire=Wire(32,40.))
        return hw,op,store

    def test_store_issues_from_owner_without_dropping_sibling_computation(self):
        hw,op,store = self.fixture()
        earlier=('wave-value',10,0)
        later=('wave-value',10,1)
        before=[Work(10.,outputs=(earlier,)),Work(100.,outputs=(later,)),Work(0.,inputs=(earlier,later),outputs=(10,))]
        expanded = owner_store(hw,op,store,{10}).nodes
        self.assertEqual(expanded[0].inputs,(earlier,11,12))
        self.assertEqual(expanded[0].logical_wave,0)
        self.assertEqual(work_totals(expanded),work_totals([store]))
        self.assertEqual(expanded[0].wire,store.wire)
        old = Schedule().run(before+[store]);new = Schedule().run(before+list(expanded))
        self.assertEqual(max(old.finish.values()),140.)
        self.assertEqual(max(new.stores[store.memory].values()),50.)
        self.assertEqual(max(new.finish.values()),100.)

    def test_no_single_owner_claim_for_distinct_logical_waves(self):
        hw,op,store = self.fixture()
        self.assertIsNone(owner_store(hw,op,replace(store,wave_services=(('VMEM',1,2.),)),{10}))
        varying = SimpleNamespace(layout=lambda ty: SimpleNamespace(bases=((),(),((1,),),())))
        self.assertIsNone(owner_store(varying,op,store,{10}))
        fuzzy = replace(store,memory=replace(store.memory,complete=False))
        self.assertIsNone(owner_store(hw,op,fuzzy,{10}))
