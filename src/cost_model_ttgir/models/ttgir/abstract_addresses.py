"""Compile address structure without interpreting unavailable tensor payloads.

This is an explicitly enabled runtime-data abstraction. Affine offsets, views,
known bindings and compiler integer facts are retained. A data load is an SSA
coordinate class, not a request to reconstruct its numerical producer graph.
Static unsupported expressions still use the strict evaluator. Nothing here
reuses a memory effect, an execution epoch or a scheduling result.
"""
import hashlib
import math
from collections import OrderedDict

from .geometry import Expr, expression
from .ttgir_ir import MemDesc, Pointer, known
from .runtime_facts import AffineBinding, SSAValueBinding, RuntimeFacts
from .runtime_estimates import LOADS, coordinate_axes, runtime_dependent
from .analysis_context import frame_facts
from .coordinate_maps import VIEWS, coordinate_map
from .scalar_literals import INTEGER_CASTS, binary_literal, comparison_literal, integer_bits


MAX_COORDINATES = 131072


class AddressAnalysis:
    def __init__(self, evaluator):
        self.eval = evaluator
        self.nodes = {}
        self.active = set()
        self.coordinate_count = 0
        self.coordinate_memos = OrderedDict()
        self.approximations = evaluator.runtime_value_approximations
        # One compact identity for this immutable frame; do not hash a payload
        # DAG, caller dictionary and the entire epoch again for every lane.
        facts = getattr(evaluator, 'runtime_facts', None) or RuntimeFacts()
        context = (evaluator.pid, evaluator.grid, evaluator.evaluation_epoch,
                   evaluator.symbolic_runtime, tuple(sorted(evaluator.sizes.items())),
                   facts.binding_key(evaluator.bindings),getattr(getattr(evaluator,'static_memory',None),'identity',None))
        self.context = hashlib.sha256(repr(context).encode()).hexdigest()

    def evaluate(self, value, coordinate=()):
        if value is None:
            return self.eval.evaluate(value, coordinate)
        compiled = self.nodes.get(value.uid)
        if compiled is not None:
            # The compiled node already normalizes descriptor coordinates.
            return compiled(coordinate)
        coordinate = tuple(coordinate) if value.typ.shape else ()
        if len(coordinate) != len(value.typ.shape):
            coordinate = (0,) * len(value.typ.shape)
        return self.node(value)(coordinate)

    def atom(self, value, coordinate):
        """Unknown data with its proved low bits, never a guessed integer."""
        fact = self.eval.compile_facts.get(value, coordinate)
        if fact.exact is not None:
            return fact.exact
        axes = coordinate_axes(value, self.eval.program)
        component = tuple(coordinate[i] for i in sorted(axes))
        name = 'runtime-data-address:' + self.context + ':' + str(value.uid) + ':' + repr(component)
        self.approximations.add(value.producer.uid if value.producer else value.uid)
        term = Expr.symbol(name)
        return term if fact.modulus == 1 else term.times(fact.modulus).plus(fact.residue)

    def node(self, value):
        if value.uid in self.nodes:
            return self.nodes[value.uid]
        if value.uid in self.active:
            # An unresolved static recurrence is still strict/unsupported;
            # only genuine runtime data may receive a data abstraction.
            return (lambda c: self.atom(value, c)) if runtime_dependent(value) else (lambda c: self.eval.evaluate(value, c))
        self.active.add(value.uid)
        try:
            compute = self._axis_hint(value, self._compile(value))
        finally:
            self.active.remove(value.uid)
        axes = tuple(sorted(coordinate_axes(value, self.eval.program)))
        # A captured binding may have a richer coordinate domain than an
        # unbound formal. Do not specialize its contents using that formal.
        if value.uid in self.eval.bindings and isinstance(self.eval.bindings[value.uid], SSAValueBinding):
            axes = tuple(range(len(value.typ.shape)))
        integer_data = runtime_dependent(value) and value.typ.element.startswith('i') and value.uid not in self.eval.bindings
        memo = {}
        rank = len(value.typ.shape)
        full_axes = axes == tuple(range(rank))
        zeros = (0,) * rank

        def evaluate(coordinate):
            # Descriptors have a storage shape but are consumed as scalar
            # handles. Internal compiled edges must normalize coordinates
            # just like the public evaluator entry point.
            coordinate = tuple(coordinate) if rank else ()
            if len(coordinate) != rank:
                coordinate = zeros
            if full_axes:
                key = coordinate
            elif axes:
                key = tuple(coordinate[i] for i in axes)
            else:
                key = ()
            if key in memo:
                return memo[key]
            fact = self.eval.compile_facts.get(value, coordinate) if integer_data else None
            out = fact.exact if fact is not None and fact.exact is not None else compute(coordinate)
            # Uniform leaves stay cached even after a large coordinate DAG.
            # Evict old coordinate maps instead of permanently disabling all
            # new memoization once the first frame fills its allowance.
            memo[key] = out
            if axes:
                self.coordinate_memos[value.uid]=memo
                self.coordinate_memos.move_to_end(value.uid)
                self.coordinate_count += 1
                while self.coordinate_count>MAX_COORDINATES:
                    _,old=self.coordinate_memos.popitem(last=False)
                    self.coordinate_count-=len(old);old.clear()
            return out
        self.nodes[value.uid] = evaluate
        return evaluate

    def _axis_hint(self, value, compute):
        """Retain verified compiler contiguous-group identities for remainders.

        A remainder can be opaque in a symbolic launch frame, even when HCU
        AxisInfo knows the low elements are consecutive. The two explicit
        hints describe a contiguous group's length and the divisibility of
        its first element (not of every element). Never infer the integer
        group base or extrapolate a hint onto another coordinate group.
        """
        op = value.producer
        if (op is None or op.opcode not in ('arith.remsi', 'arith.remui')
                or value.uid in self.eval.bindings or not value.typ.shape):
            return compute
        rank = len(value.typ.shape)
        contig, divisor = (op.attrs.get(key) for key in ('tt.contiguity', 'tt.divisibility'))
        if type(contig) is int: contig = (contig,) * rank
        if type(divisor) is int: divisor = (divisor,) * rank
        if not isinstance(contig, tuple) or not isinstance(divisor, tuple) or len(contig) != rank or len(divisor) != rank:
            return compute
        axes = [i for i, width in enumerate(contig) if width > 1]
        if len(axes) != 1:
            return compute
        axis = axes[0]
        width, multiple = contig[axis], divisor[axis]
        if (multiple < 1 or multiple & (multiple - 1) or width & (width - 1)
                or width > value.typ.shape[axis] or value.typ.shape[axis] % width):
            return compute

        def annotated(coordinate):
            delta = coordinate[axis] % width
            group = coordinate[:axis] + (coordinate[axis] - delta,) + coordinate[axis+1:]
            anchor = compute(group)
            literal = known(anchor)
            if literal is not None:
                return literal + delta
            # Embed the base expression's identity. Distinct compiler SSA
            # computations that prove the same base retain equality.
            return self.eval.opaque('axis-group-remainder', (anchor, multiple)).times(multiple).plus(delta)

        return annotated

    def _compile(self, value):
        e = self.eval
        binding = e.bindings.get(value.uid)
        if isinstance(binding, AffineBinding):
            captured = binding.source
            delta = binding.delta
            while isinstance(captured, AffineBinding):
                delta = delta+captured.delta if isinstance(delta,(int,float)) and isinstance(captured.delta,(int,float)) else expression(delta).plus(captured.delta)
                captured = captured.source
            source = analysis(captured.evaluator)
            def affine(c):
                item = source.evaluate(captured.value, c)
                if isinstance(item, Pointer):
                    return Pointer(item.base, item.offset.plus(delta), item.element_bytes, item.address_space)
                return expression(item).plus(delta)
            return affine
        if isinstance(binding, SSAValueBinding):
            if type(binding) is not SSAValueBinding:
                return binding.resolve
            source = analysis(binding.evaluator)
            return lambda c: source.evaluate(binding.value, c)
        if value.uid in e.bindings:
            return lambda c: e.evaluate(value, c)
        op = value.producer
        if op is None and value.initial is not None:
            if e.symbolic_runtime:
                return lambda c: self.atom(value, c) if runtime_dependent(value) else e.evaluate(value, c)
            initial = self.node(value.initial)
            return lambda c: initial(c)
        if op is None or op.opcode in ('arith.constant', 'tt.get_program_id', 'tt.get_num_programs', 'ttg.local_alloc'):
            return lambda c: e.evaluate(value, c)
        code = op.opcode
        if code == 'tt.reduce':
            from .ttgir_ir import singleton_reduction_axis
            axis = singleton_reduction_axis(op)
            if axis is not None:
                source = self.node(op.operands[value.result_index])
                return lambda c: source(c[:axis] + (0,) + c[axis:])
        if code == 'scf.while':
            return lambda c: e.evaluate(value, c)
        if code == 'scf.for' and e.static_memory is not None:
            from .ttgir_integer_loops import resolve, scalar_integer
            if scalar_integer(value):
                count, proof = e.loop_count(op)
                resolved = resolve(e, op, count, proof)
                if resolved is not None:
                    return lambda c: resolved.final[value.result_index]
        if code == 'tt.make_range':
            start = op.attrs.get('start', 0)
            return lambda c: start + c[0]
        if code in INTEGER_CASTS and op.operands:
            source = self.node(op.operands[0])
            return lambda c: e.integer_cast(value, c, source(c))
        if code in VIEWS and op.operands:
            source = self.node(op.operands[0])
            project = coordinate_map(value)
            return lambda c: source(project(c))
        if code == 'tt.join':
            sources = [self.node(v) for v in op.operands]
            return lambda c: sources[c[-1]](c[:-1])
        if code == 'tt.split':
            source = self.node(op.operands[0])
            return lambda c: source(c + (value.result_index,))
        if code in LOADS and runtime_dependent(value):
            # The address of a loaded payload is not needed to know its
            # numerical value is unavailable. Preserve broadcast/SSA identity
            # and a statically masked-off fallback without walking that DAG.
            index = 2 if code == 'hcug.buffer_load' else 1
            masked = code in ('tt.load', 'hcug.buffer_load') and len(op.operands) > index and op.operands[index].typ.element == 'i1'
            fallback=lambda c:self.atom(value,c)
            if masked:
                mask = self.node(op.operands[index])
                other = self.node(op.operands[index + 1]) if len(op.operands) > index + 1 else lambda c: 0
                fallback=lambda c:other(c) if known(mask(c))==0 else self.atom(value,c)
            if getattr(e,'static_memory',None) is not None and code in ('tt.load','hcug.buffer_load'):
                from ..static_memory import read_load
                def source_initialized(c):
                    result=read_load(e,value,c,self.evaluate)
                    return result if result is not None else fallback(c)
                return source_initialized
            return fallback
        if code == 'tt.addptr' and len(op.operands) == 2:
            pointer, offset = [self.node(v) for v in op.operands]
            def addptr(c):
                base, delta = pointer(c), offset(c)
                if isinstance(base, Pointer):
                    return Pointer(base.base, base.offset.plus(delta), base.element_bytes, base.address_space)
                return e.evaluate(value, c)
            return addptr
        if code == 'ttg.memdesc_index' and len(op.operands) == 2:
            descriptor, index = [self.node(v) for v in op.operands]
            def subview(c):
                desc = descriptor(())
                if not isinstance(desc, MemDesc):
                    return e.evaluate(value, c)
                delta = expression(index(())).times(math.prod(desc.shape[1:]) * desc.element_bytes)
                return MemDesc(desc.base, value.typ.shape, value.typ.layout, desc.element_bytes, desc.offset.plus(delta))
            return subview
        if code == 'tle.local_pointers' and len(op.operands) == 2:
            descriptor, index = [self.node(v) for v in op.operands]
            def local(c):
                desc = descriptor(())
                if not isinstance(desc, MemDesc):
                    return e.evaluate(value, c)
                offset = Expr(desc.offset.const // desc.element_bytes,
                              tuple((k, n // desc.element_bytes) for k, n in desc.offset.terms))
                return Pointer(desc.base, offset.plus(index(c)), desc.element_bytes, 3)
            return local
        if code == 'arith.select' and len(op.operands) == 3:
            if op.operands[1].uid==op.operands[2].uid:
                return self.node(op.operands[1])
            from .predicate_estimates import estimates
            from types import SimpleNamespace
            if not value.typ.pointer and runtime_dependent(value) and estimates(SimpleNamespace(eval=e)).necessarily_unavailable(value):
                return lambda c: self.atom(value,c)
            predicate, left, right = [self.node(v) for v in op.operands]
            def select(c):
                condition = known(predicate(c))
                if condition is not None:
                    return left(c) if condition else right(c)
                a, b = left(c), right(c)
                if a == b:
                    return a
                return self.atom(value, c) if runtime_dependent(value) else e.evaluate(value, c)
            return select
        if code == 'scf.if' and op.operands:
            condition = self.node(op.operands[0])
            alternatives = []
            for region in op.regions:
                terminator = next((o for o in reversed(region.operations) if o.opcode == 'scf.yield'), None)
                if terminator is None or value.result_index >= len(terminator.operands):
                    return lambda c: e.evaluate(value, c)
                alternatives.append(self.node(terminator.operands[value.result_index]))
            def branch(c):
                predicate = known(condition(c))
                if predicate is not None and len(alternatives) == 2:
                    return alternatives[0 if predicate else 1](c)
                values = [source(c) for source in alternatives]
                if values and all(v == values[0] for v in values[1:]):
                    return values[0]
                return self.atom(value, c) if runtime_dependent(value) else e.evaluate(value, c)
            return branch
        if code.startswith('arith.') and len(op.operands) == 2:
            runtime = runtime_dependent(value)
            if op.operands[0].uid==op.operands[1].uid:
                if code in ('arith.subi','arith.xori'):return lambda c: 0
                if code in ('arith.andi','arith.ori'):return self.node(op.operands[0])
            nonlinear=code not in ('arith.addi','arith.subi','arith.muli')
            # The compile-symbolic availability shortcut cannot see a
            # source-proven load in this concrete execution frame.
            if runtime and nonlinear and e.static_memory is None:
                from .predicate_estimates import estimates
                from types import SimpleNamespace
                unavailable=estimates(SimpleNamespace(eval=e)).necessarily_unavailable(value)
                preserve_quotient=False
                if code in ('arith.divsi','arith.divui','arith.shrsi','arith.shrui'):
                    y=e.compile_facts.get(op.operands[1],(0,)*len(op.operands[1].typ.shape)).exact
                    if type(y) is int:
                        divisor=(1<<y) if 'shr' in code and 0<=y<op.operands[0].typ.bits else y if 'shr' not in code else 0
                        fact=e.compile_facts.get(op.operands[0],(0,)*len(op.operands[0].typ.shape))
                        preserve_quotient=divisor>0 and divisor&(divisor-1)==0 and fact.modulus>=divisor
                # Two unavailable operands may still be equal through views.
                # Keep their structural comparison for x^x-style identities.
                may_cancel=code=='arith.xori' and all(runtime_dependent(v) for v in op.operands)
                if unavailable and not preserve_quotient and not may_cancel:
                    return lambda c: self.atom(value,c)
            left, right = [self.node(v) for v in op.operands]
            def binary(c):
                a, b = left(c), right(c)
                x, y = known(a), known(b)
                if x is not None and y is not None:
                    result = comparison_literal(op.attrs.get('predicate', 'eq'), x, y,integer_bits(op.operands[0].typ) if code=='arith.cmpi' else None) if code.startswith('arith.cmp') else binary_literal(code, x, y, integer_bits(value.typ))
                    if result is not None:
                        return result
                if code in ('arith.subi', 'arith.xori') and a == b:
                    return 0
                if code in ('arith.addi', 'arith.subi'):
                    return expression(a).plus(expression(b).times(-1 if code == 'arith.subi' else 1))
                if code == 'arith.muli':
                    if type(x) is int:
                        return expression(b).times(x)
                    if type(y) is int:
                        return expression(a).times(y)
                if code in ('arith.andi', 'arith.ori'):
                    if a == b:
                        return a
                    if code == 'arith.andi' and (x == 0 or y == 0):
                        return 0
                    if value.typ.element == 'i1':
                        if code == 'arith.ori' and (x == 1 or y == 1):
                            return 1
                        if x == (1 if code == 'arith.andi' else 0):
                            return b
                        if y == (1 if code == 'arith.andi' else 0):
                            return a
                # Keep the compiler's all-runtime quotient identity, e.g.
                # (iv+0)/32 == (iv+16)/32 for an iv divisible by 32.
                if code in ('arith.divsi', 'arith.divui', 'arith.shrsi', 'arith.shrui') and type(y) is int and isinstance(a, Expr):
                    divisor = (1 << y) if 'shr' in code and 0 <= y < op.operands[0].typ.bits else y if 'shr' not in code else 0
                    source_fact = e.compile_facts.get(op.operands[0], c)
                    nonnegative = code.endswith('ui') or source_fact.lower is not None and source_fact.lower >= 0
                    if divisor > 0 and divisor & (divisor - 1) == 0 and source_fact.modulus >= divisor and nonnegative:
                        aligned = a.plus(-(source_fact.residue % divisor))
                        return e.opaque(code + ':congruent', (op.operands[0].typ.bits, divisor, aligned))
                return self.atom(value, c) if runtime else e.evaluate(value, c)
            return binary
        if runtime_dependent(value) and not value.typ.pointer:
            # Unknown data transformations remain typed coordinate classes.
            # Unsupported operations retain their ordinary unknown-work Plan.
            return lambda c: self.atom(value, c)
        return lambda c: e.evaluate(value, c)


def analysis(evaluator):
    facts=frame_facts(evaluator)
    if facts.addresses is None:
        facts.addresses=AddressAnalysis(evaluator)
    return facts.addresses


def evaluate(evaluator, value, coordinate=()):
    if (evaluator.analysis_policy.get('runtime_data_estimates') and
            evaluator.analysis_policy.get('nonlinear_runtime_value_atoms')):
        return analysis(evaluator).evaluate(value, coordinate)
    return evaluator.evaluate(value, coordinate)
