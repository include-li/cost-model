"""ReduceOpToLLVM scratch phases reconstructed from TTGIR ownership.

Unlike convert_layout's generic swizzle, this lowering linearizes scratch with
reduction axis first. Partial scratch work is guarded by threadId < elems;
combiner speculation itself stays unconditional for pure arithmetic regions.
"""
import math
from .geometry import Access,Expr


class ReductionScratch:
    def __init__(self,hardware,operation,axis,warp_reduce):
        self.hw=hardware;self.op=operation;self.axis=axis;self.warp_reduce=warp_reduce
        self.typ=operation.operands[0].typ;self.layout=hardware.layout(self.typ)
        self.shape=list(self.typ.shape);self.shape[axis]=warp_reduce
        self.order=(axis,)+tuple(d for d in self.layout.order() if d!=axis)
        self.elements=math.prod(self.shape);self.threads=hardware.p.warps*64
        self.rounds=max(1,self.elements//self.threads)
        self.partial_waves=min(hardware.p.warps,math.ceil(self.elements/64))

    def scalar_exec_control(self, full_wave, combiner):
        """Only a proved full-wave FP32 fold into one b32 slot per wave."""
        p = self.hw.p
        return (getattr(self.hw.cal, 'packet_geometry', False)
                and p.target == 'hip:gfx936' and p.wave_size == 64 and full_wave
                and len(self.typ.shape) == 1 and self.typ.element == 'f32'
                and len(self.op.operands) == len(self.op.results) == len(combiner) == 1
                and not self.op.results[0].typ.shape and combiner[0].opcode == 'arith.addf'
                and self.elements == self.warp_reduce == p.warps and 1 < self.elements < p.wave_size)

    def _exec_guard(self, access, phase):
        """MaskedOpsToLLVM: control executes even in waves skipping the DS.

        Work-item predicates can be prepared before their guarded data is
        ready; charge their issue work, but not a separate dependent tail.
        EXEC is restored after the memory instruction is issued, not after
        its counter retires. The original LDS clock still feeds the next
        dependent phase and the CTA publication barrier.
        """
        from .ttgir_hardware import Plan
        if access.unknown or not access.lookups:
            return access
        hw = self.hw
        why = 'gfx936 scalar reduction scratch ' + phase + ': '

        def step(opcode, kind, note):
            return hw.primitive(opcode, kind, notes=why + note)

        setup = Plan()
        if phase == 'partial_read':
            setup.add(step('v_cmp_gt_u32', 'valu', 'threadId < scratch elements.'))
            setup.add(step('v_mov_b32', 'valu', 'Zero default for lanes outside the masked load.'))
        elif phase == 'partial_write':
            setup.add(step('v_and_b32', 'valu', 'Lane within the power-of-two partial fold.'))
            setup.add(step('v_cmp_eq_u32', 'valu', 'Group leader predicate.'))
            setup.add(step('s_and_b64', 'salu', 'Intersect leader and scratch coverage masks.'))
        else:
            setup.add(step('v_cmp_eq_u32', 'valu', 'Lane-zero warp partial writer.'))

        enter = Plan().add(step('s_and_saveexec_b64', 'salu', 'Save EXEC and enter the DS mask.'))
        enter.add(step('s_cbranch_execz', 'control', 'Skip the DS on empty EXEC.'))
        if phase == 'warp_partials':
            enter.add(step('v_mov_b32', 'valu', 'Move the full-wave ReadlaneOp result to DS vector data.'))
        restore = step('s_or_b64', 'salu', 'Restore EXEC at the masked-region merge.')
        if setup.unknown or enter.unknown or restore.unknown:
            return access
        result = Plan().add(setup, serial=False).add(enter, serial=False)
        result.add(access, serial=False).add(restore, serial=False)
        issue = max((ticks for (family, _), ticks in access.wave_demand.items() if family == 'LGKM'), default=0.)
        result.latency = max(setup.latency, enter.latency + max(access.latency, issue + restore.latency))
        result.geometry.append({'scalar_reduction_exec': phase, 'control_waves': hw.p.warps,
                                'ds_waves': hw.p.warps if phase == 'warp_partials' else self.partial_waves})
        result._issue_scope_ready = True
        return result

    def offset(self,coordinate,width):
        stride=1;offset=0
        for d in self.order:offset+=coordinate[d]*stride;stride*=self.shape[d]
        return offset*width

    def phase(self,plane,kind,phase,register=None,round_index=0):
        width=plane.bytes;ll=self.layout;axis=self.axis;warps=self.hw.p.warps
        offsets=[];active=[];lanes=[]
        for warp in range(warps):
            for lane in range(64):
                tid=warp*64+lane
                if phase=='warp_partials':
                    coordinate=list(ll.apply(register,lane,warp))
                    lane_axis=0
                    for bit,basis in enumerate(ll.bases[1]):
                        if lane&(1<<bit):lane_axis ^= basis[axis]
                    warp_axis=0;position=0
                    for bit,basis in enumerate(ll.bases[2]):
                        if basis[axis]:
                            if warp&(1<<bit):warp_axis ^= 1<<position
                            position+=1
                    coordinate[axis]=warp_axis
                    on=ll.canonical_owner(register,lane,warp) and lane_axis==0
                    offset=self.offset(coordinate,width)
                elif phase in ('partial_read','partial_write'):
                    on=tid<self.elements
                    if phase=='partial_write':on=on and lane%self.warp_reduce==0
                    offset=(tid+round_index*self.threads)*width
                elif phase=='broadcast_result':
                    result=self.op.results[plane.result_index].typ if plane.result_index<len(self.op.results) else self.op.results[0].typ
                    output_layout=self.hw.layout(result) if result.shape else None
                    output=output_layout.apply(register,lane,warp) if output_layout else ()
                    coordinate=list(output);coordinate.insert(axis,0)
                    on=True;offset=self.offset(coordinate,width)
                else:raise ValueError('Unknown reduction scratch phase')
                offsets.append(Expr(offset));active.append(on)
                lanes.append({'active':on,'unknown':False,'constant':offset,'bank_terms':[],'symbol_group':'static'})
        geometry=Access(kind,width,'ttgir reduction scratch',offsets,active,self.op.block,str(self.op.uid),'pinned ReduceOpToLLVM scratch').geometry(include_lds_offsets=False)
        geometry['lds_lane_offsets']=lanes
        geometry.update(reduce_shared_phase=phase,scratch_shape=self.shape,scratch_order=list(self.order),register_group=register,
                        logical_element_bits=getattr(plane,'bits',width*8),storage_bytes=width,
                        partial_round=round_index,source='ReduceOpToLLVM storeWarpReduceToSharedMemory/accumulatePartialReductions/loadReductionAndPackResult')
        issued=sum(w['active_lanes']>0 for w in geometry['waves'])
        store=kind=='lds_store'
        suffix=({1:'b8',2:'b16',4:'b32',8:'b64'} if store else {1:'u8',2:'u16',4:'b32',8:'b64'}).get(width)
        from .ttgir_hardware import Plan
        if not suffix:return Plan(unknown={'unpriced_reduction_LDS_width:'+str(width):issued},geometry=[geometry])
        primitive=('ds_write_' if store else 'ds_read_')+suffix
        conflict=self.hw.cal.phase_conflict(primitive,geometry);geometry['bank_conflict']=conflict
        plan=self.hw.primitive(primitive,kind,1,width,waves=issued,conflict=conflict['factor'],notes='Source-pinned reduction scratch '+phase+'; actual active waves and LDS phase geometry.')
        from .ttgir_issue_scope import assign_work
        assign_work(plan,{wave:1. for wave,row in enumerate(geometry['waves']) if row['active_lanes']>0})
        plan._issue_scope_ready=True
        plan.geometry.append(geometry);return plan

    def initial_store(self, *, exec_control=False):
        from .ttgir_lds_requests import independent_phase
        requests=[];groups={}
        for register in range(self.layout.extent('register')):
            coordinate=list(self.layout.apply(register));coordinate[self.axis]=0
            groups.setdefault(tuple(coordinate),register)
        for register in groups.values():
            for plane in self.op.operands:requests.append(self.phase(plane.typ,'lds_store','warp_partials',register))
        part = independent_phase(self.hw,requests)
        return self._exec_guard(part, 'warp_partials') if exec_control else part

    def partial(self,kind,round_index, *, exec_control=False):
        from .ttgir_lds_requests import independent_phase
        phase='partial_write' if kind=='lds_store' else 'partial_read'
        part = independent_phase(self.hw,[self.phase(plane.typ,kind,phase,round_index=round_index) for plane in self.op.operands])
        return self._exec_guard(part, phase) if exec_control else part

    def broadcast_load(self):
        from .ttgir_lds_requests import independent_phase
        requests=[]
        for index,operand in enumerate(self.op.operands):
            typ=self.op.results[index].typ
            layout=self.hw.layout(typ) if typ.shape else None
            count=layout.extent('register') if layout else 1
            for register in range(count):
                # Attach the plane index without altering the immutable IRType.
                requests.append(self.phase(_Plane(operand.typ,index),'lds_load','broadcast_result',register))
        plan=independent_phase(self.hw,requests)
        # ReduceOpToLLVM::loadReductionAndPackResult loads smemBases[0]
        # unconditionally for a 0-D result. Do not extrapolate that
        # ownership or equal bank work to sliced/distributed result tensors.
        plan.scalar_reduction_broadcast=(len(requests)==1 and not typ.shape and operand.typ.bytes==4
            and not plan.unknown and len(plan.lookups)==1
            and plan.lookups[0]['primitive']=='ds_read_b32'
            and plan.lookups[0]['issued_waves']==self.hw.p.warps
            and plan.lookups[0]['inferred_instructions_per_wave']==1
            and 'lds_wave_cohort' not in plan.lookups[0])
        return plan


class _Plane:
    def __init__(self,typ,index):self.bytes=typ.bytes;self.bits=typ.bits;self.result_index=index
