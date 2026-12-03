"""Typed wave readiness for a single source-proved VMEM register packet."""
from collections import defaultdict
from dataclasses import dataclass, replace

from ..models.memory_service import BackingCharge
from ..models.ttgir.ttgir_wave_lines import MAX_COHORT_WAVE_PACKETS, wave_admissions, wave_store_groups
from .algebra import Work, proved_expansion
from .memory import CACHE_LINE_BYTES, Region
from .source_cache_replay import Wire
from .source_frontiers import register_group_budget
from .source_read_reuse import ReadScope, immutable_footprint_bound, read_key
from .source_vmem_response import (PLAIN_BUFFER, PLAIN_GLOBAL_SCALAR, local_packet_reply_envelope,
                                   measured_wave_l2_reply, same_packet_l1_reply)


@dataclass(frozen=True, slots=True)
class WaveMemoryRelease:
    parts: tuple
    waves: int
    fallback: object = None
    register_halves: tuple = ()

    def admit(self, work, previous):
        # Use each wave's own EXEC, offset and write data. Never borrow
        # another wave's VGPR result to admit a new request.
        substitute = {uid: tuple(('wave-value', uid, w) for w in range(self.waves)) for uid in previous}
        rebound = []
        for part in self.parts:
            inputs = part.inputs
            if part.logical_wave is not None and substitute:
                inputs = tuple(substitute[v][part.logical_wave] if v in substitute else v for v in inputs)
            rebound.append(part if inputs is part.inputs else replace(part, inputs=inputs))
        return proved_expansion(work, rebound, 'wave_local',
                                frontier_inputs=(v for tokens in substitute.values() for v in tokens))


def _split_claims(work, participants, setup, *, allow_issue_only=False):
    split = defaultdict(dict)
    for port, wave, ticks in work.wave_services:
        if wave in split[port] or ticks <= 0.:
            return None
        split[port][wave] = ticks
    expected = {'VMEM', 'VALU'} if setup else {'VMEM'}
    if split.keys() != expected or work.services.keys() != expected | {'MEMORY_HBM'}:
        return None
    issuing = set(split['VMEM'])
    if (not participants <= issuing or issuing != participants and not allow_issue_only
            or any(set(row) != issuing for row in split.values())):
        return None
    totals = {port: sum(row.values()) for port, row in split.items()}
    return split, totals


def prepare_scalar_wave_load(hw, work):
    """Split a full-wave scalar report without claiming miss coalescence.

    The original bill is exactly one cache-line request per issuing wave.
    Each part keeps this request and the same bound read identity. Cold
    misses still compete for HBM, including simultaneous misses to the
    same line. Only a proved arrived L2 fill can change the response.
    """
    wire, waves = work.wire, hw.p.warps
    if (not 1 < waves <= 16 or wire is None or wire.report_kind != PLAIN_GLOBAL_SCALAR
            or wire.l2_reply_ticks is None or wire.read_key is None or wire.port_bytes
            or wire.bytes != waves * CACHE_LINE_BYTES or wire.private_projection is not None
            or not work.reads or work.writes or not isinstance(work.memory, Region) or not work.memory.complete
            or len(work.outputs) != 1 or work.request or work.waits or work.barrier or work.gate or work.in_order
            or work.backing_charges != (BackingCharge('MEMORY_HBM', wire.bytes),)):
        return None
    claims = _split_claims(work, set(range(waves)), setup=False)
    if claims is None:
        return None
    split, totals = claims
    transport = work.services['MEMORY_HBM'] / waves
    completion = (work.completion or {}).get('MEMORY_HBM', work.services['MEMORY_HBM']) / waves
    occupancy = (work.issue or {}).get('MEMORY_HBM', work.services['MEMORY_HBM']) / waves
    report = replace(wire, bytes=CACHE_LINE_BYTES, tail=max(work.latency, completion))
    value, = work.outputs
    parts = []
    for wave, issue in sorted(split['VMEM'].items()):
        parts.append(Work(work.latency, {'VMEM':work.services['VMEM'] * issue / totals['VMEM'],
                                        'MEMORY_HBM':transport}, work.inputs, (('wave-value', value, wave),),
                          memory=work.memory, reads=True, source=work.source,
                          issue={'VMEM':issue, 'MEMORY_HBM':occupancy}, completion={'MEMORY_HBM':completion},
                          issue_scope=work.issue_scope, service_scope=work.service_scope, counter=work.counter,
                          logical_wave=wave, wave_services=(('VMEM',wave,issue),), wire=report,
                          backing_charges=(BackingCharge('MEMORY_HBM', CACHE_LINE_BYTES),), wave_vmem_reply=True))
    parts.append(Work(0., inputs=tuple(p.outputs[0] for p in parts), outputs=work.outputs))
    release = WaveMemoryRelease(tuple(parts), waves, work.device_expansion)
    return release if release.admit(work, ()) is not None else None


