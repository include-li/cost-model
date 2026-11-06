"""Proof-keyed logical SSA facts shared across layout candidates.

Ownership and logical values are different domains. The evaluator and integer
facts operate on logical coordinates, NOT register/lane ownership. This module
requires identical UID-labelled, typed SSA/region graphs, operands, literals,
attributes, argument names/alignment and control. Only register layouts/warps
may differ. Memdesc graphs conservatively bind the entire layout registry.
No calibration, geometry, masks-in-a-runtime-context, schedules or scores are
shared here. Runtime values additionally bind sizes, pid and grid; any loop
binding/epoch bypasses reuse entirely. All values are immutable scalar facts.
"""
import hashlib
import re
from collections import OrderedDict,defaultdict,deque


def acyclic_fact_graph(program):
    """Do not memoize traversal-order approximations of carried SSA cycles."""
    flag=getattr(program,'fact_reuse_acyclic',None)
    if flag is None:
        flag=(not any(v.initial is not None for v in program.values.values())
              and not any(op.opcode in ('scf.for','scf.while') for op in program.operations))
        program.fact_reuse_acyclic=flag
    return flag


def pure_compile_graph(program):
    """Prove the unbound compile evaluator's SSA graph is acyclic.

    Region/block arguments are opaque variables and for/while results are
    opaque boundaries, not their initial values. If-results additionally read
    their yields. Runtime bound-value families remain governed by the stricter
    acyclic_fact_graph() admission rule.
    """
    cached=getattr(program,'pure_compile_graph_acyclic',None)
    if cached is not None:return cached
    values={v.uid:v for v in program.values.values()};pending={};users=defaultdict(list)
    for uid,value in values.items():
        op=value.producer;dependencies=set()
        if op is not None and op.opcode not in ('scf.for','scf.while'):
            dependencies.update(v.uid for v in op.operands if v is not None)
            if op.opcode=='scf.if':
                dependencies.update(v.uid for region in op.regions for term in region.operations
                                    if term.opcode=='scf.yield' for v in term.operands)
        if any(dependency not in values for dependency in dependencies):
            program.pure_compile_graph_acyclic=False;return False
        pending[uid]=len(dependencies)
        for dependency in dependencies:users[dependency].append(uid)
    queue=deque(uid for uid,count in pending.items() if not count);visited=0
    while queue:
        uid=queue.popleft();visited+=1
        for consumer in users[uid]:
            pending[consumer]-=1
            if not pending[consumer]:queue.append(consumer)
    program.pure_compile_graph_acyclic=visited==len(values)
    return program.pure_compile_graph_acyclic


def share_compile_analysis(program):
    policy=getattr(program,'analysis_policy',{})
    admitted=acyclic_fact_graph(program) or (policy.get('runtime_data_estimates') and policy.get('nonlinear_runtime_value_atoms'))
    return bool(admitted and pure_compile_graph(program))


def expression_key(program):
    def region_key(region):
        return (region.uid, tuple(v.uid for v in region.arguments),
                tuple(op.uid for op in region.operations),
                tuple((name, tuple(op.uid for op in ops)) for name, ops in region.blocks.items()),
                tuple(op.uid for op in region.terminators))
    values = tuple((v.uid, v.name, v.typ.shape, v.typ.element, v.typ.storage,
                    v.initial.uid if v.initial else None, v.argument,
                    v.result_index, v.alignment,
                    v.producer.uid if v.producer else None)
                   for v in program.values.values())
    operations = tuple((op.uid, op.opcode, re.sub(r'loc\(.*$', '', op.text),
                        tuple(v.uid for v in op.operands), tuple(v.uid for v in op.results),
                        op.attrs, op.block, tuple(region_key(r) for r in op.regions),
                        op.induction.uid if op.induction else None,
                        tuple(v.uid for v in op.loop_arguments),
                        tuple(v.uid if v else None for v in op.bounds)) for op in program.operations)
    memory_layouts = (tuple(program.layouts.aliases.items())
                      if any(v.typ.storage != 'register' for v in program.values.values()) else ())
    return hashlib.sha256(repr((program.target, values, operations,
                               region_key(program.root), memory_layouts)).encode()).hexdigest()


