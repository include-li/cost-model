	.text
	.amdgcn_target "amdgcn-amd-amdhsa--gfx936:sramecc+"
	.protected	_Z4fillPjj              ; -- Begin function _Z4fillPjj
	.globl	_Z4fillPjj
	.p2align	8
	.type	_Z4fillPjj,@function
_Z4fillPjj:                             ; @_Z4fillPjj
; %bb.0:
	s_load_dword s0, s[4:5], 0x1c
	s_load_dword s1, s[4:5], 0x8
	s_waitcnt lgkmcnt(0)
	s_and_b32 s0, s0, 0xffff
	s_mul_i32 s6, s6, s0
	v_add_u32_e32 v0, s6, v0
	v_cmp_gt_u32_e32 vcc, s1, v0
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB0_2
; %bb.1:
	s_mov_b32 s0, 0x9e3779b1
	v_mul_lo_u32 v2, v0, s0
	s_load_dwordx2 s[0:1], s[4:5], 0x0
	v_mov_b32_e32 v1, 0
	v_lshrrev_b32_e32 v3, 7, v0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_xor_b32_e32 v2, v2, v3
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, s1
	v_add_co_u32_e32 v0, vcc, s0, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
.LBB0_2:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z4fillPjj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 272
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
		.amdhsa_next_free_vgpr 4
		.amdhsa_next_free_sgpr 7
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
	.text
.Lfunc_end0:
	.size	_Z4fillPjj, .Lfunc_end0-_Z4fillPjj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 120
; NumSgprs: 11
; NumVgprs: 4
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 0
; NumSGPRsForWavesPerEU: 11
; NumVGPRsForWavesPerEU: 4
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.text
	.protected	_Z5touchPKj             ; -- Begin function _Z5touchPKj
	.globl	_Z5touchPKj
	.p2align	8
	.type	_Z5touchPKj,@function
_Z5touchPKj:                            ; @_Z5touchPKj
; %bb.0:
	s_load_dword s2, s[4:5], 0x14
	s_load_dwordx2 s[0:1], s[4:5], 0x0
	v_mov_b32_e32 v1, 0
	s_waitcnt lgkmcnt(0)
	s_and_b32 s2, s2, 0xffff
	s_mul_i32 s6, s6, s2
	v_add_lshl_u32 v0, s6, v0, 2
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v2, s1
	v_add_co_u32_e32 v0, vcc, s0, v0
	v_addc_co_u32_e32 v1, vcc, v2, v1, vcc
	;;#ASMSTART
	global_load_dwordx4 v[0:3], v[0:1], off
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt vmcnt(0)
	;;#ASMEND
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5touchPKj
		.amdhsa_group_segment_fixed_size 0
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 264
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
		.amdhsa_next_free_vgpr 4
		.amdhsa_next_free_sgpr 7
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
	.text
.Lfunc_end1:
	.size	_Z5touchPKj, .Lfunc_end1-_Z5touchPKj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 84
; NumSgprs: 11
; NumVgprs: 4
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 0
; NumSGPRsForWavesPerEU: 11
; NumVGPRsForWavesPerEU: 4
; Occupancy: 10
; WaveLimiterHint : 0
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELb1EEvPKhPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELb1EEvPKhPj ; -- Begin function _Z5probeILb1ELb1EEvPKhPj
	.globl	_Z5probeILb1ELb1EEvPKhPj
	.p2align	8
	.type	_Z5probeILb1ELb1EEvPKhPj,@function
_Z5probeILb1ELb1EEvPKhPj:               ; @_Z5probeILb1ELb1EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	s_lshl_b32 s4, s6, 13
	v_lshlrev_b32_e32 v1, 5, v0
	v_and_b32_e32 v2, 0x1fc0, v1
	v_and_b32_e32 v1, 32, v1
	s_waitcnt lgkmcnt(0)
	s_add_u32 s0, s0, s4
	s_addc_u32 s1, s1, 0
	v_mov_b32_e32 v3, s1
	v_add_co_u32_e32 v2, vcc, s0, v2
	v_addc_co_u32_e32 v3, vcc, 0, v3, vcc
	v_add_co_u32_e32 v1, vcc, v2, v1
	v_addc_co_u32_e32 v2, vcc, 0, v3, vcc
	v_add_co_u32_e32 v17, vcc, 0x1000, v1
	v_addc_co_u32_e32 v18, vcc, 0, v2, vcc
	;;#ASMSTART
	global_load_dwordx4 v[13:16], v[17:18], off offset:-4096 glc
	global_load_dwordx4 v[9:12], v[17:18], off offset:-4080 glc
	global_load_dwordx4 v[5:8], v[17:18], off offset:-2048 glc
	global_load_dwordx4 v[1:4], v[17:18], off offset:-2032 glc
	s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_lt_i32_e64 s[0:1], 62, v0
	s_mov_b64 s[4:5], 0
	v_cmp_eq_u32_e32 vcc, 63, v0
	s_and_saveexec_b64 s[8:9], s[0:1]
	s_xor_b64 s[0:1], exec, s[8:9]
	s_cbranch_execnz .LBB2_4
