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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v5, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	v_mov_b32_e32 v1, 0x12345a5a
	v_mov_b32_e32 v2, v1
	v_mov_b32_e32 v3, v1
	v_mov_b32_e32 v4, v1
	s_mov_b32 s4, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b128 v5, v[1:4] offset:0
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[14:15]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[12:13]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v3, -4, v5
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s0
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v5, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s4, v5
	v_cmp_eq_u32_e64 s[0:1], s4, v6
	v_cmp_eq_u32_e64 s[2:3], s4, v7
	v_cmp_eq_u32_e64 s[4:5], s4, v1
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB0_4
; %bb.3:
	s_sub_u32 s0, s14, s6
	s_subb_u32 s1, s15, s7
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s12, s6
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s13, s7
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
		.amdhsa_next_free_vgpr 8
		.amdhsa_next_free_sgpr 16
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
; codeLenInByte = 544
; NumSgprs: 18
; NumVgprs: 8
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 18
; NumVGPRsForWavesPerEU: 8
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v1, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[14:15]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[12:13]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v3, -4, v1
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s0
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v5, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s4, 0xa5a5a5a5
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s4, v5
	v_cmp_eq_u32_e64 s[0:1], s4, v6
	v_cmp_eq_u32_e64 s[2:3], s4, v7
	v_cmp_eq_u32_e64 s[4:5], s4, v1
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v3, v1, s[10:11]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB1_4
; %bb.3:
	s_sub_u32 s0, s14, s6
	s_subb_u32 s1, s15, s7
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s12, s6
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s13, s7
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
		.amdhsa_next_free_vgpr 8
		.amdhsa_next_free_sgpr 16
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
; codeLenInByte = 516
; NumSgprs: 18
; NumVgprs: 8
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 18
; NumVGPRsForWavesPerEU: 8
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
	s_load_dwordx4 s[16:19], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v5, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[14:15]
	v_mov_b32_e32 v1, 0x12345a5a
	v_mov_b32_e32 v2, v1
	v_mov_b32_e32 v3, v1
	v_mov_b32_e32 v4, v1
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b128 v5, v[1:4] offset:0
ds_write_b128 v5, v[1:4] offset:64
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[22:23]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[20:21]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v3, -4, v5
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s0
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v3, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v5
	v_and_b32_e32 v5, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v1, 0, v5, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v4, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s12, v6
	v_cmp_eq_u32_e64 s[0:1], s12, v7
	v_cmp_eq_u32_e64 s[2:3], s12, v8
	v_cmp_eq_u32_e64 s[4:5], s12, v3
	v_cmp_eq_u32_e64 s[6:7], s12, v9
	v_cmp_eq_u32_e64 s[8:9], s12, v10
	v_cmp_eq_u32_e64 s[10:11], s12, v11
	v_cmp_eq_u32_e64 s[12:13], s12, v1
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v4, v1, s[18:19]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB2_4
; %bb.3:
	s_sub_u32 s0, s22, s14
	s_subb_u32 s1, s23, s15
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s20, s14
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s21, s15
	global_store_dwordx2 v3, v[0:1], s[16:17]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[16:17]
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
		.amdhsa_next_free_vgpr 12
		.amdhsa_next_free_sgpr 24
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
; codeLenInByte = 716
; NumSgprs: 26
; NumVgprs: 12
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 3
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 26
; NumVGPRsForWavesPerEU: 12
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
	s_load_dwordx4 s[16:19], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v3, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[14:15]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[22:23]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[20:21]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v4, -4, v3
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s0
	v_cndmask_b32_e32 v1, 0, v4, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v4, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v3
	v_and_b32_e32 v3, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s12, v6
	v_cmp_eq_u32_e64 s[0:1], s12, v7
	v_cmp_eq_u32_e64 s[2:3], s12, v8
	v_cmp_eq_u32_e64 s[4:5], s12, v4
	v_cmp_eq_u32_e64 s[6:7], s12, v9
	v_cmp_eq_u32_e64 s[8:9], s12, v10
	v_cmp_eq_u32_e64 s[10:11], s12, v11
	v_cmp_eq_u32_e64 s[12:13], s12, v1
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v1, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v3, v1, s[18:19]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB3_4
; %bb.3:
	s_sub_u32 s0, s22, s14
	s_subb_u32 s1, s23, s15
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s20, s14
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s21, s15
	global_store_dwordx2 v3, v[0:1], s[16:17]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[16:17]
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
		.amdhsa_next_free_vgpr 12
		.amdhsa_next_free_sgpr 24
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
; codeLenInByte = 680
; NumSgprs: 26
; NumVgprs: 12
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 3
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 26
; NumVGPRsForWavesPerEU: 12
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
	s_load_dwordx4 s[36:39], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v5, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[30:31]
	v_mov_b32_e32 v1, 0x12345a5a
	v_mov_b32_e32 v2, v1
	v_mov_b32_e32 v3, v1
	v_mov_b32_e32 v4, v1
	s_mov_b32 s28, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b128 v5, v[1:4] offset:0
