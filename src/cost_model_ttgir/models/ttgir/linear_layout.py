"""TTGIR ownership as a GF(2) linear map, without backend artifacts.

Policy reference: FlagTree 7a8d56c3376dcbbe804f414ce220594f974f471e,
third_party/hcu/triton/Dialect/TritonGPU/IR/LinearLayoutConversions.cpp
and third_party/hcu/lib/Analysis/HCUGPUAllocation.cpp.  In particular HCU
MMAC (mmacLayout=1) is NOT the upstream AMD MFMA lane/register mapping.
This module is an independent Python implementation of those ownership rules.
"""
from dataclasses import dataclass
from functools import lru_cache
import ast
import math
import re

from .safety import InputError

AXES = ('register', 'lane', 'warp', 'block')


def ceil_power2(n):
    return 1 << (max(int(n), 1) - 1).bit_length()


def bits(n):
    n = int(n)
    if n < 1 or n & (n - 1):
        raise InputError('Linear layout input extent must be a positive power of two: ' + str(n))
    return n.bit_length() - 1


def balanced(text, start, opening='<', closing='>'):
    """Return a balanced substring; angle brackets in -> are not openers."""
    depth = 0
    quoted = False
    escape = False
    for i in range(start, len(text)):
        c = text[i]
        if quoted:
            if escape:
                escape = False
            elif c == '\\':
                escape = True
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == opening:
            depth += 1
        elif c == closing and not (closing == '>' and i and text[i-1] == '-'):
            depth -= 1
            if depth == 0:
                return text[start:i+1], i+1
    raise InputError('Unbalanced IR delimiters: ' + text[start:start+100])


def split_top(text, separator=','):
    out, start, stack = [], 0, []
    quoted, escape = False, False
    pairs = {'>': '<', ')': '(', ']': '[', '}': '{'}
    for i, c in enumerate(text):
        if quoted:
            if escape: escape = False
            elif c == '\\': escape = True
            elif c == '"': quoted = False
            continue
        if c == '"': quoted = True
        elif c in '<([{': stack.append(c)
        elif c in '>)]}' and not (c == '>' and i and text[i-1] == '-'):
            if stack and stack[-1] == pairs[c]: stack.pop()
        elif c == separator and not stack:
            out.append(text[start:i].strip()); start = i+1
    out.append(text[start:].strip())
    return out


def encoding_fields(raw):
    if '<' not in raw: return {}
    body = raw[raw.index('<')+1:raw.rfind('>')].strip()
    if body.startswith('{') and body.endswith('}'): body = body[1:-1]
    result = {}
    for field in split_top(body):
        if '=' not in field: continue
        key, value = (v.strip() for v in field.split('=', 1))
        try: result[key] = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            if value in ('true', 'false'): result[key] = value == 'true'
            else: result[key] = value
    return result


def _span_solver(columns):
    """Row echelon basis with a witness in the *input* bit space."""
    pivots = {}
    for index, column in enumerate(columns):
        value, witness = column, 1 << index
        while value:
            bit = value.bit_length()-1
            if bit not in pivots:
                pivots[bit] = (value, witness)
                break
            x, w = pivots[bit]; value ^= x; witness ^= w
    return pivots


def _solve(pivots, value):
    witness = 0
    while value:
        bit = value.bit_length()-1
        if bit not in pivots: return None
        x, w = pivots[bit]; value ^= x; witness ^= w
    return witness


@lru_cache(maxsize=256)
def _basis_images(bases):
    """Tabulate one GF(2) input axis, never the Cartesian owner domain.

    Equal bases share this immutable table across candidates. This is exact
    XOR factorization, not a sampled geometry or a cached scheduling result.
    Very large register axes keep the sparse evaluation to bound memory.
    """
    if len(bases) > 12:
        return None
    rank = len(bases[0]) if bases else 0
    rows = [(0,) * rank]
    for basis in bases:
        rows.extend(tuple(a ^ b for a, b in zip(row, basis)) for row in tuple(rows))
    return tuple(rows)


