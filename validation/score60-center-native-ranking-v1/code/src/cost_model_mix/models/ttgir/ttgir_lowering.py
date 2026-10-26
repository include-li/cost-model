"""Source-pinned scalar lowering circuits, without generated backend artifacts.

BW1000 gfx936 is CDNA3 in the pinned HCU target policy. OCP E4M3FN is
software converted, unlike FNUZ on CDNA3 or OCP FP8 on CDNA4. These circuits
preserve the conversion's actual NaN/subnormal/rounding mechanisms. They do
not relabel OCP FP8 as a native FP16 conversion or fit any operator timings.
"""
from collections import defaultdict
import heapq

COMMIT='7a8d56c3376dcbbe804f414ce220594f974f471e'
SOURCE='third_party/hcu/lib/TritonHCUGPUToLLVM/ElementwiseOpToLLVM.cpp'


class ScalarCircuit:
    def __init__(self,hardware,count,waves):
        self.hw=hardware;self.count=count;self.waves=waves;self.nodes=[]

    def add(self,key,*parents,kind='valu',label=''):
        # Input data/constants are external ready leaves, not extra opcodes.
        primitive=self.hw.primitive(key,kind,1,waves=self.waves,notes=label)
        uid=len(self.nodes);self.nodes.append((primitive,tuple(p for p in parents if p is not None),label));return uid

    def result(self,last,mechanism):
        from .ttgir_hardware import Plan
        out=Plan();finishes={};clocks=defaultdict(float);children=defaultdict(list)
        pending={i:len(parents) for i,(_,parents,_) in enumerate(self.nodes)};queue=[]
        for i,(_,parents,_) in enumerate(self.nodes):
            for parent in parents:children[parent].append(i)
            if not parents:heapq.heappush(queue,(0.,i))
        while queue:
            arrival,i=heapq.heappop(queue);plan,parents,label=self.nodes[i]
            arrival=max([finishes[p] for p in parents]+[arrival])
            families={row['price']['resource']:row['price']['interval'] for row in plan.lookups}
            start=max([arrival]+[clocks[family] for family in families])
            for family,interval in families.items():clocks[family]=start+interval
            finishes[i]=start+plan.latency
            for child in children[i]:
                pending[child]-=1
                if pending[child]==0:heapq.heappush(queue,(max(finishes[p] for p in self.nodes[child][1]),child))
            for family,demand in plan.demand.items():out.demand[family]=out.demand.get(family,0)+demand*self.count
            for key,value in plan.unknown.items():out.unknown[key]=out.unknown.get(key,0)+value*self.count
            for row in plan.lookups:
                row=dict(row);row['inferred_instructions_per_wave']*=self.count;row['lowering_circuit_node']=i;out.lookups.append(row)
        if len(finishes)!=len(self.nodes):raise ValueError('Cyclic software lowering circuit')
        first=finishes[last]
        service=max((sum(plan.demand.get(family,0) for plan,_,_ in self.nodes)/max(self.waves,1) for family in out.demand),default=0.)
        out.component_latency=first
        out.latency=first+max(0,self.count-1)*service
        out.geometry.append({'software_conversion':mechanism,'source_commit':COMMIT,'source':SOURCE,
                             'scalar_primitive_nodes':len(self.nodes),'elements_per_wave':self.count,'issued_waves':self.waves,
                             'one_component_dependency_tail':first,'per_component_resource_service':service,
                             'circuit':[{'node':i,'primitive':plan.lookups[0]['primitive'] if plan.lookups else 'unpriced','depends_on':list(parents),'role':label} for i,(plan,parents,label) in enumerate(self.nodes)],
                             'assumption':'Nominal source-operation circuit; instruction combining/physical byte packing is not observed ISA.'})
        return out


def ocp_fp8_narrow(hardware,source_type,count,waves):
    c=ScalarCircuit(hardware,count,waves);add=c.add
    nan=add('v_cmp_class_f32',label='checkIsNan')
    sign=add('v_and_b32',label='source sign mask')
    sign=add('v_lshrrev_b32',sign,label='move source sign to FP8 bit 7')
    absolute=add('v_and_b32',label='clear source sign')
    lsb=add('v_and_b32',absolute,label='retained mantissa LSB')
    lsb=add('v_lshrrev_b32',lsb,label='retained LSB to bit 0')
    bias=add('v_add_u32',lsb,label='RTNE base rounding bias + retained LSB')
    rounded=add('v_add_u32',absolute,bias,label='RTNE integer rounding')
    reduced=add('v_and_b32',rounded,label='reduce mantissa width')
    floor=add('v_max_u32',reduced,label='clamp to minimum normal representation before subnormal correction')
    rebias=add('v_sub_u32',floor,label='adjust exponent bias')
    payload=add('v_lshrrev_b32',rebias,label='shift FP8 payload')
    overflow=add('v_cmp_gt_u32',absolute,label='saturating overflow comparison')
    value=add('v_cndmask_b32',overflow,payload,label='saturating overflow select')
    # FPTypeInfo's E4M3FN table has eight independent halfway comparisons,
    # followed by an ordered select chain. Values are not assumed normal.
    comparisons=[add('v_cmp_le_u32' if i%2==0 else 'v_cmp_lt_u32',absolute,label='subnormal halfway point '+str(i)) for i in reversed(range(8))]
    for i,comparison in zip(reversed(range(8)),comparisons):
        value=add('v_cndmask_b32',comparison,value,label='RTNE subnormal LUT select '+str(i))
    value=add('v_cndmask_b32',nan,value,label='preserve NaN')
    value=add('v_or_b32',value,sign,label='attach sign bit')
    return c.result(value,source_type+' -> f8E4M3FN RTNE software saturation/NaN/subnormal circuit')


def ocp_fp8_widen(hardware,destination_type,count,waves):
    c=ScalarCircuit(hardware,count,waves);add=c.add
    container=add('v_lshlrev_b32',label='place FP8 byte in upper half of i16 container')
    sign=add('v_and_b32',container,label='extract sign')
    absolute=add('v_and_b32',container,label='clear sign')
    mantissa=add('v_lshrrev_b32',absolute,label='align FP16 exponent/mantissa')
    biased=add('v_add_u32',mantissa,label='adjust FP8/FP16 exponent bias')
    byte_absolute=add('v_and_b32',label='FP8 magnitude byte')
    nan=add('v_cmp_eq_u32',byte_absolute,label='OCP NaN magnitude 0x7f')
    value=add('v_cndmask_b32',nan,biased,label='preserve NaN payload')
    comparisons=[add('v_cmp_eq_u32',byte_absolute,label='denormal/zero LUT code '+str(i)) for i in range(8)]
    for i,comparison in enumerate(comparisons):
        value=add('v_cndmask_b32',comparison,value,label='denormal/zero LUT select '+str(i))
    value=add('v_or_b32',value,sign,label='attach FP16 sign')
    if destination_type=='f32':value=add('v_cvt_f32_f16',value,kind='conversion',label='FP16 intermediate -> FP32')
    return c.result(value,'f8E4M3FN -> '+destination_type+' software FP16 intermediate/NaN/denormal circuit')
