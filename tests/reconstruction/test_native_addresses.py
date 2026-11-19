"""Compiler buffer-mask semantics, independent of operator timings."""
import unittest

from cost_model_mix.models.native.geometry import LaneAnalyzer, analyze_memory


def buffer_ir(sentinel=-2147483648, bound=2147483646, scalar='0', reverse=False):
    arms=f'i32 {sentinel}, i32 %bytes' if reverse else f'i32 %bytes, i32 {sentinel}'
    return f'''define void @kernel(ptr addrspace(1) %base, i32 %limit, i32 %extra) {{
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %desc = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %base, i16 0, i32 {bound}, i32 159744)
  %mask = icmp slt i32 %tid, %limit
  %bytes = shl i32 %tid, 1
  %offset = select i1 %mask, {arms}
  %value = call i16 @llvm.amdgcn.raw.ptr.buffer.load.i16(ptr addrspace(8) %desc, i32 %offset, i32 {scalar}, i32 0)
  call void @llvm.amdgcn.raw.ptr.buffer.store.i16(i16 %value, ptr addrspace(8) %desc, i32 %offset, i32 {scalar}, i32 0)
  ret void
}}'''


class BufferFloatingTypeFacts(unittest.TestCase):
    def test_scalar_mangled_float_load_and_store_widths(self):
        for mangled, llvm, width in (('f16', 'half', 2), ('bf16', 'bfloat', 2),
                                     ('f32', 'float', 4), ('f64', 'double', 8)):
            with self.subTest(typ=mangled):
                text = (buffer_ir().replace('load.i16', 'load.' + mangled)
                        .replace('store.i16', 'store.' + mangled)
                        .replace('call i16 @llvm.amdgcn.raw', 'call ' + llvm + ' @llvm.amdgcn.raw')
                        .replace('store.' + mangled + '(i16 %value', 'store.' + mangled + '(' + llvm + ' %value'))
                access = LaneAnalyzer(text).run()
                self.assertEqual([(row.kind, row.width) for row in access],
                                 [('vmem_load', width), ('vmem_store', width)])


class AffineBitAddressFacts(unittest.TestCase):
    def test_symbolic_workgroup_shift_or_lane_retains_coalescing(self):
        text = """define amdgpu_kernel void @k(ptr addrspace(1) %data) {
entry:
  %pid = call i32 @llvm.amdgcn.workgroup.id.x()
  %lane = call i32 @llvm.amdgcn.workitem.id.x()
  %group = shl i32 %pid, 6
  %elem = or i32 %group, %lane
  %idx = xor i32 %elem, 1
  %byte = shl i32 %idx, 2
  %desc = call ptr addrspace(8) @llvm.amdgcn.make.buffer.rsrc.p8.p1(ptr addrspace(1) %data, i16 0, i32 2147483646, i32 159744)
  %load = call float @llvm.amdgcn.raw.ptr.buffer.load.f32(ptr addrspace(8) %desc, i32 %byte, i32 0, i32 0)
  ret void
}
"""
        row, = analyze_memory(text, 1, program_ids=(None, 0, 0), grid_shape=(64, 1, 1))
        wave, = row['waves']
        self.assertLessEqual(wave['lines'], 5)  # unresolved base alignment can add one boundary line
        self.assertEqual(row['address_ranges'][0]['terms'], (('program_id:0', 256),))
        self.assertEqual((row['address_ranges'][0]['lower'], row['address_ranges'][0]['upper']), (0, 256))

    def test_symbolic_bits_overlapping_constant_are_not_folded(self):
        from cost_model_mix.models.native.geometry import low_bit_update
        from cost_model_mix.models.ttgir.geometry import Expr
        self.assertIsNone(low_bit_update('or', Expr.symbol('unknown'), 8))


