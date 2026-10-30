	.text
	.amdgcn_target "amdgcn-amd-amdhsa--gfx936:sramecc+"
	.section	.text._Z5probeILb1ELi1EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi1EEvPmPj ; -- Begin function _Z5probeILb1ELi1EEvPmPj
	.globl	_Z5probeILb1ELi1EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi1EEvPmPj,@function
_Z5probeILb1ELi1EEvPmPj:                ; @_Z5probeILb1ELi1EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB0_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB0_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v5, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v6, 63, v0
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_read2st64_b64 v[1:4], v5 offset0:0 offset1:1
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_add_u32_e32 v1, v1, v2
	v_add3_u32 v1, v1, v3, v4
	s_mov_b32 s6, 0x96969694
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v6
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB0_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB0_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb1ELi1EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 7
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
	.section	.text._Z5probeILb1ELi1EEvPmPj,#alloc,#execinstr
.Lfunc_end0:
	.size	_Z5probeILb1ELi1EEvPmPj, .Lfunc_end0-_Z5probeILb1ELi1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 368
; NumSgprs: 14
; NumVgprs: 7
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 7
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELi1EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELi1EEvPmPj ; -- Begin function _Z5probeILb0ELi1EEvPmPj
	.globl	_Z5probeILb0ELi1EEvPmPj
	.p2align	8
	.type	_Z5probeILb0ELi1EEvPmPj,@function
_Z5probeILb0ELi1EEvPmPj:                ; @_Z5probeILb0ELi1EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB1_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB1_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v2, 1
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB1_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB1_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb0ELi1EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 5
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
	.section	.text._Z5probeILb0ELi1EEvPmPj,#alloc,#execinstr
.Lfunc_end1:
	.size	_Z5probeILb0ELi1EEvPmPj, .Lfunc_end1-_Z5probeILb0ELi1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 328
; NumSgprs: 14
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 5
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELi2EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi2EEvPmPj ; -- Begin function _Z5probeILb1ELi2EEvPmPj
	.globl	_Z5probeILb1ELi2EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi2EEvPmPj,@function
_Z5probeILb1ELi2EEvPmPj:                ; @_Z5probeILb1ELi2EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB2_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB2_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v9, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_read2st64_b64 v[1:4], v9 offset0:0 offset1:1
ds_read2st64_b64 v[5:8], v9 offset0:1 offset1:2
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	s_memtime s[2:3]
	v_add3_u32 v1, v1, v3, v4
	v_add3_u32 v1, v6, v1, v5
	v_add3_u32 v1, v1, v7, v8
	s_mov_b32 s6, 0x2d2d2d28
	v_and_b32_e32 v2, 63, v0
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB2_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB2_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb1ELi2EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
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
	.section	.text._Z5probeILb1ELi2EEvPmPj,#alloc,#execinstr
.Lfunc_end2:
	.size	_Z5probeILb1ELi2EEvPmPj, .Lfunc_end2-_Z5probeILb1ELi2EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 392
; NumSgprs: 14
; NumVgprs: 10
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 10
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELi2EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELi2EEvPmPj ; -- Begin function _Z5probeILb0ELi2EEvPmPj
	.globl	_Z5probeILb0ELi2EEvPmPj
	.p2align	8
	.type	_Z5probeILb0ELi2EEvPmPj,@function
_Z5probeILb0ELi2EEvPmPj:                ; @_Z5probeILb0ELi2EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB3_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB3_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v2, 1
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB3_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB3_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb0ELi2EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 5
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
	.section	.text._Z5probeILb0ELi2EEvPmPj,#alloc,#execinstr
.Lfunc_end3:
	.size	_Z5probeILb0ELi2EEvPmPj, .Lfunc_end3-_Z5probeILb0ELi2EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 328
; NumSgprs: 14
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 5
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELi4EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi4EEvPmPj ; -- Begin function _Z5probeILb1ELi4EEvPmPj
	.globl	_Z5probeILb1ELi4EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi4EEvPmPj,@function
