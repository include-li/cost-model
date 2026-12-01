"""Pack four contiguous scalar LDS reads in a proved straight-line read epoch."""
from collections import defaultdict
from dataclasses import replace

from ..models.ttgir.scalar_memory import plain_load
from ..models.ttgir.lds_broadcast_calibration import apply_uniform_price
from ..models.ttgir.ttgir_lds_requests import issue_bursts, packet_profiles
from .algebra import Flow, Loop
from .memory import Region
from .source_lds_address import literal_lds_read_address


_PACK_BYTES = 16


def sites(hw):
    """Uniform literal dwords in one explicitly aligned shared allocation."""
    result = {}
    for op in hw.p.operations:
        if not plain_load(op) or op.results[0].typ.element not in ('i32', 'f32'):
            continue
        pointer = op.operands[0].producer
        address = literal_lds_read_address(hw, pointer) if pointer is not None else None
        if address is not None:
            allocation = pointer.operands[0].producer
            align = int(allocation.attrs.get('alignment', _PACK_BYTES))
            if align >= _PACK_BYTES and align % _PACK_BYTES == 0:
                result[op.uid] = op, *address
    return result


def pack_scalar_lds_reads(hw, nodes, evidence, replay_work):
    """One calibrated DS b128 packet, with four original scalar results.

    The HCU LLVM load/store vectorizer can combine naturally aligned
    scalar reads of a common LDS base across effect-free instructions.
    Reject incomplete quarters, duplicate reads, masked loads, and every
    epoch boundary. The first literal pointer already requires the common
    base; later constant GEPs carry no separate data dependency.
    """
    eligible = sites(hw)
    if not eligible:
        return nodes

    def match(work):
        found = eligible.get(work.source_operation)
        if found is None:
            return None
        op, base, offset = found
        if (not work.reads or work.writes or work.request != 'lgkm' or not isinstance(work.memory, Region)
                or not work.memory.complete or work.memory.spans != (((), offset, offset + 4),)
                or len(work.shared_allocations) != 1 or work.device_expansion or work.lds_results
                or work.inputs != tuple(v.uid for v in op.operands)
                or work.outputs != tuple(v.uid for v in op.results)
                or set(work.services) != {'LGKM', 'LDS_MEMORY'}):
            return None
        return op, base, offset

    def pack(group):
        if not group:
            return []
        by_line = defaultdict(list)
        for index, node, proof in group:
            if proof is not None:
                op, base, offset = proof
                by_line[base, offset // _PACK_BYTES * _PACK_BYTES].append((index, node, op, offset))
        replacements = {}
        removed = set()
        for (base, offset), members in by_line.items():
            if sorted(item[3] for item in members) != list(range(offset, offset + _PACK_BYTES, 4)):
                continue
            first, work, op, _ = members[0]
            storage = work.memory.storage
            if any(node.memory.storage != storage for _, node, _, _ in members):
                continue
            lane = {'active': True, 'unknown': False, 'constant': offset, 'bank_terms': (), 'symbol_group': ''}
            geometry = {'width': _PACK_BYTES, 'lds_lane_offsets': [lane] * (hw.p.warps * hw.p.wave_size)}
            profiles, proof = packet_profiles(hw, 'ds_read_b128', _PACK_BYTES, geometry)
            plan = issue_bursts(hw, 'lds_load', tuple((burst, 1) for burst in profiles),
                                notes='Contiguous plain scalar LDS reads in one aligned, effect-free source epoch.')
            if plan.unknown or 'LDS_MEMORY' not in plan.demand or plan.lds_completion_tail is None:
                continue
            measured_same_address = (getattr(hw.p,'target',None)=='hip:gfx936' and hw.p.wave_size==64
                                     and apply_uniform_price(getattr(hw,'cal',None),plan,hw.p.warps))
            outputs = tuple(uid for _, node, _, _ in members for uid in node.outputs)
            packet = replay_work(hw, op, plan, work.inputs, outputs)
            replacements[first] = replace(packet, memory=Region(storage, (((), offset, offset + _PACK_BYTES),), True),
                                          reads=True, request='lgkm', shared_allocations=work.shared_allocations,
                                          uniform_lds_packet=True)
            removed.update(index for index, _, _, _ in members[1:])
            evidence.append({'allocation': base, 'offset_bytes': offset, 'width_bytes': _PACK_BYTES,
                             'measured_same_address': measured_same_address,
                             'lines': [node.source for _, node, _, _ in members], 'bank_conflict': proof['factor']})
        return [replacements.get(index, work) for index, work, _ in group if index not in removed]

    def scope(body):
        out, pending = [], []
        for i, node in enumerate(body):
            if isinstance(node, Loop):
                node = replace(node, body=scope(node.body))
            elif isinstance(node, Flow):
                node = replace(node, blocks=tuple((name, scope(block), parents) for name, block, parents in node.blocks))
            elif not (node.barrier or node.gate or node.in_order or node.waits):
                proof = match(node)
                if proof is not None or not (node.memory or node.reads or node.writes or node.request):
                    pending.append((i, node, proof))
                    continue
            out.extend(pack(pending))
            pending.clear()
            out.append(node)
        out.extend(pack(pending))
        return out

    return scope(nodes)
