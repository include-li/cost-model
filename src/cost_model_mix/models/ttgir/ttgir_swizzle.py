"""Reconstruct the compiler's generic shared exchange map from LinearLayouts.

Pinned policy: FlagTree HCU GenericSwizzling.cpp, optimalSwizzlingLdSt /
computeSegment / complementBasis / buildReps. Tensor dimensions are flattened
as GF(2) coordinates; the shared vector/bank/segment/repetition axes determine
real byte offsets, not assumed row-major tensor contiguity.
"""
from dataclasses import dataclass
from functools import lru_cache
import math
from .linear_layout import _span_solver,_solve,ceil_power2,LinearLayout
from .safety import InputError


def _power2(value): return value>0 and value&(value-1)==0


def ordered_intersection(left,right,dimension):
    if all(_power2(v) for v in left+right): return list(dict.fromkeys(v for v in left if v in set(right)))
    # Generic GF(2) span intersection; deterministic input-order witnesses.
    right_span=_span_solver(right); candidates=[0]
    for vector in left:candidates += [v^vector for v in candidates]
    common=[v for v in candidates if v and _solve(right_span,v) is not None]
    chosen=[];span={}
    for v in common:
        if _solve(span,v) is None:chosen.append(v);span=_span_solver(chosen)
    return chosen


def complement(columns,dimension):
    # Source f2reduce RREF pivots are the lowest numbered columns.
    pivots={}
    for column in columns:
        v=column
        while v:
            bit=(v&-v).bit_length()-1
            if bit not in pivots:pivots[bit]=v;break
            v ^= pivots[bit]
    return [1<<bit for bit in range(dimension) if bit not in pivots]


def segment_basis(source,destination,dimension,count):
    src=set(source)-{0};dst=set(destination)-{0}
    segment=[1<<bit for bit in range(dimension) if 1<<bit not in src and 1<<bit not in dst]
    if len(segment)>=count:return segment[:count]
    a,b=sorted(src-dst),sorted(dst-src)
    if len(a)>len(b):a,b=b,a
    conflicts=min(max(0,count-len(a)-len(segment)),len(a))
    segment += [a[i]^b[i] for i in range(conflicts,len(a))]
    segment += a[:conflicts]+b[:conflicts]
    return segment[:count]


@lru_cache(maxsize=1024)
def remove_register_broadcasts(layout):
    return LinearLayout(layout.shape,(tuple(v for v in layout.bases[0] if any(v)),)+layout.bases[1:])