@lru_cache(maxsize=32)
def _ownership_rows(shape, bases):
    """Compile small exact ownership maps once, shared by equal layouts.

    Large tensor/register domains keep the factored sparse implementation.
    This bounded table contains only coordinates, never masks or schedule state.
    """
    from itertools import product
    extents = tuple(1 << len(axis) for axis in bases)
    if math.prod(extents) > 16384:
        return None
    images = tuple(_basis_images(axis) for axis in bases)
    if any(image is None for image in images):
        return None
    zero = (0,) * len(shape)
    rows = []
    for ids in product(*(range(n) for n in extents)):
        vectors = [image[n] if axis else zero for image, axis, n in zip(images, bases, ids)]
        rows.append(tuple(vectors[0][d] ^ vectors[1][d] ^ vectors[2][d] ^ vectors[3][d]
                          for d in range(len(shape))))
    return tuple(rows)


@lru_cache(maxsize=4096)
def _inverse_axes_solver(layout,axes):
    # Fixed hardware IDs change the RHS only; the free-axis matrix is shared
    # by all logical coordinates. Rebuilding elimination for every lane and
    # register component made packet DAG construction needlessly expensive.
    return _span_solver(layout.columns(axes))


@lru_cache(maxsize=256)
def projected_owner_pairs(layout, axes, waves):
    """One (warp, lane) for EVERY distinct projected coordinate.

    This enumerates the exact GF(2) image, rather than sampling thread IDs.
    Register offsets are XOR translations of the same image, so the returned
    representatives work for any fixed register. Replicated owners and axes
    outside a value's proved coordinate dependence need no repeated proof.
    """
    if waves <= 0:
        return ()
    axes = frozenset(axes)
    if waves & (waves - 1):
        # Keep exact semantics for custom, non-power-of-two wave fixtures.
        seen = set(); owners = []
        for warp in range(waves):
            for lane in range(64):
                coordinate = layout.apply(lane=lane, warp=warp)
                key = tuple(coordinate[d] for d in sorted(axes))
                if key not in seen:
                    seen.add(key); owners.append((warp, lane))
        return tuple(owners)
    columns = []
    zero = (0,) * len(layout.shape)
    for bases, width in ((layout.bases[1], 6), (layout.bases[2], waves.bit_length() - 1)):
        for bit in range(width):
            vector = bases[bit] if bit < len(bases) else zero
            columns.append(layout.flatten(tuple(x if d in axes else 0 for d, x in enumerate(vector))))
    witnesses = [0]
    for _, witness in _span_solver(columns).values():
        witnesses += [item ^ witness for item in tuple(witnesses)]
    return tuple((item >> 6, item & 63) for item in witnesses)


@lru_cache(maxsize=65536)
def preferred_register_owner(layout,coordinate,warp,lane):
    """Immutable coordinate-to-register proof; contains no event/readiness."""
    owner=layout.inverse(coordinate,fixed={'warp':warp,'lane':lane})
    if owner is None:owner=layout.inverse(coordinate,fixed={'warp':warp})
    if owner is None:owner=layout.inverse(coordinate)
    return owner[0] if owner else 0


