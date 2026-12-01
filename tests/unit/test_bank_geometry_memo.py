import copy
import json
import unittest
from cost_model_ttgir.models.bank_conflicts import phase_bound,_phase_degree
from cost_model_ttgir.models.ttgir.calibration import Calibration


class BankGeometryMemoTests(unittest.TestCase):
    def calibration(self):
        cal=Calibration.__new__(Calibration)
        cal.rows=lambda *args,**kwargs:[{'phase_groups':json.dumps([list(range(32))]),'width_bytes':'4'}]
        return cal

    def geometry(self,runtime=False):
        return {'runtime_data_address_unknown':runtime,'lds_lane_offsets':[
            {'constant':0,'active':True,'unknown':False,'symbol_group':'group'+str(i),'bank_terms':[['symbol'+str(i),4]]}
            for i in range(32)]}

    def test_strict_geometry_matches_analytic_bound_and_returns_fresh_result(self):
        cal=self.calibration();geometry=self.geometry()
        expected=Calibration.phase_conflict.__wrapped__(cal,'ds_read_b32',geometry)
        first=cal.phase_conflict('ds_read_b32',geometry)
        self.assertEqual(first,expected)
        first['factor']=99
        shifted=copy.deepcopy(geometry)
        for row in shifted['lds_lane_offsets']:row['constant']+=128
        self.assertEqual(cal.phase_conflict('ds_read_b32',shifted),expected)

    def test_runtime_bound_is_invariant_to_ssa_names_and_uniform_translation(self):
        cal=self.calibration();geometry=self.geometry(True)
        first=phase_bound(cal,'ds_read_b32',geometry)
        hits=_phase_degree.cache_info().hits
        other=copy.deepcopy(geometry)
        for index,row in enumerate(other['lds_lane_offsets']):
            row['constant']+=256;row['symbol_group']='renamed-group'+str(index)
            row['bank_terms']=[['different-epoch-'+str(index),4]]
        self.assertEqual(phase_bound(cal,'ds_read_b32',other),first)
        self.assertGreater(_phase_degree.cache_info().hits,hits)

    def test_read_broadcasts_and_write_requests_keep_different_multiplicity(self):
        cal=self.calibration();geometry={'runtime_data_address_unknown':True,'lds_lane_offsets':[
            {'constant':0,'active':True,'unknown':False,'symbol_group':'same','bank_terms':[]} for _ in range(32)]}
        self.assertEqual(phase_bound(cal,'ds_read_b32',geometry)['predicted_phase_degree'],1)
        self.assertEqual(phase_bound(cal,'ds_write_b32',geometry)['predicted_phase_degree'],32)
