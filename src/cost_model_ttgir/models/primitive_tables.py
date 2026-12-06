"""Shared primitive table contracts for native and TTGIR pricing.

Canonical files use timer ticks. Legacy *_cycles aliases exist only inside
the model; they never assert equivalence with core execution cycles.
"""
import csv
from dataclasses import dataclass
import hashlib
import json
import math
import re
from statistics import median


def scalar_issue_quantum(cal):
    # Wave64 vector service takes four SIMD16 quarters. Use the measured
    # vector quantum to keep the scalar dispatch bound in timer ticks.
    quarters = cal.device['wave_size'] // 16
    if quarters <= 0:
        raise ValueError('Invalid target scalar/vector issue contract')
    return cal.generic_valu.interval / quarters


def scalar_price(cal,price_type,wait=False):
    quantum=scalar_issue_quantum(cal)
    return price_type(0. if wait else quantum,quantum,'CONTROL' if wait else 'SALU',
        cal.generic_valu.source+' / gfx936 Wave64 SIMD16 scalar-issue ratio',
        'hardware_ratio_from_measured_issue',
        'Scalar/control issue uses the target issue-width ratio; wait completion comes from counter dependencies, not an added empirical latency.')


def smem_price(cal, price_type, inst):
    from .bw1000_supplement import smem_completion_price
    from .bw1000_gpu3 import smem_price as gpu3_price
    flags = re.search(r"\b(?:glc|slc|dlc|nv)\b", inst.operands.split(";")[0])
    price = None if flags else gpu3_price(cal, price_type, inst)
    if price is None:
        price = smem_completion_price(cal, price_type, inst)
    if price is not None:
        return price
    admission = scalar_price(cal, price_type)
    return price_type(admission.interval, admission.interval, admission.resource, admission.source,
                      'mechanism_derived', 'Scalar admission only; no matching independent SMEM completion price.', counter='lgkm')


VMEM_ATOMIC_ASSET = 'vmem_atomic_wave64_gpu7.json'
VMEM_SADDR_ATOMIC_ASSET = 'vmem_atomic_wave64_saddr_gpu7.json'


def load_vmem_atomics(path, device, hashes, error):
    if not path.is_file() or device.get('wave_size') != 64:
        return {}
    payload = path.read_bytes()
    data = json.loads(payload)
    if (data['schema'] != 'bw1000-wave64-hot-i32-atomics.v1' or data['target'] != 'gfx936'
            or data['wave_size'] != 64 or data['unit'] != 's_memtime_timer_tick'):
        raise error('Unsupported VMEM atomic measurement contract')
    rows = {}
    for row in data['rows']:
        key = row['opcode'], row['returning']
        words = row['unique_words']
        pair = row['completion_ticks'], row['service_ticks']
        group = rows.setdefault(key, {})
        if words in group or any(not math.isfinite(ticks) or ticks <= 0 for ticks in pair):
            raise error('Invalid VMEM atomic measurement')
        group[words] = pair
    expected_words = {1, 2, 4, 8, 16, 32, 64}
    if not rows or any(set(group) != expected_words for group in rows.values()):
        raise error('Incomplete VMEM atomic address sweep')
    hashes[path.name] = hashlib.sha256(payload).hexdigest()
    return rows


