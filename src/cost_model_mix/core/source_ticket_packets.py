"""Wave-local LDS stores whose addresses are distinct counter tickets.

No alias is removed across source operations. Within this one source store,
independent register and wave packets may enter the shared bank queue as soon
as their OWN inputs are ready. They don't get independent service alongside
earlier atomics. A zero-work admission and retirement carry the original
aggregate memory effect.
"""
from dataclasses import dataclass
import math

from .algebra import Work, proved_expansion


@dataclass(frozen=True)
class TicketPacket:
    register: int
    wave: int
    front: float
    bank: float
    raw: float
    tail: float


def ticket_packets(hw, plan):
    if plan.ticket_store is None or not plan.writes or plan.reads:
        return ()
    packed = []
    for entry in plan.issue_packets:
        part = entry['plan']
        demand = part.demand
        owners = part.wave_demand
        if (entry['vector_elements'] != 1 or set(demand) != {'LGKM', 'LDS_MEMORY'}
                or not owners or set(part.wave_unknown_peak) or part.lds_completion_tail is None
                or any(port != 'LGKM' or not 0 <= wave < hw.p.warps for port, wave in owners)):
            return ()
        bank, tail = demand['LDS_MEMORY'] / len(owners), part.lds_completion_tail
        if (not all(math.isfinite(t) and t >= 0 for t in (bank, tail, part.latency, *owners.values()))
                or not bank or not all(owners.values())
                or not math.isclose(sum(owners.values()), demand['LGKM'], rel_tol=1e-9)):
            return ()
        packed.extend(TicketPacket(entry['register_group'], wave, front, bank, part.latency, tail)
                      for (_, wave), front in sorted(owners.items()))
        if len(packed) > 128:
            return ()
    return tuple(packed)


def expand_ticket_scatter(work, previous):
    packets = work.lds_ticket_packets
    if (not packets or not previous or not work.memory or not work.shared_allocations or work.reads
            or not work.writes or work.outputs or work.request != 'lgkm' or work.wire or work.backing_charges
            or set(work.services) != {'LGKM', 'LDS_MEMORY'} or not work.ticket_store_bank_guard):
        return None
    owner_front = math.fsum(p.front for p in packets)
    bank_total = math.fsum(p.bank for p in packets)
    if owner_front <= 0 or not math.isclose(bank_total, work.services['LDS_MEMORY'], rel_tol=1e-9):
        return None
    token = ('ticket-lds-admit', work.source_operation)
    parts = [Work(0., outputs=(token,), memory=work.memory, writes=True, source=work.source,
                  shared_allocations=work.shared_allocations)]
    completed, frontier = [], set()
    for packet in packets:
        args = tuple(('wave-value', value, packet.wave) if value in previous else value for value in work.inputs)
        frontier.update(i for i in args if i not in work.inputs)
        done = ('ticket-lds-issued-and-drained', work.source_operation, packet.register, packet.wave)
        completed.append(done)
        # Model-normalized front work conserves the coarse accounting; the
        # exact wave claim below supplies the actual slot occupancy.
        cost = {'LGKM': work.services['LGKM'] * packet.front / owner_front, 'LDS_MEMORY': packet.bank}
        parts.append(Work(packet.raw, cost, (token, *args), (done,), source=work.source,
                          issue={'LGKM': packet.front, 'LDS_MEMORY': packet.bank}, request='lgkm', counter='lgkm',
                          lds_completion_tail=packet.tail, logical_wave=packet.wave,
                          wave_services=(('LGKM', packet.wave, packet.front),), queued_lds_store=True,
                          ticket_store_bank_guard=True))
    parts.append(Work(0., inputs=tuple(completed), memory=work.memory, writes=True, source=work.source,
                      shared_allocations=work.shared_allocations))
    return proved_expansion(work, parts, 'wave_local', frontier_inputs=frontier)
