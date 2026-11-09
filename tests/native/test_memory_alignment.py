"""Compiler-source attribution: no expected operator winners or manual maps."""
import unittest
from cost_model_mix.models.native.extract import Instruction
from cost_model_mix.models.native.geometry import analyze_memory
from cost_model_mix.models.native.memory_alignment import MemoryGeometryIndex

class CompilerDebugAttributionTests(unittest.TestCase):
 def geometry(self,line,width=4,base='first',returned=False):
  return {'kind':'lds_atomic' if returned else 'lds_store','width':width,'base':base,'returns_value':returned,'llvm_debug_location':['/actual/kernel.py',line,7], 'waves':[{'active_lanes':64}]}
 def test_native_scheduling_can_reverse_same_kind_width_accesses(self):
  first=self.geometry(11,base='A');second=self.geometry(22,base='B');index=MemoryGeometryIndex([first,second])
  a,e=index.match(Instruction(0,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4,source_location=('/actual/kernel.py',22,7)))
  b,_=index.match(Instruction(1,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4,source_location=('/actual/kernel.py',11,7)))
  self.assertIs(a,second);self.assertIs(b,first);self.assertEqual(e['method'],'compiler_source_location_kind_width')
 def test_unrelated_native_point_does_not_receive_another_loads_address(self):
  index=MemoryGeometryIndex([self.geometry(11)])
  value,proof=index.match(Instruction(0,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4,source_location=('/actual/kernel.py',12,7)))
  self.assertIsNone(value);self.assertEqual(proof['method'],'unresolved_compiler_source_geometry')
 def test_native_width_and_atomic_return_semantics_not_merged(self):
  index=MemoryGeometryIndex([self.geometry(11,width=16),self.geometry(22,returned=True)])
  wrong_width,_=index.match(Instruction(0,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4,source_location=('/actual/kernel.py',11,7)))
  self.assertIsNone(wrong_width)
  wrong_return,_=index.match(Instruction(1,'ds_add_u32','v0,v1','entry',kind='lds_atomic',width=4,source_location=('/actual/kernel.py',22,7)))
  self.assertIsNone(wrong_return)
 def test_location_absence_is_disclosed_not_pretended_exact(self):
  index=MemoryGeometryIndex([self.geometry(11)])
  value,proof=index.match(Instruction(0,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4))
  self.assertIsNotNone(value);self.assertEqual(proof['method'],'unattributed_geometry_bound')
 def test_actual_llvm_location_scopes_resolve_to_file_line_column(self):
  ir='''define void @k(ptr %out) {
entry:
 store i32 1, ptr %out, align 4, !dbg !7
 ret void
}
!1 = !DIFile(filename: "kernel.py", directory: "/actual")
!2 = distinct !DISubprogram(name: "k", scope: !1, file: !1, line: 1)
!6 = !DILexicalBlock(scope: !2, file: !1, line: 8, column: 0)
!7 = !DILocation(line: 11, column: 7, scope: !6)
'''
  row=analyze_memory(ir,1)[0];self.assertEqual(row['llvm_debug_location'],['/actual/kernel.py',11,7]);self.assertEqual(row['kind'],'vmem_store')
 def test_repeated_source_site_keeps_ambiguity_visible(self):
  index=MemoryGeometryIndex([self.geometry(11,base='A'),self.geometry(11,base='B')])
  _,proof=index.match(Instruction(0,'ds_write_b32','v0,v1','entry',kind='lds_store',width=4,source_location=('/actual/kernel.py',11,7)))
  self.assertFalse(proof['occurrence_cycle_assumption']);self.assertEqual(proof['compatible_source_access_count'],2)
  self.assertEqual(proof['method'],'compiler_source_compatible_geometry_bound')
