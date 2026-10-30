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
	v_and_b32_e32 v4, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v2, v4, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v2, 10, v2
	v_mul_lo_u16_e32 v3, 5, v2
	v_sub_u16_e32 v3, v4, v3
	v_mul_lo_u16_e32 v3, 12, v3
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v3, 0xfc, v3
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v3
	v_lshl_add_u32 v5, v2, 7, v1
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
ds_read_b96 v[1:3], v5 offset:0
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_add3_u32 v1, v1, v2, v3
	s_mov_b32 s6, 0xf0f0f0ef
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v4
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
	.section	.text._Z5probeILb1ELi1EEvPmPj,#alloc,#execinstr
.Lfunc_end0:
	.size	_Z5probeILb1ELi1EEvPmPj, .Lfunc_end0-_Z5probeILb1ELi1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 392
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
	v_and_b32_e32 v1, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v3, v1, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v3, 10, v3
	v_mul_lo_u16_e32 v4, 5, v3
	v_sub_u16_e32 v4, v1, v4
	v_mul_lo_u16_e32 v4, 12, v4
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v4, 0xfc, v4
	s_movk_i32 s0, 0x380
	v_and_or_b32 v2, v2, s0, v4
	v_lshl_add_u32 v2, v3, 7, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, 1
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
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v3, s[10:11]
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
; codeLenInByte = 356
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
	v_and_b32_e32 v7, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v2, v7, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v2, 10, v2
	v_mul_lo_u16_e32 v3, 5, v2
	v_sub_u16_e32 v3, v7, v3
	v_mul_lo_u16_e32 v3, 12, v3
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v3, 0xfc, v3
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v3
	v_lshl_add_u32 v8, v2, 7, v1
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
ds_read_b96 v[1:3], v8 offset:0
ds_read_b96 v[4:6], v8 offset:64
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[2:3]
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v5
	v_add3_u32 v1, v1, v4, v6
	s_mov_b32 s6, 0xe1e1e1de
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v7
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v1, s[10:11]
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
		.amdhsa_next_free_vgpr 9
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
; codeLenInByte = 412
; NumSgprs: 14
; NumVgprs: 9
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 2
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 9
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
	v_and_b32_e32 v1, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v3, v1, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v3, 10, v3
	v_mul_lo_u16_e32 v4, 5, v3
	v_sub_u16_e32 v4, v1, v4
	v_mul_lo_u16_e32 v4, 12, v4
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v4, 0xfc, v4
	s_movk_i32 s0, 0x380
	v_and_or_b32 v2, v2, s0, v4
	v_lshl_add_u32 v2, v3, 7, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, 1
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
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v3, s[10:11]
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
; codeLenInByte = 356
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
	v_and_b32_e32 v13, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v2, v13, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v2, 10, v2
	v_mul_lo_u16_e32 v3, 5, v2
	v_sub_u16_e32 v3, v13, v3
	v_mul_lo_u16_e32 v3, 12, v3
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v3, 0xfc, v3
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v3
	v_lshl_add_u32 v14, v2, 7, v1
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
ds_read_b96 v[1:3], v14 offset:0
ds_read_b96 v[4:6], v14 offset:64
ds_read_b96 v[7:9], v14 offset:128
ds_read_b96 v[10:12], v14 offset:192
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v5
	v_add3_u32 v1, v1, v4, v6
	s_memtime s[2:3]
	v_add3_u32 v1, v8, v1, v7
	v_add3_u32 v1, v1, v9, v11
	v_add3_u32 v1, v1, v10, v12
	s_mov_b32 s6, 0xc3c3c3bc
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v13
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v1, s[10:11]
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
		.amdhsa_next_free_vgpr 15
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
; codeLenInByte = 452
; NumSgprs: 14
; NumVgprs: 15
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 3
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 15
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
	v_and_b32_e32 v1, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v3, v1, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v3, 10, v3
	v_mul_lo_u16_e32 v4, 5, v3
	v_sub_u16_e32 v4, v1, v4
	v_mul_lo_u16_e32 v4, 12, v4
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v4, 0xfc, v4
	s_movk_i32 s0, 0x380
	v_and_or_b32 v2, v2, s0, v4
	v_lshl_add_u32 v2, v3, 7, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, 1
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
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v3, s[10:11]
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
; codeLenInByte = 356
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
	v_and_b32_e32 v25, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v2, v25, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v2, 10, v2
	v_mul_lo_u16_e32 v3, 5, v2
	v_sub_u16_e32 v3, v25, v3
	v_mul_lo_u16_e32 v3, 12, v3
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v3, 0xfc, v3
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v3
	v_lshl_add_u32 v26, v2, 7, v1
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
ds_read_b96 v[1:3], v26 offset:0
ds_read_b96 v[4:6], v26 offset:64
ds_read_b96 v[7:9], v26 offset:128
ds_read_b96 v[10:12], v26 offset:192
ds_read_b96 v[13:15], v26 offset:256
ds_read_b96 v[16:18], v26 offset:320
ds_read_b96 v[19:21], v26 offset:384
ds_read_b96 v[22:24], v26 offset:448
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[4:5]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v5
	v_add3_u32 v1, v1, v4, v6
	v_add3_u32 v1, v8, v1, v7
	v_add3_u32 v1, v1, v9, v11
	v_add3_u32 v1, v1, v10, v12
	v_add3_u32 v1, v14, v1, v13
	v_add3_u32 v1, v1, v15, v17
	v_add3_u32 v1, v1, v16, v18
	s_memtime s[2:3]
	v_add3_u32 v1, v20, v1, v19
	v_add3_u32 v1, v1, v21, v23
	v_add3_u32 v1, v1, v22, v24
	s_mov_b32 s6, 0x87878778
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v25
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v1, s[10:11]
	s_and_saveexec_b64 s[6:7], vcc
	s_cbranch_execz .LBB6_4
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
		.amdhsa_next_free_vgpr 27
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
; codeLenInByte = 532
; NumSgprs: 14
; NumVgprs: 27
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 6
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 27
; Occupancy: 8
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
	v_and_b32_e32 v1, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v3, v1, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v3, 10, v3
	v_mul_lo_u16_e32 v4, 5, v3
	v_sub_u16_e32 v4, v1, v4
	v_mul_lo_u16_e32 v4, 12, v4
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v4, 0xfc, v4
	s_movk_i32 s0, 0x380
	v_and_or_b32 v2, v2, s0, v4
	v_lshl_add_u32 v2, v3, 7, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, 1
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
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v3, s[10:11]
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
; codeLenInByte = 356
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
	v_and_b32_e32 v49, 63, v0
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v2, v49, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v2, 10, v2
	v_mul_lo_u16_e32 v3, 5, v2
	v_sub_u16_e32 v3, v49, v3
	v_mul_lo_u16_e32 v3, 12, v3
	v_lshlrev_b32_e32 v1, 1, v0
	v_and_b32_e32 v3, 0xfc, v3
	s_movk_i32 s0, 0x380
	v_and_or_b32 v1, v1, s0, v3
	v_lshl_add_u32 v50, v2, 7, v1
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
ds_read_b96 v[1:3], v50 offset:0
ds_read_b96 v[4:6], v50 offset:64
ds_read_b96 v[7:9], v50 offset:128
ds_read_b96 v[10:12], v50 offset:192
ds_read_b96 v[13:15], v50 offset:256
ds_read_b96 v[16:18], v50 offset:320
ds_read_b96 v[19:21], v50 offset:384
ds_read_b96 v[22:24], v50 offset:448
ds_read_b96 v[25:27], v50 offset:512
ds_read_b96 v[28:30], v50 offset:576
ds_read_b96 v[31:33], v50 offset:640
ds_read_b96 v[34:36], v50 offset:704
ds_read_b96 v[37:39], v50 offset:768
ds_read_b96 v[40:42], v50 offset:832
ds_read_b96 v[43:45], v50 offset:896
ds_read_b96 v[46:48], v50 offset:960
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[2:3]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_add_u32_e32 v1, v2, v1
	v_add3_u32 v1, v1, v3, v5
	v_add3_u32 v1, v1, v4, v6
	v_add3_u32 v1, v8, v1, v7
	v_add3_u32 v1, v1, v9, v11
	v_add3_u32 v1, v1, v10, v12
	v_add3_u32 v1, v14, v1, v13
	v_add3_u32 v1, v1, v15, v17
	v_add3_u32 v1, v1, v16, v18
	v_add3_u32 v1, v20, v1, v19
	v_add3_u32 v1, v1, v21, v23
	v_add3_u32 v1, v1, v22, v24
	v_add3_u32 v1, v26, v1, v25
	v_add3_u32 v1, v1, v27, v29
	v_add3_u32 v1, v1, v28, v30
	v_add3_u32 v1, v32, v1, v31
	v_add3_u32 v1, v1, v33, v35
	v_add3_u32 v1, v1, v34, v36
	v_add3_u32 v1, v38, v1, v37
	v_add3_u32 v1, v1, v39, v41
	v_add3_u32 v1, v1, v40, v42
	s_memtime s[4:5]
	v_add3_u32 v1, v44, v1, v43
	v_add3_u32 v1, v1, v45, v47
	v_add3_u32 v1, v1, v46, v48
	s_mov_b32 s6, 0xf0f0ef0
	v_cmp_eq_u32_e32 vcc, s6, v1
	v_cndmask_b32_e64 v1, 0, 1, vcc
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v49
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v1, s[10:11]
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
		.amdhsa_next_free_vgpr 51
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
; codeLenInByte = 692
; NumSgprs: 14
; NumVgprs: 51
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 1
; VGPRBlocks: 12
; NumSGPRsForWavesPerEU: 14
; NumVGPRsForWavesPerEU: 51
; Occupancy: 4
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
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v3, v1, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v3, 10, v3
	v_mul_lo_u16_e32 v4, 5, v3
	v_sub_u16_e32 v4, v1, v4
	v_mul_lo_u16_e32 v4, 12, v4
	v_lshlrev_b32_e32 v2, 1, v0
	v_and_b32_e32 v4, 0xfc, v4
	s_movk_i32 s0, 0x380
	v_and_or_b32 v2, v2, s0, v4
	v_lshl_add_u32 v2, v3, 7, v2
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	v_mov_b32_e32 v3, 1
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
	v_lshlrev_b32_e32 v2, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	s_barrier 
	s_waitcnt lgkmcnt(0)
	global_store_dword v2, v3, s[10:11]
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
; codeLenInByte = 356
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
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v1, v0, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v1, 10, v1
	v_mul_lo_u16_e32 v2, 5, v1
	v_sub_u16_e32 v2, v0, v2
	v_mul_lo_u16_e32 v2, 12, v2
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v2, 0xfc, v2
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshl_or_b32 v4, v1, 7, v2
	s_lshl_b32 s0, s0, 16
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v2, s0
	v_cndmask_b32_e32 v1, 0, v4, vcc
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
	s_mov_b32 s1, 0xcccccccd
	v_mov_b32_e32 v5, v4