def same_wave_footprint(packet, waves):
    proof = packet.get('wave_line_spans')
    return (waves > 1 and proof is not None and not proof.feasible_mask and len(proof.spans) == waves
            and bool(proof.spans[0]) and all(span == proof.spans[0] for span in proof.spans))


def prepare_wave_load(hw, work, op, plan, alignment, *, packet=None, site=None, compact_reports=False):
    """Preserve the folded issue, memory, alias, and result contracts.

    A wave with shared cache lines admits its own VMEM request independently.
    Only the result joins the line owner's return. A proved OOB-only
    issuer has its own zero reply and contributes no physical bytes.
    Request-only evidence can also price a feasible indirect fetch. It keeps
    the original cold completion and cannot publish/reuse a cache identity.
    Unproved missing waves keep the whole-group completion fallback.
    """
    wire = work.wire
    if (wire is None or wire.kind not in ('', 'buffer_load') or wire.port_bytes or
            wire.reload_of is not None or work.stream_feed or
            work.barrier or work.gate or work.in_order or work.request or work.waits or work.cold_raw is not None or
            not work.reads or work.writes or not isinstance(work.memory, Region) or not work.memory.complete or
            len(work.outputs) != 1 or (packet is None and len(plan.issue_packets) != 1)):
        return None
    typ = op.results[0].typ
    if any(v.typ.shape and (v.typ.shape, v.typ.layout) != (typ.shape, typ.layout) for v in op.operands):
        return None
    if packet is None:
        packet, = plan.issue_packets
    shared_reply = (wire.read_key is not None and wire.l2_reply_ticks is not None
                    and same_wave_footprint(packet, hw.p.warps))
    if not shared_reply and (wire.l2_reply_ticks is not None or work.device_expansion is not None and
                             any(part.wire is not None and part.wire.l2_reply_ticks is not None
                                 for part in work.device_expansion.nodes)):
        # Keep a stronger whole-group cache witness unless every wave
        # depends on exactly the same first fill and preserves its identity.
        return None
    if site is None:
        site = op.uid
    setup = packet.get('address_setup')
    masked = frozenset(packet.get('oob_load_issue_waves', ()))
    proof = packet.get('wave_line_spans')
    if proof is not None:
        if len(proof.spans) != hw.p.warps:
            return None
        actors = {w for w, span in enumerate(proof.spans) if span}
        result = wave_admissions(proof, wire.bytes)
    else:
        requests = packet.get('wave_request_lines')
        if (requests is None or len(requests.lines) != hw.p.warps or masked
                or wire.read_key is not None or wire.private_projection is not None
                or wire.l2_line_bound or wire.cold_delivery_ticks is not None):
            return None
        amounts = requests.admit(wire.bytes)
        if amounts is None:
            return None
        actors = set(range(hw.p.warps))
        result = amounts, ((),) * hw.p.warps, amounts, frozenset()
    if not masked.isdisjoint(actors) or any(not 0 <= w < hw.p.warps for w in masked):
        return None
    issuing = actors | masked
    claims = _split_claims(work, issuing, setup is not None)
    if (claims is None or result is None or not work.backing_charges or
            any(x.port != 'MEMORY_HBM' or x.conditional for x in work.backing_charges)):
        return None
    amounts, depends, _, covered = result
    if shared_reply and (amounts[0] != wire.bytes or any(amounts[1:])):
        return None
    split, totals = claims
    latency = packet.get('transfer_latency', packet['plan'].latency)
    phase_tails = packet.get('wave_phase_completion_deltas', ())
    raw = packet.get('calibrated_raw')
    if (len(phase_tails) != hw.p.warps or raw is None
            or raw + max(phase_tails) != latency):
        phase_tails = ()
    exact = proof is not None and not proof.feasible_mask
    # Earlier waves cover the request at every legal base phase.
    # Even the all-feasible mask scene must await those waves' cold fills.
    duplicate = covered if wire.bytes <= getattr(hw, 'buffer_cohort_capacity', 0) else frozenset()
    local_latency = None
    if masked or duplicate:
        local_latency = wire.l2_reply_ticks if shared_reply else local_packet_reply_envelope(hw, packet, len(issuing))
    duplicate_latency = local_latency
    if duplicate and exact and shared_reply:
        # The exact same narrow packet fits in the CU's local read window.
        # Re-use a matched L1 response but still join the owner's actual fill.
        l1 = same_packet_l1_reply(hw, packet)
        if l1 is not None and l1 < duplicate_latency:
            duplicate_latency = l1
    # The return class can be proved even without a separately matched
    # local price. In that case use the original cold RAW on each zero
    # result, not a fabricated fast acknowledgement.
    oob_latency = latency if local_latency is None else local_latency
    hbm = work.services['MEMORY_HBM']
    # Keep old calibration for VGPR completion, even when sharing a fill.
    # These children are exact task arrivals, not a distinct L2 RAW probe.
    parts, ready, outputs = [], {}, {}
    reports = []
    frame = getattr(hw, 'private_read_frame', None)
    scopes = getattr(hw, 'immutable_read_scopes', {})
    width = op.results[0].typ.bytes
    binding = hw.instance.get('provenance', {}).get('compiler_buffer_bindings', {}).get(plan.memory_base.lstrip('%'), {})
    delta = binding.get('offset', 0) * width
    logical_value = work.outputs[0]
    for w in sorted(issuing):
        wave_value = (('wave-value', logical_value, w),)
        outputs[w] = wave_value[0]
        inputs = work.inputs
        if setup is not None:
            addr = (('vmem-wave-address', site, w),)
            amount = split['VALU'][w]
            parts.append(Work(setup.latency, {'VALU': work.services['VALU'] * amount/totals['VALU']},
                              inputs, addr, source=work.source, issue={'VALU': amount}, logical_wave=w,
                              wave_services=(('VALU', w, amount),)))
            inputs = addr
        issue = split['VMEM'][w]
        services = {'VMEM': work.services['VMEM'] * issue/totals['VMEM']}
        occupancy = {'VMEM': issue}
        if w in masked:
            parts.append(Work(oob_latency, services, inputs, wave_value, source=work.source,
                              issue=occupancy, counter=work.counter, logical_wave=w,
                              wave_services=(('VMEM', w, issue),), oob_buffer_report=True))
            continue
        response = raw + phase_tails[w] if phase_tails else latency
        charged = amounts[w]
        fill_wire, charge, completion, warm = None, (), {}, None
        if charged:
            completion['MEMORY_HBM'] = hbm * charged/wire.bytes
            occupancy.update(completion)
            services.update(completion)
            charge = (BackingCharge('MEMORY_HBM', charged),)
            key, projected, reply = None, None, None
            if proof is not None and 'width' in packet:
                reply = measured_wave_l2_reply(hw, op, packet, proof.spans[w], len(issuing),
                                               phase_tail=phase_tails[w] if phase_tails else None)
            if exact and not shared_reply:
                spans = tuple((proof.terms, lo+delta, hi+delta) for lo,hi in proof.spans[w])
                region = Region(work.memory.storage, spans, True)
                # Only a complete, non-sharing owner publishes a cache key.
                if wire.read_key is not None and not depends[w]:
                    key = read_key(op, region, (), scopes, alignment=alignment)
                if frame is not None and wire.l2_line_bound:
                    projected = frame.project(op, region, hw.eval.pid, alignment, capacity_only=True)
            # Use the entire matched warm RAW as a conservative delivery
            # envelope, not a fitted portion of the cold measurement. A
            # cache identity does not by itself make the cold leg serial.
            delivery = (reply if reply is not None and reply + completion['MEMORY_HBM'] <= response
                        else None)
            warm = reply if key is not None or delivery is not None else None
            fill_wire = (wire if shared_reply else
                         Wire(charged, max(response, completion['MEMORY_HBM']), read_key=key,
                              cold_delivery_ticks=delivery, l2_reply_ticks=warm,
                              report_kind=PLAIN_BUFFER if warm is not None else '',
                              read_scope=wire.read_scope,
                              immutable_l2_bytes=immutable_footprint_bound(key) if key is not None else 0,
                              private_projection=projected if key is not None and wire.read_scope & ReadScope.CTA else None,
                              l2_line_bound=projected.line_bound() if projected is not None else 0,
                              l2_feed_ticks=wire.l2_feed_ticks/len(actors) if key is not None else 0.))
        fill = (('vmem-wave-response', site, w),) if depends[w] else wave_value
        local = w in duplicate and duplicate_latency is not None
        parts.append(Work(duplicate_latency if local else response, services, inputs, fill,
                          memory=work.memory, reads=True, source=work.source,
                          issue=occupancy, completion=completion, counter=work.counter, logical_wave=w,
                          wave_services=(('VMEM', w, issue),), wire=fill_wire, backing_charges=charge,
                          wave_vmem_reply=local or fill_wire is not None and fill_wire.l2_reply_ticks is not None))
        ready[w] = fill[0]
        if depends[w]:
            # A local response is not the data-ready result until every
            # earlier contributing line has arrived. Publish that clock
            # to the wave's report order too, not only to SSA consumers.
            inputs = (*fill, *(ready[a] for a in depends[w]))
            if compact_reports:
                reports.append((inputs, wave_value[0], w))
            else:
                parts.append(Work(0., inputs=inputs, outputs=wave_value, logical_wave=w, wave_vmem_reply=True))
    if reports:
        # No same-wave instruction follows a report inside this packet.
        # The sibling raw reads still depend only on their own admissions.
        parts.append(Work(0., inputs=tuple(dict.fromkeys(v for ins, _, _ in reports for v in ins)),
                          outputs=tuple(out for _, out, _ in reports), clock_transfers=tuple(reports)))
    parts.append(Work(0., inputs=tuple(outputs.values()), outputs=work.outputs))
    missing = tuple(('wave-value', logical_value, w) for w in range(hw.p.warps) if w not in issuing)
    if missing:
        parts.append(Work(0., inputs=work.outputs, outputs=missing))
    # Validate eagerly once, even when the wave clock detail will exceed the
    # device replay budget. The fallback remains the old grouped operation.
    release = WaveMemoryRelease(tuple(parts), hw.p.warps, work.device_expansion)
    return release if release.admit(work, ()) is not None else None


