"""Dependency and resource clocks with logarithmic repetition.

Every clock is max_j(input[j] + offset[j]). Composition is max-plus
multiplication, so a repeated loop/CTA schedule needs O(log repetitions)
compositions. No tensor coordinates, grid points, or execution paths are
expanded here. Issue occupation and dependent completion remain separate.
"""
from dataclasses import dataclass, field
import math
import heapq
from .memory import EffectClocks, alias_clocks
from .hardware_contract import GFX936


COUNTER_MAX = dict(GFX936.counter_limits)


@dataclass(frozen=True)
class ExecutionEvent:
    """Physical issue and completion evidence emitted by the replay clock."""
    source: object
    resource: str
    scope: str
    start: float
    issue_end: float
    completion: float
    counter: str = ''


def latest(*clocks):
    result = {}
    for clock in clocks:
        for key, value in clock.items():
            result[key] = max(result.get(key, -math.inf), value)
    return result


def delay(clock, amount):
    return {key: value + amount for key, value in clock.items()}


def substitute(clock, inputs):
    result = {}
    for key, amount in clock.items():
        for source, value in inputs[key].items():
            result[source] = max(result.get(source, -math.inf), value + amount)
    return result


def repeat(transfer, inputs, count):
    """Apply exactly count copies of an immutable clock transfer."""
    if type(count) is not int or count < 0:
        raise ValueError('Repetition count must be a nonnegative integer')
    while count:
        if count & 1:
            inputs = [substitute(row, inputs) for row in transfer]
        count >>= 1
        if count:
            # Invariant external inputs and untouched effect slots are
            # identity rows at every power. Never square those rows.
            transfer = [row if row == {i: 0.} else substitute(row, transfer) for i, row in enumerate(transfer)]
    return inputs


@dataclass
class Work:
    latency: float
    services: dict = field(default_factory=dict)
    inputs: tuple = ()
    outputs: tuple = ()
    memory: str = ''
    reads: bool = False
    writes: bool = False
    barrier: bool = False
    source: object = None
    issue: object = None  # Local CTA issue clocks; services are CU/device work.
    request: str = ''
    waits: tuple = ()
    in_order: bool = False
    gate: bool = False
    # Backend services can be aggregated across the CTA for port occupancy,
    # while a dependent consumer only waits for the slowest packet of this
    # instruction.  Keep that completion tail separate from total service.
    completion: object = None
    issue_scope: str = ''
    service_scope: str = ''
    counter: str = ''
    lds_completion_tail: object = None
    shared_allocations: tuple = ()  # pre-allocation proof for source-local effects
    barrier_scope: str = ''        # source LDS queue fence distinct from a legacy raw gate
    device_expansion: 'WorkExpansion | None' = None  # optional joint-replay subgraph
    source_operation: object = None  # stable TTGIR op for post-lowering pressure insertion
    wire: object = None              # physical device bytes and optional memory effect proof
    source_lowering: object = None  # optional source-only packet proof inputs
    issue_results: tuple = ()       # tokens released by physical issue, not the register return
    lds_results: tuple = ()         # (SSA token, issue/RAW clock, bank-return clock)
    cold_raw: object = None        # pre-L1 witness latency; restored if private traffic is inserted
    stream_feed: object = None     # TTGIR proof for a complete isolated device read feed
    backing_charges: tuple = ()    # physical byte accounting, independent of service clocks
    wave_services: tuple = ()     # TTGIR-proved (SIMD family, logical wave, total issue work)
    logical_wave: int | None = None  # explicitly lowered wave-local SSA packet
    wave_state_release: bool = False  # later issue must not cross this wave-private state bundle
    scratch_begin: bool = False  # first phase of a proved reused transient allocation
    scratch_end: bool = False    # final LDS read of that operation
    uniform_lds_packet: bool = False  # validated wide load of scalar LDS values
    relaxed_lds_atomic: bool = False  # CTA-scoped TLE atomic; preserve this coherence class
    wave_memory_release: object = None  # exact per-wave raw VMEM admission and backing quota
    atomic_wave_release: object = None  # bound bank/issue packet contract, not a scalar wait hint
    atomic_drain_tail: float | None = None  # bank queue tail, distinct from this wave's isolated RAW floor
    lds_ticket_packets: tuple = ()  # source store proof and physically priced register/wave requests
    queued_lds_store: bool = False  # alias admission/retirement are explicit in the enclosing expansion
    queued_lds_read: bool = False  # proved read-only wave packet (explicit memory or fenced transient scratch)
    ticket_store_bank_guard: bool = False  # no independent LDS service credit against earlier atomic work
    oob_buffer_report: bool = False  # no-sampler VMEM issue/reply with no backing bytes
    wave_vmem_reply: bool = False   # wave-specific cache reply/result joins hold its prior VMEM reports
    cache_fill_then_reuse: bool = False  # mixed immutable cohort; L2 repeat delivery follows first HBM fill
    vmem_store_ack: bool = False   # measured enqueue-to-ack clock runs alongside backing service
    loop_issue_boundary: bool = False  # synchronous SCF transfer of the wave PC
    clock_transfers: tuple = ()  # zero-instruction (inputs, output, reporting wave or None) rows
    scalar_instructions: int = 1  # proved homogeneous SALU instructions per issuing wave


