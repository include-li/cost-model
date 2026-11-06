"""Estimate runtime predicates without constructing fictitious tensor values.

Known integer/shape expressions stay exact. Loaded data receives a probability
only when its value is unavailable; SSA view/broadcast identity retains shared
events across coordinates. This is an analysis prior, never a payload sample.
"""
from .ttgir_ir import known
from .runtime_estimates import runtime_dependent,coordinate_axes
from .scalar_literals import binary_literal,comparison_literal


VIEWS={'tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout',
       'tt.bitcast','arith.extsi','arith.extui','arith.trunci','arith.index_cast','arith.extf','arith.truncf'}
_MISSING=object()


def mapped_coordinate(value,coordinate):
    op=value.producer;source=op.operands[0];code=op.opcode
    if code in ('tt.splat','tt.broadcast'):
        return tuple(0 if n==1 else x for x,n in zip(coordinate,source.typ.shape)) if source.typ.shape else ()
    if code=='tt.expand_dims':
        axis=op.attrs.get('axis',0);return coordinate[:axis]+coordinate[axis+1:]
    if code=='tt.reshape':
        flat=0
        for x,n in zip(coordinate,value.typ.shape):flat=flat*n+x
        result=[]
        for n in reversed(source.typ.shape):result.append(flat%n);flat//=n
        return tuple(reversed(result))
    if code=='tt.trans':
        order=op.attrs.get('order',list(reversed(range(len(coordinate)))));result=[0]*len(coordinate)
        for i,axis in enumerate(order):result[axis]=coordinate[i]
        return tuple(result)
    return coordinate