; %bb.1:                                ; %Flow
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execnz .LBB2_5
.LBB2_2:                                ; %Flow40
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execnz .LBB2_6
.LBB2_3:
	s_endpgm
.LBB2_4:                                ; %LeafBlock38
	s_and_b64 s[4:5], vcc, exec
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execz .LBB2_2
.LBB2_5:                                ; %LeafBlock
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_andn2_b64 s[4:5], s[4:5], exec
	s_and_b64 s[8:9], vcc, exec
	s_or_b64 s[4:5], s[4:5], s[8:9]
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execz .LBB2_3
.LBB2_6:
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v14, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v15, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v16, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v9, v9, v13
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v10, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v11, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v12, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v5, v5, v9
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v6, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v7, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v8, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v1, v1, v5
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v2, v1
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v3, v1
	v_cmp_eq_u32_e32 vcc, 63, v0
	v_alignbit_b32 v1, v1, v1, 25
	v_cndmask_b32_e64 v0, 0, 1, vcc
	v_add_u32_e32 v2, v4, v1
	v_lshl_or_b32 v0, s6, 1, v0
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELb1EEvPKhPj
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
		.amdhsa_next_free_vgpr 19
		.amdhsa_next_free_sgpr 10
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
	.section	.text._Z5probeILb1ELb1EEvPKhPj,#alloc,#execinstr
.Lfunc_end2:
	.size	_Z5probeILb1ELb1EEvPKhPj, .Lfunc_end2-_Z5probeILb1ELb1EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 444
; NumSgprs: 14
; NumVgprs: 19
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 19
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELb0EEvPKhPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELb0EEvPKhPj ; -- Begin function _Z5probeILb1ELb0EEvPKhPj
	.globl	_Z5probeILb1ELb0EEvPKhPj
	.p2align	8
	.type	_Z5probeILb1ELb0EEvPKhPj,@function
_Z5probeILb1ELb0EEvPKhPj:               ; @_Z5probeILb1ELb0EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	s_lshl_b32 s4, s6, 13
	v_lshlrev_b32_e32 v1, 5, v0
	v_and_b32_e32 v2, 0x1fc0, v1
	v_and_b32_e32 v1, 32, v1
	s_waitcnt lgkmcnt(0)
	s_add_u32 s0, s0, s4
	s_addc_u32 s1, s1, 0
	v_mov_b32_e32 v3, s1
	v_add_co_u32_e32 v2, vcc, s0, v2
	v_addc_co_u32_e32 v3, vcc, 0, v3, vcc
	v_add_co_u32_e32 v1, vcc, v2, v1
	v_addc_co_u32_e32 v2, vcc, 0, v3, vcc
	v_add_co_u32_e32 v17, vcc, 0x1000, v1
	v_addc_co_u32_e32 v18, vcc, 0, v2, vcc
	;;#ASMSTART
	global_load_dwordx4 v[13:16], v[17:18], off offset:-4096
	global_load_dwordx4 v[9:12], v[17:18], off offset:-4080
	global_load_dwordx4 v[5:8], v[17:18], off offset:-2048
	global_load_dwordx4 v[1:4], v[17:18], off offset:-2032
	s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_lt_i32_e64 s[0:1], 62, v0
	s_mov_b64 s[4:5], 0
	v_cmp_eq_u32_e32 vcc, 63, v0
	s_and_saveexec_b64 s[8:9], s[0:1]
	s_xor_b64 s[0:1], exec, s[8:9]
	s_cbranch_execnz .LBB3_4