@dataclass(frozen=True)
class WorkExpansion:
    kind: str
    nodes: tuple[Work, ...]


@dataclass(frozen=True)
class RegisterPacketExpansion(WorkExpansion):
    register_results: tuple  # (register indices, producer completion token)


def queued_lds_wave(work, port):
    return work.logical_wave is not None and (
        (port == 'LDS_ATOMIC_SHARED' and work.relaxed_lds_atomic)
        or (port == 'LDS_MEMORY' and (work.queued_lds_store or
                                     (work.queued_lds_read and (work.reads or not work.memory) and not work.writes))))


def proved_expansion(work, parts, kind, *, frontier_inputs=()):
    """Check the common contract of packet, LDS-prefix and compute rewrites.

    A finer schedule may change readiness and issue clocks but must preserve
    the parent operation's port work, memory effects, and whole SSA results.
    Only explicit producer frontier tokens can replace a whole-SSA input.
    """
    parts = tuple(parts)
    if not parts or work.barrier or work.gate or work.in_order or work.waits:
        return None
    required = set(work.inputs) | set(frontier_inputs)
    produced = set()
    service = {}
    traffic = {}
    effects = set()
    for part in parts:
        if (part.barrier or part.gate or part.in_order or part.waits or part.device_expansion is not None
                or not required.issuperset(part.inputs) or produced.intersection(part.outputs)):
            return None
        produced.update(part.outputs)
        required.update(part.outputs)
        if produced.intersection(part.issue_results):
            return None
        produced.update(part.issue_results)
        required.update(part.issue_results)
        required.update(token for token, _, _ in part.lds_results)
        if part.reads or part.writes:
            effects.add((part.memory, part.reads, part.writes))
        for port, amount in part.services.items():
            service[port] = service.get(port, 0.) + amount
        for charge in part.backing_charges:
            traffic[charge.port, charge.conditional] = traffic.get((charge.port, charge.conditional), 0) + charge.bytes
    parent_traffic = {}
    for charge in work.backing_charges:
        parent_traffic[charge.port, charge.conditional] = parent_traffic.get((charge.port, charge.conditional), 0) + charge.bytes
    expected = {(work.memory, work.reads, work.writes)} if work.reads or work.writes else set()
    if (not produced.issuperset(work.outputs) or effects != expected or traffic != parent_traffic or
            any(not math.isclose(amount, other.get(k, 0.), rel_tol=1e-9, abs_tol=1e-9)
                for mapping, other in ((service, work.services), (work.services, service))
                for k, amount in mapping.items())):
        return None
    return WorkExpansion(kind, parts)