class ExpressionFacts:
    MAX_CONTEXTS = 8
    MAX_VALUES = 262144

    def __init__(self, key):
        self.key = key
        self.integer = {}
        self.demand = {}
        self.contexts = OrderedDict()
        self.hits = 0
        self.misses = 0

    def context(self, symbolic, sizes, pid, grid):
        key = ('symbolic',) if symbolic else ('bound', repr(sorted(sizes.items())), pid, grid)
        if key not in self.contexts:
            if len(self.contexts) >= self.MAX_CONTEXTS:
                self.contexts.popitem(last=False)
            self.contexts[key] = {}
        self.contexts.move_to_end(key)
        return self.contexts[key]


class LogicalFacts:
    """Only coordinate demand and integer proofs; no layout/value geometry."""
    def __init__(self):
        self.integer={}
        self.demand={}


def logical_fact_key(program):
    """Complete graph fields read by IntegerFacts and ElementDemand.

    These two analyses never read a layout, physical owner, memory swizzle,
    caller instance or calibrated cost. Loop graphs are legal because integer
    formals are conservative and demand uses an order-independent OR solver.
    Unlike expression_key this certificate cannot share numerical SSA values.
    """
    values=tuple((v.uid,v.name,v.typ.shape,v.typ.element,v.typ.storage,v.alignment,v.argument,
                  v.initial.uid if v.initial is not None else None,v.result_index,
                  v.producer.uid if v.producer is not None else None) for v in program.values.values())
    def region(region):
        return region.uid,tuple(v.uid for v in region.arguments),tuple(op.uid for op in region.operations)
    operations=tuple((op.uid,op.opcode,tuple(v.uid for v in op.operands),tuple(v.uid for v in op.results),
                      op.attrs,tuple(region(child) for child in op.regions),
                      op.induction.uid if op.induction is not None else None,
                      tuple(v.uid for v in op.loop_arguments),tuple(v.uid if v is not None else None for v in op.bounds))
                     for op in program.operations)
    return hashlib.sha256(repr((program.target,program.wave_size,region(program.root),values,operations)).encode()).hexdigest()


def physical_type_key(program,typ):
    """Resolve actual ownership and shared encodings, never alias spelling."""
    if typ.storage=='register':
        encoding=program.layouts.linear(typ.shape,typ.layout) if typ.shape else None
    else:
        def expand(text,active=()):
            def substitute(match):
                name=match.group()
                if name not in program.layouts.aliases:return name
                if name in active:raise ValueError('Cyclic physical layout alias')
                return expand(program.layouts.aliases[name],active+(name,))
            return re.sub(r'#[\w.]+',substitute,text)
        encoding=expand(typ.layout or '')
    return typ.shape,typ.element,typ.storage,encoding


def memory_fact_key(program):
    """Complete logical IR plus every shared-memory encoding.

    Only register ownership is omitted here; each consuming operation binds
    its resolved physical layout separately. SSA IDs, bounds, attributes,
    control/region structure, argument alignment and allocation identity stay
    in the proof. Different programs cannot match by shape or name alone.
    """
    cached=getattr(program,'memory_fact_identity',None)
    if cached is None:
        logical=getattr(program,'logical_fact_identity',None) or logical_fact_key(program)
        shared=tuple((v.uid,physical_type_key(program,v.typ)) for v in program.values.values() if v.typ.storage!='register')
        # Include block/terminator details used by scheduling, in addition to
        # the integer/demand graph's operands and structured region edges.
        regions=[]
        def visit(region):
            regions.append((region.uid,tuple((name,tuple(op.uid for op in ops)) for name,ops in region.blocks.items()),
                            tuple(op.uid for op in region.terminators)))
            for op in region.operations:
                for child in op.regions:visit(child)
        visit(program.root)
        cached=hashlib.sha256(repr((logical,shared,tuple(regions))).encode()).hexdigest()
        program.memory_fact_identity=cached
    return cached


