"""Qualified packet exposure for TTGIR CU and device calendars.

Expand a VMEM issue burst, keeping its original bytes and conservative
whole-SSA completion. No probe placement, dynamic address, or compiled
instruction order is invented by the event scheduler.
"""
import math
from dataclasses import replace

from ..models.memory_service import BackingCharge
from .algebra import Flow, Loop, Work, RegisterPacketExpansion, proved_expansion
from .calendar import live_in, replay_streaming_device
from .source_cache_replay import Wire, annotate_reload_pairs
from .source_read_reuse import ReadScope, immutable_footprint_bound
from .source_vmem_response import PLAIN_BUFFER


def packet_proof(plan):
    quota = plan.packet_quota
    return quota.by_packet if quota is not None else None


def single_masked_reply_quota(work, plan, replies):
    """A proved single raw packet can separate its EXEC-offset setup.

    No division of a multi-packet byte envelope is inferred. All original
    backing bytes belong to the one transparent packet, and the existing
    expansion validator still conserves SSA, issue work and memory effects.
    """
    wire = work.wire
    if (wire is None or wire.port_bytes or wire.read_key is None or not work.reads or work.writes
            or not getattr(work.memory, 'complete', False) or work.cold_raw is not None
            or len(replies) != 1 or replies[0][0] != PLAIN_BUFFER or replies[0][1] is None
            or len(plan.issue_packets) != 1 or 'address_setup' not in plan.issue_packets[0]):
        return None
    charges = work.backing_charges
    if charges and all(c.port == 'MEMORY_HBM' for c in charges) and sum(c.bytes for c in charges) == wire.bytes:
        return (wire.bytes,) if wire.bytes > 0 else None
    return None


def _remaining_port_work(total, sub):
    result = dict(total)
    for key, amount in sub.items():
        left = result.get(key, 0.) - amount
        if left < -1e-9:
            return None
        if left > 1e-9:
            result[key] = left
        else:
            result.pop(key, None)
    return result


