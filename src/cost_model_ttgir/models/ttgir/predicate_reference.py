"""Independent slow predicate semantics for differential checks and cycles."""
from .ttgir_ir import known
from .runtime_estimates import runtime_dependent, coordinate_axes
from .coordinate_maps import VIEWS, mapped_coordinate
from .scalar_literals import INTEGER_CASTS, binary_literal, cast_literal, comparison_literal, integer_bits


class PredicateReference:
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
                    from .predicate_estimates import evaluator_estimates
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
            elif op and op.opcode in INTEGER_CASTS and op.operands:
                source = op.operands[0]
                answer = cast_literal(op.opcode, self.literal(source, coordinate),
                                      integer_bits(source.typ), integer_bits(value.typ))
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
                        if op.opcode.startswith('arith.cmp'):
                            bits = integer_bits(op.operands[0].typ) if op.opcode == 'arith.cmpi' else None
                            answer = comparison_literal(op.attrs.get('predicate', 'eq'), *operands, bits)
                        else:
                            answer = binary_literal(op.opcode, *operands, integer_bits(value.typ))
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
        if key in self.supports:return self.supports[key]
        if ('support',key) in self.active:return None
        self.active.add(('support',key));answer=None
        try:
            literal=self.literal(value,coordinate)
            if literal is not None:answer=float(bool(literal)),('constant',bool(literal))
            else:
                op=value.producer
                if op and op.opcode in VIEWS and op.operands:
                    answer=self.estimate(op.operands[0],mapped_coordinate(value,coordinate))
                elif op and op.opcode in ('arith.andi','arith.ori','arith.xori') and len(op.operands)==2:
                    from ..predicate_support import binary
                    answer=binary(op.opcode,self.estimate(op.operands[0],coordinate),
                                  self.estimate(op.operands[1],coordinate))
                elif self.hw.eval.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                    operands=tuple(self.identity(v,coordinate) for v in op.operands) if op else (self.identity(value,coordinate),)
                    token=('unavailable-predicate',op.opcode if op else 'binding',repr(op.attrs) if op else '',operands)
                    answer=1.,token
            self.supports[key]=answer;return answer
        finally:self.active.remove(('support',key))

