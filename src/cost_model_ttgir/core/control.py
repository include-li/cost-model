"""Reachable source control and affine loop frames, without payload evaluation."""
from dataclasses import dataclass
from types import SimpleNamespace
import re
from ..models.ttgir.ttgir_ir import known, SSAValueBinding, Pointer
from ..models.ttgir.geometry import Expr
from ..models.ttgir.runtime_facts import AffineBinding, uniform_integer
from ..models.ttgir.runtime_estimates import coordinate_axes
from ..models.ttgir.preflight import forward_cfg


def interval(evaluator, value):
    from ..models.ttgir.abstract_addresses import evaluate
    number=evaluate(evaluator,value)
    literal=known(number)
    if literal is not None:return literal,literal
    if not isinstance(number,Expr):return None
    bounds={f'program_id:{axis}':(0,extent-1) for axis,extent in enumerate(evaluator.grid)}
    bounds.update(getattr(evaluator,'symbol_bounds',{}))
    lo=hi=number.const
    for symbol,coefficient in number.terms:
        if symbol not in bounds:return None
        ends=[coefficient*x for x in bounds[symbol]]
        lo+=min(ends);hi+=max(ends)
    if value.typ.element.startswith('i') and (lo < -(1 << (value.typ.bits-1)) or hi >= (1 << value.typ.bits)):
        return None
    return lo,hi


def condition(value,evaluator):
    if evaluator.static_memory is not None:
        from ..models.ttgir.abstract_addresses import evaluate
        literal=known(evaluate(evaluator,value))
        if literal is not None:return bool(literal)
    literal=known(evaluator.evaluate(value))
    if literal is not None:return bool(literal)
    op=value.producer
    if op is None:return None
    if op.opcode in ('arith.andi','arith.ori','arith.xori') and len(op.operands)==2:
        a,b=(condition(v,evaluator) for v in op.operands)
        if op.opcode=='arith.andi':return False if a is False or b is False else True if a is True and b is True else None
        if op.opcode=='arith.ori':return True if a is True or b is True else False if a is False and b is False else None
        return a != b if a is not None and b is not None else None
    if op.opcode!='arith.cmpi' or len(op.operands)!=2:return None
    a,b=(interval(evaluator,v) for v in op.operands)
    if a is None or b is None:return None
    pred=op.attrs.get('predicate','')
    if pred.startswith('u') and (a[0]<0 or b[0]<0):return None
    if pred.startswith('s') and any(bounds[1] >= (1 << (value.typ.bits-1)) for value,bounds in zip(op.operands,(a,b))):return None
    if pred in ('eq','ne'):
        equal=True if a[0]==a[1]==b[0]==b[1] else False if a[1]<b[0] or b[1]<a[0] else None
        return equal if pred=='eq' or equal is None else not equal
    if pred.endswith('gt') or pred.endswith('ge'):a,b=b,a
    if pred.endswith(('lt','gt')):return True if a[1]<b[0] else False if a[0]>=b[1] else None
    if pred.endswith(('le','ge')):return True if a[1]<=b[0] else False if a[0]>b[1] else None
    return None


def flow(region,evaluator):
    proxy=SimpleNamespace(evaluate=lambda value:condition(value,evaluator) if value.typ.element=='i1' else evaluator.evaluate(value))
    return forward_cfg(region,proxy)


def incoming_values(region,block,parents):
    """Actual CFG edge operands, separate from their merged ready clocks."""
    from ..models.ttgir.ttgir_ir import split_top
    arguments=getattr(region,'block_arguments',{}).get(block,[])
    result={argument.uid:[] for argument in arguments}
    for parent in parents:
        operations=region.blocks[parent]
        if not operations:continue
        terminal=operations[-1];values={value.name:value for value in terminal.operands}
        for target,body in re.findall(r'(\^[\w.$]+)(?:\((.*?)\))?',terminal.text):
            if target!=block:continue
            operands=[]
            for item in split_top(body):
                if not item.strip():continue
                match=re.match(r'\s*(%[-\w.$]+)',item)
                operands.append(values.get(match[1]) if match else None)
            if len(operands)!=len(arguments) or any(value is None for value in operands):
                raise ValueError('Incomplete source CFG edge operands')
            for argument,value in zip(arguments,operands):result[argument.uid].append(value)
    return result


