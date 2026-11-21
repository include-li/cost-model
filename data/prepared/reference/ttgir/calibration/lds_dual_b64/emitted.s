	.text
	.amdgcn_target "amdgcn-amd-amdhsa--gfx936:sramecc+"
	.section	.text._Z5probeILb1ELi1EEvPmPj,#alloc,#execinstr
	.protected	_Z5probeILb1ELi1EEvPmPj ; -- Begin function _Z5probeILb1ELi1EEvPmPj
	.globl	_Z5probeILb1ELi1EEvPmPj
	.p2align	8
	.type	_Z5probeILb1ELi1EEvPmPj,@function
_Z5probeILb1ELi1EEvPmPj:                ; @_Z5probeILb1ELi1EEvPmPj
; %bb.0:
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB0_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB0_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v3, v2, v3, v1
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
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write2_b64 v3, v[1:2], v[1:2] offset0:0 offset1:16
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v1, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v3, s1
	v_cndmask_b32_e32 v2, 0, v1, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
                                        ; implicit-def: $sgpr13
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v2
	v_cmp_eq_u32_e32 vcc, s12, v2
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB0_4
; %bb.3:
	v_add_u32_e32 v2, 8, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB0_4:                                ; %Flow38
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v2, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v2, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v1
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB0_8
; %bb.7:
	v_add_u32_e32 v1, 12, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v3, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v4, 0, v1, vcc
	flat_load_dword v1, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB0_8:                                ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v2, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB0_12
