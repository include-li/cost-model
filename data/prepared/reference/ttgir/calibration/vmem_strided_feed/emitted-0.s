	.text
	.amdgcn_target "amdgcn-amd-amdhsa--gfx936:sramecc+"
	.section	.text._Z9read_tileILj1ELj8ELj128EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj8ELj128EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj8ELj128EEvPKhPj
	.globl	_Z9read_tileILj1ELj8ELj128EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj8ELj128EEvPKhPj,@function
_Z9read_tileILj1ELj8ELj128EEvPKhPj:     ; @_Z9read_tileILj1ELj8ELj128EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 4, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_mov_b32 s11, 0x27000
	s_brev_b32 s10, 64
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 6
	s_and_b32 s0, s0, 0x3ffc0
	v_or_b32_e32 v1, s0, v1
	s_lshr_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x7ffff80
	v_lshl_add_u32 v1, v1, 7, s0
	s_movk_i32 s0, 0x78
	s_mov_b32 s9, s1
	v_and_or_b32 v8, v2, s0, v1
	s_movk_i32 s0, 0x200
	v_mov_b32_e32 v7, 0
	;;#ASMSTART
	buffer_load_dwordx2 v[5:6], v8, s[8:11], 0 offen
v_mov_b32_e32 v9, v8
.rept 14
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[1:2], v9, s[8:11], 0 offen
.endr
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[3:4], v9, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB0_2
; %bb.1:
	v_add_u32_e32 v2, 0x1e00, v8
	v_xor_b32_e32 v2, v9, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v3
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v5, v4
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v7, v0, s[0:1]
.LBB0_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj8ELj128EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj8ELj128EEvPKhPj,#alloc,#execinstr
.Lfunc_end0:
	.size	_Z9read_tileILj1ELj8ELj128EEvPKhPj, .Lfunc_end0-_Z9read_tileILj1ELj8ELj128EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 236
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj1ELj16ELj128EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj16ELj128EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj16ELj128EEvPKhPj
	.globl	_Z9read_tileILj1ELj16ELj128EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj16ELj128EEvPKhPj,@function
_Z9read_tileILj1ELj16ELj128EEvPKhPj:    ; @_Z9read_tileILj1ELj16ELj128EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 3, v0
	v_lshlrev_b32_e32 v2, 4, v0
	s_mov_b32 s11, 0x27000
	s_brev_b32 s10, 64
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 6
	s_and_b32 s0, s0, 0x3ffc0
	v_or_b32_e32 v1, s0, v1
	s_lshr_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x7ffff80
	v_lshl_add_u32 v1, v1, 7, s0
	s_movk_i32 s0, 0x70
	s_mov_b32 s9, s1
	v_and_or_b32 v14, v2, s0, v1
	s_movk_i32 s0, 0x400
	v_mov_b32_e32 v13, 0
	;;#ASMSTART
	buffer_load_dwordx4 v[9:12], v14, s[8:11], 0 offen
v_mov_b32_e32 v15, v14
.rept 6
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[1:4], v15, s[8:11], 0 offen
.endr
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[5:8], v15, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB1_2
; %bb.1:
	v_add_u32_e32 v2, 0x1c00, v14
	v_xor_b32_e32 v2, v15, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v5
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v9, v8
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v13, v0, s[0:1]
.LBB1_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj16ELj128EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj16ELj128EEvPKhPj,#alloc,#execinstr
.Lfunc_end1:
	.size	_Z9read_tileILj1ELj16ELj128EEvPKhPj, .Lfunc_end1-_Z9read_tileILj1ELj16ELj128EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 236
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj8ELj128EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj8ELj128EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj8ELj128EEvPKhPj
	.globl	_Z9read_tileILj4ELj8ELj128EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj8ELj128EEvPKhPj,@function
_Z9read_tileILj4ELj8ELj128EEvPKhPj:     ; @_Z9read_tileILj4ELj8ELj128EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v6, 6, v0
	v_lshlrev_b32_e32 v1, 2, v6
	v_bfe_u32 v2, v0, 4, 2
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 6
	s_and_b32 s0, s0, 0x3ffc0
	v_or3_b32 v1, s0, v1, v2
	s_lshr_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x7ffff80
	v_lshl_add_u32 v1, v1, 7, s0
	v_lshlrev_b32_e32 v2, 3, v0
	s_movk_i32 s0, 0x78
	s_brev_b32 s10, 64
	s_mov_b32 s9, s1
	v_and_or_b32 v7, v2, s0, v1
	s_movk_i32 s0, 0x800
	v_and_b32_e32 v9, 63, v0
	;;#ASMSTART
	buffer_load_dwordx2 v[4:5], v7, s[8:11], 0 offen
