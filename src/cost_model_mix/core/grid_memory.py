"""Finite launch bandwidth and cold line fills for bounded raw-buffer kernels."""
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from ..models.native.buffer_ranges import definitions, raw_window
from ..models.native.geometry import buffer_arguments, size_of
from .algebra import work_totals


def raw_working_set(text, instance, grid, waves):
    """Enclose all global accesses over the launch in descriptor-relative spans.

    Only the straight, unswizzled HCU descriptor of a bound kernel argument
    is admitted. Tensor shapes do not bound the offsets of pointer arithmetic.
    Unknown addressing, write aliases and explicit memory policies fall back.
    """
    bindings = instance.get('provenance', {}).get('compiler_buffer_bindings', {})
    if not bindings or len(re.findall(r'^define\b', text, re.M)) != 1:
        return None
    scalars = tuple(sorted(('%' + k, v) for k, v in instance.get('sizes', {}).items() if type(v) is int))
    bounds = definitions(text, scalars, tuple(grid), waves)
    descriptors, spans = {}, {}
    signature = re.search(r'^define[^\n]+', text, re.M)
    formals = set(re.findall(r'ptr addrspace\(1\)[^,()]*? (%[-\w.$]+)(?=[,)])', signature[0]))
    for raw in text.splitlines():
        line = raw.strip().split(', !', 1)[0]
        if line.startswith(('declare ', '!', ';')):
            continue
        if re.search(r'\b(?:atomicrmw|cmpxchg|volatile|asm|invoke|callbr)\b', line):
            return None
        # Compare the pointer operand's space, not that of a loaded pointer.
        if re.match(r'(?:%[-\w.$]+ = )?(?:load|store) ', line):
            if not re.search(r', ptr addrspace\(3\) ', line):
                return None
            continue
        if 'call ' not in line:
            continue
        descriptor = re.fullmatch(
            r'(%[-\w.$]+) = (?:tail )?call ptr addrspace\(8\) @llvm\.amdgcn\.make\.buffer\.rsrc[^ (]*'
            r'\(ptr addrspace\(1\) (%[-\w.$]+), i16 0, i32 (\d+), i32 159744\)', line)
        if descriptor:
            name, base, extent = descriptor.groups()
            if base not in formals or base[1:] not in bindings:
                return None
            descriptors[name] = (base, int(extent))
            continue
        access = buffer_arguments(line)
        if access is None:
            # Vector ISA and the caller graph are checked separately. For IR
            # calls allow only intrinsics without extra global memory traffic.
            pure_or_sync = re.search(
                r'@llvm\.(?:amdgcn\.(?:workgroup\.id\.[xyz]|workitem\.id\.x|s\.barrier|s\.waitcnt|'
                r'readfirstlane|update\.dpp\.i32)|hcu\.mmac\.[.a-zA-Z0-9]+|[us](?:min|max)\.i32)\(', line)
            if pure_or_sync is None:
                return None
            continue
        form, op, typ, args, desc_i, offset_i = access
        desc = re.fullmatch(r'ptr addrspace\(8\) (%[-\w.$]+)', args[desc_i])
        if (form != 'raw' or desc is None or desc[1] not in descriptors
                or args[offset_i+1:] != ['i32 0', 'i32 0']):
            return None
        base, extent = descriptors[desc[1]]
        width = size_of(typ)
        window = raw_window(args[offset_i], extent, width, bounds)
        if window is None:
            return None
        key = base, op
        lo, end = window[0], window[1] + width
        if key in spans:
            lo, end = min(lo, spans[key][0]), max(end, spans[key][1])
        spans[key] = lo, end
    occupied = defaultdict(set)
    sizes = Counter()
    for (base, op), (lo, end) in spans.items():
        storage = bindings[base[1:]].get('storage')
        if storage is None:
            return None
        occupied[op].add(storage)
        # Count each formal separately, even when two views alias. Unknown
        # base phase can add one boundary line to the inclusive byte window.
        sizes[op] += 64 * (1 + (end-lo+62)//64)
    if not sizes['load'] or occupied['load'] & occupied['store']:
        return None
    return dict(sizes)


def launch_service(phases, blocks):
    ticks = Counter()
    for phase in phases:
        for channel, work in phase['services'].items():
            if channel.startswith('MEMORY_'):
                ticks[channel] += work * blocks
    return dict(ticks)


def account_memory(model, kernel, instance, grid, nodes, phases, local_ticks):
    blocks = math.prod(grid)
    service = launch_service(phases, blocks)
    proof = {'local_replay_ticks': local_ticks, 'grid_memory_service_ticks': service,
             'memory_overlap_contract': 'independent CU dependency clocks and whole-grid shared-channel service'}
    if not service or not kernel.paths.get('llir'):
        return max([local_ticks, *service.values()]), proof
    unsafe = any(
        inst.kind.startswith('scratch') or inst.kind == 'atomic'
        or inst.kind.startswith('vmem') and (not inst.opcode.startswith('buffer_')
            or re.search(r'\b(?:slc|glc|dlc|tfe|idxen|addr64)\b', inst.operands))
        or any(tag in inst.opcode for tag in ('invl', 'wbinv', 'dcache_wb', 'atomic'))
        for inst in kernel.instructions)
    if not unsafe and not kernel.resources.get('private_bytes'):
        spans = raw_working_set(Path(kernel.paths['llir']).read_text(), instance, grid, kernel.resources['num_waves'])
        plateaus = model.cal.cache_knees.get('platform_ends', [])
        capacity = min(model.cal.contract.l2_bytes, plateaus[1]) if len(plateaus) > 1 else 0
        if spans and sum(spans.values()) <= capacity and service.get('MEMORY_HBM', 0.) > 0:
            channel = model.cal.memory_service_contract
            hbm = channel.bound(1, 'load', 'HBM', 1)[1]
            l2 = channel.bound(1, 'load', 'L2', 1) if ('load','L2') in channel.peaks else None
            if l2 is not None:
                # Separate global upper envelopes over alternative CFG paths.
                # Taking the smaller HBM envelope also retains the original
                # mixed-direction bound when the extrema are on different paths.
                reads = blocks * work_totals(nodes, lambda w: w.reads).get('MEMORY_HBM', 0.)
                stores = blocks * work_totals(nodes, lambda w: w.writes).get('MEMORY_HBM', 0.)
                cold = min(reads, spans['load'] * hbm)
                service = dict(service, MEMORY_HBM=min(service['MEMORY_HBM'], stores + cold),
                               MEMORY_L2=service.get('MEMORY_L2', 0.) + reads * l2[1]/hbm)
                proof.update(grid_memory_service_ticks=service, streaming_grid_memory_service_ticks=launch_service(phases,blocks),
                             resident_read_model={'line_window_bytes':spans, 'capacity_bytes':capacity, 'cold_fill_ticks':cold,
                               'assumption':'cold stage, capacity-resident read-only lines, no conflict/interference eviction; stores remain streaming'})
    return max([local_ticks, *service.values()]), proof
