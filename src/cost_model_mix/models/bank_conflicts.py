"""Bank-geometry memoization and distribution-free affine residue bounds.

Static geometries keep exact bank addresses. Unavailable symbols keep their
shared affine coefficients and use a feasibility bound, never random sampling.
Shared symbols, read broadcasts and relative addresses remain in the key; SSA
names and uniform 128-byte translations do not change the physical bank scene.
"""
from collections import OrderedDict,defaultdict
from functools import lru_cache,wraps
import json
import math
import re


def phase_rows(calibration,opcode):
    table='global_cache_lds/current/lds_phase_model.csv'
    rows=calibration.rows(table,instruction=opcode)
    if rows:return rows,None
    narrow={'ds_read_u8':'ds_read_b32','ds_read_u16':'ds_read_b32',
            'ds_write_b8':'ds_write_b32','ds_write_b16':'ds_write_b32','ds_write_b16_d16_hi':'ds_write_b32'}
    family=narrow.get(opcode)
    return (calibration.rows(table,instruction=family),family) if family else ([],None)


def serialized_bank_price(method):
    """Cover unmeasured degrees by serial measured bank cohorts, not a fit."""
    @wraps(method)
    def price(calibration,opcode,width,conflict=1):
        from dataclasses import replace
        available=set()
        for table in ('global_cache_lds/current/lds_core_performance.csv','global_cache_lds/current/lds_extended_performance.csv'):
            for row in calibration.tables.get(table,[]):
                if row.get('instruction')==opcode or int(row.get('width_bytes',0))==width:
                    available.add(int(row['bank_conflict']))
        native=getattr(calibration,'native_lds',{}).get(opcode,{})
        available.update(int(key) for key in native.get('bank_profiles',{}))
        if native.get('bank_conflict') is not None:available.add(int(native['bank_conflict']))
        if not available:return method(calibration,opcode,width,conflict)
        anchor=next((value for value in sorted(available) if value>=conflict),max(available))
        cohorts=max(1,math.ceil(conflict/anchor))
        result=method(calibration,opcode,width,anchor)
        if cohorts==1:return result
        return replace(result,latency=result.latency*cohorts,interval=result.interval*cohorts,
            service_interval=result.service_interval*cohorts if result.service_interval is not None else None,
            issue_batch_cycles=tuple((n,value*cohorts) for n,value in result.issue_batch_cycles),
            evidence='serialized_measured_bank_cohort_bound',
            source=result.source+':serialized_bank_cohorts='+str(cohorts),
            notes=result.notes+' Bank degree '+str(conflict)+' covered by '+str(cohorts)+' serial measured cohorts; no extrapolated efficiency.')
    return price