ds_write_b128 v5, v[1:4] offset:64
ds_write_b128 v5, v[1:4] offset:128
ds_write_b128 v5, v[1:4] offset:192
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[40:41]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[34:35]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v3, -4, v5
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s0
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v3, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v5
	v_and_b32_e32 v9, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v9
	v_cndmask_b32_e32 v1, 0, v9, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v12, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v5
	v_and_b32_e32 v13, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v13
	v_cndmask_b32_e32 v1, 0, v13, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v14, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v15, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v16, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v13, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v5
	v_and_b32_e32 v5, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v1, 0, v5, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v17, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v18, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v19, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s28, v6
	v_cmp_eq_u32_e64 s[0:1], s28, v7
	v_cmp_eq_u32_e64 s[2:3], s28, v8
	v_cmp_eq_u32_e64 s[4:5], s28, v3
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e64 s[6:7], s28, v10
	v_cmp_eq_u32_e64 s[8:9], s28, v11
	v_cmp_eq_u32_e64 s[10:11], s28, v12
	v_cmp_eq_u32_e64 s[12:13], s28, v9
	v_cmp_eq_u32_e64 s[14:15], s28, v14
	v_cmp_eq_u32_e64 s[16:17], s28, v15
	v_cmp_eq_u32_e64 s[18:19], s28, v16
	v_cmp_eq_u32_e64 s[20:21], s28, v13
	v_cmp_eq_u32_e64 s[22:23], s28, v17
	v_cmp_eq_u32_e64 s[24:25], s28, v18
	v_cmp_eq_u32_e64 s[26:27], s28, v19
	v_cmp_eq_u32_e64 s[28:29], s28, v1
	s_and_b64 s[26:27], s[28:29], s[26:27]
	s_and_b64 s[24:25], s[26:27], s[24:25]
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	v_and_b32_e32 v1, 63, v0
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v2, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v1
	global_store_dword v3, v2, s[38:39]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB4_4
; %bb.3:
	s_sub_u32 s0, s40, s30
	s_subb_u32 s1, s41, s31
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s34, s30
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s35, s31
	global_store_dwordx2 v3, v[0:1], s[36:37]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[36:37]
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
		.amdhsa_next_free_vgpr 20
		.amdhsa_next_free_sgpr 42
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
; codeLenInByte = 1064
; NumSgprs: 44
; NumVgprs: 20
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 5
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 44
; NumVGPRsForWavesPerEU: 20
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
	s_load_dwordx4 s[36:39], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v3, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[30:31]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[40:41]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[34:35]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v4, -4, v3
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s0
	v_cndmask_b32_e32 v1, 0, v4, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v4
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v4, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v3
	v_and_b32_e32 v9, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v9
	v_cndmask_b32_e32 v1, 0, v9, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v12, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v3
	v_and_b32_e32 v13, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v13
	v_cndmask_b32_e32 v1, 0, v13, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v14, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v15, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v16, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v13, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v3
	v_and_b32_e32 v3, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v17, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v18, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v19, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v5, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s28, 0xa5a5a5a5
	v_cmp_eq_u32_e32 vcc, s28, v6
	v_lshlrev_b32_e32 v3, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s28, v7
	v_cmp_eq_u32_e64 s[2:3], s28, v8
	v_cmp_eq_u32_e64 s[4:5], s28, v4
	v_cmp_eq_u32_e64 s[6:7], s28, v10
	v_cmp_eq_u32_e64 s[8:9], s28, v11
	v_cmp_eq_u32_e64 s[10:11], s28, v12
	v_cmp_eq_u32_e64 s[12:13], s28, v9
	v_cmp_eq_u32_e64 s[14:15], s28, v14
	v_cmp_eq_u32_e64 s[16:17], s28, v15
	v_cmp_eq_u32_e64 s[18:19], s28, v16
	v_cmp_eq_u32_e64 s[20:21], s28, v13
	v_cmp_eq_u32_e64 s[22:23], s28, v17
	v_cmp_eq_u32_e64 s[24:25], s28, v18
	v_cmp_eq_u32_e64 s[26:27], s28, v19
	v_cmp_eq_u32_e64 s[28:29], s28, v1
	s_and_b64 s[26:27], s[28:29], s[26:27]
	s_and_b64 s[24:25], s[26:27], s[24:25]
	s_and_b64 s[22:23], s[24:25], s[22:23]
	s_and_b64 s[20:21], s[22:23], s[20:21]
	s_and_b64 s[18:19], s[20:21], s[18:19]
	s_and_b64 s[16:17], s[18:19], s[16:17]
	s_and_b64 s[14:15], s[16:17], s[14:15]
	s_and_b64 s[12:13], s[14:15], s[12:13]
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	v_and_b32_e32 v1, 63, v0
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v2, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v1
	global_store_dword v3, v2, s[38:39]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB5_4
; %bb.3:
	s_sub_u32 s0, s40, s30
	s_subb_u32 s1, s41, s31
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s34, s30
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s35, s31
	global_store_dwordx2 v3, v[0:1], s[36:37]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[36:37]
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
		.amdhsa_next_free_vgpr 20
		.amdhsa_next_free_sgpr 42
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
; codeLenInByte = 1016
; NumSgprs: 44
; NumVgprs: 20
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 5
; VGPRBlocks: 4
; NumSGPRsForWavesPerEU: 44
; NumVGPRsForWavesPerEU: 20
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
	s_load_dwordx4 s[64:67], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v5, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[62:63]
	v_mov_b32_e32 v1, 0x12345a5a
	v_mov_b32_e32 v2, v1
	v_mov_b32_e32 v3, v1
	v_mov_b32_e32 v4, v1
	s_mov_b32 s33, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b128 v5, v[1:4] offset:0
