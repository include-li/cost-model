"""Compile mask constancy and explicit context/scenario support.

Equal `None` or all-active scene booleans never establish vector-mask equality.
The proof uses only symbolic SSA and integer congruences, not caller/runtime
values. The constancy mechanism mirrors the pinned AxisInfo comparison policy.
Unknown activity remains an explicitly disclosed scene, not observed EXEC.
"""
import math
from .ttgir_ir import known
from .geometry import expression


class MaskConstancy:
    def __init__(self, hardware):
        self.hw=hardware;self.cache={};self.visiting=set()

    def same(self, value, coordinates):
        coordinates=tuple(tuple(c) for c in coordinates)
        if value is None or len(coordinates)<=1:return True
        key=(value.uid,coordinates)
        if key in self.cache:return self.cache[key]
        if key in self.visiting:return False
        self.visiting.add(key)
        try:answer=self._same(value,coordinates)
        finally:self.visiting.remove(key)
        self.cache[key]=answer;return answer

    def _same(self,value,coordinates):
        from .abstract_addresses import evaluate as structural_value
        if self.hw.eval.analysis_policy.get('runtime_data_estimates'):
            from .predicate_estimates import compile_identity,mapped_coordinate,VIEWS
            from .runtime_estimates import runtime_dependent
            identities=[compile_identity(self.hw.symbolic,value,c) for c in coordinates]
            if all(identity==identities[0] for identity in identities[1:]):return True
            op=value.producer
            if runtime_dependent(value) and op:
                if op.opcode in ('arith.andi','arith.ori','arith.xori'):
                    return all(self.same(arg,coordinates) for arg in op.operands)
                if op.opcode in VIEWS and op.operands:
                    return self.same(op.operands[0],[mapped_coordinate(value,c) for c in coordinates])
        values=[structural_value(self.hw.symbolic,value,c) for c in coordinates]
        if all(v==values[0] for v in values[1:]):return True
        op=value.producer
        if op is None:return False
        args=op.operands;code=op.opcode
        if code in ('ttg.convert_layout','tt.bitcast','arith.extsi','arith.extui','arith.trunci'):
            return bool(args) and self.same(args[0],coordinates)
        if code in ('arith.andi','arith.ori','arith.xori'):
            return all(self.same(arg,coordinates) for arg in args)
        if code in ('tt.splat','tt.broadcast'):
            shape=args[0].typ.shape
            mapped=[tuple(0 if n==1 else x for x,n in zip(c,shape)) if shape else () for c in coordinates]
            return self.same(args[0],mapped)
        if code=='tt.expand_dims':
            axis=op.attrs.get('axis',0)
            return self.same(args[0],[c[:axis]+c[axis+1:] for c in coordinates])
        if code=='tt.reshape':
            mapped=[]
            for c in coordinates:
                flat=0
                for x,n in zip(c,value.typ.shape):flat=flat*n+x
                out=[]
                for n in reversed(args[0].typ.shape):out.append(flat%n);flat//=n
                mapped.append(tuple(reversed(out)))
            return self.same(args[0],mapped)
        if code=='tt.trans':
            order=op.attrs.get('order',list(reversed(range(len(value.typ.shape)))))
            mapped=[]
            for c in coordinates:
                out=[0]*len(c)
                for i,d in enumerate(order):out[d]=c[i]
                mapped.append(tuple(out))
            return self.same(args[0],mapped)
        if code!='arith.cmpi' or len(args)!=2:return False
        predicate=op.attrs.get('predicate','eq')
        left=[structural_value(self.hw.symbolic,args[0],c) for c in coordinates]
        right=[structural_value(self.hw.symbolic,args[1],c) for c in coordinates]
        if all(v==left[0] for v in left) and not all(v==right[0] for v in right):
            left,right=right,left;args=list(reversed(args))
            predicate={'slt':'sgt','sle':'sge','sgt':'slt','sge':'sle','ult':'ugt','ule':'uge','ugt':'ult','uge':'ule','eq':'eq','ne':'ne'}.get(predicate,'unsupported')
        if not all(v==right[0] for v in right):return False
        varying=[expression(v) for v in left]
        if not all(v.terms==varying[0].terms for v in varying):return False
        rhs=self.hw.symbolic.compile_facts.get(args[1],coordinates[0])
        lhs=[self.hw.symbolic.compile_facts.get(args[0],c) for c in coordinates]
        modulus=rhs.modulus
        for fact in lhs:modulus=math.gcd(modulus,fact.modulus)
        bits=min(args[0].typ.bits,args[1].typ.bits)
        # Both bitvector wrap and the signed order boundary are multiples of
        # this modulus. Refuse groups that could straddle either boundary.
        modulus=min(modulus,1<<max(bits-1,0))
        if modulus<=1:return False
        base_residues={(fact.residue-v.const)%modulus for fact,v in zip(lhs,varying)}
        if len(base_residues)!=1:return False
        base=next(iter(base_residues));delta=(rhs.residue-base)%modulus
        constants=[v.const for v in varying]
        concrete=not varying[0].terms
        if concrete and predicate.startswith('u'):constants=[x&((1<<bits)-1) for x in constants]
        if predicate in ('eq','ne'):
            return all((x-delta)%modulus for x in constants)
        if not concrete and len({(x+base)//modulus for x in constants})!=1:return False
        if predicate in ('slt','ult','sge','uge'):
            return len({(x-delta)//modulus for x in constants})==1
        if predicate in ('sle','ule','sgt','ugt'):
            return len({(x-delta-1)//modulus for x in constants})==1
        return False


def status(hw,mask,coordinate,eligible=True):
    if not eligible:return 'excluded_owner_or_shape'
    value=known(hw.eval.evaluate(mask,coordinate)) if mask is not None else 1
    return 'unresolved' if value is None else 'known_false' if value==0 else 'known_true'


def evidence(statuses,compile_statuses):
    counts={label:statuses.count(label) for label in ('known_true','known_false','unresolved','excluded_owner_or_shape')}
    compile_counts={label:compile_statuses.count(label) for label in ('known_true','known_false','unresolved','excluded_owner_or_shape')}
    return {'bound_context_counts':counts,'compile_counts':compile_counts,
            'exact_in_this_bound_context':counts['unresolved']==0,
            'scene':'all_active_for_unresolved_predicate_components' if counts['unresolved'] else 'bound_context_known_active_geometry',
            'unknown_is_not_an_EXEC_measurement':True,
            'scope':'one inferred program/loop-evaluation context; not an exact full-grid or all-iterations certificate',
            'vector_mask_rule':'Compile-symbolic equality or integer-congruence constancy; scene booleans and runtime bounds never prove vector-mask equality.'}