def affine_step(evaluator,argument,yielded):
    if argument.uid==yielded.uid:return 0
    op=yielded.producer
    if op is None or op.opcode not in ('arith.addi','arith.subi','tt.addptr') or len(op.operands)!=2:return None
    pairs=[(op.operands[0],op.operands[1],-1 if op.opcode=='arith.subi' else 1)]
    if op.opcode=='arith.addi':pairs.append((op.operands[1],op.operands[0],1))
    for source,delta,sign in pairs:
        if source.uid==argument.uid:
            number=uniform_integer(evaluator,delta)
            if type(number) is int:return number*sign
    return None


@dataclass(frozen=True)
class LoopValue(SSAValueBinding):
    identity: str
    axes: tuple

    def resolve(self,coordinate):
        token=Expr.symbol(self.identity+':'+repr(tuple(coordinate[a] for a in self.axes)))
        initial=self.evaluator.evaluate(self.value,coordinate)
        if isinstance(initial,Pointer):
            return Pointer(initial.base,initial.offset.plus(token),initial.element_bytes,initial.address_space)
        return token


@dataclass(frozen=True)
class LoopBindingRecipe:
    op: object
    evaluator: object
    count: int
    literal_bounds: tuple | None
    token: str
    bounds: dict
    carries: tuple
    steps: dict

    def bind(self, index=None):
        iteration = Expr.symbol(self.token) if index is None else index
        bindings = {}
        for uid, step, initial, axes in self.carries:
            if axes is not None:
                # Unknown recurrences keep isolated evaluation and their
                # existing opaque identity in every representative frame.
                self.evaluator.snapshot_binding(initial)
                binding = LoopValue(self.evaluator.fork(), initial,
                                    'carried:' + str(self.op.uid) + ':' + str(uid) + ':' + repr(self.evaluator.evaluation_epoch), axes)
            elif self.count == 1 or not step:
                binding = initial
            else:
                delta = iteration.times(step) if isinstance(iteration, Expr) else index * step
                if isinstance(initial, SSAValueBinding):
                    binding = AffineBinding(initial, delta)
                elif isinstance(initial, Pointer):
                    binding = Pointer(initial.base, initial.offset.plus(delta), initial.element_bytes, initial.address_space)
                else:
                    binding = Expr().plus(initial).plus(delta)
            bindings[uid] = binding
        if self.op.induction is not None:
            start, _, step = self.literal_bounds
            bindings[self.op.induction.uid] = (iteration.times(step).plus(start) if isinstance(iteration, Expr)
                                               else start.plus(index * step) if isinstance(start, Expr)
                                               else start + index * step)
        elif self.op.opcode == 'scf.while':
            for child in self.op.regions:
                for argument, carry in zip(child.arguments, self.op.loop_arguments):
                    bindings[argument.uid] = bindings[carry.uid]
        return bindings, dict(self.bounds), self.steps


def prepare_loop_bindings(program, op, evaluator, count, proof):
    """Capture invariants once for all representative indices in one frame."""
    token = 'iteration:' + str(op.uid) + ':' + repr(evaluator.evaluation_epoch)
    bounds = dict(getattr(evaluator, 'symbol_bounds', {}))
    bounds[token] = (0, max(count - 1, 0))
    body = op.regions[-1]
    yielded = next((term for term in reversed(body.operations) if term.opcode == 'scf.yield'), None)
    carries, steps = [], {}
    for position, (argument, value) in enumerate(zip(op.loop_arguments, yielded.operands if yielded else ())):
        body_argument = body.arguments[position] if op.opcode == 'scf.while' and position < len(body.arguments) else argument
        step = affine_step(evaluator, body_argument, value)
        steps[argument.uid] = step
        if step is None and count != 1:
            axes = tuple(sorted(coordinate_axes(value, program)))
            initial = argument.initial
        else:
            axes = None
            initial = evaluator.snapshot_binding(argument.initial)
        carries.append((argument.uid, step, initial, axes))
    return LoopBindingRecipe(op, evaluator, count, proof['bounds'] if op.induction is not None else None,
                             token, bounds, tuple(carries), steps)


def loop_bindings(program, op, evaluator, count, proof, index=None):
    return prepare_loop_bindings(program, op, evaluator, count, proof).bind(index)
