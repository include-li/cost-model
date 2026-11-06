"""Hardware effects inferred from TTGIR types, ownership and symbolic addresses.

Primitive opcode strings here are *lookup keys*, not observed/generated ISA.
No instruction selection, physical register allocation or backend metadata is
assumed to have run.  Estimates and compiler policy references are disclosed.
"""
from collections import defaultdict, Counter
from dataclasses import dataclass, field
from types import SimpleNamespace
import math
import re

from .calibration import Price
from .geometry import Access, Expr, expression
from .linear_layout import AXES, LinearLayout, _span_solver, _solve, ceil_power2, projected_owner_pairs
from .ttgir_ir import IRType, Pointer, MemDesc, Evaluator, known
from .safety import InputError
from .ttgir_demand import ElementDemand
from .ttgir_exchange import wave_decomposition
from .ttgir_swizzle import shared_exchange_map,remove_register_broadcasts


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
    issue_demand: dict = field(default_factory=dict)
    wave_coverage: set = field(default_factory=set)
    wave_demand: dict = field(default_factory=dict)
    wave_unknown_peak: dict = field(default_factory=dict)
    issue_packets: list = field(default_factory=list)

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
        return self


ALIASES = {'tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','tt.join','tt.split','tt.bitcast',
           'ttg.memdesc_index','ttg.local_dealloc','arith.extsi','arith.extui','arith.trunci','arith.index_cast'}
CONTROL = {'tt.return','scf.yield','scf.condition','tt.reduce.return','tt.scan.return'}


def free_alias(op):
    # A lane predicate is a scalar mask. Materializing per-lane integer 0/1
    # (or 0/-1) from that mask is not a free bit reinterpretation.
    mask_cast=op.opcode in ('arith.extui','arith.extsi') and op.operands and op.operands[0].typ.element=='i1' and op.results and op.results[0].typ.bits>1
    return op.opcode in ALIASES and not mask_cast