_Z5probeILb1ELi4EEvPmPj:                ; @_Z5probeILb1ELi4EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB4_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB4_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v17, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_read2st64_b64 v[1:4], v17 offset0:0 offset1:1
ds_read2st64_b64 v[5:8], v17 offset0:1 offset1:2
ds_read2st64_b64 v[9:12], v17 offset0:2 offset1:3
ds_read2st64_b64 v[13:16], v17 offset0:3 offset1:4
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v4
	v_add3_u32 v1, v6, v1, v5
	v_add3_u32 v1, v1, v7, v8
	v_add3_u32 v1, v10, v1, v9
	s_memtime s[2:3]
	v_add3_u32 v1, v1, v11, v12
	v_add3_u32 v1, v14, v1, v13
	v_add3_u32 v1, v1, v15, v16
	s_mov_b32 s6, 0x5a5a5a50
	v_and_b32_e32 v2, 63, v0
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB4_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB4_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb1ELi4EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 18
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
	.section	.text._Z5probeILb1ELi4EEvPmPj,#alloc,#execinstr
.Lfunc_end4:
	.size	_Z5probeILb1ELi4EEvPmPj, .Lfunc_end4-_Z5probeILb1ELi4EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 440
; NumSgprs: 14
; NumVgprs: 18
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 18
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELi4EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELi4EEvPmPj ; -- Begin function _Z5probeILb0ELi4EEvPmPj
	.globl	_Z5probeILb0ELi4EEvPmPj
	.p2align	8
	.type	_Z5probeILb0ELi4EEvPmPj,@function
_Z5probeILb0ELi4EEvPmPj:                ; @_Z5probeILb0ELi4EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB5_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB5_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v2, 1
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB5_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB5_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb0ELi4EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 5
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
	.section	.text._Z5probeILb0ELi4EEvPmPj,#alloc,#execinstr
.Lfunc_end5:
	.size	_Z5probeILb0ELi4EEvPmPj, .Lfunc_end5-_Z5probeILb0ELi4EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 328
; NumSgprs: 14
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 5
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELi8EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi8EEvPmPj ; -- Begin function _Z5probeILb1ELi8EEvPmPj
	.globl	_Z5probeILb1ELi8EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi8EEvPmPj,@function
_Z5probeILb1ELi8EEvPmPj:                ; @_Z5probeILb1ELi8EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB6_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB6_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v33, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_read2st64_b64 v[1:4], v33 offset0:0 offset1:1
ds_read2st64_b64 v[5:8], v33 offset0:1 offset1:2
ds_read2st64_b64 v[9:12], v33 offset0:2 offset1:3
ds_read2st64_b64 v[13:16], v33 offset0:3 offset1:4
ds_read2st64_b64 v[17:20], v33 offset0:4 offset1:5
ds_read2st64_b64 v[21:24], v33 offset0:5 offset1:6
ds_read2st64_b64 v[25:28], v33 offset0:6 offset1:7
ds_read2st64_b64 v[29:32], v33 offset0:7 offset1:8
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[2:3]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v4
	v_add3_u32 v1, v6, v1, v5
	v_add3_u32 v1, v1, v7, v8
	v_add3_u32 v1, v10, v1, v9
	v_add3_u32 v1, v1, v11, v12
	v_add3_u32 v1, v14, v1, v13
	v_add3_u32 v1, v1, v15, v16
	v_add3_u32 v1, v18, v1, v17
	v_add3_u32 v1, v1, v19, v20
	v_add3_u32 v1, v22, v1, v21
	v_add3_u32 v1, v1, v23, v24
	v_add3_u32 v1, v26, v1, v25
	s_memtime s[4:5]
	v_add3_u32 v1, v1, v27, v28
	v_add3_u32 v1, v30, v1, v29
	v_add3_u32 v1, v1, v31, v32
	s_mov_b32 s6, 0xb4b4b4a0
	v_and_b32_e32 v2, 63, v0
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB6_4
; %bb.3:
	s_sub_u32 s2, s2, s0
	s_subb_u32 s3, s3, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s4, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_subb_u32 s1, s5, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB6_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb1ELi8EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 34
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
	.section	.text._Z5probeILb1ELi8EEvPmPj,#alloc,#execinstr
.Lfunc_end6:
	.size	_Z5probeILb1ELi8EEvPmPj, .Lfunc_end6-_Z5probeILb1ELi8EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 536
; NumSgprs: 14
; NumVgprs: 34
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 8
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 34
; Occupancy: 7
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELi8EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELi8EEvPmPj ; -- Begin function _Z5probeILb0ELi8EEvPmPj
	.globl	_Z5probeILb0ELi8EEvPmPj
	.p2align	8
	.type	_Z5probeILb0ELi8EEvPmPj,@function
_Z5probeILb0ELi8EEvPmPj:                ; @_Z5probeILb0ELi8EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB7_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB7_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v2, 1
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB7_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB7_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb0ELi8EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 5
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
	.section	.text._Z5probeILb0ELi8EEvPmPj,#alloc,#execinstr