def atomic_price(cal,price_type,opcode,operands,unique_addresses=None,address_mode=None):
    if not opcode.startswith('ds_'):
        returned = bool(re.search(r'\bglc\b', operands))
        modes = getattr(cal, 'vmem_atomics', {})
        prices = []
        for mode, measurements in modes.items():
            if address_mode is not None and mode != address_mode:
                continue
            rows = measurements.get((opcode, returned))
            if rows:
                prices.extend(rows.values() if unique_addresses is None else
                              (rows[unique_addresses],) if unique_addresses in rows else ())
        if not prices:
            return None
        completion, service = map(max, zip(*prices))
        evidence = 'measured_warm_wave_envelope' if unique_addresses is None else 'measured_warm_wave'
        source = (VMEM_SADDR_ATOMIC_ASSET if address_mode == 'sgpr_vgpr' else
                  VMEM_ATOMIC_ASSET if address_mode else
                  VMEM_ATOMIC_ASSET + ';' + VMEM_SADDR_ATOMIC_ASSET)
        return price_type(completion, service, 'VMEM', source + ':' + opcode, evidence,
                          'Single Wave64, warm contiguous dwords with uniform multiplicity. '
                          'Net one-request drain and slope of drained 4/8/16-request batches.')
    if opcode not in ('ds_add_u32', 'ds_add_rtn_u32'):
        return None
    space='LDS'
    returned=opcode == 'ds_add_rtn_u32'
    semantics='return' if returned else 'no_return'
    rows=[row for row in cal.atomics if row['space']==space and row['semantics']==semantics]
    if unique_addresses is not None:
        exact=[row for row in rows if row['unique_addresses']==unique_addresses]
        # Missing contention conditions retain the measured feasible envelope;
        # nearest-neighbour routing is not an observed distribution.
        if exact:rows=exact
    if not rows:return None
    latency=max(row['sequence_cycles_per_instruction'] for row in rows)
    issue_rows=[row for row in cal.atomics if row['space']==space and row['semantics']=='no_return'
                and row['unique_addresses'] in {item['unique_addresses'] for item in rows}]
    issue=max((row['sequence_cycles_per_instruction'] for row in issue_rows),default=latency)
    source=';'.join(sorted({row['source'] for row in rows}))
    return price_type(latency if returned else issue,issue,'LDS_ATOMIC_SHARED',
        source+':'+space+':'+semantics,'measured_contention_envelope' if len(rows)>1 else 'measured_sequence_scene',
        'Measured feasible unique-address conditions; no uniform-address prior or fitted routing probability.')


@dataclass(frozen=True)
class PrimitiveMeasurements:
    """Read-only source rows shared by the two pricing policies of one scorer.

    The guarded loader checks content hashes. A new scorer reads new snapshots,
    while each pricing policy owns its own lookup caches and provenance map.
    """
    root: object
    wave_size: int | None
    tables: dict
    hashes: dict
    contract: dict
    supplement: tuple
    gpu3: tuple

    @classmethod
    def for_root(cls, root, device, error, existing=None):
        from . import bw1000_gpu3, bw1000_supplement

        wave_size = device.get('wave_size')
        if existing is not None and existing.root == root:
            if existing.wave_size == wave_size:
                return existing
            tables, hashes, contract = existing.tables, existing.hashes, existing.contract
        else:
            tables, hashes, contract = load_tables(root, _PRIMITIVE_TABLES, error)
        return cls(root, wave_size, tables, hashes, contract,
                   bw1000_supplement.load(root, hashes, device, error),
                   bw1000_gpu3.load(root, hashes, device, error))


_PRIMITIVE_TABLES = (
    'lane_local/lane_summary.csv',
    'wave_cross_lane/wave_summary.csv',
    'mma/stats.csv',
    'global_cache_lds/current/lds_core_performance.csv',
    'global_cache_lds/current/lds_extended_performance.csv',
    'global_cache_lds/current/lds_phase_model.csv',
    'global_cache_lds/current/lds_throughput.csv',
    'global_cache_lds/current/cache_capacity_curve.csv',
    'global_cache_lds/current/global_dependent_latency.csv',
    'global_cache_lds/current/global_bandwidth.csv',
    'buffer_global/issue_summary.csv',
    'buffer_global/issue_batches.csv',
    'buffer_global/load_latency.csv',
    'buffer_global/topology_summary.csv',
    'buffer_global/active_lane_summary.csv',
    'buffer_global/alignment_summary.csv',
    'buffer_global/multiwave_summary.csv',
    'barrier_waitcnt/current/barrier_base.csv',
)


