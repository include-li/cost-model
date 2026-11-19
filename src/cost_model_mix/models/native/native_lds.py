"""Conservative integer address slices of the actual emitted GFX9 ISA.

Only code-object-declared X work-item IDs seed values. Runtime scalar loads,
MFMA results and unsupported operations are unknown. Native CFG predecessor
joins and backedges reach a fixed point before any address is exposed; the
first loop iteration is not an invariant. No user address map is accepted.

This analysis supplies LDS bank and optional VMEM wave-relative addresses.
Conditional native paths remain possible and are not measured routing data.
Dual-offset DS instructions retain their two independent address segments.
"""
from collections import deque
import re
from .cfg import build_cfg
from .extract import registers
from .geometry import Access

MASK32=(1<<32)-1
MASK64=(1<<64)-1


def operands(text):
    return [piece.strip() for piece in text.split(';',1)[0].split(',')]


class IntegerSlice:
    def __init__(self,lanes):
        self.lanes=lanes
        self.unknown=(None,)*lanes

    def get(self,state,operand,bits=32):
        token=operand.strip().split()[0] if operand.strip() else ''
        if token in ('exec_lo','exec_hi','vcc_lo','vcc_hi'):
            value=state.get(token.split('_')[0],self.unknown)
            shift=32 if token.endswith('hi') else 0
            return tuple(None if x is None else (x>>shift)&MASK32 for x in value)
        regs=registers(token)
        if regs:
            if len(regs)==1:return state.get(regs[0],self.unknown)
            if len(regs)==2 and bits==64:
                lo=state.get(regs[0],self.unknown);hi=state.get(regs[1],self.unknown)
                if lo is self.unknown or hi is self.unknown:return self.unknown
                return tuple(None if a is None or b is None else (a&MASK32)|((b&MASK32)<<32) for a,b in zip(lo,hi))
            return self.unknown
        try:value=int(token,0)&((1<<bits)-1)
        except (ValueError,TypeError):return self.unknown
        return (value,)*self.lanes

    def enabled(self,state):
        return tuple(None if x is None else bool(x&(1<<(i%64))) for i,x in enumerate(state.get('exec',self.unknown)))

    def put(self,state,destination,values,bits=32,vector=False):
        if destination in ('exec_lo','exec_hi','vcc_lo','vcc_hi'):
            base,half=destination.split('_');shift=32 if half=='hi' else 0
            old=state.get(base,self.unknown)
            state[base]=tuple(None if a is None or b is None else (a&~(MASK32<<shift))|((b&MASK32)<<shift) for a,b in zip(old,values))
            return
        regs=registers(destination)
        if not regs:return
        # Bottom written over bottom is still bottom, even under unknown EXEC.
        # Keep the sparse abstract state; do not enumerate every lane merely
        # to rediscover that an unmodeled floating result remains unknown.
        if all(reg not in state for reg in regs) and (values is self.unknown or all(v is None for v in values)):
            return
        enabled=self.enabled(state) if vector else (True,)*self.lanes
        for j,reg in enumerate(regs):
            if len(regs)>2:return
            part=tuple(None if x is None else (x>>(32*j))&MASK32 for x in values) if len(regs)>1 else values
            old=state.get(reg,self.unknown)
            result=tuple(n if e is True else o if e is False else n if n==o else None for n,o,e in zip(part,old,enabled))
            if all(x is None for x in result):state.pop(reg,None)
            else:state[reg]=result

    def apply(self,state,inst):
        op=inst.opcode;p=operands(inst.operands)
        if not p:return
        # Scalar control/loads do not observe or sample tensor values.
        if inst.kind in ('control','barrier','wait','instrumentation') or inst.kind.endswith('store'):
            return
        if op in ('s_and_saveexec_b64','s_or_saveexec_b64','s_xor_saveexec_b64') and len(p)==2:
            old=state.get('exec',self.unknown);rhs=self.get(state,p[1],64)
            self.put(state,p[0],old,64)
            operation=op.split('_')[1]
            state['exec']=self.binary(operation,old,rhs,64)
            state['scc']=tuple(None if v is None else int(v!=0) for v in state['exec'])
            return
        if op.startswith('v_cmp'):
            # E64 can write an explicit SGPR pair instead of VCC.
            if len(p)!=3:
                for reg in inst.defs:state.pop(reg,None)
                return
            signed='_i32' in op
            a=self.get(state,p[1]);b=self.get(state,p[2]);enabled=self.enabled(state)
            comparison=re.search(r'v_cmp(?:x)?_(eq|ne|lg|lt|le|gt|ge)_[iu]32',op)
            outcomes=[]
            for x,y,e in zip(a,b,enabled):
                if e is False:outcomes.append(False);continue
                if x is None or y is None or e is None or comparison is None:outcomes.append(None);continue
                if signed:x=self.signed(x);y=self.signed(y)
                outcomes.append({'eq':x==y,'ne':x!=y,'lg':x!=y,'lt':x<y,'le':x<=y,'gt':x>y,'ge':x>=y}[comparison[1]])
            packed=[]
            for start in range(0,self.lanes,64):
                wave=outcomes[start:start+64]
                value=None if any(x is None for x in wave) else sum(int(x)<<i for i,x in enumerate(wave))
                packed.extend([value]*len(wave))
            self.put(state,p[0],tuple(packed),64)
            if op.startswith('v_cmpx'):state['exec']=tuple(packed)
            return
        if op.startswith('s_cmp'):
            comparison=re.search(r's_cmpk?_(eq|lg|lt|le|gt|ge)_([iu])32',op)
            if comparison and len(p)==2:
                a=self.get(state,p[0]);b=self.get(state,p[1]);values=[]
                for x,y in zip(a,b):
                    if x is None or y is None:values.append(None);continue
                    if comparison[2]=='i':x=self.signed(x);y=self.signed(y,16 if op.startswith('s_cmpk') else 32)
                    values.append(int({'eq':x==y,'lg':x!=y,'lt':x<y,'le':x<=y,'gt':x>y,'ge':x>=y}[comparison[1]]))
                state['scc']=tuple(values)
            else:state.pop('scc',None)
            return
        # Implicit carry destinations are not all represented by the generic
        # extractor's first-operand defs. Never retain a preceding CMP mask.
        if op.startswith('v_') and ('_co_' in op or op.startswith(('v_addc_','v_subb_'))):
            state.pop('vcc',None)
            if len(p)>1 and re.fullmatch(r'(?:vcc|s\[\d+:\d+\])',p[1]):
                self.put(state,p[1],self.unknown,64)
        bits=64 if '_b64' in op else 32;vector=op.startswith('v_');dst=p[0]
        values=None
        if op in ('v_mov_b32','s_mov_b32','s_mov_b64','v_mov_b64','s_movk_i32') and len(p)==2:
            values=self.get(state,p[1],bits)
            if op=='s_movk_i32':values=tuple(None if x is None else self.signed(x,16)&MASK32 for x in values)
        elif op == 'v_bfrev_b32' and len(p) == 2:
            # AMDGPU VOP1 bitreverse, not a byte permutation.
            values = tuple(None if value is None else int(f'{value & MASK32:032b}'[::-1], 2)
                           for value in self.get(state, p[1]))
        elif op=='v_readfirstlane_b32' and len(p)==2:
            source=self.get(state,p[1]);enabled=self.enabled(state);result=[]
            for start in range(0,self.lanes,64):
                wave=source[start:start+64];mask=enabled[start:start+64]
                value=None
                for x,e in zip(wave,mask):
                    if e is None:break
                    if e is True:value=x;break
                result.extend([value]*len(wave))
            values=tuple(result);vector=False
        elif op.startswith('v_cndmask_b32') and len(p) in (3,4):
            a=self.get(state,p[1]);b=self.get(state,p[2]);condition=self.get(state,p[3] if len(p)==4 else 'vcc',64)
            values=tuple(y if c is not None and c&(1<<(i%64)) else x if c is not None else x if x==y else None for i,(x,y,c) in enumerate(zip(a,b,condition)))
        elif re.fullmatch(r'[sv]_(and|or|xor|andn2|orn2)_b(?:32|64)',op) and len(p)==3:
            values=self.binary(op.split('_')[1],self.get(state,p[1],bits),self.get(state,p[2],bits),bits)
        elif op in ('v_or3_b32','v_add3_u32','v_lshl_or_b32','v_lshl_add_u32','v_and_or_b32','v_xad_u32') and len(p)==4:
            args=[self.get(state,x) for x in p[1:]];result=[]
            for a,b,c in zip(*args):
                if any(x is None for x in (a,b,c)):result.append(None);continue
                if op=='v_or3_b32':r=a|b|c
                elif op=='v_add3_u32':r=a+b+c
                elif op=='v_lshl_or_b32':r=(a<<(b&31))|c
                elif op=='v_lshl_add_u32':r=(a<<(b&31))+c
                elif op=='v_xad_u32':r=(a^b)+c
                else:r=(a&b)|c
                result.append(r&MASK32)
            values=tuple(result)
        elif re.fullmatch(r'[sv]_(?:lshlrev|lshrrev|ashrrev|lshl|lshr|ashr)_[bi](?:32|64)',op) and len(p)==3:
            a=self.get(state,p[1],bits);b=self.get(state,p[2],bits);values=[]
            for x,y in zip(a,b):
                if x is None or y is None:values.append(None);continue
                value,amount=(y,x) if 'rev_' in op else (x,y);amount&=bits-1
                if 'ashr' in op:value=self.signed(value,bits)>>amount
                elif 'lshr' in op:value>>=amount
                else:value<<=amount
                values.append(value&((1<<bits)-1))
            values=tuple(values)
        elif op in ('v_bfe_u32','v_bfe_i32') and len(p)==4:
            args=[self.get(state,x) for x in p[1:]];values=[]
            for value,offset,width in zip(*args):
                if any(x is None for x in (value,offset,width)):values.append(None);continue
                # Restrict to the independently unambiguous field domain;
                # wider/overrunning encodings are unknown, not modulo-zero.
                if not (0<=offset<32 and 0<=width<32 and offset+width<=32):values.append(None);continue
                r=(value>>offset)&((1<<width)-1)
                if op.endswith('i32') and width and r&(1<<(width-1)):r-=1<<width
                values.append(r&MASK32)
            values=tuple(values)
        elif op in ('v_add_u32','v_add_nc_u32','s_add_u32','s_add_i32','v_sub_u32','s_sub_u32','s_sub_i32','v_mul_lo_u32','s_mul_i32') and len(p)==3:
            a=self.get(state,p[1]);b=self.get(state,p[2]);values=tuple(None if x is None or y is None else (x-y if '_sub_' in op else x*y if '_mul_' in op else x+y)&MASK32 for x,y in zip(a,b))
        if values is not None:
            self.put(state,dst,values,bits,vector)
            # Arithmetic SCC/carry side effects must not retain an old fact.
            if op.startswith('s_') and op not in ('s_mov_b32','s_mov_b64','s_movk_i32'):state.pop('scc',None)
        else:
            # Unknown predicated definitions preserve lanes known inactive.
            for reg in inst.defs:self.put(state,reg,self.unknown,vector=vector or inst.kind.startswith(('vmem','lds')))
            # An unsupported explicit special-register destination may not
            # appear in the generic register regex (e.g. exec_lo).
            if dst in ('exec_lo','exec_hi','vcc_lo','vcc_hi'):self.put(state,dst,self.unknown)
            if op.startswith('s_') and not op.startswith(('s_mov','s_load','s_nop')):state.pop('scc',None)

    @staticmethod
    def signed(value,bits=32):
        value&=(1<<bits)-1
        return value-(1<<bits) if value&(1<<(bits-1)) else value

    def binary(self,operation,a,b,bits):
        mask=(1<<bits)-1;out=[]
        for x,y in zip(a,b):
            if operation=='and' and (x==0 or y==0):out.append(0);continue
            if operation=='or' and (x==mask or y==mask):out.append(mask);continue
            if x is None or y is None:out.append(None);continue
            out.append({'and':lambda:x&y,'or':lambda:x|y,'xor':lambda:x^y,'andn2':lambda:x&~y,'orn2':lambda:x|~y}[operation]()&mask)
        return tuple(out)

    def join(self,states):
        if not states:return {}
        # Register tuples are immutable. A straight CFG edge does not require
        # rebuilding every register for every work-item in the workgroup.
        if len(states)==1:return {reg:value for reg,value in states[0].items() if value!=self.unknown}
        result={}
        common=set(states[0])
        for state in states[1:]:common.intersection_update(state)
        # Missing in one predecessor means unknown in every lane after the
        # meet, so only the intersection can retain any proved integer fact.
        for reg in common:
            merged=states[0][reg]
            for state in states[1:]:
                other=state[reg]
                if merged is other or merged==other:continue
                merged=tuple(a if a==b else None for a,b in zip(merged,other))
                if merged==self.unknown:break
            if merged!=self.unknown:result[reg]=merged
        return result