@dataclass
class Loop:
    body: list
    count: int
    carried: tuple = ()  # (body argument, initial value, yielded value, result)
    source: object = None
    private_read_frame: str | None = None  # exact repeat coordinate, not a latency parameter
    control_site: int | None = None  # source operation with one symbolic iteration template


@dataclass
class Flow:
    # Acyclic block order after removing the proved loop backedge.
    blocks: tuple  # (block id, nodes, predecessor ids)


def walk(nodes):
    for node in nodes:
        if isinstance(node,Loop):yield from walk(node.body)
        elif isinstance(node,Flow):
            for _,body,_ in node.blocks:yield from walk(body)
        else:yield node


def _merge_path_work(paths, min_paths):
    if not paths:
        return {}
    if len(paths) == 1:
        return dict(paths[0])
    if min_paths:
        # A resource absent from any feasible arm has zero mandatory
        # service at this join. Paths can have different resource mixes.
        common = paths[0].keys() & paths[1].keys()
        for path in paths[2:]:
            common.intersection_update(path)
        return {key: min(path[key] for path in paths) for key in common}
    combined = {}
    for path in paths:
        for key, value in path.items():
            combined[key] = max(combined.get(key, 0.), value)
    return combined



def work_totals(nodes, include=None, *, measure=None, min_paths=False):
    result = {}
    for node in nodes:
        if isinstance(node, Flow):
            ends = {}
            for block, body, parents in node.blocks:
                demand = _merge_path_work([ends.get(parent, {}) for parent in parents], min_paths)
                for key, value in work_totals(body, include, measure=measure, min_paths=min_paths).items():
                    demand[key] = demand.get(key, 0.) + value
                ends[block] = demand
            if min_paths:
                internal = {parent for _, _, parents in node.blocks for parent in parents}
                work = _merge_path_work([demand for block, demand in ends.items() if block not in internal], min_paths)
            else:
                work = _merge_path_work(list(ends.values()), min_paths)
        elif isinstance(node, Loop):
            work = work_totals(node.body, include, measure=measure, min_paths=min_paths)
        else:
            work = (node.services if measure is None else measure(node)) if include is None or include(node) else {}
        count = node.count if isinstance(node, Loop) else 1
        for key, value in work.items():
            result[key] = result.get(key, 0.) + count * value
    return result


def resources(nodes):
    result=set(work_totals(nodes))
    for node in walk(nodes):
        if node.issue is not None:result.update(node.issue)
    return tuple(sorted(result))


def counter_limits(nodes):
    result={}
    for node in walk(nodes):
        if node.request:result.setdefault(node.request,0)
        for family,count in node.waits:result[family]=max(result.get(family,0),count)
    return result


def memory_backend(resource):
    return resource in ('LDS_MEMORY', 'LDS_ATOMIC_SHARED', 'VMEM_ATOMIC_CU') or resource.startswith('MEMORY_')


def shared_region(region):
    storage = getattr(region, 'storage', region)
    return isinstance(storage, str) and storage.startswith('shared:')