def split_register_packet_waves(hw, work, op, plan, alignment):
    """Use a wave-local clock inside each exact register packet when known.

    The outer packet budget and exported register token are unchanged. Its
    predicated address stage was already charged, so only fan out the raw
    VMEM event. In particular, keep bounded L2 replies that a finer split
    cannot attest and keep the original proof if any total changes.
    """
    old = work.device_expansion
    if (old is None or old.kind != 'vmem_requests' or work.stream_feed
            or not plan.packet_quota or not register_group_budget(plan.issue_packets)):
        return None
    by_token = dict(zip(old.nodes[-1].inputs, enumerate(plan.issue_packets)))
    parts, changed = [], False
    for node in old.nodes:
        binding = by_token.get(node.outputs[0]) if len(node.outputs) == 1 and node.reads else None
        if binding is not None:
            i, p = binding
            if p.get('wave_line_spans') is not None or p.get('wave_request_lines') is not None:
                raw = dict(p)
                raw.pop('address_setup', None)
                release = prepare_wave_load(hw, node, op, plan, alignment, packet=raw, site=(op.uid, i))
                if release is not None:
                    parts.extend(release.parts)
                    changed = True
                    continue
        parts.append(node)
    if changed and (split := proved_expansion(work, parts, old.kind)) is not None:
        return replace(old, nodes=split.nodes)
    return None