@dataclass
class SharedExchangeMap:
    shape:tuple
    bitwidth:int
    vector:tuple
    bank:tuple
    segment:tuple
    repetitions:tuple
    _solver:dict

    @property
    def columns(self):return self.vector+self.bank+self.segment+self.repetitions
    @property
    def tile_bits(self):return len(self.vector)+len(self.bank)+len(self.segment)
    @property
    def tile_elements(self):return 1<<self.tile_bits
    @property
    def repetition_count(self):return 1<<len(self.repetitions)
    @property
    def scratch_bytes(self):return self.tile_elements*max(1,self.bitwidth//8)

    def address(self,layout,coordinate):
        witness=_solve(self._solver,layout.flatten(coordinate))
        if witness is None:raise InputError('Shared exchange map does not cover tensor ownership coordinate')
        offset=witness&((1<<self.tile_bits)-1);repetition=witness>>self.tile_bits
        return offset*max(1,self.bitwidth//8),repetition

    def direction_vector(self,layout):
        span=_span_solver(layout.columns(('register',)));count=1
        for column in self.vector+self.bank+self.segment:
            if count*max(1,self.bitwidth//8)>=16 or _solve(span,column) is None:break
            count *= 2
        return min(count,layout.unique_extent('register'))

    def register_groups(self,layout):
        vector=max(1,self.direction_vector(layout));groups={}
        for register in range(layout.extent('register')):
            offset,repetition=self.address(layout,layout.apply(register))
            key=(repetition,offset//(vector*max(1,self.bitwidth//8)))
            groups.setdefault(key,[]).append(register)
        return [(min(registers),vector,repetition) for (repetition,offset),registers in groups.items()]

    def geometry(self, layout, register, vector, waves):
        """Per-thread requests of the generated scratch load *or* store.

        ConvertLayoutOpToLLVM removes redundant register values, then
        lowerLdStShared passes an unconditional predicate to HCU on both
        directions. Unlike a global buffer store, a scratch store does not
        filter noncanonical lanes or waves that write identical values.
        """
        rows=[]
        for warp in range(waves):
            for lane in range(64):
                coordinate=layout.apply(register,lane,warp);offset,repeat=self.address(layout,coordinate)
                valid=all(value<extent for value,extent in zip(coordinate,layout.shape))
                rows.append({'active':valid,'unknown':False,'constant':offset,'bank_terms':[],'symbol_group':''})
        return {'lds_lane_offsets':rows,'width':vector*max(1,self.bitwidth//8),'source':'TTGIR LinearLayout composed with pinned generic shared-swizzle map'}

    def as_dict(self):
        return {'shape':list(self.shape),'bitwidth':self.bitwidth,'vector_bases':list(self.vector),'bank_bases':list(self.bank),
                'segment_bases':list(self.segment),'repetition_bases':list(self.repetitions),'repetitions':self.repetition_count,
                'scratch_bytes':self.scratch_bytes,'source':'pinned HCU GenericSwizzling.cpp; exact GF(2) offset map'}


@lru_cache(maxsize=256)
def shared_exchange_map(source,destination,bitwidth):
    if source.shape!=destination.shape:raise InputError('Shared exchange must preserve shape')
    source=remove_register_broadcasts(source);destination=remove_register_broadcasts(destination)
    dimension=sum((ceil_power2(extent).bit_length()-1) for extent in source.shape)
    bitwidth=max(8,bitwidth)
    sr=list(source.columns(('register',)));dr=list(destination.columns(('register',)))
    sl=list(source.columns(('lane',)));dl=list(destination.columns(('lane',)))
    sw=[v for v in source.columns(('warp',)) if v];dw=[v for v in destination.columns(('warp',)) if v]
    vector=ordered_intersection(sr,dr,dimension)[:int(math.log2(max(1,128//bitwidth)))]
    src_fills=None
    if (1<<len(vector))*bitwidth<32:
        per_bank=int(math.log2(32//bitwidth))
        rsw=ordered_intersection([v for v in sr if v not in vector],dw,dimension)
        rdw=ordered_intersection([v for v in dr if v not in vector],sw,dimension)
        if len(rsw)==len(rdw) and rsw:src_fills=min(rsw)<min(rdw)
        else:src_fills=len(rsw)>len(rdw)
        vector += rsw if src_fills else rdw
        if len(vector)<per_bank:vector += ordered_intersection(sw,dw,dimension)
        index=0
        while len(vector)<per_bank and (index<len(sw) or index<len(dw)):
            if index<len(sw) and sw[index] not in vector:vector.append(sw[index])
            if len(vector)<per_bank and index<len(dw) and dw[index] not in vector:vector.append(dw[index])
            index+=1
        vector=vector[:per_bank]
    log_vec=int(math.log2(max(1,((1<<len(vector))*bitwidth)//32)))
    tile_src=sl[:-log_vec] if log_vec else sl;tile_dst=dl[:-log_vec] if log_vec else dl
    bank_count=min(int(math.log2(max(1,1024//((1<<len(vector))*bitwidth)))),dimension-len(vector))
    count_segment=dimension-bank_count-len(vector)
    segment=segment_basis(vector+tile_src,vector+tile_dst,dimension,count_segment)
    bank=complement(vector+segment,dimension)
    repetitions=[v for v in segment if v in set(sr) and v in set(dr)]
    segment=[v for v in segment if v not in repetitions]
    if log_vec<2:
        src_idx=[i for i,v in enumerate(bank) if v in sr];dst_idx=[i for i,v in enumerate(bank) if v in dr]
        chosen=src_idx if src_fills is True else dst_idx if src_fills is False else src_idx if len(src_idx)>len(dst_idx) else dst_idx
        order=chosen+[i for i in range(len(bank)) if i not in chosen];bank=[bank[i] for i in order]
    columns=tuple(vector+bank+segment+repetitions)
    solver=_span_solver(columns)
    if len(solver)!=dimension or len(columns)!=dimension:raise InputError('Pinned shared-swizzle construction is non-invertible for this encoding')
    return SharedExchangeMap(source.shape,bitwidth,tuple(vector),tuple(bank),tuple(segment),tuple(repetitions),solver)
