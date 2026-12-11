"""Exact frame identities and certified affine transfers, never timing reuse.

Frame interning compares complete structural tuples. Values and mechanism facts
may be shared by the two backend witnesses; ready/issue/memory clocks may not.
No tensor payloads or sampled iteration values enter the certificates.
"""
from collections import OrderedDict
from dataclasses import dataclass

from .scalar_literals import INTEGER_CASTS, cast_preserves_range, integer_bits, integer_bounds, trunc_div


@dataclass(frozen=True)
class SSAValueBinding:
    """Lazy SSA in an immutable frame; never observed tensor contents."""
    evaluator: object
    value: object
    def resolve(self, coordinate):
        return self.evaluator.evaluate(self.value, coordinate)


@dataclass(frozen=True)
class LoopValue(SSAValueBinding):
    identity: str
    axes: tuple

    def resolve(self, coordinate):
        from .geometry import Expr
        from .ttgir_ir import Pointer
        token=Expr.symbol(self.identity+':'+repr(tuple(coordinate[a] for a in self.axes)))
        initial=self.evaluator.evaluate(self.value,coordinate)
        if isinstance(initial,Pointer):
            return Pointer(initial.base,initial.offset.plus(token),initial.element_bytes,initial.address_space)
        return token


class Bindings(dict):
    def __init__(self, values=()):
        super().__init__(values)
        self.version = 0
    def __setitem__(self, key, value):
        super().__setitem__(key, value); self.version += 1
    def __delitem__(self, key):
        super().__delitem__(key); self.version += 1
    def update(self, *args, **kwargs):
        super().update(*args, **kwargs); self.version += 1
    def clear(self):
        super().clear(); self.version += 1
    def pop(self, *args):
        out = super().pop(*args); self.version += 1; return out
    def setdefault(self, key, value=None):
        if key not in self: self[key] = value
        return self[key]
    def popitem(self):
        out = super().popitem(); self.version += 1; return out
    def __ior__(self, other):
        self.update(other); return self


@dataclass(frozen=True, init=False)
class AffineBinding(SSAValueBinding):
    source: object
    delta: int
    def __init__(self, source, delta):
        object.__setattr__(self, 'evaluator', source.evaluator)
        object.__setattr__(self, 'value', source.value)
        object.__setattr__(self, 'source', source)
        object.__setattr__(self, 'delta', delta)
    def resolve(self, coordinate):
        from .ttgir_ir import Pointer
        from .geometry import expression
        value = self.source.resolve(coordinate)
        if isinstance(value, Pointer):
            return Pointer(value.base, value.offset.plus(self.delta), value.element_bytes, value.address_space)
        return expression(value).plus(self.delta)


def uniform_integer(evaluator, value, active=None):
    if active is not None:return _uniform_integer(evaluator,value,active)
    version=(evaluator.bindings.version,evaluator.sizes.version,evaluator.evaluation_epoch,
             evaluator.symbolic_runtime,evaluator.pid,evaluator.grid,getattr(getattr(evaluator,'static_memory',None),'identity',None))
    cached=getattr(evaluator,'uniform_integer_facts',None)
    if cached is None or cached[0]!=version:
        cached=version,{};evaluator.uniform_integer_facts=cached
    key=value.uid if value is not None else None
    if key not in cached[1]:cached[1][key]=_uniform_integer(evaluator,value)
    return cached[1][key]


def _uniform_integer(evaluator, value, active=None):
    from .ttgir_ir import known
    active = set() if active is None else active
    if value is None or value.uid in active: return None
    if not evaluator.symbolic_runtime and evaluator.analysis_policy.get('runtime_data_estimates'):
        from .runtime_estimates import runtime_dependent,coordinate_axes
        if runtime_dependent(value):
            if value.typ.element.startswith('i') and not evaluator.compile_facts.fact_axes(value):
                exact=evaluator.compile_facts.get(value,(0,)*len(value.typ.shape)).exact
                if type(exact) is int:return exact
            if value.typ.shape and coordinate_axes(value,evaluator.program):return None
            from .predicate_estimates import estimates
            from types import SimpleNamespace
            literal=estimates(SimpleNamespace(eval=evaluator)).literal(value,(0,)*len(value.typ.shape))
            return literal if type(literal) is int else None
    if not value.typ.shape:
        out = known(evaluator.evaluate(value))
        return out if type(out) is int else None
    active.add(value.uid)
    try:
        op = value.producer
        if op is None: return None
        if op.opcode == 'arith.constant':
            literal = op.attrs.get('literal', '')
            if '[' in literal: return None
        elif op.opcode in ('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape', 'tt.trans',
                           'ttg.convert_layout') or op.opcode in INTEGER_CASTS:
            if not op.operands or uniform_integer(evaluator, op.operands[0], active) is None: return None
        elif op.opcode.startswith('arith.'):
            if not op.operands or any(uniform_integer(evaluator, v, active) is None for v in op.operands): return None
        else: return None
        out = known(evaluator.evaluate(value, (0,) * len(value.typ.shape)))
        return out if type(out) is int else None
    finally:
        active.remove(value.uid)