def expand_memory(work, op, plan, charges, *, wave_claims=(), address_setup=(), read_keys=(), replies=(),
                  private_projections=(), l2_line_bounds=(), l2_feed_ticks=()):
    """Preserve the exact launch traffic charge but expose request arrivals.

    ``charges`` is one (resident-CU demand, CTA issue) pair per packet.
    The caller produces it using the current TTGIR instruction pricing.
    The device-side traffic allocation is from source packet line counts.
    """
    quotas = packet_proof(plan) or single_masked_reply_quota(work, plan, replies)
    channels = [(key, value) for key, value in work.services.items() if key.startswith('MEMORY_')]
    if (quotas is None or len(channels) != 1 or len(charges) != len(quotas)
            or work.barrier or work.cold_raw is not None):
        # A proved warm return for a whole load does not prove the same
        # timing for every separately scheduled packet of the load.
        return None
    channel, quantity = channels[0]
    if quantity <= 0 or not math.isfinite(quantity):
        return None
    packets = []
    completion = []
    total = sum(quotas)
    for index, ((parts, issue), amount) in enumerate(zip(charges, quotas)):
        label = ('device-packet', op.uid, index)
        completion.append(label)
        cost = quantity * amount / total
        services = dict(parts, **{channel: cost})
        issue = dict(issue, **{channel: cost})
        packet = plan.issue_packets[index]
        raw = packet['plan'].latency
        incoming = work.inputs
        lanes = wave_claims[index] if wave_claims else ()
        prep = address_setup[index] if address_setup else None
        if prep is not None:
            # HCU emits the predicated offset before the request can enqueue.
            # Prove that separating it redistributes, rather than duplicates,
            # both CU work and per-wave issue work.
            services = _remaining_port_work(services, prep.services)
            issue = _remaining_port_work(issue, prep.issue)
            physical = {(family, wave): amount for family, wave, amount in lanes}
            # If the parent packet's family was anonymous, the explicit
            # setup establishes its own owners, not owners for the residue.
            setup = {(family, wave): amount for family, wave, amount in prep.wave_services
                     if (family, wave) in physical}
            physical = _remaining_port_work(physical, setup)
            if services is None or issue is None or physical is None:
                return None
            lanes = tuple((family, wave, amount) for (family, wave), amount in physical.items())
            raw, incoming = packet['transfer_latency'], prep.outputs
            packets.append(prep)
        if packet.get('retained_oob'):
            # The result keeps its register slot, but this request cannot
            # touch a memory alias, consume bytes, or log a cache hit.
            if amount or work.writes:
                return None
            services.pop(channel)
            issue.pop(channel)
            packets.append(Work(raw, services, incoming, (label,), source=work.source,
                                issue=issue, issue_scope=work.issue_scope, counter=work.counter,
                                wave_services=lanes, oob_buffer_report=True))
            continue
        resident_key = read_keys[index] if read_keys else None
        immutable_l2_bytes = (immutable_footprint_bound(resident_key)
                              if work.wire and not work.wire.read_scope & ReadScope.CTA else 0)
        if resident_key is None and work.wire and work.wire.read_key is not None:
            resident_key = op.uid, index, work.wire.read_key
        report, l2_reply = replies[index] if replies else ('', None)
        wire = None
        if work.wire:
            wire = Wire(int(amount), max(raw, cost), read_key=resident_key,
                        read_scope=work.wire.read_scope, immutable_l2_bytes=immutable_l2_bytes,
                        private_projection=private_projections[index] if private_projections else None,
                        l2_line_bound=l2_line_bounds[index] if l2_line_bounds else 0,
                        l2_feed_ticks=l2_feed_ticks[index] if l2_feed_ticks else 0.)
            wire = wire.with_buffer_reply(report, l2_reply, cost)
        packets.append(Work(raw, services, incoming, (label,),
                            work.memory, reads=work.reads, writes=work.writes, source=work.source,
                            issue=issue, issue_scope=work.issue_scope, service_scope=work.service_scope,
                            counter=work.counter, completion={channel: cost},
                            backing_charges=(BackingCharge(channel, amount),) if amount else (),
                            wave_services=lanes, wire=wire, vmem_store_ack=work.vmem_store_ack))
    # Full SSA completion still gates all consumers. A store concerns a
    # shared allocation region just as before, not a newly promised alias.
    packets.append(Work(0., inputs=tuple(completion), outputs=work.outputs, source=work.source))
    expansion = proved_expansion(work, packets, 'vmem_requests')
    if expansion is not None and work.reads and plan.packet_quota is not None:
        return bind_register_results(expansion, plan.issue_packets)
    return expansion


def bind_register_results(expansion, packets):
    groups = []
    for packet, token in zip(packets, expansion.nodes[-1].inputs):
        start, width = packet.get('register_group'), packet.get('vector_elements', 0)
        if start is None or width <= 0:
            return expansion
        groups.append((tuple(range(start, start + width)), token))
    return RegisterPacketExpansion(expansion.kind, expansion.nodes, tuple(groups))



