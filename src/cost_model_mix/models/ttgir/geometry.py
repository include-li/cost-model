"""Symbolic lane address analysis from LLVM IR.
Loaded indices remain symbolic. Equal loads and affine offsets preserve groups,
so gather coalescing need not assume that every runtime address is unknowable.
"""
from dataclasses import dataclass,field
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import re,math,hashlib
@dataclass(frozen=True)
class Expr:
    const:int=0
    terms:tuple=()
    @staticmethod
    def symbol(name):
        # Hash-cons opaque expressions: preserve equality without recursively
        # embedding entire SSA trees in every lane value (exponential growth).
        return _symbol_expr(name)
    def plus(self,other):
        other=expression(other);d=defaultdict(int,self.terms)
        for k,v in other.terms:d[k]+=v
        const=self.const+other.const;terms=tuple(sorted((k,v) for k,v in d.items() if v))
        return _constant_expr(const) if type(const) is int and not terms else Expr(const,terms)
    def times(self,n):
        const=self.const*n;terms=tuple((k,v*n) for k,v in self.terms if v*n)
        return _constant_expr(const) if type(const) is int and not terms else Expr(const,terms)
    def known(self):return self.const if not self.terms else None
    def __hash__(self):
        value=self.__dict__.get('_exact_hash')
        if value is None:
            value=hash((self.const,self.terms));object.__setattr__(self,'_exact_hash',value)
        return value
    def key(self):
        value=self.__dict__.get('_exact_key')
        if value is None:
            value=repr((self.const,self.terms));object.__setattr__(self,'_exact_key',value)
        return value

@lru_cache(maxsize=65536)
def _symbol_expr(name):
    if len(name)>160:
        prefix=name.split(':',1)[0]
        name=prefix+':sha256:'+hashlib.sha256(name.encode()).hexdigest()
    return Expr(0,((name,1),))

@lru_cache(maxsize=16384,typed=True)
def _constant_expr(value):return Expr(value)

