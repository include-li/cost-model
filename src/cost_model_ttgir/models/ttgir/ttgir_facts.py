"""Compile-visible integer ranges and power-of-two congruences in TTGIR.

These facts use constants, SSA, scalar divisibility attributes and affine SCF
induction bounds. They never use instance sizes, sampled program IDs, loaded
values or operator measurements. The low-bit lattice also models unknown loop
trips: a loop starting at zero with step 32 has zero low five bits regardless
of its runtime bound. Unknown carried values are not their initial constants.
"""
from dataclasses import dataclass
import math

from .scalar_literals import (
    INTEGER_CASTS, binary_literal, cast_literal, cast_preserves_range, comparison_literal,
    for_trip_count, integer_bits, integer_bounds, integer_value, trunc_div,
)


@dataclass(frozen=True)
class IntegerFact:
    lower: object = None
    upper: object = None
    modulus: int = 1
    residue: int = 0

    @property
    def exact(self):
        return self.lower if self.lower is not None and self.lower == self.upper else None


def _two_factor(value):
    value=abs(int(value));return (value & -value) if value else 1 << 63


def literal(value):
    value=int(value);return IntegerFact(value,value,1 << 63,value % (1 << 63))


def _parse_integer(text):
    text=text.strip()
    if text.startswith('dense<') and text.endswith('>'):text=text[6:-1].strip()
    if text in ('true','false'):return int(text=='true')
    try:return int(text,0)
    except (TypeError,ValueError):return None