; %bb.11:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB0_12:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELi1EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 5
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
; codeLenInByte = 612
; NumSgprs: 20
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 5
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB1_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB1_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v1, v2, v3, v1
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
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v1, -4, v1
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v1
	v_mov_b32_e32 v3, s1
	v_cndmask_b32_e32 v2, 0, v1, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
                                        ; implicit-def: $sgpr13
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v2
	v_cmp_eq_u32_e32 vcc, s12, v2
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB1_4
; %bb.3:
	v_add_u32_e32 v2, 8, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB1_4:                                ; %Flow38
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v2, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v2, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v1
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB1_8
; %bb.7:
	v_add_u32_e32 v1, 12, v1
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v3, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v4, 0, v1, vcc
	flat_load_dword v1, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB1_8:                                ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v2, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v1, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v1
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v2, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB1_12
; %bb.11:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB1_12:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELi1EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 5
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
; codeLenInByte = 592
; NumSgprs: 20
; NumVgprs: 5
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 5
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB2_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB2_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	v_mov_b32_e32 v3, 0x12345a5a
	v_mov_b32_e32 v4, v3
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write2_b64 v2, v[3:4], v[3:4] offset0:0 offset1:16
ds_write2_b64 v2, v[3:4], v[3:4] offset0:8 offset1:24
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
                                        ; implicit-def: $sgpr13
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB2_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB2_4:                                ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB2_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB2_8:                                ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 64, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB2_12
; %bb.11:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB2_12:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB2_16
; %bb.15:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB2_16:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB2_20
; %bb.19:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB2_20:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELi2EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb1ELi2EEvPmPj,#alloc,#execinstr
.Lfunc_end2:
	.size	_Z5probeILb1ELi2EEvPmPj, .Lfunc_end2-_Z5probeILb1ELi2EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 904
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB3_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB3_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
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
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
                                        ; implicit-def: $sgpr13
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB3_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB3_4:                                ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB3_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB3_8:                                ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 64, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB3_12
; %bb.11:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB3_12:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB3_16
; %bb.15:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB3_16:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB3_20
; %bb.19:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB3_20:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELi2EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb0ELi2EEvPmPj,#alloc,#execinstr
.Lfunc_end3:
	.size	_Z5probeILb0ELi2EEvPmPj, .Lfunc_end3-_Z5probeILb0ELi2EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 876
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB4_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB4_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	v_mov_b32_e32 v3, 0x12345a5a
	v_mov_b32_e32 v4, v3
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write2_b64 v2, v[3:4], v[3:4] offset0:0 offset1:16
ds_write2_b64 v2, v[3:4], v[3:4] offset0:8 offset1:24
ds_write2_b64 v2, v[3:4], v[3:4] offset0:16 offset1:32
ds_write2_b64 v2, v[3:4], v[3:4] offset0:24 offset1:40
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
                                        ; implicit-def: $sgpr13
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB4_4:                                ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_8:                                ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_12:                               ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_16:                               ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_20:                               ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_24:                               ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0xc0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_28
; %bb.27:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_28:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_32
; %bb.31:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB4_32:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB4_36
; %bb.35:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB4_36:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELi4EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb1ELi4EEvPmPj,#alloc,#execinstr
.Lfunc_end4:
	.size	_Z5probeILb1ELi4EEvPmPj, .Lfunc_end4-_Z5probeILb1ELi4EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 1496
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB5_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB5_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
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
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
                                        ; implicit-def: $sgpr13
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB5_4:                                ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_8:                                ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_12:                               ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_16:                               ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_20:                               ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_24:                               ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0xc0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_28
; %bb.27:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_28:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_32
; %bb.31:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB5_32:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB5_36
; %bb.35:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB5_36:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELi4EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb0ELi4EEvPmPj,#alloc,#execinstr
.Lfunc_end5:
	.size	_Z5probeILb0ELi4EEvPmPj, .Lfunc_end5-_Z5probeILb0ELi4EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 1452
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB6_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB6_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	v_mov_b32_e32 v3, 0x12345a5a
	v_mov_b32_e32 v4, v3
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write2_b64 v2, v[3:4], v[3:4] offset0:0 offset1:16
ds_write2_b64 v2, v[3:4], v[3:4] offset0:8 offset1:24
ds_write2_b64 v2, v[3:4], v[3:4] offset0:16 offset1:32
ds_write2_b64 v2, v[3:4], v[3:4] offset0:24 offset1:40
ds_write2_b64 v2, v[3:4], v[3:4] offset0:32 offset1:48
ds_write2_b64 v2, v[3:4], v[3:4] offset0:40 offset1:56
ds_write2_b64 v2, v[3:4], v[3:4] offset0:48 offset1:64
ds_write2_b64 v2, v[3:4], v[3:4] offset0:56 offset1:72
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
                                        ; implicit-def: $sgpr13
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB6_4:                                ; %Flow53
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_8:                                ; %Flow52
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_12:                               ; %Flow51
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_16:                               ; %Flow50
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_20:                               ; %Flow49
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_24:                               ; %Flow48
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0xc0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_28
; %bb.27:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_28:                               ; %Flow47
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_32
; %bb.31:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_32:                               ; %Flow46
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x100, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_36
; %bb.35:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_36:                               ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.37:
	v_mov_b32_e32 v1, 0
; %bb.38:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_40
; %bb.39:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_40:                               ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.41:
	v_mov_b32_e32 v1, 0
; %bb.42:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x140, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_44
; %bb.43:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_44:                               ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.45:
	v_mov_b32_e32 v1, 0
; %bb.46:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_48
; %bb.47:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_48:                               ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.49:
	v_mov_b32_e32 v1, 0
; %bb.50:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x180, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_52
; %bb.51:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_52:                               ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.53:
	v_mov_b32_e32 v1, 0
; %bb.54:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_56
; %bb.55:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_56:                               ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.57:
	v_mov_b32_e32 v1, 0
; %bb.58:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0x1c0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_60
; %bb.59:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_60:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.61:
	v_mov_b32_e32 v1, 0
; %bb.62:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_64
; %bb.63:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB6_64:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.65:
	v_mov_b32_e32 v1, 0
; %bb.66:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB6_68
; %bb.67:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB6_68:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELi8EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb1ELi8EEvPmPj,#alloc,#execinstr
.Lfunc_end6:
	.size	_Z5probeILb1ELi8EEvPmPj, .Lfunc_end6-_Z5probeILb1ELi8EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 2680
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB7_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB7_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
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
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
                                        ; implicit-def: $sgpr13
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB7_4:                                ; %Flow53
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_8:                                ; %Flow52
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_12:                               ; %Flow51
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_16:                               ; %Flow50
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_20:                               ; %Flow49
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_24:                               ; %Flow48
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0xc0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_28
; %bb.27:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_28:                               ; %Flow47
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_32
; %bb.31:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_32:                               ; %Flow46
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x100, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_36
; %bb.35:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_36:                               ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.37:
	v_mov_b32_e32 v1, 0