v_mov_b32_e32 v8, v7
.rept 2
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[0:1], v8, s[8:11], 0 offen
.endr
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[2:3], v8, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v9
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB2_2
; %bb.1:
	v_add_u32_e32 v1, v4, v3
	v_add_u32_e32 v3, 0x1800, v7
	v_xor_b32_e32 v3, v8, v3
	v_xor_b32_e32 v2, v3, v2
	v_xor_b32_e32 v0, v2, v0
	v_xor_b32_e32 v2, v0, v1
	v_lshl_or_b32 v0, s6, 2, v6
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB2_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj8ELj128EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj8ELj128EEvPKhPj,#alloc,#execinstr
.Lfunc_end2:
	.size	_Z9read_tileILj4ELj8ELj128EEvPKhPj, .Lfunc_end2-_Z9read_tileILj4ELj8ELj128EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 268
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj16ELj128EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj16ELj128EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj16ELj128EEvPKhPj
	.globl	_Z9read_tileILj4ELj16ELj128EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj16ELj128EEvPKhPj,@function
_Z9read_tileILj4ELj16ELj128EEvPKhPj:    ; @_Z9read_tileILj4ELj16ELj128EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v8, 6, v0
	v_lshlrev_b32_e32 v1, 3, v8
	v_bfe_u32 v2, v0, 3, 3
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 6
	s_and_b32 s0, s0, 0x3ffc0
	v_or3_b32 v1, s0, v1, v2
	s_lshr_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x7ffff80
	v_lshl_add_u32 v1, v1, 7, s0
	v_lshlrev_b32_e32 v2, 4, v0
	s_movk_i32 s0, 0x70
	s_brev_b32 s10, 64
	s_mov_b32 s9, s1
	v_and_or_b32 v9, v2, s0, v1
	s_movk_i32 s0, 0x1000
	v_and_b32_e32 v15, 63, v0
	;;#ASMSTART
	buffer_load_dwordx4 v[0:3], v9, s[8:11], 0 offen
v_mov_b32_e32 v10, v9
.rept 0
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[11:14], v10, s[8:11], 0 offen
.endr
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[4:7], v10, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v15
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB3_2
; %bb.1:
	v_add_u32_e32 v1, 0x1000, v9
	v_add_u32_e32 v0, v0, v7
	v_xor_b32_e32 v1, v10, v1
	v_xor_b32_e32 v2, v1, v0
	v_lshl_or_b32 v0, s6, 2, v8
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB3_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj16ELj128EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj16ELj128EEvPKhPj,#alloc,#execinstr
.Lfunc_end3:
	.size	_Z9read_tileILj4ELj16ELj128EEvPKhPj, .Lfunc_end3-_Z9read_tileILj4ELj16ELj128EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 260
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj1ELj8ELj512EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj8ELj512EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj8ELj512EEvPKhPj
	.globl	_Z9read_tileILj1ELj8ELj512EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj8ELj512EEvPKhPj,@function
_Z9read_tileILj1ELj8ELj512EEvPKhPj:     ; @_Z9read_tileILj1ELj8ELj512EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 4, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_mov_b32 s11, 0x27000
	s_brev_b32 s10, 64
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0xffc0
	v_or_b32_e32 v1, s0, v1
	s_lshr_b32 s0, s6, 10
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x3ffffe
	s_and_b32 s1, s6, 1
	s_or_b32 s0, s0, s1
	s_lshl_b32 s0, s0, 7
	v_lshl_add_u32 v1, v1, 9, s0
	s_movk_i32 s0, 0x78
	v_and_or_b32 v8, v2, s0, v1
	s_movk_i32 s0, 0x800
	v_mov_b32_e32 v7, 0
	;;#ASMSTART
	buffer_load_dwordx2 v[5:6], v8, s[8:11], 0 offen
