"""Atomic geometry integration, without expected operator winner labels."""
import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from cost_model_mix.models.isa_reference.calibration import Price
from cost_model_mix.models.isa_reference.extract import Instruction
from cost_model_mix.models.isa_reference.model import DifferentialModel,Context

class AtomicRegionIntegrationTests(unittest.TestCase):
 def test_atomic_address_scene_cannot_overwrite_opcode_count_dictionary(self):
  class PrimitiveOnly:
   def price(self,inst,cache='L2',conflict=1,atomic_unique_addresses=None):return Price(4.,1.,'LGKM' if inst.kind=='lds_atomic' else 'VALU','synthetic primitive test','measured')
   def phase_conflict(self,opcode,geometry):return {'factor':1}
  model=DifferentialModel(PrimitiveOnly())
  ins=[Instruction(0,'ds_add_u32','v0,v1','entry',kind='lds_atomic',width=4),Instruction(1,'v_add_u32','v2,v3,v4','entry',kind='valu')]
  kernel=SimpleNamespace(paths={},hashes={},instructions=ins,warnings=[])
  model.memory_geometry=lambda *args,**kwargs:[{'kind':'lds_atomic','width':4,'returns_value':False,'atomic_operation':'add','base':'shared','waves':[{'active_lanes':64,'lines':1,'phase32_lines':2,'groups':1,'unknown_lanes':0}],
    'known_atomic_unique_addresses_per_wave':[1],'unknown_control':False,'issued_waves':1}]
  region=model._regions(kernel,{'sizes':{}},Context(1,1,1.,1.,80,[]))
  self.assertEqual(len(region),1);self.assertIn('lds_atomic',region[0].kind_counts);self.assertIn('valu',region[0].kind_counts)
  self.assertEqual(region[0].geometry[0]['atomic_scene']['known_full_wave_unique_addresses'],1)
