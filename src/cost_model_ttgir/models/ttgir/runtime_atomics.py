"""LDS atomic cost estimates for unavailable runtime routing/control only.

Use independent measured cohorts as anchors. Static wave/request/active-lane
counts are retained; only the unobserved routing gets a distribution prior.
Count/wave extrapolation preserves CU-shared service work and an anchor tail,
and is disclosed rather than presented as another measured endpoint.
"""
from collections import Counter
import math
from .ttgir_ir import Pointer
from .runtime_estimates import runtime_dependent,coordinate_axes
from .ttgir_atomic_contracts import AtomicCohort, no_return_release, same_word_release


def uniform_wave_words(offsets, active):
    """Return the exact contiguous, evenly shared words of one full wave."""
    if len(offsets) != 64 or not all(active) or None in offsets:
        return ()
    counts = Counter(offsets)
    if len(set(counts.values())) != 1 or len({word.terms for word in counts}) != 1:
        return ()
    words = tuple(sorted(counts, key=lambda word: word.const))
    if any(word.const != words[0].const + 4 * i for i, word in enumerate(words)):
        return ()
    return words


def lds_cohort_route(waves):
    """Witness the measured cross-wave address relationship."""
    if not waves or not all(waves) or len({len(words) for words in waves}) != 1:
        return None
    first = waves[0]
    if all(words == first for words in waves):
        return len(first), 'shared_wave_addresses'
    starts = {words[0] for words in waves}
    if len(starts) != len(waves):
        return None
    if all(word.terms == first[0].terms and (word.const - first[0].const) % 128 == 0
           for word in starts) and len({word for words in waves for word in words}) == len(first) * len(waves):
        return len(first), 'disjoint_wave_regions_same_bank_map'
    return None


def runtime_routing(hw,op,typ,pointers,mask):
    if not hw.eval.analysis_policy.get('runtime_data_estimates') or typ.element!='i32' or op.attrs.get('predicate')!='add':return False
    return (any(runtime_dependent(value) for value in pointers if value is not None) or
            mask is not None and runtime_dependent(mask) or bool(getattr(hw,'runtime_data_control',False)))


def direct_local_index(pointers, sample):
    """Find the index of a direct local allocation, not a descriptor view."""
    producer = pointers[0].producer
    if (pointers[1] is None and producer and producer.opcode == 'tle.local_pointers'
            and len(producer.operands) == 2):
        descriptor, index = producer.operands
        if (descriptor.producer and descriptor.producer.opcode == 'ttg.local_alloc'
                and sample.base == f'shared:{descriptor.uid}'):
            # The memdesc shape describes the allocation, not a varying
            # tensor value. For a direct allocation, the index alone varies
            # the address. Do not extend this proof to descriptor views.
            return index
    return None


def routing_domain(hw,pointers,sample):
    try:allocation=math.prod(hw.p.values[int(sample.base.split(':',1)[1])].typ.shape)
    except (ValueError,KeyError,AttributeError):return None
    if allocation<=0:return None
    direct = direct_local_index(pointers, sample)
    coordinates = (direct,) if direct is not None else pointers
    if not any(coordinate_axes(value,hw.p) for value in coordinates if value is not None):
        return allocation,1,{'source':'SSA coordinate-uniform atomic address','possible_addresses_per_scope':1}
    if not any(runtime_dependent(value) for value in pointers if value is not None):
        # An unknown mask is not permission to replace known nonuniform bank
        # geometry with a random address distribution. Retain the normal path.
        return None
    value=pointers[1]
    if value is None:
        producer=pointers[0].producer
        if producer and producer.opcode=='tle.local_pointers':value=producer.operands[1]
        elif producer and producer.opcode=='tt.addptr' and not coordinate_axes(producer.operands[0],hw.p):value=producer.operands[1]
    seen=set()
    while value is not None and value.uid not in seen:
        seen.add(value.uid);producer=value.producer
        if producer is None:break
        if producer.opcode in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout','arith.extsi','arith.extui','arith.trunci'):
            value=producer.operands[0];continue
        if producer.opcode in ('arith.andi','arith.remui') and len(producer.operands)==2:
            choices=producer.operands if producer.opcode=='arith.andi' else producer.operands[1:]
            for constant in choices:
                if coordinate_axes(constant,hw.p):continue
                exact=hw.symbolic.compile_facts.get(constant,(0,)*len(constant.typ.shape)).exact
                if type(exact) is not int:continue
                if producer.opcode=='arith.remui' and exact>0:
                    domain=min(allocation,exact)
                    return allocation,domain,{'source':'compile-visible unsigned remainder modulus','modulus':exact}
                if producer.opcode=='arith.andi' and exact>=0:
                    logical=min(allocation,1<<exact.bit_count())
                    banks=1<<(exact&31).bit_count()
                    domain=min(logical,banks) if exact&(exact+1) else logical
                    return allocation,max(1,domain),{'source':'compile-visible integer bitmask','mask':exact,
                        'possible_index_count':logical,'distinct_bank_support':banks,
                        'noncontiguous_banks_use_conservative_calibrated_support':bool(exact&(exact+1))}
        break
    return allocation,allocation,{'source':'finalized shared-allocation envelope; runtime index distribution unavailable'}


