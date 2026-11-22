"""Structural IR/ISA extraction; all features come from lowered artifacts.
No operator-name dispatch or outcome labels are used here.
"""
from dataclasses import dataclass,field,asdict
from collections import Counter,defaultdict
import re,json,math
from .safety import allowed_path,sha256,load_json,project_metadata
from ...core.hardware_contract import GFX936

OP_RE=re.compile(r'^\s*((?:s|v|ds|buffer|global|flat|scratch)_[A-Za-z0-9_]+)\s*(.*)$')
REG_RE=re.compile(r'(?<!\w)([sv])(?:\[(\d+):(\d+)\]|(\d+))(?!\w)|\b(vcc|exec|scc|m0)\b')
LAYOUT_RE=re.compile(r'^(#[\w.]+)\s*=\s*(#.*)$',re.M)
SSA_RE=re.compile(r'%[-\w.$]+')

@dataclass
class Instruction:
    index:int
    opcode:str
    operands:str
    block:str
    defs:tuple=()
    uses:tuple=()
    deps:tuple=()
    kind:str='valu'
    width:int=0
    loop_weight:float=1.0
    source_location:tuple=()
    smem_scene:str=""
    def as_dict(self):return asdict(self)

@dataclass
class Kernel:
    metadata:dict
    resources:dict
    layouts:dict
    arguments:list
    loops:list
    instructions:list
    blocks:dict
    hashes:dict
    paths:dict
    warnings:list=field(default_factory=list)
    def summary(self):
        return {'metadata':{k:v for k,v in self.metadata.items() if k!='name'},'resources':self.resources,'layouts':self.layouts,'arguments':self.arguments,'loops':self.loops,'instruction_counts':dict(Counter(i.opcode for i in self.instructions)),'hashes':self.hashes,'warnings':self.warnings}

def registers(text):
    out=[]
    for m in REG_RE.finditer(text):
        if m.group(5):out.append(m.group(5))
        elif m.group(2):out.extend(m.group(1)+str(i) for i in range(int(m.group(2)),int(m.group(3))+1))
        else:out.append(m.group(1)+m.group(4))
    return tuple(dict.fromkeys(out))

def normalize_opcode(op):
    return re.sub(r'_(?:e32|e64)$','',op)

def classify(op,operands):
    op=normalize_opcode(op)
    if 'mmac' in op or 'mfma' in op:return 'matrix',0
    if op=='s_barrier':return 'barrier',0
    if op.startswith('s_waitcnt'):return 'wait',0
    if op.startswith('s_mem') and ('time' in op or 'realtime' in op):return 'instrumentation',0
    if op in ('ds_bpermute_b32','ds_permute_b32','ds_swizzle_b32') or 'dpp' in op or any(x in operands for x in ('quad_perm','row_shl','row_shr','row_bcast','row_ror','row_mirror')):return 'shuffle',4
    if op.startswith('ds_'):
        width=16 if 'b128' in op else 12 if 'b96' in op else 8 if 'b64' in op else 2 if 'u16' in op or 'b16' in op or 'i16' in op else 1 if 'u8' in op or 'b8' in op or 'i8' in op else 4
        if 'read2' in op or 'write2' in op:width*=2
        return ('lds_atomic' if any(x in op for x in ('add_','inc_','min_','max_','atomic')) else 'lds_store' if 'write' in op else 'lds_load'),width
    if op.startswith(('buffer_','global_','flat_','scratch_')) and any(x in op for x in ('load','store','atomic')):
        width=16 if 'dwordx4' in op else 12 if 'dwordx3' in op else 8 if 'dwordx2' in op else 2 if ('short' in op or 'ushort' in op) else 1 if ('byte' in op or 'ubyte' in op) else 4
        kind='atomic' if 'atomic' in op else 'vmem_load' if 'load' in op else 'vmem_store'
        if op.startswith('scratch_') or 'Folded Spill' in operands or 'Folded Reload' in operands:kind='scratch_load' if 'load' in op else 'scratch_store'
        return kind,width
    smem=re.fullmatch(r's_load_dword(?:x(2|4|8|16))?',op)
    if smem:return 'smem_load',4*int(smem[1] or 1)
    if op.startswith('s_'):
        return ('control' if any(x in op for x in ('branch','endpgm','setpc','swappc')) else 'salu'),0
    if any(x in op for x in ('exp_','log_','rcp_','rsq_','sqrt_','sin_','cos_','div_')):return 'sfu',0
    if op.startswith('v_cvt_') or 'pack' in op or 'perm' in op:return 'conversion',0
    return 'valu',0