; %bb.1:                                ; %Flow
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execnz .LBB3_5
.LBB3_2:                                ; %Flow40
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execnz .LBB3_6
.LBB3_3:
	s_endpgm
.LBB3_4:                                ; %LeafBlock38
	s_and_b64 s[4:5], vcc, exec
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execz .LBB3_2
.LBB3_5:                                ; %LeafBlock
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_andn2_b64 s[4:5], s[4:5], exec
	s_and_b64 s[8:9], vcc, exec
	s_or_b64 s[4:5], s[4:5], s[8:9]
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execz .LBB3_3
.LBB3_6:
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v14, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v15, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v16, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v9, v9, v13
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v10, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v11, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v12, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v5, v5, v9
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v6, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v7, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v8, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v1, v1, v5
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v2, v1
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v3, v1
	v_cmp_eq_u32_e32 vcc, 63, v0
	v_alignbit_b32 v1, v1, v1, 25
	v_cndmask_b32_e64 v0, 0, 1, vcc
	v_add_u32_e32 v2, v4, v1
	v_lshl_or_b32 v0, s6, 1, v0
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELb0EEvPKhPj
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
		.amdhsa_next_free_vgpr 19
		.amdhsa_next_free_sgpr 10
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
	.section	.text._Z5probeILb1ELb0EEvPKhPj,#alloc,#execinstr
.Lfunc_end3:
	.size	_Z5probeILb1ELb0EEvPKhPj, .Lfunc_end3-_Z5probeILb1ELb0EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 444
; NumSgprs: 14
; NumVgprs: 19
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 19
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELb1EEvPKhPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELb1EEvPKhPj ; -- Begin function _Z5probeILb0ELb1EEvPKhPj
	.globl	_Z5probeILb0ELb1EEvPKhPj
	.p2align	8
	.type	_Z5probeILb0ELb1EEvPKhPj,@function
_Z5probeILb0ELb1EEvPKhPj:               ; @_Z5probeILb0ELb1EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	s_lshl_b32 s4, s6, 13
	v_lshlrev_b32_e32 v1, 5, v0
	v_and_b32_e32 v2, 0x1fc0, v1
	v_and_b32_e32 v1, 32, v1
	s_waitcnt lgkmcnt(0)
	s_add_u32 s0, s0, s4
	s_addc_u32 s1, s1, 0
	v_mov_b32_e32 v3, s1
	v_add_co_u32_e32 v2, vcc, s0, v2
	v_addc_co_u32_e32 v3, vcc, 0, v3, vcc
	v_add_co_u32_e32 v1, vcc, v2, v1
	v_addc_co_u32_e32 v2, vcc, 0, v3, vcc
	v_add_co_u32_e32 v17, vcc, 0x1000, v1
	v_addc_co_u32_e32 v18, vcc, 0, v2, vcc
	;;#ASMSTART
	global_load_dwordx4 v[13:16], v[17:18], off offset:-4096 glc
	global_load_dwordx4 v[9:12], v[17:18], off offset:-2032 glc
	global_load_dwordx4 v[5:8], v[17:18], off offset:0 glc
	global_load_dwordx4 v[1:4], v[17:18], off offset:2064 glc
	s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_lt_i32_e64 s[0:1], 62, v0
	s_mov_b64 s[4:5], 0
	v_cmp_eq_u32_e32 vcc, 63, v0
	s_and_saveexec_b64 s[8:9], s[0:1]
	s_xor_b64 s[0:1], exec, s[8:9]
	s_cbranch_execnz .LBB4_4
; %bb.1:                                ; %Flow
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execnz .LBB4_5
.LBB4_2:                                ; %Flow40
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execnz .LBB4_6
.LBB4_3:
	s_endpgm
.LBB4_4:                                ; %LeafBlock38
	s_and_b64 s[4:5], vcc, exec
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execz .LBB4_2
.LBB4_5:                                ; %LeafBlock
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_andn2_b64 s[4:5], s[4:5], exec
	s_and_b64 s[8:9], vcc, exec
	s_or_b64 s[4:5], s[4:5], s[8:9]
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execz .LBB4_3
.LBB4_6:
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v14, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v15, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v16, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v9, v9, v13
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v10, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v11, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v12, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v5, v5, v9
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v6, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v7, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v8, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v1, v1, v5
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v2, v1
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v3, v1
	v_cmp_eq_u32_e32 vcc, 63, v0
	v_alignbit_b32 v1, v1, v1, 25
	v_cndmask_b32_e64 v0, 0, 1, vcc
	v_add_u32_e32 v2, v4, v1
	v_lshl_or_b32 v0, s6, 1, v0
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELb1EEvPKhPj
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
		.amdhsa_next_free_vgpr 19
		.amdhsa_next_free_sgpr 10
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
	.section	.text._Z5probeILb0ELb1EEvPKhPj,#alloc,#execinstr
