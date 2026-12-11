"""Shared exact wave/phase geometry; IR-specific symbolic values stay outside."""
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import math


def _line_bound(terms,offsets,width,line_size):
    """Enumerate the finite byte residues allowed by affine coefficients."""
    granule=line_size
    for _,coefficient in terms:
        coefficient=Fraction(coefficient)
        granule=math.gcd(granule,abs(coefficient.numerator) if coefficient.denominator==1 else 1)
    if not offsets or width <= 0:return 0
    origin=math.floor(min(offsets)/line_size)*line_size
    return _relative_line_bound(granule,tuple(sorted(offset-origin for offset in offsets)),width,line_size)


@lru_cache(maxsize=8192)
def _relative_line_bound(granule,offsets,width,line_size):
    """Exact residue maximum, canonicalized under aligned translations.

    Symbol names cannot change a line count. Interval unions avoid enumerating
    individual lines, and reuse the same LinearLayout wave/phase geometry.
    """
    if len(offsets)==1:
        residue=offsets[0]%granule
        return math.floor((line_size-granule+residue+width-1)/line_size)+1
    intervals=[]
    for offset in offsets:
        end=offset+width-1
        if intervals and offset<=intervals[-1][1]+1:
            intervals[-1]=(intervals[-1][0],max(end,intervals[-1][1]))
        else:intervals.append((offset,end))
    phases = range(0, line_size, granule)
    if granule < line_size and all(type(v) is int and abs(v) + line_size < 1 << 52
                                   for interval in intervals for v in interval):
        # The projected interval union can change only when an endpoint
        # crosses a line boundary. Consider the first allowed residue at
        # each such boundary, not every byte phase in between. Keep the
        # old arithmetic for large or non-integral offsets.
        critical = {0}
        for interval in intervals:
            for endpoint in interval:
                crossing = line_size - endpoint % line_size
                phase = -(-crossing // granule) * granule
                if phase < line_size:
                    critical.add(phase)
        phases = sorted(critical)
    maximum=0
    for phase in phases:
        count=0;previous=None
        for start,end in intervals:
            lo=math.floor((start+phase)/line_size);hi=math.floor((end+phase)/line_size)
            count+=max(0,hi-max(lo,previous+1 if previous is not None else lo)+1)
            previous=hi if previous is None else max(previous,hi)
        maximum=max(maximum,count)
    return maximum


def address_ranges(offsets,active,width,normalize):
    """Byte intervals with shared affine symbols, independent of allocation size."""
    groups=defaultdict(list);unknown=False
    for value,on in zip(offsets,active):
        if not on:continue
        if value is None:unknown=True;continue
        value=normalize(value)
        groups[value.terms].append((value.const,value.const+width))
    rows=[]
    for terms,spans in sorted(groups.items()):
        merged=[]
        for lo,hi in sorted(spans):
            if merged and lo<=merged[-1][1]:merged[-1]=(merged[-1][0],max(merged[-1][1],hi))
            else:merged.append((lo,hi))
        rows.extend({'terms':terms,'lower':lo,'upper':hi} for lo,hi in merged)
    return rows,not unknown


@lru_cache(maxsize=512)
def _affine_wave_lines(relative_bytes, enabled, residue, width, granule):
    halves = tuple({offset + residue for offset, on in zip(relative_bytes[i:i + 32], enabled[i:i + 32]) if on}
                   for i in (0, 32))
    def lines(offsets):
        return _relative_line_bound(granule, tuple(sorted(offsets)), width, 64) if offsets else 0
    return lines(halves[0] | halves[1]), sum(lines(half) for half in halves)


def affine_wave_geometry(relative_bytes, active, origin, width, granule, symbolic):
    """Line geometry for a Wave64 whose lanes share one affine byte origin."""
    count = sum(active)
    lines, phases = _affine_wave_lines(relative_bytes, tuple(active), origin % 64, width, granule)
    return {'active_lanes': count, 'lines': lines, 'phase32_lines': phases,
            'groups': int(count > 0), 'unknown_lanes': 0,
            'offset_min': origin + min(relative_bytes), 'symbolic_phase_bound': bool(count and symbolic)}


def wave_geometry(offsets, active_lanes, width, wave_size, line_size, normalize):
    waves = []
    for start in range(0, len(offsets), wave_size):
        groups = defaultdict(set)
        phases = [defaultdict(set) for _ in range(0, wave_size, 32)]
        missing = [0] * len(phases)
        active = unknown = 0
        minimum = None
        block = offsets[start:start + wave_size]
        enabled = active_lanes[start:start + wave_size]
        for lane, off in enumerate(block):
            value = normalize(off) if off is not None else None
            if value is not None:
                minimum = value.const if minimum is None else min(minimum, value.const)
            if lane >= len(enabled) or not enabled[lane]: continue
            active += 1
            half = lane // 32
            if value is None:
                unknown += 1
                missing[half] += 1
                continue
            groups[value.terms].add(value.const)
            phases[half][value.terms].add(value.const)
        lines = sum(_line_bound(terms,rows,width,line_size) for terms,rows in groups.items()) + unknown
        phase_lines = sum(sum(_line_bound(terms,rows,width,line_size) for terms,rows in phase.items()) + count
                          for phase, count in zip(phases, missing))
        if wave_size % 32:
            # Preserve the established custom-wave API's 32-lane phase slices.
            # HCU wave64 uses the single pass above.
            phase_lines = 0
            for half in range(0, wave_size, 32):
                phase = defaultdict(set)
                count = 0
                for off, on in zip(offsets[start + half:start + half + 32],
                                   active_lanes[start + half:start + half + 32]):
                    if not on: continue
                    if off is None:
                        count += 1
                        continue
                    value = normalize(off)
                    phase[value.terms].add(value.const)
                phase_lines += sum(_line_bound(terms,rows,width,line_size) for terms,rows in phase.items()) + count
        waves.append({'active_lanes': active, 'lines': lines, 'phase32_lines': phase_lines,
                      'groups': len(groups), 'unknown_lanes': unknown,
                      'offset_min': minimum if minimum is not None else 0,
                      'symbolic_phase_bound':any(bool(terms) for terms in groups)})
    return waves
def packet_domain_classes(entries):
    """Compress identical memory scenes, retaining finite class cardinality."""
    fields = ('active_lanes', 'lines', 'phase32_lines', 'unknown_lanes', 'unknown_control_lanes')
    totals = defaultdict(float)
    for row, weight, _ in entries:
        classes = row.get('packet_domains')
        if classes is None:
            waves = row.get('waves', ())
            issued = row.get('issued_waves', sum(w['active_lanes'] > 0 for w in waves))
            classes = [(1., waves, issued, bool(row.get('unknown_control')))]
        for fraction, waves, issued, unknown in classes:
            signature = tuple(tuple(wave.get(key, 0) for key in fields) for wave in waves)
            totals[(signature, issued, unknown)] += weight * fraction
    return [(weight, [dict(zip(fields, wave)) for wave in waves], issued, unknown)
            for (waves, issued, unknown), weight in sorted(totals.items()) if weight]


def merge_domain_geometry(samples):
    """Join source-identical accesses with exact launch-class weights.

    An access absent from a proved class contributes zero work. Static compiler
    identities, not the length/order of the executed access list, bind sites.
    """
    from collections import defaultdict
    index={};order=[]
    for rows,weight,point in samples:
        occurrences=defaultdict(int)
        for row in rows:
            identity=(row.get('kind'),row.get('width'),repr(row.get('static_access_id',row.get('llvm_debug_location'))))
            slot=occurrences[identity];occurrences[identity]+=1;key=identity,slot
            if key not in index:index[key]=[];order.append(key)
            index[key].append((row,weight,point))
    result=[]
    for key in order:
        entries=index[key];first=entries[0][0];row=dict(first)
        # Partially-merged known-lane geometry would mix domains; keep the
        # conditional point only when every source domain provides it.
        if not all(value.get('known_waves') for value,_,_ in entries):row.pop('known_waves',None)
        annotations={}
        for value,_,_ in entries:
            for field in ('analysis_approximation','runtime_mask_bound'):
                if value.get(field):annotations[repr(value[field])]=value[field]
            for item in value.get('domain_analysis_approximations',()):annotations[repr(item)]=item
        if annotations:row['domain_analysis_approximations']=list(annotations.values())
        count=max((len(value.get('waves',())) for value,_,_ in entries),default=0)
        waves=[]
        for wave in range(count):
            out=dict(first.get('waves',[{}]*count)[wave]) if wave<len(first.get('waves',())) else {}
            out['symbolic_phase_bound']=any(value['waves'][wave].get('symbolic_phase_bound',False)
                for value,_,_ in entries if wave<len(value.get('waves',())))
            fields=('active_lanes','lines','phase32_lines','groups','unknown_lanes','unknown_control_lanes','known_active_lanes')
            for field in fields:
                if any(field in value.get('waves',[{}]*count)[wave] for value,_,_ in entries if wave<len(value.get('waves',()))):
                    out[field]=sum(value['waves'][wave].get(field,0.)*weight for value,weight,_ in entries if wave<len(value.get('waves',())))
            waves.append(out)
        row['waves']=waves
        if row.get('kind') in ('vmem_load', 'vmem_store'):
            row['packet_domains'] = packet_domain_classes(entries)
        row['address_ranges_complete']=all(value.get('address_ranges_complete',False) for value,_,_ in entries)
        spans={}
        for value,_,_ in entries:
            for span in value.get('address_ranges',[]):
                marker=(tuple(tuple(term) for term in span['terms']),span['lower'],span['upper'])
                spans[marker]=span
        row['address_ranges']=list(spans.values())
        if row.get('known_waves'):
            merged_known=[]
            for wave in range(len(row.get('known_waves',()))):
                known=dict(first.get('known_waves')[wave]) if wave<len(first.get('known_waves',())) else {}
                for field in ('active_lanes','lines','phase32_lines','groups','unknown_lanes'):
                    if any(wave<len(value.get('known_waves',())) and field in value['known_waves'][wave] for value,_,_ in entries):
                        known[field]=sum(value['known_waves'][wave].get(field,0.)*weight for value,weight,_ in entries if wave<len(value.get('known_waves',())))
                merged_known.append(known)
            row['known_waves']=merged_known
        row['issued_waves']=sum(value.get('issued_waves',sum(w.get('active_lanes',0)>0 for w in value.get('waves',())))*weight for value,weight,_ in entries)
        row['unknown_control']=any(value.get('unknown_control') for value,_,_ in entries)
        if len({value.get('base') for value,_,_ in entries})>1:row['base']=''
        row['program_domain_samples']=[dict(pid=point,weight=weight) for _,weight,point in entries]
        result.append(row)
    return result