def affine_snapshot(evaluator, value):
    """Flatten only proved uniform add/addptr carried transfers."""
    op = value.producer
    if op is None or op.opcode not in ('arith.addi', 'arith.subi', 'tt.addptr') or len(op.operands) != 2:
        return None
    candidates = [(op.operands[0], op.operands[1], -1 if op.opcode == 'arith.subi' else 1)]
    if op.opcode == 'arith.addi': candidates.append((op.operands[1], op.operands[0], 1))
    for source, step, sign in candidates:
        bound = evaluator.bindings.get(source.uid)
        if bound is None or not hasattr(bound, 'resolve') or source.typ.shape != value.typ.shape: continue
        delta = uniform_integer(evaluator, step)
        if delta is None: continue
        delta *= sign
        if not value.typ.pointer:
            bounds = interval(evaluator, source)
            bits = integer_bits(value.typ)
            if bounds is None or bits is None:
                continue
            low, high = integer_bounds(bits, signed=bits != 1)
            if not low <= bounds[0] + delta <= bounds[1] + delta <= high:
                continue
        if isinstance(bound, AffineBinding):
            from .geometry import expression
            return AffineBinding(bound.source,bound.delta+delta if isinstance(bound.delta,(int,float)) else expression(bound.delta).plus(delta))
        return AffineBinding(bound, delta)
    return None


class RuntimeFacts:
    MAX_VALUES = 262144
    MAX_PLANS = 512
    def __init__(self, share_witnesses=True, share_values=False):
        self.share_witnesses=share_witnesses
        self.share_values=share_values
        self.frames = {}
        self.values = {}
        self.plans = OrderedDict()
        self.hits = 0
        self.certificates = {}
    def binding_key(self, value):
        from .ttgir_ir import SSAValueBinding
        if isinstance(value, AffineBinding):
            return ('affine', self.binding_key(value.source), value.delta)
        if isinstance(value, SSAValueBinding):
            if hasattr(value,'identity'):return (type(value).__name__,value.identity,self.frame(value.evaluator),value.value.uid)
            return ('snapshot', value.value.uid, self.frame(value.evaluator))
        if isinstance(value, dict): return tuple(sorted((k, self.binding_key(v)) for k, v in value.items()))
        if isinstance(value, (list, tuple)): return tuple(self.binding_key(v) for v in value)
        return value
    def frame(self, evaluator):
        version = (evaluator.bindings.version, evaluator.sizes.version, evaluator.evaluation_epoch,
                   evaluator.pid, evaluator.grid, evaluator.symbolic_runtime,getattr(getattr(evaluator,'static_memory',None),'identity',None))
        old = getattr(evaluator, '_runtime_frame', None)
        if old is not None and old[0] == version and old[1] is self: return old[2]
        key = (evaluator.symbolic_runtime, self.binding_key(evaluator.sizes), evaluator.pid, evaluator.grid,
               evaluator.evaluation_epoch,getattr(getattr(evaluator,'static_memory',None),'identity',None),
               tuple(sorted((uid, self.binding_key(value)) for uid, value in evaluator.bindings.items())))
        token = self.frames.setdefault(key, len(self.frames))
        evaluator._runtime_frame = (version, self, token)
        return token
    def certified(self, evaluator, value, active=None):
        """Reject unbound carried/structured cycles rather than memoize an
        original traversal-order approximation of an unresolved SSA graph."""
        from .ttgir_ir import SSAValueBinding
        key = self.frame(evaluator), value.uid
        if key in self.certificates: return self.certificates[key]
        active = set() if active is None else active
        if key in active: return False
        active.add(key)
        try:
            binding = evaluator.bindings.get(value.uid)
            if isinstance(binding, AffineBinding): binding = binding.source
            if isinstance(binding, SSAValueBinding):
                result = self.certified(binding.evaluator, binding.value, active)
            elif value.uid in evaluator.bindings:
                result = True
            elif value.initial is not None:
                result = False
            elif value.producer is None:
                result = True
            elif value.producer.opcode in ('scf.for', 'scf.while'):
                result = False
            else:
                op = value.producer
                dependencies = list(op.operands)
                if op.opcode == 'scf.if':
                    for region in op.regions:
                        for term in region.operations:
                            if term.opcode == 'scf.yield': dependencies.extend(term.operands)
                result = all(self.certified(evaluator, v, active) for v in dependencies)
            if len(self.certificates) < self.MAX_VALUES: self.certificates[key] = result
            return result
        finally:
            active.remove(key)

    def put_plan(self, key, value):
        self.plans[key] = value; self.plans.move_to_end(key)
        while len(self.plans) > self.MAX_PLANS: self.plans.popitem(last=False)