.Lfunc_end4:
	.size	_Z5probeILb0ELb1EEvPKhPj, .Lfunc_end4-_Z5probeILb0ELb1EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 444
; NumSgprs: 14
; NumVgprs: 19
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 19
; Occupancy: 10
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELb0EEvPKhPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELb0EEvPKhPj ; -- Begin function _Z5probeILb0ELb0EEvPKhPj
	.globl	_Z5probeILb0ELb0EEvPKhPj
	.p2align	8
	.type	_Z5probeILb0ELb0EEvPKhPj,@function
_Z5probeILb0ELb0EEvPKhPj:               ; @_Z5probeILb0ELb0EEvPKhPj
; %bb.0:
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	s_lshl_b32 s4, s6, 13
	v_lshlrev_b32_e32 v1, 5, v0
	v_and_b32_e32 v2, 0x1fc0, v1
	v_and_b32_e32 v1, 32, v1
	s_waitcnt lgkmcnt(0)
	s_add_u32 s0, s0, s4
	s_addc_u32 s1, s1, 0
	v_mov_b32_e32 v3, s1
	v_add_co_u32_e32 v2, vcc, s0, v2
	v_addc_co_u32_e32 v3, vcc, 0, v3, vcc
	v_add_co_u32_e32 v1, vcc, v2, v1
	v_addc_co_u32_e32 v2, vcc, 0, v3, vcc
	v_add_co_u32_e32 v17, vcc, 0x1000, v1
	v_addc_co_u32_e32 v18, vcc, 0, v2, vcc
	;;#ASMSTART
	global_load_dwordx4 v[13:16], v[17:18], off offset:-4096
	global_load_dwordx4 v[9:12], v[17:18], off offset:-2032
	global_load_dwordx4 v[5:8], v[17:18], off offset:0
	global_load_dwordx4 v[1:4], v[17:18], off offset:2064
	s_waitcnt vmcnt(0)
	;;#ASMEND
	v_cmp_lt_i32_e64 s[0:1], 62, v0
	s_mov_b64 s[4:5], 0
	v_cmp_eq_u32_e32 vcc, 63, v0
	s_and_saveexec_b64 s[8:9], s[0:1]
	s_xor_b64 s[0:1], exec, s[8:9]
	s_cbranch_execnz .LBB5_4
; %bb.1:                                ; %Flow
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execnz .LBB5_5
.LBB5_2:                                ; %Flow40
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execnz .LBB5_6
.LBB5_3:
	s_endpgm
.LBB5_4:                                ; %LeafBlock38
	s_and_b64 s[4:5], vcc, exec
	s_andn2_saveexec_b64 s[0:1], s[0:1]
	s_cbranch_execz .LBB5_2
.LBB5_5:                                ; %LeafBlock
	v_cmp_eq_u32_e32 vcc, 0, v0
	s_andn2_b64 s[4:5], s[4:5], exec
	s_and_b64 s[8:9], vcc, exec
	s_or_b64 s[4:5], s[4:5], s[8:9]
	s_or_b64 exec, exec, s[0:1]
	s_and_saveexec_b64 s[0:1], s[4:5]
	s_cbranch_execz .LBB5_3
