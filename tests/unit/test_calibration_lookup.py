import unittest
from types import SimpleNamespace
from cost_model_ttgir.models.calibration_lookup import rows

class CalibrationLookupTests(unittest.TestCase):
    def test_hash_bound_queries_preserve_order_and_fresh_list_semantics(self):
        c=SimpleNamespace(tables={'x':[{'kind':'b','v':0},{'kind':'a','v':1},{'kind':'a','v':2}]},hashes={'x':'frozen'})
        a=rows(c,'x',{'kind':'a'});self.assertEqual([r['v'] for r in a],[1,2]);a.clear()
        self.assertEqual([r['v'] for r in rows(c,'x',{'kind':'a'})],[1,2])
        c.tables['x']=[{'kind':'a','v':3}]
        self.assertEqual(rows(c,'x',{'kind':'a'}),[{'kind':'a','v':3}])
    def test_unbound_mutable_fixtures_are_not_cached(self):
        c=SimpleNamespace(tables={'x':[{'kind':'a'}]},hashes={})
        self.assertEqual(len(rows(c,'x',{'kind':'a'})),1)
        c.tables['x'][0]['kind']='b';self.assertEqual(rows(c,'x',{'kind':'a'}),[])
