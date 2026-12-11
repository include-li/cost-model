"""Source-pinned scalar lowering circuits, without generated backend artifacts.

BW1000 gfx936 is CDNA3 in the pinned HCU target policy. OCP E4M3FN is
software converted, unlike FNUZ on CDNA3 or OCP FP8 on CDNA4. These circuits
preserve the conversion's actual NaN/subnormal/rounding mechanisms. They do
not relabel OCP FP8 as a native FP16 conversion or fit any operator timings.
"""
from collections import defaultdict,Counter
from dataclasses import dataclass, replace
import heapq
import math

COMMIT='7a8d56c3376dcbbe804f414ce220594f974f471e'
SOURCE='third_party/hcu/lib/TritonHCUGPUToLLVM/ElementwiseOpToLLVM.cpp'


@dataclass(frozen=True)
class CircuitInstruction:
    resource: str
    interval: float
    latency: float
    parents: tuple[int, ...]


@dataclass(frozen=True)
class ComponentCircuit:
    """One completely priced instruction graph, repeated for whole components."""

    instructions: tuple[CircuitInstruction, ...]
    count: int
    result: int
    state_release: int | None = None


def serial_components(plan, count):
    """Partition a priced ALU-only chain that is independent across outputs."""
    if count < 2 or plan.unknown or plan.conditional_demand or not plan.lookups:
        return None
    instructions = []
    for row in plan.lookups:
        price = row['price']
        repeat = row['inferred_instructions_per_wave'] / count
        if (price['resource'] not in ('VALU', 'SALU', 'SFU') or not repeat.is_integer()
                or repeat < 1 or len(instructions) + repeat > 48):
            return None
        for _ in range(int(repeat)):
            previous = (len(instructions) - 1,) if instructions else ()
            instructions.append(CircuitInstruction(price['resource'], price['interval'],
                                                   price['latency'], previous))
    return ComponentCircuit(tuple(instructions), count, len(instructions) - 1)


def row_dpp_reduction(hw, positions, outputs):
    """Price one retained XOR reduction chain and reuse its DPP destination.

    Utility.cpp ties the old destination to each update. ReduceOpToLLVM
    lowers one accumulator at a time, so a seed preserves the unshuffled
    input for the add. A ROW SHR/SHL pair uses the first result as the
    second update's old destination.
    """
    from .ttgir_hardware import Plan

    table = 'wave_cross_lane/wave_summary.csv'
    lookup = getattr(hw.cal, 'rows', None)
    if lookup is None:
        return None
    rows = lookup(table, category='combo', instruction='valu_dpp_valu',
                  pattern='quad_xor1', streams=1, waves=1)
    if len(rows) != 1:
        return None
    elapsed = hw.cal.number(rows[0], 'ticks_per_instruction')
    if elapsed is None or elapsed <= 0:
        return None

    seed = hw.primitive('v_mov_b32', 'valu', len(positions) * outputs,
                        notes='Preserve the input for the combine while seeding a tied DPP destination.')
    updates = sum(1 if bit < 2 else 2 for bit in positions)
    routing = hw.primitive('v_mov_b32_dpp', 'shuffle', updates * outputs,
                           notes='One quad update or two dependent, complementary ROW updates.')
    combine = hw.primitive('v_add_f32', 'valu', len(positions) * outputs,
                           notes='Use the original value and the routed destination.')
    add = hw.primitive('v_add_u32', 'valu', operands='v0, v0, 1')
    xor = hw.primitive('v_xor_b32', 'valu', operands='v0, 0x9e3779b9, v0')
    if any(plan.unknown or len(plan.lookups) != 1 for plan in (seed, routing, combine, add, xor)):
        return None

    seed_price, route_price, add_price = (plan.lookups[0]['price'] for plan in (seed, routing, combine))
    # The dependent DPP probe subtracts its explicit s_nop. The combo probe
    # retains the dependent VALU -> DPP -> VALU spacing once per sequence.
    gap = elapsed - add.latency - route_price['latency'] - xor.latency
    if not math.isfinite(gap) or gap <= 0:
        return None
    completion = (len(positions) * (seed_price['latency'] + add_price['latency'])
                  + updates * (route_price['latency'] + gap))
    # The next component can overwrite the routed temporary after the last
    # add issues. Its destination writes back on its own result clock.
    period = completion - add_price['latency'] + add_price['interval']
    plan = Plan().add(seed).add(routing).add(combine)
    plan.latency = (outputs - 1) * period + completion
    plan.geometry.append({'row_dpp_reduction': {'outputs_per_wave': outputs, 'updates_per_output': updates,
                                              'vgpr_wait_ticks': gap, 'repeat_ticks': period,
                                              'completion_ticks': completion, 'reference': table}})
    return plan


