"""Offline, lossless import of the completed 2026-10-26 primitive campaign.

Never reads operator timing labels. Existing destinations are immutable.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
from statistics import median


KEYS = {
    'lane_summary.csv': 'category instruction operation selector streams waves',
    'wave_summary.csv': 'category instruction pattern streams waves',
    'stats.csv': 'config',
    'lds_core_performance.csv': 'instruction width_bytes bank_conflict',
    'lds_extended_performance.csv': 'instruction width_bytes bank_conflict',
    'lds_phase_model.csv': 'instruction width_bytes',
    'lds_throughput.csv': 'instruction op width_bytes bank_conflict blocks threads',
    'cache_capacity_curve.csv': 'stride_bytes working_set_bytes',
    'global_dependent_latency.csv': 'instruction width_bytes state policy',
    'global_bandwidth.csv': 'op level instruction',
    'issue_summary.csv': 'path op instruction width_bytes fit_n',
    'issue_batches.csv': 'path op instruction width_bytes n',
    'load_latency.csv': 'path instruction width_bytes state policy address_mode method',
    'barrier_base.csv': 'waves inner_reps',
    'multiwave_summary.csv': 'path op width_bytes waves',
}
for name in ('topology_summary.csv', 'alignment_summary.csv', 'active_lane_summary.csv'):
    KEYS[name] = 'path op width_bytes state pattern lane_stride group_size group_gap active_lanes base_mod_64'
PROVENANCE = {'batch', 'tick_mhz_calibrated', 'calibration_source', 'source_table', 'source_table_sha256'}


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def aggregate(values):
    if len(set(values)) == 1:
        return values[0]
    if all(v.startswith('{') for v in values):
        maps = [json.loads(v) for v in values]
        if any(m.keys() != maps[0].keys() for m in maps):
            raise ValueError('Batch dictionary keys differ')
        return json.dumps({k: median(m[k] for m in maps) for k in maps[0]}, sort_keys=True)
    numbers = [float(v) for v in values]
    if not all(math.isfinite(v) for v in numbers):
        raise ValueError('Mixed missing/nonfinite and finite measurements')
    return repr(median(numbers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('legacy_root', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=False)
    catalog_path = args.campaign/'results/canonical/catalog.json'
    catalog = json.loads(catalog_path.read_text())
    manifest = {
        'schema': 'zhiyuan-primitive-tables-v1', 'campaign': '20261026',
        'unit': 'clock64_timer_tick', 'gpu_execution_cycle_equivalence_proven': False,
        'aggregation': 'median_of_independent_batch_estimates; never pooled raw samples',
        'independent_native_calibration': 'retained; different measurement protocol',
        'cache_contract': {'stride_bytes': 64, 'plateau_relative_tolerance': 0.10,
                           'method': 'first departure from successive latency plateaus; effective single-lane default Global path, not physical capacity'},
        'tables': {}, 'sources': {},
    }
    def copy_source(source, relative):
        target = args.destination/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        manifest['sources'][relative] = digest(target)
    copy_source(catalog_path, 'provenance/catalog.json')
    for old in sorted(args.legacy_root.rglob('*.csv')):
        relative = old.relative_to(args.legacy_root).as_posix()
        entries = sorted((c for c in catalog if c['table'] == old.name), key=lambda c: c['batch'])
        if not entries:
            raise ValueError('Missing campaign table: '+relative)
        keys = KEYS[old.name].split()
        batches = []
        sources = []
        for entry in entries:
            source = args.campaign/entry['path']
            dest = 'batches/'+str(entry['batch'])+'/'+relative
            copy_source(source, dest)
            rows = read_csv(source)
            index = {tuple(row[k] for k in keys): row for row in rows}
            if len(index) != len(rows):
                raise ValueError('Duplicate configuration: '+dest)
            batches.append(index)
            sources.append({'path': dest, 'batch': entry['batch'], 'sha256': digest(source),
                            'tick_mhz_calibrated': entry['tick_mhz_calibrated']})
        if any(b.keys() != batches[0].keys() for b in batches):
            raise ValueError('Batch configuration coverage differs: '+relative)
        legacy_keys = {tuple(row[k] for k in keys) for row in read_csv(old)}
        if legacy_keys != batches[0].keys():
            raise ValueError('Legacy configuration coverage differs: '+relative)
        output = []
        for key, row in batches[0].items():
            columns = [c for c in row if c not in PROVENANCE]
            if any(set(b[key])-PROVENANCE != set(columns) for b in batches):
                raise ValueError('Batch schemas differ: '+relative)
            merged = {c: aggregate([b[key][c] for b in batches]) for c in columns}
            merged['estimate_batches'] = ','.join(str(e['batch']) for e in entries)
            output.append(merged)
        target = args.destination/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(output[0]))
            writer.writeheader(); writer.writerows(output)
        manifest['tables'][relative] = {
            'sha256': digest(target), 'legacy_sha256': digest(old), 'rows': len(output),
            'keys': keys, 'batches': sources,
            'duration_column_mapping': entries[0]['duration_column_mapping'],
            'units_note': entries[0]['units_note'],
        }
    for source, dest in (
        ('results/comparison/legacy320-original-method.csv', 'provenance/legacy320-original-method.csv'),
        ('results/quality/bandwidth-launch-audit.json', 'provenance/bandwidth-launch-audit.json'),
        ('reports/新旧结果详细对比.md', 'provenance/campaign-comparison.md'),
    ):
        copy_source(args.campaign/source, dest)
    (args.destination/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'tables': len(manifest['tables']), 'sources': len(manifest['sources']),
                      'destination': str(args.destination)}))


if __name__ == '__main__':
    main()