v_mov_b32_e32 v9, v8
.rept 14
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[1:2], v9, s[8:11], 0 offen
.endr
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[3:4], v9, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB4_2
; %bb.1:
	v_add_u32_e32 v2, 0x7800, v8
	v_xor_b32_e32 v2, v9, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v3
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v5, v4
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v7, v0, s[0:1]
.LBB4_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj8ELj512EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj8ELj512EEvPKhPj,#alloc,#execinstr
.Lfunc_end4:
	.size	_Z9read_tileILj1ELj8ELj512EEvPKhPj, .Lfunc_end4-_Z9read_tileILj1ELj8ELj512EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 248
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj1ELj16ELj512EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj16ELj512EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj16ELj512EEvPKhPj
	.globl	_Z9read_tileILj1ELj16ELj512EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj16ELj512EEvPKhPj,@function
_Z9read_tileILj1ELj16ELj512EEvPKhPj:    ; @_Z9read_tileILj1ELj16ELj512EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 3, v0
	v_lshlrev_b32_e32 v2, 4, v0
	s_mov_b32 s11, 0x27000
	s_brev_b32 s10, 64
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0xffc0
	v_or_b32_e32 v1, s0, v1
	s_lshr_b32 s0, s6, 10
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x3ffffe
	s_and_b32 s1, s6, 1
	s_or_b32 s0, s0, s1
	s_lshl_b32 s0, s0, 7
	v_lshl_add_u32 v1, v1, 9, s0
	s_movk_i32 s0, 0x70
	v_and_or_b32 v14, v2, s0, v1
	s_movk_i32 s0, 0x1000
	v_mov_b32_e32 v13, 0
	;;#ASMSTART
	buffer_load_dwordx4 v[9:12], v14, s[8:11], 0 offen
v_mov_b32_e32 v15, v14
.rept 6
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[1:4], v15, s[8:11], 0 offen
.endr
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[5:8], v15, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB5_2
; %bb.1:
	v_add_u32_e32 v2, 0x7000, v14
	v_xor_b32_e32 v2, v15, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v5
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v9, v8
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v13, v0, s[0:1]
.LBB5_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj16ELj512EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj16ELj512EEvPKhPj,#alloc,#execinstr
.Lfunc_end5:
	.size	_Z9read_tileILj1ELj16ELj512EEvPKhPj, .Lfunc_end5-_Z9read_tileILj1ELj16ELj512EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 248
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj8ELj512EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj8ELj512EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj8ELj512EEvPKhPj
	.globl	_Z9read_tileILj4ELj8ELj512EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj8ELj512EEvPKhPj,@function
_Z9read_tileILj4ELj8ELj512EEvPKhPj:     ; @_Z9read_tileILj4ELj8ELj512EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v6, 6, v0
	v_lshlrev_b32_e32 v1, 2, v6
	v_bfe_u32 v2, v0, 4, 2
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0xffc0
	v_or3_b32 v1, s0, v1, v2
	s_lshr_b32 s0, s6, 10
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x3ffffe
	s_and_b32 s1, s6, 1
	s_or_b32 s0, s0, s1
	s_lshl_b32 s0, s0, 7
	v_lshl_add_u32 v1, v1, 9, s0
	v_lshlrev_b32_e32 v2, 3, v0
	s_movk_i32 s0, 0x78
	s_brev_b32 s10, 64
	v_and_or_b32 v7, v2, s0, v1
	s_movk_i32 s0, 0x2000
	v_and_b32_e32 v9, 63, v0
	;;#ASMSTART
	buffer_load_dwordx2 v[4:5], v7, s[8:11], 0 offen
v_mov_b32_e32 v8, v7
.rept 2
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[0:1], v8, s[8:11], 0 offen
.endr
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[2:3], v8, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v9
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB6_2
; %bb.1:
	v_add_u32_e32 v1, v4, v3
	v_add_u32_e32 v3, 0x6000, v7
	v_xor_b32_e32 v3, v8, v3
	v_xor_b32_e32 v2, v3, v2
	v_xor_b32_e32 v0, v2, v0
	v_xor_b32_e32 v2, v0, v1
	v_lshl_or_b32 v0, s6, 2, v6
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB6_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj8ELj512EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj8ELj512EEvPKhPj,#alloc,#execinstr
.Lfunc_end6:
	.size	_Z9read_tileILj4ELj8ELj512EEvPKhPj, .Lfunc_end6-_Z9read_tileILj4ELj8ELj512EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 280
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj16ELj512EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj16ELj512EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj16ELj512EEvPKhPj
	.globl	_Z9read_tileILj4ELj16ELj512EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj16ELj512EEvPKhPj,@function