def expand_mixed_cohort(work, op, plan, charges, *, wave_claims=(), address_setup=(), l2_replies=()):
    """Publish each register packet after its own receive and shared fills.

    No second cold latency is chained after a sibling's fill: the consuming
    request can enqueue earlier. Separate repeated-line transport starts
    only after both the enqueue and the exact prior line contributors.
    """
    quotas = plan.mixed_cohort_quota
    wire = work.wire
    if (not quotas or wire is None or not wire.port_bytes or not work.cache_fill_then_reuse
            or not work.reads or work.writes or work.cold_raw is not None or work.barrier
            or len(quotas) != len(charges) or len(quotas) != len(plan.issue_packets)
            or any(c.conditional for c in work.backing_charges)):
        return None
    billed = dict(wire.port_bytes)
    if billed != {'MEMORY_HBM':sum(q[0] for q in quotas), 'MEMORY_L2':sum(q[1] for q in quotas)}:
        return None
    result = []
    fills, outputs = [], []
    for i, ((demand, issue), (first, repeat, order, covered)) in enumerate(zip(charges, quotas)):
        packet = plan.issue_packets[i]
        lanes = wave_claims[i] if wave_claims else ()
        prep = address_setup[i] if address_setup else None
        raw, incoming = packet['plan'].latency, work.inputs
        if prep is not None:
            demand = _remaining_port_work(demand, prep.services)
            issue = _remaining_port_work(issue, prep.issue)
            scoped = {(family, wave): amount for family,wave,amount in lanes}
            setup = {(family, wave): amount for family,wave,amount in prep.wave_services if (family,wave) in scoped}
            scoped = _remaining_port_work(scoped, setup)
            if demand is None or issue is None or scoped is None:
                return None
            raw, incoming = packet['transfer_latency'], prep.outputs
            lanes = tuple((family,wave,amount) for (family,wave),amount in scoped.items())
            result.append(prep)
        demand, issue = dict(demand), dict(issue)
        warm = l2_replies[i] if l2_replies else None
        hbm_port = 'MEMORY_HBM'
        cost = work.services[hbm_port]*first/billed[hbm_port] if first else 0.
        packet_wire, bill, completion = None, (), {}
        if cost:
            demand[hbm_port] = issue[hbm_port] = cost
            completion = {hbm_port:cost}
            bill = (BackingCharge(hbm_port, first),)
            packet_wire = Wire(first, max(cost, raw))
            if warm is not None:
                packet_wire = packet_wire.with_buffer_reply(PLAIN_BUFFER, warm, cost)
        elif covered and warm is not None:
            # The wave issues before the shared data is ready. Its result
            # still joins all proved first fills and the queued L2 service.
            raw = warm
        inflight = ('cohort-enqueued', op.uid, i)
        receive = ('cohort-reply', op.uid, i)
        fills.append(receive)
        result.append(Work(raw, demand, incoming, (receive,), memory=work.memory, reads=True,
                           issue=issue, source=work.source, counter=work.counter,
                           issue_results=(inflight,), completion=completion, wave_services=lanes,
                           wire=packet_wire, backing_charges=bill))
        waits = [fills[j] for j in order]
        if repeat:
            port = 'MEMORY_L2'
            cost = work.services[port]*repeat/billed[port]
            deliver = ('cohort-l2-delivery', op.uid, i)
            result.append(Work(0., {port:cost}, (inflight, *waits), (deliver,), source=work.source,
                               issue={port:cost}, completion={port:cost}, wire=Wire(repeat, cost),
                               backing_charges=(BackingCharge(port, repeat),)))
            waits = [deliver]
        out = ('cohort-result', op.uid, i)
        result.append(Work(0., inputs=(receive,*waits), outputs=(out,), source=work.source))
        outputs.append(out)
    result.append(Work(0., inputs=tuple(outputs), outputs=work.outputs, source=work.source,
                       memory=work.memory, reads=True))
    return proved_expansion(work, result, 'mixed_register_cohort')

def attach_memory_packets(work, expansion):
    """A grouped completion cannot attest to its earlier packet arrivals."""
    wire = work.wire
    if wire is not None and expansion is not None and sum(part.reads or part.oob_buffer_report for part in expansion.nodes) > 1:
        # The per-packet identities remain bound inside the proof. CPU
        # fallback preserves the cold backing charges and whole RAW clock.
        wire = replace(wire, read_key=None, immutable_l2_bytes=0, private_projection=None, l2_feed_ticks=0.)
    return replace(work, device_expansion=expansion, wire=wire)