ds_write_b128 v5, v[1:4] offset:64
ds_write_b128 v5, v[1:4] offset:128
ds_write_b128 v5, v[1:4] offset:192
ds_write_b128 v5, v[1:4] offset:256
ds_write_b128 v5, v[1:4] offset:320
ds_write_b128 v5, v[1:4] offset:384
ds_write_b128 v5, v[1:4] offset:448
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[70:71]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[68:69]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v3, -4, v5
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s0
	v_cndmask_b32_e32 v1, 0, v3, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v6, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v7, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v8, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v3, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 64, v5
	v_and_b32_e32 v9, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v9
	v_cndmask_b32_e32 v1, 0, v9, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v10, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v11, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v12, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v9
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v9, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x80, v5
	v_and_b32_e32 v13, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v13
	v_cndmask_b32_e32 v1, 0, v13, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v14, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v15, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v16, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v13
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v13, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0xc0, v5
	v_and_b32_e32 v17, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v17
	v_cndmask_b32_e32 v1, 0, v17, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v18, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v17
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v19, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v17
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v20, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v17
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v17, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x100, v5
	v_and_b32_e32 v21, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v21
	v_cndmask_b32_e32 v1, 0, v21, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v22, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v21
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v23, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v21
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v24, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v21
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v21, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x140, v5
	v_and_b32_e32 v25, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v25
	v_cndmask_b32_e32 v1, 0, v25, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v26, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v25
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v27, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v25
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v28, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v25
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v25, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x180, v5
	v_and_b32_e32 v29, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v29
	v_cndmask_b32_e32 v1, 0, v29, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v30, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v29
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v31, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v29
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v32, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v29
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v29, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 0x1c0, v5
	v_and_b32_e32 v5, -4, v1
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v1, 0, v5, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v33, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v34, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v35, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v1, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_cndmask_b32_e32 v1, 0, v1, vcc
	v_cndmask_b32_e32 v2, 0, v4, vcc
	flat_load_dword v1, v[1:2] glc
	s_waitcnt vmcnt(0)
	v_cmp_eq_u32_e64 s[28:29], s33, v17
	v_cmp_eq_u32_e64 s[30:31], s33, v22
	v_cmp_eq_u32_e64 s[26:27], s33, v20
	v_cmp_eq_u32_e64 s[24:25], s33, v19
	v_cmp_eq_u32_e64 s[22:23], s33, v18
	v_cmp_eq_u32_e64 s[20:21], s33, v13
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[34:35], s33, v23
	v_cmp_eq_u32_e64 s[18:19], s33, v16
	v_cmp_eq_u32_e64 s[16:17], s33, v15
	v_cmp_eq_u32_e64 s[14:15], s33, v14
	v_cmp_eq_u32_e64 s[12:13], s33, v9
	v_cmp_eq_u32_e64 s[36:37], s33, v24
	v_cmp_eq_u32_e64 s[10:11], s33, v12
	v_cmp_eq_u32_e64 s[8:9], s33, v11
	v_cmp_eq_u32_e64 s[6:7], s33, v10
	v_cmp_eq_u32_e64 s[4:5], s33, v3
	v_cmp_eq_u32_e64 s[38:39], s33, v21
	v_cmp_eq_u32_e64 s[2:3], s33, v8
	v_cmp_eq_u32_e64 s[0:1], s33, v7
	v_cmp_eq_u32_e32 vcc, s33, v6
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e64 s[40:41], s33, v26
	v_cmp_eq_u32_e64 s[42:43], s33, v27
	v_cmp_eq_u32_e64 s[44:45], s33, v28
	v_cmp_eq_u32_e64 s[46:47], s33, v25
	v_cmp_eq_u32_e64 s[48:49], s33, v30
	v_cmp_eq_u32_e64 s[50:51], s33, v31
	v_cmp_eq_u32_e64 s[52:53], s33, v32
	v_cmp_eq_u32_e64 s[54:55], s33, v29
	v_cmp_eq_u32_e64 s[56:57], s33, v33
	v_cmp_eq_u32_e64 s[58:59], s33, v35
	v_cmp_eq_u32_e64 s[60:61], s33, v1
	s_and_b64 s[60:61], s[60:61], s[58:59]
	v_cmp_eq_u32_e64 s[58:59], s33, v34
	s_and_b64 s[58:59], s[60:61], s[58:59]
	s_and_b64 s[56:57], s[58:59], s[56:57]
	s_and_b64 s[54:55], s[56:57], s[54:55]
	s_and_b64 s[52:53], s[54:55], s[52:53]
	s_and_b64 s[50:51], s[52:53], s[50:51]
	s_and_b64 s[48:49], s[50:51], s[48:49]
	s_and_b64 s[46:47], s[48:49], s[46:47]
	s_and_b64 s[44:45], s[46:47], s[44:45]
	s_and_b64 s[42:43], s[44:45], s[42:43]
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
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	v_and_b32_e32 v1, 63, v0
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v2, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v1
	global_store_dword v3, v2, s[66:67]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB6_4