def _exact_key(opcode,geometry):
    lanes=geometry.get('lds_lane_offsets',[])
    if not lanes:return None
    constants=[row['constant'] for row in lanes if row.get('active') and not row.get('unknown') and row.get('constant') is not None]
    origin=(min(constants,default=0)//128)*128
    return opcode,tuple(((row['constant']-origin if row.get('constant') is not None else None)
                         if row.get('active') and not row.get('unknown') else 0,
                         bool(row.get('active')),bool(row.get('unknown')),
                         row.get('symbol_group',''),tuple(tuple(v) for v in row.get('bank_terms',[]))) for row in lanes)


def _canonical_phase(members,read):
    if not members:return ()
    origin=(min(row['constant'] for row in members)//128)*128
    uses=defaultdict(list)
    for index,row in enumerate(members):
        for symbol,coefficient in row.get('bank_terms',[]):
            coefficient%=128
            if coefficient:uses[symbol].append((index,coefficient))
    # Order by incidence/coefficient vectors, not by randomly hashed SSA names.
    ordered=sorted(uses,key=lambda symbol:tuple(uses[symbol]))
    identities={symbol:index for index,symbol in enumerate(ordered)}
    groups={};out=[]
    for row in members:
        group=row.get('symbol_group','') if read else ''
        group_id=groups.setdefault(group,len(groups))
        terms=tuple(sorted((identities[symbol],coefficient%128) for symbol,coefficient in row.get('bank_terms',[]) if coefficient%128))
        out.append((row['constant']-origin,group_id,terms))
    return tuple(out)


@lru_cache(maxsize=1024)
def _phase_degree(read,words,pattern,write_broadcast=False):
    # Equal affine coefficient vectors share one bank rotation. Distinct
    # rotations can align in the worst case; summing their maxima is an
    # analytical upper bound, without assigning random residues.
    groups=defaultdict(list)
    for constant,identity,terms in pattern:
        groups[terms].append((constant,identity))
    total=0
    for terms,members in groups.items():
        residues=range(4) if any(coefficient%4 for _,coefficient in terms) else (0,)
        degree=0
        for residue in residues:
            banks=defaultdict(set) if read or write_broadcast else defaultdict(int)
            for constant,identity in members:
                for word in range(words):
                    address=(constant+residue)//4+word
                    if read:banks[address%32].add((identity,address))
                    elif write_broadcast:banks[address%32].add((identity,constant+word*4))
                    else:banks[address%32]+=1
            degree=max(degree,max(([len(value) for value in banks.values()] if read or write_broadcast else list(banks.values())) or [1]))
        total+=degree
    return max(total,1)


def phase_bound(calibration,opcode,geometry,*,write_broadcast=False):
    dual=re.fullmatch(r'ds_(read|write)2(?:st64)?_b(32|64)',opcode)
    segments=geometry.get('lds_segments',[]) if geometry else []
    if dual and len(segments)==2 and all(row.get('width')==int(dual[2])//8 for row in segments):
        component='ds_'+dual[1]+'_b'+dual[2]
        bounds=[phase_bound(calibration,component,row,write_broadcast=write_broadcast) for row in segments]
        return dict(factor=max(row['factor'] for row in bounds),
                    predicted_phase_degree=max(row['predicted_phase_degree'] for row in bounds),
                    unresolved_requests=sum(row.get('unresolved_requests',0) for row in bounds),
                    evidence='dual_address_word_phase_envelope',source='global_cache_lds/current/lds_phase_model.csv',
                    component_opcode=component,component_bounds=bounds,distribution_assumed=False,
                    notes='Two fixed-offset streams; maximum component bank degree, with actual dual-opcode issue/completion prices. Not a directly measured dual phase map.')
    rows,family=phase_rows(calibration,opcode)
    lanes=geometry.get('lds_lane_offsets',[]) if geometry else []
    if not rows or not lanes:
        return dict(factor=64,predicted_phase_degree=64,evidence='unavailable_bank_geometry_bound',
            source='Wave64 maximum conflicting requests',distribution_assumed=False,
            notes='No conflict-free guess; serialize measured cohorts for unavailable bank geometry.')
    phases=json.loads(rows[0]['phase_groups']);width=int(rows[0]['width_bytes'])
    degrees=[];per_wave=[];unresolved=0;symbolic=0;read='read' in opcode
    for start in range(0,len(lanes),64):
        block=lanes[start:start+64]
        slots=[]
        for phase in phases:
            members=[block[index] for index in phase if index<len(block) and block[index].get('active') and not block[index].get('unknown')]
            missing=sum(index<len(block) and block[index].get('active') and block[index].get('unknown',False) for index in phase)
            unresolved+=missing
            pattern=_canonical_phase(members,read or write_broadcast)
            symbolic+=int(any(terms for _,_,terms in pattern))
            slots.append((_phase_degree(read, math.ceil(width/4), pattern, write_broadcast) if members else 0)
                         + missing * math.ceil(width/4))
        per_wave.append(tuple(slots))
        degrees.extend(slots)
    degree=max(1, max(degrees, default=0))
    factor=next((value for value in (1,2,4,8,16,32,64,128) if value>=degree),degree)
    return dict(factor=factor,predicted_phase_degree=degree,unresolved_requests=unresolved,
        symbolic_phases=symbolic,phase_degrees_per_wave=tuple(per_wave),source='global_cache_lds/current/lds_phase_model.csv',
        bank_count=32,bank_width=4,distribution_assumed=False,
        evidence='word_bank_family_bound' if family else 'affine_bank_residue_bound' if symbolic else 'static_phase_geometry',
        phase_model_source_opcode=family or opcode,narrow_phase_directly_measured=False if family else None,
        shared_symbol_correlation_retained=True,tensor_contents_observed=False,
        notes='Exact static phase or affine shared-rotation upper bound; no random draws or uniform residue prior.')


def memoized_phase_conflict(method):
    @wraps(method)
    def evaluate(calibration,opcode,geometry):
        if not geometry:return method(calibration,opcode,geometry)
        key=_exact_key(opcode,geometry)
        if key is None:return method(calibration,opcode,geometry)
        runtime=bool(geometry.get('runtime_data_address_unknown'))
        key=runtime,key
        cache=getattr(calibration,'_bank_geometry_memo',None)
        if cache is None:cache=OrderedDict();calibration._bank_geometry_memo=cache
        if key in cache:
            cache.move_to_end(key);return dict(cache[key])
        result=method(calibration,opcode,geometry)
        cache[key]=dict(result)
        while len(cache)>128:cache.popitem(last=False)
        return result
    return evaluate
