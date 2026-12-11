"""Hardware effects inferred from TTGIR types, ownership and symbolic addresses.

Primitive opcode strings here are *lookup keys*, not observed/generated ISA.
No instruction selection, physical register allocation or backend metadata is
assumed to have run.  Estimates and compiler policy references are disclosed.
"""
from ..primitive_tables import capacity_scene
from collections import defaultdict, Counter
from dataclasses import dataclass, field
from types import SimpleNamespace
import math
import re

from .calibration import Price
from .geometry import Access, Expr, expression
from .memory_access import VmemReturnGeometry
from ...execution import selection_only
from .linear_layout import AXES, LinearLayout, _span_solver, _solve, ceil_power2, projected_owner_pairs
from .ttgir_ir import IRType, Pointer, MemDesc, Evaluator, known
from .safety import InputError
from .ttgir_demand import ElementDemand
from .ttgir_division import power_of_two_divisor, quotient_groups
from .ttgir_exchange import wave_decomposition
from .ttgir_swizzle import shared_exchange_map,remove_register_broadcasts
from ...core.hardware_contract import HardwareContract


def pessimistic_axis_info(value, attribute):
    """A verified loss of AxisInfo, not a second symbolic evaluator.

    The pinned HCU extension only forwards ExtractSlice in addition to the
    base AxisInfo visitors; shape pack/unpack ops below have no transfer.
    Explicit hints and operations outside this proof are left to the usual
    symbolic checks.
    """
    forwarding = {'arith.extsi', 'arith.extui', 'arith.trunci', 'tt.bitcast', 'ttg.convert_layout'}
    while value is not None and value.producer is not None:
        op = value.producer
        if attribute in op.text:
            return False
        if op.opcode not in forwarding:
            return op.opcode in {'tt.reshape', 'tt.join', 'tt.split', 'tt.cat'}
        if len(op.operands) != 1:
            return False
        value = op.operands[0]
    return False


@dataclass(frozen=True)
class ResourceAnalysis:
    estimate: dict
    pressure_recipe: tuple | None


@dataclass
class Plan:
    latency: float = 0.
    component_latency: object = None
    demand: dict = field(default_factory=dict)
    lookups: list = field(default_factory=list)
    geometry: list = field(default_factory=list)
    unknown: dict = field(default_factory=dict)
    scratch_bytes: int = 0
    memory_base: str = ''
    reads: bool = False
    writes: bool = False
    barriers: int = 0
    reason: str = ''
    temporary_registers: tuple = (0,0)
    issue_demand: dict = field(default_factory=dict)
    wave_coverage: set = field(default_factory=set)
    wave_demand: dict = field(default_factory=dict)
    wave_unknown_peak: dict = field(default_factory=dict)
    issue_packets: list = field(default_factory=list)
    eliminable_demand: dict = field(default_factory=dict)
    eliminable_latency: float = 0.
    conditional_demand: dict = field(default_factory=dict)
    issue_scope: str = ''
    service_scope: str = ''
    counter: str = ''
    lds_completion_tail: object = None
    ordered_phases: list = field(default_factory=list)
    backing_charges: tuple = ()  # immutable priced byte counts; diagnostics are consumers only
    packet_quota: object = None  # address-independent PacketQuota
    mixed_cohort_quota: tuple | None = None  # first/repeat bytes, earlier fills, and all-phase residency
    access_packets: object = None  # bound after template instantiation, never cached
    bound_region: object = None  # (ABI element width, absolute region) in the live source frame
    cold_raw: float | None = None  # pre-credit RAW tail, for transactional withdrawal
    lds_packet_stream: object = None
    register_reduce_suffix: object = None
    component_circuit: object = None
    fixed_wave_math: bool = False  # bundle owns wave-local VCC/MODE; not split across its components
    wave_private_circuit: object = None  # one component; requires a private wave release fence
    integer_quotient: int | None = None
    integer_alias: int | None = None
    independent_shuffle_index: tuple = ()  # index Plan, data-transfer Plan
    mixed_shuffle_pipeline: tuple = ()  # before shuffle, DS, wait issue, dependent selection
    wave_steps: tuple = ()  # (latency, issue family, work per logical wave)
    wave_state_release_step: int | None = None  # phase containing the last wave-private state read
    scalar_reduction_broadcast: bool = False  # One identical final LDS result read per logical wave
    local_load_wave_read: bool = False  # Homogeneous explicit LDS read with wave-owned VGPR destinations
    layout_scratch_wave_read: bool = False  # Homogeneous destination burst after publication
    layout_scratch_wave_store: bool = False  # Homogeneous source burst before publication
    atomic_wave_release: object = None  # whole-source SSA/alias joins kept in the calendar
    ticket_store: object = None  # bound counter lifetime and unique 32-bit LDS word indices
    oob_buffer_report: bool = False  # full packet(s), raw-buffer enqueue; no backing access

    def add(self,other,serial=True):
        self.latency = self.latency+other.latency if serial else max(self.latency,other.latency)
        for k,v in other.demand.items(): self.demand[k] = self.demand.get(k,0.)+v
        for k,v in other.unknown.items(): self.unknown[k] = self.unknown.get(k,0.)+v
        self.lookups += other.lookups; self.geometry += other.geometry
        self.scratch_bytes = max(self.scratch_bytes,other.scratch_bytes); self.barriers += other.barriers
        from .ttgir_issue_scope import merge_work
        merge_work(self.issue_demand, other.issue_demand)
        self.wave_coverage.update(other.wave_coverage)
        merge_work(self.wave_demand, other.wave_demand)
        merge_work(self.wave_unknown_peak, other.wave_unknown_peak, alternative=True)
        self.issue_packets += other.issue_packets
        self.backing_charges += other.backing_charges
        for key,value in other.eliminable_demand.items():self.eliminable_demand[key]=self.eliminable_demand.get(key,0.)+value
        self.eliminable_latency+=other.eliminable_latency
        for key,value in other.conditional_demand.items():self.conditional_demand[key]=self.conditional_demand.get(key,0.)+value
        self.temporary_registers=tuple(max(a,b) for a,b in zip(self.temporary_registers,other.temporary_registers))
        self.issue_scope = self.issue_scope or other.issue_scope
        self.service_scope = self.service_scope or other.service_scope
        self.counter = self.counter or other.counter
        if other.lds_completion_tail is not None:
            self.lds_completion_tail = max(self.lds_completion_tail or 0., other.lds_completion_tail)
        return self


def register_wave_steps(parts, waves):
    """Retain a source-ordered chain of wave register operations, not LDS IO."""
    steps = []
    for part in parts:
        if part.unknown or part.barriers or part.scratch_bytes or part.conditional_demand:
            return ()
        if not part.demand:
            continue
        if len(part.demand) != 1:
            return ()
        port, quantity = next(iter(part.demand.items()))
        if port not in ('VALU', 'LGKM') or quantity <= 0:
            return ()
        if port == 'LGKM' and any(row['kind'] != 'shuffle' for row in part.lookups):
            return ()
        steps.append((part.latency, port, quantity / waves))
    return tuple(steps)


def exchange_uses_wave_barrier(source, dest, ownership, waves):
    """Sufficient proof for HCU isCvtWarpSync, not mere wave reachability.

    Warp bits must be distinct from all local coordinates in both layouts.
    A broadcast warp bit can use another warp's scratch writer even when
    the layout conversion itself is otherwise local to a wave.
    """
    local_axes = ('register', 'lane', 'block')
    return (ownership == 'wave' and source.bases[2] == dest.bases[2]
            and all(layout.extent('warp') == waves and not layout.free_bits('warp')
                    and layout.rank(AXES) - layout.rank(local_axes) == len(layout.bases[2])
                    for layout in (source, dest)))


ALIASES = {'tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','tt.join','tt.split','tt.bitcast',
           'ttg.memdesc_index','ttg.local_dealloc','arith.extsi','arith.extui','arith.trunci','arith.index_cast'}
CONTROL = {'tt.return','scf.yield','scf.condition','tt.reduce.return','tt.scan.return'}


def free_alias(op):
    # A lane predicate is a scalar mask. Materializing per-lane integer 0/1
    # (or 0/-1) from that mask is not a free bit reinterpretation.
    mask_cast=op.opcode in ('arith.extui','arith.extsi') and op.operands and op.operands[0].typ.element=='i1' and op.results and op.results[0].typ.bits>1
    return op.opcode in ALIASES and not mask_cast


def register_words(program,typ,packed=False):
    if typ.storage == 'shared': return 1
    if typ.element=='i1':return 0
    if not typ.shape: return 2 if typ.pointer and not re.search(r',\s*3\s*>',typ.element) else max(1,math.ceil(typ.bits/32))
    ll = program.layouts.linear(typ.shape,typ.layout)
    n = ll.unique_extent('register')
    width = 32 if typ.pointer and re.search(r',\s*3\s*>',typ.element) else typ.bits
    if not packed and width<32 and 'dot_op' not in program.layouts.raw(typ.layout):width=32
    return max(1,math.ceil(n*width/32))


def _intersection(a,b):
    # Registers per thread are bounded, so span enumeration is tiny (usually
    # <=256 elements) and handles non-axis-aligned explicit LinearLayouts.
    pivots = _span_solver(b); values = [0]
    for column in a: values += [v^column for v in values]
    return tuple(v for v,_ in _span_solver([v for v in values if _solve(pivots,v) is not None]).values())