.LBB5_6:
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v14, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v15, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v13, v16, v13
	v_alignbit_b32 v13, v13, v13, 25
	v_add_u32_e32 v9, v9, v13
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v10, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v11, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v9, v12, v9
	v_alignbit_b32 v9, v9, v9, 25
	v_add_u32_e32 v5, v5, v9
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v6, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v7, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v5, v8, v5
	v_alignbit_b32 v5, v5, v5, 25
	v_add_u32_e32 v1, v1, v5
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v2, v1
	v_alignbit_b32 v1, v1, v1, 25
	v_add_u32_e32 v1, v3, v1
	v_cmp_eq_u32_e32 vcc, 63, v0
	v_alignbit_b32 v1, v1, v1, 25
	v_cndmask_b32_e64 v0, 0, 1, vcc
	v_add_u32_e32 v2, v4, v1
	v_lshl_or_b32 v0, s6, 1, v0
	v_mov_b32_e32 v1, 0
	v_lshlrev_b64 v[0:1], 2, v[0:1]
	v_mov_b32_e32 v3, s3
	v_add_co_u32_e32 v0, vcc, s2, v0
	v_addc_co_u32_e32 v1, vcc, v3, v1, vcc
	global_store_dword v[0:1], v2, off
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELb0EEvPKhPj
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
		.amdhsa_next_free_vgpr 19
		.amdhsa_next_free_sgpr 10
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
	.section	.text._Z5probeILb0ELb0EEvPKhPj,#alloc,#execinstr
.Lfunc_end5:
	.size	_Z5probeILb0ELb0EEvPKhPj, .Lfunc_end5-_Z5probeILb0ELb0EEvPKhPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 444
; NumSgprs: 14
; NumVgprs: 19
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 0 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 19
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
      - .offset:         8
        .size:           4
        .value_kind:     by_value
      - .offset:         16
        .size:           4
        .value_kind:     hidden_block_count_x
      - .offset:         20
        .size:           4
        .value_kind:     hidden_block_count_y
      - .offset:         24
        .size:           4
        .value_kind:     hidden_block_count_z
      - .offset:         28
        .size:           2
        .value_kind:     hidden_group_size_x
      - .offset:         30
        .size:           2
        .value_kind:     hidden_group_size_y
      - .offset:         32
        .size:           2
        .value_kind:     hidden_group_size_z
      - .offset:         34
        .size:           2
        .value_kind:     hidden_remainder_x
      - .offset:         36
        .size:           2
        .value_kind:     hidden_remainder_y
      - .offset:         38
        .size:           2
        .value_kind:     hidden_remainder_z
      - .offset:         56
        .size:           8
        .value_kind:     hidden_global_offset_x
      - .offset:         64
        .size:           8
        .value_kind:     hidden_global_offset_y
      - .offset:         72
        .size:           8
        .value_kind:     hidden_global_offset_z
      - .offset:         80
        .size:           2
        .value_kind:     hidden_grid_dims
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z4fillPjj
    .private_segment_fixed_size: 0
    .sgpr_count:     11
    .sgpr_spill_count: 0
    .symbol:         _Z4fillPjj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     4
    .vgpr_spill_count: 0
    .wavefront_size: 64
  - .args:
      - .address_space:  global
        .offset:         0
        .size:           8
        .value_kind:     global_buffer
      - .offset:         8
        .size:           4
        .value_kind:     hidden_block_count_x
      - .offset:         12
        .size:           4
        .value_kind:     hidden_block_count_y
      - .offset:         16
        .size:           4
        .value_kind:     hidden_block_count_z
      - .offset:         20
        .size:           2
        .value_kind:     hidden_group_size_x
      - .offset:         22
        .size:           2
        .value_kind:     hidden_group_size_y
      - .offset:         24
        .size:           2
        .value_kind:     hidden_group_size_z
      - .offset:         26
        .size:           2
        .value_kind:     hidden_remainder_x
      - .offset:         28
        .size:           2
        .value_kind:     hidden_remainder_y
      - .offset:         30
        .size:           2
        .value_kind:     hidden_remainder_z
      - .offset:         48
        .size:           8
        .value_kind:     hidden_global_offset_x
      - .offset:         56
        .size:           8
        .value_kind:     hidden_global_offset_y
      - .offset:         64
        .size:           8
        .value_kind:     hidden_global_offset_z
      - .offset:         72
        .size:           2
        .value_kind:     hidden_grid_dims
    .fp64_status:    0
    .group_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .kernarg_segment_size: 264
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 256
    .name:           _Z5touchPKj
    .private_segment_fixed_size: 0
    .sgpr_count:     11
    .sgpr_spill_count: 0
    .symbol:         _Z5touchPKj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     4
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
    .name:           _Z5probeILb1ELb1EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELb1EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     19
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
    .name:           _Z5probeILb1ELb0EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELb0EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     19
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
    .name:           _Z5probeILb0ELb1EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELb1EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     19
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
    .name:           _Z5probeILb0ELb0EEvPKhPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELb0EEvPKhPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     19
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 2
...

	.end_amdgpu_metadata
