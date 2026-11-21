#!/usr/bin/env python3
"""Reduce the accepted GPU0 supplement without consuming any operator timing."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
from itertools import product
import json
import math
from pathlib import Path

NAME = 'supplement-16wave-smem-narrow/measurements.json'
SCHEMA = 'bw1000-16wave-smem-narrow-v1'
ROOT = Path(__file__).resolve().parents[1]


def csv_rows(path):
    with path.open(newline='') as file:
        yield from csv.DictReader(file)


def sha(path):
    with path.open('rb') as file:
        digest = hashlib.sha256()
        for block in iter(lambda: file.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def reduce(campaign, isa):
    results = campaign / 'results'
    acceptance = json.loads((results / 'acceptance.json').read_text())
    analysis = json.loads((results / 'analysis.json').read_text())
    rates = acceptance['calibrations_mhz']
    if (acceptance['status'] != 'pass' or acceptance['physical_gpu'] != 0
            or acceptance['pci'] != '0000:09:00.0' or set(rates) != {'1', '2', '3'}
            or any(not math.isfinite(rate) or rate <= 0 for rate in rates.values())
            or acceptance['stability_recheck']['status'] != 'pass'
            or analysis['completed_tasks'] != sum(acceptance['conditions_by_family'].values())
            or analysis['missing_tasks'] or analysis['failed_tasks']):
        raise ValueError('Expected the complete, accepted three-batch GPU0 campaign')

    def grouped(name, select, key):
        groups = defaultdict(dict)
        for row in csv_rows(results / name):
            params = json.loads(row['conditions'])
            if select(row, params):
                group = groups[key(row, params)]
                if row['batch'] in group:
                    raise ValueError(f'Duplicate batch in {name}: {params}')
                group[row['batch']] = row
        return groups

    def batch_rows(groups, key):
        rows = groups[key]
        if set(rows) != set(rates):
            raise ValueError(f'Missing measurement batches: {key}')
        return [rows[b] for b in sorted(rows)]

    def numbers(rows, column):
        seq = [float(r[column]) for r in rows]
        if not all(map(math.isfinite, seq)):
            raise ValueError(f'Invalid measurement: {column}')
        return seq

    def memory_key(row, params):
        return row['family'], tuple(sorted((k, v) for k, v in params.items() if k != 'n'))

    timing = grouped('measurements.csv', lambda r, p: r['family'] in ('smem_completion', 'narrow_completion')
                     and r['selection'] == 'wave0' and r['method'] == 'clock' and r['variant'] == 'paired_net'
                     and p['n'] == 1 and r['metric'] in ('issue_ticks', 'total_ticks', 'drain_ticks', 'total_ticks_per_step'),
                     lambda r, p: (memory_key(r, p), r['metric']))
    fits = grouped('issue-fits.csv', lambda r, p: r['selection'] == 'wave0' and r['variant'] == 'paired_net', memory_key)
    pmc = {(r['family'], r['width'], r['kind'], r['address'], r['state'], r['mode']): r
           for r in csv_rows(results / 'pmc.csv')}

    def memory(family, **params):
        def samples(metric, mode):
            key = (family, tuple(sorted(dict(params, mode=mode).items())))
            return numbers(batch_rows(timing, (key, metric)), 'median')
        issue_fits = batch_rows(fits, (family, tuple(sorted(dict(params, mode='batch').items()))))
        slopes, r2 = numbers(issue_fits, 'slope'), numbers(issue_fits, 'r_squared')
        stable = min(slopes) > 0 and min(r2) >= .95 and max(slopes) - min(slopes) <= 4
        pmcs = [pmc[(family,) + tuple(str(params.get(k, '')) for k in ('width', 'kind', 'address')) + (params['state'], mode)]
                for mode in ('batch', 'chain')]
        return dict(total_ticks=samples('total_ticks', 'batch'), issue_ticks=samples('issue_ticks', 'batch'),
                    drain_ticks=samples('drain_ticks', 'batch'), chain_ticks=samples('total_ticks_per_step', 'chain'),
                    issue_fit_ticks=slopes, issue_fit_r2=r2, stable_issue_fit=stable,
                    pmc=[dict(classification=r['classification'], hit_fraction=float(r['extra_tcc_hit_fraction']) if r['extra_tcc_hit_fraction'] else None) for r in pmcs])

    smem = [dict(opcode='s_load_dword' + (f'x{width}' if width > 1 else ''), width_bytes=4*width,
                 scene={'hot': 'hot_4KiB', 'L2': 'primed_1MiB', 'HBM': 'flushed_32MiB'}[state],
                 **memory('smem_completion', width=width, state=state))
            for width, state in product((1, 2, 4, 8, 16), ('hot', 'L2', 'HBM'))]
    narrow = []
    modes = ('vgpr64', 'sgpr_vgpr', 'offen', 'idxen', 'idxen_offen')
    for (kind, suffix), (address, mode), state in product(enumerate(('sbyte', 'ubyte', 'ushort')),
                                                        enumerate(modes), ('L2', 'HBM')):
        metrics = memory('narrow_completion', kind=kind, address=address, state=state)
        if any(not (r['classification'] == 'L2_hit_dominant' and r['hit_fraction'] >= .8 if state == 'L2'
                    else r['classification'] == 'L2_miss_dominant' and r['hit_fraction'] <= .1) for r in metrics['pmc']):
            raise ValueError(f'Unconfirmed cache scene: {suffix}, {mode}, {state}')
        narrow.append(dict(opcode=('global' if address < 2 else 'buffer') + '_load_' + suffix,
                           width_bytes=2 if kind == 2 else 1, address_mode=mode, policy='glc', cache=state, **metrics))

    bare = dict(count=1, placement='once', wait=0, waves=16)
    isolated = grouped('event-fits.csv', lambda r, p: r['family'] == 'barrier16' and p == bare
                       and r['accepted_linear_fit'] == 'True', lambda r, p: r['selection'])
    event = numbers(batch_rows(isolated, 'workgroup'), 'normalized_slope')
    sequences = grouped('barrier-fits.csv', lambda r, p: p == dict(placement='once', wait=0, waves=16),
                        lambda r, p: r['selection'])
    slope = numbers(batch_rows(sequences, 'critical'), 'slope')
    if min(event + slope) <= 0:
        raise ValueError('Invalid empty-queue Barrier fits')
    queue_summary = Counter()
    for row in csv_rows(results / 'queue-residual.csv'):
        p = json.loads(row['conditions'])
        if not p['wait'] and row['selection'] == 'critical':
            queue_summary[p['vmem'], p['lgkm'], row['pending_observed'] == 'True'] += 1
    summary = [dict(vmem=v, lgkm=l, pending=pending, conditions=n) for (v, l, pending), n in sorted(queue_summary.items())]
    sources = [campaign / 'REPORT.md'] + [results / name for name in (
        'acceptance.json', 'analysis.json', 'measurements.csv', 'issue-fits.csv', 'pmc.csv', 'event-fits.csv',
        'barrier-fits.csv', 'queue-residual.csv', 'wait-barrier-event.csv', 'lds16-followup.csv', 'barrier-legacy-loop.csv')]
    isa_files = [isa / (entry + suffix) for entry in ('sync/barrier16', 'sync/wait_barrier16', 'smem/smem_completion',
                                                     'global/narrow_completion') for suffix in ('.hip', '.isa')]
    return dict(schema=SCHEMA, unit='clock64_timer_tick', independent_of_operator_timings=True,
                input_hashes={**{str(p.relative_to(campaign)): sha(p) for p in sources},
                              **{'bw1000/' + str(p.relative_to(isa)): sha(p) for p in isa_files}},
                acceptance=acceptance, barrier=dict(waves=16, isolated_event_ns=event, continuous_slope_ticks=slope),
                smem=smem, narrow=narrow, overlap_validation_only=summary)


def encoded(data):
    return (json.dumps(data, indent=2, allow_nan=False) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('isa', type=Path, help='microbenchmarks/bw1000 directory')
    parser.add_argument('--check', action='store_true', help='verify the checked-in reduction without changing it')
    args = parser.parse_args()
    root = ROOT / 'data/microbench/gfx936-zhiyuan-20261026'
    data = encoded(reduce(args.campaign, args.isa))
    manifest_path = root / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    digest = hashlib.sha256(data).hexdigest()
    target = root / NAME
    if args.check:
        if target.read_bytes() != data or manifest['sources'][NAME] != digest:
            raise SystemExit('Supplement or canonical manifest digest differs')
    else:
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
        manifest['sources'][NAME] = digest
        manifest_path.write_bytes(encoded(manifest))
    print(f'{NAME}: sha256={digest}')


if __name__ == '__main__':
    main()