class HardwareInference:
    def __init__(self,program,calibration,instance=None,pid=(0,0,0),grid=(1,1,1),backend_scenario='separate_dpp'):
        self.p = program; self.cal = calibration; self.instance = instance or {}
        self.contract = HardwareContract.from_device(getattr(calibration,'device',{}))
        if getattr(program,'analysis_policy',{}).get('runtime_data_estimates'):
            from .runtime_estimates import prepare_dependencies
            prepare_dependencies(program)
        if backend_scenario not in ('separate_dpp','fused_dpp'):raise ValueError('Unknown backend witness')
        self.backend_scenario=backend_scenario
        self.eval = Evaluator(program,self.instance.get('sizes',{}),pid,grid)
        # These facts depend ONLY on this parsed, immutable TTGIR program.
        # Do not rebuild them for resources, grid representatives, finite-loop
        # contexts or the alternative backend witness. No runtime evaluator,
        # prices, memory epochs or scheduling result belongs in this cache.
        from .expression_reuse import share_compile_analysis
        share_compile = share_compile_analysis(program)
        policy_key=tuple(sorted(getattr(program,'analysis_policy',{}).items()))
        from .analysis_context import program_facts
        owner=program_facts(program)
        compile_cache=owner.compile_analyses
        facts=compile_cache.get(policy_key) if share_compile else None
        stats=owner.compile_stats
        stats['reuses' if facts is not None else 'builds']+=1
        if facts is None:
            symbolic = Evaluator(program, symbolic_runtime=True)
            from .runtime_estimates import runtime_dependent
            predicated_offsets = {offset.uid for op in program.operations
                                  if op.opcode == 'hcug.buffer_load' and len(op.operands) == 3
                                  for _, offset, mask in (op.operands,)
                                  if op.results and (offset.typ.shape, offset.typ.layout) ==
                                  (op.results[0].typ.shape, op.results[0].typ.layout) and runtime_dependent(mask)}
            facts = SimpleNamespace(symbolic=symbolic,
                demand=ElementDemand(program, symbolic), uniform={}, groups={},
                uses=Counter(v.uid for op in program.operations for v in op.operands),
                arguments={v.name.lstrip('%'):v for v in program.arguments},
                masks={}, load_paths={}, predicated_offsets=predicated_offsets)
            family = getattr(program, 'expression_facts', None)
            if family is not None:
                facts.demand.cache = family.demand
            logical=getattr(program,'logical_facts',None)
            if logical is not None:facts.demand.cache=logical.demand
            if share_compile:compile_cache[policy_key]=facts;program.compile_analysis=facts
        self.symbolic = facts.symbolic
        self.demand = facts.demand
        self.uniform_cache = facts.uniform; self.component_group_cache = facts.groups
        self.uses = facts.uses; self.arguments = facts.arguments
        self.predicated_offsets = facts.predicated_offsets
        self.compile_load_value_paths = facts.load_paths
        self.warnings = []; self.issue_arithmetic_groups = {}
        self.compile_proof_stats=owner.proof_stats
        self.integer_division_quotients = quotient_groups(program.root)
        from .ttgir_masks import MaskConstancy
        self.mask_constancy=MaskConstancy(self)
        self.mask_constancy.cache = facts.masks

    def runtime_context(self,bindings,evaluation_epoch):
        """Retain compile policies/facts, fork only legal runtime SSA context."""
        import copy
        out=copy.copy(self)
        out.eval=self.eval.fork(bindings,evaluation_epoch)
        out.warnings=[]
        # All of these caches use compile-symbolic facts. Runtime iteration
        # values must not specialize emitted arithmetic or mask vectorization.
        return out

    def primitive_price(self, key, kind, width, waves, cache, conflict=1, operands='',
                        bank_phases=(), memory_condition=None, smem_same_address_waves=0):
        """Look up a primitive without constructing its issue or evidence plan."""
        try:
            prices=self.cal.primitive_prices if getattr(self.cal,'cache_immutable_prices',False) else None
            price_key = (key, kind, width, cache, conflict, operands, max(1, int(waves)) if kind == 'barrier' else None,
                         bank_phases, memory_condition, smem_same_address_waves)
            if prices is not None and price_key in prices:price=prices[price_key]
            else:
                if kind == 'barrier': price = self.cal.barrier(max(1,int(waves)))
                else:
                    inst = SimpleNamespace(opcode=key,kind=kind,width=width,operands=operands,memory_condition=memory_condition,
                                           smem_same_address_waves=smem_same_address_waves)
                    if bank_phases and hasattr(self.cal, 'source_lds_price'):
                        price = self.cal.source_lds_price(inst, bank_phases)
                    else:
                        price = self.cal.price(inst,cache=cache,conflict=conflict)
                if prices is not None and price is not None:
                    if len(prices)>=512:prices.clear()
                    prices[price_key]=price
        except InputError as exc:
            price = None; self.warnings.append(str(exc))
        return price

    def primitive(self,key,kind,count=1.,width=0,waves=None,cache='L2',conflict=1,operands='',serial_depth=1,notes='',bank_phases=(),memory_condition=None,smem_same_address_waves=0):
        out = Plan(); waves = float(self.p.warps if waves is None else waves)
        count = max(float(count),0.)
        if count == 0 or waves == 0: return out
        price = self.primitive_price(key, kind, width, waves, cache, conflict, operands, bank_phases,
                                     memory_condition, smem_same_address_waves)
        if price is None:
            out.unknown[key] = count*waves; return out
        store_contract=None;lds_contract=None;lds_cohort=None
        if kind in ('lds_load','lds_store'):
            from .ttgir_memory_contracts import lds_independent_burst_price
            price,lds_contract=lds_independent_burst_price(self.cal,price,key,width,count)
        if kind=='vmem_store':
            from .ttgir_memory_contracts import store_completion_price
            price,store_contract=store_completion_price(self.cal,price,key,width)
        out.demand[price.resource] = price.interval*count*waves if kind != 'barrier' else 0.
        out.issue_scope = price.issue_scope
        out.service_scope = price.service_scope
        out.counter = price.counter
        out.issue_demand = dict(out.demand)
        if price.service_interval is not None and kind in ('lds_load','lds_store'):
            wave_model=getattr(self.cal,'source_lds_wave_cohort',None)
            if wave_model is not None and bank_phases:
                lds_cohort=wave_model(key, bank_phases, waves)
            ratio=lds_cohort['ratio'] if lds_cohort is not None else 1.
            out.demand['LDS_MEMORY']=price.service_interval*count*waves*ratio
            out.lds_completion_tail=max(0., price.latency-price.service_interval)
        from .ttgir_issue_scope import FRONTEND
        if price.resource in FRONTEND and out.demand[price.resource]:
            if waves == self.p.warps:
                out.wave_coverage.add(price.resource)
                out.wave_demand = {(price.resource, wave): price.interval*count for wave in range(self.p.warps)}
            else:
                out.wave_unknown_peak[price.resource] = price.interval*count
        if out.demand.get('LDS_MEMORY',0.):
            if waves==self.p.warps:
                out.wave_coverage.add('LDS_MEMORY')
                out.wave_demand.update({('LDS_MEMORY',wave):price.service_interval*count for wave in range(self.p.warps)})
            else:out.wave_unknown_peak['LDS_MEMORY']=price.service_interval*count
        # Independent elements issue over time; their dependent latency is NOT
        # multiplied by element count. True recurrence depth remains separate.
        out.latency = price.latency*max(serial_depth,1)+(max(count/max(serial_depth,1),1)-1)*price.interval
        if lds_contract and serial_depth==1:
            out.latency=price.latency+lds_contract['issue_span_after_first']
            if price.service_interval is not None:
                out.latency=max(out.latency,price.latency+max(0.,count-1)*price.service_interval)
        if kind == 'barrier': out.latency = price.latency*count; out.barriers = int(count)
        out.lookups.append({'primitive':key,'kind':kind,'inferred_instructions_per_wave':count,'issued_waves':waves,'price':price.as_dict(),
                            'inference':'TTGIR hardware-class estimate, not observed native instructions','notes':notes})
        if store_contract:out.lookups[-1]['completion_contract']=store_contract
        if lds_contract:out.lookups[-1]['lds_burst_contract']=lds_contract
        if lds_cohort:out.lookups[-1]['lds_wave_cohort']=lds_cohort
        return out

    def layout(self,typ): return self.p.layouts.linear(typ.shape,typ.layout)

    def cache_scene(self,base):
        binding = self.instance.get('tensor_shapes',{}).get(base)
        argument = self.arguments.get(base)
        if binding is None or argument is None:
            return 'HBM',{'evidence':'unavailable_locality_bound','reason':'No allocation-shape proof; retain measured backing-memory completion rather than assume a cache hit.'}
        shape = binding.get('shape',[]) if isinstance(binding,dict) else binding
        footprint = math.prod(shape)*IRType((),argument.typ.pointee).bytes
        level = capacity_scene(self.cal.cache_knees,footprint)
        return level,{'evidence':'mechanism_derived_scene','working_set_bytes':footprint,'input_shape':shape,'source':self.cal.cache_knees['source'],
                      'effective_cache_plateaus':self.cal.cache_knees.get('plateaus',[]),
                      'assumption':'Allocation footprint is a capacity scene, not actual cache state or hit probability.'}

    def _memory_spec(self,op):
        code = op.opcode; args = op.operands
        store = code in ('tt.store','hcug.buffer_store'); atomic = 'atomic_rmw' in code
        if code == 'hcug.buffer_store':
            value,base,offset = args[:3]; mask = args[3] if len(args)>3 else None
            typ = value.typ; pointer = (base,offset)
        elif code.startswith('hcug.buffer_'):
            if atomic:
                # Printed buffer atomic syntax: value, base[offset], mask.
                value, base, offset = args[:3]
                mask = args[3] if len(args) > 3 and args[3].typ.element == 'i1' else None
                typ = value.typ
            else:
                base,offset = args[:2]; mask = args[2] if len(args)>2 else None; typ = op.results[0].typ
            pointer = (base,offset)
        else:
            pointer = (args[0],None)
            # Pinned TT_LoadOp: ptr, optional mask, optional other. Store/RMW
            # have ptr, value, optional mask. The masked-off fallback is data,
            # never a lane predicate (even when it happens to have i1 type).
            mask_index = 1 if code == 'tt.load' else 2
            mask = args[mask_index] if len(args)>mask_index else None
            typ = args[1].typ if store or atomic else op.results[0].typ
        return typ,pointer,mask,store,atomic

    def memory(self,op):
        typ,pointer,mask,store,atomic = self._memory_spec(op)
        ll = self.layout(typ) if typ.shape else LinearLayout((),((),tuple(() for _ in range(6)),tuple(() for _ in range(max(0,self.p.warps.bit_length()-1))),()))
        waves = self.p.warps; registers = ll.extent('register'); ebytes = typ.bytes
        from .memory_owners import owner_coordinates, owner_properties
        coordinates = owner_coordinates(ll, waves)
        owner_flags = owner_properties(ll, waves, tuple(typ.shape))
        def in_bounds(reg, lane, warp):
            if owner_flags is not None: return owner_flags[0][reg][warp*64+lane]
            return all(x<n for x,n in zip(coordinate(reg,lane,warp),typ.shape))
        def coordinate(reg=0, lane=0, warp=0):
            return coordinates[reg][warp * 64 + lane] if coordinates is not None else ll.apply(reg,lane,warp)
        # These caches live for ONE memory operation in ONE exact evaluator
        # epoch. Vector-width probes and final geometry share values; neither
        # loop iterations nor dynamic bindings share addresses or masks.
        frame = getattr(self, 'memory_frame', None)
        if frame is None or frame['operation'] is not op or frame['evaluator'] is not self.eval:
            frame = {}
        addresses = frame.setdefault('addresses', {})
        bound_masks = frame.setdefault('bound_masks', {})
        compile_masks = frame.setdefault('compile_masks', {})
        canonical = frame.setdefault('canonical', {})
        packet_masks = frame.setdefault('packet_masks', {})
        exact_addresses = frame.setdefault('direct_addresses', {})
        template=None;predicate_estimator=None;runtime_mask=False
        from .abstract_addresses import evaluate as address_value
        if self.eval.analysis_policy.get('runtime_data_estimates'):
            from .address_templates import address_template
            template=address_template(self,op,typ,pointer)
            if mask is not None:
                from .runtime_estimates import runtime_dependent
                runtime_mask=runtime_dependent(mask)
                if runtime_mask:
                    from .predicate_estimates import estimates
                    predicate_estimator=estimates(self)
        def canonical_owner(reg,lane,warp):
            if owner_flags is not None: return owner_flags[1][reg][warp*64+lane]
            key = reg,lane,warp
            if key not in canonical: canonical[key] = ll.canonical_owner(reg,lane,warp)
            return canonical[key]
        def compile_mask(c):
            if c not in compile_masks:
                compile_masks[c]=(self.symbolic.compile_facts.get(mask,c).exact if runtime_mask else known(self.symbolic.evaluate(mask,c))) if mask is not None else 1
            return compile_masks[c]
        def address(c):
            if c in addresses: return addresses[c]
            if template is not None:
                from .address_templates import lookup
                cached=lookup(template,c)
                if cached is not None:addresses[c]=cached;return cached
            value = address_value(self.eval,pointer[0],c)
            if isinstance(value,Pointer) and pointer[1] is not None:
                value = Pointer(value.base,value.offset.plus(address_value(self.eval,pointer[1],c)),ebytes,value.address_space)
            addresses[c] = value
            exact_addresses[c] = value
            if template is not None:
                from .address_templates import remember
                remember(template,c,value)
            return value
        def enabled(c,reg,lane,warp):
            # Stores/atomics must suppress duplicate owners. Loads remain
            # available in replicated waves, since consumers still execute.
            if (store or atomic) and not canonical_owner(reg,lane,warp): return False
            if c not in bound_masks:
                estimate=predicate_estimator.estimate(mask,c) if predicate_estimator is not None else None
                if estimate is not None:
                    from ..predicate_support import exact
                    bound_masks[c]=int(estimate[0]) if exact(estimate) else None
                elif mask is not None:
                    raw = packet_masks[c] = self.eval.evaluate(mask, c)
                    bound_masks[c] = known(raw)
                else:
                    bound_masks[c] = 1
            return bound_masks[c] != 0
        sample = address(coordinate())
        is_lds = isinstance(sample,Pointer) and sample.address_space == 3
        base = sample.base if isinstance(sample,Pointer) else ''
        ticket = None
        if is_lds and store and ebytes == 4:
            from .ttgir_atomic_ticket import prove_ticket_store
            ticket = prove_ticket_store(self, op)
            if ticket is not None and base != f'shared:{ticket.destination}':
                ticket = None
        from .scalar_memory import load_form
        scalar_form = load_form(self, op, typ) if not is_lds else None
        if scalar_form == 'entry_smem' and isinstance(sample, Pointer) and sample.address_space == 1:
            # The entry proof uses CTA arguments and scalar arithmetic over
            # CTA IDs, not a wave-dependent address or a prior load.
            plan = self.primitive('s_load_dword', 'smem_load', 1, width=4, waves=waves,
                                  smem_same_address_waves=waves)
            plan.memory_base, plan.reads = base, True
            plan.geometry.append({'scalar_load_lowering': 'entry-live wave-uniform dword',
                                  'compiler_rule': 'LLVM f6ded0b: AMDGPUAnnotateUniformValues / isUniformLoad',
                                  'requested_payload_bytes': waves * 4,
                                  'completion_price': plan.lookups[-1]['price']['evidence'] if plan.lookups else 'unavailable',
                                  'merge_evidence': 'none; keep one request per source load and wave'})
            return plan
        if is_lds and atomic and hasattr(self.cal,'atomic_burst_contract'):
            from .runtime_atomics import summarized_atomic
            summary=summarized_atomic(self,op,typ,pointer,mask,sample,registers,coordinate,in_bounds,canonical_owner)
            if summary is not None:return summary
        maximum = 1 if atomic else max(1,16//ebytes)
        if getattr(self.cal, 'packet_geometry', False) and op.opcode in ('hcug.buffer_load', 'hcug.buffer_store'):
            maximum = min(maximum, ll.contiguous_registers())
            if pessimistic_axis_info(pointer[1], 'tt.contiguity') or pessimistic_axis_info(mask, 'tt.constancy'):
                maximum = 1
        proven_width = frame.get('vector')
        vector = min(maximum,registers) if proven_width is None else proven_width
        while proven_width is None and vector > 1:
            valid = True
            for reg in range(0,registers,vector):
                for warp in range(waves):
                    for lane in range(64):
                        coords = [coordinate(reg+j,lane,warp) for j in range(vector)]
                        if any(not in_bounds(reg+j,lane,warp) for j in range(vector)): continue
                        first = address(coords[0]); active = enabled(coords[0],reg,lane,warp)
                        if not self.mask_constancy.same(mask,coords):valid=False;break
                        if not isinstance(first,Pointer): valid = False; break
                        align = 128 if first.address_space == 3 else self.arguments.get(first.base).alignment if first.base in self.arguments else 1
                        g = math.gcd(align,first.offset.const*ebytes)
                        for _,coef in first.offset.terms: g = math.gcd(g,coef*ebytes)
                        if g < vector*ebytes: valid = False; break
                        for j,c in enumerate(coords[1:],1):
                            p = address(c)
                            if not isinstance(p,Pointer) or p.base != first.base or p.offset != first.offset.plus(j) or enabled(c,reg+j,lane,warp) != active:
                                valid = False; break
                        if not valid: break
                    if not valid: break
                if not valid: break
            if valid: break
            vector //= 2
        frame['vector'] = vector
        width = vector * ebytes
        out = Plan(memory_base=base, reads=not store, writes=store or atomic)
        if scalar_form == 'low_word':
            width = 4
            out.geometry.append({'scalar_load_lowering': 'only low i32 word used',
                                 'source_stride_bytes': ebytes, 'estimated_request_bytes': width})
        kind = ('lds_' if is_lds else '')+('atomic' if atomic else 'store' if store else 'load')
        if not is_lds and not atomic: kind = 'vmem_'+('store' if store else 'load')
        cache,cache_proof = self.cache_scene(base) if not is_lds else ('L2',{})
        from ..memory_service import (PacketTraffic, Traffic, active_compute_units, attach, bounded_access_footprint,
                                      packet_factors, packet_frontier)
        physical_packets = getattr(self.cal, "packet_geometry", False) and not is_lds and not atomic
        flat_seed = False
        if (physical_packets and self.p.target == 'hip:gfx936' and op.opcode == 'tt.load'
                and typ.bits == 32 and mask is not None and mask.typ.shape == typ.shape):
            from .predicate_estimates import uniform_compile_literal
            from .runtime_estimates import coordinate_axes
            axes = coordinate_axes(mask, self.p)
            flat_seed = (any(any(basis[axis] for axis in axes) for basis in ll.bases[1])
                         and (len(op.operands) == 2 or
                              uniform_compile_literal(self.symbolic, op.operands[2]) == (True, 0.)))
        from .memory_access import default_cache
        raw_buffer_admission = (getattr(self.cal, 'raw_buffer_admission', None)
                                if op.opcode in ('hcug.buffer_load', 'hcug.buffer_store') and self.p.target == 'hip:gfx936'
                                and self.p.wave_size == 64 and default_cache(op) else None)
        matched_packets = True
        packets = PacketTraffic() if physical_packets else None
        wave_ready = [0.] * waves
        argument=self.arguments.get(base)
        from .ttgir_wave_lines import MAX_COHORT_WAVE_PACKETS
        bind_cohort_waves = (op.opcode == 'hcug.buffer_load' and width < 4 and default_cache(op)
                             and getattr(self, 'buffer_cohort_capacity', 0)
                             and waves * (ll.unique_extent('register') // vector) <= MAX_COHORT_WAVE_PACKETS)
        from .mask_templates import conditional_line_spans, runtime_mask_partition
        mask_partition = runtime_mask_partition(self, mask, ll) if bind_cohort_waves else None
        bind_raw_waves = (physical_packets and getattr(self, 'source_operand_frontiers', False)
                          and (raw_buffer_admission is not None or
                               op.opcode == 'hcug.buffer_store' and default_cache(op))
                          and 2 <= waves <= 16 and argument is not None
                          and (bind_cohort_waves or ll.unique_extent('register') <= vector * (1 if store else 4))
                          and math.gcd(argument.alignment, 64) >= 8)
        bind_request_waves = False
        if (bind_raw_waves and not store and getattr(self.cal, 'price_feasible_memory', False)
                and self.eval.analysis_policy.get('runtime_data_estimates')):
            from .runtime_estimates import runtime_dependent
            bind_request_waves = runtime_mask or any(runtime_dependent(v) for v in pointer if v is not None)
        traffic=Traffic(store,getattr(argument,'alignment',1))
        footprint = traffic.footprint_counts() if physical_packets else ()
        suf = 'b128' if width == 16 else 'b64' if width == 8 else 'b32' if width >= 4 else ('b16' if store else 'u16') if width == 2 else ('b8' if store else 'u8')
        if is_lds:
            primitive = ('ds_write_' if store else 'ds_read_')+suf
            if atomic: primitive = 'ds_add_'+('rtn_' if op.results and any(self.uses[v.uid] for v in op.results) else '')+'u32'
        else:
            path = 'buffer' if op.opcode.startswith('hcug.') else 'global'
            if atomic:
                predicate = op.attrs.get('predicate', 'unknown')
                isa_rmw = {'max': 'smax', 'min': 'smin', 'xchg': 'swap'}.get(predicate, predicate)
                primitive = f'{path}_atomic_{isa_rmw}'
            else:
                primitive = path + ('_store_' if store else '_load_')
                primitive += ('dwordx4' if width == 16 else 'dwordx2' if width == 8 else 'dword' if width >= 4
                                        else ('short' if store else 'ushort') if width == 2 else ('byte' if store else 'ubyte'))
        maximum_latency = 0.; issued_positions = 0; seen_requests = set()
        oob_packets = 0
        atomic_requests = []
        atomic_routes = []
        cohort_capable = is_lds and atomic and hasattr(self.cal, 'atomic_burst_contract')
        if atomic:
            from .runtime_atomics import lds_cohort_route, uniform_wave_words
        for reg in range(0,registers,vector):
            offsets,active = [],[]; lds_lanes = []; mask_states=[];compile_mask_states=[];request_coordinates=[];runtime_active=[]
            for warp in range(waves):
                for lane in range(64):
                    c = coordinate(reg,lane,warp); on = enabled(c,reg,lane,warp) and in_bounds(reg,lane,warp)
                    request_coordinates.append(c)
                    eligible=in_bounds(reg,lane,warp) and (not (store or atomic) or canonical_owner(reg,lane,warp))
                    bound=bound_masks.get(c)
                    mask_states.append('excluded_owner_or_shape' if not eligible else 'unresolved' if bound is None else 'known_false' if bound==0 else 'known_true')
                    compile_value=compile_mask(c)
                    compile_mask_states.append('excluded_owner_or_shape' if not eligible else 'unresolved' if compile_value is None else 'known_false' if compile_value==0 else 'known_true')
                    addr = address(c); offset = addr.offset.times(ebytes) if isinstance(addr,Pointer) else None
                    offsets.append(offset); active.append(on)
                    # A lane kept active only because its mask bit provably
                    # depends on runtime data is feasible traffic, not known
                    # traffic. Non-runtime unresolved masks stay in the point.
                    runtime_active.append(on and predicate_estimator is not None and mask_states[-1]=='unresolved'
                                          and not getattr(self.cal,'price_feasible_memory',False))
                    if is_lds:
                        lds_lanes.append({'active':on,'unknown':offset is None,'constant':offset.const if offset else 0,'bank_terms':list(offset.terms) if offset else [],'symbol_group':repr(offset.terms) if offset else '?'})
            # Value equality in a bound launch is not compiler CSE. Only
            # duplicate logical SSA coordinates can eliminate a load packet.
            request_key = (tuple(request_coordinates), tuple(compile_mask_states)) if physical_packets else (tuple(offsets),tuple(active))
            if not atomic and request_key in seen_requests: continue
            seen_requests.add(request_key)
            footprint_delta = ()
            if not is_lds and not atomic:
                traffic.add(offsets,active,width,runtime_active)
                if footprint:
                    after = traffic.footprint_counts()
                    footprint_delta = tuple((r, new - old) for (r, new), (_, old) in zip(after, footprint))
                    footprint = after
            # TTGIR already has the complete bank-term rows below. Avoid
            # building and hashing the legacy LLVM rows only to overwrite them.
            geom = Access(kind,width,base,offsets,active,op.block,str(op.uid),'TTGIR symbolic ownership').geometry(include_lds_offsets=False)
            if not atomic or self.eval.analysis_policy.get('runtime_data_estimates'):
                from .mask_templates import bounded_geometry
                geom=bounded_geometry(self,mask,request_coordinates,offsets,active,width,geom)
            geom['source'] = 'TTGIR SSA + LinearLayout hardware coordinates'; geom['register_group'] = reg; geom['vector_elements'] = vector
            if (self.eval.analysis_policy.get('runtime_data_estimates') and self.eval.analysis_policy.get('nonlinear_runtime_value_atoms') and
                    any(getattr(v,'runtime_data_dependent',False) for v in pointer if v is not None)):
                geom['runtime_address_estimate']={'kind':'structural address with unavailable SSA coordinate classes',
                    'affine_offsets_retained':True,'broadcast_identity_retained':True,'compiler_integer_congruence_retained':True,
                    'distinct_unproved_coordinates_assumed_independent':True,'tensor_contents_observed':False}
            from .ttgir_masks import evidence
            geom['mask_evidence']=evidence(mask_states,compile_mask_states)
            geom['unknown_control']=geom['mask_evidence']['bound_context_counts']['unresolved']>0
            if (physical_packets and op.opcode == 'hcug.buffer_load' and width in (1, 2)
                    and default_cache(op)):
                # HCU BufferOpsEmitter selects an OOB sentinel in the
                # same vaddr operand. Even equal *valid* addresses can
                # prove offen if some lanes select a different value.
                if any(len({x for x,on in zip(offsets[i:i+64],active[i:i+64]) if on and x is not None}) > 1
                       for i in range(0,len(offsets),64)):
                    geom['raw_buffer_vaddr_proof'] = 'divergent enabled offsets'
                elif mask is not None:
                    from .ttgir_buffer_oob import masked_vaddr_diverges
                    if masked_vaddr_diverges(offsets, active, mask_states):
                        geom['raw_buffer_vaddr_proof'] = 'valid offset and OOB sentinel'
            if bind_raw_waves and raw_buffer_admission is not None and not geom['unknown_control']:
                from .ttgir_buffer_oob import masked_load_issue_waves
                masked = masked_load_issue_waves(self, op, width, mask_states, compile_mask_states)
                if masked:
                    geom['oob_load_issue_waves'] = masked
            if is_lds:
                geom['lds_lane_offsets'] = lds_lanes
                if self.eval.analysis_policy.get('runtime_data_estimates'):
                    from .runtime_estimates import runtime_dependent
                    geom['runtime_data_address_unknown']=any(runtime_dependent(value) for value in pointer if value is not None)
            if any(runtime_active) and any(w['active_lanes'] for w in geom['waves']):
                # Compile-proven lanes only: a possibly-active lane whose bit
                # depends on runtime data is a feasible request, not a known
                # one. An issued instruction still makes at least one request
                # covering at least one line, so each feasible wave keeps a
                # unit floor; the dense remainder stays in the disclosed
                # runtime_mask_bound above.
                from ..memory_geometry import wave_geometry
                point_waves=wave_geometry(offsets,[on and not runtime for on,runtime in zip(active,runtime_active)],width,64,64,expression)
                geom['point_waves']=point_waves
            issued = sum(w['active_lanes'] > 0 for w in geom['waves'])
            if not issued:
                if physical_packets and op.opcode == 'hcug.buffer_load':
                    from .ttgir_buffer_oob import retained_oob_load
                    retained = retained_oob_load(self, op, geom, primitive, width)
                    if retained is not None:
                        raw, setup = retained
                        from .ttgir_issue_scope import assign_work
                        assign_work(setup, {0: 1.})
                        part = assign_work(Plan().add(setup).add(raw), {0: 1.})
                        part._issue_scope_ready = True
                        maximum_latency = max(maximum_latency,
                            packet_frontier(wave_ready, {0: 1.}, part.latency, part.wave_demand))
                        out.add(part, serial=False)
                        geom['runtime_oob_buffer_issue'] = True
                        oob_packets += 1
                        out.issue_packets.append(dict(register_group=reg, vector_elements=vector, plan=part,
                            address_setup=setup, transfer_latency=raw.latency, width=width,
                            footprint_growth=footprint_delta, packet_line_bytes=0, retained_oob=True))
                # The emitted access still has an origin/width when this
                # bound launch class makes no requests. Preserve zero geometry
                # for cross-layer binding; do not invent backing traffic.
                out.geometry.append(geom)
                continue
            phase_tail = 0.
            phase_tails = ()
            condition = None
            issue_only_waves, store_owner_select = geom.get('oob_load_issue_waves', ()), False
            if physical_packets and op.opcode == 'hcug.buffer_store':
                from .ttgir_buffer_oob import store_issue_waves
                issue_only_waves, store_owner_select = store_issue_waves(self, op, ll, reg, geom)
            if atomic:
                wave_words = tuple(
                    uniform_wave_words(offsets[wave * 64:(wave + 1) * 64], active[wave * 64:(wave + 1) * 64])
                    for wave, info in enumerate(geom['waves']) if info['active_lanes']
                ) if not geom['unknown_control'] else ()
                if cohort_capable:
                    atomic_requests.append((issued, tuple(w['active_lanes'] for w in geom['waves'])))
                    atomic_routes.append(wave_words)
                    out.geometry.append(geom)
                    continue
                returned = any(self.uses[value.uid] for value in op.results)
                if not is_lds and (typ.element != 'i32' or not typ.shape):
                    part = Plan(unknown={f'unmodeled_vmem_atomic:{typ.element}:scalar={not typ.shape}': issued})
                else:
                    conditions = {len(words) for words in wave_words}
                    unique = next(iter(conditions)) if len(conditions) == 1 and 0 not in conditions else None
                    # Match the naturally aligned hot-line probe. Unknown
                    # base phases use the measured scene envelope.
                    aligned = (getattr(argument, 'alignment', 1) % 64 == 0 and
                               all(words[0].const % 64 == 0 and
                                   all(coefficient % 64 == 0 for _, coefficient in words[0].terms)
                                   for words in wave_words if words))
                    condition = ('warm-wave', unique) if not is_lds and aligned and unique else None
                    repeated_global_word = primitive == 'global_atomic_add' and unique == 1
                    word_port = (repeated_global_word and returned
                                 and op.attrs.get('atomic_order') == 'relaxed'
                                 and getattr(self.cal, 'device_atomic_word_ticks', None))
                    if word_port:
                        condition = ('warm-wave', 1)
                    operands = 'glc' if returned else ''
                    part = self.primitive(primitive, kind, 1, width, issued, operands=operands,
                                          memory_condition=condition)
                    if repeated_global_word and not returned:
                        part.unknown['intra_wave_atomic_reduction:add:i32'] = issued
                    if condition:
                        geom['atomic_words_per_wave'] = unique
                    if word_port and not part.unknown:
                        work = part.demand.pop('VMEM')
                        part.demand['VMEM_ATOMIC_CU'] = work
                        part.issue_demand = dict(part.demand)
                        part.wave_coverage.clear()
                        part.wave_demand.clear()
                        part.wave_unknown_peak.clear()
                        part.service_scope = 'cu_shared'
                        geom['atomic_cu_port_ticks'] = work
                        geom['atomic_cu_return_tail'] = max(0., part.latency - work / issued)
                        part.lookups[-1]['price']['service_scope'] = 'cu_shared'
                        part.lookups[-1]['price']['service_resource'] = 'VMEM_ATOMIC_CU'
                        if all(words == wave_words[0] for words in wave_words):
                            c = next(c for c, enabled_lane in zip(request_coordinates, active) if enabled_lane)
                            fixed = address_value(self.symbolic, pointer[0], c)
                            word = wave_words[0][0]
                            known_byte = (fixed.offset.times(4).known()
                                          if isinstance(fixed, Pointer) and fixed.base == base else None)
                            if known_byte is not None and word.known() == known_byte:
                                geom['atomic_fixed_byte_offset'] = word.const
                                geom['atomic_device_port_ticks'] = word_port * issued
                if not is_lds and op.attrs.get('atomic_order') not in (None, 'relaxed'):
                    order = op.attrs['atomic_order']
                    scope = op.attrs.get('atomic_scope', 'unknown')
                    part.unknown[f'ordered_vmem_atomic:{scope}:{order}'] = issued
            elif is_lds:
                if ticket is not None and primitive == 'ds_write_b32' and width == 4:
                    # Different positive monotonic tickets in one 32-word
                    # window select different dword banks. Still price every
                    # feasible wave packet and keep its normal issue/return.
                    bank = {'factor': 1, 'evidence': 'unique, in-bounds atomic tickets in one LDS bank row'}
                    geom['atomic_ticket_store'] = {'counter': ticket.counter, 'destination': ticket.destination,
                                                   'cap': ticket.cap, 'maximum_increments': ticket.maximum_increments}
                else:
                    bank = self.cal.phase_conflict(primitive, geom)
                part = self.primitive(primitive,kind,1,width,issued,conflict=bank['factor'])
                geom['bank_conflict'] = bank
            elif physical_packets:
                if kind == 'vmem_load' and width in (1, 2):
                    if default_cache(op):
                        if path == 'buffer' and geom.get('raw_buffer_vaddr_proof'):
                            condition = ('default', 'offen')
                        elif path == 'global':
                            condition = ('default', ('vgpr64', 'sgpr_vgpr'))
                emitted_waves = issued + len(issue_only_waves)
                part = self.primitive(primitive,kind,1,width,emitted_waves,cache=cache,memory_condition=condition)
                factors = packet_factors(self.cal, width=width, store=store, waves=geom['waves'], cache=cache,
                                         path='buffer' if primitive.startswith('buffer') else 'global',
                                         admission=raw_buffer_admission)
                # An OOB-only wave still occupies the encoder/VMEM issue slot,
                # but does not touch any line or incur lane topology service.
                if issue_only_waves:
                    factors.update(dict.fromkeys(issue_only_waves, 1.))
                    geom['issue_only_buffer_waves'] = issue_only_waves
                issued_cost = part.issue_demand.get('VMEM', 0.) / emitted_waves
                if issued_cost:
                    issue = issued_cost * sum(factors.values())
                    part.issue_demand['VMEM'] = part.demand['VMEM'] = issue
                geom['wave_issue_factors'] = factors
                phase_price = getattr(self.cal, 'raw_buffer_phase_tail', None) if raw_buffer_admission else None
                if phase_price is not None and not geom['unknown_control'] and geom['address_ranges_complete']:
                    phase_tails = tuple(phase_price(width, w['lines'], w['phase32_lines'], store=store)
                                        if w['active_lanes'] == 64 and w['groups'] == 1 and w['offset_min'] % 64 == 0
                                        else 0. for w in geom['waves'])
                    phase_tail = max(phase_tails, default=0.)
                if phase_tail:
                    geom['phase_drain_extra_ticks'] = phase_tail
                    base_raw = part.latency
                    part.latency += phase_tail
                geom['cache_scene'] = {'level': cache, **cache_proof}
                matched_packets &= packets.add(geom['waves'],width,issued,unknown=geom['unknown_control'])
            else:
                # Price every feasible physical request. SSA identities retain
                # equality/contradictions; unavailable data has no probability.
                expected_issued=issued
                point_waves=geom.get('point_waves') or geom['waves']
                average_active = sum(w['active_lanes'] for w in point_waves)/max(expected_issued,1e-30)
                average_lines = sum(w['lines'] for w in point_waves)/max(expected_issued,1e-30)
                phase_lines = sum(w.get('phase32_lines',w['lines']) for w in point_waves)/max(expected_issued,1e-30)
                if geom.get('point_waves') is not None:
                    average_active=max(average_active,1.);average_lines=max(average_lines,1.);phase_lines=max(phase_lines,1.)
                topo = self.cal.topology(width,store,average_active,average_lines,cache=cache,path='buffer' if primitive.startswith(('buffer','scratch')) else 'global',phase32_lines=phase_lines)
                part = self.primitive(primitive,kind,1,width,issued,cache=cache)
                for resource in part.demand: part.demand[resource] *= topo['factor']
                geom['topology'] = topo; geom['cache_scene'] = {'level':cache,**cache_proof}
            address_setup = None
            transfer_latency = part.latency
            if op.opcode.startswith('hcug.buffer_') and (mask is not None or store_owner_select):
                # BufferOpsEmitter::fillCommonArgs selects an out-of-bounds
                # offset for masked lanes. This is address-generation work,
                # not another memory transaction. Width/coalescing changes
                # alter the number of such selects. Runtime values remain
                # symbolic when proving an unconditional predicate.
                unconditional = not store_owner_select and all(
                    compile_mask(coordinate(reg,lane,warp)) == 1 for warp in range(waves) for lane in range(64))
                if not unconditional:
                    address_setup = self.primitive('v_cndmask_b32','valu',1,waves=issued+len(issue_only_waves),notes='Pinned HCU buffer emitter masks byte offsets with a select to the OOB sentinel; one select per vector request.')
                    part = Plan().add(address_setup).add(part)
                    geom['inferred_buffer_offset_predication'] = True
            elif flat_seed and any(state in ('known_false', 'unresolved') for state in request_key[1]):
                # The masked flat-load merge supplies the false vector from
                # a seeded physical destination. Buffer OOB returns zero on
                # its own and uses the independent offset rule above.
                address_setup = self.primitive('v_mov_b32', 'valu', vector, waves=issued,
                                               notes='Seed each dword of the masked HCU global load result.')
                part = Plan().add(address_setup).add(part)
                geom['global_load_passthrough_dwords'] = vector
            # Independent memory requests overlap; retain a single tail plus
            # the issue/drain span, not sum(request latency).
            from .ttgir_issue_scope import assign_work
            owners = {wave: 1. for wave, info in enumerate(geom['waves']) if info['active_lanes'] > 0}
            issuing = owners.copy()
            issuing.update(dict.fromkeys(issue_only_waves, 1.))
            assign_work(part, issuing)
            if address_setup is not None:
                assign_work(address_setup, issuing)
            if physical_packets:
                if issued_cost:
                    part.wave_demand.update({('VMEM', wave): issued_cost * factor for wave, factor in factors.items()})
                maximum_latency = max(maximum_latency, packet_frontier(
                    wave_ready, owners, part.latency, part.wave_demand, issue_only=issue_only_waves))
            else:
                interval = max((item['price']['interval'] for item in part.lookups),default=0.)
                maximum_latency = max(maximum_latency,part.latency+issued_positions*interval)
            part._issue_scope_ready = True
            issued_positions += 1; out.add(part,serial=False); out.geometry.append(geom)
            packet = {'register_group':reg,'vector_elements':vector,'plan':part}
            if kind == 'vmem_load' and getattr(self, 'bind_vmem_return_geometry', False):
                packet['return_geometry'] = VmemReturnGeometry(
                    primitive, width, condition, tuple(geom['waves']) if physical_packets else (),
                    issue_only_waves, issued, phase_tail, bool(raw_buffer_admission))
            if phase_tail:
                packet.update(phase_completion_delta=phase_tail, calibrated_raw=base_raw,
                              wave_phase_completion_deltas=phase_tails)
            if address_setup is not None:
                packet.update(address_setup=address_setup, transfer_latency=transfer_latency)
            if physical_packets:
                packet.update(width=width, footprint_growth=footprint_delta,
                              packet_line_bytes=64*sum(row['lines'] for row in geom['waves']))
            if mask_partition is not None and geom['unknown_control'] and geom['address_ranges_complete']:
                packet['conditional_line_spans'] = conditional_line_spans(
                    mask_partition, request_key[0], offsets, active, width)
            if bind_raw_waves and not geom['unknown_control'] and geom['address_ranges_complete']:
                from .ttgir_wave_lines import bind_wave_lines
                packet['wave_line_spans'] = bind_wave_lines(offsets, active, width, geom['waves'], argument.alignment)
                if geom.get('oob_load_issue_waves'):
                    packet['oob_load_issue_waves'] = geom['oob_load_issue_waves']
            if (bind_cohort_waves and bind_raw_waves and geom['address_ranges_complete']
                    and 'runtime_mask_bound' in geom and not geom.get('oob_load_issue_waves')):
                from .ttgir_wave_lines import bind_wave_lines
                packet['feasible_wave_lines'] = bind_wave_lines(offsets, active, width, geom['waves'],
                                                               argument.alignment, feasible_mask=True)
            if (bind_request_waves and packet.get('wave_line_spans') is None
                    and geom['address_ranges_complete'] and not geom.get('oob_load_issue_waves')
                    and (not geom['unknown_control'] or 'runtime_mask_bound' in geom)):
                # Feasible EXEC and different symbolic origins can still
                # describe which wave owns each *priced* physical request.
                # They do not prove a cache line match or local/zero reply.
                from .ttgir_wave_lines import WaveRequests
                requests = WaveRequests.from_geometry(geom['waves'])
                if requests is not None:
                    packet['wave_request_lines'] = requests
            out.issue_packets.append(packet)
        if not is_lds and not atomic:
            direction = 'store' if store else 'load'
            units = active_compute_units(self.cal, self.eval.grid)
            if packets is None:
                attach(out,self.cal,traffic.quantity,direction,cache,units,primitive,
                       conditional_quantity=traffic.conditional_quantity)
            else:
                quantities = packets.quantities(traffic.quantity)
                request_bytes = sum(quantities.values())
                backing = None
                if ((store or (op.opcode == 'tt.load' and cache == 'HBM')) and default_cache(op)
                        and self.p.target == 'hip:gfx936' and len(out.issue_packets) > 1):
                    from ...core.source_grid import resident_capacity
                    backing = bounded_access_footprint(
                        traffic, request_bytes, math.prod(self.eval.grid), resident_capacity(self.cal))
                if backing is not None:
                    # The packets retain their issue and RAW/drain costs.
                    # Charge backing at the whole-access clock, since a
                    # shared line does not have a proved packet owner.
                    attach(out, self.cal, backing, direction, cache, units, primitive)
                    quotas = ()
                    packet_contract = 'whole-access backing within the calibrated line window'
                else:
                    for matched, quantity in quantities.items():
                        attach(out,self.cal,quantity,direction,cache,units,primitive,full_packets=matched)
                    # A permitted ABI base phase can expand the line
                    # footprint beyond the pointer-relative packet sum.
                    if traffic.quantity > sum(packets.bytes.values()) and out.issue_packets:
                        residue, _ = max(footprint, key=lambda row: (row[1], -row[0]))
                        quotas = tuple(dict(p['footprint_growth']).get(residue, 0) for p in out.issue_packets)
                        packet_contract = 'first touches at a common maximum-footprint base phase'
                    else:
                        quotas = tuple(p['packet_line_bytes'] for p in out.issue_packets)
                        packet_contract = 'physical request lines of each packet'
                    from .memory_access import PacketQuota
                    out.packet_quota = PacketQuota.certify(request_bytes, quotas, out.issue_packets, out.geometry)
                trace = {'physical_packet_bytes': request_bytes, 'compulsory_footprint_bytes': traffic.quantity,
                         'device_packet_quotas': quotas, 'device_packet_contract': packet_contract}
                if backing is not None:
                    trace[f'backing_{direction}_bytes'] = backing
                out.geometry.append(trace)
        if cohort_capable:
            if not atomic_requests:return out
            from .runtime_atomics import atomic_wave_proof, bind_nonreturn_enqueue, direct_local_index, estimate_cohort
            shapes={counts for _,counts in atomic_requests}
            issued=atomic_requests[0][0];count=len(atomic_requests)
            route = lds_cohort_route(atomic_routes[0]) if all(w == atomic_routes[0] for w in atomic_routes) else None
            support = dict(unique=route[0], scene=route[1],
                           proof='Equal affine word sets and exact equal lane multiplicities within the current CTA'
                           ) if route else None
            same_word = route == (1, 'shared_wave_addresses') and direct_local_index(pointer, sample) is not None
            eligible=(self.p.target=='hip:gfx936' and self.p.wave_size==64 and op.attrs.get('predicate')=='add' and typ.element=='i32' and len(shapes)==1 and
                      all(n in (0,64) for n in atomic_requests[0][1]) and support is not None)
            cohort=self.cal.atomic_burst_contract(primitive,count,issued,support['unique'],scene=support['scene']) if eligible else None
            if cohort is None:
                cohort=estimate_cohort(self,op,typ,pointer,mask,primitive,atomic_requests)
                if cohort is not None:
                    out.geometry.append({'analysis_approximation':cohort.proof})
                    support={'runtime_routing_estimate':True,'allocation_elements':cohort.proof['allocation_elements']}
            if cohort is None:
                signature=(op.attrs.get('predicate'),typ.element,tuple(sorted(shapes)),count,support['unique'] if support else None)
                out.unknown['unmatched_LDS_atomic_completion:'+repr(signature)]=1
                out.reason='No condition-matched finite atomic completion/shared-address service contract; drained batch slope is not a completion latency.'
                return out
            out.latency=cohort.completion
            out.demand[cohort.price.resource]=cohort.service_work
            out.lookups.append({'primitive':primitive,'kind':kind,'inferred_instructions_per_wave':count,
                'issued_waves':issued,'price':cohort.price.as_dict(),
                'inference':'TTGIR hardware-class estimate, not observed kernel ISA',
                'notes':'One homogeneous register request cohort; shared-address physical service is CU-scoped.',
                'atomic_burst_contract':{**cohort.proof,'address_support':support}})
            out.reason=cohort.proof['contract']
            bind_nonreturn_enqueue(self, out, primitive, atomic_requests)
            out.atomic_wave_release = atomic_wave_proof(self, op, primitive, cohort, atomic_requests, same_word)
            return out
        if 'VMEM_ATOMIC_CU' in out.demand:
            tail = max(geometry.get('atomic_cu_return_tail', 0.) for geometry in out.geometry)
            maximum_latency = max(maximum_latency, out.demand['VMEM_ATOMIC_CU'] + tail)
        out.latency = maximum_latency
        out.oob_buffer_report = 0 < oob_packets == len(out.issue_packets)
        if (ticket is not None and out.issue_packets and primitive == 'ds_write_b32' and vector == 1 and width == 4
                and not out.unknown and all('atomic_ticket_store' in row for row in out.geometry
                                            if any(v['active_lanes'] for v in row.get('waves', ())))):
            out.ticket_store = ticket
        if not is_lds and not atomic and not oob_packets and (not physical_packets or matched_packets):
            from .ttgir_vmem_bursts import apply_burst_contract
            apply_burst_contract(self,out,width)
        out.reason = 'Vector width from symbolic consecutive lane-owned addresses, pointer divisibility and equal masks; requests use measured phase/transaction geometry.'
        return out

    def local_memory(self, op):
        from .ttgir_local_lds import local_transfer
        return local_transfer(self, op)

    def conversion_facts(self, op):
        """The same directed physical exchange serves liveness and lowering."""
        from .analysis_context import program_facts
        source, dest = op.operands[0].typ, op.results[0].typ
        a, b = self.layout(source), self.layout(dest)
        width = max(dest.bits, 8)
        facts = program_facts(self.p).conversions
        key = a, b, width
        if key not in facts:
            proof = a.conversion_to(b)
            decomposition = None
            if proof['kind'] == 'wave':
                try:
                    decomposition = wave_decomposition(a, b, width)
                except InputError as exc:
                    decomposition = {'algorithm': 'warp_shared', 'notes': str(exc),
                                     'source': 'conservative source-policy shared fallback for non-subpermutation map'}
            facts[key] = proof, decomposition
        return a, b, *facts[key]

    def conversion(self,op):
        source, dest = op.operands[0].typ, op.results[0].typ
        a, b, proof, decomposition = self.conversion_facts(op)
        kind = proof['kind']
        out = Plan(reason=proof['proof']); out.geometry.append({'ownership_conversion':proof})
        if kind == 'register': return out  # pure register renaming, not a transfer
        if kind == 'cluster': out.unknown['unmodeled_distributed_shared_conversion'] = 1; return out
        words = math.ceil(b.unique_extent('register')*max(dest.bits,8)/32)
        wave_shared = False
        if kind == 'wave':
            out.geometry.append({'wave_exchange_decomposition':decomposition})
            if decomposition['algorithm'] != 'warp_shared':
                shuffles = decomposition['shuffle_words_per_lane']; selects = decomposition['select_words_per_lane']
                transfer = self.primitive('ds_bpermute_b32','shuffle',shuffles,4,notes='Source-pinned '+decomposition['algorithm']+' shuffle count after removing broadcasts and packing.')
                mixed = decomposition['mixed_transpositions']
                lane_identity = decomposition['lane_permutation_identity']
                if self.p.target == 'hip:gfx936' and len(mixed) == 1 and shuffles and selects and (
                        not lane_identity or mixed[0][1] in (4, 5)):
                    # CDNA3 shuffleIdx is bpermute, as is xor32. xor16 is
                    # the DS swizzle path. The pre/post data selection is
                    # a real split in HCU transferWithinWarp{Swap,Ship}.
                    if lane_identity and mixed[0][1] == 4:
                        transfer = self.primitive('ds_swizzle_b32', 'shuffle', shuffles, 4)
                    ship = decomposition['algorithm'] == 'ship'
                    prepare_count = shuffles if ship else selects / 2
                    select, kind = ('v_perm_b32', 'conversion') if dest.bits < 32 else ('v_cndmask_b32', 'valu')
                    prepare = self.primitive(select, kind, prepare_count, notes='Register preparation before the real DS shuffle.')
                    wait = self.primitive('s_waitcnt', 'salu', notes='One decode/issue slot for the internal LGKM consumer.')
                    finish = self.primitive(select, kind, selects - prepare_count, notes='Dependent v_perm/cndmask on the returned DS word.')
                    out.add(prepare).add(transfer).add(wait, serial=False).add(finish)
                    out.mixed_shuffle_pipeline = prepare, transfer, wait, finish
                    return out
                from .ttgir_workitem_index import shuffle_lane_byte_setup
                setup = shuffle_lane_byte_setup(self, decomposition)
                if setup is not None:
                    out.add(setup)
                    out.independent_shuffle_index = setup, transfer
                out.add(transfer)
                if selects:
                    out.add(self.primitive('v_perm_b32' if dest.bits<32 else 'v_cndmask_b32','conversion' if dest.bits<32 else 'valu',selects,notes='Source-pinned mixed lane/register bit-swap selections.'))
                return out
            wave_shared = exchange_uses_wave_barrier(a, b, kind, self.p.warps)
        # The compiler chooses a GF(2) shared offset map; compose ownership
        # into that map and match actual load/store phases against gfx936
        # measurements. No conflict-free or row-major scratch assumption.
        try: exchange = shared_exchange_map(a,b,max(dest.bits,8))
        except InputError as exc:
            out.unknown['unmodeled_shared_swizzle_map'] = 1.;out.reason = str(exc);return out
        out.scratch_bytes = exchange.scratch_bytes
        # The pinned conversion policy reuses the same scratch tile per
        # repetition: store -> publication -> load -> reuse fence. Requests
        # within a direction/repetition are independent, but are a real burst,
        # not a list of drained single-request calibration scenes.
        from .ttgir_lds_requests import append_packet, issue_bursts, packet_profiles
        from .ttgir_local_lds import ds_opcode
        directions = {True: defaultdict(list), False: defaultdict(list)}
        phase_evidence = []
        for is_store, layout in ((True, a), (False, b)):
            layout = remove_register_broadcasts(layout)
            for register, vector, repetition in exchange.register_groups(layout):
                width = vector * max(1, exchange.bitwidth // 8)
                primitive = ds_opcode(is_store, width)
                geometry = exchange.geometry(layout, register, vector, self.p.warps)
                bursts, conflict = packet_profiles(self, primitive, width, geometry)
                for burst in bursts:
                    append_packet(directions[is_store][repetition], burst)
                phase_evidence.append({'shared_primitive': primitive, 'repetition': repetition,
                                       'vector_bytes': width, 'lds_phase': conflict})
        def phase(plan):
            out.add(plan)
            out.ordered_phases.append(plan)
        owners = tuple(range(self.p.warps))
        for repetition in range(exchange.repetition_count):
            if repetition and not wave_shared:
                phase(self.primitive('s_barrier', 'barrier'))
            for is_store in (True, False):
                bursts = directions[is_store][repetition]
                plan = issue_bursts(self, 'lds_store' if is_store else 'lds_load', bursts,
                                    measure_short_read=not is_store)
                phase(plan)
                if is_store and not wave_shared:
                    phase(self.primitive('s_barrier', 'barrier'))
        if (self.p.target == 'hip:gfx936' and self.p.wave_size == 64 and self.p.warps > 1
                and not wave_shared and exchange.repetition_count == 1):
            def homogeneous(bursts):
                return len(bursts) == 1 and bursts[0][0].owners == owners

            # The pinned lowering takes each store's value from its own
            # wave and publishes that tile before the destination reads.
            # Preserve all duplicate address issuers; do not claim that a
            # wave is the only writer to a bank or a scratch coordinate.
            out.ordered_phases[0].layout_scratch_wave_store = homogeneous(directions[True][0])
            out.ordered_phases[-1].layout_scratch_wave_read = homogeneous(directions[False][0])
        if (getattr(self.cal, 'packet_geometry', False) and self.p.target == 'hip:gfx936' and
                self.p.warps == 1 and wave_shared and source.element == dest.element == 'bf16' and
                len(out.ordered_phases) == 2 and exchange.repetition_count == 1):
            from .ttgir_local_lds import conversion_read_stream
            out.ordered_phases[-1].lds_packet_stream = conversion_read_stream(b, exchange, dest.bytes, directions[False][0])
        out.geometry.extend(phase_evidence)
        out.geometry.append({'shared_exchange_map':exchange.as_dict(),'shared_conversion_scratch_bytes':out.scratch_bytes,
                             'register_repetitions':exchange.repetition_count,'common_shared_vector_elements':1<<len(exchange.vector),'warp_synchronous':wave_shared,
                             'swizzle_evidence':'source-pinned GF(2) map and measured gfx936 read/write phase geometry'})
        return out

    def reduction_combiner(self,combiner,count=1,waves=None,serial_depth=1):
        out=Plan()
        keys={'arith.addf':'v_add_f32','arith.subf':'v_add_f32','arith.mulf':'v_mul_f32',
              'arith.maxnumf':'v_max_f32','arith.minnumf':'v_min_f32','arith.addi':'v_add_u32',
              'arith.xori':'v_xor_b32','arith.andi':'v_and_b32','arith.ori':'v_or_b32',
              'arith.select':'v_cndmask_b32'}
        for inner in combiner:
            components=max(1,math.ceil(inner.results[0].typ.bits/32)) if inner.results else 1
            out.add(self.primitive(keys.get(inner.opcode,'v_add_u32'),'valu',count*components,waves=waves,serial_depth=serial_depth*components,
                                   notes='TTGIR reduction combiner '+inner.opcode+'; '+str(components)+' 32-bit result components.'+(' Ordered serial recurrence within each output.' if serial_depth>1 else '')))
        if not combiner:out.add(self.primitive('v_add_f32','valu',count,waves=waves,serial_depth=serial_depth))
        return out

    def dpp_combine(self,combiner,outputs,updates=1,fusion_allowed=True,waves=None, *, pinned_form=False):
        move=self.primitive('v_mov_b32_dpp','shuffle',outputs*updates,waves=waves,notes='Pinned ROCDL DPP update before reduction combiner.')
        combine=self.reduction_combiner(combiner,outputs,waves)
        if not fusion_allowed or (self.backend_scenario!='fused_dpp' and not pinned_form):
            return move.add(combine)
        if not move.lookups or not combine.lookups:return move.add(combine)
        a,b=move.lookups[0]['price'],combine.lookups[0]['price']
        # Routing and arithmetic coexist in a source-modified VOP. This fixed
        # max is a primitive-family witness, not a fitted fused-opcode price.
        price=Price(max(a['latency'],b['latency']),max(a['interval'],b['interval']),'VALU',
                    a['source']+' + '+b['source'],'mechanism_derived',
                    'Legal DPP source-modifier witness: max(routing, ALU) contracts; no fused-opcode measurement asserted.')
        issued=self.p.warps if waves is None else waves
        per_wave = price.interval * outputs
        demand = {'VALU': per_wave * issued}
        fused = Plan(latency=price.latency + max(0, outputs - 1) * price.interval,
                     demand=demand, issue_demand=dict(demand), issue_scope=price.issue_scope,
                     service_scope=price.service_scope,
                     lookups=[{'primitive':'dpp_fused_'+combiner[0].opcode,'kind':'valu','inferred_instructions_per_wave':outputs,'issued_waves':issued,
                               'price':price.as_dict(),'inference':'source-supported backend witness, NOT observed ISA','notes':price.notes}])
        if issued == self.p.warps:
            from .ttgir_issue_scope import assign_work
            assign_work(fused, dict.fromkeys(range(self.p.warps), 1.))
        else:
            fused.wave_unknown_peak['VALU'] = per_wave
        return fused

    def local_reduction(self, combiner, typ, outputs, steps):
        if (self.p.target == 'hip:gfx936' and typ.element == 'f32' and steps > 1 and len(combiner) == 1
                and combiner[0].opcode in ('arith.maxnumf', 'arith.minnumf')):
            # HCU ReduceOpToLLVM folds each output from left to right.
            # LLVM performMinMaxCombine joins two single-use binary combines
            # into its ternary opcode on FP32. The other steps still serialize.
            pairs, tail = divmod(steps, 2)
            key = 'v_max3_f32' if combiner[0].opcode == 'arith.maxnumf' else 'v_min3_f32'
            packed = self.primitive(key, 'valu', outputs * pairs, serial_depth=pairs,
                                    notes='LLVM performMinMaxCombine on the single-use FP32 register accumulator.')
            if not packed.unknown:
                return packed.add(self.reduction_combiner(combiner, outputs)) if tail else packed
        return self.reduction_combiner(combiner, outputs * steps, serial_depth=steps)

    def reduction(self,op):
        typ=op.operands[0].typ;ll=self.layout(typ);axis=op.attrs.get('axis',0)
        rank=lambda a:len(_span_solver([v[axis] for v in ll.bases[AXES.index(a)]]))
        register_bits,lane_bits,warp_bits=(rank(a) for a in ('register','lane','warp'))
        register_reduce,lane_reduce,warp_reduce=(1<<n for n in (register_bits,lane_bits,warp_bits))
        outputs=max(1,ll.unique_extent('register')//register_reduce)
        combiner=[o for o in op.regions[0].operations if o.opcode.startswith('arith.')] if op.regions else []
        components=sum(max(1,math.ceil(v.typ.bits/32)) for v in op.operands)
        single=len(combiner)==1 and len(op.operands)==1 and len(op.results)==1 and typ.bits<=32
        legal=single and typ.element in ('f32','i32') and combiner[0].opcode in ('arith.addf','arith.subf','arith.mulf','arith.maxnumf','arith.minnumf','arith.addi','arith.andi','arith.ori','arith.xori')
        out=Plan();eligible_steps=0
        shuffle_steps = []

        def stage(part):
            out.add(part)
            shuffle_steps.append(part)

        local_fold = (self.local_reduction(combiner, typ, outputs, register_reduce - 1)
                      if register_reduce>1 else None)
        # Pinned TargetUtils classifies gfx936 as CDNA3; TargetInfo::warpReduce
        # overrides generic XOR for a full-wave single-combiner reduction.
        full_wave=single and lane_reduce==64 and self.p.target=='hip:gfx936'
        lane_positions = [bit for bit, basis in enumerate(ll.bases[1]) if basis[axis]]
        row_dpp = None
        if (getattr(self.cal, 'packet_geometry', False) and self.p.target == 'hip:gfx936'
                and self.backend_scenario == 'separate_dpp' and single and typ.element == 'f32'
                and combiner[0].opcode == 'arith.addf' and lane_positions and lane_positions[-1] < 4):
            from .ttgir_lowering import row_dpp_reduction
            row_dpp = row_dpp_reduction(self, lane_positions, outputs)
        if row_dpp is not None:
            stage(row_dpp)
        elif full_wave:
            # LLVM GCNDPPCombine folds a single-use bound-zero move with
            # all row/bank masks into the f32 add. HCU emits these masks
            # for the four row shifts and BCAST31. BCAST15 keeps an old
            # destination in masked rows and is priced separately.
            pinned = (getattr(self.cal, 'packet_geometry', False) and
                      typ.element == 'f32' and combiner[0].opcode == 'arith.addf')
            for step in range(6):
                fuse=legal and (step<4 or pinned and step==5);eligible_steps+=int(fuse)
                stage(self.dpp_combine(combiner,outputs,fusion_allowed=fuse,pinned_form=pinned))
            stage(self.primitive('v_readlane_b32','valu',outputs,notes='Pinned CDNA full-wave DPP reduction broadcasts the last lane with ReadlaneOp.'))
        elif lane_bits:
            for bit in reversed(lane_positions):
                stride=1<<bit
                if stride>=16:
                    key='ds_bpermute_b32' if stride>=32 else 'ds_swizzle_b32'
                    stage(self.primitive(key,'shuffle',outputs*components,4,notes='Pinned HCU XOR stride '+str(stride)+'; payload components are explicit.'))
                    stage(self.reduction_combiner(combiner,outputs))
                else:
                    updates=1 if stride<=2 else 2
                    # XOR4/8 use masked updates: inactive-lane old-value
                    # preservation is not assumed fusible in either witness.
                    fuse=legal and stride<=2;eligible_steps+=int(fuse)
                    if components==1:stage(self.dpp_combine(combiner,outputs,updates,fuse))
                    else:
                        stage(self.primitive('v_mov_b32_dpp','shuffle',outputs*components*updates,4))
                        stage(self.reduction_combiner(combiner,outputs))
        warp_plan = out
        if local_fold is not None:
            out = Plan().add(local_fold).add(warp_plan)
        if legal and row_dpp is None:
            # ReduceOpToLLVM's per-thread combine and TargetInfo's warp
            # shuffle each reduce one independent output at a time. Protect
            # the full SSA result and cross-wave publication below; do not
            # require all register outputs to finish each DPP step together.
            from .ttgir_lowering import serial_components
            out.component_circuit = serial_components(out, outputs)
        if not warp_bits and warp_plan.demand.get('LGKM'):
            # A subgroup XOR reduction is not a simultaneous reservation of
            # the LDS enqueue port and the ALU. Keep the full round result if
            # one round handles several components; don't guess a partial wait.
            out.wave_steps = register_wave_steps(([local_fold] if local_fold else []) + shuffle_steps, self.p.warps)
        if warp_bits:
            from .ttgir_reduce_shared import ReductionScratch
            scratch = ReductionScratch(self, op, axis, warp_reduce)
            scalar_partial = (full_wave and len(typ.shape) == 1 and typ.element == 'f32'
                              and combiner[0].opcode == 'arith.addf' and not op.results[0].typ.shape
                              and scratch.elements == warp_reduce == self.p.warps)
            prefix = out
            out = Plan(scratch_bytes=scratch.elements * sum(v.typ.bytes for v in op.operands))

            def phase(plan):
                out.add(plan)
                out.ordered_phases.append(plan)

            phase(prefix)
            phase(scratch.initial_store())
            phase(self.primitive('s_barrier', 'barrier'))
            # Only the scratch load/store is guarded by participating lanes;
            # pure arithmetic is inlined even when a wave has no scratch IO.
            for round_index in range(scratch.rounds):
                phase(scratch.partial('lds_load', round_index))
                combine = Plan()
                for bit in reversed(range(warp_bits)):
                    stride = 1 << bit
                    updates = 1 if stride <= 2 else 2
                    fuse = legal and stride <= 2
                    eligible_steps += int(fuse)
                    if scalar_partial and stride in (4, 8):
                        # Utility.cpp's masked ROW SHR/SHL pair passes the
                        # first update as the second's tied old destination.
                        # Keep the original VGPR live for both routing and
                        # the fadd; seed a different destination and serialize
                        # the two updates, rather than pricing two independent
                        # DPP moves. No new EXEC or all-wave scratch expansion.
                        combine.add(self.primitive('v_mov_b32', 'valu',
                                        notes='Seed the tied old destination for the masked partial DPP pair.'))
                        combine.add(self.primitive('v_mov_b32_dpp', 'shuffle', 2, serial_depth=2,
                                        notes='Second complementary ROW update keeps the first masked result.'))
                        combine.add(self.reduction_combiner(combiner))
                    elif components == 1:
                        combine.add(self.dpp_combine(combiner, 1, updates, fuse))
                    else:
                        combine.add(self.primitive('v_mov_b32_dpp', 'shuffle', components * updates, 4))
                        combine.add(self.reduction_combiner(combiner))
                phase(combine)
                phase(scratch.partial('lds_store', round_index))
            phase(self.primitive('s_barrier', 'barrier'))
            phase(scratch.broadcast_load())
        # This is an intrinsic decomposition of the same reduction. Whether
        # the current operand has a packet frontier is checked on the SSA DAG.
        if (getattr(self.cal, 'packet_geometry', False) and single and typ.element == 'f32' and
                combiner[0].opcode == 'arith.addf' and local_fold is not None):
            out.register_reduce_suffix = (warp_plan, axis, register_reduce, outputs)
        out.geometry.append({'reduction_axis':axis,'intra_thread_extent':register_reduce,'intra_wave_extent':lane_reduce,'cross_wave_extent':warp_reduce,
                             'payload_32bit_components':components,'full_wave_target_fastpath':full_wave,'scratch_bytes':out.scratch_bytes,'scan':False,
                             'source':'TTGIR combiner and ownership; pinned HCU ReduceOpToLLVM/TargetInfo/Utility',
                             'backend_choice':{'kind':'dpp_combiner_fusion','eligible_steps':eligible_steps,'witness':self.backend_scenario,
                                               'ttgir_line':op.source_line,'source_commit':'7a8d56c3376dcbbe804f414ce220594f974f471e',
                                               'source_policy':'TargetInfo.cpp:warpReduce and Utility.cpp:shuffleCommonImpl generate ROCDL DPP update + combiner; lower-level fusion is not an observed TTGIR fact.'}})
        return out

    def scan(self,op):
        """Pinned ScanOpToLLVM: local prefix, chunk-end warp scan, CTA carries.

        Unlike reduction, scan preserves every input element. Contiguous SPT
        determines how many per-thread chunks need shuffles and LDS exchange.
        Counting all register bits as a reduction tree loses this distinction.
        """
        typ = op.operands[0].typ; ll = self.layout(typ); axis = op.attrs.get('axis',0)
        if 'blocked' not in self.p.layouts.raw(typ.layout):
            return Plan(unknown={'unmodeled_nonblocked_scan':1.})
        fields = self.p.layouts.fields(typ.layout)
        spt = min(int(fields['sizePerThread'][axis]),typ.shape[axis])
        lane_bits = len(_span_solver([v[axis] for v in ll.bases[1]]))
        warp_bits = len(_span_solver([v[axis] for v in ll.bases[2]]))
        lanes,axis_waves = 1 << lane_bits,1 << warp_bits
        axis_blocks = max(1,math.ceil(typ.shape[axis]/(spt*lanes*axis_waves)))
        registers = ll.unique_extent('register'); chunks = max(1,registers//spt)
        parallel_chunks = max(1,chunks//axis_blocks)
        arith = [o for o in op.regions[0].operations if o.opcode.startswith('arith.')] if op.regions else []
        combine_count = max(1,len(arith)); components = max(1,len(op.operands))
        key = 'v_add_f32' if typ.element.startswith(('f','bf')) else 'v_add_u32'
        out = Plan()
        steps = []
        def append(part):
            out.add(part)
            steps.append(part)

        def flip():
            # flipSrcValues executes the high-to-low XOR network before scan
            # and again after it; the two networks have separate RAW tails.
            for bit in reversed(range(self.p.wave_size.bit_length() - 1)):
                stride = 1 << bit
                shuffle_key = 'ds_bpermute_b32' if stride == 32 else 'ds_swizzle_b32' if stride == 16 else 'v_mov_b32_dpp'
                updates = 2 if stride in (4,8) else 1
                append(self.primitive(shuffle_key, 'shuffle', registers * components * updates, 4,
                                      notes='flip(scan(flip())) reverse scan'))

        def combine(count,depth=1,notes=''):
            append(self.primitive(key,'valu',count*combine_count,serial_depth=max(depth,1)*combine_count,notes=notes))
        if op.attrs.get('reverse'):
            flip()
        if spt > 1:
            combine(chunks*(spt-1),spt-1,'scanThreadContiguousElements: ordered prefix within each contiguous register chunk')
        # shuffleUp is implemented with DS bpermute on this pinned HCU path,
        # not the XOR/DPP reduction network. Each scan step also predicates
        # laneIdAxis>=distance and preserves the prefix in earlier lanes.
        for bit in range(lane_bits):
            append(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='HCU shuffleUp distance '+str(1 << bit)+' for chunk ends'))
            combine(chunks)
            append(self.primitive('v_cndmask_b32','valu',chunks*components,notes='warpScan preserves lanes below the prefix distance'))
        if axis_waves > 1:
            parallel_lanes = max(1,self.p.warps//axis_waves)*(64//lanes)
            out.scratch_bytes = self.p.warps*(64//lanes)*parallel_chunks*axis_blocks*sum(max(1,v.typ.bytes) for v in op.operands)
            append(self.primitive('ds_write_b32','lds_store',chunks*components,4,notes='storeWarpAccumulator: one last-lane partial per chunk and scan stream'))
            append(self.primitive('s_barrier','barrier'))
            append(self.primitive('ds_read_b32','lds_load',chunks*axis_waves*components,4,notes='AddPartialReduce: each chunk reads the partial from every unique axis wave'))
            partial_combines = parallel_chunks*(axis_blocks*axis_waves-1)
            combine(partial_combines,max(axis_waves-1,1))
            append(self.primitive('v_cndmask_b32','valu',partial_combines*components,notes='partial prefix selects the participating preceding waves'))
            combine(chunks)  # last element receives the preceding-wave carry
            append(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='previous lane prefix for updating the other contiguous elements'))
            append(self.primitive('v_cndmask_b32','valu',chunks*components))
            if spt > 1:
                combine(chunks*(spt-1))
            # Only the first axis block has first-wave/first-thread guards.
            append(self.primitive('v_cndmask_b32','valu',parallel_chunks*spt*components))
        elif registers > 1:
            if lanes > 1:
                append(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4))
                append(self.primitive('v_cndmask_b32','valu',chunks*components))
                if axis_blocks > 1:
                    append(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='last-lane prefix carries between register tiles'))
            if axis_blocks > 1: combine(parallel_chunks*(axis_blocks-1))
            if spt > 1: combine(chunks*(spt-1))
        if op.attrs.get('reverse'):
            flip()
        if axis_waves > 1:
            # The leading warp scan and publication stores are BEFORE the
            # barrier; the carried prefix may read them only AFTER it.
            # A single Work with barrier=True loses both of those clocks.
            out.ordered_phases = steps
        elif not out.unknown:
            out.wave_steps = register_wave_steps(steps, self.p.warps)
        out.geometry.append({'scan_axis':axis,'contiguous_elements_per_thread':spt,'register_chunks':chunks,'axis_blocks':axis_blocks,
                             'unique_axis_lanes':lanes,'unique_axis_waves':axis_waves,'scratch_bytes':out.scratch_bytes,
                             'source':'pinned HCU ScanOpToLLVM.cpp and ScanLoweringHelper; no operator name or measurement used'})
        return out

    def matrix(self, op):
        typ = op.results[0].typ
        if 'amd_mfma' not in self.p.layouts.raw(typ.layout):
            return Plan(unknown={'unmodeled_dot_encoding': 1})
        fields = self.p.layouts.fields(typ.layout)
        instr = fields.get('instrShape', [16, 16, 16])
        waves = fields.get('warpsPerCTA', [self.p.warps, 1])
        tiles = fields.get('tilesPerWarp', [1] * len(typ.shape))
        m, n = typ.shape[-2:]
        k = op.operands[0].typ.shape[-1]
        # getRepForOperand tiles the M and N replicas separately. A wave
        # still executes its replica when the tensor covers fewer wave tiles.
        mt = max(1, m // (instr[0] * waves[-2] * tiles[-2])) * tiles[-2]
        nt = max(1, n // (instr[1] * waves[-1] * tiles[-1])) * tiles[-1]
        batches = max(1, typ.shape[0] // waves[0]) if len(typ.shape) == 3 else 1
        kt = math.ceil(k / instr[2])
        chains = batches * mt * nt
        per_wave = chains * kt
        element, rhs = (value.typ.element for value in op.operands[:2])
        accumulator = typ.element
        if element != rhs:
            return Plan(unknown={f'mixed_matrix_inputs:{element}:{rhs}': per_wave * self.p.warps})
        shape = 'x'.join(map(str, instr))
        key = (f'v_mmac_{shape}_{element}' if element == accumulator == 'f32'
               else f'v_mmac_{accumulator}_{shape}_{element}')
        out = self.primitive(key, 'matrix', per_wave,
                             notes='MMAC.cpp accumulator tiles, K recurrence and wave replication from TTGIR.')
        if out.unknown:
            return out
        price = out.lookups[0]['price']
        issue, raw = price['interval'], price['latency']
        # Each K round issues one instruction per independent accumulator.
        # The next round waits both for a free port and for that accumulator.
        round_spacing = max(raw, chains * issue)
        out.latency = (kt - 1) * round_spacing + (chains - 1) * issue + raw
        ll = self.layout(typ)
        unique_waves = ll.unique_extent('warp')
        out.geometry.append({
            'matrix_tile': instr, 'per_wave_accumulator_tiles': [mt, nt],
            'batch_replicas': batches, 'k_recurrence': kt, 'instructions_per_wave': per_wave,
            'k_round_spacing': round_spacing, 'issued_waves': self.p.warps,
            'unique_output_waves': unique_waves, 'replicated_work_waves': self.p.warps / max(unique_waves, 1),
            'input_format': element, 'price_family': 'measured HCU MMAC family',
        })
        return out

    def _select_registers(self,op,layout):
        """Keep a select unless ALL owners prove one identical literal arm."""
        from .predicate_estimates import compile_literal,uniform_compile_literal
        from .runtime_estimates import coordinate_axes
        predicate=op.operands[0];stats=self.compile_proof_stats
        free=sum(1<<bit for bit in layout.free_bits('register'))
        registers=tuple(r for r in range(layout.extent('register')) if not r&free)
        uniform,literal=uniform_compile_literal(self.symbolic,predicate)
        if uniform:
            key='select_uniform_known' if literal in (0,1) else 'select_uniform_unavailable'
            stats[key]=stats.get(key,0)+1
            return () if literal in (0,1) else registers
        axes=tuple(sorted(coordinate_axes(predicate,self.p)))
        owners=projected_owner_pairs(layout,axes,self.p.warps)
        remaining=[];decisions={}
        for register in registers:
            origin=layout.apply(register)
            key=tuple(origin[d] for d in axes)
            if key not in decisions:
                selected=None;runtime=False
                for warp,lane in owners:
                    literal=compile_literal(self.symbolic,predicate,layout.apply(register,lane,warp))
                    stats['select_owner_queries']=stats.get('select_owner_queries',0)+1
                    # None already invalidates the all-constant proof. A
                    # second distinct arm also invalidates it immediately.
                    if literal not in (0,1) or selected is not None and literal!=selected:
                        runtime=True;break
                    selected=literal
                decisions[key]=runtime
            if decisions[key]:remaining.append(register)
        return tuple(remaining)

    def _demanded_literal(self,value,layout):
        """Prove one literal across demanded coordinates, with exact cuts."""
        from .predicate_estimates import compile_literal,uniform_compile_literal
        uniform,literal=uniform_compile_literal(self.symbolic,value)
        stats=self.compile_proof_stats
        if uniform:
            key='literal_uniform_known' if literal is not None else 'literal_uniform_unavailable'
            stats[key]=stats.get(key,0)+1
            return literal is not None and literal==literal
        # Demand may distinguish coordinates even if value proofs do not.
        # Keep complete coordinates here, eliminating only duplicate owners.
        owners=projected_owner_pairs(layout,tuple(range(len(value.typ.shape))),self.p.warps)
        seen=set();first=None
        free=sum(1<<bit for bit in layout.free_bits('register'))
        for register in range(layout.extent('register')):
            if register&free:continue
            for warp,lane in owners:
                coordinate=layout.apply(register,lane,warp)
                if coordinate in seen:continue
                seen.add(coordinate)
                if not self.demand.needed(value,coordinate):continue
                literal=compile_literal(self.symbolic,value,coordinate)
                stats['literal_owner_queries']=stats.get('literal_owner_queries',0)+1
                if literal is None or first is not None and literal!=first:return False
                first=literal
        return first is not None

    def arithmetic(self,op):
        if not op.results: return Plan(unknown={'unmodeled_ttgir_operation:'+op.opcode: 1.})
        typ = op.results[0].typ; count = self.layout(typ).unique_extent('register') if typ.shape else 1
        # A logical TTGIR scalar is replicated into every executing wave.
        # Its lack of a tensor shape is not a once-per-workgroup execution
        # contract. Uniform integer operations may use SALU, while floating
        # scalar operations remain vector/SFU instructions in this model.
        waves = self.p.warps; code = op.opcode; out = Plan()
        if typ.shape:
            groups = self.demand.register_groups(op.results[0],self.layout(typ),self.p.warps)
            count = max(groups or [0])
            if not count: return out
            if code=='arith.select' and op.operands:
                layout=self.layout(typ);remaining=self._select_registers(op,layout)
                if not remaining:return Plan(reason='Every register select has a compile-proven single arm; no runtime select instruction.')
                if len(remaining)<count:
                    groups=[sum(any(self.demand.needed(op.results[0],layout.apply(register,lane,warp)) for lane in range(64)) for register in remaining) for warp in range(self.p.warps)]
                    count=max(groups or [0])
                    if not count:return out
            self.issue_arithmetic_groups[op.uid] = tuple(groups)
            waves = sum(groups)/count
            # Preserve compiler-constant facts through the tensor SSA graph.
            # Instance-bound dimensions are NOT used here: the symbolic
            # evaluator keeps runtime formals/pids/induction values opaque.
            # A single literal shared by every demanded lane/register can be
            # materialized once instead of emitting a whole elementwise ALU.
            if code not in ('tt.make_range','tt.get_program_id','tt.get_num_programs') and self._demanded_literal(op.results[0],self.layout(typ)):
                return out
            if code != 'tt.make_range':
                # In a scalar raw-buffer packet, the dynamic OOB select
                # consumes the complete offset before the MUBUF immediate.
                raw_offset = (code == 'arith.addi' and typ.element == 'i32' and self.p.target == 'hip:gfx936'
                              and getattr(self.cal, 'packet_geometry', False) and op.results[0].uid in self.predicated_offsets
                              and self.layout(typ).contiguous_registers() == 1)
                affine_base = (typ.pointer or typ.element.startswith('i')) and not raw_offset
                count = min(count, self.compiler_component_groups(op.results[0], ignore_affine_constants=affine_base))
        scalar_integer = not typ.shape and (typ.element.startswith('i') or typ.pointer) and self.scalar_uniform(op.results[0])

        if code == 'arith.cmpi' and len(op.operands) == 2 and op.operands[0].typ.bits in (16, 32, 64):
            predicate = op.attrs.get('predicate', '')
            bits = op.operands[0].typ.bits
            relation = {'eq':'eq', 'ne':'lg' if scalar_integer else 'ne', 'slt':'lt', 'sle':'le',
                        'sgt':'gt', 'sge':'ge', 'ult':'lt', 'ule':'le', 'ugt':'gt', 'uge':'ge'}.get(predicate)
            if relation is not None:
                scalar_compare = scalar_integer and (bits <= 32 or relation in ('eq', 'lg'))
                form = 's' if scalar_compare else 'v'
                if form == 'v' and relation == 'lg':
                    relation = 'ne'
                signedness = 'i' if predicate.startswith('s') else 'u'
                width = max(bits, 32) if scalar_compare else bits
                return self.primitive(f'{form}_cmp_{relation}_{signedness}{width}',
                                      'salu' if scalar_compare else 'valu', count, waves=waves)
        if code == 'arith.cmpf' and len(op.operands) == 2 and op.operands[0].typ.element in ('bf16', 'f16', 'f32'):
            relation = {'oeq': 'eq', 'ogt': 'gt', 'oge': 'ge', 'olt': 'lt', 'ole': 'le', 'one': 'lg',
                        'ord': 'o', 'ueq': 'nlg', 'ugt': 'nle', 'uge': 'nlt', 'ult': 'nge',
                        'ule': 'ngt', 'une': 'neq', 'uno': 'u'}.get(op.attrs.get('predicate'))
            if relation is not None:
                element = op.operands[0].typ.element
                if element == 'bf16':
                    operands = len({value.uid for value in op.operands})
                    out.add(self.primitive('v_lshlrev_b32', 'valu', count * operands, waves=waves,
                                           notes='Pre-CDNA4 BF16 comparison widens each distinct source.'))
                    element = 'f32'
                return out.add(self.primitive(f'v_cmp_{relation}_{element}', 'valu', count, waves=waves))
        if code == 'arith.select' and typ.bits in (16, 32, 64) and not typ.pointer:
            if scalar_integer:
                return self.primitive(f's_cselect_b{max(typ.bits, 32)}', 'salu', count, waves=waves)
            return self.primitive('v_cndmask_b32', 'valu', count * math.ceil(typ.bits / 32), waves=waves)
        if code in ('arith.andi','arith.ori','arith.xori') and typ.element=='i1':
            key={'arith.andi':'s_and_b','arith.ori':'s_or_b','arith.xori':'s_xor_b'}[code]+str(self.p.wave_size)
            return self.primitive(key,'salu',count,waves=waves,
                                  notes='Predicate i1 lane-mask boolean arithmetic in scalar wave-mask registers; not a vector integer add. Source: LLVM SILowerI1Copies at pinned llvm-hash.')
        if code in ('arith.extui','arith.extsi') and op.operands and op.operands[0].typ.element=='i1':
            uniform=self.scalar_uniform(op.operands[0])
            return self.primitive('s_cselect_b32' if uniform else 'v_cndmask_b32','salu' if uniform else 'valu',count,waves=waves,
                                  notes='Materialize a lane mask as integer 0/1 (zero extension) or 0/-1 (sign extension), rather than assume a free alias.')
        if code == 'tt.get_program_id' and self.p.target == 'hip:gfx936' and getattr(self.p, 'num_ctas', None) == 1:
            return Plan(reason='HCU single-CTA program ID is an ABI workgroup-id SGPR live-in.')
        if code in ('tt.get_program_id','tt.get_num_programs'): return self.primitive('s_mov_b32','salu',1,waves=self.p.warps,notes='Per-wave dispatch-value materialization estimate, not a single workgroup execution.')
        if code == 'tt.make_range':
            from .ttgir_workitem_index import workitem_range
            plan = workitem_range(self, op, count, waves)
            return plan if plan is not None else self.primitive('v_mbcnt_lo_u32_b32','valu',1)
        if (code == 'tt.extern_elementwise' and self.p.target == 'hip:gfx936'
                and op.attrs.get('pure') is True
                and len(op.operands) == len(op.results) == 1
                and op.operands[0].typ.element == typ.element == 'f32'
                and op.operands[0].typ.shape == typ.shape):
            symbol = op.attrs.get('symbol')
            if symbol == '__ocml_exp_f32':
                note = 'TTGIR proxy for pure __ocml_exp_f32; OCML internal paths are not modeled.'
                out.add(self.primitive('v_mul_f32', 'valu', count, waves=waves, notes=note))
                out.add(self.primitive('v_exp_f32', 'sfu', count, waves=waves, notes=note))
                return out
            if (symbol == '__ocml_exp2_f32' and not op.attrs.get('libname')
                    and not op.attrs.get('libpath')):
                return self.primitive('v_exp_f32', 'sfu', count, waves=waves,
                    notes='Default gfx936 OCML exp2 observed as one v_exp_f32 per component in DTK 26.04.')
        if code == 'math.exp' and self.p.target == 'hip:gfx936' and typ.element == 'f32':
            from .ttgir_lowering import fp32_exp
            return fp32_exp(self, count, waves)
        if (code == 'math.absf' and self.p.target == 'hip:gfx936'
                and len(op.operands) == 1 and op.operands[0].typ == typ and typ.element == 'bf16'):
            return self.primitive('v_and_b32', 'valu', count, waves=waves,
                notes='gfx936 BF16 sign-mask lowering; use the measured b32 AND for its plain/SDWA forms.')
        if code.startswith('math.'):
            key = {'math.exp2':'v_exp_f32','math.exp':'v_exp_f32','math.log2':'v_log_f32','math.log':'v_log_f32','math.rsqrt':'v_rsq_f32','math.sqrt':'v_sqrt_f32','math.sin':'v_sin_f32','math.cos':'v_cos_f32'}.get(code)
            if key and typ.element == 'f32':
                if code in ('math.exp','math.log'): out.add(self.primitive('v_mul_f32','valu',count,waves=waves))
                out.add(self.primitive(key,'sfu',count,waves=waves)); return out
            key = {'math.absf': 'v_and_b32', 'math.ceil': 'v_ceil_f32', 'math.floor': 'v_floor_f32',
                   'math.trunc': 'v_trunc_f32', 'math.roundeven': 'v_rndne_f32'}.get(code)
            if key and typ.element == 'f32':
                return self.primitive(key, 'valu', count, waves=waves)
            return Plan(unknown={f'unmodeled_math:{code}:{typ.element}': count * waves})
        if code in ('arith.divsi','arith.divui','arith.remsi','arith.remui'):
            from .ttgir_division import scalar_operands, scalar_variable_division
            group = self.integer_division_quotients.get(op.uid)
            own = 'div' if code.startswith('arith.div') else 'rem'
            if group and group[own][0].uid != op.uid:
                return Plan(reason='Identical typed div/rem in one arithmetic block uses the earlier result.',
                            integer_alias=group[own][0].results[0].uid, fixed_wave_math=self.p.target == 'hip:gfx936')
            divisor = power_of_two_divisor(self.symbolic, op)
            if divisor is not None:
                return self.primitive('s_lshr_b32' if scalar_integer else 'v_lshrrev_b32','salu' if scalar_integer else 'valu',0 if divisor == 1 and 'div' in code else count,waves=waves,notes='Power-of-two integer division/remainder is strength-reduced; uniform integer arguments use scalar ALU.')
            out.fixed_wave_math = self.p.target == 'hip:gfx936'
            scalar_route = out.fixed_wave_math and scalar_operands(self, op)
            if own == 'rem' and group and group['div']:
                out.integer_quotient = group['div'][0].results[0].uid
                # A remainder reads the computed quotient, not just the
                # original address inputs. Keep the old physical count.
                if scalar_route:
                    # The quotient is scalar. Keep both product/subtract
                    # limbs for an i64 remainder and retain its old SSA edge.
                    wide = typ.bits > 32
                    out.add(self.primitive('s_mul_i32', 'salu', 3 if wide else 1, waves=waves))
                    if wide:
                        out.add(self.primitive('s_mul_hi_u32', 'salu', waves=waves))
                        out.add(self.primitive('s_add_u32', 'salu', waves=waves))
                    out.add(self.primitive('s_sub_u32', 'salu', waves=waves))
                    if wide:
                        out.add(self.primitive('s_subb_u32', 'salu', waves=waves))
                    return out
                out.add(self.primitive('v_mul_lo_u32','valu',count,waves=waves,serial_depth=2,
                                       notes='Multiply the shared same-block integer quotient.'))
                out.add(self.primitive('v_sub_u32','valu',count,waves=waves)); return out
            if scalar_route:
                return scalar_variable_division(self, op, waves)
            out.add(self.primitive('v_rcp_iflag_f32','sfu',count,waves=waves,notes='Opaque wave-local quotient chain.'))
            out.add(self.primitive('v_mul_lo_u32','valu',count*4,waves=waves,serial_depth=4)); return out
        if code == 'arith.divf':
            from .predicate_estimates import uniform_compile_literal
            is_constant,divisor=uniform_compile_literal(self.symbolic,op.operands[1]) if len(op.operands)>1 else (False,None)
            if is_constant and isinstance(divisor,(int,float)) and math.isfinite(divisor) and divisor:
                mantissa,exponent=math.frexp(abs(divisor))
                if mantissa==0.5:
                    if divisor==1:return Plan(reason='Compile-proven floating divide by one is a free value alias.')
                    return self.primitive('v_mul_f32','valu',count,waves=waves,
                        notes='Compile-proven power-of-two floating denominator; backend scaling multiply, without reciprocal-refinement instructions.')
            if typ.element=='f32' and not any(flag in op.attrs.get('fastmath',()) for flag in ('fast','arcp')):
                from .ttgir_lowering import ieee_fdiv32
                return ieee_fdiv32(self,count,waves)
            # A broadcast denominator does not require a new reciprocal for
            # every numerator component. This is ordinary SSA CSE, independent
            # of its runtime numerical value or the input distribution.
            denominator=op.operands[1] if len(op.operands)>1 else None
            reciprocal_count=min(count,self.compiler_component_groups(denominator)) if denominator is not None and denominator.typ.shape else 1
            out.add(self.primitive('v_rcp_f32','sfu',reciprocal_count,waves=waves))
            out.add(self.primitive('v_fma_f32','valu',count*3,waves=waves,serial_depth=3)); return out
        if code=='arith.mulf' and typ.element=='f32':
            from .predicate_estimates import uniform_compile_literal
            if any(uniform_compile_literal(self.symbolic,arg)==(True,1.) for arg in op.operands):
                return Plan(reason='Compile-proven FP multiply by one is an identity; no arithmetic instruction.')
        if code in ('arith.extf','arith.truncf','arith.fptoui','arith.uitofp','tt.fp_to_fp'):
            source_type = op.operands[0].typ.element if op.operands else ''
            if code=='tt.fp_to_fp' and self.p.target=='hip:gfx936':
                from .ttgir_lowering import ocp_fp8_narrow,ocp_fp8_widen
                if typ.element=='f8E4M3FN' and source_type=='f32' and op.attrs.get('rounding')=='rtne':
                    return ocp_fp8_narrow(self,source_type,count,waves)
                if source_type=='f8E4M3FN' and typ.element in ('f32','f16'):
                    return ocp_fp8_widen(self,typ.element,count,waves)
            if code=='tt.fp_to_fp' and ('f8' in source_type or 'f8' in typ.element):
                return Plan(unknown={'unsupported_FP8_conversion:'+source_type+'->'+typ.element+':'+str(op.attrs.get('rounding')):count*waves},
                            reason='This FP8 format/rounding/target needs a source-pinned lowering and primitive contract; never substitute an FP16 cvt.')
            if code in ('arith.fptoui','arith.uitofp'):
                return self.primitive('v_cvt_u32_f32' if code=='arith.fptoui' else 'v_cvt_f32_u32','conversion',count,waves=waves,
                                      notes='Integer/float conversion followed by free integer truncation or unsigned byte interpretation; not an FP16 cvt.')
            if source_type == 'bf16' and typ.element == 'f32':
                # Pinned convertBf16ToFp32: bitcast/zext/shl/bitcast. The
                # reinterpretations are free; the data bits need a shift,
                # not the unrelated native FP16 floating conversion.
                out.add(self.primitive('v_lshlrev_b32','valu',count,waves=waves,notes='Pinned HCU BF16 widening is an integer bit shift.'))
                return out
            if source_type == 'f32' and typ.element == 'bf16':
                # Pinned pre-CDNA4 RTNE conversion: compute retained LSB,
                # bias by 0x7fff, handle NaN, then extract the upper half.
                # Constants/bitcasts/truncation are not separately priced.
                from .ttgir_lowering import bf16_narrow
                return bf16_narrow(self,count,waves)
            key = 'v_cvt_f32_f16' if code in ('arith.extf','arith.uitofp') else 'v_cvt_f16_f32'
            out.add(self.primitive(key,'conversion',count,waves=waves))
            if (self.p.target == 'hip:gfx936' and code == 'arith.truncf'
                    and source_type == 'f32' and typ.element == 'f16' and count >= 2 and count % 2 == 0
                    and 'ttg.dot_op<' in self.p.layouts.raw(typ.layout)):
                operand = self.p.layouts.fields(typ.layout)
                matrix = self.p.layouts.fields(operand.get('parent', ''))
                if (operand.get('kWidth') == 4 and matrix.get('version') == 3
                        and matrix.get('mmacLayout') == 1 and matrix.get('instrShape') == [16, 16, 16]):
                    out.add(self.primitive('v_pack_b32_f16', 'valu', count / 2, waves=waves,
                                           notes='HCU groups narrowed FP16 K components into MMAC source dwords.'))
            return out
        if code in ('arith.addf','arith.subf','arith.mulf','arith.maxnumf','arith.minnumf'):
            from .ttgir_codegen import contiguous_narrow_pair
            packed = typ.element == 'f32' and bool(typ.shape) and count >= 2 and contiguous_narrow_pair(self,op)
            # The opcode must actually perform two operations, and the
            # per-lane pair must be contiguous. Actual packing is a backend
            # register-allocation decision that the TTGIR cannot prove, so the
            # point keeps separate scalar instructions and the packed form is
            # retained as an eliminable endpoint, matching the single-use FMA
            # fusion contract below.
            paired = packed and code in ('arith.addf','arith.subf','arith.mulf')
            scalar_key = 'v_mul_f32' if code == 'arith.mulf' else 'v_max_f32' if code == 'arith.maxnumf' else 'v_min_f32' if code == 'arith.minnumf' else 'v_add_f32'
            out = self.primitive(scalar_key,'valu',count,waves=waves)
            if paired:
                saved = out.demand.get('VALU',0.) - self.primitive('v_pk_mul_f32' if code=='arith.mulf' else 'v_pk_add_f32','valu',math.ceil(count/2),waves=waves).demand.get('VALU',0.)
                if saved > 0:
                    out.eliminable_demand['VALU'] = out.eliminable_demand.get('VALU',0.) + saved
                    out.geometry.append({'backend_choice':{'kind':'contiguous_narrow_pair_packing','eligible_steps':math.ceil(count/2),
                        'unfused_resource_work_retained':True,'actual_backend_packing_observed':False,
                        'eliminable_resource_work':{'VALU':saved}}})
            return out
        if code == 'tt.addptr':
            from .ttgir_codegen import wide_global_gep
            chain = wide_global_gep(self, op)
            if chain:
                # The same physical register groups already used for the GEP
                # own the widened address. Consumers pay for memory issue
                # and any masking, without a second address charge.
                for key in chain:
                    out.add(self.primitive(key, 'valu', count, waves=waves,
                                           notes='Signed global GEP: extend element index, scale in bytes and propagate carry.'))
                return out
        if code in ('tt.addptr','tle.local_pointers'):
            return self.primitive('s_add_u32' if scalar_integer else 'v_add_u32','salu' if scalar_integer else 'valu',count*(1 if code == 'tle.local_pointers' else 2),waves=waves)
        if code == 'tt.clampf': return self.primitive('v_med3_f32','valu',count,waves=waves)
        if code == 'arith.sitofp' and typ.element == 'f32' and op.operands[0].typ.element == 'i32':
            return self.primitive('v_cvt_f32_i32', 'conversion', count, waves=waves)
        integer = {
            'arith.addi': ('add_u32', 'add_u32'), 'arith.subi': ('sub_u32', 'sub_u32'),
            'arith.muli': ('mul_i32', 'mul_lo_u32'), 'arith.andi': ('and_b32', 'and_b32'),
            'arith.ori': ('or_b32', 'or_b32'), 'arith.xori': ('xor_b32', 'xor_b32'),
            'arith.shli': ('lshl_b32', 'lshlrev_b32'), 'arith.shrui': ('lshr_b32', 'lshrrev_b32'),
            'arith.shrsi': ('ashr_i32', 'ashrrev_i32'), 'arith.maxsi': ('max_i32', 'max_i32'),
            'arith.minsi': ('min_i32', 'min_i32'), 'arith.maxui': ('max_u32', 'max_u32'),
            'arith.minui': ('min_u32', 'min_u32'),
        }.get(code)
        if integer and typ.element in ('i16', 'i32'):
            return self.primitive('s_' + integer[0] if scalar_integer else 'v_' + integer[1],
                                  'salu' if scalar_integer else 'valu', count, waves=waves)
        if typ.element == 'i64' and integer:
            from .ttgir_lowering import wide_integer
            plan = wide_integer(self, op, count, waves, scalar_integer)
            if plan is not None:
                return plan
        out.unknown['unmodeled_ttgir_operation:'+code] = count*waves; return out

    def plan(self,op):
        from .plan_reuse import PlanReuse
        return PlanReuse(self,op).resolve()

    def _build_plan(self,op):
        """Price the mechanism and attach physical issue scope exactly once."""
        plan=self._plan(op)
        if (self.p.target == 'hip:gfx936' and op.opcode == 'arith.addf' and op.results
                and op.results[0].typ.element == 'f32' and not selection_only()):
            for operand in op.operands:
                producer=operand.producer
                if not producer or producer.opcode!='arith.mulf' or self.uses[operand.uid]!=1:continue
                if operand.typ!=op.results[0].typ:continue
                product=self.plan(producer)
                removable=min(product.demand.get('VALU',0.),plan.demand.get('VALU',0.))
                if removable:
                    plan.eliminable_demand['VALU']=removable
                    plan.eliminable_latency=min(product.latency,plan.latency)
                    plan.geometry.append({'backend_choice':{'kind':'single_use_fp32_fma','eligible_steps':1,
                        'source':'third_party/hcu/backend/compiler.py:enable_fp_fusion',
                        'unfused_resource_work_retained':True,'actual_backend_fusion_observed':False,
                        'eliminable_resource_work':{'VALU':removable},'eliminable_dependency_tail':plan.eliminable_latency}})
                break
        from .ttgir_issue_scope import assign_work,ensure_scope
        if plan.demand and op.results and op.results[0].typ.shape and (op.opcode.startswith(('arith.','math.')) or op.opcode in ('tt.fp_to_fp','tt.clampf','tt.addptr','tle.local_pointers','tt.make_range','tt.extern_elementwise')):
            value=op.results[0]
            groups=self.issue_arithmetic_groups.get(op.uid)
            if groups is None:groups=self.demand.register_groups(value,self.layout(value.typ),self.p.warps)
            assign_work(plan,{wave:count for wave,count in enumerate(groups) if count})
        return ensure_scope(self,op,plan)

    def _plan(self,op):
        code = op.opcode
        if code in ('scf.for','scf.while','scf.if'):
            # These regions are expanded/priced by IRDependencyScheduler.
            # Treating an if-result tensor as an ordinary ALU would perform
            # speculative value/liveness work on both arms before the known
            # branch is selected, even though that unused Plan is discarded.
            return Plan(reason='Structured control is priced by its scheduled regions.')
        if code in ('arith.constant','ub.poison') or free_alias(op) or code in CONTROL: return Plan()
        if code in ('tt.load','tt.store','tt.atomic_rmw','hcug.buffer_load','hcug.buffer_store','hcug.buffer_atomic_rmw'): return self.memory(op)
        if code in ('ttg.local_load','ttg.local_store','ttg.local_alloc'): return self.local_memory(op)
        if code == 'ttg.convert_layout': return self.conversion(op)
        if code == 'tt.reduce': return self.reduction(op)
        if code == 'tt.scan': return self.scan(op)
        if code == 'tle.exclusive_cumsum':
            from .ttgir_cumsum import exclusive_cumsum
            return exclusive_cumsum(self,op)
        if code in ('gpu.barrier', 'ttg.local_barrier'):return self.primitive('s_barrier','barrier')
        if code == 'tt.dot': return self.matrix(op)
        if code in ('cf.br','cf.cond_br'): return self.primitive('s_branch','control',1,waves=self.p.warps,notes='Scalar control instructions execute in each wave.')
        return self.arithmetic(op)

    def scalar_uniform(self,value,seen=None):
        if value.uid in self.uniform_cache: return self.uniform_cache[value.uid]
        seen = set() if seen is None else set(seen)
        if value.uid in seen: return False
        seen.add(value.uid)
        if value.typ.shape: result = False
        elif value.producer is None: result = value.initial is None or self.scalar_uniform(value.initial,seen)
        else:
            op = value.producer
            result = op.opcode in ('arith.constant','tt.get_program_id','tt.get_num_programs') or ((op.opcode.startswith('arith.') or op.opcode == 'tt.addptr') and op.opcode not in ('arith.fptoui','arith.fptosi','arith.bitcast') and all(self.scalar_uniform(v,seen) for v in op.operands))
        self.uniform_cache[value.uid] = result
        return result

    def compiler_component_groups(self,value,ignore_affine_constants=False):
        """Prove register-component equality for every lane and wave.

        Partitions are refined until all components differ or every hardware
        owner has been checked. Equality only at sampled lane 0/1 cannot prove
        compile-time CSE. Early distinct partitions avoid exhaustive work for
        ordinary distinct loaded elements. The address-only form preserves
        common affine bases which can use per-request immediate offsets.
        """
        if not value.typ.shape:return 1
        cache_key=(value.uid,ignore_affine_constants)
        if cache_key in self.component_group_cache:return self.component_group_cache[cache_key]
        from .expression_reuse import coordinate_constancy
        affine, independent = coordinate_constancy(self, value)
        if independent or ignore_affine_constants and affine:
            self.component_group_cache[cache_key] = 1
            return 1
        ll=self.layout(value.typ)
        if self.eval.analysis_policy.get('runtime_data_estimates'):
            from .runtime_estimates import coordinate_axes
            axes = tuple(sorted(coordinate_axes(value, self.p)))
            if all(not any(basis[axis] for axis in axes) for basis in ll.bases[0]):
                # Register contributions vanish in every coordinate on which
                # this value depends. This is an all-lane/all-wave equality
                # certificate even when the value varies between lanes.
                self.component_group_cache[cache_key]=1
                return 1
        else:
            axes = tuple(range(len(value.typ.shape)))
        # Equal projections stay equal under every owner's XOR translation.
        # Project each register once, including when several bases replicate it.
        representatives = {}
        full_projection = len(axes) == len(value.typ.shape)
        for register in range(ll.extent('register')):
            coordinate = ll.apply(register)
            projection = coordinate if full_projection else tuple(coordinate[axis] for axis in axes)
            representatives[projection] = register
        registers = list(representatives.values())
        partitions=[registers]
        def key(item):
            if ignore_affine_constants:
                if isinstance(item,Pointer):return ('pointer',item.base,item.offset.terms)
                if isinstance(item,Expr):return ('expression',item.terms)
                return ('compile_coordinate',)
            return item
        from .abstract_addresses import evaluate as structural_value
        for warp,lane in projected_owner_pairs(ll,axes,self.p.warps):
            refined=[]
            for group in partitions:
                if len(group)==1:refined.append(group);continue
                classes=defaultdict(list)
                for register in group:
                    item=structural_value(self.symbolic,value,ll.apply(register,lane,warp))
                    classes[key(item)].append(register)
                refined.extend(classes.values())
            partitions=refined
            if len(partitions)==len(registers):break
        count=len(partitions)
        if value.typ.element=='i1' and count>1:
            from .ttgir_codegen import predicate_components
            grouped=predicate_components(self,value)
            if grouped is not None:count=min(count,grouped)
        self.component_group_cache[cache_key]=count
        return count

    def physical_groups(self,value):
        return self.compiler_component_groups(value,ignore_affine_constants=True)

    def resources(self):
        return self.analyze_resources().estimate

    def analyze_resources(self):
        # Map zero-copy views and loop-carried SSA to storage roots. Charging
        # each broadcast/reshape or every loop phi as a new allocation would
        # grossly overstate VGPRs and manufacture spills.
        parent = {uid:uid for uid in self.p.values}
        def root(uid):
            while parent[uid] != uid:
                parent[uid] = parent[parent[uid]]; uid = parent[uid]
            return uid
        def merge(uid,storage): parent[root(uid)] = root(storage)
        conversions = {op.uid: self.conversion_facts(op)
                       for op in self.p.operations if op.opcode == 'ttg.convert_layout'}
        register_views = {uid for uid, (_, _, proof, _) in conversions.items() if proof['kind'] == 'register'}

        def register_alias(op):
            # The same proof used by conversion pricing: a per-thread
            # register permutation is a view. Inter-lane/CTA redistribution
            # actually materializes a differently owned payload.
            return free_alias(op) or op.uid in register_views

        for op in self.p.operations:
            if register_alias(op) and op.operands:
                for value in op.results: merge(value.uid,op.operands[0].uid)
            if op.opcode in ('scf.for','scf.while'):
                body = op.regions[-1] if op.regions else None
                yields = next((o for o in reversed(body.operations) if o.opcode == 'scf.yield'),None) if body else None
                for i,carry in enumerate(op.loop_arguments):
                    if i < len(op.results): merge(op.results[i].uid,carry.uid)
                    if yields and i < len(yields.operands): merge(yields.operands[i].uid,carry.uid)
        storage_words = {}; packed_words={}; remaining = Counter()
        for uid,value in self.p.values.items():
            key = root(uid)
            if value.typ.storage == 'shared': continue
            words = register_words(self.p,value.typ)
            if value.typ.shape:
                groups=self.physical_groups(value) if value.typ.pointer or value.typ.element.startswith('i') else self.compiler_component_groups(value)
                words = min(words,groups*max(1,math.ceil(value.typ.bits/32)))
            storage_words[key] = max(storage_words.get(key,0),words)
            packed_words[key]=max(packed_words.get(key,0),min(words,register_words(self.p,value.typ,packed=True)))
            remaining[key] += self.uses[uid]
        from .ttgir_shared_liveness import live_shared
        from .ttgir_pressure import (allocate_index_slots, can_trace_pressure, captured_loop_indices,
                                     loop_index_ranges, pressure_trace)
        from .expression_reuse import coordinate_constancy
        from ...core.hardware_contract import GFX936_PACKED_VGPR_ADDRESSABLE
        shared_live, largest_allocation = live_shared(self.p)
        index_words = {}
        for value in loop_index_ranges(self.p.root):
            ll = self.layout(value.typ)
            if any(any(basis) for axis in ll.bases[1:3] for basis in axis):
                uid = root(value.uid)
                index_words[uid] = max(index_words.get(uid, 0), register_words(self.p, value.typ))
        for value in captured_loop_indices(self.p, root, register_alias):
            ll = self.layout(value.typ)
            if any(map(any, ll.bases[1])) and not coordinate_constancy(self, value)[1]:
                uid = value.uid
                index_words[uid] = max(index_words.get(uid, 0), storage_words[uid])
        live = {}; peak = 0; packed_peak = 0; scratch_peak = 0
        live_words = live_packed = 0
        live_data_words = data_peak = 0
        explicit_peak = max(shared_live.values(), default=0)
        shared_peak = explicit_peak
        for op in self.p.operations:
            if op.opcode in ('tt.reduce.return','tt.scan.return'): continue
            if op.opcode in ('arith.truncf','tt.fp_to_fp'):
                circuit=self.arithmetic(op)
                peak=max(peak,live_words+circuit.temporary_registers[1])
            for value in op.operands:
                key = root(value.uid); remaining[key] -= 1
                if remaining[key] <= 0 and key in live:
                    words = live.pop(key)
                    live_words -= words
                    packed = packed_words.get(key, words)
                    live_packed -= packed
                    if key not in index_words:
                        live_data_words -= packed
            if not register_alias(op) and op.opcode not in ('arith.constant','ub.poison'):
                for value in op.results:
                    key = root(value.uid)
                    if (value.typ.storage == 'register' and (value.typ.shape or not value.typ.pointer)
                            and remaining[key] > 0 and key not in live):
                        words = live[key] = storage_words[key]
                        live_words += words
                        packed = packed_words.get(key, words)
                        live_packed += packed
                        if key not in index_words:
                            live_data_words += packed
            peak = max(peak, live_words)
            packed_peak = max(packed_peak, live_packed)
            data_peak = max(data_peak, live_data_words)
            scratch = 0
            if op.opcode=='tle.exclusive_cumsum' and op.operands:
                value=op.operands[0]
                scratch=(value.typ.size+self.p.warps+1)*value.typ.bytes
            if op.opcode == 'ttg.convert_layout':
                a, b, proof, decomposition = conversions[op.uid]
                needs_shared = (proof['kind'] == 'workgroup' or
                                decomposition is not None and decomposition['algorithm'] == 'warp_shared')
                if needs_shared:
                    try:scratch=shared_exchange_map(a,b,max(op.results[0].typ.bits,8)).scratch_bytes
                    except InputError:pass  # pricing path exposes the unsupported map
            if op.opcode in ('tt.reduce','tt.scan') and op.operands:
                v = op.operands[0]; ll = self.layout(v.typ); axis = op.attrs.get('axis',0)
                wb = len(_span_solver([b[axis] for b in ll.bases[2]]))
                if wb:
                    if op.opcode=='tt.scan':scratch=self.scan(op).scratch_bytes
                    else:scratch=(v.typ.size//v.typ.shape[axis])*(1 << wb)*sum(operand.typ.bytes for operand in op.operands)
            scratch_peak = max(scratch_peak, scratch)
            shared_peak = max(shared_peak, shared_live.get(op.uid, 0) + scratch)
        # Integer addresses/ranges already participate in typed liveness. No
        # fixed reserve and no automatic halfword packing are allocation facts.
        capacity = self.contract.single_cta_vgpr_capacity(self.p.warps)
        index_upper = sum(index_words.values())
        index_uses = Counter()
        if index_words:
            for uid, uses in self.uses.items():
                key = root(uid)
                if key in index_words:
                    index_uses[key] += uses
        index_slots = allocate_index_slots(index_words, index_uses, max(0, capacity - data_peak))
        recipe = (({uid:root(uid) for uid in self.p.values}, packed_words, storage_words,
                   frozenset(op.uid for op in self.p.operations if register_alias(op)), index_slots)
                  if peak + index_upper > capacity and can_trace_pressure(self.p) else None)
        pressure_events = (pressure_trace(self.p, root, packed_words, capacity, register_alias, index_slots)
                           if packed_peak + index_upper > capacity else {})
        events = pressure_events.values()
        writes = sum(words for e in events for _, words in (*e.before, *e.after))
        reloads = sum(words for e in events for _, words in e.reloads)
        return ResourceAnalysis({'num_waves':self.p.warps,'wavefront_size':self.p.wave_size,'vgpr':max(peak,1),'vgpr_lower':max(packed_peak,1),'vgpr_upper':max(peak,1),'sgpr':0,'private_bytes':0,
                'fixed_lds_bytes':0,'shared_bytes':shared_peak,'max_workgroup_size':self.p.warps*self.p.wave_size,
                'resource_evidence':'TTGIR symbolic typed-liveness/scratch estimate; no backend resource metadata',
                'native_allocation': {'vgpr': None, 'sgpr': None, 'agpr': None, 'private_bytes': None,
                                      'lds_bytes': None, 'spill_count': None},
                'resource_estimate_details':{'live_vgpr_words_peak':peak,'live_vgpr_words_peak_range':[packed_peak,peak],'address_exec_reserve_words':0,'reserve_provisional':False,'explicit_shared_peak':explicit_peak,'transient_scratch_peak':scratch_peak,
                                             'largest_explicit_allocation':largest_allocation,'shared_lifetime':'alias-extended last use and scratch interference before HCU allocation',
                                             'allocator_exact':False,
                                             'packed_private_traffic_witness':{'store_words_per_lane':writes,'reload_words_per_lane':reloads,
                                                  'physical_vgpr_namespace':GFX936_PACKED_VGPR_ADDRESSABLE,
                                                  'single_cta_wave_capacity':capacity,'hoisted_index_words_per_lane':index_upper,
                                                  'resident_index_words_per_lane':sum(resident for _, resident in index_slots.values()),
                                                  'contract':'straight-line packed data materialization per control region'}}}, recipe)