class Schedule:
    join_clocks = staticmethod(latest)
    shift_clock = staticmethod(delay)

    def __init__(self, limits=None, *, trace_events=False, alias_facts=None, loop_facts=None):
        self.values = {}
        self.ports = {}
        self.stores = EffectClocks()
        self.reads = EffectClocks()
        self.atomic_completions = EffectClocks()
        self.alias_facts = {} if alias_facts is None else alias_facts
        self.loop_facts = {} if loop_facts is None else loop_facts
        self.control = {0: 0.}
        self.finish = {0: 0.}
        self.barrier_finish = {0: 0.}
        self.pc = {0: 0.}
        self.limits = dict(limits or {})
        self.pending = {}
        self.older = {}
        self.execution_events = [] if trace_events else None

    def copy(self):
        result=Schedule(self.limits, alias_facts=self.alias_facts, loop_facts=self.loop_facts)
        for field in ('values','ports','pending','older'):
            setattr(result,field,dict(getattr(self,field)))
        for field in ('stores','reads','atomic_completions'):
            setattr(result,field,EffectClocks(getattr(self,field)))
        # Diagnostics record visited events once; they are not flow state.
        result.execution_events = self.execution_events
        for field in ('control','finish','barrier_finish','pc'):setattr(result,field,getattr(self,field))
        return result

    @staticmethod
    def merge(states):
        result=states[0].copy()
        for state in states[1:]:
            for field in ('values','ports','stores','reads','atomic_completions','pending','older'):
                values=getattr(result,field)
                for key,clock in getattr(state,field).items():values[key]=latest(values.get(key,{}),clock)
            for field in ('control','finish','barrier_finish','pc'):setattr(result,field,latest(getattr(result,field),getattr(state,field)))
        return result

    def reserve(self, arrival, services):
        """A single CTA has no contention outside its own port clocks."""
        return arrival

    def checkpoint(self, clock):
        return clock

    def issue_floor(self, issue):
        return issue

    def issue_clocks(self, work, families):
        return (self.ports.get(key, {}) for key in families)

    def record_issue(self, work, port, finish):
        self.ports[port] = finish

    def memory_completion_lag(self, work, port, completion, reuse_delivery):
        if port == 'MEMORY_HBM' and work.vmem_store_ack:
            # finish already includes the measured issue-to-acknowledgment
            # clock. Keep the backing-byte leg, including queue contention.
            return completion
        return completion if reuse_delivery else max(completion, work.latency)

    def service_arrival(self, start, port, work):
        return self.join_clocks(self.ticket_store_service_floor(start, port, work), self.ports.get(port, {}))

    def ticket_store_service_floor(self, start, port, work):
        if port == 'LDS_MEMORY' and work.ticket_store_bank_guard:
            # The primitive-only GPU3 mix shows substantial interference
            # even when the word banks are disjoint. Unknown mixed scenes use
            # a conservative bank-service floor, not an independent-port
            # speedup. This does not wait for RMW result writeback or add a
            # compiler barrier/issue instruction.
            return self.join_clocks(start, self.ports.get('LDS_ATOMIC_SHARED', {}))
        return start

    def issue_completion_latency(self, work):
        return work.latency

    def reported_completion(self, work, finish):
        return finish

    def bind_wave_report(self, wave, finish):
        return finish

    def issue(self, work):
        if work.loop_issue_boundary:
            self.control = self.checkpoint(self.join_clocks(self.control, self.pc))
            return
        if work.clock_transfers:
            join = self.join_clocks
            copies = {}
            for sources, dst, wave in work.clock_transfers:
                ready = self.checkpoint(join(self.control, *(self.values.get(src, self.control) for src in sources)))
                copies[dst] = ready if wave is None else self.bind_wave_report(wave, ready)
            complete = self.checkpoint(join(self.control, *copies.values()))
            self.values.update(copies)
            for output in work.outputs[len(copies):]:
                self.values[output] = complete
            self.finish = self.checkpoint(join(self.finish, complete))
            return
        join, shift = self.join_clocks, self.shift_clock
        arrival = join(self.control, *(self.values.get(v, self.control) for v in work.inputs))
        if work.in_order:arrival=join(arrival,self.pc)
        if work.memory:
            arrival = join(arrival, *alias_clocks(self.stores, work.memory, self.alias_facts))
            if work.writes:
                arrival = join(arrival, *alias_clocks(self.reads, work.memory, self.alias_facts))
            if not work.relaxed_lds_atomic:
                arrival = join(arrival, *alias_clocks(self.atomic_completions, work.memory, self.alias_facts))
        for family,keep in work.waits:
            keep=max(0,min(int(keep),COUNTER_MAX.get(family,int(keep))))
            limit=self.limits.get(family,0)
            if keep>limit:raise ValueError('Counter queue was not prepared for its wait threshold')
            queue=[self.pending.get((family,index),{}) for index in range(limit)]
            arrival=join(arrival,self.older.get(family,{}),*queue[:limit-keep])
            self.older[family]={}
            queue=[{}]*(limit-keep)+(queue[limit-keep:] if keep else [])
            for index,clock in enumerate(queue):self.pending[family,index]=clock
        # gfx936 s_barrier is a CTA rendezvous and issue-order gate.  It does
        # not implicitly drain VMEM; explicit vmcnt waits remain separate.
        publication = work.barrier and work.barrier_scope == 'lds_publication' and ('lgkm', 0) in work.waits
        if work.barrier_scope == 'lds_publication':
            # All waves must have *issued* their older instructions. The
            # explicit lgkm(0) above waits for LDS results. Unrelated VALU
            # writeback and outstanding VMEM responses are not implicitly
            # awaited by an LDS barrier.
            arrival = join(arrival, self.pc, *(t for k,t in self.ports.items() if not memory_backend(k)))
            if publication:
                # The explicit LDS publication fence dominates prior shared
                # effect clocks. Retain the dependency here, then drop the
                # covered records. VMEM aliases and their counters survive.
                for effects in (self.reads, self.stores, self.atomic_completions):
                    covered = [region for region in effects if shared_region(region)]
                    arrival = join(arrival, *(effects.pop(region) for region in covered))
        elif work.barrier:
            arrival = join(arrival, self.barrier_finish)
        occupancy = work.services if work.issue is None else work.issue
        issue = self.issue_floor({key: value for key, value in occupancy.items() if value and not memory_backend(key)})
        start = join(arrival, *self.issue_clocks(work, issue))
        compute = {key: value for key, value in work.services.items() if not memory_backend(key)}
        start = self.reserve(start, compute)
        issue_span = max(issue.values(), default=0.)
        if work.issue_results:
            admitted = shift(start, issue_span)
            for value in work.issue_results:
                self.values[value] = admitted
        finish = shift(start, max(self.issue_completion_latency(work), issue_span))
        for key, amount in issue.items():
            self.record_issue(work, key, shift(start, amount))
        lds_start = None
        filled = None
        for key, amount in occupancy.items():
            if amount and memory_backend(key):
                # Admission consumes the issue port above, not an empty
                # backing channel. Delayed service still delays consumers
                # and counter waits. The idle latency includes the first
                # request's service, so do not add both to that request.
                reuse_delivery = work.cache_fill_then_reuse and key == 'MEMORY_L2'
                service = self.service_arrival(start, key, work)
                if reuse_delivery:
                    if filled is None:
                        raise ValueError('Cache reuse needs its first-fill release before repeat delivery')
                    service = join(service, filled)
                service = self.reserve(service, {key: work.services.get(key, 0.)})
                service_end = shift(service, amount)
                if queued_lds_wave(work, key):
                    # A late sibling wave need not admit first. Keep the
                    # join for any later operation that uses a coarse clock.
                    service_end = self.checkpoint(join(self.ports.get(key, {}), service_end))
                self.ports[key] = service_end
                completion = ((work.completion or {}).get(key, work.services.get(key, 0.)))
                if key == 'LDS_MEMORY' and work.lds_completion_tail is not None:
                    lds_start = service
                    # The bank port serves the whole batch once. Its return
                    # tail follows bank service, not the backed-up duration
                    # of the entire op (which also includes issue/RAW).
                    finish = join(finish, shift(service, amount + work.lds_completion_tail))
                elif key == 'LDS_ATOMIC_SHARED' and work.atomic_drain_tail is not None:
                    finish = join(finish, shift(service,amount+work.atomic_drain_tail))
                else:
                    # Same proved packet cohort: the first cold fill pays
                    # the RAW once. Repeated L2 delivery starts when those
                    # lines are available and then pays just its own port.
                    tail = self.memory_completion_lag(work, key, completion, reuse_delivery)
                    arrived = shift(service, tail)
                    if work.cache_fill_then_reuse and key == 'MEMORY_HBM':
                        filled = arrived
                    finish = join(finish, arrived)
                if self.execution_events is not None:
                    service_time = max(service.values(), default=0.)
                    finish_time = max(finish.values(), default=0.)
                    self.execution_events.append(ExecutionEvent(
                        work.source, key,
                        work.service_scope or ('device_shared' if key.startswith('MEMORY_') else 'cu_shared'),
                        service_time, service_time + work.services.get(key, 0.), finish_time, work.request))
        if self.execution_events is not None and issue:
            start_time = max(start.values(), default=0.)
            finish_time = max(finish.values(), default=0.)
            for key, amount in issue.items():
                self.execution_events.append(ExecutionEvent(
                    work.source, key, work.issue_scope or 'simd_issue', start_time,
                    start_time + amount, finish_time, work.counter))
        finish = self.reported_completion(work, finish)
        for value in work.outputs:
            self.values[value] = finish
        for value, issue_raw, service_raw in work.lds_results:
            # An extra result can be consumed early, but neither the whole
            # allocation effect nor the LGKM fence is shortened.
            self.values[value] = (join(shift(start, issue_raw), shift(lds_start, service_raw))
                                  if lds_start is not None else finish)
        if work.relaxed_lds_atomic:
            # Relaxed same-CTA RMWs can enqueue before the previous return.
            # Their issue order, shared atomic service and SSA RAW edges
            # still serialize where required. Loads/stores join these effects.
            pending = self.atomic_completions.get(work.memory, {})
            self.atomic_completions[work.memory] = self.checkpoint(join(pending, finish))
        else:
            if work.reads:
                self.reads[work.memory] = self.checkpoint(join(self.reads.get(work.memory, {}), finish))
            if work.writes:
                self.stores[work.memory] = finish
        if work.barrier:
            self.control = finish
        if work.barrier or any(not key.startswith('MEMORY_') for key in occupancy):
            self.barrier_finish = self.checkpoint(join(self.barrier_finish, finish))
        if work.gate:self.control=finish
        # A control transfer cannot pass an instruction that has not issued.
        # An SSA alias or a synthetic queue-completion join issues nothing;
        # recording its readiness as an issue would serialize branches and
        # LDS barriers behind unrelated register writeback or memory return.
        if work.gate:
            self.pc = finish
        elif work.in_order:
            self.pc = start
        elif work.barrier or work.waits or work.latency or any(occupancy.values()) or any(work.services.values()):
            self.pc = self.checkpoint(join(self.pc, start))
        if work.request:
            family=work.request;limit=self.limits.get(family,0)
            queue=[self.pending.get((family,index),{}) for index in range(limit)]
            old=queue.pop(0) if queue else finish
            self.older[family]=self.checkpoint(join(self.older.get(family,{}),old))
            if limit:
                queue.append(finish)
                for index,clock in enumerate(queue):self.pending[family,index]=clock
        self.finish = self.checkpoint(join(self.finish, finish))

    def run(self, nodes):
        for family,count in counter_limits(nodes).items():
            if family in COUNTER_MAX:
                count=min(COUNTER_MAX[family],count)
            previous=self.limits.get(family,0)
            if count>previous:
                if self.older.get(family):raise ValueError('Cannot enlarge an already compressed counter queue')
                for index in reversed(range(previous)):
                    self.pending[family,index+count-previous]=self.pending.pop((family,index),{})
            self.limits[family]=max(previous,count)
        for node in nodes:
            self.run_node(node)
        return self

    def run_node(self, node):
        if isinstance(node, Loop):
            self.loop(node)
        elif isinstance(node, Flow):
            states={}
            for block,body,parents in node.blocks:
                incoming=[states[parent] for parent in parents if parent in states]
                state=self.merge(incoming) if incoming else self.copy()
                states[block]=state.run(body)
            exits=set(states)-{parent for _,_,parents in node.blocks for parent in parents}
            result=self.merge([states[block] for block in states if block in exits])
            self.__dict__.update(result.__dict__)
        else:
            self.issue(node)

    def loop(self, loop):
        if not loop.count:
            for _, initial, _, result in loop.carried:
                self.values[result] = self.values.get(initial, self.control)
            return
        # Bound state contains only actual recurrence/port/memory clocks. Pure
        # SSA temporaries are rebuilt once and never grow with the trip count.
        inputs = [self.control]
        keys = [('control', None), ('finish', None), ('barrier_finish',None), ('pc',None)]
        scope_key = 'scope', id(loop.body)
        scope = self.loop_facts.get(scope_key)
        if scope is None:
            effects = tuple(walk(loop.body))
            locals_ = {item.memory for item in effects if item.memory}
            atomics = {item.memory for item in effects if item.relaxed_lds_atomic}
            used = set()

            def inputs_of(nodes):
                for item in nodes:
                    if isinstance(item, Loop):
                        used.update(initial for _, initial, _, _ in item.carried)
                        inputs_of(item.body)
                    elif isinstance(item, Flow):
                        for _, body, _ in item.blocks:
                            inputs_of(body)
                    else:
                        used.update(item.inputs)

            inputs_of(loop.body)
            scope = loop.body, resources(loop.body), locals_, atomics, used
            if len(self.loop_facts) < 256:
                self.loop_facts[scope_key] = scope
        _, ports, local_memory, local_atomics, used = scope
        keys += [('ports', k) for k in sorted(set(self.ports) | set(ports))]
        memories = set(self.stores) | set(self.reads) | local_memory
        keys += [(kind, key) for kind in ('stores', 'reads') for key in sorted(memories,key=repr)]
        atomic_memories = set(self.atomic_completions) | local_atomics
        keys += [('atomic_completions', key) for key in sorted(atomic_memories, key=repr)]
        keys += [('older',family) for family in sorted(self.limits)]
        keys += [('pending',(family,index)) for family,limit in sorted(self.limits.items()) for index in range(limit)]
        keys += [('values', arg) for arg, _, _, _ in loop.carried]
        carried = {arg: (initial, yielded, result) for arg, initial, yielded, result in loop.carried}
        inputs[:] = [getattr(self, kind) if kind in ('control', 'finish', 'barrier_finish', 'pc') else
                     getattr(self, kind).get(carried[key][0] if kind == 'values' else key, self.control)
                     for kind, key in keys]
        external = {key: value for key, value in self.values.items() if key not in carried and key in used}
        keys.extend(('external', key) for key in external)
        inputs.extend(external.values())
        recurrence = tuple((arg, value) for arg, _, value, _ in loop.carried)
        transfer_key = 'transfer', id(loop.body), recurrence, tuple(keys), tuple(self.limits.items())
        cached = self.loop_facts.get(transfer_key)
        if cached is None:
            body = Schedule(self.limits, alias_facts=self.alias_facts, loop_facts=self.loop_facts)
            for index, (kind, key) in enumerate(keys):
                if kind in ('control', 'finish', 'barrier_finish', 'pc'):
                    setattr(body, kind, {index: 0.})
                else:
                    getattr(body, 'values' if kind == 'external' else kind)[key] = {index: 0.}
            body.run(loop.body)
            transfer = []
            for index, (kind, key) in enumerate(keys):
                if kind == 'external':
                    transfer.append({index: 0.})
                elif kind in ('control', 'finish','barrier_finish','pc'):
                    transfer.append(getattr(body, kind))
                else:
                    output = carried[key][1] if kind == 'values' else key
                    transfer.append(getattr(body, kind).get(output, {index: 0.}))
            if len(self.loop_facts) < 256 and sum(map(len, transfer)) <= 4096:
                self.loop_facts[transfer_key] = loop.body, transfer
        else:
            transfer = cached[1]
        output = repeat(transfer, inputs, loop.count)
        for (kind, key), clock in zip(keys, output):
            if kind == 'external':
                continue
            if kind in ('control', 'finish','barrier_finish','pc'):
                setattr(self, kind, clock)
            else:
                target = carried[key][2] if kind == 'values' else key
                getattr(self, kind)[target] = clock