_Z9read_tileILj4ELj16ELj512EEvPKhPj:    ; @_Z9read_tileILj4ELj16ELj512EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v8, 6, v0
	v_lshlrev_b32_e32 v1, 3, v8
	v_bfe_u32 v2, v0, 3, 3
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0xffc0
	v_or3_b32 v1, s0, v1, v2
	s_lshr_b32 s0, s6, 10
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x3ffffe
	s_and_b32 s1, s6, 1
	s_or_b32 s0, s0, s1
	s_lshl_b32 s0, s0, 7
	v_lshl_add_u32 v1, v1, 9, s0
	v_lshlrev_b32_e32 v2, 4, v0
	s_movk_i32 s0, 0x70
	s_brev_b32 s10, 64
	v_and_or_b32 v9, v2, s0, v1
	s_movk_i32 s0, 0x4000
	v_and_b32_e32 v15, 63, v0
	;;#ASMSTART
	buffer_load_dwordx4 v[0:3], v9, s[8:11], 0 offen
v_mov_b32_e32 v10, v9
.rept 0
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[11:14], v10, s[8:11], 0 offen
.endr
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[4:7], v10, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v15
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB7_2
; %bb.1:
	v_add_u32_e32 v1, 0x4000, v9
	v_add_u32_e32 v0, v0, v7
	v_xor_b32_e32 v1, v10, v1
	v_xor_b32_e32 v2, v1, v0
	v_lshl_or_b32 v0, s6, 2, v8
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB7_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj16ELj512EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj16ELj512EEvPKhPj,#alloc,#execinstr
.Lfunc_end7:
	.size	_Z9read_tileILj4ELj16ELj512EEvPKhPj, .Lfunc_end7-_Z9read_tileILj4ELj16ELj512EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 272
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj1ELj8ELj4096EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj8ELj4096EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj8ELj4096EEvPKhPj
	.globl	_Z9read_tileILj1ELj8ELj4096EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj8ELj4096EEvPKhPj,@function
_Z9read_tileILj1ELj8ELj4096EEvPKhPj:    ; @_Z9read_tileILj1ELj8ELj4096EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 4, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_and_b32_e32 v2, 0x78, v2
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x1fc0
	v_or_b32_e32 v1, s0, v1
	s_lshl_b32 s0, s6, 7
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x80
	s_and_b32 s1, s6, 0xffffff00
	s_or_b32 s0, s0, s1
	v_or_b32_e32 v2, s0, v2
	s_brev_b32 s10, 64
	v_lshl_add_u32 v8, v1, 12, v2
	s_movk_i32 s0, 0x4000
	v_mov_b32_e32 v7, 0
	;;#ASMSTART
	buffer_load_dwordx2 v[5:6], v8, s[8:11], 0 offen
v_mov_b32_e32 v9, v8
.rept 14
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[1:2], v9, s[8:11], 0 offen
.endr
v_add_u32_e32 v9, s0, v9
buffer_load_dwordx2 v[3:4], v9, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB8_2
; %bb.1:
	v_add_u32_e32 v2, 0x3c000, v8
	v_xor_b32_e32 v2, v9, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v3
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v5, v4
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v7, v0, s[0:1]
.LBB8_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj8ELj4096EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj8ELj4096EEvPKhPj,#alloc,#execinstr
.Lfunc_end8:
	.size	_Z9read_tileILj1ELj8ELj4096EEvPKhPj, .Lfunc_end8-_Z9read_tileILj1ELj8ELj4096EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 248
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj1ELj16ELj4096EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj1ELj16ELj4096EEvPKhPj ; -- Begin function _Z9read_tileILj1ELj16ELj4096EEvPKhPj
	.globl	_Z9read_tileILj1ELj16ELj4096EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj1ELj16ELj4096EEvPKhPj,@function
