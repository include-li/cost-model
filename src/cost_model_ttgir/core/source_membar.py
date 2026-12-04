"""Workgroup LDS publication from traceable TTGIR allocations.

HCU inserts local barriers after its shared-allocation effect analysis.
Model the subset provable before allocation: RAW, WAR and WAW on the same
explicit allocation, plus scratch reuse when all buffers have disjoint
single-operation lifetimes. Both use the same path/loop joins. General
allocation overlap and async-memory filters require more lowering facts.
"""
from dataclasses import dataclass, replace
import math

from .algebra import Flow, Loop, Work


@dataclass(frozen=True)
class Effects:
    reads: frozenset = frozenset()
    writes: frozenset = frozenset()
    atomics: frozenset = frozenset()
    scratch_pending: bool = False

    def union(self, other):
        return Effects(self.reads | other.reads, self.writes | other.writes,
                       self.atomics | other.atomics, self.scratch_pending or other.scratch_pending)

    def conflicts(self, other):
        # HCU Membar's __TLE__ filter excludes atomic/atomic pairs. Reads and
        # writes of other kinds still conflict with the same shared interval.
        return bool((self.writes | self.atomics) & (other.reads | other.writes)
                    or self.reads & other.writes or (self.reads | self.writes) & other.atomics)


def _merge(states):
    combined = Effects()
    for state in states:
        combined = combined.union(state)
    return combined


def only_transient_lds(program):
    """Prove there are no buffers spanning more than a single operation.

    The pinned allocator gives each ordinary scratch op the half-open
    lifetime [operation, operation + 1). With no explicit, virtual or
    function-wide buffer, the first free location for every scratch interval
    is offset zero, regardless of its byte count and alignment. Calls and
    warp specialization can create additional buffers and are excluded.
    """
    def shared(value):
        return value.typ.storage == 'shared' or value.typ.address_space == 3

    return (not any(shared(value) for value in program.arguments)
            and not any(op.opcode.startswith(('tt.call', 'func.call', 'ttg.warp_specialize',
                                             'ttg.local_', 'ttg.async_', 'hcug.async_'))
                        or any(shared(v) for v in (*op.operands, *op.results))
                        for op in program.operations))


def plain_explicit_lds_ceiling(program):
    """Size bound for every ordinary explicit LDS allocation in one function.

    Allocation.cpp sorts by decreasing bytes. Large ordinary scratch
    nodes are singleton op intervals, so noninterfering scratch already
    takes offset zero before overlapping smaller explicit buffers can be
    assigned. First-fit coloring then keeps the earlier scratch at zero.
    Do not use this argument in async regions or for function/call-owned
    buffers, or for an encoding with an unmodeled physical allocation size.
    """
    if any(v.typ.storage=='shared' or v.typ.address_space==3 for v in program.arguments):
        return None
    max_size=0
    for op in program.operations:
        if op.opcode.startswith(('tt.call','func.call','ttg.warp_specialize','ttg.async_','hcug.async_',
                                  'ttg.mbarrier','gpu.launch','ttng.','ttg.partition')):
            return None
        if op.opcode!='ttg.local_alloc':
            continue
        if len(op.results)!=1:
            return None
        ty=op.results[0].typ
        if (ty.storage!='shared' or 'swizzled_shared' not in program.layouts.raw(ty.layout)
                or ty.bits<8 or ty.bits%8 or not ty.allocation_shape
                or any(type(n) is not int or n<=0 for n in ty.allocation_shape)):
            return None
        max_size=max(max_size, math.prod(ty.allocation_shape)*ty.bytes)
    return max_size or None


