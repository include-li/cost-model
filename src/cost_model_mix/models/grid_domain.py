"""Cardinality-preserving launch classes derived from SSA and address residues.

There are no sample counts, midpoint weights or performance tolerances here.
Affine predicate transitions split axes; cache-line/bank congruence splits
translation classes. Runtime payloads remain opaque. A class describes the same
structural bound, not equality of its unobserved tensor values.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
import math


MAX_DOMAIN_CLASSES = 4096  # Analysis budget; exhaustion is an explicit gap.


class DomainError(ValueError):
    pass


@dataclass(frozen=True)
class AffineRange:
    lower: int
    upper: int
    coefficients: tuple = (0, 0, 0)
    unknown: tuple = (0,0)

    def plus(self, other, sign=1):
        lo,hi=(other.lower,other.upper) if sign>0 else (-other.upper,-other.lower)
        ulo,uhi=other.unknown if sign>0 else (-other.unknown[1],-other.unknown[0])
        return AffineRange(self.lower+lo,self.upper+hi,
                           tuple(a+sign*b for a,b in zip(self.coefficients,other.coefficients)),
                           (self.unknown[0]+ulo,self.unknown[1]+uhi))

    def times(self, number):
        ends=(self.lower*number,self.upper*number)
        uncertain=tuple(v*number for v in self.unknown)
        return AffineRange(min(ends),max(ends),tuple(c*number for c in self.coefficients),
                           (min(uncertain),max(uncertain)))

    @property
    def constant(self):
        return self.lower if self.lower==self.upper and not any(self.coefficients) and self.unknown==(0,0) else None


@dataclass(frozen=True)
class LaunchClass:
    point: int
    cardinality: int
    coordinates: tuple
    axes: tuple

    def as_dict(self,total):
        return dict(point=self.point,coordinates=list(self.coordinates),
                    cardinality=self.cardinality,total_blocks=total,
                    weight=self.cardinality/total,axis_classes=list(self.axes),
                    contract='SSA affine predicate and address-congruence class; opaque payload bounds retained')


class DomainFacts:
    def __init__(self,program,instance,domain):
        from .ttgir.ttgir_ir import Evaluator
        self.program=program;self.domain=tuple(domain)+(1,)*(3-len(domain))
        from .static_memory import bind
        memory=bind(instance)
        self.evaluator=Evaluator(program,instance.get('sizes',{}),(0,0,0),self.domain,static_memory=memory)
        self.static_evaluator=Evaluator(program,instance.get('sizes',{}),coordinates(None,self.domain),self.domain,static_memory=memory) if memory else None
        self.memo={};self.active=set();self.periods=[1,1,1]
        self.point_evaluators={}
        self.unresolved_axes=set();self.dependencies={}
        self.cuts=[{0,n} for n in self.domain]
        self.inductions={op.induction.uid:op for op in program.operations if op.induction is not None}

    def form(self,value):
        if value.uid in self.memo:return self.memo[value.uid]
        if value.uid in self.active:return None
        self.active.add(value.uid)
        try:
            result=self._form(value)
            self.memo[value.uid]=result
            return result
        finally:self.active.remove(value.uid)

    def periodic_initializer(self, value):
        """Prove a residue class from all declared points on one load axis.

        Only singleton integer loads from a proved initializer can get here.
        Mask, indexing, and bounds are evaluated using the same load proof at
        every point. Any unknown point leaves the old unproved domain intact.
        """
        from .ttgir.ttgir_ir import known
        if value.typ.size != 1:
            return None
        axes = set().union(*(self.axes(v) for v in value.producer.operands))
        axes = [axis for axis in axes if self.domain[axis] > 1]
        if len(axes) != 1 or self.domain[axes[0]] > MAX_DOMAIN_CLASSES:
            return None
        axis, = axes
        coordinate = (0,) * len(value.typ.shape)
        items = []
        for index in range(self.domain[axis]):
            point = tuple(index if a == axis else 0 for a in range(3))
            context = self.point_evaluators.get(point)
            if context is None:
                from .ttgir.ttgir_ir import Evaluator
                context = Evaluator(self.program, self.evaluator.sizes, point, self.domain,
                                    static_memory=self.evaluator.static_memory)
                self.point_evaluators[point] = context
            item = known(context.evaluate(value, coordinate))
            if type(item) is not int:
                return None
            items.append(item)
        period = next((n for n in range(1, len(items)) if
                       all(items[i] == items[i-n] for i in range(n, len(items)))), len(items))
        self.periods[axis] = math.lcm(self.periods[axis], period)
        return AffineRange(min(items),max(items))

    def _form(self,value):
        from .ttgir.ttgir_ir import known
        op=value.producer
        if op is None:
            if value.uid in self.inductions:
                loop=self.inductions[value.uid]
                bounds=[self.form(v) for v in loop.bounds]
                if len(bounds)==3 and all(v is not None and v.constant is not None for v in bounds):
                    start,end,step=[v.constant for v in bounds]
                    if step>0:return AffineRange(start,max(start,end-step))
                if (self.static_evaluator is not None and len(bounds)==3 and all(
                        v is not None and not any(v.coefficients) and v.unknown==(0,0) for v in bounds)
                        and bounds[2].constant and bounds[2].constant > 0):
                    return AffineRange(bounds[0].lower,max(bounds[0].upper,bounds[1].upper-bounds[2].constant))
                return None
            if value.initial is not None:return self.form(value.initial)
            if value.typ.pointer:return AffineRange(0,0)
            number=known(self.evaluator.evaluate(value,(0,)*len(value.typ.shape)))
            return AffineRange(number,number) if type(number) in (int,bool) else None
        code=op.opcode;args=op.operands
        if code in ('tt.load','hcug.buffer_load','ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw') and value.typ.element.startswith('i'):
            if self.static_evaluator is not None and code in ('tt.load','hcug.buffer_load'):
                from .static_memory import pointer_roots
                if set(self.static_evaluator.static_memory.records).intersection(pointer_roots(self.program,args[0])):
                    number=self.static_evaluator.evaluate(value,(0,)*len(value.typ.shape))
                    scalar=known(number)
                    if type(scalar) is int:return AffineRange(scalar,scalar)
                    if hasattr(number,'terms') and all(name.startswith('program_id:') for name,_ in number.terms):
                        coefficients=tuple(sum(coef for name,coef in number.terms if name==f'program_id:{axis}') for axis in range(3))
                        return AffineRange(number.const,number.const,coefficients)
                    return self.periodic_initializer(value)
            bits=value.typ.bits
            return AffineRange(0,0,unknown=(0,1) if bits==1 else (-(1<<(bits-1)),(1<<(bits-1))-1))
        if code=='tt.reduce':
            from .ttgir.ttgir_ir import singleton_reduction_axis
            if singleton_reduction_axis(op) is not None:
                return self.form(args[value.result_index])
        if code=='tt.get_program_id':
            axis=op.attrs.get('dimension',0)
            return AffineRange(0,0,tuple(int(i==axis and self.domain[axis]>1) for i in range(3)))
        if code=='tt.get_num_programs':
            n=self.domain[op.attrs.get('dimension',0)];return AffineRange(n,n)
        if code=='tt.make_range':return AffineRange(op.attrs.get('start',0),op.attrs.get('end',1)-1)
        if code=='arith.constant':
            literal=op.attrs.get('literal','')
            if '[' in literal:return None
            number=known(self.evaluator.evaluate(value,(0,)*len(value.typ.shape)))
            return AffineRange(number,number) if type(number) in (int,bool) else None
        if code in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','tt.split',
                    'ttg.convert_layout','tt.bitcast','arith.extsi','arith.extui','arith.index_cast'):
            return self.form(args[0]) if args else None
        if code=='tt.addptr' and len(args)==2:
            a,b=[self.form(v) for v in args]
            return a.plus(b) if a is not None and b is not None else None
        if len(args)!=2:return None
        a,b=[self.form(v) for v in args]
        if (code in ('arith.minsi','arith.minui','arith.maxsi','arith.maxui')
                and a is not None and b is not None and not any((*a.coefficients,*b.coefficients))
                and a.unknown == b.unknown == (0,0)
                and (code.endswith('si') or min(a.lower,b.lower)>=0)):
            fn=min if code.startswith('arith.min') else max
            return AffineRange(fn(a.lower,b.lower),fn(a.upper,b.upper))
        if code=='arith.andi' and b is not None and b.constant is not None and b.constant>=0:
            mask=b.constant;modulus=1<<int(mask).bit_length()
            if a is None or a.unknown!=(0,0):return AffineRange(0,0,unknown=(0,mask))
            for axis,c in enumerate(a.coefficients):
                if c:
                    coefficient=Fraction(c);span=modulus*coefficient.denominator
                    self.periods[axis]=math.lcm(self.periods[axis],span//math.gcd(abs(coefficient.numerator),span))
            return AffineRange(0,mask)
        if code in ('arith.minsi','arith.minui','arith.maxsi','arith.maxui') and a is not None and b is not None and b.constant is not None and not any(a.coefficients):
            lo=a.lower+a.unknown[0];hi=a.upper+a.unknown[1]
            combine=min if 'min' in code else max
            return AffineRange(0,0,unknown=(combine(lo,b.constant),combine(hi,b.constant)))
        if a is None or b is None:return None
        if code in ('arith.addi','arith.subi'):return a.plus(b,-1 if code=='arith.subi' else 1)
        if code=='arith.muli':
            return a.times(b.constant) if b.constant is not None else b.times(a.constant) if a.constant is not None else None
        if code in ('arith.shli','arith.shrsi','arith.shrui') and b.constant is not None:
            divisor=1<<b.constant
            if code=='arith.shli':return a.times(divisor)
            if a.unknown!=(0,0):
                return AffineRange(a.lower//divisor,a.upper//divisor,
                    tuple(Fraction(c,divisor) for c in a.coefficients),
                    (a.unknown[0]//divisor-1,a.unknown[1]//divisor+1))
            if all(c%divisor==0 for c in a.coefficients):
                return AffineRange(a.lower//divisor,a.upper//divisor,tuple(c//divisor for c in a.coefficients))
        if code in ('arith.divsi','arith.divui','arith.remsi','arith.remui') and b.constant and b.constant>0:
            divisor=b.constant
            if a.unknown!=(0,0):
                if 'rem' in code:return AffineRange(0,0,unknown=(0,divisor-1) if code=='arith.remui' else (-(divisor-1),divisor-1))
                return AffineRange(Fraction(a.lower,divisor)-1,Fraction(a.upper,divisor),
                    tuple(Fraction(c,divisor) for c in a.coefficients),
                    (math.floor(a.unknown[0]/divisor)-1,math.ceil(a.unknown[1]/divisor)+1))
            if all(c%divisor==0 for c in a.coefficients):
                if 'rem' in code:return AffineRange(-(divisor-1) if a.lower<0 and code=='arith.remsi' else 0,divisor-1)
                if a.lower>=0 or code=='arith.divui':
                    return AffineRange(a.lower//divisor,a.upper//divisor,tuple(c//divisor for c in a.coefficients))
            for axis,c in enumerate(a.coefficients):
                if c:
                    fraction=Fraction(c,divisor)
                    self.periods[axis]=math.lcm(self.periods[axis],fraction.denominator)
            nonnegative=a.lower+sum(min(0,c*(n-1)) for c,n in zip(a.coefficients,self.domain))>=0
            if 'rem' in code:return AffineRange(0,divisor-1) if nonnegative or code=='arith.remui' else None
            if nonnegative or code=='arith.divui':
                return AffineRange(Fraction(a.lower,divisor)-1,Fraction(a.upper,divisor),
                                   tuple(Fraction(c,divisor) for c in a.coefficients))
        return None

    def axes(self,value,active=None):
        if value.uid in self.dependencies:return self.dependencies[value.uid]
        active=set() if active is None else active
        if value.uid in active:return set()
        active.add(value.uid);op=value.producer;form=self.memo.get(value.uid)
        if form is not None:result={axis for axis,c in enumerate(form.coefficients) if c}
        elif op is not None and op.opcode in ('tt.load','hcug.buffer_load','ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw'):
            result=set()
            if self.static_evaluator is not None and op.opcode in ('tt.load','hcug.buffer_load'):
                from .static_memory import pointer_roots
                if set(self.static_evaluator.static_memory.records).intersection(pointer_roots(self.program,op.operands[0])):
                    result=set().union(*(self.axes(v,active) for v in op.operands))
        elif op is not None and op.opcode=='tt.get_program_id':result={op.attrs.get('dimension',0)}
        elif op is not None:result=set().union(*(self.axes(v,active) for v in op.operands))
        elif value.initial is not None:result=self.axes(value.initial,active)
        else:result=set()
        active.remove(value.uid);self.dependencies[value.uid]=result
        return result

    def transitions(self,difference):
        """Split every integer where an affine comparison can change truth."""
        for axis,c in enumerate(difference.coefficients):
            if not c or self.domain[axis]==1:continue
            lo,hi=difference.lower,difference.upper
            for other,slope in enumerate(difference.coefficients):
                if other!=axis:
                    end=slope*(self.domain[other]-1);lo+=min(0,end);hi+=max(0,end)
            for unavailable in set(difference.unknown):
                roots=(Fraction(-(lo+unavailable),c),Fraction(-(hi+unavailable),c))
                first=max(0,math.ceil(min(roots)))
                last=min(self.domain[axis],math.ceil(max(roots))+1)
                if last-first>MAX_DOMAIN_CLASSES:
                    raise DomainError('Affine launch predicate needs more classes than the analysis budget')
                self.cuts[axis].update(range(first,last+1))

    def collect(self,operations=None):
        for op in self.program.operations if operations is None else operations:
            if op.opcode in ('arith.cmpi','arith.minsi','arith.minui','arith.maxsi','arith.maxui') and len(op.operands)==2:
                a,b=[self.form(v) for v in op.operands]
                if a is not None and b is not None:self.transitions(a.plus(b,-1))
                else:self.unresolved_axes.update(set().union(*(self.axes(v) for v in op.operands)))
            if op.opcode in ('tt.addptr','tle.local_pointers') and op.results:
                if not op.results[0].typ.shape:continue
                offset=self.form(op.results[0] if op.opcode=='tt.addptr' else op.operands[-1])
                if offset is None:
                    self.unresolved_axes.update(self.axes(op.results[0]));continue
                if offset.unknown!=(0,0):continue  # Same unavailable-address support, not a sampled numeric origin.
                typ=op.results[0].typ
                from .ttgir.ttgir_ir import IRType
                width=IRType((),typ.pointee).bytes if typ.pointer else typ.bytes
                # 64-byte VMEM lines and 32 four-byte LDS banks are target
                # address geometry, not fitted cost parameters.
                modulus=128 if ', 3>' in typ.element else 64
                def alignment(value,seen=None):
                    seen=set() if seen is None else seen
                    if value.uid in seen:return 1
                    seen.add(value.uid)
                    producer=value.producer
                    if producer is None:return max(1,getattr(value,'alignment',1))
                    if producer.opcode in ('tt.addptr','tt.splat','tt.broadcast','tt.expand_dims','ttg.convert_layout') and producer.operands:
                        return alignment(producer.operands[0],seen)
                    return 1
                coefficients=[Fraction(c*width) for c in offset.coefficients]
                if modulus==64 and all(c.denominator==1 for c in coefficients):
                    common=alignment(op.results[0])
                    for coefficient in coefficients:common=math.gcd(common,abs(coefficient.numerator))
                    span=(offset.upper-offset.lower+1)*width
                    if span<=common and (offset.lower*width)%common+span<=common:
                        continue  # One aligned subline; translations cannot change its line/phase count.
                for axis,c in enumerate(offset.coefficients):
                    if c:
                        fraction=Fraction(c*width)
                        span=modulus*fraction.denominator
                        self.periods[axis]=math.lcm(self.periods[axis],span//math.gcd(abs(fraction.numerator),span))
        return self


def launch_classes(domain,program=None,instance=None,*,finite_fallback=False):
    domain=tuple(int(n) for n in domain) or (1,)
    if len(domain)>3 or any(n<0 for n in domain):raise DomainError('Invalid launch domain')
    total=math.prod(domain)
    if not total:return ()
    if program is None:
        if total>1:raise DomainError('A nontrivial launch needs SSA domain facts')
        return (LaunchClass(0,1,(0,0,0),()),)
    cache=getattr(program,'launch_domain_facts',None)
    if cache is None:cache={};program.launch_domain_facts=cache
    from ..storage import identity
    key=(domain,repr(sorted((instance or {}).get('sizes',{}).items())),
         identity((instance or {}).get('constant_arguments',{})),finite_fallback)
    if key in cache:return cache[key]
    facts=DomainFacts(program,instance or {},domain).collect()
    unresolved = {axis for axis in facts.unresolved_axes if facts.domain[axis] > 1}
    if unresolved:
        if finite_fallback and facts.static_evaluator is not None and total <= MAX_DOMAIN_CLASSES:
            # Explicit constant-buffer cases can have a finite non-affine
            # domain. Each CTA then has its own exact case, without sampling.
            result=tuple(LaunchClass(i,1,coordinates(i,domain),()) for i in range(total))
            cache[key]=result
            return result
        raise DomainError('Unproved nonlinear/runtime loop dependence on launch axes '+str(sorted(unresolved)))
    axes=[]
    for n,cuts,period in zip(facts.domain,facts.cuts,facts.periods):
        classes=[]
        for lo,hi in zip(sorted(cuts),sorted(cuts)[1:]):
            if len(classes)+min(period,hi-lo)>MAX_DOMAIN_CLASSES:
                raise DomainError('Launch axis classes exceed the analysis budget')
            for residue in range(min(period,hi-lo)):
                first=lo+residue
                cardinality=1+(hi-1-first)//period
                classes.append((first,cardinality,(lo,hi,period,first%period)))
        axes.append(classes)
    count=math.prod(map(len,axes))
    if count>MAX_DOMAIN_CLASSES:raise DomainError('Launch congruence classes exceed the analysis budget')
    result=[]
    for entries in product(*axes):
        xyz=tuple(row[0] for row in entries)
        point=xyz[0]+facts.domain[0]*(xyz[1]+facts.domain[1]*xyz[2])
        result.append(LaunchClass(point,math.prod(row[1] for row in entries),xyz,tuple(row[2] for row in entries)))
    assert sum(row.cardinality for row in result)==total
    result=tuple(result);cache[key]=result
    return result


def domain_points(domain,program=None,instance=None,*,finite_fallback=False):
    total=math.prod(domain) if domain else 1
    try:return [(row.point,row.cardinality/total) for row in launch_classes(domain,program,instance,finite_fallback=finite_fallback)]
    except DomainError as error:
        if program is None:raise
        bounds=getattr(program,'launch_domain_bounds',None)
        if bounds is None:bounds={};program.launch_domain_bounds=bounds
        bounds[tuple(domain)]=str(error)
        return [(None,1.)]  # One symbolic upper-bound scene, never a sampled CTA.


def coordinates(point,domain):
    if point is None:
        from .ttgir.geometry import Expr
        return tuple(Expr.symbol('program_id:'+str(axis)) for axis in range(3))
    dims=tuple(domain)+(1,)*(3-len(domain))
    return point%dims[0],point//dims[0]%dims[1],point//(dims[0]*dims[1])


def iteration_classes(hardware,loop,bounds,count,steps):
    """Reuse the same affine/congruence partition for a finite SSA induction."""
    facts=DomainFacts(hardware.p,hardware.instance,(count,))
    for operation in hardware.p.operations:
        if operation.opcode in ('tt.get_program_id','tt.get_num_programs'):
            axis=operation.attrs.get('dimension',0)
            value=(hardware.eval.pid[axis] if operation.opcode=='tt.get_program_id' else
                   (tuple(hardware.eval.grid)+(1,1,1))[axis])
            bound=AffineRange(value,value) if type(value) is int else AffineRange(0,0,unknown=(0,(tuple(hardware.eval.grid)+(1,1,1))[axis]-1))
            for result in operation.results:facts.memo[result.uid]=bound
    facts.memo[loop.induction.uid]=AffineRange(bounds[0],bounds[0],(bounds[2],0,0))
    for argument in loop.loop_arguments:
        if argument.uid in steps:
            initial=facts.form(argument.initial) if argument.initial is not None else None
            if initial is not None:
                facts.memo[argument.uid]=initial.plus(AffineRange(0,0,(steps[argument.uid],0,0)))
    from .ttgir.ttgir_finite_loops import descendants
    facts.collect(descendants(loop.regions[0]))
    if facts.unresolved_axes:
        facts.periods[0]=math.lcm(facts.periods[0],count)
    facts.cuts[0].update((0,1,max(0,count-1),count))
    classes=[]
    for lo,hi in zip(sorted(facts.cuts[0]),sorted(facts.cuts[0])[1:]):
        if len(classes)+min(facts.periods[0],hi-lo)>MAX_DOMAIN_CLASSES:raise DomainError('Loop transfer axis classes exceed analysis budget')
        for offset in range(min(facts.periods[0],hi-lo)):
            first=lo+offset;cardinality=1+(hi-1-first)//facts.periods[0]
            classes.append(dict(first=first,last=first+(cardinality-1)*facts.periods[0],
                step=facts.periods[0],cardinality=cardinality,interval=[lo,hi]))
    if len(classes)>MAX_DOMAIN_CLASSES:raise DomainError('Loop transfer classes exceed analysis budget')
    assert sum(row['cardinality'] for row in classes)==count
    return classes