class ScalarCircuit:
    def __init__(self,hardware,count,waves, *, uses_fixed_wave_state=False):
        self.hw=hardware;self.count=count;self.waves=waves;self.nodes=[]
        self.uses_fixed_wave_state = uses_fixed_wave_state

    def add(self,key,*parents,kind='valu',label=''):
        # Input data/constants are external ready leaves, not extra opcodes.
        primitive=self.hw.primitive(key,kind,1,waves=self.waves,notes=label)
        uid=len(self.nodes);self.nodes.append((primitive,tuple(p for p in parents if p is not None),label));return uid

    def wave_resource_phases(self, release_after):
        """A conservative source-order partition of a single component.

        Independence is across logical waves, not across stateful
        components. Within one wave each phase waits for the complete
        previous phase, including any predicate required by a later
        instruction. Only the issue service of the current family is held.
        """
        if self.count != 1 or not self.waves:
            return (), None
        phases = []
        release_step = None
        port, issued, returned, service, results = None, 0., 0., 0., {}
        for index, (plan, parents, _) in enumerate(self.nodes):
            if plan.unknown or len(plan.demand) != 1:
                return (), None
            family, total = next(iter(plan.demand.items()))
            span = total / self.waves
            if family not in ('VALU', 'SFU') or not 0. < span < math.inf:
                return (), None
            if family != port:
                if port is not None:
                    phases.append((returned, port, service))
                port, issued, returned, service, results = family, 0., 0., 0., {}
            start = max(issued, max((results.get(p, 0.) for p in parents), default=0.))
            issued = start + span
            service += span
            finish = start + max(plan.latency, span)
            results[index] = finish
            returned = max(returned, finish)
            if index == release_after:
                # Do not carry an implicit VCC lifetime into later pure
                # VGPR instructions merely because the port is the same.
                release_step = len(phases)
                phases.append((returned, port, service))
                port = None
        if port is not None:
            phases.append((returned, port, service))
        # Another resource must actually be free between phases. Keep the
        # established aggregate for homogeneous or more fragmented recipes.
        if len({port for _, port, _ in phases}) > 1 and len(phases) <= 4 and release_step is not None:
            return tuple(phases), release_step
        return (), None

    def result(self,last,mechanism,source=SOURCE,commit=COMMIT):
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
        out.fixed_wave_math = self.uses_fixed_wave_state
        # Keep the typed dependency recipe with the reusable price plan. The
        # source replay will bind the graph to the actual wave owners, or
        # fall back to the aggregate if that binding cannot be proved.
        if (not out.unknown and self.count > 0 and float(self.count).is_integer()
                and (not self.uses_fixed_wave_state or self.count == 1)):
            instructions = []
            for primitive, parents, _ in self.nodes:
                if len(primitive.lookups) != 1:
                    break
                price = primitive.lookups[0]['price']
                instructions.append(CircuitInstruction(price['resource'], price['interval'],
                                                       primitive.latency, parents))
            if len(instructions) == len(self.nodes):
                recipe = ComponentCircuit(tuple(instructions), int(self.count), last)
                if self.uses_fixed_wave_state:
                    out.wave_private_circuit = recipe
                else:
                    out.component_circuit = recipe
        uses=Counter(parent for _,parents,_ in self.nodes for parent in parents)
        live=set();peak=0
        for uid,(_,parents,_) in enumerate(self.nodes):
            for parent in parents:
                uses[parent]-=1
                if not uses[parent]:live.discard(parent)
            if uses[uid] or uid==last:live.add(uid)
            peak=max(peak,len(live))
        temporary=max(0,peak-1)
        out.temporary_registers=(temporary,math.ceil(self.count)*temporary)
        out.geometry.append({'software_conversion':mechanism,'source_commit':commit,'source':source,
                             'scalar_primitive_nodes':len(self.nodes),'elements_per_wave':self.count,'issued_waves':self.waves,
                             'one_component_dependency_tail':first,'per_component_resource_service':service,
                             'temporary_register_word_range':list(out.temporary_registers),
                             'circuit':[{'node':i,'primitive':plan.lookups[0]['primitive'] if plan.lookups else 'unpriced','depends_on':list(parents),'role':label} for i,(plan,parents,label) in enumerate(self.nodes)],
                             'assumption':'Nominal source-operation circuit; instruction combining/physical byte packing is not observed ISA.'})
        return out