def interval(evaluator, value, memo=None):
    """Conservative integer bounds in this exact SSA frame, not sampled values."""
    from .ttgir_ir import SSAValueBinding
    if memo is None:
        from .analysis_context import frame_facts
        memo=frame_facts(evaluator).intervals
    key = (id(evaluator), value.uid)
    if key in memo: return memo[key]
    memo[key] = None
    bound = evaluator.bindings.get(value.uid)
    if isinstance(bound, AffineBinding):
        src = bound.source
        if isinstance(src, SSAValueBinding):
            out = interval(src.evaluator, src.value, memo)
            if out is not None:
                delta=bound.delta
                if isinstance(delta,(int,float)):memo[key]=(out[0]+delta,out[1]+delta)
                elif hasattr(delta,'terms'):
                    lo=hi=delta.const
                    bounds=getattr(evaluator,'symbol_bounds',{})
                    for name,coefficient in delta.terms:
                        if name not in bounds:return None
                        ends=[coefficient*x for x in bounds[name]];lo+=min(ends);hi+=max(ends)
                    memo[key]=(out[0]+lo,out[1]+hi)
        return memo[key]
    if isinstance(bound, SSAValueBinding):
        if type(bound) is not SSAValueBinding:return None
        memo[key] = interval(bound.evaluator, bound.value, memo); return memo[key]
    exact = uniform_integer(evaluator, value)
    if exact is not None: memo[key] = (exact, exact); return memo[key]
    op = value.producer
    if op is None: return None
    code = op.opcode
    if code == 'tt.make_range': out = (op.attrs.get('start', 0), op.attrs.get('end', 1) - 1)
    elif code == 'tt.get_program_id' and not evaluator.symbolic_runtime:
        out = (0, evaluator.grid[op.attrs.get('dimension', 0)] - 1)
    elif code in ('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape', 'tt.trans', 'ttg.convert_layout'):
        out = interval(evaluator, op.operands[0], memo)
    elif code in INTEGER_CASTS:
        source = op.operands[0]
        out = interval(evaluator, source, memo)
        if not cast_preserves_range(code, out, integer_bits(source.typ), integer_bits(value.typ)):
            return None
    else:
        args = [interval(evaluator, v, memo) for v in op.operands[:2]]
        if len(args) != 2 or any(x is None for x in args): return None
        a, b = args
        if code == 'arith.addi': out = (a[0] + b[0], a[1] + b[1])
        elif code == 'arith.subi': out = (a[0] - b[1], a[1] - b[0])
        elif code == 'arith.muli':
            values = [x*y for x in a for y in b]; out = (min(values), max(values))
        elif code in ('arith.divsi', 'arith.divui', 'arith.remsi', 'arith.remui') and b[0] == b[1] > 0:
            divisor = b[0]
            if code.endswith('ui') and a[0] < 0:
                return None
            if code.startswith('arith.div'):
                out = trunc_div(a[0], divisor), trunc_div(a[1], divisor)
            else:
                out = max(1 - divisor, min(a[0], 0)), min(divisor - 1, max(a[1], 0))
        elif code == 'arith.cmpi':
            p = op.attrs.get('predicate', 'eq'); lo, hi = 0, 1
            if ((p.startswith('u') and min(a[0], b[0]) < 0)
                    or (p.startswith('s') and op.operands[0].typ.bits == 1)):
                return 0, 1
            if p == 'eq': lo, hi = int(a[0] == a[1] == b[0] == b[1]), int(not(a[1] < b[0] or b[1] < a[0]))
            elif p == 'ne': lo, hi = int(a[1] < b[0] or b[1] < a[0]), int(not(a[0] == a[1] == b[0] == b[1]))
            elif p in ('slt', 'ult'): lo, hi = int(a[1] < b[0]), int(a[0] < b[1])
            elif p in ('sle', 'ule'): lo, hi = int(a[1] <= b[0]), int(a[0] <= b[1])
            elif p in ('sgt', 'ugt'): lo, hi = int(a[0] > b[1]), int(a[1] > b[0])
            elif p in ('sge', 'uge'): lo, hi = int(a[0] >= b[1]), int(a[1] >= b[0])
            out = lo, hi
        elif code == 'arith.andi' and value.typ.element == 'i1': out = int(bool(a[0]) and bool(b[0])), int(bool(a[1]) and bool(b[1]))
        else: return None
    bits = integer_bits(value.typ)
    if out is not None and bits is not None:
        lo, hi = integer_bounds(bits, signed=bits != 1)
        if not lo <= out[0] <= out[1] <= hi:
            return None
    memo[key] = out
    return out


