#!/usr/bin/env python3
"""Compare public source-mapped and physical scalar loop bounds, timing-blind.

No geometry scheduling, operator measurements, pairwise verdicts or pricing.
A conflicting proven native bound is a compiler/control-model issue, never a
reason to fit prices or decision thresholds to benchmark outcomes.
"""
import argparse
from pathlib import Path
from collections import Counter

from cost_model_mix.storage import read_json, identity, digest, write_json
from cost_model_mix.models.isa_reference.extract import extract_kernel
from cost_model_mix.models.isa_reference.cfg import build_cfg
from cost_model_mix.native_recurrence import _source_count, _native_count
from cost_model_mix.native_expansion import physical_multiblock_count


def run(pool_path, output):
    pool = read_json(pool_path)
    seen = set()
    counts = Counter()
    conflicts = []
    source_expansion_candidates = []
    for group in pool['groups']:
        if group['status'] != 'ready':
            continue
        if digest(group['request']) != group['request_sha256']:
            raise ValueError('Frozen request changed')
        request = read_json(group['request'])
        for candidate in request['candidates']:
            spec = candidate['layers'].get('isa', {})
            for record in spec.get('kernels', []):
                key = identity([record, request['instance']])
                if key in seen:
                    continue
                seen.add(key)
                kernel = extract_kernel(record, request['instance'])
                for name, actual in kernel.hashes.items():
                    path = kernel.paths[name]
                    expected = request['read_contract']['isa'].get(str(Path(path).resolve()))
                    if expected != actual:
                        raise ValueError('Frozen artifact changed: '+path)
                cfg = build_cfg(kernel.instructions)
                counts['kernels'] += 1
                counts['backedges'] += len(cfg.backedges)
                loop_rows = []
                for loop in cfg.loop_carried:
                    source = _source_count(kernel, cfg, loop)
                    native = (_native_count(cfg, loop) if loop['header'] == loop['latch'] and len(loop['blocks']) == 1
                              else physical_multiblock_count(cfg, loop))
                    loop_rows.append((loop, source, native))
                    counts['known_source'] += source is not None
                    counts['known_physical'] += native is not None
                    counts['both_known'] += source is not None and native is not None
                    if source is not None and native is not None and source != native:
                        counts['conflicts'] += 1
                        conflicts.append({'group_id': group['id'], 'candidate': candidate['id'],
                            'artifact': record.get('amdgcn'), 'header': loop['header'], 'latch': loop['latch'],
                            'source_count': source, 'physical_count': native,
                            'note': 'source instance bindings not caller-rebound; any conflict requires actual-stage caller verification before a model change'})
                scopes = [set(loop['blocks']) for loop, _, _ in loop_rows]
                flat = not any(a & b for i,a in enumerate(scopes) for b in scopes[i+1:])
                valid = bool(loop_rows) and flat and not cfg.warnings
                estimated_events = sum(len(b.instructions) for b in cfg.blocks if all(b.id not in scope for scope in scopes))
                for loop, source, native in loop_rows:
                    nodes = set(loop['blocks'])
                    count = native if native is not None else source
                    exits = [(n,t) for n in nodes for t in cfg.blocks[n].successors if t not in nodes]
                    valid &= (count is not None and 1 <= count <= 4096 and float(count).is_integer()
                              and len(exits) == 1 and exits[0][0] == loop['latch']
                              and not any(n != loop['header'] and any(p not in nodes for p in cfg.blocks[n].predecessors) for n in nodes))
                    if count is not None:
                        estimated_events += int(count)*sum(len(cfg.blocks[n].instructions) for n in nodes)
                if valid and estimated_events <= 200000 and any(source is not None and native is None for _,source,native in loop_rows):
                    counts['source_only_flat_expansion_kernels'] += 1
                    source_expansion_candidates.append({'group_id':group['id'],'candidate':candidate['id'],
                        'artifact':record.get('amdgcn'),'estimated_issue_events':estimated_events,
                        'loops':[{'header':loop['header'],'latch':loop['latch'],'source':source,'physical':native} for loop,source,native in loop_rows],
                        'caller_rebound_instance_still_required':True})
    write_json(output, {'timing_or_pairwise_labels_read': False, 'counts': dict(counts), 'conflicts': conflicts,
                        'source_expansion_candidates':source_expansion_candidates})
    print(dict(counts))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    run(args.pool, args.output)
