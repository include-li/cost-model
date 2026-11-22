"""Reuse an explicit data prior, not payload values or memory effects.

Alpha-renaming unavailable SSA classes preserves their incidence across both
pointer and predicate roots. Known bindings, shape arithmetic and masks remain
in the signature. An epoch change alone need not cause another lane-by-lane
evaluation of the same distribution of unavailable addresses.
"""
import hashlib

from .geometry import Expr
from .ttgir_ir import Pointer, MemDesc
from .runtime_facts import AffineBinding, SSAValueBinding
from .runtime_estimates import LOADS, runtime_dependent


class PriorSignature:
    def __init__(self,local_slice=False):
        self.local_slice=local_slice
        self.memo = {}
        self.affine_memo = {}
        self.active = set()
        self.variables = {}
        self.predicate_memo={};self.identity_memo={}

    def variable(self, key):
        return self.variables.setdefault(key, len(self.variables))

    def semantics(self,evaluator,value):
        op=value.producer;typ=value.typ
        from .expression_reuse import physical_type_key
        physical=physical_type_key(evaluator.program,typ) if typ.storage!='register' else None
        return (op.opcode if op else 'formal',tuple(sorted(op.attrs.items())) if op else (),
                typ.shape,typ.element,typ.storage,physical,value.result_index,value.alignment)

    def identity_scene(self,evaluator,value):
        """The exact coordinate event classes used by PredicateFacts.

        This describes predicate identity, not a numerical payload DAG. The
        current prior distinguishes SSA/view/broadcast events, rather than
        fitting the unknown operands' numerical joint distribution.
        """
        key=id(evaluator),value.uid
        if key in self.identity_memo:return self.identity_memo[key]
        from .predicate_estimates import VIEWS
        from .runtime_estimates import coordinate_axes
        from .abstract_addresses import analysis
        op=value.producer;axes=tuple(sorted(coordinate_axes(value,evaluator.program)))
        if op and op.opcode in VIEWS and op.operands:
            source=op.operands[0];inner=self.identity_scene(evaluator,source)
            mapped=op.opcode in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans')
            result=('mapped-event',op.opcode,value.typ.shape,source.typ.shape,axes,repr(sorted(op.attrs.items())),inner) if mapped else inner
        else:
            kind='load' if op and op.opcode in LOADS else 'node'
            identity=self.variable((kind,analysis(evaluator).context,value.uid))
            result='coordinate-event',identity,value.typ.shape,axes
        self.identity_memo[key]=result;return result

    def predicate_scene(self,evaluator,value,compiler=False):
        """Factor a proved unavailable predicate into the CURRENT prior law.

        Only globally failed literal proofs may discard their numerical DAG.
        Coordinate-dependent constants and all unresolved static inputs keep
        the complete slice. Boolean composition and view mappings are retained
        so identical events do not become independent Bernoulli trials.
        """
        if value is None:return ('unconditional',)
        key=id(evaluator),value.uid,compiler
        if key in self.predicate_memo:return self.predicate_memo[key]
        if ('predicate',key) in self.active:return None
        self.active.add(('predicate',key));result=None
        try:
            from .predicate_estimates import evaluator_estimates,VIEWS
            op=value.producer
            uniform,literal=evaluator_estimates(evaluator).uniform_literal(value)
            if uniform and literal is not None:result='known-predicate',bool(literal)
            elif op and op.opcode in ('arith.andi','arith.ori','arith.xori') and value.typ.element=='i1':
                children=tuple(self.predicate_scene(evaluator,v,compiler) for v in op.operands)
                result=None if None in children else (op.opcode,children)
            elif op and op.opcode in VIEWS and op.operands:
                child=self.predicate_scene(evaluator,op.operands[0],compiler)
                source=op.operands[0]
                result=None if child is None else child if op.opcode not in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans') else (
                    'mapped-predicate',op.opcode,value.typ.shape,source.typ.shape,repr(sorted(op.attrs.items())),child)
            elif (uniform and literal is None and runtime_dependent(value) and value.typ.element=='i1'
                  and op and op.opcode in ('arith.cmpi','arith.cmpf')):
                if compiler:
                    # With coordinate-invariant integer facts, a data compare
                    # can establish vector constancy only through its SSA/
                    # broadcast identity. Keep the numerical path otherwise.
                    if not evaluator.compile_facts.fact_axes(value):
                        result='unavailable-compiler-predicate',self.identity_scene(evaluator,value)
                else:
                    result=('runtime-predicate-law','feasible-outcomes',
                        op.opcode,repr(op.attrs),tuple(self.identity_scene(evaluator,v) for v in op.operands))
            if result is None:result=self.value(evaluator,value)
            self.predicate_memo[key]=result;return result
        finally:self.active.remove(('predicate',key))

    def expression(self, item):
        if type(item) in (int, float, bool, str, type(None)):
            return type(item).__name__, item
        if isinstance(item, Pointer):
            offset = self.expression(item.offset)
            return None if offset is None else ('pointer', item.base, item.element_bytes, item.address_space, offset)
        if isinstance(item, MemDesc):
            offset = self.expression(item.offset)
            return None if offset is None else ('descriptor', item.base, item.shape, item.layout, item.element_bytes, offset)
        if isinstance(item, Expr):
            terms = []
            for name, coefficient in item.terms:
                # Ordinary formals/static opaque operations do not become
                # runtime priors merely because their input is missing.
                symbol = ('data-variable', self.variable(('expression', name))) if name.startswith('runtime-data-address:') else ('static-symbol', name)
                terms.append((symbol, coefficient))
            return 'expression', item.const, tuple(terms)
        return None

    def value(self, evaluator, value):
        if value is None:
            return 'absent'
        key = id(evaluator), value.uid
        if key in self.memo:
            return self.memo[key]
        if key in self.active:
            return None
        self.active.add(key)
        try:
            bound = evaluator.bindings.get(value.uid)
            if isinstance(bound, AffineBinding):
                source = bound.source
                delta = bound.delta
                while isinstance(source, AffineBinding):
                    delta += source.delta
                    source = source.source
                inner = self.value(source.evaluator, source.value)
                form = None if inner is None else ('affine-binding', inner, delta)
            elif isinstance(bound, SSAValueBinding):
                inner = self.value(bound.evaluator, bound.value)
                form = None if inner is None else ('snapshot', inner)
            elif value.uid in evaluator.bindings:
                form = self.expression(bound)
            elif value.producer is None:
                if value.initial is not None and not evaluator.symbolic_runtime:
                    form = self.value(evaluator, value.initial)
                elif self.local_slice and value.uid in evaluator.compile_facts.induction:
                    from .abstract_addresses import analysis
                    loop=evaluator.compile_facts.induction[value.uid]
                    children=tuple(self.value(evaluator,v) for v in loop.bounds)
                    identity=self.variable(('induction',analysis(evaluator).context,value.uid))
                    form=None if None in children else ('induction',self.semantics(evaluator,value),identity,children)
                elif self.local_slice and value.initial is not None:
                    # Opaque carried tensors do not acquire their initial
                    # value. A cyclic/unsummarized slice retains full analysis.
                    form=None
                else:
                    form = self.expression(evaluator.evaluate(value, (0,) * len(value.typ.shape)))
                    if self.local_slice:form=('formal',self.semantics(evaluator,value),value.name,form)
            else:
                op = value.producer
                from .runtime_facts import interval
                mask_bound=interval(evaluator,value) if value.typ.element=='i1' else None
                if self.local_slice and op.opcode=='ttg.convert_layout' and op.operands and value.typ.shape==op.operands[0].typ.shape and value.typ.element==op.operands[0].typ.element:
                    # Logical coordinates do not change at a layout conversion.
                    # Ownership is bound by the consuming memory instruction.
                    token=self.value(evaluator,op.operands[0]);self.memo[key]=token;return token
                elif mask_bound in ((0,0),(1,1)):
                    form='known-predicate',mask_bound[0],value.typ.shape
                elif op.opcode in ('arith.constant', 'tt.get_program_id', 'tt.get_num_programs') and not value.typ.shape:
                    form = self.expression(evaluator.evaluate(value))
                elif op.opcode == 'ttg.local_alloc':
                    form = ('allocation',self.variable(('allocation',value.uid)),self.semantics(evaluator,value)) if self.local_slice else ('allocation',value.uid,value.typ.shape,value.typ.element,value.typ.layout)
                elif op.opcode in LOADS and runtime_dependent(value):
                    from .abstract_addresses import analysis
                    identity = self.variable(('load', analysis(evaluator).context, value.uid))
                    index = 2 if op.opcode == 'hcug.buffer_load' else 1
                    masked = op.opcode in ('tt.load', 'hcug.buffer_load') and len(op.operands) > index and op.operands[index].typ.element == 'i1'
                    children = [self.value(evaluator, v) for v in op.operands[index:]] if masked else []
                    if any(v is None for v in children):form=None
                    elif self.local_slice:
                        from .runtime_estimates import coordinate_axes
                        form=('unavailable-load',self.semantics(evaluator,value),tuple(sorted(coordinate_axes(value,evaluator.program))),identity,tuple(children))
                    else:form=('unavailable-load',value.uid,identity,tuple(children))
                else:
                    dependencies = list(op.operands)
                    if op.opcode in ('scf.if', 'scf.for', 'scf.while'):
                        dependencies.extend(v for region in op.regions for term in region.operations
                                            if term.opcode in ('scf.yield', 'scf.condition') for v in term.operands)
                    children = [self.value(evaluator, v) for v in dependencies]
                    if any(v is None for v in children):form=None
                    elif self.local_slice:
                        # The data abstraction can make a nonlinear SSA result
                        # its own unknown atom. Preserve same-versus-distinct
                        # occurrences even for textually identical operations.
                        from .abstract_addresses import analysis
                        identity=self.variable(('node',analysis(evaluator).context,value.uid))
                        form=('operation',self.semantics(evaluator,value),identity,tuple(children))
                    else:form=('operation',value.uid,tuple(children))
            token = None if form is None else hashlib.sha256(repr(form).encode()).digest()
            self.memo[key] = token
            return token
        finally:
            self.active.remove(key)

    def affine(self,evaluator,value):
        """Coordinate function plus a proved uniform additive translation.

        Nonlinear data stays a qualified prior node. Known multipliers change
        the coordinate function; only additive constants are factored out.
        """
        from .runtime_facts import uniform_integer,interval
        if value is None:return b'',0
        key=id(evaluator),value.uid
        if key in self.affine_memo:return self.affine_memo[key]
        if ('affine',key) in self.active:return None
        self.active.add(('affine',key));result=None
        def token(*items):return hashlib.sha256(repr(items).encode()).digest()
        def scale(form,n):return b'' if not n or not form else form if n==1 else token('scale',n,form)
        def add(a,b,sign=1):
            form=a[0] if not b[0] else scale(b[0],sign) if not a[0] else token('add',a[0],scale(b[0],sign))
            return form,a[1]+sign*b[1]
        try:
            bound=evaluator.bindings.get(value.uid)
            if isinstance(bound,AffineBinding):
                source = bound.source
                delta = bound.delta
                while isinstance(source, AffineBinding):
                    delta = Expr().plus(delta).plus(source.delta)
                    source = source.source
                inner = self.affine(source.evaluator, source.value)
                if inner is not None:
                    delta = Expr().plus(delta)
                    # Only the constant enters the alignment/line translation
                    # cache. A common induction atom is part of the address
                    # function, not a Python integer or a known alignment.
                    shift = self.expression(Expr(0, delta.terms)) if delta.terms else None
                    result = (token('iteration-shift', inner[0], shift) if shift else inner[0],
                              inner[1] + delta.const)
            elif isinstance(bound,SSAValueBinding):result=self.affine(bound.evaluator,bound.value)
            elif value.uid in evaluator.bindings and isinstance(bound,Pointer):
                form=self.expression(Expr(0,bound.offset.terms))
                result=token('pointer',bound.base,bound.element_bytes,bound.address_space,form),bound.offset.const
            elif value.uid in evaluator.bindings and isinstance(bound,Expr):
                result=token('expression',self.expression(Expr(0,bound.terms))),bound.const
            else:
                exact=uniform_integer(evaluator,value) if value.typ.element.startswith('i') and value.typ.storage=='register' else None
                if exact is not None:result=b'',exact
                else:
                    op=value.producer
                    if op is None and value.initial is not None and not evaluator.symbolic_runtime:
                        result=self.affine(evaluator,value.initial)
                    elif op is None and value.typ.pointer:
                        pointer=evaluator.evaluate(value)
                        result=token('base',pointer.base,pointer.element_bytes,pointer.address_space),pointer.offset.const
                    elif op and op.opcode in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout'):
                        inner=self.affine(evaluator,op.operands[0])
                        if inner is not None:
                            view=self.semantics(evaluator,value) if self.local_slice else value.uid
                            result=(inner[0] if self.local_slice and op.opcode=='ttg.convert_layout' else token('view',view,inner[0]) if inner[0] else b''),inner[1]
                    elif op and op.opcode in ('arith.addi','arith.subi','tt.addptr','arith.muli') and len(op.operands)==2:
                        a,b=[self.affine(evaluator,v) for v in op.operands]
                        if a is not None and b is not None:
                            if op.opcode=='arith.muli':
                                if not a[0]:result=scale(b[0],a[1]),a[1]*b[1]
                                elif not b[0]:result=scale(a[0],b[1]),b[1]*a[1]
                            else:result=add(a,b,-1 if op.opcode=='arith.subi' else 1)
                    elif op and op.opcode in ('arith.extsi','arith.extui','arith.trunci','arith.index_cast') and interval(evaluator,value) is not None:
                        inner=self.affine(evaluator,op.operands[0])
                        if inner is not None:result=(token('cast',self.semantics(evaluator,value) if self.local_slice else value.uid,inner[0]) if inner[0] else b''),inner[1]
                    if result is None:
                        opaque=self.value(evaluator,value)
                        if opaque is not None:result=token('opaque',opaque),0
            from .address_forms import AffineAddressForm
            result=AffineAddressForm(*result) if result is not None else None
            self.affine_memo[key]=result
            return result
        finally:self.active.remove(('affine',key))