@dataclass(frozen=True)
class LinearLayout:
    shape: tuple
    bases: tuple  # one tuple of coordinate vectors per input dimension in AXES

    def __post_init__(self):
        if len(self.bases) != len(AXES): raise InputError('Invalid hardware dimensions')
        if any(len(v) != len(self.shape) for axis in self.bases for v in axis):
            raise InputError('Linear layout basis/output rank mismatch')
        if any(n <= 0 for n in self.shape): raise InputError('Invalid tensor extent')
        object.__setattr__(self, '_images', tuple(_basis_images(axis) for axis in self.bases))
        object.__setattr__(self, '_owners', _ownership_rows(self.shape, self.bases))
        object.__setattr__(self, '_extents', tuple(1 << len(axis) for axis in self.bases))
        free = tuple(tuple(i for i, v in enumerate(axis) if not any(v)) for axis in self.bases)
        object.__setattr__(self, '_free', free)
        object.__setattr__(self, '_free_masks', tuple(sum(1 << b for b in axis) for axis in free))
        object.__setattr__(self, '_cached_hash', hash((self.shape, self.bases)))
        shifts=[];shift=0
        for n in self.shape:
            shifts.append(shift);shift+=bits(ceil_power2(n))
        object.__setattr__(self,'_output_shifts',tuple(shifts))
        object.__setattr__(self,'_flat_columns',tuple(tuple(self.flatten(v) for v in axis) for axis in self.bases))
        object.__setattr__(self,'_flat_images',tuple(tuple(self.flatten(v) for v in rows) if rows is not None and axis else None
                                                  for rows,axis in zip(self._images,self.bases)))

    def __hash__(self):
        return self._cached_hash


    def extent(self, axis): return 1 << len(self.bases[AXES.index(axis)])

    def apply(self, register=0, lane=0, warp=0, block=0):
        if self._owners is not None:
            r, l, w, b = self._extents
            index = (((register & (r-1))*l + (lane & (l-1)))*w + (warp & (w-1)))*b + (block & (b-1))
            return self._owners[index]
        out = [0] * len(self.shape)
        for value, bases, images in zip((register, lane, warp, block), self.bases, self._images):
            if not value or not bases:
                continue
            if images is not None:
                # Preserve the original low-bit semantics even for hardware
                # IDs outside the declared axis extent.
                row = images[value & (len(images) - 1)]
                for d, v in enumerate(row): out[d] ^= v
            else:
                for index, basis in enumerate(bases):
                    if value & (1 << index):
                        for d, v in enumerate(basis): out[d] ^= v
        return tuple(out)

    def flatten(self, coordinate):
        value=0
        for c,shift in zip(coordinate,self._output_shifts):value|=c<<shift
        return value

    def columns(self, axes=AXES):
        return tuple(v for a in axes for v in self._flat_columns[AXES.index(a)])

    def rank(self, axes=AXES): return len(_span_solver(self.columns(axes)))

    def inverse(self, coordinate, fixed=None):
        """Find a source owner, preserving fixed hardware IDs if possible.

        Replication is a kernel of this map, not extra useful tensor data.  A
        fixed lane/warp therefore avoids fictitious shuffles/LDS broadcasts.
        """
        fixed = fixed or {}
        target = self.flatten(coordinate)
        axes = tuple(a for a in AXES if a not in fixed)
        for a, value in fixed.items():
            index=AXES.index(a);images=self._flat_images[index]
            if images is not None:target^=images[value&(len(images)-1)]
            else:
                for bit,column in enumerate(self._flat_columns[index]):
                    if value&(1<<bit):target^=column
        witness = _solve(_inverse_axes_solver(self,axes), target)
        if witness is None: return None
        out, shift = dict(fixed), 0
        for a in axes:
            n = len(self.bases[AXES.index(a)])
            out[a] = (witness >> shift) & ((1 << n)-1); shift += n
        return tuple(out.get(a, 0) for a in AXES)

    def free_bits(self, axis):
        return self._free[AXES.index(axis)]

    def canonical_owner(self, register=0, lane=0, warp=0, block=0):
        r, l, w, b = self._free_masks
        return not (register & r or lane & l or warp & w or block & b)

    def unique_extent(self, axis): return 1 << self.rank((axis,))

    def contiguous_registers(self, dimension=None):
        if not self.shape: return 1
        order = self.order()
        d = order[0] if dimension is None else dimension
        count = 1
        for v in self.bases[0]:
            if v[d] == count and all(x == 0 for j,x in enumerate(v) if j != d): count *= 2
            else: break
        return count

    def order(self):
        # Pinned LinearEncodingAttr::getOrder/orderPerDimImpl uses register
        # bases only, then a minor-to-major default for dimensions absent from
        # registers. Lane/warp bases are not a register repetition order.
        order = []
        for vector in self.bases[0]:
            dimension = next((d for d, value in enumerate(vector) if value), None)
            if dimension is not None and dimension not in order: order.append(dimension)
        return tuple(order + [d for d in range(len(self.shape)-1,-1,-1) if d not in order])

    def tile_shape(self):
        # Repetition in registers is not part of the CTA's minimal physical tile.
        out = [1] * len(self.shape)
        for axis in self.bases:
            for v in axis:
                for d, n in enumerate(v): out[d] = max(out[d], n*2)
        return tuple(min(ceil_power2(s), n) for s,n in zip(self.shape,out))

    def as_dict(self):
        return {'shape':list(self.shape), 'bases':{a:[list(v) for v in b] for a,b in zip(AXES,self.bases)},
                'registers_per_thread':self.extent('register'), 'unique_lanes':self.unique_extent('lane'),
                'unique_waves':self.unique_extent('warp'), 'order':list(self.order())}

    def conversion_to(self, destination):
        """Separate ownership reachability from the pinned lowering mechanism.

        ConvertLayoutOpToLLVM's within-thread path applies only a STATIC
        register permutation. Compensating changed lane/warp coordinates with
        source registers would need a dynamic register selector, which that
        path does not implement. The native quotient therefore retains the
        changed hardware dimension even when no mathematical communication is
        necessary. Zero/replica bits retain their original ordered identities.
        """
        if self.shape != destination.shape: raise InputError('convert_layout changes tensor shape')
        def possible(available, fixed):
            pivots = _span_solver(self.columns(available))
            for axis in AXES:
                db = destination.bases[AXES.index(axis)]; sb = self.bases[AXES.index(axis)]
                for index, vector in enumerate(db):
                    residual = destination.flatten(vector)
                    if axis in fixed and index < len(sb): residual ^= self.flatten(sb[index])
                    if _solve(pivots,residual) is None: return False
            return True
        if possible(('register',), ('lane','warp','block')): reachable = 'register'
        elif possible(('register','lane'), ('warp','block')): reachable = 'wave'
        elif possible(('register','lane','warp'), ('block',)): reachable = 'workgroup'
        else: reachable = 'cluster'
        zero=(0,)*len(self.shape)
        def fixed_equal(axis):
            source=self.bases[AXES.index(axis)];dest=destination.bases[AXES.index(axis)]
            return all((source[i] if i<len(source) else zero)==(dest[i] if i<len(dest) else zero)
                       for i in range(max(len(source),len(dest))))
        block_same=fixed_equal('block');warp_same=fixed_equal('warp');lane_same=fixed_equal('lane')
        if block_same and warp_same and lane_same and possible(('register',), ('lane','warp','block')):kind='register'
        elif block_same and warp_same and possible(('register','lane'), ('warp','block')):kind='wave'
        elif block_same and possible(('register','lane','warp'), ('block',)):kind='workgroup'
        else:kind='cluster'
        return {'kind':kind, 'source':self.as_dict(), 'destination':destination.as_dict(),
                'mathematical_reachability_kind':reachable,
                'fixed_hardware_dimensions_identical':{'lane':lane_same,'warp':warp_same,'block':block_same},
                'proof':'Pinned minimalCvtLayout quotient and static transferWithinThread permutation; mathematical register reachability alone does not eliminate a changed lane/warp dimension.'}