_Z9read_tileILj1ELj16ELj4096EEvPKhPj:   ; @_Z9read_tileILj1ELj16ELj4096EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v1, 3, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x70, v2
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x1fc0
	v_or_b32_e32 v1, s0, v1
	s_lshl_b32 s0, s6, 7
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x80
	s_and_b32 s1, s6, 0xffffff00
	s_or_b32 s0, s0, s1
	v_or_b32_e32 v2, s0, v2
	s_brev_b32 s10, 64
	v_lshl_add_u32 v14, v1, 12, v2
	s_mov_b32 s0, 0x8000
	v_mov_b32_e32 v13, 0
	;;#ASMSTART
	buffer_load_dwordx4 v[9:12], v14, s[8:11], 0 offen
v_mov_b32_e32 v15, v14
.rept 6
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[1:4], v15, s[8:11], 0 offen
.endr
v_add_u32_e32 v15, s0, v15
buffer_load_dwordx4 v[5:8], v15, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB9_2
; %bb.1:
	v_add_u32_e32 v2, 0x38000, v14
	v_xor_b32_e32 v2, v15, v2
	s_mov_b32 s7, 0
	v_xor_b32_e32 v2, v2, v5
	s_lshl_b64 s[0:1], s[6:7], 2
	v_add_u32_e32 v0, v9, v8
	v_xor_b32_e32 v1, v2, v1
	s_add_u32 s0, s2, s0
	v_xor_b32_e32 v0, v1, v0
	s_addc_u32 s1, s3, s1
	global_store_dword v13, v0, s[0:1]
.LBB9_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj1ELj16ELj4096EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj1ELj16ELj4096EEvPKhPj,#alloc,#execinstr
.Lfunc_end9:
	.size	_Z9read_tileILj1ELj16ELj4096EEvPKhPj, .Lfunc_end9-_Z9read_tileILj1ELj16ELj4096EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 252
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj8ELj4096EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj8ELj4096EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj8ELj4096EEvPKhPj
	.globl	_Z9read_tileILj4ELj8ELj4096EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj8ELj4096EEvPKhPj,@function
_Z9read_tileILj4ELj8ELj4096EEvPKhPj:    ; @_Z9read_tileILj4ELj8ELj4096EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v6, 6, v0
	v_lshlrev_b32_e32 v1, 2, v6
	v_bfe_u32 v2, v0, 4, 2
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x1fc0
	v_or3_b32 v1, s0, v1, v2
	s_lshl_b32 s0, s6, 7
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x80
	s_and_b32 s1, s6, 0xffffff00
	v_lshlrev_b32_e32 v2, 3, v0
	s_or_b32 s0, s0, s1
	v_and_b32_e32 v2, 0x78, v2
	v_or_b32_e32 v2, s0, v2
	s_brev_b32 s10, 64
	v_lshl_add_u32 v7, v1, 12, v2
	s_mov_b32 s0, 0x10000
	v_and_b32_e32 v9, 63, v0
	;;#ASMSTART
	buffer_load_dwordx2 v[4:5], v7, s[8:11], 0 offen
v_mov_b32_e32 v8, v7
.rept 2
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[0:1], v8, s[8:11], 0 offen
.endr
v_add_u32_e32 v8, s0, v8
buffer_load_dwordx2 v[2:3], v8, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v9
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB10_2
; %bb.1:
	v_add_u32_e32 v1, v4, v3
	v_add_u32_e32 v3, 0x30000, v7
	v_xor_b32_e32 v3, v8, v3
	v_xor_b32_e32 v2, v3, v2
	v_xor_b32_e32 v0, v2, v0
	v_xor_b32_e32 v2, v0, v1
	v_lshl_or_b32 v0, s6, 2, v6
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB10_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj8ELj4096EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 10
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj8ELj4096EEvPKhPj,#alloc,#execinstr
.Lfunc_end10:
	.size	_Z9read_tileILj4ELj8ELj4096EEvPKhPj, .Lfunc_end10-_Z9read_tileILj4ELj8ELj4096EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 284
; NumSgprs: 16
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 10
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9read_tileILj4ELj16ELj4096EEvPKhPj,#alloc,#execinstr
	.protected	_Z9read_tileILj4ELj16ELj4096EEvPKhPj ; -- Begin function _Z9read_tileILj4ELj16ELj4096EEvPKhPj
	.globl	_Z9read_tileILj4ELj16ELj4096EEvPKhPj
	.p2align	8
	.type	_Z9read_tileILj4ELj16ELj4096EEvPKhPj,@function