; %bb.38:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_40
; %bb.39:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_40:                               ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.41:
	v_mov_b32_e32 v1, 0
; %bb.42:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x140, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_44
; %bb.43:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_44:                               ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.45:
	v_mov_b32_e32 v1, 0
; %bb.46:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_48
; %bb.47:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_48:                               ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.49:
	v_mov_b32_e32 v1, 0
; %bb.50:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x180, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_52
; %bb.51:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_52:                               ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.53:
	v_mov_b32_e32 v1, 0
; %bb.54:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_56
; %bb.55:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_56:                               ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.57:
	v_mov_b32_e32 v1, 0
; %bb.58:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0x1c0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_60
; %bb.59:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_60:                               ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.61:
	v_mov_b32_e32 v1, 0
; %bb.62:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_64
; %bb.63:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB7_64:                               ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.65:
	v_mov_b32_e32 v1, 0
; %bb.66:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB7_68
; %bb.67:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB7_68:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELi8EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb0ELi8EEvPmPj,#alloc,#execinstr
.Lfunc_end7:
	.size	_Z5probeILb0ELi8EEvPmPj, .Lfunc_end7-_Z5probeILb0ELi8EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 2604
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB8_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB8_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	;;#ASMSTART
	;;#ASMEND
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	s_memtime s[6:7]
	v_mov_b32_e32 v3, 0x12345a5a
	v_mov_b32_e32 v4, v3
	s_mov_b32 s12, 0x12345a5a
	;;#ASMSTART
	; CMOP_NATIVE_DS_BURST_BEGIN
ds_write2_b64 v2, v[3:4], v[3:4] offset0:0 offset1:16
ds_write2_b64 v2, v[3:4], v[3:4] offset0:8 offset1:24
ds_write2_b64 v2, v[3:4], v[3:4] offset0:16 offset1:32
ds_write2_b64 v2, v[3:4], v[3:4] offset0:24 offset1:40
ds_write2_b64 v2, v[3:4], v[3:4] offset0:32 offset1:48
ds_write2_b64 v2, v[3:4], v[3:4] offset0:40 offset1:56
ds_write2_b64 v2, v[3:4], v[3:4] offset0:48 offset1:64
ds_write2_b64 v2, v[3:4], v[3:4] offset0:56 offset1:72
ds_write2_b64 v2, v[3:4], v[3:4] offset0:64 offset1:80
ds_write2_b64 v2, v[3:4], v[3:4] offset0:72 offset1:88
ds_write2_b64 v2, v[3:4], v[3:4] offset0:80 offset1:96
ds_write2_b64 v2, v[3:4], v[3:4] offset0:88 offset1:104
ds_write2_b64 v2, v[3:4], v[3:4] offset0:96 offset1:112
ds_write2_b64 v2, v[3:4], v[3:4] offset0:104 offset1:120
ds_write2_b64 v2, v[3:4], v[3:4] offset0:112 offset1:128
ds_write2_b64 v2, v[3:4], v[3:4] offset0:120 offset1:136
; CMOP_NATIVE_DS_BURST_END

	;;#ASMEND
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
                                        ; implicit-def: $sgpr13
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB8_4:                                ; %Flow69
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_8:                                ; %Flow68
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_12:                               ; %Flow67
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_16:                               ; %Flow66
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_20:                               ; %Flow65
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_24:                               ; %Flow64
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0xc0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_28
; %bb.27:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_28:                               ; %Flow63
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_32
; %bb.31:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_32:                               ; %Flow62
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x100, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_36
; %bb.35:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_36:                               ; %Flow61
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.37:
	v_mov_b32_e32 v1, 0