.Lfunc_end7:
	.size	_Z5probeILb0ELi8EEvPmPj, .Lfunc_end7-_Z5probeILb0ELi8EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 328
; NumSgprs: 14
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 5
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb1ELi16EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi16EEvPmPj ; -- Begin function _Z5probeILb1ELi16EEvPmPj
	.globl	_Z5probeILb1ELi16EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi16EEvPmPj,@function
_Z5probeILb1ELi16EEvPmPj:               ; @_Z5probeILb1ELi16EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB8_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB8_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v65, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_read2st64_b64 v[1:4], v65 offset0:0 offset1:1
ds_read2st64_b64 v[5:8], v65 offset0:1 offset1:2
ds_read2st64_b64 v[9:12], v65 offset0:2 offset1:3
ds_read2st64_b64 v[13:16], v65 offset0:3 offset1:4
ds_read2st64_b64 v[17:20], v65 offset0:4 offset1:5
ds_read2st64_b64 v[21:24], v65 offset0:5 offset1:6
ds_read2st64_b64 v[25:28], v65 offset0:6 offset1:7
ds_read2st64_b64 v[29:32], v65 offset0:7 offset1:8
ds_read2st64_b64 v[33:36], v65 offset0:8 offset1:9
ds_read2st64_b64 v[37:40], v65 offset0:9 offset1:10
ds_read2st64_b64 v[41:44], v65 offset0:10 offset1:11
ds_read2st64_b64 v[45:48], v65 offset0:11 offset1:12
ds_read2st64_b64 v[49:52], v65 offset0:12 offset1:13
ds_read2st64_b64 v[53:56], v65 offset0:13 offset1:14
ds_read2st64_b64 v[57:60], v65 offset0:14 offset1:15
ds_read2st64_b64 v[61:64], v65 offset0:15 offset1:16
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[2:3]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v4
	v_add3_u32 v1, v6, v1, v5
	v_add3_u32 v1, v1, v7, v8
	v_add3_u32 v1, v10, v1, v9
	v_add3_u32 v1, v1, v11, v12
	v_add3_u32 v1, v14, v1, v13
	v_add3_u32 v1, v1, v15, v16
	v_add3_u32 v1, v18, v1, v17
	v_add3_u32 v1, v1, v19, v20
	v_add3_u32 v1, v22, v1, v21
	v_add3_u32 v1, v1, v23, v24
	v_add3_u32 v1, v26, v1, v25
	v_add3_u32 v1, v1, v27, v28
	v_add3_u32 v1, v30, v1, v29
	v_add3_u32 v1, v1, v31, v32
	v_add3_u32 v1, v34, v1, v33
	v_add3_u32 v1, v1, v35, v36
	v_add3_u32 v1, v38, v1, v37
	v_add3_u32 v1, v1, v39, v40
	v_add3_u32 v1, v42, v1, v41
	v_add3_u32 v1, v1, v43, v44
	v_add3_u32 v1, v46, v1, v45
	v_add3_u32 v1, v1, v47, v48
	v_add3_u32 v1, v50, v1, v49
	v_add3_u32 v1, v1, v51, v52
	v_add3_u32 v1, v54, v1, v53
	v_add3_u32 v1, v1, v55, v56
	v_add3_u32 v1, v58, v1, v57
	s_memtime s[4:5]
	v_add3_u32 v1, v1, v59, v60
	v_add3_u32 v1, v62, v1, v61
	v_add3_u32 v1, v1, v63, v64
	s_mov_b32 s6, 0x69696940
	v_and_b32_e32 v2, 63, v0
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB8_4
; %bb.3:
	s_sub_u32 s2, s2, s0
	s_subb_u32 s3, s3, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s4, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_subb_u32 s1, s5, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB8_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb1ELi16EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 66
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
	.section	.text._Z5probeILb1ELi16EEvPmPj,#alloc,#execinstr
.Lfunc_end8:
	.size	_Z5probeILb1ELi16EEvPmPj, .Lfunc_end8-_Z5probeILb1ELi16EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 728
; NumSgprs: 14
; NumVgprs: 66
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 16
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 66
; Occupancy: 3
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z5probeILb0ELi16EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb0ELi16EEvPmPj ; -- Begin function _Z5probeILb0ELi16EEvPmPj
	.globl	_Z5probeILb0ELi16EEvPmPj
	.p2align	8
	.type	_Z5probeILb0ELi16EEvPmPj,@function
