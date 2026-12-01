"""Conditioned GPU3 measurements; compound experiments never become fees."""
import json

NAME = 'supplement-gpu3-default-smem-partial/measurements.json'


def load(root, hashes, device, error):
    if NAME not in hashes or device.get('wave_size') != 64:
        return {}, {}, {}
    data = json.loads((root / NAME).read_text())
    acceptance = data['acceptance']
    if (data.get('schema') != 'bw1000-gpu3-primitive-v1' or data.get('unit') != 'clock64_timer_tick'
            or data.get('independent_of_operator_timings') is not True or acceptance['status'] != 'capture_pass'
            or acceptance['capture_errors'] != 0 or (acceptance['physical_gpu'], acceptance['pci']) != (3, '0000:77:00.0')):
        raise error('Invalid GPU3 primitive calibration contract')
    return ({(r['opcode'], r['bytes'], r['mode'], r['cache']): r for r in data['narrow']},
            {(r['opcode'], r['bytes'], r['scene']): r for r in data['smem']},
            {(r['opcode'], r['bytes'], r['waves']): r for r in data['smem_same_address_cohorts']})


def narrow_price(cal, price_type, opcode, width, cache, policy, mode):
    if policy != 'default' or cache not in ('HBM', 'L2') or not mode:
        return None
    modes = mode if isinstance(mode, tuple) else (mode,)
    prices = getattr(cal, 'gpu3_narrow', {})
    rows = [prices.get((opcode, width, m, cache)) for m in modes]
    chosen = cache
    if not all(rows) and cache == 'L2':
        chosen = 'HBM'
        rows = [prices.get((opcode, width, m, 'HBM')) for m in modes]
    if not all(rows):
        return None
    issue = max(r['steady_issue'] if r['steady_issue'] is not None else r['issue'][1] for r in rows)
    done = max(r['completion'][1] for r in rows)
    evidence = 'measured'
    notes = ('GPU3 same-policy single-request completion; stable matched burst fit where available, '
             'otherwise measured first issue only. No dependency-chain or device bandwidth fee.')
    if len(modes) > 1:
        evidence = 'mechanism_derived'
        notes += ' Source address mode unresolved: envelope of all measured feasible modes.'
    if chosen != cache:
        evidence = 'mechanism_derived'
        notes += ' No verified exact L2 single request; backing completion retained.'
    datasets = '+'.join(sorted({r['dataset'] for r in rows}))
    source = f'{NAME}:{datasets}:{opcode}:{"/".join(modes)}:default:cache={chosen!r}'
    return price_type(max(done, issue), issue, 'VMEM', source, evidence, notes)


def smem_price(cal, price_type, inst):
    wanted = getattr(inst, 'smem_scene', '') or 'device_backing'
    prices = getattr(cal, 'gpu3_smem', {})
    key = (inst.opcode, inst.width)
    scene = wanted
    row = prices.get((*key, scene))
    if row is None and scene == 'device_l2':
        scene = 'device_backing'
        row = prices.get((*key, scene))
    if row is None:
        return None
    done, issue = row['completion'][1], row['issue'][1]
    note = {'device_backing': 'Flushed ordinary global SMEM scene for unproved scalar locality.',
            'device_l2': 'Conditioned L2 SMEM read with verified single-request TCC demand.',
            'kernarg_first_touch': 'First direct read of the ABI parameter area, single-wave cold scenario.'}[scene]
    cohort = getattr(inst, 'smem_same_address_waves', 0)
    anchor = (getattr(cal, 'gpu3_smem_cohorts', {}).get((*key, cohort))
              if wanted == scene == 'device_backing' else None)
    evidence = 'measured_single_request_scene'
    if anchor is not None:
        done = max(done, anchor['completion'][1])
        scene += f':same_address_waves={cohort}'
        note += ' Exact wave-count cold CTA scene, one same-address request per wave; keep the larger of the single and CTA endpoints.'
        evidence = 'measured_conditioned_cohort'
    if wanted == 'device_l2' and scene != wanted:
        evidence = 'mechanism_derived'
        note += ' No matching L2 single-request result for this width.'
    return price_type(max(done, issue), issue, 'SALU', f'{NAME}:smem:{inst.opcode}:{scene}',
                      evidence, note + ' No shared throughput fee.', counter='lgkm')
