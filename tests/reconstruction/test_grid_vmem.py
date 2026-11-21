"""Mechanism tests with no operator identity, labels, device access or timings."""
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Work, Loop, phases
from cost_model_mix.core.grid_memory import account_memory, raw_working_set
from cost_model_mix.models.native.buffer_ranges import definitions, raw_window
from cost_model_mix.models.native.geometry import LaneAnalyzer
from cost_model_mix.models.native.memory_alignment import MemoryGeometryIndex
from cost_model_mix.models.native.parsed_ir import uniform_entry_inductions


def buffer_ir():
    return """define void @k(ptr addrspace(1) %src, ptr addrspace(1) %dst, i32 %idx) {
entry:
  %a = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %src, i16 0, i32 2147483646, i32 159744)
  %b = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %dst, i16 0, i32 2147483646, i32 159744)
  %i = call i32 @llvm.umin.i32(i32 %idx, i32 7)
  %byte = shl i32 %i, 2
  %pred = icmp ult i32 %idx, 100
  %mask = select i1 %pred, i32 %byte, i32 -2147483648
  %v = call i32 @llvm.amdgcn.raw.ptr.buffer.load.i32(ptr addrspace(8) %a, i32 %mask, i32 0, i32 0)
  call void @llvm.amdgcn.raw.ptr.buffer.store.i32(i32 %v, ptr addrspace(8) %b, i32 0, i32 0, i32 0)
  ret void
}"""


class GridVmemTests(unittest.TestCase):
    def test_clamp_before_mask_bounds_lines_without_knowing_indices(self):
        text = buffer_ir()
        self.assertEqual(raw_window('i32 %mask', 2147483646, 4, definitions(text)), (0, 28))
        geom = LaneAnalyzer(text).run()[0].geometry()
        self.assertTrue(geom['requires_buffer_resource'])
        self.assertEqual(geom['raw_byte_offset_window'], (0,28))
        self.assertLessEqual(geom['waves'][0]['lines'], 2)

    def test_unknown_flags_and_wrap_do_not_gain_a_small_window(self):
        text = buffer_ir()
        changed = LaneAnalyzer(text.replace('159744','159745')).run()[0].geometry()
        self.assertNotIn('raw_byte_offset_window', changed)
        defs = definitions(text.replace('i32 %byte, i32 -2147483648','i32 %byte, i32 -1'))
        self.assertIsNone(raw_window('i32 %mask', 2147483646, 4, defs))
        unknown = 'define void @x() {\n  %a = add i32 %some, 10\n; @llvm.amdgcn.raw.buffer.load\n}'
        self.assertIsNone(raw_window('i32 %a', 2147483646, 4, definitions(unknown)))

    def test_extent_uses_all_addresses_and_alias_contract(self):
        inst = {'provenance':{'compiler_buffer_bindings':{'src':{'storage':'a'},'dst':{'storage':'b'}}}}
        text = buffer_ir()
        self.assertEqual(raw_working_set(text,inst,[16,1,1],2), {'load':128,'store':128})
        self.assertIsNone(raw_working_set(text.replace('ret void','%z = load i8, ptr addrspace(1) %src\n  ret void'),inst,[1],2))
        self.assertIsNone(raw_working_set(text.replace('ret void','call void @llvm.memcpy()\n  ret void'),inst,[1],2))
        inst['provenance']['compiler_buffer_bindings']['dst']['storage']='a'
        self.assertIsNone(raw_working_set(text,inst,[1],2))

    def test_hbm_bandwidth_is_enforced_for_exact_grid_with_local_latency_floor(self):
        kernel = SimpleNamespace(paths={})
        nodes = [Loop([Work(1,{'MEMORY_HBM':2.}),Work(1,{'MEMORY_HBM':3.})],3,())]
        for blocks, local in ((1,100.),(81,95.)):
            score, proof = account_memory(None,kernel,{},[blocks],nodes,phases(nodes),local)
            self.assertEqual(proof['grid_memory_service_ticks'], {'MEMORY_HBM':blocks*15})
            self.assertEqual(score,max(local,blocks*15))

    def test_raw_intrinsic_and_global_pointer_at_same_source_location(self):
        loc = ('k.py',10,2)
        raw = {'kind':'vmem_load','width':1,'waves':[],'llvm_debug_location':loc,'requires_buffer_resource':True}
        pointer = dict(raw,requires_buffer_resource=False)
        inst = SimpleNamespace(kind='vmem_load',width=1,opcode='global_load_ubyte',operands='',source_location=loc)
        row, _ = MemoryGeometryIndex([raw,pointer]).match(inst)
        self.assertIs(row,pointer)
        self.assertIsNone(MemoryGeometryIndex([raw]).match(inst)[0])

    def test_only_converged_counted_loop_has_uniform_byte_phase(self):
        ir = """define void @k() {
entry:
  br label %loop
loop:
  %i = phi i32 [ 0, %entry ], [ %next, %loop ]
  %next = add nuw nsw i32 %i, 32
  %ok = icmp ult i32 %i, 96
  br i1 %ok, label %loop, label %exit
exit:
  ret void
}"""
        self.assertEqual(uniform_entry_inductions(ir), {'%i':(0,32)})
        self.assertFalse(uniform_entry_inductions(ir.replace('i32 %i, 96','i32 %lane, 96')))
        self.assertFalse(uniform_entry_inductions(ir.replace('%i, 32','%i, %stride')))
