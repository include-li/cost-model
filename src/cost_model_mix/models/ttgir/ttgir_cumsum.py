"""Source-pinned TLE exclusive-cumsum mechanisms on HCU Wave64.

Reference: third_party/tle/dialect/lib/Conversion/TleToLLVM/
ExclusiveCumsumOpToLLVM.cpp. Price the full-CTA, ordered-CTA and serial
shared-memory paths separately; do not substitute an inclusive scan alone.
"""
import math
from .geometry import Access
from .ttgir_issue_scope import assign_work

SOURCE_SHA256='787f943a772786dac533da599dc971d79cdec344c25837c4a838d6cb7d1d5ad5'


def exclusive_cumsum(hw,op):
    from .ttgir_hardware import Plan
    if not op.operands or len(op.operands[0].typ.shape)!=1 or op.attrs.get('axis',0)!=0:
        return Plan(unknown={'unsupported_TLE_exclusive_cumsum_rank':1.})
    typ=op.operands[0].typ;n=typ.shape[0]
    if n<=0 or typ.element not in ('i32','f32'):
        return Plan(unknown={'unsupported_TLE_exclusive_cumsum_type_or_extent':1.})
    layout=hw.layout(typ);registers=layout.extent('register');waves=hw.p.warps
    reverse=op.attrs.get('reverse',False);threads=waves*64
    full=not reverse and registers==1 and n==threads and waves<=32
    ordered=registers==1 and n<=threads and waves<=32
    out=Plan(scratch_bytes=(n+waves+1)*typ.bytes)
    add='v_add_f32' if typ.element=='f32' else 'v_add_u32'
    subtract='v_sub_f32' if typ.element=='f32' else 'v_sub_u32'

    def emit(key,kind,count=1,width=0,owners=None,depth=1,note=''):
        owners={wave:1. for wave in range(waves)} if owners is None else owners
        part=hw.primitive(key,kind,count,width,waves=len(owners),serial_depth=depth,notes=note)
        assign_work(part,owners);part._issue_scope_ready=True
        out.add(part)
        return part

    def barrier():out.add(hw.primitive('s_barrier','barrier'))

    def original_access(store):
        maximum=0.;span=0.;parts=Plan()
        primitive='ds_write_b32' if store else 'ds_read_b32';kind='lds_store' if store else 'lds_load'
        for register in range(registers):
            offsets=[];active=[]
            for wave in range(waves):
                for lane in range(64):
                    coordinate=layout.apply(register,lane,wave)[0]
                    index=n-1-coordinate if reverse else coordinate
                    offsets.append(index*typ.bytes);active.append(0<=coordinate<n)
            geometry=Access(kind,typ.bytes,'cumsum:'+str(op.uid),offsets,active,'',str(op.uid),'TLE finalized ownership').geometry()
            conflict=hw.cal.phase_conflict(primitive,geometry)
            owners={wave:1. for wave,row in enumerate(geometry['waves']) if row['active_lanes']}
            if not owners:continue
            part=hw.primitive(primitive,kind,1,typ.bytes,waves=len(owners),conflict=conflict['factor'],
                notes='ExclusiveCumsumOpToLLVM original logical-index '+('scatter' if store else 'gather'))
            assign_work(part,owners);part._issue_scope_ready=True
            interval=max((row['price']['interval'] for row in part.lookups),default=0.)
            maximum=max(maximum,span+part.latency);span+=interval
            parts.add(part,serial=False)
        parts.latency=maximum;out.add(parts)
        if reverse:emit('v_sub_u32','valu',registers,note='reverse logical index n-1-index')

    def thread_zero_prefix(length):
        # The input LDS reads may pipeline, while running = running + value
        # is a real add recurrence. Preserve that recurrence and CU service.
        read=hw.primitive('ds_read_b32','lds_load',length,4,waves=1,notes='thread-0 prefix input slots')
        store=hw.primitive('ds_write_b32','lds_store',length,4,waves=1,notes='thread-0 exclusive prefix slots')
        arithmetic=hw.primitive(add,'valu',length,waves=1,serial_depth=length,notes='thread-0 running-sum recurrence')
        for part in (read,store,arithmetic):assign_work(part,{0:1.});part._issue_scope_ready=True
        combined=Plan().add(read,serial=False).add(store,serial=False).add(arithmetic,serial=False)
        one_add=hw.primitive(add,'valu',1,waves=1).latency
        one_read=hw.primitive('ds_read_b32','lds_load',1,4,waves=1).latency
        service=sum(combined.demand.values())/max(length,1)
        combined.latency=max(combined.latency,one_read+one_add+(length-1)*max(one_add,service))
        out.add(combined)
        emit('ds_write_b32','lds_store',1,4,owners={0:1.},note='thread-0 total slot')

    if not full:
        original_access(True);barrier()
    if full or ordered:
        path='full-CTA register input' if full else 'ordered-CTA shared input'
        active_waves=min(waves,math.ceil(n/64))
        if not full:
            emit('ds_read_b32','lds_load',1,4,owners={wave:1. for wave in range(active_waves)},note='ordered threadId input, guarded by axis extent')
            emit('v_cndmask_b32','valu',note='inactive ordered lanes contribute zero')
        for bit in range(6):
            emit('ds_bpermute_b32','shuffle',1,4,note='HCU shuffleUp '+str(1<<bit))
            emit('v_cmp_ge_u32','valu',note='laneId >= shuffle distance')
            emit(add,'valu',note='ordered inclusive prefix update')
            emit('v_cndmask_b32','valu',note='preserve lanes before prefix distance')
        emit('ds_bpermute_b32','shuffle',1,4,note='warp-total broadcast from lane 63')
        emit('v_cmp_eq_u32','valu',note='only warp-tail lane writes a warp total')
        emit('ds_write_b32','lds_store',1,4,note='one warp-tail store per wave')
        barrier();thread_zero_prefix(waves);barrier()
        emit('ds_read_b32','lds_load',1,4,note='per-wave block prefix broadcast')
        emit(add,'valu',note='add the preceding-wave prefix')
        emit(subtract,'valu',note='inclusive minus original input gives exclusive')
        if not full:
            emit('ds_write_b32','lds_store',1,4,owners={wave:1. for wave in range(active_waves)},note='ordered exclusive values to scratch')
            barrier();original_access(False)
        emit('ds_read_b32','lds_load',1,4,note='total result broadcast')
    else:
        path='thread-0 serial shared scan'
        thread_zero_prefix(n);barrier();original_access(False)
        emit('ds_read_b32','lds_load',1,4,note='total result broadcast')
    out.geometry.append({'exclusive_cumsum_axis':0,'axis_extent':n,'input_registers_per_thread':registers,
        'lowering_path':path,'reverse':reverse,'scratch_bytes':out.scratch_bytes,
        'known_wave_count':waves,'barrier_count':out.barriers,
        'source':'pinned HCU ExclusiveCumsumOpToLLVM.cpp: full-CTA / ordered-CTA / thread-0 paths',
        'source_sha256':SOURCE_SHA256,
        'runtime_tensor_values_used':False})
    out.reason='Source-pinned exclusive scan including scalar total, scratch exchange, recurrence and publication barriers.'
    return out
