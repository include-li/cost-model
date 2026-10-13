"""Static element demand through SSA: eliminate unused register components.

An MLIR tensor value is not a promise that every physical register component
survives LLVM DCE. A static select may consume only one arm for *all* lanes in
some register groups. This analysis proves that element demand from TTGIR.
Runtime shape/indices are kept symbolic: validation dimensions do not turn
runtime predicates into compiler constants. Unresolved mappings stay demanded.
"""
from collections import defaultdict
import math

from .ttgir_ir import known


class ElementDemand:
    def __init__(self,program,symbolic_evaluator):
        self.program = program; self.eval = symbolic_evaluator; self.users = defaultdict(list)
        self.parents = {}; self.cache = {}; self.visiting = set()
        for op in program.operations:
            for i,value in enumerate(op.operands): self.users[value.uid].append((op,i))
            for region in op.regions: self.parents[region.uid] = op
        self.operation_regions = {}
        def register(region):
            for op in region.operations:
                self.operation_regions[op.uid] = region
                for child in op.regions: register(child)
        register(program.root)

    @staticmethod
    def flatten(coordinate,shape):
        result = 0
        for i,n in zip(coordinate,shape): result = result*n+i
        return result

    @staticmethod
    def unflatten(index,shape):
        result = []
        for n in reversed(shape): result.append(index%n); index //= n
        return tuple(reversed(result))

    def needed(self,value,coordinate=()):
        coordinate = tuple(coordinate); key = value.uid,coordinate
        if key in self.cache: return self.cache[key]
        if key in self.visiting: return True  # loop-carried demand is conservative
        self.visiting.add(key)
        try:
            answer = any(self._user(op,index,value,coordinate) for op,index in self.users[value.uid])
        finally: self.visiting.remove(key)
        self.cache[key] = answer; return answer

    def output(self,op,coordinate):
        if not op.results: return True
        return any(self.needed(value,coordinate if value.typ.shape else ()) for value in op.results)

    def _user(self,op,index,value,c):
        code = op.opcode; args = op.operands
        if code in ('tt.store','hcug.buffer_store','tt.atomic_rmw','hcug.buffer_atomic_rmw'):
            if code.startswith('hcug.'):
                mask_index = 3
            else: mask_index = 2
            mask = args[mask_index] if len(args)>mask_index else None
            return mask is None or known(self.eval.evaluate(mask,c)) != 0
        if code in ('ttg.local_store','ttg.local_alloc'): return True
        if code in ('tt.load','hcug.buffer_load'):
            if not op.results: return True
            if value.typ.shape: return self.output(op,c)
            return True
        if code == 'arith.select':
            if not self.output(op,c): return False
            if index == 0: return True
            condition = known(self.eval.evaluate(args[0],c))
            return condition is None or bool(condition) == (index == 1)
        if code == 'ttg.convert_layout': return self.output(op,c)
        if code == 'tt.expand_dims':
            axis = op.attrs.get('axis',0); return self.output(op,c[:axis]+(0,)+c[axis:])
        if code == 'tt.reshape':
            return self.output(op,self.unflatten(self.flatten(c,value.typ.shape),op.results[0].typ.shape))
        if code == 'tt.trans':
            order = op.attrs.get('order',list(reversed(range(len(c))))); return self.output(op,tuple(c[d] for d in order))
        if code == 'tt.join': return self.output(op,c+(index,))
        if code == 'tt.split':
            selected = c[-1] if c else 0
            return self.needed(op.results[selected],c[:-1]) if selected < len(op.results) else True
        if code in ('tt.splat','tt.broadcast'):
            # A broadcast can feed disjoint registers. Unless the output has
            # exactly the same coordinate domain, do not invent a subset.
            if value.typ.shape == op.results[0].typ.shape: return self.output(op,c)
            return bool(self.users[op.results[0].uid])
        if code in ('tt.reduce','tt.scan'):
            if code == 'tt.reduce':
                axis = op.attrs.get('axis',0); return self.output(op,c[:axis]+c[axis+1:])
            return bool(op.results and self.users[op.results[0].uid])
        if code == 'tt.dot':
            return bool(op.results and self.users[op.results[0].uid])
        if code == 'scf.yield':
            region = self.operation_regions.get(op.uid); parent = self.parents.get(region.uid) if region else None
            if parent and index < len(parent.results): return self.needed(parent.results[index],c)
            return True
        if code in ('cf.br','cf.cond_br','scf.condition','scf.for','scf.while','scf.if','tt.return'):
            return True
        if code in ('tt.reduce.return','tt.scan.return'): return True
        if not value.typ.shape: return True
        if op.results and all(result.typ.shape == value.typ.shape for result in op.results): return self.output(op,c)
        return True

    def register_groups(self,value,layout,waves):
        counts = []
        for warp in range(waves):
            total = 0
            for register in range(layout.extent('register')):
                if any(register & (1 << bit) for bit in layout.free_bits('register')): continue
                if any(self.needed(value,layout.apply(register,lane,warp)) for lane in range(64)):
                    total += 1
            counts.append(total)
        return counts