class PredicateEstimates:
    def __init__(self,hardware):
        self.hw=hardware;self.probabilities={};self.identities={};self.literals={};self.active=set();self.unavailable_facts={}
        self.uniform_proofs={};self.uniform_unavailable={}
        self.compiled=True;self.literal_nodes={};self.probability_nodes={};self.activity_nodes={};self.compiling=set()

    def activity(self,value,coordinate=()):
        """Probability only where the consumer never reads event identity.

        Atomic expected-owner counts need no per-coordinate token DAG. Mixed
        probabilistic boolean children retain the full identity-aware path.
        This result is never a compiler literal or a numeric payload value.
        """
        if value is None:return 1.
        if not self.compiled:
            event=self._estimate_reference(value,coordinate);return event[0] if event is not None else None
        return self.activity_node(value)(coordinate)

    def activity_node(self,value):
        if value.uid in self.activity_nodes:return self.activity_nodes[value.uid]
        if ('activity',value.uid) in self.compiling:
            def existing(c):
                event=self.estimate(value,c);return event[0] if event is not None else None
            return existing
        self.compiling.add(('activity',value.uid))
        try:
            op=value.producer;e=self.hw.eval
            boolean=op is not None and op.opcode in ('arith.andi','arith.ori','arith.xori') and len(op.operands)==2
            view=op is not None and op.opcode in VIEWS and op.operands
            uniform,literal=self.uniform_literal(value)
            if uniform and literal is not None:node=lambda c:float(bool(literal))
            elif uniform and literal is None and not boolean and not view and e.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                probability=float(e.analysis_policy.get('unknown_predicate_probability',0.5));node=lambda c:probability
            else:
                literal_node=self.literal_node(value)
                if view:
                    source=self.activity_node(op.operands[0]);unknown=lambda c:source(mapped_coordinate(value,c))
                elif boolean:
                    left,right=[self.activity_node(v) for v in op.operands];code=op.opcode
                    def unknown(c):
                        a=left(c)
                        if a is not None and (code=='arith.andi' and a==0. or code=='arith.ori' and a==1.):return a
                        b=right(c)
                        if a is None or b is None:return None
                        if code=='arith.andi':
                            if a==1.:return b
                            if b==1.:return a
                            if b==0.:return b
                        elif code=='arith.ori':
                            if a==0.:return b
                            if b==0.:return a
                            if b==1.:return b
                        event=self.estimate(value,c)
                        return event[0] if event is not None else None
                elif e.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                    probability=float(e.analysis_policy.get('unknown_predicate_probability',0.5));unknown=lambda c:probability
                else:unknown=lambda c:None
                def compute(c):
                    known=literal_node(c)
                    return float(bool(known)) if known is not None else unknown(c)
                node=self._coordinate_node(value,compute)
            self.activity_nodes[value.uid]=node;return node
        finally:self.compiling.remove(('activity',value.uid))

    def _coordinate_node(self,value,compute,integer_facts=False):
        """Compile the coordinate projection and memo once per SSA/frame."""
        evaluator=self.hw.eval;rank=len(value.typ.shape)
        axes=tuple(sorted(coordinate_axes(value,evaluator.program)))
        from .runtime_facts import SSAValueBinding
        if isinstance(evaluator.bindings.get(value.uid),SSAValueBinding):axes=tuple(range(rank))
        memo={};active=set();zero=(0,)*rank
        facts=evaluator.compile_facts
        def run(coordinate):
            coordinate=tuple(coordinate) if rank else ()
            if len(coordinate)!=rank:coordinate=zero
            key=tuple(coordinate[d] for d in axes)
            cached=memo.get(key,_MISSING)
            if cached is not _MISSING:return cached
            if key in active:return None
            active.add(key)
            try:
                exact=facts.get(value,coordinate).exact if integer_facts else None
                answer=exact if exact is not None else compute(coordinate)
                memo[key]=answer;return answer
            finally:active.remove(key)
        return run

    def literal_node(self,value):
        if value.uid in self.literal_nodes:return self.literal_nodes[value.uid]
        if ('literal',value.uid) in self.compiling:return lambda c:self._literal_reference(value,c)
        self.compiling.add(('literal',value.uid))
        try:
            if self._uniform_unavailable(value):
                exact=self.hw.eval.compile_facts.get(value,(0,)*len(value.typ.shape)).exact if value.typ.element.startswith('i') else None
                node=lambda coordinate:exact
                self.uniform_proofs[value.uid]=(True,exact);self.literal_nodes[value.uid]=node
                return node
            compute,integer_facts=self._compile_literal(value)
            node=self._coordinate_node(value,compute,integer_facts)
            self.literal_nodes[value.uid]=node;return node
        finally:self.compiling.remove(('literal',value.uid))

    def _compile_literal(self,value):
        e=self.hw.eval;op=value.producer
        if value.uid in e.bindings:
            from .runtime_facts import SSAValueBinding,AffineBinding
            source=e.bindings[value.uid];delta=0
            if isinstance(source,SSAValueBinding):
                while isinstance(source,AffineBinding):delta+=source.delta;source=source.source
                def bound(c):
                    literal=evaluator_estimates(source.evaluator).literal(source.value,c)
                    return None if literal is None else literal+delta
                return bound,False
            return lambda c:known(source),False
        if not runtime_dependent(value):return lambda c:known(e.evaluate(value,c)),False
        integer=value.typ.element.startswith('i')
        if self.necessarily_unavailable(value):return lambda c:None,integer
        if op is None:return lambda c:None,integer
        code=op.opcode;args=op.operands
        if code in VIEWS and args:
            source=self.literal_node(args[0]);return lambda c:source(mapped_coordinate(value,c)),integer
        if code in ('tt.load','hcug.buffer_load'):
            index=2 if code=='hcug.buffer_load' else 1
            if len(args)>index and args[index].typ.element=='i1':
                mask=self.literal_node(args[index]);other=self.literal_node(args[index+1]) if len(args)>index+1 else lambda c:0
                return lambda c:other(c) if mask(c)==0 else None,integer
            return lambda c:None,integer
        if code=='arith.select' and len(args)==3:
            predicate,left,right=[self.literal_node(v) for v in args]
            def select(c):
                condition=predicate(c)
                if condition is not None:return left(c) if condition else right(c)
                a=left(c)
                return a if a is not None and a==right(c) else None
            return select,integer
        if code=='scf.if' and args:
            predicate=self.literal_node(args[0]);alternatives=[]
            for branch in op.regions:
                term=next((o for o in reversed(branch.operations) if o.opcode=='scf.yield'),None)
                alternatives.append(self.literal_node(term.operands[value.result_index]) if term and value.result_index<len(term.operands) else lambda c:None)
            def branch(c):
                condition=predicate(())
                choices=alternatives if condition is None else alternatives[0:1] if condition else alternatives[1:2]
                values=[choice(c) for choice in choices]
                return values[0] if values and values[0] is not None and all(v==values[0] for v in values[1:]) else None
            return branch,integer
        if code.startswith(('arith.','math.')) and len(args)==2:
            left,right=[self.literal_node(v) for v in args]
            if code in ('arith.subi','arith.xori') and args[0].uid==args[1].uid:return lambda c:0,integer
            if value.typ.element=='i1' and code in ('arith.andi','arith.ori','arith.xori'):
                def boolean(c):
                    a=left(c)
                    if code=='arith.andi' and a==0:return 0
                    if code=='arith.ori' and a==1:return 1
                    b=right(c)
                    if code=='arith.andi' and b==0:return 0
                    if code=='arith.ori' and b==1:return 1
                    if a is None or b is None:return None
                    return int(bool(a) and bool(b)) if code=='arith.andi' else int(bool(a) or bool(b)) if code=='arith.ori' else int(bool(a)!=bool(b))
                return boolean,integer
            predicate=op.attrs.get('predicate','eq')
            def binary(c):
                a,b=left(c),right(c)
                if integer and code in ('arith.muli','arith.andi') and (a==0 or b==0):return 0
                if a is None or b is None:return None
                return comparison_literal(predicate,a,b) if code.startswith('arith.cmp') else binary_literal(code,a,b)
            return binary,integer
        return lambda c:None,integer

    def literal(self,value,coordinate):
        if not self.compiled:return self._literal_reference(value,coordinate)
        return self.literal_node(value)(coordinate)

    def probability_node(self,value):
        if value.uid in self.probability_nodes:return self.probability_nodes[value.uid]
        if ('probability',value.uid) in self.compiling:return lambda c:self._estimate_reference(value,c)
        self.compiling.add(('probability',value.uid))
        try:
            literal=self.literal_node(value);op=value.producer
            if op and op.opcode in VIEWS and op.operands:
                source=self.probability_node(op.operands[0]);unknown=lambda c:source(mapped_coordinate(value,c))
            elif op and op.opcode in ('arith.andi','arith.ori','arith.xori') and len(op.operands)==2:
                left,right=[self.probability_node(v) for v in op.operands];code=op.opcode
                def unknown(c):
                    a=left(c)
                    if a is not None and (code=='arith.andi' and a[0]==0. or code=='arith.ori' and a[0]==1.):return a
                    b=right(c)
                    if a is None or b is None:return None
                    if a[1]==b[1]:return (0.,('constant',False)) if code=='arith.xori' else a
                    if code=='arith.andi':return b if a[0]==1. else a if b[0]==1. or a[0]==0. else b if b[0]==0. else (a[0]*b[0],('and',a[1],b[1]))
                    if code=='arith.ori':return b if a[0]==0. else a if b[0]==0. or a[0]==1. else b if b[0]==1. else (a[0]+b[0]-a[0]*b[0],('or',a[1],b[1]))
                    return a[0]*(1-b[0])+(1-a[0])*b[0],('xor',a[1],b[1])
            elif self.hw.eval.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                probability=float(self.hw.eval.analysis_policy.get('unknown_predicate_probability',0.5))
                prefix=('runtime-predicate',op.opcode if op else 'binding',repr(op.attrs) if op else '')
                operands=tuple(op.operands) if op else (value,)
                unknown=lambda c:(probability,(*prefix,tuple(self.identity(v,c) for v in operands)))
            else:unknown=lambda c:None
            def compute(c):
                known=literal(c)
                return (float(bool(known)),('constant',bool(known))) if known is not None else unknown(c)
            node=self._coordinate_node(value,compute)
            self.probability_nodes[value.uid]=node;return node
        finally:self.compiling.remove(('probability',value.uid))

    def estimate(self,value,coordinate=()):
        if value is None:return 1.,('constant',True)
        if not self.compiled:return self._estimate_reference(value,coordinate)
        return self.probability_node(value)(coordinate)

    def _uniform_unavailable(self,value):
        """Does the existing literal proof fail identically at all coordinates?

        The payload can vary while its integer proof does not. An unknown
        comparison of loaded numbers is a common example. Integer facts
        still take precedence: x % 1 and x & 0 remain exactly zero. Masked
        loads with coordinate-dependent fallbacks cannot use this shortcut.
        """
        if value.uid in self.uniform_unavailable:return self.uniform_unavailable[value.uid]
        evaluator=self.hw.eval
        answer=False
        if value.uid not in evaluator.bindings and runtime_dependent(value):
            integer=value.typ.element.startswith('i')
            op=value.producer
            signed_order=(op is not None and op.opcode=='arith.cmpi' and len(op.operands)==2 and op.operands[0].uid!=op.operands[1].uid
                          and op.attrs.get('predicate') in ('slt','sle','sgt','sge')
                          and any(evaluator.compile_facts.no_coordinate_bounds(v) for v in op.operands))
            if not integer or not evaluator.compile_facts.fact_axes(value) or signed_order:
                answer=self.necessarily_unavailable(value)
        self.uniform_unavailable[value.uid]=answer
        return answer

    def uniform_literal(self,value):
        """Return (proved coordinate invariant, literal or unavailable).

        Unavailable never means a particular runtime branch. This certificate
        only permits reusing a failed constant proof, retaining runtime work.
        """
        if value.uid in self.uniform_proofs:return self.uniform_proofs[value.uid]
        evaluator=self.hw.eval;coordinate=(0,)*len(value.typ.shape)
        exact=None
        if value.uid not in evaluator.bindings and value.typ.element.startswith('i') and not evaluator.compile_facts.fact_axes(value):
            exact=evaluator.compile_facts.get(value,coordinate).exact
        if exact is not None:answer=True,exact
        elif self._uniform_unavailable(value):
            literal=evaluator.compile_facts.get(value,coordinate).exact if value.typ.element.startswith('i') else None
            answer=True,literal
        elif not coordinate_axes(value,evaluator.program):
            # Non-scalar SSA bindings may have their own coordinate function.
            binding=evaluator.bindings.get(value.uid)
            answer=(False,None) if value.typ.shape and value.uid in evaluator.bindings and type(binding) not in (int,float,bool) else (True,self.literal(value,coordinate))
        else:answer=False,None
        self.uniform_proofs[value.uid]=answer
        return answer

    def necessarily_unavailable(self,value,active=None):
        """A literal-proof cut, not a guess of the unavailable numeric value."""
        if value.uid in self.hw.eval.bindings:return False
        if value.uid in self.unavailable_facts:return self.unavailable_facts[value.uid]
        active=set() if active is None else active
        if value.uid in active:return False
        active.add(value.uid);op=value.producer;answer=False
        if op and op.opcode in ('tt.load','hcug.buffer_load','ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw'):
            if op.opcode in ('ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw'):answer=True
            else:
                index=2 if op.opcode=='hcug.buffer_load' else 1
                answer=len(op.operands)<=index or op.operands[index].typ.element!='i1'
                if not answer:
                    mask=op.operands[index]
                    if not coordinate_axes(mask,self.hw.eval.program):
                        answer=self.hw.eval.compile_facts.get(mask,(0,)*len(mask.typ.shape)).exact==1
        elif op and op.opcode in VIEWS and op.operands:
            answer=self.necessarily_unavailable(op.operands[0],active)
        elif op and op.opcode=='arith.select' and len(op.operands)==3:
            answer=all(self.necessarily_unavailable(v,active) for v in op.operands[1:])
        elif op and op.opcode.startswith(('arith.','math.')):
            if op.opcode not in ('arith.subi','arith.xori') or len(op.operands)!=2 or op.operands[0].uid!=op.operands[1].uid:
                answer=any(self.necessarily_unavailable(operand,active) for operand in op.operands)
                if answer and op.opcode in ('arith.muli','arith.andi','arith.ori'):
                    # An available operand may annihilate an unknown one at
                    # some coordinates. Only a uniform non-forcing literal
                    # permits this whole-DAG unavailability certificate.
                    for operand in op.operands:
                        if self.necessarily_unavailable(operand,active):continue
                        literal=None if coordinate_axes(operand,self.hw.eval.program) else self.literal(operand,(0,)*len(operand.typ.shape))
                        if literal is None or op.opcode in ('arith.muli','arith.andi') and literal==0 or op.opcode=='arith.ori' and (literal==-1 or value.typ.element=='i1' and literal==1):
                            answer=False;break
        active.remove(value.uid);self.unavailable_facts[value.uid]=answer
        return answer

    def _literal_reference(self,value,coordinate):
        coordinate=tuple(coordinate) if value.typ.shape else ()
        if len(coordinate)!=len(value.typ.shape):coordinate=(0,)*len(value.typ.shape)
        uniform=self.uniform_proofs.get(value.uid)
        if uniform is not None and uniform[0]:return uniform[1]
        if self._uniform_unavailable(value):
            answer=self.hw.eval.compile_facts.get(value,coordinate).exact if value.typ.element.startswith('i') else None
            self.uniform_proofs[value.uid]=(True,answer)
            return answer
        axes=coordinate_axes(value,self.hw.eval.program)
        key=value.uid,tuple(coordinate[i] for i in sorted(axes))
        if key in self.literals:return self.literals[key]
        if ('literal',key) in self.active:return None
        self.active.add(('literal',key));answer=None
        try:
            op=value.producer
            binding=self.hw.eval.bindings.get(value.uid)
            bound_literal=type(binding) in (int,float,bool) or (hasattr(binding,'value') and not runtime_dependent(binding.value))
            if value.uid in self.hw.eval.bindings:
                from .runtime_facts import AffineBinding,SSAValueBinding
                if isinstance(binding,SSAValueBinding):
                    source=binding;delta=0
                    while isinstance(source,AffineBinding):delta+=source.delta;source=source.source
                    literal=evaluator_estimates(source.evaluator).literal(source.value,coordinate)
                    answer=None if literal is None else literal+delta
                else:answer=known(binding)
                self.literals[key]=answer
                return answer
            elif not runtime_dependent(value) or bound_literal:
                answer=known(self.hw.eval.evaluate(value,coordinate))
                self.literals[key]=answer
                return answer
            exact=self.hw.eval.compile_facts.get(value,coordinate).exact if value.typ.element.startswith('i') else None
            if exact is not None:
                self.literals[key]=exact
                return exact
            if self.necessarily_unavailable(value):answer=None
            elif op and op.opcode in VIEWS and op.operands:
                answer=self.literal(op.operands[0],mapped_coordinate(value,coordinate))
            elif op and op.opcode in ('tt.load','hcug.buffer_load'):
                index=2 if op.opcode=='hcug.buffer_load' else 1
                if len(op.operands)>index and op.operands[index].typ.element=='i1':
                    condition=self.literal(op.operands[index],coordinate)
                    if condition==0:
                        answer=self.literal(op.operands[index+1],coordinate) if len(op.operands)>index+1 else 0
            elif op and op.opcode=='arith.select':
                condition=self.literal(op.operands[0],coordinate)
                if condition is not None:
                    answer=self.literal(op.operands[1 if condition else 2],coordinate)
                else:
                    alternatives=[self.literal(v,coordinate) for v in op.operands[1:]]
                    if alternatives and alternatives[0] is not None and all(v==alternatives[0] for v in alternatives[1:]):answer=alternatives[0]
            elif op and op.opcode=='scf.if' and op.operands:
                condition=self.literal(op.operands[0],())
                branches=op.regions if condition is None else op.regions[0:1] if condition else op.regions[1:2]
                alternatives=[]
                for branch in branches:
                    term=next((o for o in reversed(branch.operations) if o.opcode=='scf.yield'),None)
                    alternatives.append(self.literal(term.operands[value.result_index],coordinate) if term and value.result_index<len(term.operands) else None)
                if alternatives and alternatives[0] is not None and all(v==alternatives[0] for v in alternatives[1:]):answer=alternatives[0]
            elif op and value.typ.element=='i1' and op.opcode in ('arith.andi','arith.ori','arith.xori'):
                a=self.literal(op.operands[0],coordinate)
                if op.opcode=='arith.andi' and a==0:answer=0
                elif op.opcode=='arith.ori' and a==1:answer=1
                else:
                    b=self.literal(op.operands[1],coordinate)
                    if op.opcode=='arith.andi' and b==0:answer=0
                    elif op.opcode=='arith.ori' and b==1:answer=1
                    elif a is not None and b is not None:
                        answer=int(bool(a) and bool(b)) if op.opcode=='arith.andi' else int(bool(a) or bool(b)) if op.opcode=='arith.ori' else int(bool(a)!=bool(b))
            elif op and op.opcode.startswith(('arith.','math.')) and op.operands:
                operands=[self.literal(v,coordinate) for v in op.operands]
                if len(operands)==2:
                    if value.typ.element.startswith('i') and op.opcode in ('arith.muli','arith.andi') and 0 in operands:answer=0
                    elif op.opcode in ('arith.subi','arith.xori') and op.operands[0].uid==op.operands[1].uid:answer=0
                    elif all(v is not None for v in operands):
                        answer=comparison_literal(op.attrs.get('predicate','eq'),*operands) if op.opcode.startswith('arith.cmp') else binary_literal(op.opcode,*operands)
            self.literals[key]=answer
            return answer
        finally:self.active.remove(('literal',key))

    def identity(self,value,coordinate):
        coordinate=tuple(coordinate) if value.typ.shape else ()
        if len(coordinate)!=len(value.typ.shape):coordinate=(0,)*len(value.typ.shape)
        axes=coordinate_axes(value,self.hw.eval.program)
        coordinate=tuple(x if i in axes else 0 for i,x in enumerate(coordinate))
        key=value.uid,coordinate
        if key in self.identities:return self.identities[key]
        op=value.producer
        if op and op.opcode in VIEWS and op.operands:
            answer=self.identity(op.operands[0],mapped_coordinate(value,coordinate))
        else:answer=('ssa-coordinate',value.uid,coordinate)
        self.identities[key]=answer;return answer

    def _estimate_reference(self,value,coordinate=()):
        if value is None:return 1.,('constant',True)
        coordinate=tuple(coordinate) if value.typ.shape else ()
        if len(coordinate)!=len(value.typ.shape):coordinate=(0,)*len(value.typ.shape)
        axes=coordinate_axes(value,self.hw.eval.program)
        key=value.uid,tuple(coordinate[i] for i in sorted(axes))
        if key in self.probabilities:return self.probabilities[key]
        if ('probability',key) in self.active:return None
        self.active.add(('probability',key));answer=None
        try:
            literal=self.literal(value,coordinate)
            if literal is not None:answer=float(bool(literal)),('constant',bool(literal))
            else:
                op=value.producer
                if op and op.opcode in VIEWS and op.operands:
                    answer=self.estimate(op.operands[0],mapped_coordinate(value,coordinate))
                elif op and op.opcode in ('arith.andi','arith.ori','arith.xori') and len(op.operands)==2:
                    a=self.estimate(op.operands[0],coordinate)
                    # Avoid even visiting a data DAG on an excluded shape lane.
                    if a is not None and op.opcode=='arith.andi' and a[0]==0.:answer=a
                    elif a is not None and op.opcode=='arith.ori' and a[0]==1.:answer=a
                    else:
                        b=self.estimate(op.operands[1],coordinate)
                        if a is not None and b is not None:
                            if a[1]==b[1]:answer=(0.,('constant',False)) if op.opcode=='arith.xori' else a
                            elif op.opcode=='arith.andi':
                                answer=b if a[0]==1. else a if b[0]==1. or a[0]==0. else b if b[0]==0. else (a[0]*b[0],('and',a[1],b[1]))
                            elif op.opcode=='arith.ori':
                                answer=b if a[0]==0. else a if b[0]==0. or a[0]==1. else b if b[0]==1. else (a[0]+b[0]-a[0]*b[0],('or',a[1],b[1]))
                            else:answer=(a[0]*(1-b[0])+(1-a[0])*b[0],('xor',a[1],b[1]))
                elif self.hw.eval.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                    # Comparison operands use view-normalized identities, so
                    # broadcasting one loaded k to many columns is one event.
                    operands=tuple(self.identity(v,coordinate) for v in op.operands) if op else (self.identity(value,coordinate),)
                    token=('runtime-predicate',op.opcode if op else 'binding',repr(op.attrs) if op else '',operands)
                    answer=float(self.hw.eval.analysis_policy.get('unknown_predicate_probability',0.5)),token
            self.probabilities[key]=answer;return answer
        finally:self.active.remove(('probability',key))