_Z9read_tileILj4ELj16ELj4096EEvPKhPj:   ; @_Z9read_tileILj4ELj16ELj4096EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_lshrrev_b32_e32 v8, 6, v0
	v_lshlrev_b32_e32 v1, 3, v8
	v_bfe_u32 v2, v0, 3, 3
	s_mov_b32 s11, 0x27000
	s_waitcnt lgkmcnt(0)
	s_mov_b32 s8, s0
	s_lshl_b32 s0, s6, 5
	s_and_b32 s0, s0, 0x1fc0
	v_or3_b32 v1, s0, v1, v2
	s_lshl_b32 s0, s6, 7
	s_mov_b32 s9, s1
	s_and_b32 s0, s0, 0x80
	s_and_b32 s1, s6, 0xffffff00
	v_lshlrev_b32_e32 v2, 4, v0
	s_or_b32 s0, s0, s1
	v_and_b32_e32 v2, 0x70, v2
	v_or_b32_e32 v2, s0, v2
	s_brev_b32 s10, 64
	v_lshl_add_u32 v9, v1, 12, v2
	s_mov_b32 s0, 0x20000
	v_and_b32_e32 v15, 63, v0
	;;#ASMSTART
	buffer_load_dwordx4 v[0:3], v9, s[8:11], 0 offen
v_mov_b32_e32 v10, v9
.rept 0
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[11:14], v10, s[8:11], 0 offen
.endr
v_add_u32_e32 v10, s0, v10
buffer_load_dwordx4 v[4:7], v10, s[8:11], 0 offen
s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_eq_u32_e32 vcc, 0, v15
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB11_2
; %bb.1:
	v_add_u32_e32 v1, 0x20000, v9
	v_add_u32_e32 v0, v0, v7
	v_xor_b32_e32 v1, v10, v1
	v_xor_b32_e32 v2, v1, v0
	v_lshl_or_b32 v0, s6, 2, v8
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB11_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z9read_tileILj4ELj16ELj4096EEvPKhPj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 6
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 0
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_uses_dynamic_stack 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 16
		.amdhsa_next_free_sgpr 12
		.amdhsa_reserve_flat_scratch 0
		.amdhsa_reserve_xnack_mask 1
		.amdhsa_float_round_mode_32 0
		.amdhsa_float_round_mode_16_64 0
		.amdhsa_float_denorm_mode_32 3
		.amdhsa_float_denorm_mode_16_64 3
		.amdhsa_dx10_clamp 1
		.amdhsa_ieee_mode 1
		.amdhsa_fp16_overflow 0
		.amdhsa_exception_fp_ieee_invalid_op 0
		.amdhsa_exception_fp_denorm_src 0
		.amdhsa_exception_fp_ieee_div_zero 0
		.amdhsa_exception_fp_ieee_overflow 0
		.amdhsa_exception_fp_ieee_underflow 0
		.amdhsa_exception_fp_ieee_inexact 0
		.amdhsa_exception_int_div_zero 0
	.end_amdhsa_kernel
	.section	.text._Z9read_tileILj4ELj16ELj4096EEvPKhPj,#alloc,#execinstr
.Lfunc_end11:
	.size	_Z9read_tileILj4ELj16ELj4096EEvPKhPj, .Lfunc_end11-_Z9read_tileILj4ELj16ELj4096EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 276
; NumSgprs: 16
; NumVgprs: 16
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 16
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.ident	"clang version 17.0.0 (http://10.4.0.1/dcutoolkit/driverruntime/llvm-project.git 6ad204e7c757944bd452afd2b75e6946fa141acc)"
	.section	".note.GNU-stack"
	.addrsig
	.amdgpu_metadata
---
amdhsa.kernels:
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj8ELj128EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj8ELj128EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj16ELj128EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj16ELj128EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj8ELj128EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj8ELj128EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj16ELj128EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj16ELj128EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj8ELj512EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj8ELj512EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj16ELj512EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj16ELj512EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj8ELj512EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj8ELj512EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj16ELj512EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj16ELj512EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj8ELj4096EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj8ELj4096EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9read_tileILj1ELj16ELj4096EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj1ELj16ELj4096EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj8ELj4096EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj8ELj4096EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     10
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .address_space:  global
        .offset:         8
        .size:           8
        .value_kind:     global_buffer
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z9read_tileILj4ELj16ELj4096EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z9read_tileILj4ELj16ELj4096EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     16
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 2
...

	.end_amdgpu_metadata
