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
from .predicate_estimates import compile_literal


class ElementDemand:
    def __init__(self,program,symbolic_evaluator):
        self.program = program; self.eval = symbolic_evaluator; self.users = defaultdict(list)
        self.parents = {}; self.cache = {}; self.visiting = set()
        self.register_group_cache = {}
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
        """Solve the monotone OR graph with an explicit DFS stack.

        Each equation is either a known effect/root, false, or an OR of
        output-coordinate demands. A reachable cycle remains conservatively
        demanded, matching the previous carried-value policy. Python call
        depth no longer grows with thousands of generated SSA uses.
        """
        coordinate=tuple(coordinate);root=value.uid,coordinate
        if root in self.cache:return self.cache[root]
        stack=[(root,iter(self._dependencies(value,coordinate)))];active={root}
        while stack:
            key,edges=stack[-1]
            try:edge=next(edges)
            except StopIteration:
                self.cache[key]=False;active.remove(key);stack.pop();continue
            if edge is True:
                # Every active ancestor has an OR edge to this demanded
                # descendant. Unvisited siblings need not be enumerated.
                self.cache.update((item,True) for item in active)
                return True
            child,c=edge;child_key=child.uid,tuple(c)
            if child_key in active or self.cache.get(child_key) is True:
                self.cache.update((item,True) for item in active)
                return True
            if child_key in self.cache:continue
            active.add(child_key)
            stack.append((child_key,iter(self._dependencies(child,tuple(c)))))
        return False

    def output(self,op,coordinate):
        if not op.results: return True
        return any(self.needed(value,coordinate if value.typ.shape else ()) for value in op.results)

    @staticmethod
    def _outputs(op,c):
        return [(value,c if value.typ.shape else ()) for value in op.results] if op.results else True

    def _dependencies(self,value,c):
        dependencies=[]
        for op,index in self.users[value.uid]:
            edges=self._user_dependencies(op,index,value,c)
            # Check all direct effect roots before descending a long pure
            # use chain. This is the same OR, independent of use-list order.
            if edges is True:return [True]
            if edges:dependencies.extend(edges)
        return dependencies

    def _user_dependencies(self,op,index,value,c):
        code = op.opcode; args = op.operands
        if code in ('tt.store','hcug.buffer_store','tt.atomic_rmw','hcug.buffer_atomic_rmw'):
            if code.startswith('hcug.'):
                mask_index = 3
            else: mask_index = 2
            mask = args[mask_index] if len(args)>mask_index else None
            return mask is None or compile_literal(self.eval,mask,c) != 0
        if code in ('ttg.local_store','ttg.local_alloc'): return True
        if code in ('tt.load','hcug.buffer_load'):
            if not op.results: return True
            if value.typ.shape: return self._outputs(op,c)
            return True
        if code == 'arith.select':
            if index == 0: return self._outputs(op,c)
            condition = compile_literal(self.eval,args[0],c)
            return self._outputs(op,c) if condition is None or bool(condition)==(index==1) else False
        if code == 'ttg.convert_layout': return self._outputs(op,c)
        if code == 'tt.expand_dims':
            axis = op.attrs.get('axis',0); return self._outputs(op,c[:axis]+(0,)+c[axis:])
        if code == 'tt.reshape':
            return self._outputs(op,self.unflatten(self.flatten(c,value.typ.shape),op.results[0].typ.shape))
        if code == 'tt.trans':
            order = op.attrs.get('order',list(reversed(range(len(c))))); return self._outputs(op,tuple(c[d] for d in order))
        if code == 'tt.join': return self._outputs(op,c+(index,))
        if code == 'tt.split':
            selected = c[-1] if c else 0
            return [(op.results[selected],c[:-1])] if selected < len(op.results) else True
        if code in ('tt.splat','tt.broadcast'):
            # A broadcast can feed disjoint registers. Unless the output has
            # exactly the same coordinate domain, do not invent a subset.
            if value.typ.shape == op.results[0].typ.shape: return self._outputs(op,c)
            return bool(self.users[op.results[0].uid])
        if code in ('tt.reduce','tt.scan'):
            if code == 'tt.reduce':
                axis = op.attrs.get('axis',0); return self._outputs(op,c[:axis]+c[axis+1:])
            return bool(op.results and self.users[op.results[0].uid])
        if code == 'tt.dot':
            return bool(op.results and self.users[op.results[0].uid])
        if code == 'scf.yield':
            region = self.operation_regions.get(op.uid); parent = self.parents.get(region.uid) if region else None
            if parent and index < len(parent.results): return [(parent.results[index],c)]
            return True
        if code in ('cf.br','cf.cond_br','scf.condition','scf.for','scf.while','scf.if','tt.return'):
            return True
        if code in ('tt.reduce.return','tt.scan.return'): return True
        if not value.typ.shape: return True
        if op.results and all(result.typ.shape == value.typ.shape for result in op.results): return self._outputs(op,c)
        return True

    def register_groups(self,value,layout,waves):
        # This analysis uses only the immutable compiler-symbolic demand.
        # Runtime bindings and probability estimates never specialize it.
        key=value.uid,layout,waves
        cached=self.register_group_cache.get(key)
        if cached is not None:return list(cached)
        counts = []
        free=sum(1<<bit for bit in layout.free_bits('register'))
        registers=tuple(r for r in range(layout.extent('register')) if not r&free)
        for warp in range(waves):
            total = 0
            for register in registers:
                if any(self.needed(value,layout.apply(register,lane,warp)) for lane in range(64)):
                    total += 1
            counts.append(total)
        self.register_group_cache[key]=tuple(counts)
        return counts
