"""Small affine memory regions shared by source and emitted-instruction facts."""
from dataclasses import dataclass
from bisect import bisect_right
from functools import cached_property, lru_cache
from heapq import merge
from itertools import groupby
import math
import re


CACHE_LINE_BYTES = 64
_ABI_DTYPE_BITS = re.compile(r'^(?:[iuf]|fp|bf|int|uint|float|bfloat)(8|16|32|64|128)$')


@dataclass(frozen=True)
class Region:
    storage: str
    spans: tuple = ()  # (shared affine coefficients, inclusive start, exclusive end)
    complete: bool = False

    @cached_property
    def space(self):
        return self.storage.split(':', 1)[0]

    @cached_property
    def _hash(self):
        return hash((self.storage, self.spans, self.complete))

    def __hash__(self):
        return self._hash

    def __getstate__(self):
        # A Python hash is process-local; never pickle a cached hash value.
        return {'storage': self.storage, 'spans': self.spans, 'complete': self.complete}

    @cached_property
    def interval_index(self):
        terms = self.spans[0][0] if self.spans else ()
        uniform = all(row[0] == terms for row in self.spans)
        return terms, uniform, tuple(sorted((lo, hi) for _, lo, hi in self.spans)) if uniform else ()

    def overlaps(self, other):
        if self.space != other.space:return False
        if self.storage != other.storage:
            return self.storage.endswith(':?') or other.storage.endswith(':?')
        if not self.complete or not other.complete:
            return True
        if not self.spans or not other.spans:
            return False
        a, uniform_a, left = self.interval_index
        b, uniform_b, right = other.interval_index
        if not uniform_a or not uniform_b or a != b:
            # The old rule permits overlap for ANY different affine terms.
            return True
        i = j = 0
        while i < len(left) and j < len(right):
            lo, hi = left[i]
            start, end = right[j]
            if hi <= start:
                i += 1
            elif end <= lo:
                j += 1
            else:
                return True
        return False

    @property
    def requested_bytes(self):
        return sum(hi-lo for _,lo,hi in self.spans) if self.complete else None


def storage_byte_offset(instance, base, element_bytes):
    """A view's storage offset is in the ABI tensor's elements, before casts."""
    name = base.lstrip('%')
    binding = instance.get('provenance', {}).get('compiler_buffer_bindings', {}).get(name, {})
    offset = int(binding.get('offset', 0))
    if not offset:
        return 0
    dtype = str(instance.get('tensor_shapes', {}).get(name, {}).get('dtype', '')).removeprefix('torch.')
    match = _ABI_DTYPE_BITS.fullmatch(dtype)
    if match is not None:
        element_bytes = int(match[1]) // 8
    elif dtype in ('bool', 'i1', 'float4_e2m1fn_x2') or dtype.startswith(('fp8', 'float8')):
        element_bytes = 1
    return offset * element_bytes


def from_geometry(base, geometry, instance, *, shared=False, element_bytes=1):
    if base.startswith('shared:'):
        storage=base;offset=0
    else:
        bindings=instance.get('provenance',{}).get('compiler_buffer_bindings',{})
        binding=bindings.get(base.lstrip('%'),{})
        if instance.get('unbound_pointer_aliases') and not shared and not binding.get('storage'):
            # Offsets relative to different unknown bases cannot prove disjointness.
            return Region('global:?')
        storage=('shared:' if shared else 'global:')+str(binding.get('storage',base or '?'))
        offset=storage_byte_offset(instance, base, element_bytes)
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


class EffectClocks(dict):
    """Index candidate alias effects; clocks and dict insertion order are unchanged."""
    def __init__(self, source=()):
        self.by_space = {}
        self.by_storage = {}
        self.wildcards = {}
        self.next_order = 0
        for key, value in dict(source).items():
            self[key] = value

    def __setitem__(self, key, value):
        if key not in self and isinstance(key, Region):
            order = self.next_order
            self.next_order += 1
            self.by_space.setdefault(key.space, {})[key] = order
            self.by_storage.setdefault(key.storage, {})[key] = order
            if key.storage.endswith(':?'):
                self.wildcards.setdefault(key.space, {})[key] = order
        super().__setitem__(key, value)

    def pop(self, key, *default):
        if key in self and isinstance(key, Region):
            del self.by_space[key.space][key]
            del self.by_storage[key.storage][key]
            if key.storage.endswith(':?'):
                del self.wildcards[key.space][key]
        return super().pop(key, *default)

    def __delitem__(self, key):
        self.pop(key)

    def clear(self):
        super().clear()
        self.by_space.clear()
        self.by_storage.clear()
        self.wildcards.clear()
        self.next_order = 0

    def update(self, *args, **kwargs):
        for key, value in dict(*args, **kwargs).items():
            self[key] = value

    def setdefault(self, key, default=None):
        if key not in self:
            self[key] = default
        return self[key]

    def popitem(self):
        if not self:
            raise KeyError('popitem(): dictionary is empty')
        key = next(reversed(self))
        return key, self.pop(key)

    def __ior__(self, other):
        self.update(other)
        return self

    def matching(self, target, aliases):
        if not isinstance(target, Region):
            if target in self:
                yield self[target]
            return
        if target.storage.endswith(':?'):
            keys = self.by_space.get(target.space, {})
        else:
            same = self.by_storage.get(target.storage, {})
            unknown = self.wildcards.get(target.space, {})
            keys = merge(same, unknown, key=lambda k: (same if k in same else unknown)[k]) if same and unknown else same or unknown
        for key in keys:
            pair = key, target
            hit = aliases.get(pair)
            if hit is None:
                hit = may_alias(key, target)
                if len(aliases) < 8192:
                    aliases[pair] = hit
            if hit:
                yield self[key]


def alias_clocks(effects, target, aliases):
    if isinstance(effects, EffectClocks):
        return effects.matching(target, aliases)
    return (clock for region, clock in effects.items() if may_alias(region, target))


def cache_line_coverage(spans, alignment, line_bytes=CACHE_LINE_BYTES):
    """Canonical intervals touching identical lines at every ABI base phase.

    An aligned 16B segment cannot straddle a 64B line, but a larger range
    might, unless alignment proves more. Both the formal base and every
    affine coefficient constrain the grain used for this proof.
    """
    spans = tuple(spans)
    fn = _cached_line_coverage if len(spans) <= 64 else _line_coverage
    return fn(spans, alignment, line_bytes)


def _line_coverage(spans, alignment, line_bytes):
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


_cached_line_coverage = lru_cache(maxsize=4096)(_line_coverage)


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
    for terms, lo, hi in request.spans:
        spans = merged.get(terms, ())
        index = bisect_right(spans, lo, key=lambda interval: interval[0]) - 1
        if index < 0 or spans[index][1] < hi:
            return False
    return True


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