def fp32_exp(hardware, count, waves):
    """HCU's nominal math.exp: fmul(log2(e), x) followed by exp2."""
    c = ScalarCircuit(hardware, count, waves)
    exponent = c.add('v_mul_f32', label='Convert the exponent to base two')
    exp = c.add('v_exp_f32', exponent, kind='sfu', label='Evaluate exp2 of the scaled exponent')
    # Same primitive costs as the original TTGIR proxy. Denorm handling
    # is still not inferred from non-TTGIR compiler configuration.
    return c.result(exp, 'HCU FP32 exp base conversion and SFU result', source=SOURCE+':ExpOpConversionApprox')


def ieee_fdiv32(hardware,count,waves):
    """LLVM LowerFDIV32's IEEE scale/refine/fixup DAG, without ISA reads.

    Both scales depend on numerator AND denominator. In particular, sharing
    an unscaled reciprocal across distinct numerators is not this circuit.
    Sign changes and literal 1.0 are free source modifiers, not extra ops.
    """
    # DIV_SCALE and DIV_FMAS communicate through the physical VCC. Some
    # modes also alter the wave's denormal control. A TTGIR register count
    # is not a certificate that those hazards were spilled/renamed.
    c=ScalarCircuit(hardware,count,waves,uses_fixed_wave_state=True)
    denominator=c.add('v_div_scale_f32',kind='sfu',label='Scale denominator with both operands')
    numerator=c.add('v_div_scale_f32',kind='sfu',label='Scale numerator and preserve scale predicate')
    reciprocal=c.add('v_rcp_f32',denominator,kind='sfu')
    error=c.add('v_fma_f32',denominator,reciprocal)
    refined=c.add('v_fma_f32',error,reciprocal)
    quotient=c.add('v_mul_f32',numerator,refined)
    residual=c.add('v_fma_f32',denominator,quotient,numerator)
    corrected=c.add('v_fma_f32',residual,refined,quotient)
    final_residual=c.add('v_fma_f32',denominator,corrected,numerator)
    scaled=c.add('v_div_fmas_f32',final_residual,refined,corrected,numerator,kind='sfu')
    fixed=c.add('v_div_fixup_f32',scaled,kind='sfu')
    out = c.result(fixed,'IEEE FP32 division',
        source='llvm/lib/Target/AMDGPU/SIISelLowering.cpp:SITargetLowering::LowerFDIV32',
        commit='f6ded0be897e2878612dd903f7e8bb85448269e5')
    # V_DIV_FMAS_F32 is the last consumer of the scaling predicate. The
    # pinned FIXUP brings only a VGPR dependency; it does not read VCC.
    if out.wave_private_circuit is not None:
        out.wave_private_circuit = replace(out.wave_private_circuit, state_release=scaled)
    contract = getattr(hardware.cal, 'contract', None)
    if (contract is not None and hardware.p.target == 'hip:gfx936'
            and waves == hardware.p.warps > contract.simd_per_cu):
        # Keep VCC and the precise divide's state within its wave. Reuse
        # the existing wave-sequenced reservation path rather than creating
        # a per-instruction, per-component expansion for this lowering.
        out.wave_steps, out.wave_state_release_step = c.wave_resource_phases(scaled)
    return out


def _bf16_round(c, value=None):
    # The NaN check runs beside the rounding-bit chain.
    nan = c.add('v_cmp_class_f32', value, label='Independent BF16 RTNE NaN classification')
    lsb = c.add('v_bfe_u32', value, label='Retained upper-half LSB')
    rounded = c.add('v_add3_u32', value, lsb, label='bits + retained LSB + 0x7fff')
    selected = c.add('v_cndmask_b32', nan, rounded, label='Preserve canonical BF16 NaN')
    return c.add('v_lshrrev_b32', selected, label='Extract upper-half BF16 payload')