def coordinate_constancy(hw, value, active=None):
    """Prove coordinate changes affect only an affine constant, or nothing.

    Return (affine_constant_only, coordinate_independent). Unknown nonlinear
    value identity is never treated as affine. This short-circuits exhaustive
    lane/wave checks ONLY where the symbolic evaluator's equality key has a
    structural proof, e.g. addptr(base, range + scalar). No sampling is used.
    """
    from .ttgir_ir import known, _number
    cache = getattr(hw.p, 'coordinate_constancy_proofs', None)
    if cache is None:
        cache = {}; hw.p.coordinate_constancy_proofs = cache
    if value.uid in cache:
        return cache[value.uid]
    if getattr(hw.p,'analysis_policy',{}).get('runtime_data_estimates'):
        from .runtime_estimates import coordinate_axes
        if not coordinate_axes(value,hw.p):
            cache[value.uid]=(True,True)
            return True,True
    active = set() if active is None else set(active)
    if value.uid in active:
        return False, False
    active.add(value.uid)
    op = value.producer
    result = (False, False)
    if op is None:
        result = (not value.typ.shape, not value.typ.shape)
    elif op.opcode == 'arith.constant':
        literal = op.attrs.get('literal', '')
        if literal.startswith('dense<'):
            literal = literal[6:].split('>', 1)[0]
        constant = _number(literal) is not None
        result = (constant, constant)
    elif op.opcode in ('tt.get_program_id', 'tt.get_num_programs'):
        result = True, True
    elif op.opcode == 'tt.make_range':
        result = True, False
    else:
        args = [coordinate_constancy(hw, v, active) for v in op.operands]
        independent = bool(args) and all(p[1] for p in args)
        code = op.opcode
        views = ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans',
                 'ttg.convert_layout','tt.bitcast','arith.extsi','arith.extui',
                 'arith.trunci','arith.index_cast','arith.extf','arith.truncf')
        if code in views and args:
            result = args[0]
        elif code in ('tt.addptr','arith.addi','arith.subi') and len(args) >= 2:
            result = all(p[0] for p in args), independent
        elif code == 'arith.muli' and len(args) == 2:
            from .predicate_estimates import compile_literal
            static = [p[1] and isinstance(compile_literal(hw.symbolic,v), (int, float))
                      for p, v in zip(args, op.operands)]
            result = (all(p[0] for p in args) and any(static), independent)
        elif code.startswith(('arith.', 'math.')) or code in ('tt.fp_to_fp', 'tt.clampf'):
            # Nonlinear scalar expressions are legal fixed symbolic bases,
            # but not affine functions of a varying logical coordinate.
            result = independent, independent
    cache[value.uid] = result
    return result


def coordinate_selection(hw, value, active=None):
    """Prove the symbolic selector is one constant OR unresolved everywhere.

    The latter is not 'true': it retains BOTH source value-path obligations.
    An affine operand with nonempty invariant symbolic terms is unknown at
    every coordinate, so a comparison cannot become a known bool in one lane.
    """
    from .ttgir_ir import known
    from .geometry import Expr
    if value is None:return True,1
    cache=getattr(hw.p,'coordinate_selection_proofs',None)
    if cache is None:cache={};hw.p.coordinate_selection_proofs=cache
    if value.uid in cache:return cache[value.uid]
    active=set() if active is None else set(active)
    if value.uid in active:return False,None
    active.add(value.uid)
    result=(False,None);affine,independent=coordinate_constancy(hw,value)
    if independent:
        from .predicate_estimates import compile_literal
        selected=compile_literal(hw.symbolic,value)
        if selected in (0,1,None):result=True,selected
    elif value.producer is not None:
        op=value.producer;code=op.opcode
        if code.startswith('arith.cmp'):
            for operand in op.operands:
                affine,_=coordinate_constancy(hw,operand)
                from .abstract_addresses import evaluate as structural_value
                expression=structural_value(hw.symbolic,operand)
                if affine and isinstance(expression,Expr) and expression.terms:
                    result=True,None;break
        elif code in ('arith.andi','arith.ori','arith.xori'):
            if any(coordinate_selection(hw,v,active)==(True,None) for v in op.operands):result=True,None
        elif code in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans',
                      'ttg.convert_layout','tt.bitcast','arith.extsi','arith.extui','arith.trunci','arith.index_cast') and op.operands:
            result=coordinate_selection(hw,op.operands[0],active)
    cache[value.uid]=result
    return result