def estimate_cohort(hw,op,typ,pointers,mask,primitive,requests):
    if not requests or not runtime_routing(hw,op,typ,pointers,mask):return None
    if hasattr(hw.eval,'program'):
        from .abstract_addresses import evaluate as structural_value
        pointer=structural_value(hw.eval,pointers[0],(0,)*len(typ.shape))
    else:
        pointer=hw.eval.evaluate(pointers[0],(0,)*len(typ.shape))
    if not isinstance(pointer,Pointer) or pointer.address_space!=3 or not pointer.base.startswith('shared:'):return None
    domain_info=routing_domain(hw,pointers,pointer)
    if domain_info is None:return None
    allocation,domain,domain_proof=domain_info
    groups=Counter((issued,tuple(counts)) for issued,counts in requests)
    total=0.;completion=0.;issue_span=0.;price=None;anchors=[]
    buckets=(1,2,4,8,16,32,64)
    anchor=getattr(hw.cal,'atomic_routing_anchor',hw.cal.atomic_burst_contract)
    for (issued,counts),count in groups.items():
        active=max(counts,default=0.)
        if active<=0:continue
        support=min(64,max(1,domain))
        unique_conditions=[n for n in buckets if n<=support]
        remaining_requests=count
        while remaining_requests:
            batch=max(n for n in (1,2,4,8,16) if n<=remaining_requests)
            remaining_waves=issued
            while remaining_waves:
                waves=max(n for n in (1,2,4,8) if n<=remaining_waves)
                conditions=[anchor(primitive,batch,waves,n,scene='shared_wave_addresses') for n in unique_conditions]
                if any(value is None for value in conditions):return None
                service=max(value.service_work for value in conditions)
                endpoint=max(value.completion for value in conditions)
                issue=max(value.proof.get('measured_last_issue_delta_ticks', 0.) for value in conditions)
                total+=service;completion+=max(endpoint,service);price=conditions[0].price
                issue_span+=issue
                anchors.append({'known_requests_per_wave':batch,'encoded_owner_waves':waves,
                    'active_lane_support_upper':active,'unique_address_support':[1,support],
                    'measured_unique_conditions':unique_conditions,'service_work':service,
                    'completion_bound':max(endpoint,service),'issue_bound':issue,
                    'anchor_source':conditions[0].proof.get('source',price.source)})
                remaining_waves-=waves
            remaining_requests-=batch
    if price is None:return None
    proof={'kind':'runtime-data LDS atomic service bound','allocation_elements':allocation,
        'routing_domain_elements':domain,'routing_domain_evidence':domain_proof,
        'routing_distribution_assumed':False,'known_work_counts_preserved':True,
        'tensor_contents_observed':False,'anchors':anchors,
        'measured_last_issue_delta_ticks':issue_span,
        'contract':'Envelope of measured feasible contention conditions; larger cohorts are serialized measured cohorts, with every completion tail retained.'}
    return AtomicCohort(price,completion,total,proof)


