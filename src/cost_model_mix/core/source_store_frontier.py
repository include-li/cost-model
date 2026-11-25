"""Publish independent raw-buffer store packets without weakening alias order."""

from dataclasses import replace

from ..models.ttgir.memory_access import default_cache
from .algebra import Flow, Loop, Work, proved_expansion, walk
from .dispatch import wave_services
from .source_device_packets import expand_memory, packet_proof
from .source_wave_memory import wave_store_parts


def _disjoint_groups(plan, registers):
    rows = {row['register_group']: row for row in plan.geometry if 'waves' in row and 'register_group' in row}
    span, terms = [], None
    for start, _ in registers:
        row = rows.get(start, {})
        if not row.get('address_ranges_complete') or row.get('unknown_control'):
            return False
        ranges = row.get('address_ranges', ())
        if not ranges:
            return False
        for item in ranges:
            base = tuple(tuple(term) for term in item['terms'])
            if terms is not None and base != terms:
                return False
            terms = base
        span.append((min(r['lower'] for r in ranges), max(r['upper'] for r in ranges)))
    span.sort()
    return all(end <= start for (_, end), (start, _) in zip(span, span[1:]))


def store_frontier(hw, work, values, replay_work, normalized, *, unused_write_witness=False, ready_by_wave=()):
    """Use each data group at its store; keep the original whole-region effect.

    An issue-only alias admission waits for prior overlapping reads/writes.
    The requests can enter VMEM independently, without a false WAW wait on
    the whole region between disjoint packets. The final alias clock is
    after *all* postings retire. The two bookkeeping nodes send no bytes.
    """
    if not work.inputs:
        return None
    op, plan = work.source_lowering
    wire = work.wire
    if (op.opcode != 'hcug.buffer_store' or not default_cache(op) or not work.writes or work.reads or
            work.device_expansion is not None or not work.memory or wire is None or
            (wire.kind and not (unused_write_witness and wire.kind == 'buffer_store')) or
            wire.tag is not None or wire.read_key is not None or wire.port_bytes or
            wire.private_projection is not None or wire.l2_line_bound or work.cold_raw is not None):
        return None
    quotas = packet_proof(plan)
    if (quotas is None or not 2 <= len(quotas) <= 4 or any(n <= 0 for n in quotas) or
            len(quotas) != len(plan.issue_packets) or (values is not None and len(quotas) != len(values))):
        return None
    registers = [(p['register_group'], p['vector_elements']) for p in plan.issue_packets]
    groups = [tuple(range(start, start + size)) for start, size in registers]
    if (len(set(groups)) != len(groups) or (values is not None and any(group not in values for group in groups))
            or not _disjoint_groups(plan, registers)):
        return None

    charges = [(normalized(hw, p['plan'], hw.service_waves, False),
                normalized(hw, p['plan'], hw.p.warps, True)) for p in plan.issue_packets]
    owners = tuple(wave_services(p['plan'], hw.p.warps) for p in plan.issue_packets)
    addresses = work.inputs[1:]  # A raw buffer store's operand zero is the data value.
    prep = tuple(replay_work(hw, op, p['address_setup'], addresses, (('store-address', op.uid, i),))
                 if 'address_setup' in p else None for i, p in enumerate(plan.issue_packets))
    expanded = expand_memory(work, op, plan, charges, wave_claims=owners, address_setup=prep)
    if expanded is None:
        return None
    first = ('store-alias-ready', op.uid)
    parts = [Work(0., outputs=(first,), memory=work.memory, writes=True, source=work.source)]
    stores = 0
    frontier = set() if values is None else set(values.values())
    for part in expanded.nodes[:-1]:
        if not part.writes:
            parts.append(part)
            continue
        data = work.inputs[0] if values is None else values[groups[stores]]
        ins = tuple(inp for inp in part.inputs if inp != work.inputs[0])
        packet = plan.issue_packets[stores]
        emitted = None
        if data in ready_by_wave and packet.get('wave_line_spans') is not None:
            raw = dict(packet)
            raw.pop('address_setup', None)  # already an event in expanded
            emitted = wave_store_parts(hw, replace(part, inputs=(data,*ins)), op, raw, first,
                                       (op.uid, stores), local_value=True)
        if emitted is not None:
            writes, pending = emitted
            parts.extend(writes)
            parts.append(Work(0., inputs=pending, outputs=part.outputs, source=part.source))
            frontier.update(('wave-value',data,w) for w in range(hw.p.warps))
        else:
            parts.append(replace(part, inputs=(*ins,first,data), memory='', writes=False))
        stores += 1
    if stores != len(groups):
        return None
    parts.append(replace(expanded.nodes[-1], memory=work.memory, writes=True))
    return proved_expansion(work, parts, 'register_store', frontier_inputs=frontier)


def expose_store_packets(hw, nodes, evidence, replay_work, normalized):
    """Separate VMEM arrivals for disjoint stores, even with whole-SSA data.

    A younger packet of a non-atomic store need not wait for completion of
    an earlier disjoint packet. Store-to-load priming still requires a real
    whole-writer completion marker, so do not remove a writer witness when
    any eligible reader may use it. Actual port work and bytes stay charged.
    """
    reloadable = {
        node.memory.storage for node in walk(nodes)
        if node.reads and not node.writes and node.wire is not None
        and node.wire.kind == 'global_load' and getattr(node.memory, 'complete', False)
    }

    def scope(body):
        result = []
        for node in body:
            if isinstance(node, Loop):
                node = replace(node, body=scope(node.body))
            elif isinstance(node, Flow):
                node = replace(node, blocks=tuple((name, scope(block), parents) for name, block, parents in node.blocks))
            elif node.writes and node.source_lowering is not None and node.device_expansion is None:
                storage = getattr(node.memory, 'storage', None)
                proof = store_frontier(hw, node, None, replay_work, normalized,
                                       unused_write_witness=storage is not None and storage not in reloadable)
                if proof is not None:
                    evidence.append({'store_line': node.source, 'store_packets': sum(part.wire is not None for part in proof.nodes)})
                    node = replace(node, device_expansion=proof)
            result.append(node)
        return result

    return scope(nodes)