; %bb.38:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_40
; %bb.39:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_40:                               ; %Flow60
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.41:
	v_mov_b32_e32 v1, 0
; %bb.42:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x140, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_44
; %bb.43:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_44:                               ; %Flow59
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.45:
	v_mov_b32_e32 v1, 0
; %bb.46:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_48
; %bb.47:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_48:                               ; %Flow58
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.49:
	v_mov_b32_e32 v1, 0
; %bb.50:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x180, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_52
; %bb.51:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_52:                               ; %Flow57
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.53:
	v_mov_b32_e32 v1, 0
; %bb.54:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_56
; %bb.55:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_56:                               ; %Flow56
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.57:
	v_mov_b32_e32 v1, 0
; %bb.58:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x1c0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_60
; %bb.59:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_60:                               ; %Flow55
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.61:
	v_mov_b32_e32 v1, 0
; %bb.62:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_64
; %bb.63:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_64:                               ; %Flow54
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.65:
	v_mov_b32_e32 v1, 0
; %bb.66:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x200, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_68
; %bb.67:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_68:                               ; %Flow53
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.69:
	v_mov_b32_e32 v1, 0
; %bb.70:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_72
; %bb.71:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_72:                               ; %Flow52
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.73:
	v_mov_b32_e32 v1, 0
; %bb.74:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x240, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_76
; %bb.75:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_76:                               ; %Flow51
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.77:
	v_mov_b32_e32 v1, 0
; %bb.78:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_80
; %bb.79:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_80:                               ; %Flow50
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.81:
	v_mov_b32_e32 v1, 0
; %bb.82:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x280, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_84
; %bb.83:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_84:                               ; %Flow49
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.85:
	v_mov_b32_e32 v1, 0
; %bb.86:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_88
; %bb.87:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_88:                               ; %Flow48
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.89:
	v_mov_b32_e32 v1, 0
; %bb.90:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x2c0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_92
; %bb.91:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_92:                               ; %Flow47
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.93:
	v_mov_b32_e32 v1, 0
; %bb.94:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_96
; %bb.95:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_96:                               ; %Flow46
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.97:
	v_mov_b32_e32 v1, 0
; %bb.98:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x300, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_100
; %bb.99:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_100:                              ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.101:
	v_mov_b32_e32 v1, 0
; %bb.102:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_104
; %bb.103:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_104:                              ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.105:
	v_mov_b32_e32 v1, 0
; %bb.106:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x340, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_108
; %bb.107:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_108:                              ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.109:
	v_mov_b32_e32 v1, 0
; %bb.110:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_112
; %bb.111:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_112:                              ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.113:
	v_mov_b32_e32 v1, 0
; %bb.114:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x380, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_116
; %bb.115:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_116:                              ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.117:
	v_mov_b32_e32 v1, 0
; %bb.118:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_120
; %bb.119:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_120:                              ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.121:
	v_mov_b32_e32 v1, 0
; %bb.122:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0x3c0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_124
; %bb.123:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_124:                              ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.125:
	v_mov_b32_e32 v1, 0
; %bb.126:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0x12345a5a
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_128
; %bb.127:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB8_128:                              ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.129:
	v_mov_b32_e32 v1, 0
; %bb.130:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB8_132
; %bb.131:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB8_132:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb1ELi16EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb1ELi16EEvPmPj,#alloc,#execinstr
.Lfunc_end8:
	.size	_Z5probeILb1ELi16EEvPmPj, .Lfunc_end8-_Z5probeILb1ELi16EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 5048
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
; WaveLimiterHint : 1
; COMPUTE_PGM_RSRC2:SCRATCH_EN: 0
; COMPUTE_PGM_RSRC2:USER_SGPR: 6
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
	s_add_u32 s0, s4, 16
	s_mov_b64 s[6:7], src_shared_base
	s_addc_u32 s1, s5, 0
	s_mov_b64 s[2:3], 0
	v_mov_b32_e32 v1, 0xa5a5a5a5
	s_movk_i32 s6, 0x3fff
	v_mov_b32_e32 v2, v0