def load_tables(root, names, error):
    manifest_path = root/'manifest.json'
    has_manifest = manifest_path.is_file()
    contract = json.loads(manifest_path.read_text()) if has_manifest else {}
    tables, hashes = {}, {}
    if has_manifest and (not isinstance(contract, dict) or contract.get('schema') != 'zhiyuan-primitive-tables-v1' or
                     contract.get('unit') != 'clock64_timer_tick'):
        raise error('Unsupported primitive table contract')

    def verify(name, expected=None):
        path = root/name
        if not path.resolve().is_relative_to(root.resolve()):
            raise error('Primitive source escapes calibration root')
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected is not None and actual != expected:
            raise error('Primitive source hash mismatch: '+name)
        hashes[name] = actual

    if contract:
        verify('manifest.json')
        for name, expected in contract['sources'].items():
            verify(name, expected)
        for table in contract['tables'].values():
            for batch in table['batches']:
                verify(batch['path'], batch['sha256'])
    for name in names:
        path = root/name
        if not path.exists():
            if contract:
                raise error('Missing canonical primitive table: '+name)
            continue
        spec = contract.get('tables', {}).get(name)
        if contract and spec is None:
            raise error('Missing primitive schema: '+name)
        verify(name, spec['sha256'] if spec else None)
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        if spec:
            if len(rows) != spec['rows']:
                raise error('Primitive row count mismatch: '+name)
            for row in rows:
                for old, canonical in spec['duration_column_mapping'].items():
                    if canonical not in row:
                        raise error('Missing canonical duration column: '+canonical)
                    if old != canonical:
                        if old in row and row[old] != row[canonical]:
                            raise error('Ambiguous duration units: '+name)
                        row[old] = row[canonical]
        tables[name] = rows
    return tables, hashes, contract


def read_enqueue_topology(calibration, path, error):
    """Keep supplemental enqueue observations outside canonical tables."""
    if not path.is_file() or calibration.device['wave_size'] != 64:
        return ()
    raw = path.read_bytes()
    proof = json.loads(raw)
    if (proof.get('schema') != 'gfx936-vmem-enqueue-topology.v1'
            or proof.get('target') != 'gfx936' or proof.get('wave_size') != 64
            or proof.get('unit') != 'clock64_timer_tick'
            or proof.get('independent_of_operator_timings') is not True):
        raise error('Invalid native VMEM enqueue geometry proof')
    rows = []
    for measurement in proof['measurements']:
        issue, total = measurement['issue_ticks'], measurement['total_ticks']
        if (not issue or len(issue) != len(total)
                or any(type(a) is not int or type(b) is not int or not 0 < a <= b
                       for a, b in zip(issue, total, strict=True))):
            raise error('Invalid native VMEM enqueue samples')
        # The paired reference uses the same batch size and timer sequence.
        # Drained intervals belong to the evidence, not the enqueue factor.
        rows.append(dict(measurement['geometry'], issue_median=median(issue), source=path.name))
    calibration.hashes[path.name] = hashlib.sha256(raw).hexdigest()
    return tuple(rows)


