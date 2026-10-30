"""Exact VMEM fact reuse under aligned uniform address translation.

A non-atomic global request translated by a multiple of the cache-line size
keeps vector alignment (<=16 bytes), line/phase counts, request equality and
issue demand. Prove coordinate-affine addresses and PID-invariant masks first.
LDS, atomics, loop bindings/epochs and unproved masks retain full analysis.
Only geometry/mechanism summaries are reused; scheduling is always rerun.
"""
import math
from .ttgir_ir import known, Pointer, _number
from .expression_reuse import coordinate_constancy


def interval(hw, value, memo=None):
    memo={} if memo is None else memo
    if value.uid in memo:return memo[value.uid]
    memo[value.uid]=None
    op=value.producer;out=None
    if op is None:
        if value.initial is None and not value.typ.shape and not value.typ.pointer:
            name=value.name.lstrip('%');sizes=hw.instance.get('sizes',{})
            v=sizes.get(name,next((v for k,v in sizes.items() if k.lower()==name.lower()),None))
            if type(v) in (int,float) and math.isfinite(v):out=(v,v)
    elif op.opcode=='arith.constant':
        literal=op.attrs.get('literal','')
        if literal.startswith('dense<'):literal=literal[6:].split('>',1)[0]
        v=_number(literal)
        if v is not None and math.isfinite(v):out=(v,v)
    elif op.opcode=='tt.get_program_id':out=(0,hw.eval.grid[op.attrs.get('dimension',0)]-1)
    elif op.opcode=='tt.get_num_programs':
        n=hw.eval.grid[op.attrs.get('dimension',0)];out=(n,n)
    elif op.opcode=='tt.make_range':out=(op.attrs.get('start',0),op.attrs.get('end',1)-1)
    else:
        args=[interval(hw,v,memo) for v in op.operands];code=op.opcode
        if code in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout',
                    'tt.bitcast','arith.extsi','arith.extui','arith.trunci','arith.index_cast','arith.extf','arith.truncf'):
            out=args[0] if args else None
        elif len(args)>=2 and all(x is not None for x in args[:2]):
            a,b=args[:2]
            if code=='arith.addi':out=(a[0]+b[0],a[1]+b[1])
            elif code=='arith.subi':out=(a[0]-b[1],a[1]-b[0])
            elif code=='arith.muli':
                values=[x*y for x in a for y in b];out=(min(values),max(values))
            elif code in ('arith.divsi','arith.divui') and b[0]==b[1] and b[0]>0:
                f=(lambda x:math.trunc(x/b[0])) if code.endswith('si') else (lambda x:x//b[0])
                out=(f(a[0]),f(a[1]))
            elif code in ('arith.minsi','arith.minui'):out=(min(a[0],b[0]),min(a[1],b[1]))
            elif code in ('arith.maxsi','arith.maxui'):out=(max(a[0],b[0]),max(a[1],b[1]))
            elif code=='arith.cmpi':
                p=op.attrs.get('predicate','eq');lo,hi=0,1
                if p=='eq':lo=int(a[0]==a[1]==b[0]==b[1]);hi=int(not(a[1]<b[0] or b[1]<a[0]))
                elif p=='ne':lo=int(a[1]<b[0] or b[1]<a[0]);hi=int(not(a[0]==a[1]==b[0]==b[1]))
                elif p.endswith('lt'):lo=int(a[1]<b[0]);hi=int(a[0]<b[1])
                elif p.endswith('le'):lo=int(a[1]<=b[0]);hi=int(a[0]<=b[1])
                elif p.endswith('gt'):lo=int(a[0]>b[1]);hi=int(a[1]>b[0])
                elif p.endswith('ge'):lo=int(a[0]>=b[1]);hi=int(a[1]>=b[0])
                out=(lo,hi)
            elif value.typ.element=='i1' and code in ('arith.andi','arith.ori'):
                f=min if code=='arith.andi' else max;out=(f(a[0],b[0]),f(a[1],b[1]))
    memo[value.uid]=out
    return out


def translation_key(hw,op):
    if op.opcode not in ('tt.load','tt.store','hcug.buffer_load','hcug.buffer_store'):return None
    typ,pointer,mask,store,atomic=hw._memory_spec(op)
    if atomic:return None
    if mask is not None:
        bounds=interval(hw,mask)
        if bounds is None or bounds[0]!=bounds[1] or bounds[0] not in (0,1):return None
    for value in pointer:
        if value is not None and not coordinate_constancy(hw,value)[0]:return None
    c=(0,)*len(typ.shape)
    address=hw.eval.evaluate(pointer[0],c)
    if not isinstance(address,Pointer) or address.address_space==3:return None
    offset=address.offset
    if pointer[1] is not None:offset=offset.plus(hw.eval.evaluate(pointer[1],c))
    if type(offset.const) is not int:return None
    base=offset.const*typ.bytes
    return (address.base,offset.terms,base%64),base


def rebind_translation(plan,delta):
    if not delta:return plan
    seen=set()
    for geometry in plan.geometry:
        if id(geometry) in seen:continue
        seen.add(id(geometry))
        for wave in geometry.get('waves',[]):
            if 'offset_min' in wave:wave['offset_min']+=delta
    return plan