.LBB9_1:                                ; =>This Inner Loop Header: Depth=1
	v_lshlrev_b32_e32 v3, 2, v2
	v_mov_b32_e32 v4, s7
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_store_dword v[3:4], v1
	s_waitcnt vmcnt(0)
	s_load_dword s8, s[0:1], 0xc
	s_waitcnt lgkmcnt(0)
	s_and_b32 s8, s8, 0xffff
	v_add_u32_e32 v2, s8, v2
	v_cmp_lt_u32_e32 vcc, s6, v2
	s_or_b64 s[2:3], vcc, s[2:3]
	s_andn2_b64 exec, exec, s[2:3]
	s_cbranch_execnz .LBB9_1
; %bb.2:
	s_or_b64 exec, exec, s[2:3]
	v_lshlrev_b32_e32 v1, 7, v0
	v_lshlrev_b32_e32 v2, 4, v0
	v_and_b32_e32 v1, 0xe000, v1
	v_and_b32_e32 v2, 0x370, v2
	v_and_b32_e32 v3, 8, v0
	v_or3_b32 v2, v2, v3, v1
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
	s_memtime s[10:11]
	;;#ASMSTART
	s_waitcnt lgkmcnt(0)
	;;#ASMEND
	v_and_b32_e32 v3, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v1, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v1, vcc
	s_memtime s[8:9]
	s_waitcnt lgkmcnt(0)
	s_barrier
	s_waitcnt lgkmcnt(0)
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
                                        ; implicit-def: $sgpr13
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v1
	v_cmp_eq_u32_e32 vcc, s12, v1
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_4
; %bb.3:
	v_add_u32_e32 v1, 8, v3
	v_cmp_ne_u32_e32 vcc, -1, v1
	s_mov_b64 s[14:15], src_shared_base
	v_cndmask_b32_e32 v4, 0, v1, vcc
	v_mov_b32_e32 v1, s15
	v_cndmask_b32_e32 v5, 0, v1, vcc
	flat_load_dword v1, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_mov_b32 s13, 1
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v1
	s_and_b64 s[14:15], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[14:15]
.LBB9_4:                                ; %Flow69
	s_or_b64 exec, exec, s[2:3]
	v_mov_b32_e32 v1, s13
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.5:
	v_mov_b32_e32 v1, 0
; %bb.6:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0) lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_8
; %bb.7:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_8:                                ; %Flow68
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.9:
	v_mov_b32_e32 v1, 0
; %bb.10:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 64, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_12
; %bb.11:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_12:                               ; %Flow67
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.13:
	v_mov_b32_e32 v1, 0
; %bb.14:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_16
; %bb.15:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_16:                               ; %Flow66
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.17:
	v_mov_b32_e32 v1, 0
; %bb.18:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x80, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_20
; %bb.19:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_20:                               ; %Flow65
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.21:
	v_mov_b32_e32 v1, 0
; %bb.22:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_24
; %bb.23:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_24:                               ; %Flow64
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.25:
	v_mov_b32_e32 v1, 0
; %bb.26:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0xc0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_28
; %bb.27:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_28:                               ; %Flow63
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.29:
	v_mov_b32_e32 v1, 0
; %bb.30:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_32
; %bb.31:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_32:                               ; %Flow62
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.33:
	v_mov_b32_e32 v1, 0
; %bb.34:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x100, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_36
; %bb.35:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_36:                               ; %Flow61
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.37:
	v_mov_b32_e32 v1, 0
; %bb.38:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_40
; %bb.39:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_40:                               ; %Flow60
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.41:
	v_mov_b32_e32 v1, 0
; %bb.42:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x140, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_44
; %bb.43:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_44:                               ; %Flow59
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.45:
	v_mov_b32_e32 v1, 0
; %bb.46:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_48
; %bb.47:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_48:                               ; %Flow58
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.49:
	v_mov_b32_e32 v1, 0
; %bb.50:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x180, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_52
; %bb.51:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_52:                               ; %Flow57
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.53:
	v_mov_b32_e32 v1, 0
; %bb.54:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_56
; %bb.55:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_56:                               ; %Flow56
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.57:
	v_mov_b32_e32 v1, 0