.LBB10_3:                               ; =>This Inner Loop Header: Depth=1
	;;#ASMSTART
	; CMOP_NATIVE_DS_RAW_READ_BEGIN
ds_read_b96 v[1:3], v5
s_waitcnt lgkmcnt(0)
; CMOP_NATIVE_DS_RAW_READ_END

	;;#ASMEND
	v_mul_hi_u32 v2, v1, s1
	s_add_i32 s0, s0, -1
	s_cmp_eq_u32 s0, 0
	v_lshrrev_b32_e32 v2, 2, v2
	v_mul_lo_u32 v3, v2, 5
	v_sub_u32_e32 v3, v1, v3
	v_mul_lo_u32 v3, v3, 12
	v_lshl_or_b32 v5, v2, 7, v3
	s_cbranch_scc0 .LBB10_3
; %bb.4:
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[4:5]
	v_cmp_eq_u32_e32 vcc, v1, v0
	v_cmp_eq_u32_e64 s[0:1], v5, v4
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
	.section	.text._Z9raw_probeILb1EEvPmPj,#alloc,#execinstr
.Lfunc_end10:
	.size	_Z9raw_probeILb1EEvPmPj, .Lfunc_end10-_Z9raw_probeILb1EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 436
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
	s_movk_i32 s0, 0xcd
	v_mul_lo_u16_sdwa v1, v0, s0 dst_sel:DWORD dst_unused:UNUSED_PAD src0_sel:BYTE_0 src1_sel:DWORD
	v_lshrrev_b16_e32 v1, 10, v1
	v_mul_lo_u16_e32 v2, 5, v1
	v_sub_u16_e32 v2, v0, v2
	v_mul_lo_u16_e32 v2, 12, v2
	s_waitcnt lgkmcnt(0)
	; wave barrier
	s_waitcnt lgkmcnt(0)
	v_and_b32_e32 v2, 0xfc, v2
	s_getreg_b32 s0, hwreg(HW_REG_SH_MEM_BASES, 16, 16)
	v_lshl_or_b32 v1, v1, 7, v2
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
	s_mov_b32 s1, 0xcccccccd
	v_mov_b32_e32 v3, v1
	v_mov_b32_e32 v4, v0
