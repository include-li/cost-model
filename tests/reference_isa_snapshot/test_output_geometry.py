"""Storage codec is lossless; no prediction/primitive data is filtered."""
import copy,unittest
from cost_model_mix.models.isa_reference.output import compact_geometry,expand_geometry
class GeometryStorageTests(unittest.TestCase):
 def test_exact_large_repeated_lane_map_roundtrip(self):
  array=[{'constant':4*i,'symbolic':False,'active':True} for i in range(1024)]
  result={'result':'baseline_better','delta_cost':123.,'regions':[{'geometry':{'lds_lane_offsets':array}},{'geometry':{'lds_lane_offsets':copy.deepcopy(array)}}]}
  compact=compact_geometry(result)
  self.assertEqual(len(compact['geometry_array_storage']['arrays']),1)
  self.assertEqual(expand_geometry(compact),result)
  self.assertEqual(compact['delta_cost'],123.)
 def test_missing_or_modified_geometry_cannot_pass_as_complete(self):
  compact=compact_geometry({'lds_lane_offsets':[{'constant':i} for i in range(128)]})
  key=next(iter(compact['geometry_array_storage']['arrays']))
  compact['geometry_array_storage']['arrays'][key][0]['constant']=999
  with self.assertRaisesRegex(ValueError,'identity'):expand_geometry(compact)
 def test_small_or_unrelated_arrays_not_rewritten(self):
  result={'price_points':list(range(1000)),'lds_lane_offsets':[{'constant':0}]}
  self.assertEqual(compact_geometry(result),result)