; %bb.3:
	s_sub_u32 s0, s70, s62
	s_subb_u32 s1, s71, s63
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s68, s62
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s69, s63
	global_store_dwordx2 v3, v[0:1], s[64:65]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[64:65]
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
		.amdhsa_next_free_vgpr 36
		.amdhsa_next_free_sgpr 72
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
; codeLenInByte = 1772
; NumSgprs: 74
; NumVgprs: 36
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 9
; VGPRBlocks: 8
; NumSGPRsForWavesPerEU: 74
; NumVGPRsForWavesPerEU: 36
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
	s_load_dwordx4 s[64:67], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v4, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[62:63]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[70:71]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[68:69]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_and_b32_e32 v5, -4, v4
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_mov_b32_e32 v1, s0
	v_cndmask_b32_e32 v2, 0, v5, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v6, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v7, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v8, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v5, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 64, v4
	v_and_b32_e32 v9, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v9
	v_cndmask_b32_e32 v2, 0, v9, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v10, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v9
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v11, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v9
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v12, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v9
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v9, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0x80, v4
	v_and_b32_e32 v13, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v13
	v_cndmask_b32_e32 v2, 0, v13, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v14, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v13
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v15, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v13
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v16, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v13
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v13, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0xc0, v4
	v_and_b32_e32 v17, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v17
	v_cndmask_b32_e32 v2, 0, v17, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v18, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v17
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v19, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v17
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v20, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v17
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v17, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0x100, v4
	v_and_b32_e32 v21, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v21
	v_cndmask_b32_e32 v2, 0, v21, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v22, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v21
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v23, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v21
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v24, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v21
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v21, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0x140, v4
	v_and_b32_e32 v25, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v25
	v_cndmask_b32_e32 v2, 0, v25, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v26, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v25
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v27, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v25
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v28, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v25
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v25, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0x180, v4
	v_and_b32_e32 v29, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v29
	v_cndmask_b32_e32 v2, 0, v29, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v30, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v29
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v31, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v29
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v32, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v29
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v29, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 0x1c0, v4
	v_and_b32_e32 v4, -4, v2
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v2, 0, v4, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v33, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 4, v4
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v34, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 8, v4
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v35, v[2:3] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v2, 12, v4
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v1, vcc
	flat_load_dword v1, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s33, 0xa5a5a5a5
	v_cmp_eq_u32_e64 s[30:31], s33, v22
	v_cmp_eq_u32_e64 s[28:29], s33, v17
	v_cmp_eq_u32_e64 s[26:27], s33, v20
	v_cmp_eq_u32_e64 s[24:25], s33, v19
	v_cmp_eq_u32_e64 s[22:23], s33, v18
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[34:35], s33, v23
	v_cmp_eq_u32_e64 s[20:21], s33, v13
	v_cmp_eq_u32_e64 s[18:19], s33, v16
	v_cmp_eq_u32_e64 s[16:17], s33, v15
	v_cmp_eq_u32_e64 s[14:15], s33, v14
	v_cmp_eq_u32_e64 s[36:37], s33, v24
	v_cmp_eq_u32_e64 s[12:13], s33, v9
	v_cmp_eq_u32_e64 s[10:11], s33, v12
	v_cmp_eq_u32_e64 s[8:9], s33, v11
	v_cmp_eq_u32_e64 s[6:7], s33, v10
	v_cmp_eq_u32_e64 s[38:39], s33, v21
	v_cmp_eq_u32_e64 s[4:5], s33, v5
	v_cmp_eq_u32_e64 s[2:3], s33, v8
	v_cmp_eq_u32_e64 s[0:1], s33, v7
	v_cmp_eq_u32_e32 vcc, s33, v6
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e64 s[40:41], s33, v26
	v_cmp_eq_u32_e64 s[42:43], s33, v27
	v_cmp_eq_u32_e64 s[44:45], s33, v28
	v_cmp_eq_u32_e64 s[46:47], s33, v25
	v_cmp_eq_u32_e64 s[48:49], s33, v30
	v_cmp_eq_u32_e64 s[50:51], s33, v31
	v_cmp_eq_u32_e64 s[52:53], s33, v32
	v_cmp_eq_u32_e64 s[54:55], s33, v29
	v_cmp_eq_u32_e64 s[56:57], s33, v33
	v_cmp_eq_u32_e64 s[58:59], s33, v35
	v_cmp_eq_u32_e64 s[60:61], s33, v1
	s_and_b64 s[60:61], s[60:61], s[58:59]
	v_cmp_eq_u32_e64 s[58:59], s33, v34
	s_and_b64 s[58:59], s[60:61], s[58:59]
	s_and_b64 s[56:57], s[58:59], s[56:57]
	s_and_b64 s[54:55], s[56:57], s[54:55]
	s_and_b64 s[52:53], s[54:55], s[52:53]
	s_and_b64 s[50:51], s[52:53], s[50:51]
	s_and_b64 s[48:49], s[50:51], s[48:49]
	s_and_b64 s[46:47], s[48:49], s[46:47]
	s_and_b64 s[44:45], s[46:47], s[44:45]
	s_and_b64 s[42:43], s[44:45], s[42:43]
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
	s_and_b64 s[10:11], s[12:13], s[10:11]
	s_and_b64 s[8:9], s[10:11], s[8:9]
	s_and_b64 s[6:7], s[8:9], s[6:7]
	s_and_b64 s[4:5], s[6:7], s[4:5]
	s_and_b64 s[2:3], s[4:5], s[2:3]
	s_and_b64 s[0:1], s[2:3], s[0:1]
	v_and_b32_e32 v1, 63, v0
	s_and_b64 s[0:1], s[0:1], vcc
	v_cndmask_b32_e64 v2, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v1
	global_store_dword v3, v2, s[66:67]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB7_4