; %bb.58:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x1c0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_60
; %bb.59:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_60:                               ; %Flow55
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.61:
	v_mov_b32_e32 v1, 0
; %bb.62:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_64
; %bb.63:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_64:                               ; %Flow54
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.65:
	v_mov_b32_e32 v1, 0
; %bb.66:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x200, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_68
; %bb.67:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_68:                               ; %Flow53
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.69:
	v_mov_b32_e32 v1, 0
; %bb.70:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_72
; %bb.71:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_72:                               ; %Flow52
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.73:
	v_mov_b32_e32 v1, 0
; %bb.74:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x240, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_76
; %bb.75:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_76:                               ; %Flow51
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.77:
	v_mov_b32_e32 v1, 0
; %bb.78:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_80
; %bb.79:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_80:                               ; %Flow50
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.81:
	v_mov_b32_e32 v1, 0
; %bb.82:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x280, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_84
; %bb.83:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_84:                               ; %Flow49
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.85:
	v_mov_b32_e32 v1, 0
; %bb.86:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_88
; %bb.87:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_88:                               ; %Flow48
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.89:
	v_mov_b32_e32 v1, 0
; %bb.90:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x2c0, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_92
; %bb.91:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_92:                               ; %Flow47
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.93:
	v_mov_b32_e32 v1, 0
; %bb.94:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_96
; %bb.95:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_96:                               ; %Flow46
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.97:
	v_mov_b32_e32 v1, 0
; %bb.98:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x300, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_100
; %bb.99:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_100:                              ; %Flow45
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.101:
	v_mov_b32_e32 v1, 0
; %bb.102:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_104
; %bb.103:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_104:                              ; %Flow44
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.105:
	v_mov_b32_e32 v1, 0
; %bb.106:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x340, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_108
; %bb.107:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_108:                              ; %Flow43
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.109:
	v_mov_b32_e32 v1, 0
; %bb.110:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_112
; %bb.111:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_112:                              ; %Flow42
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.113:
	v_mov_b32_e32 v1, 0
; %bb.114:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 0x380, v2
	v_and_b32_e32 v3, -4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v3, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_116
; %bb.115:
	v_add_u32_e32 v4, 8, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s15
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v4
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_116:                              ; %Flow41
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.117:
	v_mov_b32_e32 v1, 0
; %bb.118:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v4, 4, v3
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v4
	v_mov_b32_e32 v5, s1
	v_cndmask_b32_e32 v4, 0, v4, vcc
	v_cndmask_b32_e32 v5, 0, v5, vcc
	flat_load_dword v4, v[4:5] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v4
	v_cmp_eq_u32_e32 vcc, s12, v4
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_120
; %bb.119:
	v_add_u32_e32 v3, 12, v3
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_120:                              ; %Flow40
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.121:
	v_mov_b32_e32 v1, 0
; %bb.122:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v2, 0x3c0, v2
	v_and_b32_e32 v2, -4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v2, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_124
; %bb.123:
	v_add_u32_e32 v3, 8, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s15
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v3
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_124:                              ; %Flow39
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.125:
	v_mov_b32_e32 v1, 0
; %bb.126:
	s_or_b64 exec, exec, s[2:3]
	v_add_u32_e32 v3, 4, v2
	s_mov_b64 s[0:1], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v3
	v_mov_b32_e32 v4, s1
	v_cndmask_b32_e32 v3, 0, v3, vcc
	v_cndmask_b32_e32 v4, 0, v4, vcc
	flat_load_dword v3, v[3:4] glc
	s_waitcnt vmcnt(0)
	s_mov_b32 s12, 0xa5a5a5a5
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e64 s[0:1], s12, v3
	v_cmp_eq_u32_e32 vcc, s12, v3
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_128
; %bb.127:
	v_add_u32_e32 v2, 12, v2
	s_mov_b64 s[14:15], src_shared_base
	v_cmp_ne_u32_e32 vcc, -1, v2
	v_mov_b32_e32 v3, s15
	v_cndmask_b32_e32 v2, 0, v2, vcc
	v_cndmask_b32_e32 v3, 0, v3, vcc
	flat_load_dword v2, v[2:3] glc
	s_waitcnt vmcnt(0)
	s_andn2_b64 s[0:1], s[0:1], exec
	s_waitcnt lgkmcnt(0)
	v_cmp_ne_u32_e32 vcc, s12, v2
	s_and_b64 s[12:13], vcc, exec
	s_or_b64 s[0:1], s[0:1], s[12:13]
