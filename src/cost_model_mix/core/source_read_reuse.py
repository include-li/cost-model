"""Prove an immutable, PID-independent TTGIR load footprint.

Launch geometry classes can have a concrete representative PID even for an
address that varies across the class. Prove independence from SSA, not from
the lack of a PID term in the representative's evaluated address.
"""
from ..models.static_memory import written_bases
from ..models.ttgir.memory_access import default_cache
from .memory import Region


_PURE = frozenset(('tt.make_range', 'tt.get_num_programs', 'tt.splat', 'tt.broadcast',
                   'tt.expand_dims', 'tt.reshape', 'tt.trans', 'ttg.convert_layout'))


def stationary_loads(program, instance):
    bindings = instance.get('provenance', {}).get('compiler_buffer_bindings', {})
    if not bindings:
        return frozenset()
    written = written_bases(program)
    if any(name not in bindings or not bindings[name].get('storage') for name in written):
        return frozenset()
    modified_storage = {bindings[name]['storage'] for name in written}
    inductions = {op.induction.uid: op.bounds for op in program.operations
                  if op.opcode == 'scf.for' and op.induction is not None}
    args = {arg.uid for arg in program.arguments}
    uniform_cache = {}

    def uniform(value):
        if value.uid in uniform_cache:
            return uniform_cache[value.uid]
        uniform_cache[value.uid] = False
        producer = value.producer
        if value.uid in args:
            proved = True
        elif value.uid in inductions:
            # At a matching iteration, every CTA has the same induction
            # value. Unknown carries and loop results are not induction.
            proved = all(uniform(v) for v in inductions[value.uid])
        elif producer is not None and (producer.opcode in _PURE or producer.opcode.startswith('arith.')):
            proved = all(uniform(v) for v in producer.operands)
        else:
            proved = False
        uniform_cache[value.uid] = proved
        return proved

    loads = set()
    for op in program.operations:
        if op.opcode != 'hcug.buffer_load' or len(op.operands) < 2 or not default_cache(op):
            continue
        base, offset = op.operands[:2]
        bound = bindings.get(base.name.lstrip('%')) if base.uid in args and base.typ.pointer else None
        if not bound or not bound.get('storage') or bound['storage'] in modified_storage:
            continue
        mask = next((v for v in op.operands[2:3] if v.typ.element == 'i1'), None)
        if uniform(offset) and (mask is None or uniform(mask)):
            loads.add(op.uid)
    return frozenset(loads)


def read_key(op, region, geometry, eligible):
    if op.uid not in eligible or not isinstance(region, Region) or not region.complete or not region.spans:
        return None
    if (any(row.get('unknown_control') for row in geometry)
            or any(not symbol.startswith('iteration:') for terms, _, _ in region.spans for symbol, _ in terms)):
        return None
    # Iteration-local bounds are scoped again at the actual repeated event.
    # The site identity also keeps distinct packet layouts from overlapping.
    return op.uid, region.storage, region.spans