.LBB11_3:                               ; =>This Inner Loop Header: Depth=1
	;;#ASMSTART
	; CMOP_NATIVE_CTRL_XOR_BEGIN
v_xor_b32 v5,v4,v3
v_xor_b32 v2,v5,v3
s_waitcnt lgkmcnt(0)
; CMOP_NATIVE_CTRL_XOR_END

	;;#ASMEND
	v_mul_hi_u32 v3, v2, s1
	s_add_i32 s0, s0, -1
	s_cmp_eq_u32 s0, 0
	v_lshrrev_b32_e32 v3, 2, v3
	v_mul_lo_u32 v4, v3, 5
	v_sub_u32_e32 v4, v2, v4
	v_mul_lo_u32 v4, v4, 12
	v_lshl_or_b32 v3, v3, 7, v4
	v_mov_b32_e32 v4, v2
	s_cbranch_scc0 .LBB11_3
; %bb.4:
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[4:5]
	v_cmp_eq_u32_e32 vcc, v2, v0
	v_cmp_eq_u32_e64 s[0:1], v3, v1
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
; codeLenInByte = 452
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
    .vgpr_count:     6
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
    .vgpr_count:     15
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
    .vgpr_count:     27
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
    .vgpr_count:     51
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
    .vgpr_count:     6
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