class CompilerIntegerFacts:
    def __init__(self,program):
        self.program=program;self.cache={};self.active=set()
        self.axes={}
        self.unbounded_coordinates={}
        self.induction={op.induction.uid:op for op in program.operations if op.induction is not None}

    def no_coordinate_bounds(self,value,active=None):
        """Prove lower AND upper are unavailable at every coordinate.

        This concerns the existing compiler-fact lattice, not unbounded GPU
        integers or a guessed runtime range. Adding a varying range to an
        opaque induction can change congruence without supplying either bound.
        Signed order comparisons then cannot become exact at any coordinate.
        """
        if value.uid in self.unbounded_coordinates:return self.unbounded_coordinates[value.uid]
        if integer_bits(value.typ) is None:return False
        active=set() if active is None else active
        if value.uid in active:return False
        active.add(value.uid);answer=False
        try:
            if not self.fact_axes(value):
                coordinate=(0,)*len(value.typ.shape)
                if (value.uid,coordinate) not in self.active:
                    fact=self.get(value,coordinate);answer=fact.lower is None and fact.upper is None
            elif value.producer is not None:
                op=value.producer;code=op.opcode;args=op.operands
                if code in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout') and args:
                    answer=self.no_coordinate_bounds(args[0],active)
                elif code in ('arith.addi','arith.subi') and len(args)==2:
                    if code!='arith.subi' or args[0].uid!=args[1].uid:
                        answer=any(self.no_coordinate_bounds(v,active) for v in args)
                elif code=='arith.muli' and len(args)==2:
                    for source,constant in (args,args[::-1]):
                        if self.fact_axes(constant):continue
                        exact=self.get(constant,(0,)*len(constant.typ.shape)).exact
                        if exact is not None and exact!=0 and self.no_coordinate_bounds(source,active):answer=True;break
            self.unbounded_coordinates[value.uid]=answer;return answer
        finally:active.remove(value.uid)

    def fact_axes(self,value,active=None):
        """Coordinates changing the proof, rather than the unknown payload.

        An integer load has the SAME unknown range/congruence at every lane.
        Its address varying by lane does not justify proving that fact again.
        Static ranges and their view/arithmetical transforms remain varying.
        """
        if value.uid in self.axes:return self.axes[value.uid]
        rank=len(value.typ.shape);op=value.producer
        if not rank or integer_bits(value.typ) is None or op is None:
            answer=frozenset()
        else:
            active=set() if active is None else active
            if value.uid in active:return frozenset(range(rank))
            active.add(value.uid);code=op.opcode
            if code=='tt.make_range':answer=frozenset({0})
            elif code in ('tt.splat','tt.broadcast'):
                source=op.operands[0]
                answer=frozenset(i for i in self.fact_axes(source,active) if i<len(source.typ.shape) and source.typ.shape[i]>1)
            elif code=='tt.expand_dims':
                axis=op.attrs.get('axis',0)
                answer=frozenset(i+(i>=axis) for i in self.fact_axes(op.operands[0],active))
            elif code=='tt.reshape':
                answer=frozenset(range(rank)) if self.fact_axes(op.operands[0],active) else frozenset()
            elif code=='tt.trans':
                order=op.attrs.get('order',list(reversed(range(rank))));source=self.fact_axes(op.operands[0],active)
                answer=frozenset(i for i,j in enumerate(order) if j in source)
            elif code=='tt.join':
                answer=frozenset({rank-1}.union(*(self.fact_axes(v,active) for v in op.operands)))
            elif code=='tt.split':answer=frozenset(i for i in self.fact_axes(op.operands[0],active) if i<rank)
            elif code == 'ttg.convert_layout' or code in INTEGER_CASTS:
                answer=self.fact_axes(op.operands[0],active)
            elif code.startswith('arith.') and op.operands:
                answer=frozenset().union(*(self.fact_axes(v,active) for v in op.operands))
            else:answer=frozenset()
            active.remove(value.uid)
        self.axes[value.uid]=answer
        return answer

    def get(self,value,coordinate=()):
        if value is None:return IntegerFact()
        coordinate=tuple(coordinate) if value.typ.shape else ()
        if len(coordinate)!=len(value.typ.shape):coordinate=(0,)*len(value.typ.shape)
        axes=self.fact_axes(value)
        # Compile facts are coordinate functions too. A scalar/broadcast
        # bound is proved once, rather than once per consumer lane.
        coordinate=tuple(x if i in axes else 0 for i,x in enumerate(coordinate))
        key=value.uid,coordinate
        if key in self.cache:return self.cache[key]
        if key in self.active:return IntegerFact()
        self.active.add(key)
        try:fact=self._get(value,coordinate)
        finally:self.active.remove(key)
        self.cache[key]=fact;return fact

    def bounded(self,lower,upper,modulus=1,residue=0,bits=32,signed=True):
        width = max(1, int(bits))
        signed = signed and width > 1
        minimum, maximum = integer_bounds(width, signed=signed)
        if lower is not None and lower == upper:
            return literal(integer_value(lower, width, signed=signed))
        # Integer wrap invalidates interval proofs, not power-of-two low bits.
        if lower is not None and lower<minimum or upper is not None and upper>maximum:lower,upper=None,None
        modulus=min(max(1,modulus),1 << width)
        return IntegerFact(lower,upper,modulus,residue%modulus)

    def _get(self,value,c):
        typ=value.typ
        if integer_bits(typ) is None:return IntegerFact()
        if value.uid in self.induction:
            loop=self.induction[value.uid]
            if len(loop.bounds)!=3:return IntegerFact()
            begin,end,step=[self.get(v) for v in loop.bounds]
            unsigned = loop.attrs.get('unsignedCmp', False)
            stride = integer_value(step.exact, typ.bits, signed=not unsigned)
            if stride is None or stride <= 0:
                return IntegerFact()
            modulus = math.gcd(begin.modulus, _two_factor(stride))
            residue = begin.residue % modulus
            if begin.exact is not None and end.exact is not None:
                count, (start, _, stride) = for_trip_count((begin.exact, end.exact, stride),
                                                           typ.bits, unsigned=unsigned)
                if count is None:
                    return IntegerFact()
                last = start + max(count - 1, 0) * stride
                signed_start, signed_last = (integer_value(x, typ.bits) for x in (start, last))
                if signed_last >= signed_start:
                    return self.bounded(signed_start, signed_last, modulus, residue, typ.bits)
            # Runtime endpoints do not establish a signed lower bound across
            # possible induction overflow. The congruence survives wrapping.
            return self.bounded(None,None,modulus,residue,typ.bits)
        op=value.producer
        if op is None:
            # Only true entry formals have divisibility assumptions. Loop
            # carried/block values remain unknown until recurrence analysis.
            modulus=_two_factor(value.alignment) if value.initial is None else 1
            return IntegerFact(None,None,modulus,0)
        code=op.opcode;args=op.operands
        def f(index,coordinate=None):
            return self.get(args[index],c if coordinate is None else coordinate) if index<len(args) else IntegerFact()
        if code=='arith.constant':
            integer=_parse_integer(op.attrs.get('literal',''));return self.bounded(integer,integer,bits=typ.bits) if integer is not None else IntegerFact()
        if code=='tt.make_range':return literal(int(op.attrs.get('start',0))+(c[0] if c else 0))
        if code in ('tt.splat','tt.broadcast'):
            shape=args[0].typ.shape if args else ()
            return f(0,tuple(0 if n==1 else x for x,n in zip(c,shape)) if shape else ())
        if code=='tt.expand_dims':
            axis=op.attrs.get('axis',0);return f(0,c[:axis]+c[axis+1:])
        if code=='tt.reshape':
            index=0
            for x,n in zip(c,typ.shape):index=index*n+x
            output=[]
            for n in reversed(args[0].typ.shape):output.append(index%n);index//=n
            return f(0,tuple(reversed(output)))
        if code=='tt.trans':
            order=op.attrs.get('order',list(reversed(range(len(c)))));coordinate=[0]*len(c)
            for index,dimension in enumerate(order):coordinate[dimension]=c[index]
            return f(0,tuple(coordinate))
        if code=='tt.join':return f(c[-1],c[:-1])
        if code=='tt.split':return f(0,c+(value.result_index,))
        if code=='ttg.convert_layout':return f(0)
        if code in INTEGER_CASTS:
            a = f(0)
            src, dst = integer_bits(args[0].typ), integer_bits(typ)
            if src is None:
                return IntegerFact()
            exact = a.exact if a.modulus < 1 << min(src, dst) else a.residue
            if exact is not None:
                return literal(cast_literal(code, exact, src, dst))
            if cast_preserves_range(code, (a.lower, a.upper), src, dst):
                return a
            if dst <= src:
                low, high = integer_bounds(dst, signed=dst != 1)
            elif code in ('arith.extui', 'arith.index_castui'):
                low, high = unsigned_bounds(a, src)
            else:
                low, high = integer_bounds(src)
            return self.bounded(low, high, a.modulus, a.residue, dst)
        if code=='arith.select':
            predicate=f(0).exact;a,b=f(1),f(2)
            if predicate is not None:return a if predicate else b
            if a==b:return a
            lower=min(a.lower,b.lower) if a.lower is not None and b.lower is not None else None
            upper=max(a.upper,b.upper) if a.upper is not None and b.upper is not None else None
            modulus=math.gcd(a.modulus,b.modulus,_two_factor(a.residue-b.residue))
            return self.bounded(lower,upper,modulus,a.residue,typ.bits)
        if code=='arith.cmpi':
            if len(args)==2 and args[0].uid==args[1].uid:
                predicate=op.attrs.get('predicate','eq')
                if predicate in ('eq','sle','sge','ule','uge'):return literal(1)
                if predicate in ('ne','slt','sgt','ult','ugt'):return literal(0)
            a,b=f(0),f(1);predicate=op.attrs.get('predicate','eq')
            if a.exact is not None and b.exact is not None:
                answer = comparison_literal(predicate, a.exact, b.exact, integer_bits(args[0].typ))
                return literal(answer) if answer is not None else IntegerFact(0, 1)
            if args[0].typ.bits == 1 and predicate.startswith('s'):
                return IntegerFact(0, 1)
            if predicate.startswith('u') and ((a.lower is None or a.lower<0) or (b.lower is None or b.lower<0)):return IntegerFact(0,1)
            always=None
            if predicate in ('slt','ult'):
                if a.upper is not None and b.lower is not None and a.upper<b.lower:always=True
                elif a.lower is not None and b.upper is not None and a.lower>=b.upper:always=False
            elif predicate in ('sle','ule'):
                if a.upper is not None and b.lower is not None and a.upper<=b.lower:always=True
                elif a.lower is not None and b.upper is not None and a.lower>b.upper:always=False
            elif predicate in ('sgt','ugt'):
                if a.lower is not None and b.upper is not None and a.lower>b.upper:always=True
                elif a.upper is not None and b.lower is not None and a.upper<=b.lower:always=False
            elif predicate in ('sge','uge'):
                if a.lower is not None and b.upper is not None and a.lower>=b.upper:always=True
                elif a.upper is not None and b.lower is not None and a.upper<b.lower:always=False
            elif predicate in ('eq','ne'):
                disjoint=(a.upper is not None and b.lower is not None and a.upper<b.lower) or (b.upper is not None and a.lower is not None and b.upper<a.lower)
                modulus=math.gcd(a.modulus,b.modulus)
                disjoint=disjoint or (a.residue-b.residue)%modulus != 0
                if disjoint:always=predicate=='ne'
            return literal(int(always)) if always is not None else IntegerFact(0,1)
        if not code.startswith('arith.') or len(args)<2:return IntegerFact()
        a,b=f(0),f(1);operation=code[6:];x,y=a.exact,b.exact
        if x is not None and y is not None:
            answer = binary_literal(operation, x, y, integer_bits(typ))
            return literal(answer) if answer is not None else IntegerFact()
        if args[0].uid==args[1].uid:
            if operation in ('subi','xori'):return literal(0)
            if operation in ('andi','ori'):return a
        if operation in ('addi','subi'):
            sign=1 if operation=='addi' else -1
            lower=(a.lower+b.lower if sign==1 else a.lower-b.upper) if a.lower is not None and (b.lower if sign==1 else b.upper) is not None else None
            upper=(a.upper+b.upper if sign==1 else a.upper-b.lower) if a.upper is not None and (b.upper if sign==1 else b.lower) is not None else None
            return self.bounded(lower,upper,math.gcd(a.modulus,b.modulus),a.residue+sign*b.residue,typ.bits)
        if operation=='muli' and (x is not None or y is not None):
            n,source=(x,b) if x is not None else (y,a)
            if n==0:return literal(0)
            low,high=(source.lower*n if source.lower is not None else None,source.upper*n if source.upper is not None else None)
            if n<0:low,high=high,low
            return self.bounded(low,high,source.modulus*_two_factor(n),source.residue*n,typ.bits)
        if operation in ('andi','ori','xori') and (x is not None or y is not None):
            constant,source=(x,b) if x is not None else (y,a);mask=(1<<typ.bits)-1;constant &= mask
            if operation=='andi':
                if constant<source.modulus:return self.bounded(source.residue&constant,source.residue&constant,bits=typ.bits)
                low,high=0,constant
                sign_bit=1<<(typ.bits-1)
                if typ.bits>1 and constant&sign_bit:
                    high=constant&(sign_bit-1)
                    if source.upper is not None and source.upper<0:low,high=-sign_bit,constant-(1<<typ.bits)
                    elif source.lower is None or source.lower<0:low=-sign_bit
                modulus=min(source.modulus,1<<typ.bits);residue=source.residue&constant
                return self.bounded(low,high,modulus,residue,typ.bits)
            modulus=source.modulus;residue=(source.residue|constant) if operation=='ori' else (source.residue^constant)
            return IntegerFact(None,None,modulus,residue%modulus)
        if operation in ('divsi','divui','remsi','remui','shrsi','shrui') and y is not None:
            if operation.startswith('shr') and not 0<=y<typ.bits:return IntegerFact()
            divisor=(1<<y) if operation.startswith('shr') else y
            if operation.endswith('ui') and not operation.startswith('shr'):divisor &= (1<<typ.bits)-1
            if divisor<=0:return IntegerFact()
            lower,upper=unsigned_bounds(a,args[0].typ.bits) if operation.endswith('ui') else (a.lower,a.upper)
            if operation in ('remsi','remui'):
                if lower is not None and lower==upper:
                    remainder=lower%divisor if lower>=0 else -((-lower)%divisor)
                    return self.bounded(remainder,remainder,bits=typ.bits)
                if divisor&(divisor-1)==0 and source_nonnegative(a,operation) and a.modulus>=divisor:return self.bounded(a.residue%divisor,a.residue%divisor,bits=typ.bits)
                return self.bounded(0,divisor-1,bits=typ.bits) if source_nonnegative(a,operation) else self.bounded(-(divisor-1),divisor-1,bits=typ.bits)
            divide = (lambda value: trunc_div(value, divisor)) if operation == 'divsi' else (lambda value: value // divisor)
            low=divide(lower) if lower is not None else None
            high=divide(upper) if upper is not None else None
            if divisor&(divisor-1)==0 and source_nonnegative(a,operation) and a.modulus>=divisor:
                return self.bounded(low,high,a.modulus//divisor,a.residue//divisor,typ.bits)
            return self.bounded(low,high,bits=typ.bits)
        if operation=='shli' and y is not None and 0<=y<typ.bits:
            n=1<<y;return self.bounded(a.lower*n if a.lower is not None else None,a.upper*n if a.upper is not None else None,a.modulus*n,a.residue*n,typ.bits)
        return IntegerFact()


def source_nonnegative(fact,operation):
    return operation.endswith('ui') or fact.lower is not None and fact.lower>=0


def unsigned_bounds(fact,bits):
    """Convert the signed interval to an unsigned bitvector interpretation.

    A range straddling zero is a disjoint unsigned set; its sound interval
    hull is the entire unsigned domain, never the original signed endpoints.
    """
    extent=1<<bits
    if fact.lower is None or fact.upper is None:return 0,extent-1
    if fact.lower>=0:return fact.lower,fact.upper
    if fact.upper<0:return fact.lower+extent,fact.upper+extent
    return 0,extent-1