def evaluator_estimates(evaluator):
    frame=(evaluator.bindings.version,evaluator.sizes.version,evaluator.evaluation_epoch,evaluator.pid,evaluator.grid)
    cached=getattr(evaluator,'predicate_estimates',None)
    if cached is None or cached[0]!=frame:
        from types import SimpleNamespace
        cached=(frame,PredicateEstimates(SimpleNamespace(eval=evaluator)));evaluator.predicate_estimates=cached
    return cached[1]


def estimates(hardware):
    return evaluator_estimates(hardware.eval)


def compile_literal(evaluator,value,coordinate=()):
    """Ask for a constant, without numerically expanding unavailable data."""
    if evaluator.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
        return evaluator_estimates(evaluator).literal(value,coordinate)
    return known(evaluator.evaluate(value,coordinate))


def uniform_compile_literal(evaluator,value):
    if evaluator.analysis_policy.get('runtime_data_estimates'):
        return evaluator_estimates(evaluator).uniform_literal(value)
    if not coordinate_axes(value,evaluator.program):
        return True,compile_literal(evaluator,value,(0,)*len(value.typ.shape))
    return False,None


def compile_identity(evaluator,value,coordinate=(),active=None):
    """All-runtime SSA equality for vector masks; no instance specialization."""
    coordinate=tuple(coordinate) if value.typ.shape else ()
    if len(coordinate)!=len(value.typ.shape):coordinate=(0,)*len(value.typ.shape)
    if evaluator.analysis_policy.get('runtime_data_estimates'):
        axes=coordinate_axes(value,evaluator.program)
        coordinate=tuple(x if i in axes else 0 for i,x in enumerate(coordinate))
    key=value.uid,coordinate
    cache=getattr(evaluator,'predicate_identity_cache',None)
    if cache is None:cache={};evaluator.predicate_identity_cache=cache
    if key in cache:return cache[key]
    active=set() if active is None else active
    if key in active:return ('cycle-component',value.uid,coordinate)
    active.add(key)
    try:
        op=value.producer
        exact=evaluator.compile_facts.get(value,coordinate).exact if value.typ.element.startswith('i') else None
        if exact is not None:answer=('integer',value.typ.element,exact)
        elif op and op.opcode in VIEWS and op.operands:
            answer=compile_identity(evaluator,op.operands[0],mapped_coordinate(value,coordinate),active)
        elif op and op.opcode=='arith.constant':
            literal=op.attrs.get('literal','')
            answer=('literal',value.typ.element,literal,coordinate if '[' in literal else ())
        elif runtime_dependent(value):
            # A sufficient equality certificate, not a numerical data DAG.
            # SSA/view/broadcast equality and exact integer facts suffice for
            # the common data masks. Unproved equality remains conservative.
            axes=coordinate_axes(value,evaluator.program)
            answer=('runtime-ssa-component',value.uid,tuple(coordinate[i] for i in sorted(axes)))
        elif op and op.opcode.startswith(('arith.','math.')) and op.operands:
            answer=(op.uid,op.opcode,repr(op.attrs),tuple(compile_identity(evaluator,v,coordinate,active) for v in op.operands))
        else:answer=('ssa-component',value.uid,coordinate)
        if len(cache)<65536:cache[key]=answer
        return answer
    finally:active.remove(key)