def bf16_narrow(hardware, count, waves):
    c = ScalarCircuit(hardware, count, waves)
    return c.result(_bf16_round(c), 'f32 -> bf16 source-pinned RTNE dependency circuit')


def bf16_arithmetic(hardware, operation, count, waves, same_source):
    c = ScalarCircuit(hardware, count, waves)
    left = c.add('v_lshlrev_b32', label='Widen BF16 bits to FP32')
    right = left if same_source else c.add('v_lshlrev_b32', label='Widen second BF16 source')
    value = c.add(f'v_{operation}_f32', left, right)
    return c.result(_bf16_round(c, value), f'gfx936 BF16 {operation}: widen, compute, round',
                    source=SOURCE + ':pre-CDNA4 BF16 arithmetic')


def ocp_fp8_narrow(hardware,source_type,count,waves):
    c=ScalarCircuit(hardware,count,waves);add=c.add
    nan=add('v_cmp_class_f32',label='checkIsNan')
    sign=add('v_and_b32',label='source sign mask')
    sign=add('v_lshrrev_b32',sign,label='move source sign to FP8 bit 7')
    absolute=add('v_and_b32',label='clear source sign')
    lsb=add('v_bfe_u32',absolute,label='Extract the retained mantissa bit at the known FP width')
    rounded=add('v_add3_u32',absolute,lsb,label='Magnitude + retained bit + RTNE constant bias')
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
def wide_integer(hw, op, count, waves, scalar, *, depth=1):
    """Price the integer limb operations that preserve a 64-bit SSA result."""
    from .predicate_estimates import uniform_compile_literal

    code = op.opcode
    kind = 'salu' if scalar else 'valu'

    def primitive(opcode, per_result=1):
        return hw.primitive(opcode, kind, count * per_result, waves=waves, serial_depth=depth)

    carry = {
        'arith.addi': ('s_add_u32', 's_addc_u32', 'v_add_co_u32', 'v_addc_co_u32'),
        'arith.subi': ('s_sub_u32', 's_subb_u32', 'v_sub_co_u32', 'v_subb_co_u32'),
    }.get(code)
    if carry:
        lo, hi = carry[:2] if scalar else carry[2:]
        return primitive(lo).add(primitive(hi))
    shift = {
        'arith.shli': ('s_lshl_b64', 'v_lshlrev_b64'),
        'arith.shrui': ('s_lshr_b64', 'v_lshrrev_b64'),
        'arith.shrsi': ('s_ashr_i64', 'v_ashrrev_i64'),
    }.get(code)
    if shift:
        return primitive(shift[not scalar])
    if code in ('arith.andi', 'arith.ori', 'arith.xori'):
        name = {'arith.andi': 'and', 'arith.ori': 'or', 'arith.xori': 'xor'}[code]
        return primitive(f's_{name}_b64') if scalar else primitive(f'v_{name}_b32', 2)
    if code == 'arith.muli':
        for value in op.operands:
            uniform, literal = uniform_compile_literal(hw.symbolic, value)
            if uniform and type(literal) is int and literal > 0 and literal & (literal - 1) == 0:
                return primitive('s_lshl_b64' if scalar else 'v_lshlrev_b64')
        low, high, add = (('s_mul_i32', 's_mul_hi_u32', 's_add_u32') if scalar else
                          ('v_mul_lo_u32', 'v_mul_hi_u32', 'v_add_u32'))
        return primitive(low, 3).add(primitive(high), serial=False).add(primitive(add, 2))
    if code in ('arith.minsi', 'arith.maxsi', 'arith.minui', 'arith.maxui'):
        signedness = 'i' if code.endswith('si') else 'u'
        order = 'lt' if code.startswith('arith.min') else 'gt'
        compare = hw.primitive(f'v_cmp_{order}_{signedness}64', 'valu', count, waves=waves)
        return compare.add(hw.primitive('v_cndmask_b32', 'valu', 2 * count, waves=waves))
    return None
