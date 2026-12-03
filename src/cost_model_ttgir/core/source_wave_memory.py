"""Typed wave readiness for a single source-proved VMEM register packet."""
from collections import defaultdict
from dataclasses import dataclass, replace

from ..models.memory_service import BackingCharge
from ..models.ttgir.ttgir_wave_lines import wave_admissions, wave_store_groups
from .algebra import Work, proved_expansion
from .memory import CACHE_LINE_BYTES, Region
from .source_cache_replay import Wire
from .source_frontiers import register_group_budget
from .source_read_reuse import ReadScope, immutable_footprint_bound, read_key
from .source_vmem_response import (PLAIN_BUFFER, PLAIN_GLOBAL_SCALAR, local_packet_reply_envelope,
                                   measured_wave_l2_reply)


@dataclass(frozen=True, slots=True)
class WaveMemoryRelease:
    parts: tuple
    waves: int
    fallback: object = None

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


def prepare_wave_load(hw, work, op, plan, alignment, *, packet=None, site=None):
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
            wire.l2_reply_ticks is not None or wire.reload_of is not None or work.stream_feed or
            work.barrier or work.gate or work.in_order or work.request or work.waits or work.cold_raw is not None or
            not work.reads or work.writes or not isinstance(work.memory, Region) or not work.memory.complete or
            len(work.outputs) != 1 or (packet is None and len(plan.issue_packets) != 1)):
        return None
    if work.device_expansion is not None and any(p.wire is not None and p.wire.l2_reply_ticks is not None
                                                 for p in work.device_expansion.nodes):
        # A validated retimed whole-wave group is a stronger existing
        # witness. The new cold-wave split must not erase that witness.
        return None
    typ = op.results[0].typ
    if any(v.typ.shape and (v.typ.shape, v.typ.layout) != (typ.shape, typ.layout) for v in op.operands):
        return None
    if packet is None:
        packet, = plan.issue_packets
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
        result = amounts, ((),) * hw.p.warps, amounts
    if not masked.isdisjoint(actors) or any(not 0 <= w < hw.p.warps for w in masked):
        return None
    issuing = actors | masked
    claims = _split_claims(work, issuing, setup is not None)
    if (claims is None or result is None or not work.backing_charges or
            any(x.port != 'MEMORY_HBM' or x.conditional for x in work.backing_charges)):
        return None
    amounts, depends, _ = result
    split, totals = claims
    latency = packet.get('transfer_latency', packet['plan'].latency)
    phase_tails = packet.get('wave_phase_completion_deltas', ())
    raw = packet.get('calibrated_raw')
    if (len(phase_tails) != hw.p.warps or raw is None
            or raw + max(phase_tails) != latency):
        phase_tails = ()
    duplicate = set()
    if proof is not None and wire.bytes <= getattr(hw, 'buffer_cohort_capacity', 0):
        # Only a full earlier byte owner in this bounded CTA qualifies;
        # zero assigned lines at one ABI phase alone is not a hit proof.
        duplicate = {w for w in actors if not amounts[w] and
                     any(proof.spans[p] == proof.spans[w] for p in depends[w])}
    local_latency = local_packet_reply_envelope(hw, packet, len(issuing)) if masked or duplicate else None
    # The return class can be proved even without a separately matched
    # local price. In that case use the original cold RAW on each zero
    # result, not a fabricated fast acknowledgement.
    oob_latency = latency if local_latency is None else local_latency
    hbm = work.services['MEMORY_HBM']
    # Keep old calibration for VGPR completion, even when sharing a fill.
    # These children are exact task arrivals, not a distinct L2 RAW probe.
    parts, ready, outputs = [], {}, {}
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
            if proof is not None:
                spans = tuple((proof.terms, lo+delta, hi+delta) for lo,hi in proof.spans[w])
                region = Region(work.memory.storage, spans, True)
                # Only a complete, non-sharing owner publishes a cache key.
                if wire.read_key is not None and not depends[w]:
                    key = read_key(op, region, (), scopes, alignment=alignment)
                if frame is not None and wire.l2_line_bound:
                    projected = frame.project(op, region, hw.eval.pid, alignment, capacity_only=True)
                if 'width' in packet:
                    reply = measured_wave_l2_reply(hw, op, packet, proof.spans[w], len(issuing),
                                                   phase_tail=phase_tails[w] if phase_tails else None)
            # Use the entire matched warm RAW as a conservative delivery
            # envelope, not a fitted portion of the cold measurement. A
            # cache identity does not by itself make the cold leg serial.
            delivery = (reply if reply is not None and reply + completion['MEMORY_HBM'] <= response
                        else None)
            warm = reply if key is not None else None
            fill_wire = Wire(charged, max(response, completion['MEMORY_HBM']), read_key=key,
                             cold_delivery_ticks=delivery, l2_reply_ticks=warm,
                             report_kind=PLAIN_BUFFER if warm is not None else '',
                             read_scope=wire.read_scope,
                             immutable_l2_bytes=immutable_footprint_bound(key) if key is not None else 0,
                             private_projection=projected if key is not None and wire.read_scope & ReadScope.CTA else None,
                             l2_line_bound=projected.line_bound() if projected is not None else 0,
                             l2_feed_ticks=wire.l2_feed_ticks/len(actors) if key is not None else 0.)
        fill = (('vmem-wave-response', site, w),) if depends[w] else wave_value
        local = w in duplicate and local_latency is not None
        parts.append(Work(local_latency if local else response, services, inputs, fill,
                          memory=work.memory, reads=True, source=work.source,
                          issue=occupancy, completion=completion, counter=work.counter, logical_wave=w,
                          wave_services=(('VMEM', w, issue),), wire=fill_wire, backing_charges=charge,
                          wave_vmem_reply=local or warm is not None))
        ready[w] = fill[0]
        if depends[w]:
            # A local response is not the data-ready result until every
            # earlier contributing line has arrived. Publish that clock
            # to the wave's report order too, not only to SSA consumers.
            parts.append(Work(0., inputs=(*fill, *(ready[a] for a in depends[w])), outputs=wave_value,
                              logical_wave=w, wave_vmem_reply=True))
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


def bind_wave_memory(hw, work, op, plan, alignment):
    if work.wire is None or not getattr(hw, 'source_operand_frontiers', False):
        return work
    packets = plan.issue_packets
    if op.opcode == 'hcug.buffer_load' and any(
            p.get('wave_line_spans') is not None or p.get('wave_request_lines') is not None for p in packets):
        if len(packets) == 1:
            work.wave_memory_release = prepare_wave_load(hw, work, op, plan, alignment)
        else:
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
