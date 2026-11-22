"""Qualified packet exposure for device streaming, not a second ranking layer.

Expand a VMEM issue burst, keeping its original bytes and conservative
whole-SSA completion. No probe placement, dynamic address, or compiled
instruction order is invented by the event scheduler.
"""
import math

from ..models.memory_service import BackingCharge
from .algebra import Work, proved_expansion
from .calendar import live_in, replay_streaming_device
from .source_cache_replay import Wire, annotate_reload_pairs


def packet_proof(plan):
    quota = plan.packet_quota
    return quota.by_packet if quota is not None else None


def expand_memory(work, op, plan, charges):
    """Preserve the exact launch traffic charge but expose request arrivals.

    ``charges`` is one (resident-CU demand, CTA issue) pair per packet.
    The caller produces it using the current TTGIR instruction pricing.
    The device-side traffic allocation is from source packet line counts.
    """
    quotas = packet_proof(plan)
    channels = [(key, value) for key, value in work.services.items() if key.startswith('MEMORY_')]
    if quotas is None or len(channels) != 1 or len(charges) != len(quotas) or work.barrier:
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
        raw = plan.issue_packets[index]['plan'].latency
        packets.append(Work(raw, services, work.inputs, (label,),
                            work.memory, reads=work.reads, writes=work.writes, source=work.source,
                            issue=issue, issue_scope=work.issue_scope, service_scope=work.service_scope,
                            counter=work.counter, completion={channel: cost},
                            backing_charges=(BackingCharge(channel, amount),) if amount else (),
                            wire=Wire(int(amount), max(raw, cost)) if work.wire else None))
    # Full SSA completion still gates all consumers. A store concerns a
    # shared allocation region just as before, not a newly promised alias.
    packets.append(Work(0., inputs=tuple(completion), outputs=work.outputs, source=work.source))
    return proved_expansion(work, packets, 'vmem_requests')


def device_stream(domains, blocks, compute_units, resident, *, reuse_capacity=0, l2_rate=0.):
    """Schedule a streaming launch only after single-CU cost is available."""
    if blocks <= compute_units * resident:
        return None, {'reason': 'whole launch fits initial residency'}
    expanded = []
    grouped=[]
    count = 0
    proofs=False
    valid = True
    for nodes, weight in domains:
        if any(not isinstance(n, Work) for n in nodes):
            return None, {'reason': 'unexpanded control scope'}
        if reuse_capacity and l2_rate:
            nodes,found=annotate_reload_pairs(nodes,l2_rate)
            proofs|=found
        grouped.append((nodes,weight))
        out = []
        for work in nodes:
            if work.device_expansion is not None:
                count += len(work.device_expansion.nodes) - 1
                out.extend(work.device_expansion.nodes)
            else:
                out.append(work)
        if len(out) != len(nodes) or any(work.device_expansion is not None for work in nodes):
            valid &= live_in(out)[0] <= live_in(nodes)[0]
        expanded.append((out, weight))
    window=reuse_capacity if proofs else 0
    if not valid:
        # Withdraw the whole rewrite, not one producer in a group of
        # dependent expansions. Keep the same joint port clocks.
        score, evidence = replay_streaming_device(grouped, blocks, compute_units, resident,
                                                  reuse_capacity=window, allow_cohorts=True)
        return score, dict(evidence, source_packet_events=0, rejected_device_expansion='unbound frontier dependency')
    score, evidence = replay_streaming_device(expanded, blocks, compute_units, resident,reuse_capacity=window)
    if score is None and evidence.get('reason_code') == 'event_budget':
        # Use the same device scheduling contract with aggregate access
        # arrivals when the extra packet expansion itself exceeds budget.
        score, evidence = replay_streaming_device(grouped, blocks, compute_units, resident,
                                                  reuse_capacity=window, allow_cohorts=True)
        evidence['packets_budgeted_as_bursts'] = count
        count = 0
    return score, dict(evidence, source_packet_events=count)