def register_halves(packets, waves, ready):
    """Two ordered register spans with the exact data-ready clocks per wave."""
    offsets = [0]
    for packet in packets:
        width = packet.get('vector_elements', 0)
        if packet.get('register_group') != offsets[-1] or width <= 0:
            return ()
        offsets.append(offsets[-1] + width)
    half = offsets[-1] // 2
    if len(packets) < 4 or offsets[-1] != 2 * half or half not in offsets:
        return ()
    cut = offsets.index(half)
    return half, tuple(tuple(tuple(ready(i, w) for i in group) for w in range(waves))
                       for group in (range(cut), range(cut, len(packets))))


def cohort_wave_release(hw, work, op, plan, alignment):
    """Expose one ready value per wave of a bounded raw-buffer burst."""
    fallback = work.device_expansion
    packets = plan.issue_packets
    waves = hw.p.warps
    if (fallback is None or fallback.kind != 'vmem_requests' or not plan.packet_quota
            or work.stream_feed or waves * len(packets) > MAX_COHORT_WAVE_PACKETS
            or not (any(packet.get('feasible_wave_lines') for packet in packets) or
                    getattr(hw, 'buffer_cohort_capacity', 0) and
                    all(same_wave_footprint(packet, waves) for packet in packets))):
        return None
    packet_index = dict(zip(fallback.nodes[-1].inputs, range(len(packets))))
    setup = {node.outputs[0]: node for node in fallback.nodes[:-1] if len(node.outputs) == 1 and not node.reads}
    replacements, consumed, wave_inputs = {}, set(), []
    for node in fallback.nodes[:-1]:
        index = packet_index.get(node.outputs[0]) if node.reads and len(node.outputs) == 1 else None
        if index is None:
            continue
        packet = packets[index]
        part = node
        address = setup.get(node.inputs[0]) if len(node.inputs) == 1 else None
        if address is not None:
            if address.services.keys() & node.services.keys() or not address.issue or not node.issue:
                return None
            part = replace(node, services={**address.services, **node.services},
                           issue={**address.issue, **node.issue}, inputs=address.inputs,
                           wave_services=(*address.wave_services, *node.wave_services))
        release = prepare_wave_load(hw, part, op, plan, alignment, packet=packet, site=(op.uid, index),
                                    compact_reports=True)
        if release is None:
            return None
        if address is not None:
            consumed.add(address.outputs[0])
        replacements[node.outputs[0]] = release.parts
        wave_inputs.append(node.outputs[0])
    if len(wave_inputs) != len(packets):
        return None
    combined = []
    for node in fallback.nodes[:-1]:
        token, = node.outputs
        if token not in consumed:
            combined.extend(replacements.get(token, (node,)))
    value, = work.outputs
    combined.extend(Work(0., inputs=tuple(('wave-value', token, w) for token in wave_inputs),
                         outputs=(('wave-value', value, w),), source=work.source, logical_wave=w)
                    for w in range(waves))
    combined.append(fallback.nodes[-1])
    halves = register_halves(packets, waves, lambda i, w: ('wave-value', wave_inputs[i], w))
    result = WaveMemoryRelease(tuple(combined), waves, fallback, halves)
    return result if result.admit(work, ()) is not None else None