def address_form(evaluator, value, facts, active=None):
    if active is not None:return _address_form(evaluator,value,facts,active)
    from .analysis_context import frame_facts
    cache=frame_facts(evaluator).address_forms
    if value.uid not in cache:
        from .address_forms import AffineAddressForm
        form=_address_form(evaluator,value,facts)
        cache[value.uid]=AffineAddressForm(*form) if form is not None else None
    return cache[value.uid]


def _address_form(evaluator, value, facts, active=None):
    """Coordinate function plus uniform integer translation; unknowns reject."""
    from .ttgir_ir import SSAValueBinding
    active = set() if active is None else active
    key = id(evaluator), value.uid
    if key in active: return None
    active.add(key)
    try:
        bound = evaluator.bindings.get(value.uid)
        if isinstance(bound, AffineBinding):
            if not isinstance(bound.delta,(int,float)):return None
            src = bound.source
            if not isinstance(src, SSAValueBinding): return None
            out = address_form(src.evaluator, src.value, facts, active)
            from .address_forms import translate
            return translate(out,bound.delta)
        if isinstance(bound, SSAValueBinding):
            return address_form(bound.evaluator,bound.value,facts,active) if type(bound) is SSAValueBinding else None
        exact = uniform_integer(evaluator, value)
        if exact is not None: return ('constant',), exact
        op = value.producer
        if op is None:
            return (('formal', value.uid, value.typ.element), 0) if value.typ.pointer else None
        if op.opcode == 'tt.make_range': return (('range', value.uid, value.typ.shape), 0)
        if op.opcode in ('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape', 'tt.trans', 'ttg.convert_layout'):
            out = address_form(evaluator, op.operands[0], facts, active)
            return ((op.opcode, value.typ.shape, repr(op.attrs), out[0]), out[1]) if out else None
        if op.opcode in INTEGER_CASTS:
            if interval(evaluator, value) is None: return None
            out = address_form(evaluator, op.operands[0], facts, active)
            return ((op.opcode, value.typ.shape, op.operands[0].typ.element, value.typ.element, out[0]), out[1]) if out else None
        if op.opcode in ('arith.addi', 'arith.subi', 'tt.addptr', 'arith.muli'):
            a, b = [address_form(evaluator, v, facts, active) for v in op.operands]
            if a is None or b is None: return None
            if op.opcode == 'arith.muli':
                if a[0] == ('constant',): return (('scale', a[1], b[0]), a[1]*b[1])
                if b[0] == ('constant',): return (('scale', b[1], a[0]), b[1]*a[1])
                return None
            sign = -1 if op.opcode == 'arith.subi' else 1
            form = (op.opcode, a[0], b[0])
            return form, a[1] + sign*b[1]
        return None
    finally:
        active.remove(key)


def translated_memory(hw, op, facts):
    """Certificate for non-atomic global geometry under 64-byte translation."""
    from .ttgir_ir import Pointer
    if op.opcode not in ('tt.load', 'tt.store', 'hcug.buffer_load', 'hcug.buffer_store'): return None
    typ, pointers, mask, _, _ = hw._memory_spec(op)
    mask_bound = interval(hw.eval, mask) if mask is not None else (1, 1)
    if mask_bound not in ((0, 0), (1, 1)):
        from .mask_templates import mask_signature
        signature=mask_signature(hw,mask,facts)
        if signature is None:return None
        mask_bound=('coordinate-mask',signature)
    forms = [address_form(hw.eval, v, facts) for v in pointers if v is not None]
    if not forms or any(v is None for v in forms): return None
    address = hw.eval.evaluate(pointers[0], (0,)*len(typ.shape))
    if not isinstance(address, Pointer) or address.address_space == 3: return None
    shift = sum(v[1] for v in forms)*typ.bytes
    return (tuple(v[0] for v in forms), shift % 64, mask_bound, address.base), shift