def cache_plateaus(calibration):
    """Locate the two cache transitions without a fitted departure tolerance.

    The three ordered states are L1, L2 and backing memory. Exhaustively fit
    their constant log-latency levels to the independent capacity curve. The
    state count comes from the hierarchy; there is no percentage threshold,
    minimum plateau length or operator-level calibration parameter.
    """
    settings=getattr(calibration,'measurement_contract',{}).get('cache_contract',{})
    stride=int(settings.get('stride_bytes',64))
    rows=calibration.rows('global_cache_lds/current/cache_capacity_curve.csv',stride_bytes=stride)
    points=sorted((int(row['working_set_bytes']),calibration.number(row,'adjusted_median_cycles'))
                  for row in rows if calibration.number(row,'adjusted_median_cycles',0)>0)
    values=[math.log(value) for _,value in points]
    prefix=[0.];squares=[0.]
    for value in values:prefix.append(prefix[-1]+value);squares.append(squares[-1]+value*value)
    def segment(lo,hi):
        count=hi-lo;mean=(prefix[hi]-prefix[lo])/count
        return max(0.,squares[hi]-squares[lo]-count*mean*mean),mean
    best=None
    for first in range(1,len(points)-1):
        for second in range(first+1,len(points)):
            groups=[segment(a,b) for a,b in ((0,first),(first,second),(second,len(points)))]
            if not groups[0][1]<groups[1][1]<groups[2][1]:continue
            candidate=(sum(group[0] for group in groups),first,second)
            if best is None or candidate<best:best=candidate
    plateaus=[]
    if best is not None:
        _,first,second=best
        for level,lo,hi in [('L1',0,first),('L2',first,second)]:
            plateaus.append(dict(level=level,platform_end_bytes=points[hi-1][0],
                first_outside_bytes=points[hi][0],baseline_ticks=math.exp(segment(lo,hi)[1]),
                first_outside_ticks=points[hi][1]))
    return dict(points=points,boundaries=[row['first_outside_bytes'] for row in plateaus],
        platform_ends=[row['platform_end_bytes'] for row in plateaus],plateaus=plateaus,
        source='global_cache_lds/current/cache_capacity_curve.csv',stride_bytes=stride,
        method='ordered three-state log-latency least squares; no departure threshold',
        scope='effective dependent-path classes, not physical capacities or hit probabilities')


def capacity_scene(knees, footprint):
    ends = knees.get('platform_ends', [])
    if len(ends) >= 2:
        return 'HBM' if footprint > ends[1] else 'L2'
    # Compatibility for explicit legacy/fake calibration objects with only knees.
    boundaries = knees.get('boundaries', [])
    return 'HBM' if len(boundaries)<2 or footprint>=max(boundaries) else 'L2'


def topology(cal, width, store=False, active_lanes=64, lines=None, cache='L2',
             pattern=None, phase32_lines=None, path=None):
    table = 'buffer_global/topology_summary.csv'
    conditions = dict(op='store' if store else 'load', width_bytes=width, state=cache)
    if path is not None:
        conditions['path'] = path
    rows = cal.rows(table, **conditions)
    if not rows:
        return {'factor': 1., 'evidence': 'scenario_assumed', 'source': table,
                'reason': 'No topology curve at requested path/width/cache', 'path': path}
    if pattern:
        narrowed = [r for r in rows if r['pattern'] == pattern]
        if narrowed:
            rows = narrowed
    desired = lines if lines is not None else max(1, math.ceil(width*active_lanes/64))
    def distance(row):
        value = abs(float(row['active_lanes'])-active_lanes)/64 + abs(float(row['lines_touched'])-desired)/max(desired, 1)
        if phase32_lines is not None:
            value += abs(float(row['phase32_lines_touched'])-phase32_lines)/max(phase32_lines, 1)
        return value
    row = min(rows, key=distance)
    # lane_stride is a BYTE stride. Match baseline to the selected path even
    # when a historical caller has not specified one; never pool path prices.
    refs = cal.rows(table, **{**conditions, 'path': row['path']}, pattern='contiguous',
                    active_lanes=64, lane_stride=width, base_mod_64=0)
    prices = [cal.number(r, 'issue_median') for r in refs]
    prices = [v for v in prices if v is not None and v > 0]
    base = median(prices) if prices else None
    issue = cal.number(row, 'issue_median')
    return {'factor': max(issue/base, 0.) if base and issue is not None else 1.,
            'source': table, 'path': row['path'],
            'row': {k: row[k] for k in ('path', 'pattern', 'width_bytes', 'active_lanes', 'lines_touched', 'lane_stride', 'base_mod_64', 'issue_median', 'instructions')},
            'evidence': 'measured_nearest_geometry' if base else 'scenario_assumed',
            'baseline_issue_ticks': base, 'baseline_byte_stride': width,
            'baseline_missing': base is None, 'path_inferred_from_nearest_row': path is None,
            'requested_lines': desired, 'requested_phase32_lines': phase32_lines,
            'phase32_lines_touched': float(row['phase32_lines_touched']),
            'completion_median': cal.number(row, 'total_median'),
            'drain_median': cal.number(row, 'drain_median')}
