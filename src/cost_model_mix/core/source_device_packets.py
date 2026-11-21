"""Qualified packet exposure for device streaming, not a second ranking layer.

Expand a VMEM issue burst, keeping its original bytes and conservative
whole-SSA completion. No probe placement, dynamic address, or compiled
instruction order is invented by the event scheduler.
"""
import math

from .algebra import Work
from .calendar import replay_streaming_device
from .source_cache_replay import Wire, annotate_reload_pairs


def packet_proof(plan):
    packets = plan.issue_packets
    if len(packets) <= 1:
        return None
    geometry = {g['register_group']: g for g in plan.geometry
                if 'register_group' in g and 'waves' in g}
    witness = next((g for g in plan.geometry if 'physical_packet_bytes' in g), {})
    physical = witness.get('physical_packet_bytes')
    if physical is None or len(geometry) != len(packets):
        return None
    quotas = []
    for packet in packets:
        row = geometry.get(packet['register_group'])
        if (row is None or row.get('unknown_control') or
                any(w.get('unknown_lanes') or w.get('unknown_control_lanes') for w in row['waves'])):
            return None
        quotas.append(sum(w['lines'] for w in row['waves']) * 64)
    apportioned = witness.get('device_packet_quotas')
    if apportioned is not None:
        quotas = list(apportioned)
    if (len(quotas) != len(packets) or any(n is None or n < 0 for n in quotas)
            or not physical or sum(quotas) != physical):
        return None
    return tuple(quotas)


def expand_memory(work, op, plan, charges):
    """Preserve the exact launch traffic charge but expose request arrivals.

    ``charges`` is one (resident-CU demand, CTA issue) pair per packet.
    The caller produces it using the current TTGIR instruction pricing.
    The device-side traffic allocation is from source packet line counts.
    """
    quotas = packet_proof(plan)
    channels = [(key, value) for key, value in work.services.items() if key.startswith('MEMORY_')]
    if quotas is None or len(channels) != 1 or len(charges) != len(quotas) or work.barrier:
        return ()
    channel, quantity = channels[0]
    if quantity <= 0 or not math.isfinite(quantity):
        return ()
    packets = []
    completion = []
    total = sum(quotas)
    for index, ((parts, issue), amount) in enumerate(zip(charges, quotas)):
        label = ('device-packet', op.uid, index)
        completion.append(label)
        cost = quantity * amount / total
        services = dict(parts, **{channel: cost})
        issue = dict(issue, **{channel: cost})
        packets.append(Work(plan.issue_packets[index]['plan'].latency, services, work.inputs, (label,),
                            work.memory, reads=work.reads, writes=work.writes, source=work.source,
                            issue=issue, issue_scope=work.issue_scope, service_scope=work.service_scope,
                            counter=work.counter,
                            wire=Wire(int(amount),max(plan.issue_packets[index]['plan'].latency,cost)) if work.wire else None))
    # Full SSA completion still gates all consumers. A store concerns a
    # shared allocation region just as before, not a newly promised alias.
    packets.append(Work(0., inputs=tuple(completion), outputs=work.outputs, source=work.source))
    return tuple(packets)


def device_stream(domains, blocks, compute_units, resident, *, reuse_capacity=0, l2_rate=0.):
    """Schedule a streaming launch only after single-CU cost is available."""
    if blocks <= compute_units * resident:
        return None, {'reason': 'whole launch fits initial residency'}
    expanded = []
    grouped=[]
    count = 0
    proofs=False
    for nodes, weight in domains:
        if any(not isinstance(n, Work) for n in nodes):
            return None, {'reason': 'unexpanded control scope'}
        if reuse_capacity and l2_rate:
            nodes,found=annotate_reload_pairs(nodes,l2_rate)
            proofs|=found
        grouped.append((nodes,weight))
        out = []
        for work in nodes:
            if work.device_packets:
                count += len(work.device_packets) - 1
                out.extend(work.device_packets)
            else:
                out.append(work)
        expanded.append((out, weight))
    window=reuse_capacity if proofs else 0
    score, evidence = replay_streaming_device(expanded, blocks, compute_units, resident,reuse_capacity=window)
    if count and score is None and 'event budget' in evidence.get('reason',''):
        # Use the same device scheduling contract with aggregate access
        # arrivals when the extra packet expansion itself exceeds budget.
        score, evidence = replay_streaming_device(grouped, blocks, compute_units, resident,reuse_capacity=window)
        evidence['packets_budgeted_as_bursts'] = count
        count = 0
    return score, dict(evidence, source_packet_events=count)
