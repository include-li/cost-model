"""Independently timed, complete-workgroup, same-address b128 read groups."""

import csv
from dataclasses import dataclass
import json
import math
from statistics import median


NAME = 'lds_uniform_b128_gpu3'
WAVES = (1, 4, 8)
COUNTS = (0, 1, 4)
SCENES = ('uniform', 'lane_dense')


@dataclass(frozen=True)
class UniformRead:
    raw_one_wave: float
    endpoint: float
    bank_work: float
    dense_matched: bool = False


def load(root, device, hashes, sha256, error):
    manifest_file, data = root/'manifest.json', root/'samples.csv'
    if not manifest_file.exists() or device.get('wave_size') != 64:
        return {}
    manifest = json.loads(manifest_file.read_text())
    if (manifest.get('schema') != 'gfx936-uniform-ds-read-b128-v1' or manifest.get('device_pci') != '0000:77:00.0'
            or manifest.get('physical_gpu') != 3 or manifest.get('gfx_arch') != 'gfx936'
            or manifest.get('instruction') != 'ds_read_b128' or manifest.get('wave_size') != 64
            or manifest.get('operator_timing_inputs') != [] or manifest.get('waited') is not True
            or manifest.get('verified_codegen') is not True or manifest.get('verified_payload') is not True
            or manifest.get('paired_samples_per_condition') != 25):
        raise error('Invalid same-address LDS b128 measurement contract')
    windows = {f'lds_{kind}_{n}': {'count':n,'byte_offsets':[stride*i for i in range(n)]}
               for kind,stride in (('uniform',16),('dense',1024)) for n in COUNTS}
    if manifest.get('machine_windows') != windows:
        raise error('The LDS b128 probe does not have the required native issue windows')
    data_hash=sha256(data)
    if manifest.get('samples_sha256') != data_hash:
        raise error('Same-address LDS sample integrity mismatch')
    groups={(w,scene,n):{} for w in WAVES for scene in SCENES for n in COUNTS}
    with data.open(newline='') as stream:
        for row in csv.DictReader(stream):
            w,n,i,elapsed=(int(row[field]) for field in ('waves','requests','repeat','slowest_wave_ticks'))
            key=w,row['scene'],n
            if key not in groups or i in groups[key] or not 0<elapsed<10000:
                raise error('Invalid same-address LDS b128 sample')
            groups[key][i]=elapsed
    if any(set(v)!=set(range(25)) for v in groups.values()):
        raise error('Missing paired LDS controls')
    ends={}
    for w in WAVES:
        for scene in SCENES:
            baseline=groups[w,scene,0]
            for n in (1,4):
                vals=[t-baseline[i] for i,t in groups[w,scene,n].items()]
                ends[w,scene,n]=median(vals)
    one=ends[1,'uniform',1]
    profiles={}
    if one>0:
        for w in WAVES:
            end=ends[w,'uniform',1]
            slope=(ends[w,'uniform',4]-end)/3
            if end>=one and 0<slope<=end:
                dense_matched = all(ends[w, 'uniform', n] == ends[w, 'lane_dense', n] for n in COUNTS[1:])
                profiles[w]=UniformRead(one,end,slope,dense_matched)
    hashes[NAME+'/manifest.json']=sha256(manifest_file)
    hashes[NAME+'/samples.csv']=data_hash
    return profiles


def apply_uniform_price(cal, plan, waves):
    """The caller proved one aligned b128 at the same address in all lanes.

    Measured slowest-wave endpoints and between-packet drain are separate
    from the old LGKM enqueue interval. Retain a single-wave RAW floor when
    the calendar carries an earlier individual wave completion.
    """
    prof=getattr(cal,'lds_uniform_b128',{}).get(waves)
    if prof is None or not _apply_price(plan, prof.raw_one_wave, prof.endpoint, prof.bank_work):
        return False
    plan.geometry.append({'uniform_b128_source':NAME, 'waves':waves,
                          'raw_floor_ticks':prof.raw_one_wave, 'group_endpoint_ticks':prof.endpoint,
                          'bank_work_ticks':prof.bank_work})
    return True


def apply_conflict_free_b128_price(cal, plan, waves, requests):
    """Price a complete conflict-free read within the measured short-window domain."""
    profiles = getattr(cal, 'lds_uniform_b128', {})
    solo = profiles.get(1)
    if requests not in range(1, COUNTS[-1] + 1) or not (solo and solo.dense_matched):
        return False
    group = profiles.get(waves)
    if group is None:
        anchors = sorted(w for w, sample in profiles.items() if sample.dense_matched)
        pair = next(((lo, hi) for lo, hi in zip(anchors, anchors[1:]) if lo < waves < hi), None)
        if pair is None:
            return False
        lo, hi = pair
        a, b = profiles[lo], profiles[hi]
        weight = (waves - lo) / (hi - lo)
        first = a.endpoint + weight * (b.endpoint - a.endpoint)
        interval = a.bank_work + weight * (b.bank_work - a.bank_work)
        anchors = pair
    else:
        if not group.dense_matched:
            return False
        first, interval = group.endpoint, group.bank_work
        anchors = (waves,)
    preceding = requests - 1
    raw = solo.raw_one_wave + preceding * solo.bank_work
    endpoint = first + preceding * interval
    bank_work = requests * interval
    if not _apply_price(plan, raw, endpoint, bank_work):
        return False
    plan.geometry.append({'conflict_free_b128_source': NAME, 'waves': waves, 'requests_per_wave': requests,
                          'wave_anchors': anchors, 'raw_floor_ticks': raw,
                          'group_endpoint_ticks': endpoint, 'bank_work_ticks': bank_work})
    return True


def apply_conflicted_b128_price(cal, plan, degree, waves, requests):
    """Use the native short burst with the same fully occupied bank degree."""
    lookup = getattr(cal, 'source_lds_short_read', None)
    if requests not in (1, 2, 3, 4) or lookup is None:
        return False
    profile = lookup('ds_read_b128', degree)
    if profile is None:
        return False
    solo, group = profile.short_read(1), profile.short_read(waves)
    if solo is None or group is None:
        return False

    def endpoint(values):
        one, two, four = values
        return (one, two, (two + four) / 2., four)[requests - 1]

    completion = endpoint(group)
    interval = ((completion - group[0]) / (requests - 1) if requests > 1
                else group[1] - group[0])
    tail = max(0., group[0] - interval)
    raw = endpoint(solo)
    if not _apply_price(plan, raw, completion, completion - tail):
        return False
    plan.geometry.append({'conflicted_b128_short_read': {'bank_degree': degree, 'waves': waves,
                           'requests_per_wave': requests, 'raw_floor_ticks': raw,
                           'group_endpoint_ticks': completion, 'bank_work_ticks': completion - tail,
                           'source': 'Independent native LDS complete probe 885788'}})
    return True


def _apply_price(plan, raw, endpoint, bank_work):
    if (plan.unknown or set(plan.demand) != {'LDS_MEMORY', 'LGKM'}
            or not all(math.isfinite(x) for x in (raw, endpoint, bank_work))
            or not 0 < bank_work <= endpoint or not 0 < raw <= endpoint):
        return False
    plan.demand['LDS_MEMORY'] = bank_work
    if 'LDS_MEMORY' in plan.issue_demand:
        plan.issue_demand['LDS_MEMORY'] = bank_work
    plan.lds_completion_tail = endpoint - bank_work
    plan.latency = raw
    return True
