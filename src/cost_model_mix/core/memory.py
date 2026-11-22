"""Small affine memory regions shared by source and emitted-instruction facts."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
import math
import re


CACHE_LINE_BYTES = 64


@dataclass(frozen=True)
class Region:
    storage: str
    spans: tuple = ()  # (shared affine coefficients, inclusive start, exclusive end)
    complete: bool = False

    def overlaps(self, other):
        if self.storage.split(':',1)[0] != other.storage.split(':',1)[0]:return False
        if self.storage != other.storage:
            return self.storage.endswith(':?') or other.storage.endswith(':?')
        if not self.complete or not other.complete:
            return True
        return any(a != b or not (hi <= start or end <= lo)
                   for a, lo, hi in self.spans for b, start, end in other.spans)

    @property
    def requested_bytes(self):
        return sum(hi-lo for _,lo,hi in self.spans) if self.complete else None


def from_geometry(base, geometry, instance, *, shared=False, element_bytes=1):
    if base.startswith('shared:'):
        storage=base;offset=0
    else:
        bindings=instance.get('provenance',{}).get('compiler_buffer_bindings',{})
        binding=bindings.get(base.lstrip('%'),{})
        storage=('shared:' if shared else 'global:')+str(binding.get('storage',base or '?'))
        offset=binding.get('offset',0)*element_bytes
    rows=geometry if isinstance(geometry,list) else [geometry] if geometry else []
    local_spans = [row['lds_region_span'] for row in rows if 'lds_region_span' in row]
    if local_spans and storage.startswith('shared:'):
        return Region(storage, tuple(local_spans), True)
    rows=[row for row in rows if 'waves' in row]
    complete=bool(rows) and all(row.get('address_ranges_complete',False) for row in rows)
    spans=set()
    for row in rows:
        for span in row.get('address_ranges',[]):
            spans.add((tuple(tuple(term) for term in span['terms']),span['lower']+offset,span['upper']+offset))
    return Region(storage,tuple(sorted(spans)),complete)


def may_alias(left, right):
    if isinstance(left,Region) and isinstance(right,Region):
        return left.overlaps(right)
    return left == right


def cache_line_coverage(spans, alignment, line_bytes=CACHE_LINE_BYTES):
    """Canonical intervals touching identical lines at every ABI base phase.

    An aligned 16B segment cannot straddle a 64B line, but a larger range
    might, unless alignment proves more. Both the formal base and every
    affine coefficient constrain the grain used for this proof.
    """
    intervals = []
    for terms, group in groupby(sorted(spans), key=lambda row: row[0]):
        grain = math.gcd(line_bytes, max(1, int(alignment)), *(abs(n) for _, n in terms))
        for _, start, stop in group:
            lo, hi = start // grain * grain, -(-stop // grain) * grain
            if intervals and intervals[-1][0] == terms and lo <= intervals[-1][2]:
                previous = intervals[-1]
                intervals[-1] = terms, previous[1], max(previous[2], hi)
            else:
                intervals.append((terms, lo, hi))
    return tuple(intervals)


def cache_covers(request, completed, line_bytes=CACHE_LINE_BYTES):
    """Prove complete spatial reuse using aligned sub-blocks of cache lines.

    Each predecessor is (Region, storage alignment). A gcd with the common
    affine translations prevents assuming an unavailable line-base phase.
    Distinct epochs/masks and completion are the caller's responsibility.
    """
    if not request.complete or not request.spans or request.storage.endswith(':?'):return False
    available={}
    for region,alignment in completed:
        if not region.complete or region.storage!=request.storage:continue
        for terms,lo,hi in cache_line_coverage(region.spans, alignment, line_bytes):
            available.setdefault(terms,[]).append((lo,hi))
    merged={}
    for terms,spans in available.items():
        rows=[]
        for lo,hi in sorted(spans):
            if rows and lo<=rows[-1][1]:rows[-1]=(rows[-1][0],max(rows[-1][1],hi))
            else:rows.append((lo,hi))
        merged[terms]=rows
    return all(any(start<=lo and hi<=end for start,end in merged.get(terms,()))
               for terms,lo,hi in request.spans)


def cache_may_share_line(left,right,line_bytes=CACHE_LINE_BYTES):
    """Conservative cache invalidation, distinct from byte-range hazards."""
    if not isinstance(left,Region) or not isinstance(right,Region):return may_alias(left,right)
    expanded=Region(left.storage,tuple((terms,lo-line_bytes+1,hi+line_bytes-1) for terms,lo,hi in left.spans),left.complete)
    return expanded.overlaps(right)


@lru_cache(maxsize=4)
def _private_lane_layout(wave_size):
    from ..models.ttgir.linear_layout import LinearLayout
    return LinearLayout((4*wave_size,),((),tuple((4 << bit,) for bit in range(wave_size.bit_length()-1)),(),()))


def private_geometry(instruction,waves,wave_size=64):
    """AMDGPU private-memory ABI, for proved uniform spill/reload offsets.

    Backing offset = (private_byte // 4) * wave_size * 4 + lane * 4
                     + private_byte % 4.
    Source: LLVM AMDGPUUsage, Private Address Space. The same HCU buffer
    scratch descriptor/off addressing appears in the frozen native artifacts.
    Only DWORD alignment is assumed for an unavailable wave scratch base.
    https://llvm.org/docs/AMDGPUUsage.html#address-spaces
    """
    if not instruction.kind.startswith('scratch') or not re.search(r',\s*off\s*,',instruction.operands):return None
    match=re.search(r'\boffset:(\d+)',instruction.operands)
    if match is None or wave_size<1 or wave_size & (wave_size-1):return None
    from ..models.memory_geometry import _line_bound
    offset=int(match.group(1));layout=_private_lane_layout(wave_size)
    starts=[];groups=[];remaining=instruction.width;position=offset
    while remaining:
        width=min(4-position%4,remaining)
        addresses=[(position//4)*wave_size*4+layout.apply(0,lane,0)[0]+position%4 for lane in range(wave_size)]
        groups.append((addresses,width));remaining-=width;position+=width
    # All words share the same unknown base phase. Sum their word spans only
    # after taking that common phase, preserving adjacent-word coalescing.
    possible=[]
    for phase in range(0,64,4):
        lines=set();halves=[set(),set()]
        for addresses,width in groups:
            for lane,address in enumerate(addresses):
                touched=range((address+phase)//64,(address+phase+width-1)//64+1)
                lines.update(touched);halves[min(lane//32,1)].update(touched)
        possible.append((len(lines),sum(map(len,halves))))
    row={'active_lanes':wave_size,'lines':max(value[0] for value in possible),
         'phase32_lines':max(value[1] for value in possible),'groups':1,'unknown_lanes':0}
    return {'kind':instruction.kind,'width':instruction.width,'base':'__private_frame__',
            'waves':[dict(row) for _ in range(waves)],'issued_waves':waves,'unknown_control':False,
            'private_offset':offset,'source':'AMDGPU private DWORD interleaving; HCU uniform off-mode spill/reload',
            'base_alignment_assumed':4}