; %bb.3:
	s_sub_u32 s0, s70, s62
	s_subb_u32 s1, s71, s63
	v_lshrrev_b32_e32 v0, 5, v0
	v_lshlrev_b32_e32 v2, 3, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	s_sub_u32 s0, s68, s62
	v_and_b32_e32 v3, 0x70, v2
	s_subb_u32 s1, s69, s63
	global_store_dwordx2 v3, v[0:1], s[64:65]
	v_or_b32_e32 v2, 8, v2
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[64:65]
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
		.amdhsa_next_free_vgpr 36
		.amdhsa_next_free_sgpr 72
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
; codeLenInByte = 1688
; NumSgprs: 74
; NumVgprs: 36
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 9
; VGPRBlocks: 8
; NumSGPRsForWavesPerEU: 74
; NumVGPRsForWavesPerEU: 36
; Occupancy: 7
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
	s_load_dwordx4 s[36:39], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v3, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[30:31]
	v_mov_b32_e32 v4, 0x12345a5a
	v_mov_b32_e32 v5, v4
	v_mov_b32_e32 v6, v4
	v_mov_b32_e32 v7, v4
	s_mov_b32 s33, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write_b128 v3, v[4:7] offset:0
ds_write_b128 v3, v[4:7] offset:64
ds_write_b128 v3, v[4:7] offset:128
ds_write_b128 v3, v[4:7] offset:192
ds_write_b128 v3, v[4:7] offset:256
ds_write_b128 v3, v[4:7] offset:320
ds_write_b128 v3, v[4:7] offset:384
ds_write_b128 v3, v[4:7] offset:448
ds_write_b128 v3, v[4:7] offset:512
ds_write_b128 v3, v[4:7] offset:576
ds_write_b128 v3, v[4:7] offset:640
ds_write_b128 v3, v[4:7] offset:704
ds_write_b128 v3, v[4:7] offset:768
ds_write_b128 v3, v[4:7] offset:832
ds_write_b128 v3, v[4:7] offset:896
ds_write_b128 v3, v[4:7] offset:960
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[0:1]
                                        ; implicit-def: $vgpr1
	s_waitcnt lgkmcnt(0)
	v_writelane_b32 v1, s0, 0
	v_writelane_b32 v1, s1, 1
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v6, -4, v3
	v_writelane_b32 v1, s0, 2
	v_writelane_b32 v1, s1, 3
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_mov_b32_e32 v2, s0
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 4
	v_writelane_b32 v1, s1, 5
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 6
	v_writelane_b32 v1, s1, 7
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 8
	v_writelane_b32 v1, s1, 9
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 64, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 10
	v_writelane_b32 v1, s1, 11
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 12
	v_writelane_b32 v1, s1, 13
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 14
	v_writelane_b32 v1, s1, 15
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 16
	v_writelane_b32 v1, s1, 17
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0x80, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 18
	v_writelane_b32 v1, s1, 19
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 20
	v_writelane_b32 v1, s1, 21
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 22
	v_writelane_b32 v1, s1, 23
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 24
	v_writelane_b32 v1, s1, 25
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0xc0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 26
	v_writelane_b32 v1, s1, 27
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 28
	v_writelane_b32 v1, s1, 29
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 30
	v_writelane_b32 v1, s1, 31
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 32
	v_writelane_b32 v1, s1, 33
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0x100, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 34
	v_writelane_b32 v1, s1, 35
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 36
	v_writelane_b32 v1, s1, 37
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 38
	v_writelane_b32 v1, s1, 39
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 40
	v_writelane_b32 v1, s1, 41
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[34:35], s33, v4
	v_add_u32_e32 v4, 0x140, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[40:41], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[42:43], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[44:45], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[46:47], s33, v4
	v_add_u32_e32 v4, 0x180, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[48:49], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[50:51], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[52:53], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[54:55], s33, v4
	v_add_u32_e32 v4, 0x1c0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[56:57], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[58:59], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[60:61], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[62:63], s33, v4
	v_add_u32_e32 v4, 0x200, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[64:65], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[66:67], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[68:69], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[70:71], s33, v4
	v_add_u32_e32 v4, 0x240, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[72:73], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[74:75], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[76:77], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[78:79], s33, v4
	v_add_u32_e32 v4, 0x280, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[80:81], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[82:83], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[84:85], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[86:87], s33, v4
	v_add_u32_e32 v4, 0x2c0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[88:89], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[90:91], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[92:93], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[94:95], s33, v4
	v_add_u32_e32 v4, 0x300, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[28:29], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[26:27], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[24:25], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[22:23], s33, v4
	v_add_u32_e32 v4, 0x340, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[20:21], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[18:19], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[16:17], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[14:15], s33, v4
	v_add_u32_e32 v4, 0x380, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v3, 0x3c0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[12:13], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[10:11], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[8:9], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_and_b32_e32 v5, -4, v3
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v3, 0, v5, vcc
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[6:7], s33, v4
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[4:5], s33, v3
	v_add_u32_e32 v3, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[2:3], s33, v3
	v_add_u32_e32 v3, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v3
	v_add_u32_e32 v3, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v2, v[3:4] glc
	s_waitcnt vmcnt(0)
	v_lshlrev_b32_e32 v4, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s33, v2
	s_and_b64 s[0:1], vcc, s[0:1]
	s_and_b64 s[0:1], s[0:1], s[2:3]
	s_and_b64 s[0:1], s[0:1], s[4:5]
	s_and_b64 s[0:1], s[0:1], s[6:7]
	s_and_b64 s[0:1], s[0:1], s[8:9]
	s_and_b64 s[0:1], s[0:1], s[10:11]
	s_and_b64 s[0:1], s[0:1], s[12:13]
	s_and_b64 s[0:1], s[0:1], s[14:15]
	s_and_b64 s[0:1], s[0:1], s[16:17]
	s_and_b64 s[0:1], s[0:1], s[18:19]
	s_and_b64 s[0:1], s[0:1], s[20:21]
	s_and_b64 s[0:1], s[0:1], s[22:23]
	s_and_b64 s[0:1], s[0:1], s[24:25]
	s_and_b64 s[0:1], s[0:1], s[26:27]
	s_and_b64 s[0:1], s[0:1], s[28:29]
	s_and_b64 s[0:1], s[0:1], s[94:95]
	s_and_b64 s[0:1], s[0:1], s[92:93]
	s_and_b64 s[0:1], s[0:1], s[90:91]
	s_and_b64 s[0:1], s[0:1], s[88:89]
	s_and_b64 s[0:1], s[0:1], s[86:87]
	s_and_b64 s[0:1], s[0:1], s[84:85]
	s_and_b64 s[0:1], s[0:1], s[82:83]
	s_and_b64 s[0:1], s[0:1], s[80:81]
	s_and_b64 s[0:1], s[0:1], s[78:79]
	s_and_b64 s[0:1], s[0:1], s[76:77]
	s_and_b64 s[0:1], s[0:1], s[74:75]
	s_and_b64 s[0:1], s[0:1], s[72:73]
	s_and_b64 s[0:1], s[0:1], s[70:71]
	s_and_b64 s[0:1], s[0:1], s[68:69]
	s_and_b64 s[0:1], s[0:1], s[66:67]
	s_and_b64 s[0:1], s[0:1], s[64:65]
	s_and_b64 s[0:1], s[0:1], s[62:63]
	s_and_b64 s[0:1], s[0:1], s[60:61]
	s_and_b64 s[0:1], s[0:1], s[58:59]
	s_and_b64 s[0:1], s[0:1], s[56:57]
	s_and_b64 s[0:1], s[0:1], s[54:55]
	s_and_b64 s[0:1], s[0:1], s[52:53]
	s_and_b64 s[0:1], s[0:1], s[50:51]
	s_and_b64 s[0:1], s[0:1], s[48:49]
	s_and_b64 s[0:1], s[0:1], s[46:47]
	s_and_b64 s[0:1], s[0:1], s[44:45]
	s_and_b64 s[0:1], s[0:1], s[42:43]
	s_and_b64 s[0:1], s[0:1], s[40:41]
	v_readlane_b32 s2, v1, 40
	s_and_b64 s[0:1], s[0:1], s[34:35]
	v_readlane_b32 s3, v1, 41
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 38
	v_readlane_b32 s3, v1, 39
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 36
	v_readlane_b32 s3, v1, 37
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 34
	v_readlane_b32 s3, v1, 35
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 32
	v_readlane_b32 s3, v1, 33
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 30
	v_readlane_b32 s3, v1, 31
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 28
	v_readlane_b32 s3, v1, 29
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 26
	v_readlane_b32 s3, v1, 27
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 24
	v_readlane_b32 s3, v1, 25
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 22
	v_readlane_b32 s3, v1, 23
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 20
	v_readlane_b32 s3, v1, 21
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 18
	v_readlane_b32 s3, v1, 19
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 16
	v_readlane_b32 s3, v1, 17
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 14
	v_readlane_b32 s3, v1, 15
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 12
	v_readlane_b32 s3, v1, 13
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 10
	v_readlane_b32 s3, v1, 11
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 8
	v_readlane_b32 s3, v1, 9
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 6
	v_readlane_b32 s3, v1, 7
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 4
	v_readlane_b32 s3, v1, 5
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_and_b32_e32 v2, 63, v0
	v_cndmask_b32_e64 v3, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v4, v3, s[38:39]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB8_4