def mixed_wave_release(hw, work, op, plan):
    """Keep wave RAW clocks while replay charges shared fills once per packet."""
    fallback = work.device_expansion
    waves = hw.p.warps
    packets = plan.issue_packets
    if (fallback is None or fallback.kind != 'mixed_register_cohort' or
            waves * len(packets) > MAX_COHORT_WAVE_PACKETS or
            not all(packet.get('conditional_line_spans') and packet.get('feasible_wave_lines')
                    for packet in packets)):
        return None
    by_output = {part.outputs[0]: part for part in fallback.nodes if len(part.outputs) == 1}
    parts = []
    for i, (first, repeat, _, _) in enumerate(plan.mixed_cohort_quota):
        reply = ('cohort-reply', op.uid, i)
        enqueue = ('cohort-enqueued', op.uid, i)
        load = by_output[reply]
        setup = by_output.get(('packet_address', op.uid, i))
        expected = set(range(waves))
        vm = {w: ticks for port, w, ticks in load.wave_services if port == 'VMEM'}
        addr = {} if setup is None else {w: ticks for port, w, ticks in setup.wave_services if port == 'VALU'}
        if (set(vm) != expected or set(load.services) - {'VMEM', 'MEMORY_HBM'}
                or setup is not None and (set(addr) != expected or setup.services.keys() != {'VALU'})):
            return None
        if first and (load.wire is None or load.wire.cold_delivery_ticks is None):
            return None
        vm_total = sum(vm.values())
        addr_total = sum(addr.values())
        for w in range(waves):
            inputs = load.inputs
            if setup is not None:
                address = ('wave-value', setup.outputs[0], w)
                parts.append(replace(setup, services={'VALU': setup.services['VALU'] * addr[w] / addr_total},
                                     outputs=(address,), issue={'VALU': addr[w]}, logical_wave=w,
                                     wave_services=(('VALU', w, addr[w]),)))
                inputs = (address,)
            parts.append(replace(load, services={'VMEM': load.services['VMEM'] * vm[w] / vm_total},
                                 issue={'VMEM': vm[w]}, completion={}, wire=None, backing_charges=(),
                                 inputs=inputs, outputs=(('wave-value', reply, w),),
                                 issue_results=(('wave-value', enqueue, w),),
                                 logical_wave=w, wave_services=(('VMEM', w, vm[w]),)))
        enqueued = tuple(('wave-value', enqueue, w) for w in range(waves))
        parts.append(Work(0., inputs=enqueued, outputs=(enqueue,), source=work.source))
        supplies = []
        if first:
            port = 'MEMORY_HBM'
            cost = load.services[port]
            fill = ('cohort-first-fill', op.uid, i)
            done = cost + load.wire.cold_delivery_ticks
            parts.append(Work(0., {port: cost}, (enqueue,), (fill,), source=work.source,
                              issue={port: cost}, completion={port: done},
                              wire=Wire(first, done), backing_charges=load.backing_charges))
            supplies.append(fill)
        wave_raw = tuple(('wave-value', reply, w) for w in range(waves))
        parts.append(Work(0., inputs=(*wave_raw, *supplies), outputs=(reply,), source=work.source))
        if repeat:
            deliver = ('cohort-l2-delivery', op.uid, i)
            parts.append(by_output[deliver])
            supplies.append(deliver)
        for w, raw in enumerate(wave_raw):
            parts.append(Work(0., inputs=(raw, *supplies), outputs=(('cohort-wave', op.uid, i, w),),
                              source=work.source, logical_wave=w))
    value, = work.outputs
    wave_values = tuple(('wave-value', value, w) for w in range(waves))
    for w, ready in enumerate(wave_values):
        inputs = tuple(('cohort-wave', op.uid, i, w) for i in range(len(packets)))
        parts.append(Work(0., inputs=inputs, outputs=(ready,), source=work.source))
    parts.append(Work(0., inputs=wave_values, outputs=work.outputs, source=work.source, memory=work.memory, reads=True))
    halves = register_halves(packets, waves, lambda i, w: ('cohort-wave', op.uid, i, w))
    release = WaveMemoryRelease(tuple(parts), waves, fallback, halves)
    return release if release.admit(work, ()) is not None else None