def summarized_atomic(hw,op,typ,pointers,mask,sample,registers,coordinate,in_bounds,canonical_owner):
    """Count known owner/mask work without expanding unknown payload addresses."""
    if not isinstance(sample,Pointer) or sample.address_space!=3 or not runtime_routing(hw,op,typ,pointers,mask):return None
    if routing_domain(hw,pointers,sample) is None:return None
    from .ttgir_hardware import Plan
    from .predicate_estimates import estimates
    predicates=estimates(hw);requests=[]
    for register in range(registers):
        counts=[]
        for wave in range(hw.p.warps):
            active=0.
            for lane in range(64):
                if not in_bounds(register,lane,wave) or not canonical_owner(register,lane,wave):continue
                probability=predicates.activity(mask,coordinate(register,lane,wave))
                if probability is None:return None
                active+=probability
            counts.append(active)
        issued=sum(value>0 for value in counts)
        if issued:requests.append((issued,tuple(counts)))
    out=Plan(memory_base=sample.base,reads=True,writes=True)
    if not requests:return out
    primitive='ds_add_rtn_u32' if op.results and any(hw.uses[value.uid] for value in op.results) else 'ds_add_u32'
    cohort=estimate_cohort(hw,op,typ,pointers,mask,primitive,requests)
    if cohort is None:return None
    out.latency=cohort.completion;out.demand[cohort.price.resource]=cohort.service_work
    out.lookups.append({'primitive':primitive,'kind':'lds_atomic','inferred_instructions_per_wave':len(requests),
        'issued_waves':max(issued for issued,_ in requests),'price':cohort.price.as_dict(),
        'inference':'Runtime-unknown routing, exact encoded owners and feasible predicate support',
        'atomic_burst_contract':cohort.proof})
    out.geometry.append({'runtime_atomic_summary':{'register_requests':len(requests),'layout':typ.layout,
        'shape':typ.shape,'possible_active_lanes_by_request':[list(counts) for _,counts in requests]},
        'analysis_approximation':cohort.proof})
    out.reason=cohort.proof['contract']
    bind_nonreturn_enqueue(hw, out, primitive, requests)
    same_word = (direct_local_index(pointers, sample) is not None and
                 cohort.proof['routing_domain_evidence']['source'] == 'SSA coordinate-uniform atomic address')
    out.atomic_wave_release = atomic_wave_proof(hw, op, primitive, cohort, requests, same_word)
    return out


def bind_nonreturn_enqueue(hw, plan, primitive, requests):
    """Attach the SIMD-side issue work to an already priced CU-bank cohort.

    Partial runtime masks still reserve one full enqueue per possible
    issuing wave. No return token or partial LGKM wait is invented. The
    cohort's measured last-issue span (which may include bank backpressure)
    remains a clock endpoint, not another reservation on the issue port.
    """
    if primitive!='ds_add_u32' or hw.p.target!='hip:gfx936' or hw.p.wave_size!=64:
        return
    ticks=getattr(hw.cal,'nonreturn_atomic_enqueue_ticks',0.)
    if not ticks or not requests:return
    waves=hw.p.warps
    claims=Counter()
    for issued,counts in requests:
        if (len(counts)!=waves or any(not 0<=lanes<=64 for lanes in counts)
                or issued!=sum(lanes>0 for lanes in counts)):
            return
        claims.update(wave for wave,lanes in enumerate(counts) if lanes>0)
    if not claims:return
    plan.demand['LGKM']=sum(claims.values())*ticks
    plan.wave_coverage.add('LGKM')
    plan.wave_demand.update({('LGKM',wave):count*ticks for wave,count in claims.items()})
    plan.geometry.append({'atomic_enqueue':{'isolated_ticks_per_wave_request':ticks,
                                             'wave_request_counts':tuple(sorted(claims.items()))}})


def atomic_wave_proof(hw, op, primitive, cohort, requests, same_word):
    """Bind both finite static and runtime-mask cohorts to the same clock rule."""
    if (hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64
            or op.attrs.get('atomic_order') != 'relaxed' or op.attrs.get('atomic_scope') != 'cta'):
        return None
    if same_word and primitive=='ds_add_rtn_u32':
        return same_word_release(hw.cal, cohort, requests, hw.p.warps)
    if primitive=='ds_add_u32':
        return no_return_release(hw.cal, cohort, requests, hw.p.warps)
    return None