class LayoutRegistry:
    def __init__(self, text=''):
        self.aliases = dict(re.findall(r'^(#[\w.]+)\s*=\s*(#[^\n]+)$', text, re.M))
        self._cache = {}

    def raw(self, encoding):
        seen = set()
        while encoding in self.aliases:
            if encoding in seen: raise InputError('Cyclic layout alias')
            seen.add(encoding); encoding = self.aliases[encoding]
        return encoding

    def fields(self, encoding): return encoding_fields(self.raw(encoding))

    def linear(self, shape, encoding):
        shape = tuple(shape); key = (shape, encoding)
        if key not in self._cache: self._cache[key] = self._build(shape, encoding)
        return self._cache[key]

    def _build(self, shape, encoding):
        raw = self.raw(encoding)
        kind = raw.split('<',1)[0].split('.')[-1]; f = encoding_fields(raw)
        rank = len(shape); b = {a:[] for a in AXES}; extent = [1]*rank
        def append(axis, dimension, size):
            for bit in range(bits(size)):
                v = [0]*rank; v[dimension] = extent[dimension]*(1 << bit); b[axis].append(tuple(v))
            extent[dimension] *= size
        def fit(order, trim_register=True):
            for d in order:
                while extent[d] < ceil_power2(shape[d]): append('register',d,2)
            for a in AXES:
                b[a] = [tuple(value & (ceil_power2(shape[d])-1) for d,value in enumerate(v)) for v in b[a]]
            if trim_register: b['register'] = [v for v in b['register'] if any(v)]
            return LinearLayout(shape,tuple(tuple(b[a]) for a in AXES))
        if kind == 'linear':
            for a in AXES:
                for vector in f.get(a,[]): b[a].append(tuple(vector))
            for a in AXES:
                for v in b[a]:
                    if len(v) != rank: raise InputError('Explicit linear basis/output rank mismatch')
                    # LinearLayout's codomain is a power of two determined by
                    # the highest set output bit, also for XOR/Gray bases.
                    # value*2 is only valid for one-hot vectors: e.g. 320 maps
                    # into [0,512), and must not trigger register shrinking.
                    for d,value in enumerate(v): extent[d] = max(extent[d], 1 << value.bit_length())
            # Dialect.cpp: LinearEncodingAttr::toLinearLayout first extends in
            # getRepOrder (= getOrder), then shrinks with broadcastRegisters
            # false. LayoutUtils.cpp removes an entire register basis selected
            # for shrinking, but preserves zero register bases already in the
            # encoding and broadcasts excess lane/warp bits instead.
            order = LinearLayout(shape,tuple(tuple(b[a]) for a in AXES)).order()
            for d in order:
                while extent[d] < ceil_power2(shape[d]): append('register',d,2)
            remove_registers = set()
            for d in order:
                desired = ceil_power2(shape[d]); actual = extent[d]
                candidates = sorted(((value[d],a,i) for a in AXES for i,value in enumerate(b[a]) if value[d]), key=lambda item:-item[0])
                for _,a,i in candidates:
                    if actual <= desired: break
                    if a == 'register': remove_registers.add(i)
                    else:
                        vector = list(b[a][i]);vector[d] = 0;b[a][i] = tuple(vector)
                    actual //= 2
            b['register'] = [v for i,v in enumerate(b['register']) if i not in remove_registers]
            return LinearLayout(shape,tuple(tuple(b[a]) for a in AXES))
        if kind == 'blocked':
            order = f.get('order',list(range(rank-1,-1,-1)))
            for a, field in (('register','sizePerThread'),('lane','threadsPerWarp'),('warp','warpsPerCTA')):
                for d in order: append(a,d,int(f[field][d]))
            return fit(order)
        if kind == 'slice':
            dimension = int(f['dim']); parent_shape = list(shape); parent_shape.insert(dimension,1)
            p = self.linear(tuple(parent_shape),f['parent'])
            for a, bases in zip(AXES,p.bases):
                b[a] = [v[:dimension]+v[dimension+1:] for v in bases]
            b['register'] = [v for v in b['register'] if any(v)]
            return LinearLayout(shape,tuple(tuple(b[a]) for a in AXES))
        if kind == 'amd_mfma':
            if rank not in (2,3): raise InputError('Unsupported matrix rank')
            m, n = rank-2, rank-1; instr = f.get('instrShape',[16,16,16]); mode = int(f.get('mmacLayout',1))
            if mode:
                if instr[:2] != [16,16]: raise InputError('Non-16x16 HCU MMAC mapping needs a verified compiler policy')
                # Reference vectors are labeled (N,M), not (M,N).
                if mode == 1: regs = [(4,0),(8,0)]; lanes = [(0,1),(0,2),(0,4),(0,8),(1,0),(2,0)]
                elif mode == 2: regs = [(1,0),(2,0)]; lanes = [(0,1),(0,2),(0,4),(0,8),(4,0),(8,0)]
                elif mode == 3: regs = [(0,4),(0,8)]; lanes = [(1,0),(2,0),(4,0),(8,0),(0,1),(0,2)]
                elif mode == 4: regs = [(0,1),(0,2)]; lanes = [(1,0),(2,0),(4,0),(8,0),(0,4),(0,8)]
                else: raise InputError('Unknown HCU MMAC layout mode')
                for axis, vectors in (('register',regs),('lane',lanes)):
                    for vn,vm in vectors:
                        v = [0]*rank; v[n] = vn; v[m] = vm; b[axis].append(tuple(v))
                extent[m], extent[n] = instr[:2]
            else:
                transposed = f.get('isTransposed',False)
                append('register',n if transposed else m,4)
                append('lane',m if transposed else n,instr[0] if transposed else instr[1])
                append('lane',n if transposed else m,64//(instr[0] if transposed else instr[1]))
                if instr[0]*instr[1] > 256: append('register',n if transposed else m,instr[0]*instr[1]//256)
            tiles = f.get('tilesPerWarp',[1]*rank); waves = f['warpsPerCTA']
            append('register',n,int(tiles[n])); append('warp',n,int(waves[n]))
            while extent[n] < ceil_power2(shape[n]): append('register',n,2)
            append('register',m,int(tiles[m])); append('warp',m,int(waves[m]))
            if rank == 3: append('warp',0,int(waves[0]))
            return fit((n,m)+((0,) if rank == 3 else ()))
        if kind == 'dot_op':
            parent = self.raw(f['parent']); pf = encoding_fields(parent)
            op_idx = int(f['opIdx']); k, nonk = (rank-1,rank-2) if op_idx == 0 else (rank-2,rank-1)
            if 'amd_mfma' not in parent:
                if 'blocked' not in parent: raise InputError('Unverified dot operand encoding: '+parent[:100])
                pf = dict(pf); pf['sizePerThread'] = list(pf['sizePerThread']); pf['sizePerThread'][k] = ceil_power2(shape[k])
                return self.linear(shape, '#ttg.blocked<{'+', '.join(key+' = '+str(v).lower() for key,v in pf.items())+'}>')
            instr = pf.get('instrShape',[16,16,16]); nonk_extent = int(instr[0 if op_idx == 0 else 1])
            kw = max(1,int(f.get('kWidth',1)))
            append('register',k,kw); append('lane',nonk,nonk_extent); append('lane',k,64//nonk_extent)
            while extent[k] < ceil_power2(shape[k]): append('register',k,2)
            tiles = pf.get('tilesPerWarp',[1]*rank); waves = pf['warpsPerCTA']
            append('register',nonk,int(tiles[nonk]))
            # Warp bits retain the parent's N-then-M order for BOTH operands.
            # K coordinates contributed by the other matrix dimension lie
            # beyond the operand's K extent and become replication after fit.
            for dimension in (rank-1, rank-2) + ((0,) if rank == 3 else ()):
                if dimension == k:
                    for _ in range(bits(int(waves[dimension]))): b['warp'].append((0,)*rank)
                else: append('warp',dimension,int(waves[dimension]))
            return fit((k,nonk)+((0,) if rank == 3 else ()))
        if not encoding and not shape: return LinearLayout((), ((),(),(),()))
        raise InputError('Unsupported TTGIR ownership encoding: '+raw[:160])

    def shared_offset(self, shape, encoding, coordinate):
        raw = self.raw(encoding); f = encoding_fields(raw)
        if 'swizzled_shared' not in raw: raise InputError('Unsupported shared encoding: '+raw[:100])
        order = list(f.get('order',range(len(shape)-1,-1,-1)))
        order += [d for d in range(len(shape)-1,-1,-1) if d not in order]
        coord = list(coordinate)
        if len(order) >= 2:
            col, row = order[:2]; vec = int(f.get('vec',1)); per_phase = int(f.get('perPhase',1)); max_phase = int(f.get('maxPhase',1))
            phase = (coord[row]//per_phase)%max_phase
            coord[col] = ((coord[col]//vec)^phase)*vec + coord[col]%vec
        offset, stride = 0, 1
        for d in order: offset += coord[d]*stride; stride *= shape[d]
        return offset