def parse_layouts(text):
    out={}
    for name,raw in LAYOUT_RE.findall(text):
        fields={}
        for key,vals in re.findall(r'(\w+)\s*=\s*\[([^\]]*)\]',raw):
            try:fields[key]=[int(x) for x in vals.split(',') if x.strip()]
            except ValueError:pass
        out[name]={'kind':raw.split('<')[0].split('.')[-1],'fields':fields,'raw':raw}
    return out

def parse_arguments(ttgir):
    m=re.search(r'tt\.func\s+(?:public\s+)?@[\w.$]+\((.*?)\)\s*(?:attributes|\{)',ttgir,re.S)
    if not m:return []
    return [{'name':name.lstrip('%'),'type':typ,'alignment':int(align or 1)} for name,typ,align in re.findall(r'(%[-\w.$]+)\s*:\s*(!tt\.ptr<[^>]+>|[if]\d+)(?:\s*\{[^}]*tt\.divisibility\s*=\s*(\d+)[^}]*\})?',m.group(1))]

def scalar_values(ttgir,sizes):
    vals={'%'+k:int(v) for k,v in sizes.items() if isinstance(v,(int,float)) and int(v)==v}
    # Named lowered arguments are matched case-insensitively, not by operator.
    aliases={k.lower():v for k,v in vals.items()}
    for line in ttgir.splitlines():
        m=re.search(r'(%[-\w.$]+)\s*=\s*arith.constant\s+(-?\d+)\s*:\s*i\d+',line)
        if m:vals[m.group(1)]=int(m.group(2));continue
        m=re.search(r'(%[-\w.$]+)\s*=\s*arith\.(addi|subi|muli|divsi|divui|ceildivsi|ceildivui|maxsi|maxui|minsi|minui)\s+(%[-\w.$]+),\s*(%[-\w.$]+)',line)
        if m:
            name,op,a,b=m.groups();a=vals.get(a,aliases.get(a.lower()));b=vals.get(b,aliases.get(b.lower()))
            if a is None or b is None:continue
            try:
                vals[name]={'addi':lambda:a+b,'subi':lambda:a-b,'muli':lambda:a*b,'divsi':lambda:a//b,'divui':lambda:a//b,'ceildivsi':lambda:(a+b-1)//b,'ceildivui':lambda:(a+b-1)//b,'maxsi':lambda:max(a,b),'maxui':lambda:max(a,b),'minsi':lambda:min(a,b),'minui':lambda:min(a,b)}[op]()
            except ZeroDivisionError:pass
    return vals

def debug_locations(ttgir):
    raw=dict(re.findall(r'^(#loc[\w]*)\s*=\s*(.*)$',ttgir,re.M));cache={}
    def resolve(name,seen=None):
        if name in cache:return cache[name]
        seen=set() if seen is None else set(seen)
        if name in seen:return None
        seen.add(name);s=raw.get(name,'')
        m=re.search(r'loc\("([^"\n]+)":(\d+):(\d+)\)',s)
        if m:cache[name]=(m.group(1),int(m.group(2)),int(m.group(3)));return cache[name]
        for other in re.findall(r'#loc[\w]*',s):
            value=resolve(other,seen)
            if value:cache[name]=value;return value
        return None
    return {name:resolve(name) for name in raw}

def region_end(text,start):
    opening=text.find('{',start)
    if opening<0:return None
    depth=0;quoted=False;escape=False
    for i in range(opening,len(text)):
        ch=text[i]
        if quoted:
            if escape:escape=False
            elif ch=='\\':escape=True
            elif ch=='"':quoted=False
        elif ch=='"':quoted=True
        elif ch=='{':depth+=1
        elif ch=='}':
            depth-=1
            if depth==0:return i
    return None

def parse_loops(ttgir,sizes,constant_arguments=None,grid=()):
    vals=scalar_values(ttgir,sizes);rows=[];locations=debug_locations(ttgir)
    initialized_counts={}
    if constant_arguments and grid:
        from ..ttgir.ttgir_ir import Reader,Evaluator
        from ..static_memory import StaticMemory,uniform_trip_count
        from ..grid_domain import coordinates
        program=Reader(ttgir).read()
        evaluator=Evaluator(program,sizes,coordinates(None,grid),grid,static_memory=StaticMemory(constant_arguments))
        for operation in program.operations:
            if operation.opcode=='scf.for':
                count,proof=uniform_trip_count(evaluator,operation)
                if count is not None:initialized_counts[operation.source_line]=(count,proof)
    for m in re.finditer(r'scf\.for\s+(%[-\w.$]+)\s*=\s*(%[-\w.$]+)\s+to\s+(%[-\w.$]+)\s+step\s+(%[-\w.$]+)',ttgir):
        iv,start,end,step=m.groups();v=[vals.get(x) for x in (start,end,step)]
        count=max(0,math.ceil((v[1]-v[0])/v[2])) if all(x is not None for x in v) and v[2]>0 else None
        initializer_proof=initialized_counts.get(ttgir.count('\n',0,m.start())+1)
        if count is None and initializer_proof is not None:count=initializer_proof[0]
        close=region_end(ttgir,m.end());token=re.search(r'\s*loc\((#loc[\w]*)\)',ttgir[close+1:close+120]) if close is not None else None
        source=locations.get(token.group(1)) if token else None
        rows.append({'iv':iv,'start':start,'end':end,'step':step,'trip_count':count,'values':v,'source_offset':m.start(),'region_end':close,'source_location':source,
                     'initializer_count_proof':initializer_proof[1]['source'] if initializer_proof else None})
    return rows

def parse_resources(asm,metadata):
    fields={'vgpr':r'(?:\.amdhsa_next_free_vgpr\s+|\.vgpr_count:\s*)(\d+)','sgpr':r'(?:\.amdhsa_next_free_sgpr\s+|\.sgpr_count:\s*)(\d+)','private_bytes':r'(?:\.amdhsa_private_segment_fixed_size\s+|\.private_segment_fixed_size:\s*)(\d+)','fixed_lds_bytes':r'(?:\.amdhsa_group_segment_fixed_size\s+|\.group_segment_fixed_size:\s*)(\d+)','wavefront_size':r'\.wavefront_size:\s*(\d+)','max_workgroup_size':r'\.max_flat_workgroup_size:\s*(\d+)'}
    d={k:max([int(x) for x in re.findall(regex,asm)] or [0]) for k,regex in fields.items()}
    d['shared_bytes']=int(metadata.get('shared',d['fixed_lds_bytes']) or 0)
    d['wavefront_size']=int(metadata.get('warp_size',d['wavefront_size'] or 64))
    d['num_waves']=int(metadata.get('num_warps',1))
    return d

def parse_assembly(text,loops):
    out=[];blocks=defaultdict(list);block='entry';last={};memory={'vmem':[],'lgkm':[]};gate=[]
    labels={};branches=[];files={};location=()
    for line in text.splitlines():
        file_match=re.match(r'\s*\.file\s+(\d+)\s+"([^"]+)"(?:\s+"([^"]+)")?',line)
        if file_match:
            n,a,b=file_match.groups();files[int(n)]=str(__import__('pathlib').Path(a)/(b or '')) if b else a
        loc_match=re.match(r'\s*\.loc\s+(\d+)\s+(\d+)\s+(\d+)',line)
        if loc_match:
            n,l,c=map(int,loc_match.groups());location=(files.get(n,''),l,c) if l else ()
        lm=re.match(r'^\s*(\.LBB[\w_]+):',line)
        if lm:block=lm.group(1);labels[block]=len(out);continue
        m=OP_RE.match(line)
        if not m:continue
        op,operands=m.groups();op=normalize_opcode(op)
        if op.startswith('s_cbranch') or op=='s_branch':
            dest=re.search(r'\.LBB[\w_]+',operands)
            if dest:branches.append((len(out),dest.group(0)))
        kind,width=classify(op,operands)
        regs=registers(operands)
        defs=()
        if kind not in ('vmem_store','scratch_store','lds_store','atomic','lds_atomic','barrier','wait','control','instrumentation'):
            first=operands.split(',',1)[0];defs=registers(first)
        uses=registers(operands.split(',',1)[1]) if defs and ',' in operands else regs
        if kind=='lds_atomic' and 'rtn' in op:
            defs=registers(operands.split(',',1)[0]);uses=registers(operands.split(',',1)[1])
        if kind=='atomic' and re.search(r'\bglc\b',operands):
            defs=registers(operands.split(',',1)[0]);uses=regs
        if op.startswith('v_div_scale_'):
            pieces=operands.split(',',2)
            if len(pieces)==3:defs=registers(pieces[0])+registers(pieces[1]);uses=registers(pieces[2])
        if op.startswith('v_div_fmas_'):uses=tuple(dict.fromkeys(uses+('vcc',)))
        if op.startswith('v_cmp'):
            parts=operands.split(',')
            # VOPC's destination can be implicit; VOP3 can target an SGPR
            # pair instead of VCC. CMPX additionally updates EXEC.
            explicit=registers(parts[0]) if len(parts)>=3 else ()
            defs=explicit or ('vcc',)
            uses=registers(','.join(parts[1:] if explicit else parts))
            if op.startswith('v_cmpx'):
                defs+=('exec',)
        if op=='v_cndmask_b32' and len(operands.split(','))==3:
            uses=tuple(dict.fromkeys(uses+('vcc',)))
        if re.fullmatch(r'v_(?:addc?|subb?|subrev|subbrev)_co_u32',op):
            parts=operands.split(',')
            if len(parts)>=4:
                defs=tuple(dict.fromkeys(registers(parts[0])+registers(parts[1])))
                uses=registers(','.join(parts[2:]))
        if re.fullmatch(r's_(?:add|sub)_[iu]32|s_(?:and|or|xor|andn2|orn2)_b(?:32|64)',op):
            defs=tuple(dict.fromkeys(defs+('scc',)))
        if op.startswith('s_cmp'):defs=('scc',);uses=regs
        if op=='s_addk_i32':uses=tuple(dict.fromkeys(uses+defs));defs=tuple(dict.fromkeys(defs+('scc',)))
        if op.startswith(('v_mac_','v_fmac_')):uses=tuple(dict.fromkeys(uses+defs))
        if 'saveexec' in op:defs=tuple(dict.fromkeys(defs+('exec',)));uses=tuple(dict.fromkeys(uses+('exec',)))
        if op.startswith('s_cbranch_scc'):uses=uses+('scc',)
        if op.startswith('s_cbranch_exec'):uses=uses+('exec',)
        if op.startswith('s_cbranch_vcc'):uses=uses+('vcc',)
        if op.startswith(('v_','ds_','buffer_','global_','flat_','scratch_')):uses=tuple(dict.fromkeys(uses+('exec',)))
        deps=set(gate)
        deps.update(last[r] for r in uses+defs if r in last)
        if kind=='wait':
            for family,token in (('vmem','vmcnt'),('lgkm','lgkmcnt')):
                match=re.search(r'\b'+token+r'\((\d+)\)',operands)
                if match:
                    keep=min(GFX936.counter_limit(family),int(match[1]))
                    pending=memory[family]
                    drain=max(0,len(pending)-keep)
                    deps.update(pending[:drain]);memory[family]=pending[drain:]
            if operands.strip()=='0':
                deps.update(memory['vmem']);memory['vmem']=[]
                deps.update(memory['lgkm']);memory['lgkm']=[]
        if kind=='barrier':
            deps.update(memory['lgkm']);gate=[len(out)];memory['lgkm']=[]
        inst=Instruction(len(out),op,operands,block,defs,uses,tuple(sorted(deps)),kind,width,source_location=location)
        out.append(inst);blocks[block].append(inst.index)
        for r in defs:last[r]=inst.index
        if kind.startswith('vmem') or kind.startswith('scratch') or kind=='atomic':memory['vmem'].append(inst.index)
        if kind.startswith(('lds','smem')) or (kind=='shuffle' and op.startswith('ds_')):memory['lgkm'].append(inst.index)
    intervals=sorted(set((labels[dest],idx) for idx,dest in branches if dest in labels and labels[dest]<=idx),key=lambda x:(x[0],-x[1]))
    if loops and out:
        from .cfg import build_cfg
        graph=build_cfg(out)
        source_loops={}
        for row in loops:
            loc=row.get('source_location')
            if loc:source_loops.setdefault((__import__('pathlib').Path(loc[0]).name,loc[1]),[]).append(row)
        matches=[]
        for latch,header in graph.backedges:
            inst=graph.blocks[latch].instructions[-1]
            loc=inst.source_location
            candidates=source_loops.get((__import__('pathlib').Path(loc[0]).name,loc[1]),[]) if loc else []
            counts={row.get('trip_count') for row in candidates}
            count=next(iter(counts)) if len(counts)==1 and None not in counts else None
            carried=next((row for row in graph.loop_carried if row['header']==header and row['latch']==latch),None)
            if carried:matches.append((set(carried['blocks']),count))
        for n,(nodes,count) in enumerate(matches):
            if count is None:continue
            # Conditional child loops have independent invocation counts. Do
            # not multiply matrix-body work by a group-scanning trip count.
            children=set().union(*(other for j,(other,_) in enumerate(matches) if j!=n and other<nodes)) if matches else set()
            for node in nodes-children:
                for inst in graph.blocks[node].instructions:inst.loop_weight*=max(count,0)
    return out,dict(blocks),intervals

def native_entry_body(assembly):
    kernels=re.findall(r'\.amdhsa_kernel\s+([^\s]+)',assembly)
    functions=list(re.finditer(r'\.type\s+([^\s,]+)\s*,\s*@function',assembly))
    if len(kernels)==1 and functions:
        symbol=kernels[0]
        for n,m in enumerate(functions):
            if m.group(1)==symbol:
                return assembly[m.end():functions[n+1].start() if n+1<len(functions) else len(assembly)],[]
        return assembly,['Entry descriptor has no matching function body.']
    if len(functions)>1:return assembly,['Multiple native functions require callgraph-aware expansion before final validation.']
    return assembly,[]

def kernel_metadata(record):
    """Read compiler identity without constructing a native instruction graph."""
    return (project_metadata(load_json(record['metadata'])) if record.get('metadata')
            else project_metadata(record.get('compiler_metadata',{})))


def extract_kernel(record,instance=None,grid=()):
    instance=instance or {};paths={k:str(allowed_path(v)) for k,v in record.items() if k in ('ttgir','llir','amdgcn','metadata') and v}
    tt=allowed_path(paths['ttgir']).read_text() if paths.get('ttgir') else ''
    asm=allowed_path(paths['amdgcn']).read_text() if paths.get('amdgcn') else ''
    metadata=kernel_metadata(record)
    # The record may contain only explicitly projected compiler-generated metadata.
    sizes=instance.get('sizes',{})
    args=parse_arguments(tt);loops=parse_loops(tt,sizes,instance.get('constant_arguments'),grid);native,entry_warnings=native_entry_body(asm);ins,blocks,intervals=parse_assembly(native,loops)
    resources=parse_resources(asm,metadata)
    if 'num_warps' not in metadata:
        m=re.search(r'"ttg.num-warps"\s*=\s*(\d+)',tt)
        if m:resources['num_waves']=int(m.group(1))
    warnings=list(entry_warnings)
    if any(x['trip_count'] is None for x in loops):warnings.append('Symbolic loop bounds retained; unresolved repetitions are not silently recovered from filenames.')
    if intervals and len(intervals)>len(loops):warnings.append('Additional native control-flow backedges require dynamic-bound analysis.')
    return Kernel(metadata,resources,parse_layouts(tt),args,loops,ins,blocks,{k:sha256(v) for k,v in paths.items()},paths,warnings)