_Z5probeILb0ELi16EEvPmPj:               ; @_Z5probeILb0ELi16EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB9_1:                                ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB9_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 3, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 56, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v2, 0x380, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v2, 1
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB9_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	s_sub_u32 s0, s2, s0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_subb_u32 s1, s3, s1
	global_store_dwordx2 v3, v[0:1], s[8:9]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB9_4:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z5probeILb0ELi16EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 5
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
	.section	.text._Z5probeILb0ELi16EEvPmPj,#alloc,#execinstr
.Lfunc_end9:
	.size	_Z5probeILb0ELi16EEvPmPj, .Lfunc_end9-_Z5probeILb0ELi16EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 328
; NumSgprs: 14
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 5
; Occupancy: 8
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9raw_probeILb1EEvPmPj,#alloc,#execinstr
	.protected	_Z9raw_probeILb1EEvPmPj ; -- Begin function _Z9raw_probeILb1EEvPmPj
	.globl	_Z9raw_probeILb1EEvPmPj
	.p2align	8
	.type	_Z9raw_probeILb1EEvPmPj,@function
_Z9raw_probeILb1EEvPmPj:                ; @_Z9raw_probeILb1EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB10_1:                               ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB10_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 4, v0
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	v_lshlrev_b32_e32 v1, 3, v0
	v_and_b32_e32 v2, 0x380, v2
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_or_b32 v5, v1, 56, v2
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_mov_b32_e32 v2, s0
	v_cndmask_b32_e32 v1, 0, v5, vcc
	v_cndmask_b32_e32 v2, 0, v2, vcc
	flat_store_dword v[1:2], v0
	s_waitcnt vmcnt(0)
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_movk_i32 s0, 0x100
	v_mov_b32_e32 v6, v5
.LBB10_3:                               ; =>This Inner Loop Header: Depth=1
	;;#ASMSTART
	; CMOP_NATIVE_DS_RAW_READ_BEGIN
ds_read2st64_b64 v[1:4], v6 offset0:0 offset1:1
s_waitcnt lgkmcnt(0)
; CMOP_NATIVE_DS_RAW_READ_END

	;;#ASMEND
	v_lshlrev_b32_e32 v3, 4, v1
	v_lshlrev_b32_e32 v2, 3, v1
	v_and_b32_e32 v3, 0xffffff80, v3
	s_add_i32 s0, s0, -1
	s_cmp_eq_u32 s0, 0
	v_and_or_b32 v6, v2, 56, v3
	s_cbranch_scc0 .LBB10_3
; %bb.4:
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[4:5]
	v_cmp_eq_u32_e32 vcc, v1, v0
	v_cmp_eq_u32_e64 s[0:1], v6, v5
	s_and_b64 s[0:1], vcc, s[0:1]
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v0
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB10_6
; %bb.5:
	s_waitcnt lgkmcnt(0)
	s_sub_u32 s0, s4, s2
	s_subb_u32 s1, s5, s3
	v_mov_b32_e32 v2, 0
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB10_6:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z9raw_probeILb1EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 7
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
	.section	.text._Z9raw_probeILb1EEvPmPj,#alloc,#execinstr
.Lfunc_end10:
	.size	_Z9raw_probeILb1EEvPmPj, .Lfunc_end10-_Z9raw_probeILb1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 384
; NumSgprs: 14
; NumVgprs: 7
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 7
; Occupancy: 1
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.section	.text._Z9raw_probeILb0EEvPmPj,#alloc,#execinstr
	.protected	_Z9raw_probeILb0EEvPmPj ; -- Begin function _Z9raw_probeILb0EEvPmPj
	.globl	_Z9raw_probeILb0EEvPmPj
	.p2align	8
	.type	_Z9raw_probeILb0EEvPmPj,@function
_Z9raw_probeILb0EEvPmPj:                ; @_Z9raw_probeILb0EEvPmPj
; %bb.0:
	s_load_dword s0, s[4:5], 0x4
	s_load_dwordx4 s[8:11], s[6:7], 0x0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s5, 0x3fff
	s_waitcnt lgkmcnt(0)
	s_and_b32 s4, s0, 0xffff
	v_mov_b32_e32 v2, v0
