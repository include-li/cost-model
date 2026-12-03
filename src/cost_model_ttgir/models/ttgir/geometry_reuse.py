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
    """Compile-symbolic interval over the complete grid, not a bound frame/prior."""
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


def clone_summary(plan, delta=0, geometry_memo=None, memory_base=None):
    """Rebind mutable mechanism containers, share read-only diagnostic DAGs.

    Internal plans never mutate primitive-price/proof rows after construction.
    Fresh numeric maps/list shells isolate the scheduler. Only absolute VMEM
    offset rows need copy-on-write under a translated representative. This is
    not a deep copy of every scalar in an immutable provenance tree.
    """
    from copy import copy
    out=copy(plan);geometry_memo={} if geometry_memo is None else geometry_memo
    # Address/predicate witnesses belong to a live evaluator frame. Only the
    # relative layout together with its absolute geometry is translatable;
    # never clone an occurrence-specific access/alias proof.
    out.access_packets = None
    out.bound_region = None
    out.cold_raw = None
    if memory_base is not None and plan.memory_base==memory_base[0]:out.memory_base=memory_base[1]
    for field in ('demand','eliminable_demand','unknown','issue_demand','wave_demand','wave_unknown_peak','conditional_demand'):
        setattr(out,field,dict(getattr(plan,field)))
    out.wave_coverage=set(plan.wave_coverage);out.lookups=list(plan.lookups);out.geometry=[]
    for row in plan.geometry:
        key=id(row)
        if key not in geometry_memo:
            if delta and 'waves' in row:
                bound=dict(row);bound['waves']=[dict(w,**({'offset_min':w['offset_min']+delta} if 'offset_min' in w else {})) for w in row['waves']]
                if 'address_ranges' in row:
                    bound['address_ranges']=[dict(span,lower=span['lower']+delta,upper=span['upper']+delta)
                                             for span in row['address_ranges']]
            else:bound=row
            if memory_base is not None and row.get('base')==memory_base[0]:
                bound=dict(bound,base=memory_base[1])
            geometry_memo[key]=bound
        out.geometry.append(geometry_memo[key])
    out.issue_packets = []
    for packet in plan.issue_packets:
        bound = dict(packet, plan=clone_summary(packet['plan'], delta, geometry_memo, memory_base))
        if 'address_setup' in bound:
            bound['address_setup'] = clone_summary(bound['address_setup'], delta, geometry_memo, memory_base)
        if delta:
            # A cached packet's service can survive translation; its
            # absolute cache identity must move with the whole-op region.
            for name in ('wave_line_spans', 'feasible_wave_lines'):
                wave_lines = bound.get(name)
                if wave_lines is not None:
                    bound[name] = wave_lines.translated(delta)
            if bound.get('conditional_line_spans'):
                bound['conditional_line_spans'] = tuple(
                    (terms, lo + delta, hi + delta, key)
                    for terms, lo, hi, key in bound['conditional_line_spans'])
        out.issue_packets.append(bound)
    return out