def expose_packets(domains, *, include_waves=True, deferred=False, compact_circuits=False):
    """Select complete producer/consumer rewrites within their control scopes.

    The same bound packet graph is visible to both replay scopes. An absent
    producer withdraws the whole rewrite, so a later consumer cannot use a
    frontier token that a grouped producer never published.
    """
    count = wave_count = rewrites = 0

    def expand(nodes):
        nonlocal count, wave_count, rewrites
        out = []
        for node in nodes:
            if isinstance(node, Loop):
                out.append(replace(node, body=expand(node.body)))
                continue
            if isinstance(node, Flow):
                out.append(replace(node, blocks=tuple((name, expand(body), parents)
                                                      for name, body, parents in node.blocks)))
                continue
            expansion = node.device_expansion
            if compact_circuits and expansion is not None and expansion.kind == 'component_circuit':
                # This expansion exports only the original whole SSA value.
                # The parent retains its ports and calibrated isolated tail.
                expansion = None
            if expansion is not None and expansion.kind == 'wave_local' and not include_waves:
                fallback = getattr(expansion, 'fallback', None)
                release = node.wave_memory_release
                expansion = fallback or (release.fallback if release is not None else None)
            if expansion is None:
                out.append(node)
                continue
            rewrites += 1
            size = getattr(expansion, 'packet_count', None)
            extra = (len(expansion.nodes) if size is None else size) - 1
            count += extra
            if expansion.kind == 'wave_local':
                wave_count += extra
            if deferred and size is not None:
                out.append(expansion)
            else:
                out.extend(expansion.nodes)
        return out

    expanded = []
    for nodes, weight in domains:
        before = rewrites
        out = expand(nodes)
        if rewrites != before and not live_in(out)[0] <= live_in(nodes)[0]:
            return domains, {'source_packet_events': 0, 'rejected_device_expansion': 'unbound frontier dependency'}
        expanded.append((out, weight))
    stats = {'source_packet_events': count}
    if wave_count:
        stats['source_wave_packet_events'] = wave_count
    return (expanded if rewrites else domains), stats


def packet_variants(domains, *, deferred=False):
    """Keep earlier register and memory proofs if wave detail is withdrawn."""
    expanded, detail = expose_packets(domains, deferred=deferred)
    wave = detail.get('source_wave_packet_events', 0)
    if wave:
        from functools import cache

        @cache
        def without_waves():
            reduced, retained = expose_packets(domains, include_waves=False, deferred=deferred)
            return (reduced if retained['source_packet_events'] else None), retained

        if deferred:
            # Both calendars can try this graph. Only build it after the
            # detailed graph is declined, and materialize it once per launch.
            return expanded, lambda: without_waves()[0], detail, lambda: without_waves()[1]
        reduced, retained = without_waves()
        return expanded, reduced, detail, retained
    return expanded, None, detail, {'source_packet_events': 0}


def used_packets(proof, detail, retained):
    level = proof.get('replay_graph_detail')
    if level == 'memory_packets':
        return proof['budgeted_packet_detail']
    if level == 'whole':
        return {'source_packet_events': 0, 'packets_budgeted_as_bursts': detail['source_packet_events']}
    if level == 'packets':
        return dict(retained() if callable(retained) else retained,
                    packets_budgeted_as_bursts=detail['source_wave_packet_events'])
    return detail


def device_stream(domains, blocks, compute_units, resident, *,
                  reuse_capacity=0, read_capacity=0, l2_rate=0., placement=None,
                  variants=None, preparation=None, totals=None, fair_hbm_ingress=False,
                  allow_cu_share=True, event_budget=None):
    """Replay whole-device service even when no CTA needs a refill slot."""
    grouped = []
    proofs = False
    for nodes, weight in domains:
        if reuse_capacity and l2_rate and all(isinstance(node, Work) for node in nodes):
            nodes, found = annotate_reload_pairs(nodes, l2_rate)
            proofs |= found
        grouped.append((nodes, weight))
    if all(a is b for (a, _), (b, _) in zip(domains, grouped)):
        grouped = domains
    else:
        variants = None  # Rebind the wire annotations; never reuse old packets.
    expanded, reduced, packets, retained = variants or packet_variants(grouped, deferred=True)
    window=reuse_capacity if proofs else 0
    count = packets['source_packet_events']
    score, evidence = replay_streaming_device(expanded, blocks, compute_units, resident,
                                              reuse_capacity=window, read_capacity=read_capacity, l2_rate=l2_rate,
                                              expose_loops=True, allow_cohorts=True, placement=placement,
                                              coarse_domains=grouped if count else None,
                                              without_wave_values=reduced, preparation=preparation,
                                              compact_packets=lambda: expose_packets(grouped, deferred=True, compact_circuits=True),
                                              totals=totals if count or expanded is grouped else None,
                                              allow_cu_share=allow_cu_share,
                                              fair_hbm_ingress=fair_hbm_ingress, event_budget=event_budget)
    return score, dict(evidence, **used_packets(evidence, packets, retained))