.LBB11_1:                               ; =>This Inner Loop Header: Depth=1
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshlrev_b32_e32 v3, 2, v2
	v_add_u32_e32 v2, s4, v2
	s_lshl_b32 s6, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cmp_lt_u32_e64 s[0:1], s5, v2
	v_mov_b32_e32 v4, s6
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_or_b64 s[2:3], s[0:1], s[2:3]
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB11_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v2, 4, v0
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	v_lshlrev_b32_e32 v1, 3, v0
	v_and_b32_e32 v2, 0x380, v2
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_or_b32 v1, v1, 56, v2
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v3, s0
	v_cndmask_b32_e32 v2, 0, v1, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_store_dword v[2:3], v0
	s_waitcnt vmcnt(0)
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_movk_i32 s0, 0x100
	v_mov_b32_e32 v2, v1
	v_mov_b32_e32 v4, v0
.LBB11_3:                               ; =>This Inner Loop Header: Depth=1
	;;#ASMSTART
	; CMOP_NATIVE_CTRL_XOR_BEGIN
v_xor_b32 v5,v4,v2
v_xor_b32 v3,v5,v2
s_waitcnt lgkmcnt(0)
; CMOP_NATIVE_CTRL_XOR_END

	;;#ASMEND
	v_lshlrev_b32_e32 v4, 4, v3
	v_lshlrev_b32_e32 v2, 3, v3
	v_and_b32_e32 v4, 0xffffff80, v4
	s_add_i32 s0, s0, -1
	v_and_or_b32 v2, v2, 56, v4
	s_cmp_eq_u32 s0, 0
	v_mov_b32_e32 v4, v3
	s_cbranch_scc0 .LBB11_3
; %bb.4:
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[4:5]
	v_cmp_eq_u32_e32 vcc, v3, v0
	v_cmp_eq_u32_e64 s[0:1], v2, v1
	s_and_b64 s[0:1], vcc, s[0:1]
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v0
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB11_6
; %bb.5:
	s_waitcnt lgkmcnt(0)
	s_sub_u32 s0, s4, s2
	s_subb_u32 s1, s5, s3
	v_mov_b32_e32 v2, 0
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[8:9]
.LBB11_6:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6
	.amdhsa_kernel _Z9raw_probeILb0EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
		.amdhsa_private_segment_fixed_size 0
		.amdhsa_kernarg_size 16
		.amdhsa_user_sgpr_count 8
		.amdhsa_user_sgpr_private_segment_buffer 1
		.amdhsa_user_sgpr_dispatch_ptr 1
		.amdhsa_user_sgpr_queue_ptr 0
		.amdhsa_user_sgpr_kernarg_segment_ptr 1
		.amdhsa_user_sgpr_dispatch_id 0
		.amdhsa_user_sgpr_flat_scratch_init 0
		.amdhsa_user_sgpr_private_segment_size 0
		.amdhsa_system_sgpr_private_segment_wavefront_offset 0
		.amdhsa_system_sgpr_workgroup_id_x 1
		.amdhsa_system_sgpr_workgroup_id_y 0
		.amdhsa_system_sgpr_workgroup_id_z 0
		.amdhsa_system_sgpr_workgroup_info 0
		.amdhsa_system_vgpr_workitem_id 0
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z9raw_probeILb0EEvPmPj,#alloc,#execinstr
.Lfunc_end11:
	.size	_Z9raw_probeILb0EEvPmPj, .Lfunc_end11-_Z9raw_probeILb0EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 400
; NumSgprs: 14
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 6
; Occupancy: 1
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 8
; COMPUTE_PGM_RSRC2:TRAP_HANDLER: 0
; COMPUTE_PGM_RSRC2:TGID_X_EN: 1
; COMPUTE_PGM_RSRC2:TGID_Y_EN: 0
; COMPUTE_PGM_RSRC2:TGID_Z_EN: 0
; COMPUTE_PGM_RSRC2:TIDIG_COMP_CNT: 0
	.ident	"clang version 15.0.0"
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi1EEvPmPj.kd
    .vgpr_count:     7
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi1EEvPmPj.kd
    .vgpr_count:     5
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi2EEvPmPj.kd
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi2EEvPmPj.kd
    .vgpr_count:     5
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi4EEvPmPj.kd
    .vgpr_count:     18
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi4EEvPmPj.kd
    .vgpr_count:     5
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi8EEvPmPj.kd
    .vgpr_count:     34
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi8EEvPmPj.kd
    .vgpr_count:     5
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi16EEvPmPj.kd
    .vgpr_count:     66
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi16EEvPmPj.kd
    .vgpr_count:     5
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9raw_probeILb1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z9raw_probeILb1EEvPmPj.kd
    .vgpr_count:     7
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 16
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 64
    .name:           _Z9raw_probeILb0EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z9raw_probeILb0EEvPmPj.kd
    .vgpr_count:     6
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 1
...

	.end_amdgpu_metadata