; %bb.3:
	v_readlane_b32 s0, v1, 0
	v_readlane_b32 s1, v1, 1
	s_sub_u32 s0, s0, s30
	s_subb_u32 s1, s1, s31
	v_lshrrev_b32_e32 v0, 5, v0
	v_mov_b64_e32 v[2:3], s[0:1]
	v_readlane_b32 s0, v1, 2
	v_lshlrev_b32_e32 v0, 3, v0
	v_readlane_b32 s1, v1, 3
	s_sub_u32 s0, s0, s30
	v_and_b32_e32 v4, 0x70, v0
	s_subb_u32 s1, s1, s31
	global_store_dwordx2 v4, v[2:3], s[36:37]
	v_or_b32_e32 v2, 8, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[36:37]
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
		.amdhsa_next_free_vgpr 8
		.amdhsa_next_free_sgpr 96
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
; codeLenInByte = 3940
; NumSgprs: 98
; NumVgprs: 8
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 12
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 98
; NumVGPRsForWavesPerEU: 8
; Occupancy: 8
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
	s_load_dwordx4 s[36:39], s[6:7], 0x0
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
	v_lshlrev_b32_e32 v2, 4, v0
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v2, 16, v2
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v2
	v_lshlrev_b32_e32 v2, 6, v0
	v_and_b32_e32 v2, 0xf80, v2
	v_add_u32_e32 v3, v1, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[30:31]
	;;#ASMSTART
	;;#ASMEND
	s_memtime s[0:1]
                                        ; implicit-def: $vgpr1
	s_waitcnt lgkmcnt(0)
	v_writelane_b32 v1, s0, 0
	v_writelane_b32 v1, s1, 1
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[0:1]
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v6, -4, v3
	v_writelane_b32 v1, s0, 2
	v_writelane_b32 v1, s1, 3
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_mov_b32_e32 v2, s0
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s33, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 4
	v_writelane_b32 v1, s1, 5
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 6
	v_writelane_b32 v1, s1, 7
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 8
	v_writelane_b32 v1, s1, 9
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 64, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 10
	v_writelane_b32 v1, s1, 11
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 12
	v_writelane_b32 v1, s1, 13
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 14
	v_writelane_b32 v1, s1, 15
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 16
	v_writelane_b32 v1, s1, 17
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0x80, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 18
	v_writelane_b32 v1, s1, 19
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 20
	v_writelane_b32 v1, s1, 21
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 22
	v_writelane_b32 v1, s1, 23
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 24
	v_writelane_b32 v1, s1, 25
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0xc0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 26
	v_writelane_b32 v1, s1, 27
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 28
	v_writelane_b32 v1, s1, 29
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 30
	v_writelane_b32 v1, s1, 31
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 32
	v_writelane_b32 v1, s1, 33
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 0x100, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 34
	v_writelane_b32 v1, s1, 35
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 36
	v_writelane_b32 v1, s1, 37
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 38
	v_writelane_b32 v1, s1, 39
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_writelane_b32 v1, s0, 40
	v_writelane_b32 v1, s1, 41
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[34:35], s33, v4
	v_add_u32_e32 v4, 0x140, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[40:41], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[42:43], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[44:45], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[46:47], s33, v4
	v_add_u32_e32 v4, 0x180, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[48:49], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[50:51], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[52:53], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[54:55], s33, v4
	v_add_u32_e32 v4, 0x1c0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[56:57], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[58:59], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[60:61], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[62:63], s33, v4
	v_add_u32_e32 v4, 0x200, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[64:65], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[66:67], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[68:69], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[70:71], s33, v4
	v_add_u32_e32 v4, 0x240, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[72:73], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[74:75], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[76:77], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[78:79], s33, v4
	v_add_u32_e32 v4, 0x280, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[80:81], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[82:83], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[84:85], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[86:87], s33, v4
	v_add_u32_e32 v4, 0x2c0, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[88:89], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[90:91], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[92:93], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[94:95], s33, v4
	v_add_u32_e32 v4, 0x300, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[28:29], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[26:27], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[24:25], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[22:23], s33, v4
	v_add_u32_e32 v4, 0x340, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[20:21], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[18:19], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[16:17], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[14:15], s33, v4
	v_add_u32_e32 v4, 0x380, v3
	v_and_b32_e32 v6, -4, v4
	v_cmp_ne_u32_e32 vcc, -1, v6
	v_cndmask_b32_e32 v4, 0, v6, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_add_u32_e32 v3, 0x3c0, v3
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[12:13], s33, v4
	v_add_u32_e32 v4, 4, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[10:11], s33, v4
	v_add_u32_e32 v4, 8, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[8:9], s33, v4
	v_add_u32_e32 v4, 12, v6
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v2, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	v_and_b32_e32 v5, -4, v3
	v_cmp_ne_u32_e32 vcc, -1, v5
	v_cndmask_b32_e32 v3, 0, v5, vcc
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e64 s[6:7], s33, v4
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[4:5], s33, v3
	v_add_u32_e32 v3, 4, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[2:3], s33, v3
	v_add_u32_e32 v3, 8, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_eq_u32_e64 s[0:1], s33, v3
	v_add_u32_e32 v3, 12, v5
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v2, vcc
	flat_load_dword v2, v[3:4] glc
	s_waitcnt vmcnt(0)
	v_lshlrev_b32_e32 v4, 2, v0
	s_waitcnt lgkmcnt(0)
	v_cmp_eq_u32_e32 vcc, s33, v2
	s_and_b64 s[0:1], vcc, s[0:1]
	s_and_b64 s[0:1], s[0:1], s[2:3]
	s_and_b64 s[0:1], s[0:1], s[4:5]
	s_and_b64 s[0:1], s[0:1], s[6:7]
	s_and_b64 s[0:1], s[0:1], s[8:9]
	s_and_b64 s[0:1], s[0:1], s[10:11]
	s_and_b64 s[0:1], s[0:1], s[12:13]
	s_and_b64 s[0:1], s[0:1], s[14:15]
	s_and_b64 s[0:1], s[0:1], s[16:17]
	s_and_b64 s[0:1], s[0:1], s[18:19]
	s_and_b64 s[0:1], s[0:1], s[20:21]
	s_and_b64 s[0:1], s[0:1], s[22:23]
	s_and_b64 s[0:1], s[0:1], s[24:25]
	s_and_b64 s[0:1], s[0:1], s[26:27]
	s_and_b64 s[0:1], s[0:1], s[28:29]
	s_and_b64 s[0:1], s[0:1], s[94:95]
	s_and_b64 s[0:1], s[0:1], s[92:93]
	s_and_b64 s[0:1], s[0:1], s[90:91]
	s_and_b64 s[0:1], s[0:1], s[88:89]
	s_and_b64 s[0:1], s[0:1], s[86:87]
	s_and_b64 s[0:1], s[0:1], s[84:85]
	s_and_b64 s[0:1], s[0:1], s[82:83]
	s_and_b64 s[0:1], s[0:1], s[80:81]
	s_and_b64 s[0:1], s[0:1], s[78:79]
	s_and_b64 s[0:1], s[0:1], s[76:77]
	s_and_b64 s[0:1], s[0:1], s[74:75]
	s_and_b64 s[0:1], s[0:1], s[72:73]
	s_and_b64 s[0:1], s[0:1], s[70:71]
	s_and_b64 s[0:1], s[0:1], s[68:69]
	s_and_b64 s[0:1], s[0:1], s[66:67]
	s_and_b64 s[0:1], s[0:1], s[64:65]
	s_and_b64 s[0:1], s[0:1], s[62:63]
	s_and_b64 s[0:1], s[0:1], s[60:61]
	s_and_b64 s[0:1], s[0:1], s[58:59]
	s_and_b64 s[0:1], s[0:1], s[56:57]
	s_and_b64 s[0:1], s[0:1], s[54:55]
	s_and_b64 s[0:1], s[0:1], s[52:53]
	s_and_b64 s[0:1], s[0:1], s[50:51]
	s_and_b64 s[0:1], s[0:1], s[48:49]
	s_and_b64 s[0:1], s[0:1], s[46:47]
	s_and_b64 s[0:1], s[0:1], s[44:45]
	s_and_b64 s[0:1], s[0:1], s[42:43]
	s_and_b64 s[0:1], s[0:1], s[40:41]
	v_readlane_b32 s2, v1, 40
	s_and_b64 s[0:1], s[0:1], s[34:35]
	v_readlane_b32 s3, v1, 41
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 38
	v_readlane_b32 s3, v1, 39
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 36
	v_readlane_b32 s3, v1, 37
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 34
	v_readlane_b32 s3, v1, 35
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 32
	v_readlane_b32 s3, v1, 33
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 30
	v_readlane_b32 s3, v1, 31
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 28
	v_readlane_b32 s3, v1, 29
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 26
	v_readlane_b32 s3, v1, 27
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 24
	v_readlane_b32 s3, v1, 25
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 22
	v_readlane_b32 s3, v1, 23
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 20
	v_readlane_b32 s3, v1, 21
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 18
	v_readlane_b32 s3, v1, 19
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 16
	v_readlane_b32 s3, v1, 17
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 14
	v_readlane_b32 s3, v1, 15
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 12
	v_readlane_b32 s3, v1, 13
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 10
	v_readlane_b32 s3, v1, 11
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 8
	v_readlane_b32 s3, v1, 9
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 6
	v_readlane_b32 s3, v1, 7
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_readlane_b32 s2, v1, 4
	v_readlane_b32 s3, v1, 5
	s_and_b64 s[0:1], s[0:1], s[2:3]
	v_and_b32_e32 v2, 63, v0
	v_cndmask_b32_e64 v3, 0, 1, s[0:1]
	v_cmp_eq_u32_e32 vcc, 0, v2
	global_store_dword v4, v3, s[38:39]
	s_and_saveexec_b64 s[0:1], vcc
	s_cbranch_execz .LBB9_4
