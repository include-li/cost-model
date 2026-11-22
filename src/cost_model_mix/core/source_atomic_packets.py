"""Source-only wave scoreboards for direct, returning LDS atomics.

Byte/alias effects still cover the same address. A logical wave's ready time
is a packet-arbitration scenario over the measured shared-address service;
it isn't a claim about which real wave wins a bank or receives a ticket.
"""
from dataclasses import replace

from .algebra import Work, proved_expansion
from ..models.ttgir.ttgir_atomic_contracts import ATOMIC_RESOURCE


def returning_atomic_waves(work, waves, previous):
    packet = work.atomic_wave_release
    if (packet is None or packet.waves != waves or not work.relaxed_lds_atomic
            or not work.memory or not work.shared_allocations or not (work.reads and work.writes)
            or len(work.outputs) != 1 or work.request != 'lgkm' or work.wire or work.backing_charges
            or set(work.services) != {ATOMIC_RESOURCE}):
        return None
    # Do not reserve the calibrated *last issue span* for every packet.
    # It includes queue backpressure. Use the isolated single request for
    # the actual front-end work, and keep the full raw atomic bank bill.
    front_work = packet.issue * packet.registers
    parent = replace(work, services={**work.services, 'LGKM': front_work * waves},
                     issue={**work.issue, 'LGKM': max(work.issue.get('LGKM', 0.), front_work)},
                     wave_services=tuple(('LGKM', wave, front_work) for wave in range(waves)))
    parts = []
    output = work.outputs[0]
    incoming = [tuple(('wave-value', value, wave) if value in previous else value for value in work.inputs)
                for wave in range(waves)]
    frontier = {value for args in incoming for value in args if value not in work.inputs}
    service = {ATOMIC_RESOURCE: packet.service, 'LGKM': packet.issue}
    latency = packet.service + packet.return_tail
    for register in range(packet.registers):
        for wave, args in enumerate(incoming):
            # Register requests from a wave are issued in order, not drained
            # after each source scalarization. The end join sees all effects.
            parts.append(Work(latency, service, args, (('atomic-raw', output, wave, register),),
                              work.memory, reads=True, writes=True, source=work.source,
                              issue=service, request='lgkm', counter='lgkm',
                              completion={ATOMIC_RESOURCE: latency}, shared_allocations=work.shared_allocations,
                              wave_services=(('LGKM', wave, packet.issue),), logical_wave=wave,
                              relaxed_lds_atomic=True))
    finished = []
    for wave in range(waves):
        ready = ('wave-value', output, wave)
        dependencies = tuple(('atomic-raw', output, wave, i) for i in range(packet.registers))
        parts.append(Work(0., inputs=dependencies, outputs=(ready,), source=work.source))
        finished.append(ready)
    parts.append(Work(0., inputs=tuple(finished), outputs=work.outputs, source=work.source))
    expansion = proved_expansion(parent, parts, 'wave_local', frontier_inputs=frontier)
    return replace(parent, device_expansion=expansion) if expansion is not None else None
