"""Bounded bank-geometry memoization and canonical runtime residue priors.

Strict geometries keep the original calculation, including its sampling order.
Only a caller-proved runtime-data address may use the canonical uniform prior.
Shared symbols, read broadcasts and relative addresses remain in the key; SSA
names and uniform 128-byte translations do not change the physical bank scene.
"""
from collections import OrderedDict,defaultdict
from functools import lru_cache,wraps
from statistics import median
import json
import math
import random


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
def _prior_degree(read,words,pattern):
    variables=1+max((index for _,_,terms in pattern for index,_ in terms),default=-1)
    draws=128 if variables else 1
    rng=random.Random(936);degrees=[]
    for _ in range(draws):
        values=[rng.randrange(32) for _ in range(variables)]
        banks=defaultdict(set) if read else defaultdict(int)
        for constant,group,terms in pattern:
            address=constant+sum(values[index]*coefficient for index,coefficient in terms)
            for word in range(words):
                position=address//4+word;bank=position%32
                if read:banks[bank].add((group,position))
                else:banks[bank]+=1
        degrees.append(max(([len(v) for v in banks.values()] if read else list(banks.values())) or [1]))
    return median(degrees)


def runtime_prior(calibration,opcode,geometry):
    rows=calibration.rows('global_cache_lds/current/lds_phase_model.csv',instruction=opcode)
    lanes=geometry.get('lds_lane_offsets',[])
    if not rows or not lanes:return None
    phases=json.loads(rows[0]['phase_groups']);width=int(rows[0]['width_bytes'])
    degrees=[];unresolved=0;symbolic=0;read='read' in opcode
    for start in range(0,len(lanes),64):
        block=lanes[start:start+64]
        for phase in phases:
            members=[block[index] for index in phase if index<len(block) and block[index].get('active') and not block[index].get('unknown')]
            unresolved+=sum(index<len(block) and block[index].get('unknown',False) for index in phase)
            pattern=_canonical_phase(members,read)
            symbolic+=int(any(terms for _,_,terms in pattern))
            degrees.append(_prior_degree(read,math.ceil(width/4),pattern))
    degree=max(degrees or [1]);factor=min((1,2,4,8),key=lambda value:abs(value-degree))
    return {'factor':factor,'predicted_phase_degree':degree,'unresolved_requests':unresolved,'symbolic_phases':symbolic,
        'source':'global_cache_lds/current/lds_phase_model.csv','bank_count':32,'bank_width':4,
        'evidence':'canonical_runtime_bank_residue_prior' if symbolic else 'static_phase_geometry',
        'prior_draws_per_structural_pattern':128 if symbolic else 1,
        'shared_symbol_correlation_retained':True,'tensor_contents_observed':False,
        'notes':'Uniform unresolved runtime residues; cached modular-address/shared-symbol structure, not observed input values. c8 remains the largest calibrated factor.'}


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
        result=runtime_prior(calibration,opcode,geometry) if runtime else None
        if result is None:result=method(calibration,opcode,geometry)
        cache[key]=dict(result)
        while len(cache)>128:cache.popitem(last=False)
        return result
    return evaluate