def expression(value):return value if isinstance(value,Expr) else _constant_expr(int(value))
def size_of(typ):
    typ=typ.strip()
    compact=re.fullmatch(r'v(\d+)(i\d+|f\d+|bf16)',typ)
    if compact:
        scalar=compact.group(2)
        width=2 if scalar=='bf16' else max(1,int(scalar[1:])//8)
        return int(compact.group(1))*width
    if typ.startswith('ptr'):return 8
    v=re.match(r'<(\d+) x (.+)>',typ)
    if v:return int(v.group(1))*size_of(v.group(2))
    a=re.match(r'\[(\d+) x (.+)\]',typ)
    if a:return int(a.group(1))*size_of(a.group(2))
    if typ in ('half','bfloat'):return 2
    if typ=='float':return 4
    if typ=='double':return 8
    m=re.match(r'i(\d+)',typ)
    return max(1,int(m.group(1))//8) if m else 1
@dataclass
class Access:
    kind:str
    width:int
    base:str
    offsets:list
    active:list
    block:str
    value:str
    provenance:str
    issued:list=field(default_factory=list)
    def geometry(self,wave_size=64,line_size=64,include_lds_offsets=True):
        waves=[]
        for start in range(0,len(self.offsets),wave_size):
            groups=defaultdict(set);active=0;unknown=0;minimum=None
            phases=[defaultdict(set) for _ in range(0,wave_size,32)];phase_unknown=[0]*len(phases)
            offsets=self.offsets[start:start+wave_size];enabled_lanes=self.active[start:start+wave_size]
            for lane,(off,enabled) in enumerate(zip(offsets,enabled_lanes)):
                e=expression(off) if off is not None else None
                if e is not None:minimum=e.const if minimum is None else min(minimum,e.const)
                if not enabled:continue
                active+=1
                half=lane//32
                if e is None:unknown+=1;phase_unknown[half]+=1;continue
                # Symbolic groups are distinct unless static equality proves sharing.
                group=e.terms
                first=e.const//line_size;last=(e.const+self.width-1)//line_size
                groups[group].add(first);phases[half][group].add(first)
                if last!=first:groups[group].add(last);phases[half][group].add(last)
            for off in offsets[len(enabled_lanes):]:
                if off is not None:
                    value=expression(off).const;minimum=value if minimum is None else min(minimum,value)
            lines=sum(len(x) for x in groups.values())+unknown
            phase_lines=sum(sum(len(v) for v in phase.values())+count for phase,count in zip(phases,phase_unknown))
            if wave_size%32:
                # Preserve the legacy custom-wave API; gfx936 always takes
                # the combined 64-lane pass above.
                phase_lines=0
                for half in range(0,wave_size,32):
                    phase=defaultdict(set);missing=0
                    for off,on in zip(self.offsets[start+half:start+half+32],self.active[start+half:start+half+32]):
                        if not on:continue
                        if off is None:missing+=1;continue
                        value=expression(off)
                        for byte in (value.const,value.const+self.width-1):phase[value.terms].add(byte//line_size)
                    phase_lines+=sum(len(v) for v in phase.values())+missing
            waves.append({'active_lanes':active,'lines':lines,'phase32_lines':phase_lines,'groups':len(groups),'unknown_lanes':unknown,'offset_min':minimum if minimum is not None else 0})
        result={'waves':waves,'base':self.base,'width':self.width,'kind':self.kind,'source':'LLVM SSA symbolic lane addresses','unknown_control':any(x is None for x in self.active)}
        if self.issued:
            result['issued_waves']=sum(any(self.issued[i:i+wave_size]) for i in range(0,len(self.issued),wave_size))
            result['out_of_bounds_lanes']=sum(bool(i) and not bool(a) for i,a in zip(self.issued,self.active))
        if self.kind.startswith('lds') and include_lds_offsets:
            result['lds_lane_offsets']=[{'constant':expression(x).const,'symbol_group':hashlib.sha256(repr(expression(x).terms).encode()).hexdigest()[:20],'symbolic':bool(expression(x).terms),'bank_terms':[(hashlib.sha256(k.encode()).hexdigest()[:20],v%128) for k,v in expression(x).terms if v%128], 'active':bool(en)} if x is not None else {'unknown':True,'active':bool(en)} for x,en in zip(self.offsets,self.active)]
        return result
SSA=r'%[-\w.$]+'
class LaneAnalyzer:
    def __init__(self,text,num_waves=1,sizes=None,program_ids=None):
        self.text=text;self.n=num_waves*64;self.sizes=sizes or {};self.pid=program_ids or (0,0,0)
        self.values={};self.definitions={};self.roots={};self.accesses=[];self.memory={};self.buffer_descriptors={};self.warnings=[]
        self.current_block='entry';self.current_mask=[True]*self.n;self.incoming={}
        self.arg_names=[];self._parse_signature()

    def broadcast(self,v):return [v]*self.n
    def _parse_signature(self):
        m=re.search(r'define\b.*?@[-\w.$]+\((.*?)\)\s*(?:local_unnamed_addr|#\d+|\{)',self.text,re.S)
        if not m:return
        for segment in m.group(1).split(','):
            syms=re.findall(SSA,segment)
            if not syms:continue
            name=syms[-1];self.arg_names.append(name)
            if 'ptr' in segment:
                self.values[name]=self.broadcast(Expr.symbol('ptr:'+name));self.roots[name]={name}
            elif name.lstrip('%') in self.sizes:self.values[name]=self.broadcast(Expr(int(self.sizes[name.lstrip('%')])) )
            else:self.values[name]=self.broadcast(Expr.symbol('arg:'+name))

    def value(self,token):
        token=token.strip()
        syms=re.findall(SSA,token)
        if syms:return self.values.get(syms[-1],self.broadcast(Expr.symbol('ssa:'+syms[-1])))
        if token in ('true','false'):return self.broadcast(token=='true')
        m=re.search(r'(?:^|\s)(-?\d+)\s*$',token)
        if m:return self.broadcast(Expr(int(m.group(1))))
        return self.broadcast(Expr.symbol('literal:'+token))

    def binary(self,op,a,b):
        out=[]
        for x,y in zip(a,b):
            x=expression(x) if x is not None else Expr.symbol('unknown-x');y=expression(y) if y is not None else Expr.symbol('unknown-y')
            xv=x.known();yv=y.known()
            if op=='add':z=x.plus(y)
            elif op=='sub':z=x.plus(y.times(-1))
            elif op=='mul' and xv is not None:z=y.times(xv)
            elif op=='mul' and yv is not None:z=x.times(yv)
            elif op=='shl' and yv is not None:z=x.times(1<<yv)
            elif op in ('udiv','sdiv','lshr','ashr') and yv is not None and yv>=0:
                d=(1<<yv) if op in ('lshr','ashr') else yv
                if d and all(v%d==0 for _,v in x.terms):z=Expr(x.const//d,tuple((k,v//d) for k,v in x.terms))
                else:z=Expr.symbol(op+':'+x.key()+':'+y.key())
            elif op in ('and','or','xor','urem','srem') and xv is not None and yv is not None:
                try:z=Expr({'and':lambda:xv&yv,'or':lambda:xv|yv,'xor':lambda:xv^yv,'urem':lambda:xv%yv,'srem':lambda:xv%yv}[op]())
                except ZeroDivisionError:z=Expr.symbol('invalid-remainder')
            elif op=='and' and yv is not None and yv>=0 and yv&(yv+1)==0 and all(v%(yv+1)==0 for _,v in x.terms):z=Expr(x.const&yv)
            elif op in ('urem','srem') and yv and all(v%yv==0 for _,v in x.terms):z=Expr(x.const%yv)
            else:z=Expr.symbol(op+':'+x.key()+':'+y.key())
            out.append(z)
        return out

    def compare(self,pred,a,b):
        out=[]
        for x,y in zip(a,b):
            if isinstance(x,Expr) and isinstance(y,Expr):
                d=x.plus(y.times(-1));v=d.known()
                if v is not None:
                    out.append({'eq':v==0,'ne':v!=0,'slt':v<0,'ult':v<0,'sle':v<=0,'ule':v<=0,'sgt':v>0,'ugt':v>0,'sge':v>=0,'uge':v>=0}.get(pred));continue
            out.append(None)
        return out

    def root(self,token):
        syms=re.findall(SSA,token);seen=set();roots=set()
        def walk(s):
            if s in seen:return
            seen.add(s)
            if s in self.roots:roots.update(self.roots[s]);return
            for x in self.definitions.get(s,[]):walk(x)
        for s in syms:walk(s)
        return sorted(roots)[0] if roots else 'unknown:'+str(syms[:1])

    def active(self):return [False if x is False else True for x in self.current_mask]
    def record_access(self,kind,width,base,offsets,value,source):
        # Remove pointer base symbol; retain runtime index symbols/group equality.
        cleaned=[]
        for x in offsets:
            if x is None:cleaned.append(None);continue
            e=expression(x);cleaned.append(Expr(e.const,tuple((k,v) for k,v in e.terms if not k.startswith('ptr:'))))
        a=Access(kind,width,base,cleaned,self.active(),self.current_block,value,source);self.accesses.append(a);return a

    def buffer_call(self,text,dst):
        m=re.search(r'@llvm\.amdgcn\.(raw|struct)\.(?:ptr\.)?buffer\.(load|store)\.([\w]+)\(',text)
        if not m:return False
        form,operation,typ=m.groups();start=m.end();depth=0;current='';args=[]
        for ch in text[start:]:
            if ch in '<[(':depth+=1
            elif ch in '>])':
                if ch==')' and depth==0:
                    args.append(current.strip());break
                depth-=1
            if ch==',' and depth==0:args.append(current.strip());current=''
            else:current+=ch
        desc_i=0 if operation=='load' else 1
        offset_i=desc_i+(2 if form=='struct' else 1)
        if len(args)<=offset_i:return False
        desc=args[desc_i];offsets=self.value(args[offset_i])
        if len(args)>offset_i+1:offsets=self.binary('add',offsets,self.value(args[offset_i+1]))
        a=self.record_access('vmem_'+operation,size_of(typ),self.root(desc),offsets,dst,text)
        a.issued=list(a.active)
        desc_symbols=re.findall(SSA,desc)
        bound=self.buffer_descriptors.get(desc_symbols[-1],{}).get('bound') if desc_symbols else None
        if bound is not None:
            # AMD raw-buffer offsets are unsigned32. The lowered masked load
            # selects 0x80000000 against a descriptor range of 0x7ffffffe.
            # That lane produces no memory transaction, although the opcode
            # still issues if EXEC is nonempty.
            a.active=[en and not (expression(off).known() is not None and (expression(off).known() & 0xffffffff)+a.width>bound) for off,en in zip(a.offsets,a.active)]
        if operation=='load':self.values[dst]=[Expr.symbol('load:'+a.base+':'+expression(x).key()) if en else Expr(0) for x,en in zip(a.offsets,a.active)]
        return True

    def run(self):
        for raw in self.text.splitlines():
            line=raw.strip();label=re.match(r'^([-\w.$]+):',line)
            if label:
                self.current_block=label.group(1)
                if self.current_block in self.incoming:self.current_mask=self.incoming[self.current_block]
                continue
            if line.startswith('br i1'):
                m=re.match(r'br i1 ('+SSA+r'), label %([-\w.$]+), label %([-\w.$]+)',line)
                if m:
                    cond,t,f=m.groups();vals=self.values.get(cond,[None]*self.n)
                    for dest,taken in ((t,True),(f,False)):
                        mask=[enabled and (not isinstance(v,bool) or v==taken) for enabled,v in zip(self.active(),vals)]
                        prev=self.incoming.get(dest,[False]*self.n);self.incoming[dest]=[a or b for a,b in zip(prev,mask)]
                continue
            if line.startswith('br label'):
                m=re.match(r'br label %([-\w.$]+)',line)
                if m:self.incoming[m.group(1)]=list(self.current_mask)
                continue
            m=re.match(r'('+SSA+r')\s*=\s*(.+)',line)
            if not m:
                if self.buffer_call(line,None):continue
                st=re.match(r'store\s+(.+?)\s+('+SSA+r'|-?\d+),\s+ptr(?:\s+addrspace\((\d+)\))?\s+('+SSA+r')',line)
                if st:
                    typ,val,space,ptr=st.groups();offs=self.value(ptr);base=self.root(ptr);a=self.record_access('lds_store' if space=='3' else 'vmem_store',size_of(typ),base,offs,val,line)
                    if space=='3':
                        for addr,v,en in zip(a.offsets,self.value(val),a.active):
                            if en:self.memory[(base,expression(addr).key())]=v
                continue
            dst,rhs=m.groups();self.definitions[dst]=re.findall(SSA,rhs)
            if '@llvm.amdgcn.workitem.id.x' in rhs:self.values[dst]=[Expr(i) for i in range(self.n)];continue
            gid=re.search(r'@llvm.amdgcn.workgroup.id.([xyz])',rhs)
            if gid:self.values[dst]=self.broadcast(Expr(self.pid['xyz'.index(gid.group(1))]));continue
            if '@llvm.amdgcn.wavefrontsize' in rhs:self.values[dst]=self.broadcast(Expr(64));continue
            if '@llvm.amdgcn.make.buffer.rsrc' in rhs:
                match=re.search(r'@llvm\.amdgcn\.make\.buffer\.rsrc[^\(]*\((.*)\)',rhs)
                if match:
                    args=match.group(1).split(',')
                    bound_values=self.value(args[2]) if len(args)>2 else []
                    known=bound_values[0].known() if bound_values and isinstance(bound_values[0],Expr) else None
                    self.buffer_descriptors[dst]={'bound':known,'pointer':self.root(args[0])}
                    self.values[dst]=self.value(args[0]);self.roots[dst]={self.root(args[0])}
                    continue
            ar=re.match(r'(add|sub|mul|and|or|xor|shl|lshr|ashr|udiv|sdiv|urem|srem)(?:\s+\w+)*\s+i\d+\s+(.+?),\s*(.+?)(?:,\s*!.*)?$',rhs)
            if ar:self.values[dst]=self.binary(ar.group(1),self.value(ar.group(2)),self.value(ar.group(3)));continue
            cm=re.match(r'icmp\s+(\w+)\s+i\d+\s+(.+?),\s*(.+?)(?:,\s*!.*)?$',rhs)
            if cm:self.values[dst]=self.compare(cm.group(1),self.value(cm.group(2)),self.value(cm.group(3)));continue
            cv=re.match(r'(?:zext|sext|trunc|ptrtoint|inttoptr|addrspacecast|bitcast)\s+.+?\s+('+SSA+r')\s+to\s+',rhs)
            if cv:self.values[dst]=self.value(cv.group(1));self.roots[dst]={self.root(cv.group(1))};continue
            phi=re.match(r'phi\s+i\d+\s+\[\s*([^,]+),\s*%[-\w.$]+\]',rhs)
            if phi:self.values[dst]=self.value(phi.group(1));continue
            sel=re.match(r'select\s+i1\s+('+SSA+r'),\s+.+?\s+('+SSA+r'|-?\d+),\s+.+?\s+('+SSA+r'|-?\d+)',rhs)
            if sel:
                c,a,b=sel.groups();self.values[dst]=[x if v is True else y if v is False else Expr.symbol('select:'+dst+':'+str(i)) for i,(v,x,y) in enumerate(zip(self.values.get(c,[None]*self.n),self.value(a),self.value(b)))];continue
            gep=re.match(r'getelementptr(?:\s+inbounds)?\s+([^,]+),\s+ptr(?:\s+addrspace\(\d+\))?\s+('+SSA+r')(.*)',rhs)
            if gep:
                typ,ptr,tail=gep.groups();indices=re.findall(r'i\d+\s+('+SSA+r'|-?\d+)',tail);v=self.value(ptr)
                if indices:v=self.binary('add',v,[expression(x).times(size_of(typ)) for x in self.value(indices[-1])])
                self.values[dst]=v;self.roots[dst]={self.root(ptr)};continue
            ld=re.match(r'load\s+(.+?),\s+ptr(?:\s+addrspace\((\d+)\))?\s+('+SSA+r')',rhs)
            if ld:
                typ,space,ptr=ld.groups();a=self.record_access('lds_load' if space=='3' else 'vmem_load',size_of(typ),self.root(ptr),self.value(ptr),dst,line)
                self.values[dst]=[self.memory.get((a.base,expression(x).key()),Expr.symbol('load:'+a.base+':'+expression(x).key())) if space=='3' else Expr.symbol('load:'+a.base+':'+expression(x).key()) for x in a.offsets];continue
            if self.buffer_call(rhs,dst):continue
            # Intrinsics without a modeled integer result preserve symbolic data,
            # rather than inventing sampled input values.
            dependencies=[self.value(s) for s in self.definitions[dst]]
            # Equal operand tuples imply equal outputs for ordinary pure
            # lane-wise operations, but nonuniform inputs stay nonuniform.
            self.values[dst]=[Expr.symbol('opaque:'+rhs.split(' ',1)[0]+':'+repr(tuple(expression(v[i]).key() for v in dependencies))) if dependencies else Expr.symbol('opaque:'+dst+':lane='+str(i)) for i in range(self.n)]
        return self.accesses