def native_lds_geometry(assembly, instructions, waves, wave_size=64):
    rows, _, proof = native_address_geometry(assembly, instructions, waves, wave_size, vmem=False)
    return rows, proof


def native_address_geometry(assembly,instructions,waves,wave_size=64, *, vmem=True, cfg=None):
    """Return only complete address proofs, keyed by native instruction index.

    System SGPR workgroup IDs are unknown: no pid0-only scene is silently
    treated as a full launch. The GFX9 code object's X-only work-item setup is
    required; incompatible/missing ABIs produce no native override.
    """
    if wave_size!=64 or not re.search(r'\.amdgcn_target\s+"[^"\n]*--gfx9\d+',assembly):return {},{},{'supported':False,'reason':'Not an emitted GFX9 Wave64 code object'}
    mode=re.search(r'\.amdhsa_system_vgpr_workitem_id\s+(\d+)',assembly)
    if mode is None or mode[1]!='0':return {},{},{'supported':False,'reason':'X-only native work-item ABI not proven'}
    from .lds_slice import address_instructions
    from .vmem_slice import address_operands, relative_geometry
    accesses = {inst.index: address for inst in instructions
                if vmem and (address := address_operands(inst)) is not None}
    if not accesses and not any(inst.kind in ('lds_load','lds_store') for inst in instructions):
        return {},{},{'supported':True,'fixed_point':None,'native_access_count':0,
                   'analysis_not_required':'No eligible native address obligation; not a computed CFG fixed point'}
    lanes = waves * 64
    slice = IntegerSlice(lanes)
    cfg = cfg or build_cfg(instructions)
    if not cfg.blocks:return {},{},{'supported':True,'fixed_point':True,'native_access_count':0}
    relevant=address_instructions(cfg, accesses)
    seed={'v0':tuple(range(lanes)),'exec':(MASK64,)*lanes};incoming={};outgoing={};queue=deque([0]);queued={0};steps=0;limit=max(64,len(cfg.blocks)*(lanes+8))
    while queue:
        block=queue.popleft();queued.discard(block);parents=[outgoing[p] for p in cfg.blocks[block].predecessors if p in outgoing]
        if block==0:parents.insert(0,seed)
        if not parents:continue
        state=slice.join(parents)
        if incoming.get(block)==state:continue
        incoming[block]=dict(state)
        for inst in cfg.blocks[block].instructions:
            if inst.index in relevant:slice.apply(state,inst)
        if outgoing.get(block)!=state:
            outgoing[block]=dict(state)
            for successor in cfg.blocks[block].successors:
                if successor not in queued:queue.append(successor);queued.add(successor)
        steps+=1
        if steps>limit:return {},{},{'supported':True,'fixed_point':False,'reason':'Conservative CFG state did not converge; no preliminary addresses exposed'}
    rows, vmem_rows = {}, {}
    for block,state in incoming.items():
        state=dict(state)
        for inst in cfg.blocks[block].instructions:
            if inst.kind in ('lds_load','lds_store'):
                p=operands(inst.operands);address_operand=p[0] if inst.kind=='lds_store' else p[1] if len(p)>1 else ''
                base=slice.get(state,address_operand);enabled=slice.enabled(state);possible=[x is not False for x in enabled]
                offset=re.search(r'\boffset:(0x[0-9a-fA-F]+|\d+)',inst.operands);offset=int(offset[1],0) if offset else 0
                if all(x is not None for x,active in zip(base,possible) if active):
                    dual=re.fullmatch(r'ds_(read|write)2(st64)?_b(32|64)',inst.opcode)
                    widths=[inst.width];offsets=[offset]
                    if dual:
                        width=int(dual[3])//8;scale=width*(64 if dual[2] else 1)
                        offsets=[]
                        for index in (0,1):
                            immediate=re.search(r'\boffset'+str(index)+r':(0x[0-9a-fA-F]+|\d+)',inst.operands)
                            offsets.append((int(immediate[1],0) if immediate else 0)*scale)
                        widths=[width,width]
                    segments=[]
                    for width,displacement in zip(widths,offsets):
                        values=[None if x is None else (x+displacement)&MASK32 for x in base]
                        access=Access(inst.kind,width,'native_LDS',values,possible,inst.block,'','actual emitted native integer address slice',unknown_control=any(x is None for x in enabled),source_location=inst.source_location)
                        segments.append(access.geometry())
                    row=segments[0] if not dual else dict(kind=inst.kind,width=inst.width,base='native_LDS',lds_segments=segments,dual_byte_offsets=offsets)
                    row.update(source='Emitted GFX9 native integer register/CFG address slice',native_instruction_index=inst.index,native_opcode=inst.opcode,native_exec_unknown_lanes=sum(x is None for x in enabled),bank_address_only=True,abi_evidence='amdhsa_system_vgpr_workitem_id=0; GFX9 Wave64',fixed_point_proven=True)
                    rows[inst.index]=row
            if inst.index in accesses:
                result = relative_geometry(inst, accesses[inst.index], slice, state)
                if result is not None:
                    vmem_rows[inst.index] = result
            if inst.index in relevant:slice.apply(state,inst)
    return rows,vmem_rows,{'supported':True,'fixed_point':True,'iterations':steps,'native_access_count':len(rows),
                 'native_relative_vmem_count':len(vmem_rows),
                 'address_slice_instructions':len(relevant),'native_instruction_count':len(instructions),
                 'conditional_paths':'All native scalar branch successors possible; no operator-data branch outcomes assumed','dual_offset_accesses':'Two element-scaled offsets; st64 multiplies each offset by 64; never contiguous-width geometry'}
