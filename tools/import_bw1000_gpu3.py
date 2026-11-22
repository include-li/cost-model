#!/usr/bin/env python3
"""Build an independent price table and a portable, non-pricing evidence archive."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import tarfile

ROOT = Path(__file__).resolve().parents[1]
NAME = 'supplement-gpu3-default-smem-partial/measurements.json'
FILES = ('acceptance.json', 'checklist.json', 'isa-audit.json', 'coverage.csv', 'cross-batch.csv', 'fits.csv', 'pmc.csv', 'queue-residual.csv')


def rows(path):
    with path.open(newline='') as stream:
        for row in csv.DictReader(stream):
            if 'conditions' in row:
                row['conditions'] = json.loads(row['conditions'])
            yield row


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reduce(root):
    a, check, isa = (json.loads((root / f).read_text()) for f in FILES[:3])
    coverage = list(rows(root / 'coverage.csv'))
    pmc_rows = list(rows(root / 'pmc.csv'))
    assert a['status'] == 'capture_pass' and a['capture_errors'] == 0
    assert (a['physical_gpu'], a['pci']) == (3, '0000:77:00.0') and check['capture_pass'] and isa['status'] == 'pass'
    assert len(coverage) == a['conditions'] and sum(int(r['rows']) for r in coverage) == a['raw_rows']
    assert all(r['status'] == 'pass' for r in coverage) and len(pmc_rows) == a['pmc_cases']
    assert all(r['classification'] not in ('unavailable', 'missing_timed_kernel_rows') for r in pmc_rows)
    key = lambda cond: tuple(sorted(cond.items()))
    summary = {(r['dataset'], r['family'], key(r['conditions']), r['metric'], r['selection']): r for r in rows(root / 'cross-batch.csv')
               if r['method'] == 'clock' and r['selection'] in ('wave0', 'critical_total')}
    pmcs = {(r['dataset'], r['family'], key(r['conditions'])): r['classification'] for r in pmc_rows if r['method'] == 'clock'}
    fits = defaultdict(list)
    for r in rows(root / 'fits.csv'):
        if r['metric'] == 'paired issue' and r['selection'] == 'wave0':
            fits[r['dataset'], r['family'], key(r['conditions'])].append(r)

    def point(dataset, family, cond, metric, selection='wave0'):
        r = summary[dataset, family, key(cond), metric, selection]
        assert int(r['batches']) == 3
        return [float(r[k]) for k in ('batch_min', 'paired_median', 'batch_max')]

    def shape(dataset, family, p):
        return dict(completion=point(dataset, family, p, 'total_ticks'), issue=point(dataset, family, p, 'issue_ticks'))

    def issue_fit(dataset, p):
        cond = {k: v for k, v in p.items() if k != 'n'}
        values = fits[dataset, 'A', key(cond)]
        if len(values) != 3 or not all(r['accepted_positive_fit'] == 'True' for r in values):
            return None
        slopes = [float(r['slope']) for r in values]
        return median(slopes) if max(slopes) - min(slopes) <= 4 else None

    narrow = []
    for row in check['narrow_cache_checks']:
        kind, addr, state = (row[k] for k in ('kind', 'address', 'state'))
        mode = ('vgpr64', 'sgpr_vgpr', 'offen')[addr]
        opcode = ('buffer' if addr == 2 else 'global') + '_load_' + ('sbyte', 'ubyte', 'ushort', 'sshort')[kind]
        base = dict(kind=kind, address=addr, state=state, n=1, mode='batch')
        dataset = 'formal'
        if state == 'L2':
            evictions = [r['evict'] for r in row['l2_eviction_direct'] if r['classification'] == 'L2_hit_dominant']
            if not evictions:
                continue
            base['evict'] = min(evictions)
            dataset = 'l2_evict'
        assert row['same_scene_confirmed']
        classification = 'L2_hit_dominant' if state == 'L2' else 'L2_miss_dominant'
        assert pmcs[dataset, 'A', key(base)] == classification
        # Cold issue fit uses the same flush matrix. For L2 require each N
        # on the fit to have its own positive cache witness, not just N=1.
        fit = issue_fit(dataset, base) if state != 'L2' or all(
            pmcs.get((dataset, 'A', key(dict(base, n=n)))) == classification for n in (4, 8, 16)) else None
        narrow.append(dict(opcode=opcode, mode=mode, bytes=1 if kind < 2 else 2, cache=state, dataset=dataset,
                           conditions=base, steady_issue=fit, **shape(dataset, 'A', base)))

    smem = []
    cohorts = []
    for width in (1, 4, 16):
        op = 's_load_dword' + (f'x{width}' if width != 1 else '')
        p = dict(mode='batch', n=1, state='HBM', width=width)
        assert pmcs['formal', 'B', key(p)] == 'L2_miss_dominant'
        smem.append(dict(opcode=op, bytes=4*width, scene='device_backing', **shape('formal', 'B', p)))
        p = dict(p, state='L2')
        if pmcs['smem_refine', 'B', key(p)] == 'L2_hit_dominant':
            smem.append(dict(opcode=op, bytes=4*width, scene='device_l2', **shape('smem_refine', 'B', p)))
        p = dict(group=1, kernarg=1, n=1, sharing=0, state='L2', waves=1, width=width)
        smem.append(dict(opcode=op, bytes=4*width, scene='kernarg_first_touch', **shape('formal', 'B', p)))
        for waves in (4, 8, 16):
            p = dict(group=1, n=1, sharing=0, state='HBM', waves=waves, width=width)
            cohorts.append(dict(opcode=op, bytes=4*width, waves=waves,
                                completion=point('formal', 'B', p, 'total_ticks', 'critical_total')))

    # Non-pricing regression witnesses: same-wave, matching empty reference,
    # no spill and all 3 batches show residual. No fixed barrier tail is fit.
    waits = defaultdict(dict)
    for r in rows(root / 'queue-residual.csv'):
        p = r['conditions']
        if (r['dataset'] == 'formal' and r['selection'] == 'critical_total' and r['empty_matched'] == 'True'
                and r['spill_present'] == 'False' and not (p['vmem'] or p['wait'] or p['skew'] or p['only_last'])
                and p['lgkm'] == 1 and p['conflict']):
            waits[p['nl']][int(r['batch'])] = [float(r[k]) for k in ('no_barrier_over_empty', 'with_barrier_over_empty')]
    assert sorted(waits) == [8, 16] and all(set(v) == {1, 2, 3} for v in waits.values())
    assert all(v[1] > 4 for v in waits[8].values())
    return dict(schema='bw1000-gpu3-primitive-v1', independent_of_operator_timings=True, unit='clock64_timer_tick',
                acceptance=a, source_hashes={f:digest((root/f).read_bytes()) for f in FILES},
                narrow=narrow, smem=smem, smem_same_address_cohorts=cohorts, wait_validation=[dict(lds_reads=n, residual_ticks=v) for n,v in sorted(waits.items())])


def archive(root):
    dest = io.BytesIO()
    with gzip.GzipFile(fileobj=dest, mode='wb', filename='', mtime=0) as gz, tarfile.open(fileobj=gz, mode='w') as tar:
        for f in FILES:
            data = (root/f).read_bytes(); info = tarfile.TarInfo(f); info.size = len(data)
            tar.addfile(info,io.BytesIO(data))
    return dest.getvalue()


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('results',type=Path);p.add_argument('--check',action='store_true')
    p.add_argument('--evidence-archive',type=Path)
    args=p.parse_args()
    target=ROOT/'data/microbench/gfx936-zhiyuan-20261026'; mp=target/'manifest.json'
    data=reduce(args.results); evidence=archive(args.results); data['evidence_archive_sha256']=digest(evidence)
    payload=(json.dumps(data,indent=2,allow_nan=False)+'\n').encode();manifest=json.loads(mp.read_text())
    if args.check:
        assert (target/NAME).read_bytes()==payload and manifest['sources'][NAME]==digest(payload)
        if args.evidence_archive is not None:
            assert args.evidence_archive.read_bytes() == evidence
    else:
        (target/NAME).parent.mkdir(exist_ok=True); (target/NAME).write_bytes(payload)
        if args.evidence_archive is not None:
            args.evidence_archive.parent.mkdir(parents=True, exist_ok=True)
            args.evidence_archive.write_bytes(evidence)
        manifest['sources'][NAME]=digest(payload); mp.write_text(json.dumps(manifest,indent=2)+'\n')
    print(f"GPU3 digest={digest(payload)} narrow={len(data['narrow'])} smem={len(data['smem'])}")


if __name__=='__main__':main()