def phases(nodes, *, split_after=None):
    """Preserve synchronization boundaries and dependent loop tails."""
    result = []
    pending = []
    for node in nodes:
        pending.append(node)
        if isinstance(node, Work) and (node.barrier or split_after is not None and split_after(node)):
            result.append(pending)
            pending = []
    if pending:
        result.append(pending)
    out = []
    scheduled=Schedule(counter_limits(nodes));previous=0.
    for index, group in enumerate(result):
        scheduled.run(group)
        # An emitted barrier gates the PC but does not necessarily drain
        # every earlier asynchronous request. The final phase still pays
        # for remaining completion. Source barriers explicitly drain.
        boundary = group[-1]
        emitted_cut = index + 1 < len(result) and split_after is not None and split_after(boundary)
        end = max((scheduled.pc if emitted_cut else scheduled.finish).values(), default=0.)
        out.append({'tail': max(0.,end-previous),
                    'services': work_totals(group)})
        previous=end
    return out


def kernel_cost(phase_rows, blocks, resident):
    """Ready-time phase calendar, with exact repeating-state acceleration.

    Only identical normalized states permit skipping CTAs. If floating-point
    calendars do not repeat, a bounded prefix is followed by drained resident
    cohorts, a conservative executable schedule rather than a fitted rate.
    """
    if blocks == 0 or not phase_rows:
        return 0.
    resident=min(blocks,max(1,int(resident)))
    ports={};queue=[(0.,index,0) for index in range(resident)]
    next_cta=resident;completed=0;end=0.;seen={};events=0
    while queue:
        ready,cta,index=heapq.heappop(queue);row=phase_rows[index]
        start=max([ready]+[ports.get(key,0.) for key,value in row['services'].items() if value])
        if queue and start>queue[0][0]:
            heapq.heappush(queue,(start,cta,index));continue
        for key,value in row['services'].items():
            if value:ports[key]=start+value
        finish=start+max(row['tail'],max(row['services'].values(),default=0.));events+=1
        if index+1<len(phase_rows):heapq.heappush(queue,(finish,cta,index+1))
        else:
            completed+=1;end=max(end,finish)
            if next_cta<blocks:
                heapq.heappush(queue,(finish,next_cta,0));next_cta+=1
            if next_cta<blocks and len(queue)==resident:
                origin=min(item[0] for item in queue)
                age={value:rank for rank,value in enumerate(sorted(item[1] for item in queue))}
                key=(tuple((time-origin,age[task],phase) for time,task,phase in sorted(queue)),
                     tuple(sorted((resource,max(0.,time-origin)) for resource,time in ports.items())),end-origin)
                if key in seen:
                    count,clock=seen[key];period=completed-count;duration=origin-clock
                    jumps=(blocks-next_cta)//period if period and duration>0 else 0
                    if jumps:
                        shift=jumps*duration;advance=jumps*period
                        queue=[(time+shift,task+advance,phase) for time,task,phase in queue]
                        ports={resource:time+shift for resource,time in ports.items()}
                        completed+=advance;next_cta+=advance;end+=shift
                elif len(seen)<256:seen[key]=(completed,origin)
        if events>=10000 and next_cta<blocks:
            boundary=max([end]+list(ports.values())+[time for time,_,_ in queue])
            for _,_,phase in queue:
                boundary+=sum(max(row['tail'],max(row['services'].values(),default=0.)) for row in phase_rows[phase:])
            remaining=blocks-next_cta;groups,tail=divmod(remaining,resident)
            return boundary+groups*kernel_cost(phase_rows,resident,resident)+(kernel_cost(phase_rows,tail,resident) if tail else 0.)
    return end