def large_conversion_at_zero(op, plan, explicit_ceiling):
    """Only use size order for modeled one-tile, workgroup conversions.

    Equal or smaller scratch has no allocation priority guarantee. Even in
    the accepted case we infer no offset for the explicit objects, and no
    readiness, lifetime or FIFO rule for a different scratch lowering.
    """
    if (not explicit_ceiling or op.opcode!='ttg.convert_layout' or plan.scratch_bytes<=explicit_ceiling):
        return False
    rows=plan.geometry
    return (any(row.get('ownership_conversion',{}).get('kind')=='workgroup' for row in rows)
            and any('shared_exchange_map' in row and row.get('register_repetitions')==1
                    and row.get('warp_synchronous') is False for row in rows))


def scratch_last_phase(op, phases, plan):
    """Find the last use of a single-operation HCU scratch allocation.

    Membar inserts a reuse fence before the operation, not before its first
    emitted write. A scan can still compute a prefix after its final read.
    """
    if op.opcode not in ('ttg.convert_layout', 'tt.reduce', 'tt.scan') or plan.scratch_bytes <= 0 or len(phases) < 2:
        return None
    stored = False
    last = None
    for i, phase in enumerate(phases):
        kinds = {row['kind'] for row in phase.lookups}
        if 'lds_store' in kinds:
            stored = True
            last = None  # Require a subsequent read of the last write phase.
        if stored and 'lds_load' in kinds and 'lds_store' not in kinds:
            last = i
    return last


def local_barriers(nodes, latency):
    """Infer static rendezvous sites, including loop-carried publication.

    An explicit buffer's effect in HCU Membar is the allocation interval,
    not a sampled tile address. A loop header receives both the incoming
    state and the backedge. Converge monotonically on the effect sets;
    a newly required static barrier remains at that site for all iterations.
    """
    sites = {}
    empty = Effects()

    def analyze(sequence, entry):
        state = entry
        for item in sequence:
            if isinstance(item, Loop):
                if item.count <= 0:
                    continue
                if item.count == 1:
                    state = analyze(item.body, state)
                    continue
                header = state
                while True:
                    carried = analyze(item.body, header)
                    combined = header.union(carried)
                    if combined == header:
                        state = carried
                        break
                    header = combined
                continue
            if isinstance(item, Flow):
                end = {}
                referenced = set()
                for block, body, parents in item.blocks:
                    preds = [end[key] for key in parents if key in end]
                    referenced.update(parents)
                    end[block] = analyze(body, _merge(preds) if preds else state)
                state = _merge([effect for key, effect in end.items() if key not in referenced])
                continue
            if item.barrier:
                state = empty
            if not (item.shared_allocations or item.scratch_begin or item.scratch_end):
                continue
            roots = frozenset(item.shared_allocations)
            if item.relaxed_lds_atomic:
                current = Effects(atomics=roots, scratch_pending=item.scratch_end)
            else:
                current = Effects(reads=roots if item.reads else frozenset(), writes=roots if item.writes else frozenset(),
                                  scratch_pending=item.scratch_end)
            if id(item) not in sites and state.scratch_pending and item.scratch_begin:
                sites[id(item)] = {'line': item.source, 'allocations': ('transient-scratch-at-zero',),
                                   'read': False, 'write': True, 'kind': 'transient_scratch_reuse'}
            elif id(item) not in sites and state.conflicts(current):
                sites[id(item)] = {'line': item.source, 'allocations': tuple(sorted(roots)),
                                   'read': item.reads, 'write': item.writes}
            if id(item) in sites:
                state = empty
            state = state.union(current)
        return state

    analyze(nodes, empty)

    if not sites:
        return nodes, ()
    ticks = latency() if callable(latency) else latency

    def render(sequence):
        out = []
        for item in sequence:
            if isinstance(item, Loop):
                out.append(replace(item, body=render(item.body)))
            elif isinstance(item, Flow):
                out.append(Flow(tuple((block, render(body), parents) for block, body, parents in item.blocks)))
            else:
                if id(item) in sites:
                    out.append(Work(ticks, barrier=True, source=item.source, waits=(('lgkm', 0),),
                                    barrier_scope='lds_publication', gate=True))
                out.append(item)
        return out

    return render(nodes), tuple(sites.values())
