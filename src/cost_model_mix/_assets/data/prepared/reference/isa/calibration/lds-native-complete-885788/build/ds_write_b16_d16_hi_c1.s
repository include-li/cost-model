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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	v_mov_b32_e32 v2, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b16_d16_hi v1, v2 offset:0
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v1
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v2, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v2, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_movk_i32 s6, 0x1234
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v1, s6 src0_sel:WORD_0 src1_sel:DWORD
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB0_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
	.section	.text._Z5probeILb1ELi1EEvPmPj,#alloc,#execinstr
.Lfunc_end0:
	.size	_Z5probeILb1ELi1EEvPmPj, .Lfunc_end0-_Z5probeILb1ELi1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 424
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
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v1, v1, v2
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
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v1
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v2, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v2, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s6, 0xa5a5
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v1, s6 src0_sel:WORD_0 src1_sel:DWORD
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB1_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
; codeLenInByte = 408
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
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	v_mov_b32_e32 v1, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b16_d16_hi v4, v1 offset:0
ds_write_b16_d16_hi v4, v1 offset:64
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_movk_i32 s12, 0x1234
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s12 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v1, s12 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB2_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 7
		.amdhsa_next_free_sgpr 14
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
; codeLenInByte = 480
; NumSgprs: 16
; NumVgprs: 7
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 7
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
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
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s12 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v1, s12 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB3_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 7
		.amdhsa_next_free_sgpr 14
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
; codeLenInByte = 456
; NumSgprs: 16
; NumVgprs: 7
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 16
; NumVGPRsForWavesPerEU: 7
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	v_mov_b32_e32 v1, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b16_d16_hi v4, v1 offset:0
ds_write_b16_d16_hi v4, v1 offset:64
ds_write_b16_d16_hi v4, v1 offset:128
ds_write_b16_d16_hi v4, v1 offset:192
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_movk_i32 s16, 0x1234
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[14:15], v8, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[16:17], v1, s16 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB4_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 9
		.amdhsa_next_free_sgpr 18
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
; codeLenInByte = 600
; NumSgprs: 20
; NumVgprs: 9
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 9
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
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
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s16, 0xa5a5
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[14:15], v8, s16 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[16:17], v1, s16 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB5_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 9
		.amdhsa_next_free_sgpr 18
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
; codeLenInByte = 560
; NumSgprs: 20
; NumVgprs: 9
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 9
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	v_mov_b32_e32 v1, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b16_d16_hi v4, v1 offset:0
ds_write_b16_d16_hi v4, v1 offset:64
ds_write_b16_d16_hi v4, v1 offset:128
ds_write_b16_d16_hi v4, v1 offset:192
ds_write_b16_d16_hi v4, v1 offset:256
ds_write_b16_d16_hi v4, v1 offset:320
ds_write_b16_d16_hi v4, v1 offset:384
ds_write_b16_d16_hi v4, v1 offset:448
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x100, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x140, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x180, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v12, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x1c0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_movk_i32 s24, 0x1234
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[14:15], v8, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[16:17], v9, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[18:19], v10, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[20:21], v11, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[22:23], v12, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[24:25], v1, s24 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB6_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 13
		.amdhsa_next_free_sgpr 26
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
; codeLenInByte = 840
; NumSgprs: 28
; NumVgprs: 13
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 3
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 28
; NumVGPRsForWavesPerEU: 13
; Occupancy: 10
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
	v_and_b32_e32 v3, 63, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v1, 0x780, v1
	v_lshlrev_b32_e32 v2, 2, v3
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v1, v2, s0, v1
	v_and_b32_e32 v2, 0x80, v2
	v_add_u32_e32 v4, v1, v2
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
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v1, -4, v4
	s_lshl_b32 s6, s6, 16
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v5, s6
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x100, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x140, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x180, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v12, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x1c0, v4
	v_and_b32_e32 v1, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s24, 0xa5a5
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[6:7], v6, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[14:15], v8, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[16:17], v9, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[18:19], v10, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[20:21], v11, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[22:23], v12, s24 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[24:25], v1, s24 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v1, 0, 1, s[6:7]
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB7_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 13
		.amdhsa_next_free_sgpr 26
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
; codeLenInByte = 768
; NumSgprs: 28
; NumVgprs: 13
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 3
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 28
; NumVGPRsForWavesPerEU: 13
; Occupancy: 10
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
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v2, 0x780, v2
	v_lshlrev_b32_e32 v3, 2, v1
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v2, v3, s0, v2
	v_and_b32_e32 v3, 0x80, v3
	v_add_u32_e32 v2, v2, v3
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	v_mov_b32_e32 v3, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b16_d16_hi v2, v3 offset:0
ds_write_b16_d16_hi v2, v3 offset:64
ds_write_b16_d16_hi v2, v3 offset:128
ds_write_b16_d16_hi v2, v3 offset:192
ds_write_b16_d16_hi v2, v3 offset:256
ds_write_b16_d16_hi v2, v3 offset:320
ds_write_b16_d16_hi v2, v3 offset:384
ds_write_b16_d16_hi v2, v3 offset:448
ds_write_b16_d16_hi v2, v3 offset:512
ds_write_b16_d16_hi v2, v3 offset:576
ds_write_b16_d16_hi v2, v3 offset:640
ds_write_b16_d16_hi v2, v3 offset:704
ds_write_b16_d16_hi v2, v3 offset:768
ds_write_b16_d16_hi v2, v3 offset:832
ds_write_b16_d16_hi v2, v3 offset:896
ds_write_b16_d16_hi v2, v3 offset:960
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v3, -4, v2
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_cmp_ne_u32_e32 vcc, -1, v3
	s_lshl_b32 s6, s6, 16
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_mov_b32_e32 v3, s6
	v_cndmask_b32_e32 v5, 0, v3, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 64, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v7, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x80, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v8, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0xc0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v9, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x100, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v10, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x140, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v11, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x180, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v12, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x1c0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v13, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x200, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v14, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x240, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v15, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x280, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v16, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x2c0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v17, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x300, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v18, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x340, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v19, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x380, v2
	v_and_b32_e32 v5, -4, v5
	v_add_u32_e32 v2, 0x3c0, v2
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_and_b32_e32 v2, -4, v2
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v5, v[5:6] glc
	s_waitcnt vmcnt(0)
	s_movk_i32 s33, 0x1234
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[14:15], v8, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[6:7], v4, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	v_cmp_eq_u32_sdwa s[16:17], v9, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[18:19], v10, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[20:21], v11, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[22:23], v12, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[24:25], v13, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[26:27], v14, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[28:29], v15, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[30:31], v16, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[34:35], v17, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[36:37], v18, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[38:39], v19, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[40:41], v5, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[42:43], v2, s33 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[40:41], s[42:43], s[40:41]
	s_and_b64 s[38:39], s[40:41], s[38:39]
	s_and_b64 s[36:37], s[38:39], s[36:37]
	s_and_b64 s[34:35], s[36:37], s[34:35]
	s_and_b64 s[30:31], s[34:35], s[30:31]
	s_and_b64 s[28:29], s[30:31], s[28:29]
	s_and_b64 s[26:27], s[28:29], s[26:27]
	s_and_b64 s[24:25], s[26:27], s[24:25]
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v2, 0, 1, s[6:7]
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB8_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 20
		.amdhsa_next_free_sgpr 44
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
; codeLenInByte = 1316
; NumSgprs: 46
; NumVgprs: 20
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 5
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 46
; NumVGPRsForWavesPerEU: 20
; Occupancy: 10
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
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v2, 0x780, v2
	v_lshlrev_b32_e32 v3, 2, v1
	s_movk_i32 s0, 0x7c
	v_and_or_b32 v2, v3, s0, v2
	v_and_b32_e32 v3, 0x80, v3
	v_add_u32_e32 v2, v2, v3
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
	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v3, -4, v2
	s_getreg_b32 s6, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_cmp_ne_u32_e32 vcc, -1, v3
	s_lshl_b32 s6, s6, 16
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_mov_b32_e32 v3, s6
	v_cndmask_b32_e32 v5, 0, v3, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 64, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v7, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x80, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v8, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0xc0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v9, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x100, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v10, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x140, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v11, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x180, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v12, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x1c0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v13, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x200, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v14, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x240, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v15, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x280, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v16, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x2c0, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v17, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x300, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v18, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x340, v2
	v_and_b32_e32 v5, -4, v5
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	flat_load_dword v19, v[5:6] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v5, 0x380, v2
	v_and_b32_e32 v5, -4, v5
	v_add_u32_e32 v2, 0x3c0, v2
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_and_b32_e32 v2, -4, v2
	v_cndmask_b32_e32 v5, 0, v5, vcc
	v_cndmask_b32_e32 v6, 0, v3, vcc
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v5, v[5:6] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s33, 0xa5a5
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_sdwa s[14:15], v8, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[12:13], v7, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[6:7], v4, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	v_cmp_eq_u32_sdwa s[16:17], v9, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[18:19], v10, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[20:21], v11, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[22:23], v12, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[24:25], v13, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[26:27], v14, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[28:29], v15, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[30:31], v16, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[34:35], v17, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[36:37], v18, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[38:39], v19, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[40:41], v5, s33 src0_sel:WORD_0 src1_sel:DWORD
	v_cmp_eq_u32_sdwa s[42:43], v2, s33 src0_sel:WORD_0 src1_sel:DWORD
	s_and_b64 s[40:41], s[42:43], s[40:41]
	s_and_b64 s[38:39], s[40:41], s[38:39]
	s_and_b64 s[36:37], s[38:39], s[36:37]
	s_and_b64 s[34:35], s[36:37], s[34:35]
	s_and_b64 s[30:31], s[34:35], s[30:31]
	s_and_b64 s[28:29], s[30:31], s[28:29]
	s_and_b64 s[26:27], s[28:29], s[26:27]
	s_and_b64 s[24:25], s[26:27], s[24:25]
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[6:7], s[12:13], s[6:7]
	v_cndmask_b32_e64 v2, 0, 1, s[6:7]
	global_store_dword v3, v2, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB9_4