def memory_prior(hw, op):
    policy = hw.eval.analysis_policy
    if not (policy.get('runtime_data_estimates') and policy.get('nonlinear_runtime_value_atoms')):
        return None,None
    if op.opcode not in ('tt.load', 'tt.store', 'tt.atomic_rmw', 'hcug.buffer_load', 'hcug.buffer_store', 'hcug.buffer_atomic_rmw'):
        return None,None
    typ, pointers, mask, _, atomic = hw._memory_spec(op)
    estimated=any(runtime_dependent(v) for v in (*pointers, mask) if v is not None)
    signature = PriorSignature(local_slice=True)
    origin=None;mode='structural'
    from .abstract_addresses import evaluate as structural_value
    sample=structural_value(hw.eval,pointers[0],(0,)*len(typ.shape))
    hw.memory_prior_base=sample.base if isinstance(sample,Pointer) else ''
    atomic_summary=False;domain=None
    if atomic and isinstance(sample,Pointer) and sample.address_space==3 and hasattr(hw.cal,'atomic_burst_contract'):
        from .runtime_atomics import runtime_routing,routing_domain
        if runtime_routing(hw,op,typ,pointers,mask):
            domain=routing_domain(hw,pointers,sample)
    if domain is not None:
        allocation,support,proof=domain
        # This key is admissible ONLY for a successful disclosed routing
        # summary. Its law reads the known domain and active-owner counts,
        # not the unavailable numerical address producer DAG.
        roots=[('atomic-routing-domain',allocation,support,repr(sorted(proof.items())))]
        atomic_summary=True
    else:
        forms=[signature.affine(hw.eval,value) for value in pointers] if isinstance(sample,Pointer) and sample.address_space!=3 and not atomic else []
        if forms and all(form is not None for form in forms):
            roots=[form[0] for form in forms]
            origin=sum(form[1] for form in forms)*typ.bytes
            mode='aligned-global-translation',origin%64
        else:roots=[signature.value(hw.eval,value) for value in pointers]
    roots.append(signature.predicate_scene(hw.eval,mask))
    # A bound-true predicate can still require compiler offset predication.
    roots.append(signature.predicate_scene(hw.symbolic,mask,compiler=True))
    if any(root is None for root in roots):
        return None,None
    from .expression_reuse import physical_type_key
    allocation_base='shared-allocation' if isinstance(sample,Pointer) and sample.address_space==3 else sample.base if isinstance(sample,Pointer) else None
    argument=hw.arguments.get(sample.base) if isinstance(sample,Pointer) else None
    base_alignment=argument.alignment if argument is not None else 1
    return_used=any(hw.uses[v.uid] for v in op.results) if atomic else False
    from .scalar_memory import load_form
    form = load_form(hw, op, typ) if isinstance(sample, Pointer) and sample.address_space == 1 else None
    key=('runtime-atomic-summary-only' if atomic_summary else 'runtime-memory-prior' if estimated else 'exact-memory-facts',
         'memory-slice-and-predicate-law.v3',op.opcode,repr(sorted(op.attrs.items())),allocation_base,base_alignment,return_used,form,mode,tuple(roots),
         physical_type_key(hw.p,typ),(hw.p.target,hw.p.wave_size,hw.p.warps),
         tuple(sorted(policy.items())),repr(hw.instance),hw.eval.grid,bool(getattr(hw,'runtime_data_control',False)))
    return key,origin


def memory_key(hw,op):
    return memory_prior(hw,op)[0]


# Certificates carry the admission domain separately from the opaque cache key.
# This keeps exact geometry and disclosed priors from sharing implicit tuple tags.
from collections import namedtuple


MemoryCertificate = namedtuple('MemoryCertificate', 'key origin base approximate atomic_summary_only')

def memory_certificate(hw,op):
    key,origin=memory_prior(hw,op)
    if key is None:return None
    domain=key[0]
    return MemoryCertificate(key,origin,hw.memory_prior_base,
        domain in ('runtime-memory-prior','runtime-atomic-summary-only'),
        domain=='runtime-atomic-summary-only')