.LBB9_128:                              ; %Flow
	s_or_b64 exec, exec, s[2:3]
	s_and_saveexec_b64 s[2:3], s[0:1]
; %bb.129:
	v_mov_b32_e32 v1, 0
; %bb.130:
	s_or_b64 exec, exec, s[2:3]
	s_load_dwordx4 s[0:3], s[4:5], 0x0
	v_and_b32_e32 v2, 63, v0
	v_lshlrev_b32_e32 v3, 2, v0
	v_cmp_eq_u32_e32 vcc, 0, v2
	s_waitcnt lgkmcnt(0)
	global_store_dword v3, v1, s[2:3]
	s_and_saveexec_b64 s[2:3], vcc
	s_cbranch_execz .LBB9_132
; %bb.131:
	s_sub_u32 s2, s10, s6
	s_subb_u32 s3, s11, s7
	v_lshrrev_b32_e32 v2, 2, v0
	v_and_b32_e32 v3, 0x70, v2
	v_mov_b64_e32 v[0:1], s[2:3]
	s_sub_u32 s2, s8, s6
	global_store_dwordx2 v3, v[0:1], s[0:1]
	s_subb_u32 s3, s9, s7
	v_or_b32_e32 v0, 8, v2
	v_and_b32_e32 v2, 0x78, v0
	v_mov_b64_e32 v[0:1], s[2:3]
	global_store_dwordx2 v2, v[0:1], s[0:1]
.LBB9_132:
	s_endpgm
	.section	.rodata,#alloc
	.p2align	6, 0x0
	.amdhsa_kernel _Z5probeILb0ELi16EEvPmPj
		.amdhsa_group_segment_fixed_size 65536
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
		.amdhsa_next_free_vgpr 6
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
	.section	.text._Z5probeILb0ELi16EEvPmPj,#alloc,#execinstr
.Lfunc_end9:
	.size	_Z5probeILb0ELi16EEvPmPj, .Lfunc_end9-_Z5probeILb0ELi16EEvPmPj
                                        ; -- End function
	.section	.AMDGPU.csdata
; Kernel info:
; codeLenInByte = 4908
; NumSgprs: 20
; NumVgprs: 6
; ScratchSize: 0
; MemoryBound: 0
; FloatMode: 240
; IeeeMode: 1
; LDSByteSize: 65536 bytes/workgroup (compile time only)
; SGPRBlocks: 2
; VGPRBlocks: 1
; NumSGPRsForWavesPerEU: 20
; NumVGPRsForWavesPerEU: 6
; Occupancy: 2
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi1EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi1EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi1EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi2EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi2EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi2EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi4EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi4EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi4EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi8EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi8EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi8EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb1ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb1ELi16EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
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
    .group_segment_fixed_size: 65536
    .kernarg_segment_align: 8
    .kernarg_segment_size: 272
    .language:       OpenCL C
    .language_version:
      - 2
      - 0
    .max_flat_workgroup_size: 512
    .name:           _Z5probeILb0ELi16EEvPmPj
    .private_segment_fixed_size: 0
    .sgpr_count:     20
    .sgpr_spill_count: 0
    .symbol:         _Z5probeILb0ELi16EEvPmPj.kd
    .uniform_work_group_size: 1
    .uses_dynamic_stack: false
    .vgpr_count:     6
    .vgpr_spill_count: 0
    .wavefront_size: 64
amdhsa.target:   'amdgcn-amd-amdhsa--gfx936:sramecc+'
amdhsa.version:
  - 1
  - 2
...

	.end_amdgpu_metadata