def register_words(program,typ):
    if typ.storage == 'shared': return 1
    if not typ.shape: return 2 if typ.pointer and not re.search(r',\s*3\s*>',typ.element) else max(1,math.ceil(typ.bits/32))
    ll = program.layouts.linear(typ.shape,typ.layout)
    n = ll.unique_extent('register')
    width = 32 if typ.pointer and re.search(r',\s*3\s*>',typ.element) else typ.bits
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
        compile_cache=getattr(program,'compile_analyses',None)
        if compile_cache is None:compile_cache={};program.compile_analyses=compile_cache
        facts=compile_cache.get(policy_key) if share_compile else None
        stats=getattr(program,'compile_analysis_stats',None)
        if stats is None:stats={'builds':0,'reuses':0};program.compile_analysis_stats=stats
        stats['reuses' if facts is not None else 'builds']+=1
        if facts is None:
            symbolic = Evaluator(program, symbolic_runtime=True)
            facts = SimpleNamespace(symbolic=symbolic,
                demand=ElementDemand(program, symbolic), uniform={}, groups={},
                uses=Counter(v.uid for op in program.operations for v in op.operands),
                arguments={v.name.lstrip('%'):v for v in program.arguments},
                masks={}, load_paths={})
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
        self.compile_load_value_paths = facts.load_paths
        self.warnings = []; self.issue_arithmetic_groups = {}
        if not hasattr(program,'compile_proof_stats'):program.compile_proof_stats={}
        self.compile_proof_stats=program.compile_proof_stats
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

    def primitive(self,key,kind,count=1.,width=0,waves=None,cache='L2',conflict=1,operands='',serial_depth=1,notes=''):
        out = Plan(); waves = float(self.p.warps if waves is None else waves)
        count = max(float(count),0.)
        if count == 0 or waves == 0: return out
        try:
            if kind == 'barrier': price = self.cal.barrier(max(1,int(waves)))
            else: price = self.cal.price(SimpleNamespace(opcode=key,kind=kind,width=width,operands=operands),cache=cache,conflict=conflict)
        except InputError as exc:
            price = None; self.warnings.append(str(exc))
        if price is None:
            out.unknown[key] = count*waves; return out
        store_contract=None;lds_contract=None
        if kind in ('lds_load','lds_store'):
            from .ttgir_memory_contracts import lds_independent_burst_price
            price,lds_contract=lds_independent_burst_price(self.cal,price,key,width,count)
        if kind=='vmem_store':
            from .ttgir_memory_contracts import store_completion_price
            price,store_contract=store_completion_price(self.cal,price,key,width)
        out.demand[price.resource] = price.interval*count*waves if kind != 'barrier' else 0.
        out.issue_demand = dict(out.demand)
        from .ttgir_issue_scope import FRONTEND
        if price.resource in FRONTEND and out.demand[price.resource]:
            if waves == self.p.warps:
                out.wave_coverage.add(price.resource)
                out.wave_demand = {(price.resource, wave): price.interval*count for wave in range(self.p.warps)}
            else:
                out.wave_unknown_peak[price.resource] = price.interval*count
        # Independent elements issue over time; their dependent latency is NOT
        # multiplied by element count. True recurrence depth remains separate.
        out.latency = price.latency*max(serial_depth,1)+(max(count/max(serial_depth,1),1)-1)*price.interval
        if lds_contract and serial_depth==1:
            out.latency=price.latency+lds_contract['issue_span_after_first']
        if kind == 'barrier': out.latency = price.latency*count; out.barriers = int(count)
        out.lookups.append({'primitive':key,'kind':kind,'inferred_instructions_per_wave':count,'issued_waves':waves,'price':price.as_dict(),
                            'inference':'TTGIR hardware-class estimate, not observed native instructions','notes':notes})
        if store_contract:out.lookups[-1]['completion_contract']=store_contract
        if lds_contract:out.lookups[-1]['lds_burst_contract']=lds_contract
        return out

    def layout(self,typ): return self.p.layouts.linear(typ.shape,typ.layout)

    def cache_scene(self,base):
        binding = self.instance.get('tensor_shapes',{}).get(base)
        argument = self.arguments.get(base)
        if binding is None or argument is None:
            return 'L2',{'evidence':'scenario_assumed','reason':'No verified allocation-shape binding; fixed shared L2 scene, not an observed hit rate.'}
        shape = binding.get('shape',[]) if isinstance(binding,dict) else binding
        footprint = math.prod(shape)*IRType((),argument.typ.pointee).bytes
        knees = self.cal.cache_knees.get('boundaries',[])
        level = 'HBM' if len(knees) >= 2 and footprint >= max(knees) else 'L2'
        return level,{'evidence':'mechanism_derived_scene','working_set_bytes':footprint,'input_shape':shape,'source':self.cal.cache_knees['source'],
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
                value,base,offset = args[:3]; mask = args[3] if len(args)>3 else None; typ = value.typ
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

    def atomic_address_support(self,pointer,typ):
        """Compile-visible bounded LDS index domain, not actual tensor routing."""
        value=pointer[0];op=value.producer
        if op is None or op.opcode!='tle.local_pointers' or len(op.operands)<2:return None
        desc=self.symbolic.evaluate(op.operands[0])
        if not isinstance(desc,MemDesc) or math.prod(desc.shape)>16:return None
        ll=self.layout(typ) if typ.shape else None
        # All hardware owners must satisfy the allocation bounds. Instance
        # values and sampled lane0 equality are not compile-time proofs.
        domain=set();owner_domains=[]
        for register in range(ll.extent('register') if ll else 1):
            for warp in range(self.p.warps):
                wave_domain=set()
                for lane in range(64):
                    c=ll.apply(register,lane,warp) if ll else ()
                    fact=self.symbolic.compile_facts.get(op.operands[1],c)
                    if fact.lower is None or fact.upper is None or fact.lower<0 or fact.upper>=math.prod(desc.shape):return None
                    wave_domain.update(range(fact.lower,fact.upper+1))
                owner_domains.append(frozenset(wave_domain));domain.update(wave_domain)
        if len(set(owner_domains))!=1 or len(domain) not in (1,2,4,8,16):return None
        return {'unique':len(domain),'scene':'shared_wave_addresses','allocation_elements':math.prod(desc.shape),
                'proof':'TTGIR local descriptor and compile-visible index bounds; disjoint per-wave address sets of this size do not fit the shared allocation.',
                'routing_assumption':'Balanced modulo-uniform routing over the proven domain; no actual input values are read.'}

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
        addresses = {}; bound_masks = {}; compile_masks = {}; canonical = {}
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
                if estimate is not None:bound_masks[c]=int(estimate[0]) if estimate[0] in (0.,1.) else None
                else:bound_masks[c]=known(self.eval.evaluate(mask,c)) if mask is not None else 1
            return bound_masks[c] != 0
        sample = address(coordinate())
        is_lds = isinstance(sample,Pointer) and sample.address_space == 3
        base = sample.base if isinstance(sample,Pointer) else ''
        if is_lds and atomic and hasattr(self.cal,'atomic_burst_contract'):
            from .runtime_atomics import summarized_atomic
            summary=summarized_atomic(self,op,typ,pointer,mask,sample,registers,coordinate,in_bounds,canonical_owner)
            if summary is not None:return summary
        maximum = 1 if atomic else max(1,16//ebytes)
        vector = min(maximum,registers)
        while vector > 1:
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
        width = vector*ebytes; out = Plan(memory_base=base,reads=not store,writes=store or atomic)
        kind = ('lds_' if is_lds else '')+('atomic' if atomic else 'store' if store else 'load')
        if not is_lds and not atomic: kind = 'vmem_'+('store' if store else 'load')
        cache,cache_proof = self.cache_scene(base) if not is_lds else ('L2',{})
        suf = 'b128' if width == 16 else 'b64' if width == 8 else 'b32' if width >= 4 else 'u16' if width == 2 else 'u8'
        if is_lds:
            primitive = ('ds_write_' if store else 'ds_read_')+suf
            if atomic: primitive = 'ds_add_'+('rtn_' if op.results and any(self.uses[v.uid] for v in op.results) else '')+'u32'
        else:
            path = 'buffer' if op.opcode.startswith('hcug.') else 'global'
            primitive = path+('_atomic_add' if atomic else '_store_' if store else '_load_')
            if not atomic: primitive += 'dwordx4' if width == 16 else 'dwordx2' if width == 8 else 'dword' if width >= 4 else 'short' if width == 2 else 'ubyte'
        maximum_latency = 0.; issued_positions = 0; seen_requests = set()
        atomic_requests=[]
        cohort_capable=is_lds and atomic and hasattr(self.cal,'atomic_burst_contract')
        support=self.atomic_address_support(pointer,typ) if cohort_capable else None
        for reg in range(0,registers,vector):
            offsets,active = [],[]; lds_lanes = []; mask_states=[];compile_mask_states=[];request_coordinates=[]
            for warp in range(waves):
                for lane in range(64):
                    c = coordinate(reg,lane,warp); on = enabled(c,reg,lane,warp) and in_bounds(reg,lane,warp)
                    request_coordinates.append(c)
                    from .ttgir_masks import status
                    eligible=in_bounds(reg,lane,warp) and (not (store or atomic) or canonical_owner(reg,lane,warp))
                    if predicate_estimator is not None:
                        bound=bound_masks.get(c)
                        mask_states.append('excluded_owner_or_shape' if not eligible else 'unresolved' if bound is None else 'known_false' if bound==0 else 'known_true')
                    else:mask_states.append(status(self,mask,c,eligible))
                    compile_value=compile_mask(c)
                    compile_mask_states.append('excluded_owner_or_shape' if not eligible else 'unresolved' if compile_value is None else 'known_false' if compile_value==0 else 'known_true')
                    addr = address(c); offset = addr.offset.times(ebytes) if isinstance(addr,Pointer) else None
                    offsets.append(offset); active.append(on)
                    if is_lds:
                        lds_lanes.append({'active':on,'unknown':offset is None,'constant':offset.const if offset else 0,'bank_terms':list(offset.terms) if offset else [],'symbol_group':repr(offset.terms) if offset else '?'})
            request_key = (tuple(offsets),tuple(active))
            if not atomic and request_key in seen_requests: continue
            seen_requests.add(request_key)
            # TTGIR already has the complete bank-term rows below. Avoid
            # building and hashing the legacy LLVM rows only to overwrite them.
            geom = Access(kind,width,base,offsets,active,op.block,str(op.uid),'TTGIR symbolic ownership').geometry(include_lds_offsets=False)
            if not atomic or self.eval.analysis_policy.get('runtime_data_estimates'):
                from .mask_templates import expected_geometry
                geom=expected_geometry(self,mask,request_coordinates,offsets,active,width,geom)
            geom['source'] = 'TTGIR SSA + LinearLayout hardware coordinates'; geom['register_group'] = reg; geom['vector_elements'] = vector
            if (self.eval.analysis_policy.get('runtime_data_estimates') and self.eval.analysis_policy.get('nonlinear_runtime_value_atoms') and
                    any(getattr(v,'runtime_data_dependent',False) for v in pointer if v is not None)):
                geom['runtime_address_estimate']={'kind':'structural address with unavailable SSA coordinate classes',
                    'affine_offsets_retained':True,'broadcast_identity_retained':True,'compiler_integer_congruence_retained':True,
                    'distinct_unproved_coordinates_assumed_independent':True,'tensor_contents_observed':False}
            from .ttgir_masks import evidence
            geom['mask_evidence']=evidence(mask_states,compile_mask_states)
            geom['unknown_control']=geom['mask_evidence']['bound_context_counts']['unresolved']>0
            if is_lds:
                geom['lds_lane_offsets'] = lds_lanes
                if self.eval.analysis_policy.get('runtime_data_estimates'):
                    from .runtime_estimates import runtime_dependent
                    geom['runtime_data_address_unknown']=any(runtime_dependent(value) for value in pointer if value is not None)
            issued = sum(w['active_lanes'] > 0 for w in geom['waves'])
            if not issued: continue
            if atomic:
                if cohort_capable:
                    atomic_requests.append((issued,tuple(w['active_lanes'] for w in geom['waves'])))
                    out.geometry.append(geom)
                    continue
                returned = bool(op.results and any(self.uses[v.uid] for v in op.results)); operands = 'glc' if returned else ''
                part = self.primitive(primitive,kind,1,width,issued,operands=operands)
            elif is_lds:
                bank = self.cal.phase_conflict(primitive,geom); part = self.primitive(primitive,kind,1,width,issued,conflict=bank['factor']); geom['bank_conflict'] = bank
            else:
                average_active = sum(w['active_lanes'] for w in geom['waves'])/issued
                average_lines = sum(w['lines'] for w in geom['waves'])/issued
                phase_lines = sum(w['phase32_lines'] for w in geom['waves'])/issued
                topo = self.cal.topology(width,store,average_active,average_lines,cache=cache,phase32_lines=phase_lines)
                part = self.primitive(primitive,kind,1,width,issued,cache=cache)
                for resource in part.demand: part.demand[resource] *= topo['factor']
                geom['topology'] = topo; geom['cache_scene'] = {'level':cache,**cache_proof}
            if op.opcode.startswith('hcug.buffer_') and mask is not None:
                # BufferOpsEmitter::fillCommonArgs selects an out-of-bounds
                # offset for masked lanes. This is address-generation work,
                # not another memory transaction. Width/coalescing changes
                # alter the number of such selects. Runtime values remain
                # symbolic when proving an unconditional predicate.
                unconditional = all(compile_mask(coordinate(reg,lane,warp)) == 1 for warp in range(waves) for lane in range(64))
                if not unconditional:
                    predication = self.primitive('v_cndmask_b32','valu',1,waves=issued,notes='Pinned HCU buffer emitter masks byte offsets with a select to the OOB sentinel; one select per vector request.')
                    part = Plan().add(predication).add(part)
                    geom['inferred_buffer_offset_predication'] = True
            # Independent memory requests overlap; retain a single tail plus
            # the issue/drain span, not sum(request latency).
            interval = max((item['price']['interval'] for item in part.lookups),default=0.)
            maximum_latency = max(maximum_latency,part.latency+issued_positions*interval)
            from .ttgir_issue_scope import assign_work
            owners = {wave: 1. for wave, info in enumerate(geom['waves']) if info['active_lanes'] > 0}
            assign_work(part, owners)
            part._issue_scope_ready = True
            issued_positions += 1; out.add(part,serial=False); out.geometry.append(geom)
            out.issue_packets.append({'register_group':reg,'vector_elements':vector,'plan':part})
        if cohort_capable:
            if not atomic_requests:return out
            shapes={counts for _,counts in atomic_requests}
            issued=atomic_requests[0][0];count=len(atomic_requests)
            eligible=(self.p.target=='hip:gfx936' and self.p.wave_size==64 and op.attrs.get('predicate')=='add' and typ.element=='i32' and len(shapes)==1 and
                      all(n in (0,64) for n in atomic_requests[0][1]) and support is not None)
            cohort=self.cal.atomic_burst_contract(primitive,count,issued,support['unique'],scene=support['scene']) if eligible else None
            if cohort is None:
                from .runtime_atomics import estimate_cohort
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
            return out
        out.latency = maximum_latency
        out.reason = 'Vector width from symbolic consecutive lane-owned addresses, pointer divisibility and equal masks; requests use measured phase/transaction geometry.'
        return out

    def _shared_geometry(self,typ,ll,vector,offset_function):
        rows = []
        for warp in range(self.p.warps):
            for lane in range(64):
                c = ll.apply(lane=lane,warp=warp)
                offset = offset_function(c)
                rows.append({'active':all(x<n for x,n in zip(c,typ.shape)),'unknown':False,'constant':offset,'bank_terms':[],'symbol_group':''})
        return {'lds_lane_offsets':rows,'source':'TTGIR ownership and inferred shared address map','width':vector*typ.bytes}

    def local_memory(self,op):
        store = op.opcode in ('ttg.local_store','ttg.local_alloc')
        if op.opcode == 'ttg.local_alloc' and not op.operands: return Plan()
        value = op.operands[0] if store else op.results[0]
        descriptor = op.results[0] if op.opcode == 'ttg.local_alloc' else op.operands[1] if store else op.operands[0]
        desc = self.eval.evaluate(descriptor)
        typ = value.typ; ll = self.layout(typ)
        vector = min(max(1,16//typ.bytes),ll.contiguous_registers())
        if isinstance(desc,MemDesc):
            try:
                offsets = lambda c:self.p.layouts.shared_offset(desc.shape,desc.layout,c)*typ.bytes+desc.offset.const
                first = self._shared_geometry(typ,ll,vector,offsets)
            except InputError: first = None
        else: first = None
        primitive = ('ds_write_' if store else 'ds_read_')+('b128' if vector*typ.bytes >= 16 else 'b64' if vector*typ.bytes == 8 else 'b32' if vector*typ.bytes >= 4 else 'u16' if typ.bytes == 2 else 'u8')
        conflict = self.cal.phase_conflict(primitive,first) if first else {'factor':1,'evidence':'scenario_assumed','reason':'Shared offset map unavailable'}
        count = math.ceil(ll.extent('register')/vector)
        out = self.primitive(primitive,'lds_store' if store else 'lds_load',count,vector*typ.bytes,conflict=conflict['factor'])
        if first: out.geometry.append({'shared_access':first,'lds_phase':conflict,'vector_elements':vector})
        out.memory_base = desc.base if isinstance(desc,MemDesc) else ''; out.reads = not store; out.writes = store
        return out

    def conversion(self,op):
        source,dest = op.operands[0].typ,op.results[0].typ
        a,b = self.layout(source),self.layout(dest); proof = a.conversion_to(b); kind = proof['kind']
        out = Plan(reason=proof['proof']); out.geometry.append({'ownership_conversion':proof})
        if kind == 'register': return out  # pure register renaming, not a transfer
        if kind == 'cluster': out.unknown['unmodeled_distributed_shared_conversion'] = 1; return out
        words = math.ceil(b.unique_extent('register')*max(dest.bits,8)/32)
        wave_shared = False
        if kind == 'wave':
            try: decomposition = wave_decomposition(a,b,max(dest.bits,8))
            except InputError as exc:
                decomposition = {'algorithm':'warp_shared','notes':str(exc),'source':'conservative source-policy shared fallback for non-subpermutation map'}
            out.geometry.append({'wave_exchange_decomposition':decomposition})
            if decomposition['algorithm'] != 'warp_shared':
                shuffles = decomposition['shuffle_words_per_lane']; selects = decomposition['select_words_per_lane']
                out.add(self.primitive('ds_bpermute_b32','shuffle',shuffles,4,notes='Source-pinned '+decomposition['algorithm']+' shuffle count after removing broadcasts and packing.'))
                if selects:
                    out.add(self.primitive('v_perm_b32' if dest.bits<32 else 'v_cndmask_b32','conversion' if dest.bits<32 else 'valu',selects,notes='Source-pinned mixed lane/register bit-swap selections.'))
                return out
            wave_shared = True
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
        directions={True:defaultdict(list),False:defaultdict(list)}
        for is_store,layout,typ in ((True,a,source),(False,b,dest)):
            layout = remove_register_broadcasts(layout)
            for register,vector,repetition in exchange.register_groups(layout):
                width = vector*max(1,exchange.bitwidth//8)
                suffix='b128' if width>=16 else 'b64' if width==8 else 'b32' if width>=4 else ('b16' if is_store else 'u16') if width==2 else ('b8' if is_store else 'u8')
                primitive = ('ds_write_' if is_store else 'ds_read_')+suffix
                geometry=exchange.geometry(layout,register,vector,self.p.warps,is_store)
                conflict=self.cal.phase_conflict(primitive,geometry)
                directions[is_store][repetition].append((primitive,width,conflict))
        for repetition in range(exchange.repetition_count):
            if repetition and not wave_shared:
                out.add(self.primitive('s_barrier','barrier'))
            for is_store in (True,False):
                accesses=directions[is_store][repetition]
                # Combine only contiguous homogeneous requests. No synthetic
                # cross-opcode/conflict burst price is invented; heterogeneous
                # segments retain their independently calibrated contracts.
                bursts=[]
                for primitive,width,conflict in accesses:
                    key=(primitive,width,conflict['factor'])
                    if bursts and bursts[-1][0]==key:bursts[-1][1].append(conflict)
                    else:bursts.append((key,[conflict]))
                part=Plan();max_latency=0.;issue_span=0.
                for (primitive,width,factor),conflicts in bursts:
                    count=len(conflicts)
                    request=self.primitive(primitive,'lds_store' if is_store else 'lds_load',count,width,conflict=factor,
                        notes='TTGIR ownership composed with source-pinned shared-swizzle map; contiguous independent requests in one scratch repetition priced as a measured LDS burst.')
                    interval=max((row['price']['interval'] for row in request.lookups),default=0.)
                    max_latency=max(max_latency,issue_span+request.latency);issue_span+=interval*count
                    part.add(request,serial=False)
                    for conflict in conflicts:
                        part.geometry.append({'shared_primitive':primitive,'repetition':repetition,'vector_bytes':width,'lds_phase':conflict})
                    part.geometry.append({'lds_request_burst':{'primitive':primitive,'repetition':repetition,
                        'requests_per_wave':count,'bank_conflict':factor,'direction':'store' if is_store else 'load',
                        'mixed_segment_queue_interaction':'not inferred from homogeneous independent microbench'}})
                part.latency=max_latency;out.add(part)
                if is_store and not wave_shared:out.add(self.primitive('s_barrier','barrier'))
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

    def dpp_combine(self,combiner,outputs,updates=1,fusion_allowed=True,waves=None):
        move=self.primitive('v_mov_b32_dpp','shuffle',outputs*updates,waves=waves,notes='Pinned ROCDL DPP update before reduction combiner.')
        combine=self.reduction_combiner(combiner,outputs,waves)
        if self.backend_scenario!='fused_dpp' or not fusion_allowed:
            return move.add(combine)
        if not move.lookups or not combine.lookups:return move.add(combine)
        a,b=move.lookups[0]['price'],combine.lookups[0]['price']
        # Routing and arithmetic coexist in a source-modified VOP. This fixed
        # max is a primitive-family witness, not a fitted fused-opcode price.
        price=Price(max(a['latency'],b['latency']),max(a['interval'],b['interval']),'VALU',
                    a['source']+' + '+b['source'],'mechanism_derived',
                    'Legal DPP source-modifier witness: max(routing, ALU) contracts; no fused-opcode measurement asserted.')
        issued=self.p.warps if waves is None else waves
        return Plan(latency=price.latency+max(0,outputs-1)*price.interval,demand={'VALU':price.interval*outputs*issued},
                    lookups=[{'primitive':'dpp_fused_'+combiner[0].opcode,'kind':'valu','inferred_instructions_per_wave':outputs,'issued_waves':issued,
                              'price':price.as_dict(),'inference':'source-supported backend witness, NOT observed ISA','notes':price.notes}])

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
        if register_reduce>1:
            out.add(self.reduction_combiner(combiner,outputs*(register_reduce-1),serial_depth=register_reduce-1))
        # Pinned TargetUtils classifies gfx936 as CDNA3; TargetInfo::warpReduce
        # overrides generic XOR for a full-wave single-combiner reduction.
        full_wave=single and lane_reduce==64 and self.p.target=='hip:gfx936'
        if full_wave:
            for step in range(6):
                fuse=legal and step<4;eligible_steps+=int(fuse)
                # Do not assert fusion of the two masked broadcasts.
                out.add(self.dpp_combine(combiner,outputs,fusion_allowed=fuse))
            out.add(self.primitive('v_readlane_b32','valu',outputs,notes='Pinned CDNA full-wave DPP reduction broadcasts the last lane with ReadlaneOp.'))
        elif lane_bits:
            lane_positions=[bit for bit,basis in enumerate(ll.bases[1]) if basis[axis]]
            for bit in reversed(lane_positions):
                stride=1<<bit
                if stride>=16:
                    key='ds_bpermute_b32' if stride>=32 else 'ds_swizzle_b32'
                    out.add(self.primitive(key,'shuffle',outputs*components,4,notes='Pinned HCU XOR stride '+str(stride)+'; payload components are explicit.'))
                    out.add(self.reduction_combiner(combiner,outputs))
                else:
                    updates=1 if stride<=2 else 2
                    # XOR4/8 use masked updates: inactive-lane old-value
                    # preservation is not assumed fusible in either witness.
                    fuse=legal and stride<=2;eligible_steps+=int(fuse)
                    if components==1:out.add(self.dpp_combine(combiner,outputs,updates,fuse))
                    else:
                        out.add(self.primitive('v_mov_b32_dpp','shuffle',outputs*components*updates,4))
                        out.add(self.reduction_combiner(combiner,outputs))
        if warp_bits:
            from .ttgir_reduce_shared import ReductionScratch
            scratch=ReductionScratch(self,op,axis,warp_reduce)
            out.scratch_bytes=scratch.elements*sum(v.typ.bytes for v in op.operands)
            out.add(scratch.initial_store())
            out.add(self.primitive('s_barrier','barrier'))
            # Pure arithmetic combine regions are speculatively inlined by
            # ReduceScanCommon::applyCombineOp even when threadIsNeeded is
            # false. Only the scratch loads/stores have that memory guard.
            for round_index in range(scratch.rounds):
                out.add(scratch.partial('lds_load',round_index))
                for bit in reversed(range(warp_bits)):
                    stride=1<<bit;updates=1 if stride<=2 else 2;fuse=legal and stride<=2;eligible_steps+=int(fuse)
                    if components==1:out.add(self.dpp_combine(combiner,1,updates,fuse))
                    else:
                        out.add(self.primitive('v_mov_b32_dpp','shuffle',components*updates,4))
                        out.add(self.reduction_combiner(combiner))
                out.add(scratch.partial('lds_store',round_index))
            out.add(self.primitive('s_barrier','barrier'))
            out.add(scratch.broadcast_load())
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
        def combine(count,depth=1,notes=''):
            out.add(self.primitive(key,'valu',count*combine_count,serial_depth=max(depth,1)*combine_count,notes=notes))
        if spt > 1:
            combine(chunks*(spt-1),spt-1,'scanThreadContiguousElements: ordered prefix within each contiguous register chunk')
        # shuffleUp is implemented with DS bpermute on this pinned HCU path,
        # not the XOR/DPP reduction network. Each scan step also predicates
        # laneIdAxis>=distance and preserves the prefix in earlier lanes.
        for bit in range(lane_bits):
            out.add(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='HCU shuffleUp distance '+str(1 << bit)+' for chunk ends'))
            combine(chunks)
            out.add(self.primitive('v_cndmask_b32','valu',chunks*components,notes='warpScan preserves lanes below the prefix distance'))
        if axis_waves > 1:
            parallel_lanes = max(1,self.p.warps//axis_waves)*(64//lanes)
            out.scratch_bytes = self.p.warps*(64//lanes)*parallel_chunks*axis_blocks*sum(max(1,v.typ.bytes) for v in op.operands)
            out.add(self.primitive('ds_write_b32','lds_store',chunks*components,4,notes='storeWarpAccumulator: one last-lane partial per chunk and scan stream'))
            out.add(self.primitive('s_barrier','barrier'))
            out.add(self.primitive('ds_read_b32','lds_load',chunks*axis_waves*components,4,notes='AddPartialReduce: each chunk reads the partial from every unique axis wave'))
            partial_combines = parallel_chunks*(axis_blocks*axis_waves-1)
            combine(partial_combines,max(axis_waves-1,1))
            out.add(self.primitive('v_cndmask_b32','valu',partial_combines*components,notes='partial prefix selects the participating preceding waves'))
            combine(chunks)  # last element receives the preceding-wave carry
            out.add(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='previous lane prefix for updating the other contiguous elements'))
            out.add(self.primitive('v_cndmask_b32','valu',chunks*components))
            if spt > 1:
                combine(chunks*(spt-1))
            # Only the first axis block has first-wave/first-thread guards.
            out.add(self.primitive('v_cndmask_b32','valu',parallel_chunks*spt*components))
        elif registers > 1:
            if lanes > 1:
                out.add(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4))
                out.add(self.primitive('v_cndmask_b32','valu',chunks*components))
                if axis_blocks > 1:
                    out.add(self.primitive('ds_bpermute_b32','shuffle',chunks*components,4,notes='last-lane prefix carries between register tiles'))
            if axis_blocks > 1: combine(parallel_chunks*(axis_blocks-1))
            if spt > 1: combine(chunks*(spt-1))
        if op.attrs.get('reverse'):
            # Pinned lowering reverses both input and output with XOR networks.
            for bit in range(6):
                stride = 1 << bit
                shuffle_key = 'ds_bpermute_b32' if stride == 32 else 'ds_swizzle_b32' if stride == 16 else 'v_mov_b32_dpp'
                updates = 2 if stride in (4,8) else 1
                out.add(self.primitive(shuffle_key,'shuffle',2*registers*components*updates,4,notes='flip(scan(flip())) reverse scan'))
        out.geometry.append({'scan_axis':axis,'contiguous_elements_per_thread':spt,'register_chunks':chunks,'axis_blocks':axis_blocks,
                             'unique_axis_lanes':lanes,'unique_axis_waves':axis_waves,'scratch_bytes':out.scratch_bytes,
                             'source':'pinned HCU ScanOpToLLVM.cpp and ScanLoweringHelper; no operator name or measurement used'})
        return out

    def matrix(self,op):
        out = Plan(); typ = op.results[0].typ; fields = self.p.layouts.fields(typ.layout)
        if 'amd_mfma' not in self.p.layouts.raw(typ.layout): out.unknown['unmodeled_dot_encoding'] = 1; return out
        instr = fields.get('instrShape',[16,16,16]); waves = fields.get('warpsPerCTA',[self.p.warps,1]); tiles = fields.get('tilesPerWarp',[1]*len(typ.shape))
        m,n = typ.shape[-2:]; k = op.operands[0].typ.shape[-1]
        # Matrix work is emitted even in replicated waves when the tensor is
        # smaller than warpsPerCTA*instruction shape. It is not divided away.
        mt = max(1,math.ceil(m/(instr[0]*waves[-2]))); nt = max(1,math.ceil(n/(instr[1]*waves[-1])))
        kt = math.ceil(k/instr[2]); per_wave = mt*nt*kt
        element = op.operands[0].typ.element
        key = 'v_mmac_'+('i32_16x16x16_i8' if element in ('i8','u8') else 'f32_16x16x16_bf16')
        out.add(self.primitive(key,'matrix',per_wave,serial_depth=kt,notes='Instruction tile, K recurrence, independent accumulator tiles and real wave replication from TTGIR.'))
        ll = self.layout(typ)
        out.geometry.append({'matrix_tile':instr,'per_wave_accumulator_tiles':[mt,nt],'k_recurrence':kt,'instructions_per_wave':per_wave,
                             'issued_waves':self.p.warps,'unique_output_waves':ll.unique_extent('warp'),'replicated_work_waves':self.p.warps/max(ll.unique_extent('warp'),1),
                             'input_format':element,'price_family':'measured HCU same-shape MMAC family'})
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
        if not op.results: return Plan()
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
            if typ.pointer or typ.element.startswith('i'): count = min(count,self.physical_groups(op.results[0]))
            else: count = min(count,self.compiler_component_groups(op.results[0]))
        scalar_integer = not typ.shape and (typ.element.startswith('i') or typ.pointer) and self.scalar_uniform(op.results[0])

        if code in ('arith.andi','arith.ori','arith.xori') and typ.element=='i1':
            key={'arith.andi':'s_and_b','arith.ori':'s_or_b','arith.xori':'s_xor_b'}[code]+str(self.p.wave_size)
            return self.primitive(key,'salu',count,waves=waves,
                                  notes='Predicate i1 lane-mask boolean arithmetic in scalar wave-mask registers; not a vector integer add. Source: LLVM SILowerI1Copies at pinned llvm-hash.')
        if code in ('arith.extui','arith.extsi') and op.operands and op.operands[0].typ.element=='i1':
            uniform=self.scalar_uniform(op.operands[0])
            return self.primitive('s_cselect_b32' if uniform else 'v_cndmask_b32','salu' if uniform else 'valu',count,waves=waves,
                                  notes='Materialize a lane mask as integer 0/1 (zero extension) or 0/-1 (sign extension), rather than assume a free alias.')
        if code in ('tt.get_program_id','tt.get_num_programs'): return self.primitive('s_mov_b32','salu',1,waves=self.p.warps,notes='Per-wave dispatch-value materialization estimate, not a single workgroup execution.')
        if code == 'tt.make_range': return self.primitive('v_mbcnt_lo_u32_b32','valu',1)
        if code.startswith('math.'):
            key = {'math.exp2':'v_exp_f32','math.exp':'v_exp_f32','math.log2':'v_log_f32','math.log':'v_log_f32','math.rsqrt':'v_rsq_f32','math.sqrt':'v_sqrt_f32','math.sin':'v_sin_f32','math.cos':'v_cos_f32'}.get(code)
            if key:
                if code in ('math.exp','math.log'): out.add(self.primitive('v_mul_f32','valu',count,waves=waves))
                out.add(self.primitive(key,'sfu',count,waves=waves)); return out
            return self.primitive('v_and_b32' if code == 'math.absf' else 'v_ceil_f32','valu',count,waves=waves)
        if code in ('arith.divsi','arith.divui','arith.remsi','arith.remui'):
            from .predicate_estimates import compile_literal
            divisor = compile_literal(self.symbolic,op.operands[1]) if len(op.operands)>1 else None
            if isinstance(divisor,int) and divisor > 0 and divisor & (divisor-1) == 0:
                return self.primitive('s_lshr_b32' if scalar_integer else 'v_lshrrev_b32','salu' if scalar_integer else 'valu',0 if divisor == 1 and 'div' in code else count,waves=waves,notes='Power-of-two integer division/remainder is strength-reduced; uniform integer arguments use scalar ALU.')
            out.add(self.primitive('v_rcp_iflag_f32','sfu',count,waves=waves))
            out.add(self.primitive('v_mul_lo_u32','valu',count*4,waves=waves,serial_depth=4)); return out
        if code == 'arith.divf':
            out.add(self.primitive('v_rcp_f32','sfu',count,waves=waves))
            out.add(self.primitive('v_fma_f32','valu',count*3,waves=waves,serial_depth=3)); return out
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
                out.add(self.primitive('v_cmp_class_f32','valu',count,waves=waves,notes='BF16 RTNE NaN test, not an FP16 cvt.'))
                out.add(self.primitive('v_bfe_u32','valu',count,waves=waves,notes='Retained upper-half LSB: (bits>>16)&1.'))
                out.add(self.primitive('v_add3_u32','valu',count,waves=waves,notes='Integer round-to-nearest-even bias bits+lsb+0x7fff.'))
                out.add(self.primitive('v_cndmask_b32','valu',count,waves=waves,notes='Preserve canonical NaN on conversion.'))
                out.add(self.primitive('v_lshrrev_b32','valu',count,waves=waves,notes='Extract BF16 upper-half payload.'))
                return out
            key = 'v_cvt_f32_f16' if code in ('arith.extf','arith.uitofp') else 'v_cvt_f16_f32'
            out.add(self.primitive(key,'conversion',count,waves=waves)); return out
        if code in ('arith.addf','arith.subf','arith.mulf','arith.maxnumf','arith.minnumf'):
            packed = typ.element == 'f32' and count >= 2 and any(v.producer and v.producer.opcode == 'arith.extf' and v.producer.operands[0].typ.bits == 16 for v in op.operands)
            # Do not apply the two-element packing factor unless the selected
            # primitive actually performs two FP32 operations. Previously any
            # widened narrow operand halved mul/min/max counts while still
            # selecting scalar v_mul_f32/v_max_f32: no hardware supports that
            # accounting. Existing same-target v_pk_add_f32 measurements support
            # only the explicitly selected packed-add family here.
            packed_add = packed and code in ('arith.addf','arith.subf')
            key = 'v_pk_add_f32' if packed_add else 'v_mul_f32' if code == 'arith.mulf' else 'v_max_f32' if code == 'arith.maxnumf' else 'v_min_f32' if code == 'arith.minnumf' else 'v_add_f32'
            return self.primitive(key,'valu',math.ceil(count/2) if packed_add else count,waves=waves,notes='Packed independent pairs only when a measured two-element primitive is selected.' if packed_add else '')
        if code in ('tt.addptr','tle.local_pointers'):
            return self.primitive('s_add_u32' if scalar_integer else 'v_add_u32','salu' if scalar_integer else 'valu',count*(1 if code == 'tle.local_pointers' else 2),waves=waves)
        if code == 'tt.clampf': return self.primitive('v_med3_f32','valu',count,waves=waves)
        if code.startswith('arith.'): return self.primitive('s_add_u32' if scalar_integer else 'v_add_u32','salu' if scalar_integer else 'valu',count,waves=waves)
        out.unknown['unmodeled_ttgir_operation:'+code] = count*waves; return out

    def plan(self,op):
        # Separate compile-visible mechanism summaries from context-sensitive
        # address/mask facts. Even on a hit the dependency/issue/memory schedule
        # is rerun with the current state; no elapsed-time result is reused.
        from .geometry_reuse import clone_summary
        cache = getattr(self, 'analysis_facts', None)
        mechanisms=getattr(self,'mechanism_facts',cache)
        static_key=None;physical_key=None;physical_cache=None;mechanism_stats=None
        compile_mechanism = (op.opcode in ('ttg.convert_layout','tt.reduce','tt.scan','tt.dot','tle.exclusive_cumsum','gpu.barrier',
                'tt.addptr','tle.local_pointers','tt.make_range','tt.get_program_id','tt.get_num_programs','tt.fp_to_fp','tt.clampf') or
                op.opcode.startswith(('arith.','math.')))
        if self.eval.analysis_policy.get('sample_loop_geometry') and compile_mechanism:
            # These complete mechanisms never inspect SSA values, use counts,
            # caller sizes or incoming clocks. Equivalent encodings can share
            # their price even when the surrounding SSA graph differs.
            common=(self.p.target,self.p.wave_size,self.p.warps)
            if op.opcode=='ttg.convert_layout' and op.operands and op.results:
                source,dest=op.operands[0].typ,op.results[0].typ
                physical_key=('conversion',common,source.element,dest.element,self.layout(source),self.layout(dest))
            elif op.opcode=='tle.exclusive_cumsum' and op.operands:
                typ=op.operands[0].typ
                if len(typ.shape)==1 and typ.shape[0]>0 and typ.element in ('i32','f32') and op.attrs.get('axis',0)==0:
                    physical_key=('exclusive_cumsum',common,typ.element,self.layout(typ),op.attrs.get('reverse',False),
                                  tuple((v.typ.shape,v.typ.element,v.typ.storage) for v in op.results))
            elif op.opcode=='gpu.barrier':physical_key=('barrier',common)
            elif op.opcode=='tt.reduce' and op.operands and op.results:
                from .expression_reuse import physical_type_key
                combiner=tuple((inner.opcode,tuple(v.typ.element for v in inner.operands),
                                tuple(v.typ.element for v in inner.results),repr(sorted(inner.attrs.items())))
                               for region in op.regions for inner in region.operations)
                physical_key=('reduction',common,self.backend_scenario,op.attrs.get('axis',0),
                              tuple(physical_type_key(self.p,v.typ) for v in (*op.operands,*op.results)),combiner)
            if physical_key is not None:
                from ...execution import mechanism_facts
                physical_cache=mechanism_facts()
                if physical_cache is not None:
                    # The owner itself pins calibration lifetime and identity.
                    # Unhashable custom fixture calibrations use local reuse.
                    try:hash(self.cal)
                    except TypeError:physical_cache=None
                    physical_key=(self.cal,physical_key) if physical_cache is not None else physical_key
                mechanism_stats=getattr(self.p,'physical_mechanism_stats',None)
                if mechanism_stats is None:
                    mechanism_stats={'hits':0,'misses':0};self.p.physical_mechanism_stats=mechanism_stats
                if physical_cache is not None and physical_key in physical_cache:
                    summary,warnings=physical_cache[physical_key];physical_cache.move_to_end(physical_key)
                    mechanism_stats['hits']+=1;self.warnings.extend(warnings)
                    return clone_summary(summary)
        if mechanisms is not None and self.eval.analysis_policy.get('sample_loop_geometry') and compile_mechanism:
            # These mechanisms depend on encoded types/layouts, the combiner
            # and the backend witness, not payloads, pids or SSA epochs.
            local_identity=physical_key if physical_key is not None else op.uid
            static_key=('compile-mechanism',id(self.p),local_identity,self.backend_scenario if op.opcode=='tt.reduce' else None)
            if static_key in mechanisms:
                summary,warnings=mechanisms[static_key];self.warnings.extend(warnings)
                if mechanism_stats is not None:mechanism_stats['hits']+=1
                return clone_summary(summary)
        if mechanism_stats is not None:mechanism_stats['misses']+=1
        prior_key=None;prior_cache=None;prior_origin=None
        if mechanisms is not None and not compile_mechanism:
            from collections import OrderedDict
            from .runtime_geometry import memory_prior
            prior_key,prior_origin=memory_prior(self,op)
            if prior_key is not None:
                stats=getattr(self.p,'runtime_geometry_stats',None)
                if stats is None:
                    stats={'hits':0,'misses':0,'evictions':0};self.p.runtime_geometry_stats=stats
                from ...execution import memory_facts
                prior_cache=memory_facts()
                try:hash(self.cal)
                except TypeError:prior_cache=None
                if prior_cache is not None:prior_key=(self.cal,prior_key)
                else:prior_cache=mechanisms.setdefault(('runtime-memory-priors',),OrderedDict())
                if prior_key in prior_cache:
                    stats['hits']+=1
                    summary,warnings,origin=prior_cache[prior_key];prior_cache.move_to_end(prior_key)
                    self.warnings.extend(warnings)
                    base=getattr(self,'memory_prior_base',summary.memory_base)
                    rebound=(summary.memory_base,base) if summary.memory_base is not None and base!=summary.memory_base else None
                    reused=clone_summary(summary,prior_origin-origin if prior_origin is not None else 0,memory_base=rebound)
                    typ=self._memory_spec(op)[0]
                    reused.geometry=[dict(row,runtime_atomic_summary=dict(row['runtime_atomic_summary'],layout=typ.layout))
                        if 'runtime_atomic_summary' in row else row for row in reused.geometry]
                    return reused
                stats['misses']+=1
        key = None; translation = None
        if cache is not None and not self.eval.bindings and not self.eval.evaluation_epoch:
            dynamic = op.opcode in ('tt.load','tt.store','tt.atomic_rmw',
                'hcug.buffer_load','hcug.buffer_store','hcug.buffer_atomic_rmw',
                'ttg.local_load','ttg.local_store','ttg.local_alloc')
            context = (repr(self.instance), self.eval.pid, self.eval.grid) if dynamic else None
            if dynamic:
                from .geometry_reuse import translation_key
                translation = translation_key(self, op)
                if translation is not None:
                    context = ('aligned-vmem-translation', repr(self.instance), self.eval.grid, translation[0])
            witness = self.backend_scenario if op.opcode == 'tt.reduce' else None
            key = (id(self.p), op.uid, witness, context)
            if key in cache:
                summary, warnings, origin = cache[key]
                self.warnings.extend(warnings)
                return clone_summary(summary, translation[1]-origin if translation is not None else 0)
        runtime = getattr(self, 'runtime_facts', None) if static_key is None else None
        runtime_key = None; runtime_translation = None
        if runtime is not None:
            from .runtime_facts import translated_memory
            runtime_translation = translated_memory(self, op, runtime)
            if runtime_translation is not None:
                context = ('translation', runtime_translation[0], repr(self.instance), self.eval.grid)
                runtime_key = (op.uid, None, context)
            elif runtime.share_witnesses and all(runtime.certified(self.eval, v) for v in op.operands):
                runtime_key = (op.uid, self.backend_scenario if op.opcode == 'tt.reduce' else None,
                               ('frame', runtime.frame(self.eval)))
            if runtime_key is not None and runtime_key in runtime.plans:
                summary, warnings, origin = runtime.plans[runtime_key]
                runtime.plans.move_to_end(runtime_key)
                self.warnings.extend(warnings)
                return clone_summary(summary, runtime_translation[1]-origin if runtime_translation else 0)
        warning_start = len(self.warnings)
        plan = self._plan(op)
        from .ttgir_issue_scope import assign_work, ensure_scope
        # Arithmetic's demand pruning can leave different register counts in
        # different waves. Reuse the existing requested-component work budget.
        if plan.demand and op.results and op.results[0].typ.shape and (op.opcode.startswith(('arith.','math.')) or op.opcode in ('tt.fp_to_fp','tt.clampf','tt.addptr','tle.local_pointers','tt.make_range')):
            value = op.results[0]
            groups = self.issue_arithmetic_groups.get(op.uid)
            if groups is None:groups = self.demand.register_groups(value,self.layout(value.typ),self.p.warps)
            assign_work(plan,{wave: count for wave,count in enumerate(groups) if count})
        plan = ensure_scope(self,op,plan)
        if physical_cache is not None and physical_key is not None and not plan.unknown:
            physical_cache[physical_key]=(clone_summary(plan),tuple(self.warnings[warning_start:]))
            while len(physical_cache)>1024:physical_cache.popitem(last=False)
        if prior_key is not None:
            original_key=prior_key[1] if prior_cache is memory_facts() else prior_key
            summary_only=original_key[0]=='runtime-atomic-summary-only'
            certified_summary=any('runtime_atomic_summary' in row for row in plan.geometry)
            if original_key[0] in ('runtime-memory-prior','runtime-atomic-summary-only'):
                plan.geometry.append({'analysis_approximation':{'kind':'structural runtime-memory prior',
                    'known_parameters_and_masks_in_key':True,'unknown_variable_incidence_retained':True,
                    'aligned_uniform_address_translation':prior_origin is not None,
                    'complete_memory_SSA_slice_or_certified_prior_law_in_key':True,
                    'payload_values_and_execution_times_reused':False,'fresh_dependencies_and_memory_effects':True}})
            if not summary_only or certified_summary:
                prior_cache[prior_key]=(clone_summary(plan),tuple(self.warnings[warning_start:]),prior_origin)
                while len(prior_cache)>2048:
                    prior_cache.popitem(last=False);self.p.runtime_geometry_stats['evictions']+=1
                self.p.runtime_geometry_stats['peak_entries']=max(self.p.runtime_geometry_stats.get('peak_entries',0),len(prior_cache))
        if static_key is not None:mechanisms[static_key]=(clone_summary(plan),tuple(self.warnings[warning_start:]))
        if key is not None:
            cache[key] = (clone_summary(plan), tuple(self.warnings[warning_start:]), translation[1] if translation is not None else None)
        if runtime_key is not None:
            runtime.put_plan(runtime_key, (clone_summary(plan), tuple(self.warnings[warning_start:]),
                                          runtime_translation[1] if runtime_translation else None))
        return plan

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
        if code == 'gpu.barrier':return self.primitive('s_barrier','barrier')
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
            result = op.opcode in ('arith.constant','tt.get_program_id','tt.get_num_programs') or (op.opcode.startswith('arith.') and op.opcode not in ('arith.fptoui','arith.fptosi','arith.bitcast') and all(self.scalar_uniform(v,seen) for v in op.operands))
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
            axes=coordinate_axes(value,self.p)
            if all(not any(basis[axis] for axis in axes) for basis in ll.bases[0]):
                # Register contributions vanish in every coordinate on which
                # this value depends. This is an all-lane/all-wave equality
                # certificate even when the value varies between lanes.
                self.component_group_cache[cache_key]=1
                return 1
        registers=list(dict((ll.apply(register),register) for register in range(ll.extent('register'))).values())
        if self.eval.analysis_policy.get('runtime_data_estimates'):
            # Equal projections imply equal coordinates at EVERY lane/warp:
            # LinearLayout adds the same GF(2) lane/warp contribution. Keep
            # one representative of each proved-equal register class before
            # refining the remaining classes with symbolic value facts.
            registers=list({tuple(ll.apply(r)[axis] for axis in sorted(axes)):r for r in registers}.values())
        partitions=[registers]
        def key(item):
            if ignore_affine_constants:
                if isinstance(item,Pointer):return ('pointer',item.base,item.offset.terms)
                if isinstance(item,Expr):return ('expression',item.terms)
                return ('compile_coordinate',)
            return item
        axes=tuple(sorted(axes)) if self.eval.analysis_policy.get('runtime_data_estimates') else tuple(range(len(value.typ.shape)))
        for warp,lane in projected_owner_pairs(ll,axes,self.p.warps):
            refined=[]
            for group in partitions:
                if len(group)==1:refined.append(group);continue
                classes=defaultdict(list)
                for register in group:
                    from .abstract_addresses import evaluate as structural_value
                    item=structural_value(self.symbolic,value,ll.apply(register,lane,warp))
                    classes[key(item)].append(register)
                refined.extend(classes.values())
            partitions=refined
            if len(partitions)==len(registers):break
        count=len(partitions)
        self.component_group_cache[cache_key]=count
        return count

    def physical_groups(self,value):
        return self.compiler_component_groups(value,ignore_affine_constants=True)

    def resources(self):
        # Map zero-copy views and loop-carried SSA to storage roots. Charging
        # each broadcast/reshape or every loop phi as a new allocation would
        # grossly overstate VGPRs and manufacture spills.
        parent = {uid:uid for uid in self.p.values}
        def root(uid):
            while parent[uid] != uid:
                parent[uid] = parent[parent[uid]]; uid = parent[uid]
            return uid
        def merge(uid,storage): parent[root(uid)] = root(storage)
        for op in self.p.operations:
            if free_alias(op) and op.operands:
                for value in op.results: merge(value.uid,op.operands[0].uid)
            if op.opcode in ('scf.for','scf.while'):
                body = op.regions[-1] if op.regions else None
                yields = next((o for o in reversed(body.operations) if o.opcode == 'scf.yield'),None) if body else None
                for i,carry in enumerate(op.loop_arguments):
                    if i < len(op.results): merge(op.results[i].uid,carry.uid)
                    if yields and i < len(yields.operands): merge(yields.operands[i].uid,carry.uid)
        storage_words = {}; remaining = Counter()
        for uid,value in self.p.values.items():
            key = root(uid)
            if value.typ.storage == 'shared': continue
            words = register_words(self.p,value.typ)
            if value.typ.shape:
                groups=self.physical_groups(value) if value.typ.pointer or value.typ.element.startswith('i') else self.compiler_component_groups(value)
                words = min(words,groups*max(1,math.ceil(value.typ.bits/32)))
            storage_words[key] = max(storage_words.get(key,0),words)
            remaining[key] += self.uses[uid]
        live = {}; peak = 0; shared = {}; shared_peak = 0; scratch_peak = 0
        for op in self.p.operations:
            if op.opcode in ('tt.reduce.return','tt.scan.return'): continue
            for value in op.operands:
                key = root(value.uid); remaining[key] -= 1
                if remaining[key] <= 0: live.pop(key,None)
            if not free_alias(op) and op.opcode not in ('arith.constant','ub.poison'):
                for value in op.results:
                    key = root(value.uid)
                    if value.typ.storage == 'register' and (value.typ.shape or not value.typ.pointer) and remaining[key] > 0:
                        live[key] = storage_words[key]
            peak = max(peak,sum(live.values()))
            if op.opcode == 'ttg.local_alloc' and op.results:
                v = op.results[0]; shared[v.uid] = v.typ.size*v.typ.bytes
            if op.opcode == 'ttg.local_dealloc' and op.operands: shared.pop(op.operands[0].uid,None)
            shared_peak = max(shared_peak,sum(shared.values()))
            if op.opcode=='tle.exclusive_cumsum' and op.operands:
                value=op.operands[0]
                scratch=(value.typ.size+self.p.warps+1)*value.typ.bytes
                scratch_peak=max(scratch_peak,scratch)
                shared_peak=max(shared_peak,sum(shared.values())+scratch)
            if op.opcode == 'ttg.convert_layout':
                a,b = self.layout(op.operands[0].typ),self.layout(op.results[0].typ)
                kind=a.conversion_to(b)['kind'];needs_shared=kind=='workgroup'
                if kind=='wave':
                    try:needs_shared=wave_decomposition(a,b,max(op.results[0].typ.bits,8))['algorithm']=='warp_shared'
                    except InputError:needs_shared=True
                if needs_shared:
                    try:scratch_peak=max(scratch_peak,shared_exchange_map(a,b,max(op.results[0].typ.bits,8)).scratch_bytes)
                    except InputError:pass  # pricing path exposes the unsupported map
            if op.opcode in ('tt.reduce','tt.scan') and op.operands:
                v = op.operands[0]; ll = self.layout(v.typ); axis = op.attrs.get('axis',0)
                wb = len(_span_solver([b[axis] for b in ll.bases[2]]))
                if wb:
                    if op.opcode=='tt.scan':scratch_peak=max(scratch_peak,self.scan(op).scratch_bytes)
                    else:scratch_peak=max(scratch_peak,(v.typ.size//v.typ.shape[axis])*(1 << wb)*sum(operand.typ.bytes for operand in op.operands))
        # One lane-ID word and one outstanding byte address plus predicate
        # form a structural lower-level temporary reserve. It is provisional,
        # explicitly reported, and not selected from any operator timings.
        reserve = 1+2+1
        peak += reserve
        return {'num_waves':self.p.warps,'wavefront_size':self.p.wave_size,'vgpr':peak,'sgpr':0,'private_bytes':0,
                'fixed_lds_bytes':0,'shared_bytes':max(shared_peak,scratch_peak),'max_workgroup_size':self.p.warps*self.p.wave_size,
                'resource_evidence':'TTGIR symbolic typed-liveness/scratch estimate; no backend resource metadata',
                'resource_estimate_details':{'live_vgpr_words_peak':peak-reserve,'address_exec_reserve_words':reserve,'reserve_provisional':True,'explicit_shared_peak':shared_peak,'transient_scratch_peak':scratch_peak,
                                             'allocator_exact':False,'spill_prediction':'not yet priced: typed liveness is not physical allocation'}}
