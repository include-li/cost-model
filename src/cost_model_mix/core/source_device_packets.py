"""Qualified packet exposure for TTGIR CU and device calendars.

Expand a VMEM issue burst, keeping its original bytes and conservative
whole-SSA completion. No probe placement, dynamic address, or compiled
instruction order is invented by the event scheduler.
"""
import math
from dataclasses import replace

from ..models.memory_service import BackingCharge
from .algebra import Flow, Loop, Work, proved_expansion
from .calendar import live_in, replay_streaming_device
from .source_cache_replay import Wire, annotate_reload_pairs


def packet_proof(plan):
    quota = plan.packet_quota
    return quota.by_packet if quota is not None else None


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


def expand_memory(work, op, plan, charges, *, wave_claims=(), address_setup=()):
    """Preserve the exact launch traffic charge but expose request arrivals.

    ``charges`` is one (resident-CU demand, CTA issue) pair per packet.
    The caller produces it using the current TTGIR instruction pricing.
    The device-side traffic allocation is from source packet line counts.
    """
    quotas = packet_proof(plan)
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
        packets.append(Work(raw, services, incoming, (label,),
                            work.memory, reads=work.reads, writes=work.writes, source=work.source,
                            issue=issue, issue_scope=work.issue_scope, service_scope=work.service_scope,
                            counter=work.counter, completion={channel: cost},
                            backing_charges=(BackingCharge(channel, amount),) if amount else (),
                            wave_services=lanes,
                            wire=Wire(int(amount), max(raw, cost), read_key=(work.wire.read_key, index)
                                      if work.wire.read_key is not None else None) if work.wire else None))
    # Full SSA completion still gates all consumers. A store concerns a
    # shared allocation region just as before, not a newly promised alias.
    packets.append(Work(0., inputs=tuple(completion), outputs=work.outputs, source=work.source))
    return proved_expansion(work, packets, 'vmem_requests')


def expose_packets(domains):
    """Select complete producer/consumer rewrites within their control scopes.

    The same bound packet graph is visible to both replay scopes. An absent
    producer withdraws the whole rewrite, so a later consumer cannot use a
    frontier token that a grouped producer never published.
    """
    count = 0
    rewrites = 0

    def expand(nodes):
        nonlocal count, rewrites
        out = []
        for node in nodes:
            if isinstance(node, Loop):
                out.append(replace(node, body=expand(node.body)))
            elif isinstance(node, Flow):
                out.append(replace(node, blocks=tuple((name, expand(body), parents)
                                                      for name, body, parents in node.blocks)))
            elif node.device_expansion is not None:
                rewrites += 1
                count += len(node.device_expansion.nodes) - 1
                out.extend(node.device_expansion.nodes)
            else:
                out.append(node)
        return out

    expanded = []
    for nodes, weight in domains:
        before = rewrites
        out = expand(nodes)
        if rewrites != before and not live_in(out)[0] <= live_in(nodes)[0]:
            return domains, {'source_packet_events': 0, 'rejected_device_expansion': 'unbound frontier dependency'}
        expanded.append((out, weight))
    return expanded, {'source_packet_events': count}


def device_stream(domains, blocks, compute_units, resident, *,
                  reuse_capacity=0, read_capacity=0, l2_rate=0., placement=None):
    """Replay whole-device service even when no CTA needs a refill slot."""
    grouped = []
    proofs = False
    for nodes, weight in domains:
        if reuse_capacity and l2_rate and all(isinstance(node, Work) for node in nodes):
            nodes, found = annotate_reload_pairs(nodes, l2_rate)
            proofs |= found
        grouped.append((nodes, weight))
    expanded, packets = expose_packets(grouped)
    window=reuse_capacity if proofs else 0
    count = packets['source_packet_events']
    score, evidence = replay_streaming_device(expanded, blocks, compute_units, resident,
                                              reuse_capacity=window, read_capacity=read_capacity, l2_rate=l2_rate,
                                              expose_loops=True,
                                              allow_cohorts=not count, placement=placement)
    if count and score is None and evidence.get('reason_code') == 'event_budget':
        # Use the same device scheduling contract with aggregate access
        # arrivals when the extra packet expansion itself exceeds budget.
        score, evidence = replay_streaming_device(grouped, blocks, compute_units, resident,
                                                  reuse_capacity=window, read_capacity=read_capacity, l2_rate=l2_rate,
                                                  allow_cohorts=True,
                                                  expose_loops=True, placement=placement)
        evidence['packets_budgeted_as_bursts'] = count
        packets['source_packet_events'] = 0
    return score, dict(evidence, **packets)