def bind_wave_memory(hw, work, op, plan, alignment):
    if work.wire is None or not getattr(hw, 'source_operand_frontiers', False):
        return work
    packets = plan.issue_packets
    if op.opcode == 'hcug.buffer_load' and getattr(plan, 'mixed_cohort_quota', None):
        work.wave_memory_release = mixed_wave_release(hw, work, op, plan)
    elif op.opcode == 'hcug.buffer_load' and any(
            p.get('wave_line_spans') is not None or p.get('wave_request_lines') is not None for p in packets):
        if len(packets) == 1:
            work.wave_memory_release = prepare_wave_load(hw, work, op, plan, alignment)
        else:
            work.wave_memory_release = cohort_wave_release(hw, work, op, plan, alignment)
            if work.wave_memory_release is None:
                split = split_register_packet_waves(hw, work, op, plan, alignment)
                if split is not None:
                    work.device_expansion = split
    elif (op.opcode == 'hcug.buffer_store' and packets and packets[0].get('wave_line_spans') is not None):
        work.wave_memory_release = prepare_wave_store(hw, work, op, plan)
    elif op.opcode == 'tt.load' and work.wire.l2_reply_ticks is not None:
        work.wave_memory_release = prepare_scalar_wave_load(hw, work)
    return work


def prepare_wave_store(hw, work, op, plan):
    """Separate independent wave enqueues from whole-region store visibility."""
    wire = work.wire
    if (wire is None or wire.kind or wire.port_bytes or wire.read_key is not None or wire.tag is not None
            or work.outputs or not work.inputs or not work.writes or work.reads or work.cold_raw is not None
            or work.request or work.waits or work.gate or work.barrier or work.in_order
            or not isinstance(work.memory, Region) or not work.memory.complete or len(plan.issue_packets) != 1
            or not work.backing_charges or any(x.port != 'MEMORY_HBM' or x.conditional for x in work.backing_charges)):
        return None
    typ = op.operands[0].typ
    if any(v.typ.shape and (v.typ.shape, v.typ.layout) != (typ.shape, typ.layout) for v in op.operands):
        return None
    packet, = plan.issue_packets
    proof = packet.get('wave_line_spans')
    if proof is None or len(proof.spans) != hw.p.warps:
        return None
    actors = {w for w, spans in enumerate(proof.spans) if spans}
    setup = packet.get('address_setup')
    claims = _split_claims(work, actors, setup is not None, allow_issue_only=True)
    bill = wave_store_groups(proof, wire.bytes)
    if claims is None or not bill:
        return None
    split, totals = claims
    if any(w < 0 or w >= hw.p.warps for w in split['VMEM']):
        return None
    first = ('store-wave-alias-ready', op.uid)
    parts = [Work(0., outputs=(first,), memory=work.memory, writes=True, source=work.source)]
    issued = {}
    pending = []
    raw = packet.get('transfer_latency', packet['plan'].latency)
    phase_tails = packet.get('wave_phase_completion_deltas')
    base_raw = packet.get('calibrated_raw', raw)
    for w, demand in sorted(split['VMEM'].items()):
        addr_inputs = work.inputs[1:]
        if setup is not None:
            addr = (('store-wave-address', op.uid, w),)
            amount = split['VALU'][w]
            parts.append(Work(setup.latency, {'VALU': work.services['VALU'] * amount/totals['VALU']},
                              addr_inputs, addr, source=work.source, issue={'VALU': amount}, logical_wave=w,
                              wave_services=(('VALU', w, amount),)))
            addr_inputs = addr
        ready = ('store-wave-issued', op.uid, w)
        issued[w] = ready
        services = {'VMEM': work.services['VMEM'] * demand/totals['VMEM']}
        parts.append(Work(0., services, (work.inputs[0], *addr_inputs, first), (ready,), source=work.source,
                          issue={'VMEM': demand}, logical_wave=w, counter=work.counter,
                          wave_services=(('VMEM', w, demand),)))
        if w in actors:
            ack = ('store-wave-ack', op.uid, w)
            # The N=1 drain measures a whole wave, not a channel-line
            # completion penalty. Keep this clock at the issuer, parallel
            # to physical line service. Neither alone publishes the store.
            response = base_raw + phase_tails[w] if phase_tails is not None else raw
            parts.append(Work(max(0., response-demand), inputs=(ready,), outputs=(ack,),
                              source=work.source, counter=work.counter, logical_wave=w))
            pending.append(ack)
        else:
            pending.append(ready)  # OOB-only still issues; no write/RAW bytes.
    hbm = work.services['MEMORY_HBM']
    for ticket, (contributors, amount, bound) in enumerate(bill):
        anchor = ('store-wave-lines', op.uid, ticket)
        service = hbm * amount/wire.bytes
        # A known translated store footprint stays a capacity upper bound.
        # Preserve any extra bound (e.g. binding alignment before charging)
        # once, rather than assuming it is zero or copying it to every wave.
        capacity = (max(bound, amount) + (max(0, wire.l2_line_bound-wire.bytes) if not ticket else 0)
                    if wire.l2_line_bound else 0)
        parts.append(Work(0., {'MEMORY_HBM': service}, tuple(issued[w] for w in contributors), (anchor,),
                          source=work.source, issue={'MEMORY_HBM': service}, completion={'MEMORY_HBM': service},
                          wire=Wire(amount, service, l2_line_bound=capacity),
                          backing_charges=(BackingCharge('MEMORY_HBM', amount),)))
        pending.append(anchor)
    parts.append(Work(0., inputs=tuple(pending), memory=work.memory, writes=True, source=work.source))
    release = WaveMemoryRelease(tuple(parts), hw.p.warps, work.device_expansion)
    return release if release.admit(work, ()) is not None else None