; %bb.3:
	v_readlane_b32 s0, v1, 0
	v_readlane_b32 s1, v1, 1
	s_sub_u32 s0, s0, s30
	s_subb_u32 s1, s1, s31
	v_lshrrev_b32_e32 v0, 5, v0
	v_mov_b64_e32 v[2:3], s[0:1]
	v_readlane_b32 s0, v1, 2
	v_lshlrev_b32_e32 v0, 3, v0
	v_readlane_b32 s1, v1, 3
	s_sub_u32 s0, s0, s30
	v_and_b32_e32 v4, 0x70, v0
	s_subb_u32 s1, s1, s31
	global_store_dwordx2 v4, v[2:3], s[36:37]
	v_or_b32_e32 v2, 8, v0
	v_mov_b64_e32 v[0:1], s[0:1]
	global_store_dwordx2 v2, v[0:1], s[36:37]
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
		.amdhsa_next_free_vgpr 7
		.amdhsa_next_free_sgpr 96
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
; codeLenInByte = 3796
; NumSgprs: 98
; NumVgprs: 7
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 12
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 98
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
    .sgpr_count:     18
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi1EEvPmPj.kd
    .vgpr_count:     8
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
    .sgpr_count:     18
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi1EEvPmPj.kd
    .vgpr_count:     8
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
    .sgpr_count:     26
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi2EEvPmPj.kd
    .vgpr_count:     12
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
    .sgpr_count:     26
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi2EEvPmPj.kd
    .vgpr_count:     12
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
    .sgpr_count:     44
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi4EEvPmPj.kd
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
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     44
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi4EEvPmPj.kd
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
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     74
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi8EEvPmPj.kd
    .vgpr_count:     36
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
    .sgpr_count:     74
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi8EEvPmPj.kd
    .vgpr_count:     36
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
    .sgpr_count:     98
    .sgpr_spill_count: 42
    .symbol:         _Z5probeILb1ELi16EEvPmPj.kd
    .vgpr_count:     8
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
    .sgpr_count:     98
    .sgpr_spill_count: 42
    .symbol:         _Z5probeILb0ELi16EEvPmPj.kd
    .vgpr_count:     7
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 1
...

	.end_amdgpu_metadata
