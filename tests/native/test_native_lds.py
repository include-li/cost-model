"""Pure compiler-artifact counterexamples; no operator measurements/winners."""
import unittest
from cost_model_mix.models.native.extract import parse_assembly
from cost_model_mix.models.native.native_lds import native_lds_geometry, IntegerSlice, MASK64

HEADER=''' .amdgcn_target "amdgcn-amd-amdhsa--gfx936:xnack-"
 .amdhsa_system_vgpr_workitem_id 0
'''

def analyze(body,waves=1):
    text=HEADER+body
    return native_lds_geometry(text,parse_assembly(text,[])[0],waves)

class NativeAddressTests(unittest.TestCase):
    def test_actual_native_offset_and_wave_flat_workitem_id(self):
        rows,proof=analyze('v_lshlrev_b32_e32 v1, 2, v0\nds_write_b32 v1,v2 offset:16\ns_endpgm',2)
        row=next(iter(rows.values()));self.assertTrue(proof['fixed_point'])
        self.assertEqual([x['constant'] for x in row['lds_lane_offsets']], [i*4+16 for i in range(128)])
        self.assertTrue(row['bank_address_only'])
    def test_bit_reverse_and_xor_add_retained_through_dual_lds_address(self):
        text = """v_and_b32_e32 v1, 3, v0
v_bfrev_b32_e32 v1, v1
v_lshrrev_b32_e32 v1, 26, v1
v_xad_u32 v2, v1, 32, 8
ds_read2_b32 v[3:4], v2 offset1:32
s_endpgm"""
        rows, proof = analyze(text)
        self.assertTrue(proof['fixed_point'])
        row, = rows.values()
        addresses = [((lo ^ 32) + 8) for lo in (0, 32, 16, 48)] * 16
        self.assertEqual([part['constant'] for part in row['lds_segments'][0]['lds_lane_offsets']], addresses)
        self.assertEqual([part['constant'] for part in row['lds_segments'][1]['lds_lane_offsets']],
                         [base + 128 for base in addresses])

    def test_cfg_join_does_not_take_first_textual_predecessor(self):
        rows,_=analyze('s_cbranch_scc1 .LBB0_2\nv_mov_b32_e32 v1,0\ns_branch .LBB0_3\n.LBB0_2:\nv_mov_b32_e32 v1,128\n.LBB0_3:\nds_write_b32 v1,v2\ns_endpgm')
        self.assertEqual(rows,{})
    def test_loop_first_iteration_is_not_an_invariant(self):
        rows,proof=analyze('v_mov_b32_e32 v1,0\n.LBB0_1:\nds_write_b32 v1,v2\nv_add_u32_e32 v1,4,v1\ns_cbranch_scc0 .LBB0_1\ns_endpgm')
        self.assertTrue(proof['fixed_point']);self.assertEqual(rows,{})
    def test_loop_invariant_workitem_slice_survives_backedge(self):
        rows,_=analyze('v_and_b32_e32 v1,31,v0\n.LBB0_1:\nv_lshlrev_b32_e32 v2,2,v1\nds_write_b32 v2,v3\ns_cbranch_scc0 .LBB0_1\ns_endpgm')
        row=next(iter(rows.values()));self.assertEqual(row['lds_lane_offsets'][33]['constant'],4)
    def test_unknown_load_and_unsupported_result_are_not_addresses(self):
        for producer in ['ds_read_b32 v1,v0','v_mfma_f32_16x16x16f16 v1,v2,v3,v4','v_mov_b32_dpp v1,v0 quad_perm:[0,1,2,3]']:
            rows,_=analyze(producer+'\nds_write_b32 v1,v2\ns_endpgm')
            self.assertFalse(any(x['kind']=='lds_store' for x in rows.values()))
    def test_dual_offset_access_not_synthesized_as_contiguous(self):
        rows,_=analyze('ds_read2_b64 v[1:4],v0 offset0:1 offset1:17\ns_endpgm')
        row=next(iter(rows.values()))
        self.assertNotIn('lds_lane_offsets',row)
        self.assertEqual(row['dual_byte_offsets'],[8,136])
        self.assertEqual([part['width'] for part in row['lds_segments']],[8,8])
    def test_missing_or_incompatible_workitem_abi_gives_no_override(self):
        text=HEADER.replace('workitem_id 0','workitem_id 2')+'ds_write_b32 v0,v1'
        rows,proof=native_lds_geometry(text,parse_assembly(text,[])[0],1)
        self.assertEqual(rows,{});self.assertFalse(proof['supported'])
    def test_static_exec_mask_preserves_inactive_lane_registers(self):
        rows,_=analyze('v_mov_b32_e32 v1,0\nv_cmp_lt_u32_e32 vcc,v0,8\ns_and_saveexec_b64 s[0:1],vcc\nv_mov_b32_e32 v1,4\nds_write_b32 v1,v2\ns_or_b64 exec,exec,s[0:1]\nds_write_b32 v1,v2\ns_endpgm')
        a,b=rows.values();self.assertEqual(a['waves'][0]['active_lanes'],8)
        self.assertEqual([x['constant'] for x in b['lds_lane_offsets']],[4]*8+[0]*56)
    def test_unknown_exec_does_not_overwrite_old_value_as_fact(self):
        rows,_=analyze('v_mov_b32_e32 v1,0\ns_and_b64 exec,exec,s[0:1]\nv_mov_b32_e32 v1,4\ns_mov_b64 exec,-1\nds_write_b32 v1,v2\ns_endpgm')
        self.assertEqual(rows,{})
    def test_comparison_destination_not_implicitly_also_vcc(self):
        s=IntegerSlice(64);state={'v0':tuple(range(64)),'exec':(MASK64,)*64,'vcc':(MASK64,)*64}
        ins=parse_assembly('v_cmp_lt_u32_e64 s[0:1],v0,8',[])[0][0];s.apply(state,ins)
        self.assertEqual(state['vcc'],(MASK64,)*64);self.assertEqual(s.get(state,'s[0:1]',64),(255,)*64)
    def test_explicit_half_exec_write_changes_native_lane_mask(self):
        rows,_=analyze('s_mov_b32 exec_hi,0\nds_write_b32 v0,v1\ns_endpgm')
        self.assertEqual(next(iter(rows.values()))['waves'][0]['active_lanes'],32)
    def test_unknown_carry_cannot_reuse_a_preceding_comparison_mask(self):
        rows,_=analyze('v_cmp_lt_u32_e32 vcc,v0,8\nv_add_co_u32_e64 v1,vcc,v2,v3\ns_and_saveexec_b64 s[0:1],vcc\nv_mov_b32_e32 v1,4\ns_mov_b64 exec,-1\nds_write_b32 v1,v2\ns_endpgm')
        self.assertEqual(rows,{})
    def test_movk_sign_extends_its_actual_sixteen_bit_immediate(self):
        rows,_=analyze('s_movk_i32 s0,0xffff\n v_mov_b32_e32 v1,s0\n ds_write_b32 v1,v2\n s_endpgm')
        self.assertEqual(next(iter(rows.values()))['lds_lane_offsets'][0]['constant'],0xffffffff)
    def test_unproven_bfe_width_domain_does_not_emit_zero_address(self):
        rows,_=analyze('v_bfe_u32 v1,v0,0,32\n ds_write_b32 v1,v2\n s_endpgm')
        self.assertEqual(rows,{})
    def test_arithmetic_wraps_at_actual_register_width(self):
        rows,_=analyze('v_mov_b32_e32 v1,0xffffffff\nv_add_u32_e32 v1,2,v1\nds_write_b32 v1,v2\ns_endpgm')
        self.assertEqual(next(iter(rows.values()))['lds_lane_offsets'][0]['constant'],1)

if __name__=='__main__':unittest.main()