class BufferMaskFacts(unittest.TestCase):
    def test_unknown_mask_keeps_feasible_contiguous_addresses(self):
        for sentinel in (-2147483648,-8):
            for reverse in (False,True):
                rows=LaneAnalyzer(buffer_ir(sentinel=sentinel,reverse=reverse)).run()
                self.assertEqual([row.kind for row in rows],['vmem_load','vmem_store'])
                for row in rows:
                    geometry=row.geometry()
                    self.assertEqual(geometry['waves'][0]['lines'],2)
                    self.assertEqual(geometry['waves'][0]['groups'],1)
                    self.assertEqual(geometry['waves'][0]['active_lanes'],64)
                    self.assertEqual(geometry['known_waves'][0]['active_lanes'],0)
                    self.assertTrue(geometry['unknown_control'])

    def test_known_mask_and_all_oob_keep_existing_semantics(self):
        for limit,active,lines in ((0,0,0),(16,16,1),(64,64,2)):
            for row in LaneAnalyzer(buffer_ir(),sizes={'limit':limit}).run():
                geometry=row.geometry()
                self.assertEqual(geometry['waves'][0]['active_lanes'],active)
                self.assertEqual(geometry['waves'][0]['lines'],lines)
                self.assertEqual(geometry['issued_waves'],1)

    def test_no_proof_when_other_arm_can_access_memory(self):
        geometry=LaneAnalyzer(buffer_ir(sentinel=0)).run()[0].geometry()
        self.assertGreater(geometry['waves'][0]['groups'],1)

    def test_no_proof_for_unknown_range_or_extra_scalar_offset(self):
        for text in (buffer_ir(bound='%extra'),buffer_ir(scalar='%extra'),buffer_ir(scalar='8')):
            geometry=LaneAnalyzer(text).run()[0].geometry()
            self.assertGreater(geometry['waves'][0]['groups'],1)

    def test_partial_oob_and_uint32_wrap_do_not_prove_an_inactive_arm(self):
        for text in (buffer_ir(sentinel=63,bound=64),buffer_ir(sentinel=-1)):
            geometry=LaneAnalyzer(text).run()[0].geometry()
            self.assertGreater(geometry['waves'][0]['groups'],1)

    def test_sliced_and_full_interpretation_agree(self):
        self.assertEqual(analyze_memory(buffer_ir(),1,use_value_slice=True),
                         analyze_memory(buffer_ir(),1,use_value_slice=False))

    def test_conditional_load_value_is_not_unconditional_payload(self):
        text=buffer_ir().replace('  ret void','  %plain = call i16 @llvm.amdgcn.raw.ptr.buffer.load.i16(ptr addrspace(8) %desc, i32 %bytes, i32 0, i32 0)\n  ret void')
        analyzer=LaneAnalyzer(text);analyzer.run()
        self.assertTrue(all(a!=b for a,b in zip(analyzer.values['%value'],analyzer.values['%plain'])))

    def test_identical_select_arms_preserve_lane_values(self):
        text=buffer_ir().replace('i32 %bytes, i32 -2147483648','i32 %bytes, i32 %bytes')
        geometry=LaneAnalyzer(text).run()[0].geometry()
        self.assertEqual(geometry['waves'][0]['lines'],2)


class FreezeFacts(unittest.TestCase):
    def test_data_only_freeze_fact_is_independent_of_interpreter_slicing(self):
        text='''define void @kernel(ptr %base, ptr addrspace(3) %shared) {
entry:
  store i32 7, ptr addrspace(3) %shared
  %loaded = load i32, ptr addrspace(3) %shared
  %frozen = freeze i32 %loaded
  %pointer = getelementptr i32, ptr %base, i32 %frozen
  %value = load i32, ptr %pointer
  ret void
}'''
        self.assertEqual(analyze_memory(text,1,use_value_slice=True),
                         analyze_memory(text,1,use_value_slice=False))

    def test_freezing_a_bound_divisor_preserves_the_actual_lane_map(self):
        text='''define void @kernel(ptr %base, i32 %divisor) {
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %frozen = freeze i32 %divisor
  %index = udiv i32 %tid, %frozen
  %pointer = getelementptr i32, ptr %base, i32 %index
  %value = load i32, ptr %pointer
  ret void
}'''
        frozen=LaneAnalyzer(text,sizes={'divisor':4}).run()[0].geometry()
        direct=LaneAnalyzer(text.replace('%frozen = freeze i32 %divisor','').replace('i32 %tid, %frozen','i32 %tid, %divisor'),sizes={'divisor':4}).run()[0].geometry()
        self.assertEqual(frozen,direct)
        self.assertEqual(frozen['waves'][0]['lines'],1)

    def test_freezing_known_lane_ids_does_not_create_gather_addresses(self):
        text='''define void @kernel(ptr %base) {
entry:
  %tid = call i32 @llvm.amdgcn.workitem.id.x()
  %frozen = freeze i32 %tid
  %pointer = getelementptr i32, ptr %base, i32 %frozen
  %value = load i32, ptr %pointer
  ret void
}'''
        self.assertEqual(LaneAnalyzer(text).run()[0].geometry()['waves'][0]['lines'],4)

    def test_undef_and_poison_freezes_are_not_concrete_constants(self):
        for token in ('undef','poison'):
            analyzer=LaneAnalyzer('define void @kernel() {\nentry:\n%a = freeze i32 '+token+'\n%b = freeze i32 '+token+'\nret void\n}')
            analyzer.run()
            self.assertTrue(all(value.known() is None for value in analyzer.values['%a']))
            self.assertNotEqual(analyzer.values['%a'],analyzer.values['%b'])


if __name__=='__main__':
    unittest.main()