; %bb.3:
	s_sub_u32 s4, s4, s0
	s_subb_u32 s5, s5, s1
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0xf0, v2
	v_mov_b64_e32 v[0:1], s[4:5]
	s_sub_u32 s0, s2, s0
	global_store_dwordx2 v3, v[0:1], s[8:9]
	s_subb_u32 s1, s3, s1
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0xf8, v0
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
		.amdhsa_next_free_vgpr 20
		.amdhsa_next_free_sgpr 44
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
; codeLenInByte = 1180
; NumSgprs: 46
; NumVgprs: 20
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 5
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 46
; NumVGPRsForWavesPerEU: 20
; Occupancy: 10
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb1ELi1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     14
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi1EEvPmPj.kd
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
    .max_flat_workgroup_size: 1024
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb1ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi2EEvPmPj.kd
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb0ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     16
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi2EEvPmPj.kd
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb1ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi4EEvPmPj.kd
    .vgpr_count:     9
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb0ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi4EEvPmPj.kd
    .vgpr_count:     9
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb1ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     28
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi8EEvPmPj.kd
    .vgpr_count:     13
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb0ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     28
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi8EEvPmPj.kd
    .vgpr_count:     13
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb1ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     46
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi16EEvPmPj.kd
    .vgpr_count:     20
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
    .max_flat_workgroup_size: 1024
    .name:           _Z5probeILb0ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     46
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi16EEvPmPj.kd
    .vgpr_count:     20
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 1
...

	.end_amdgpu_metadata
