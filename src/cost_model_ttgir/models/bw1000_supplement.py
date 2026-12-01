"""Conditioned prices from the accepted three-batch GPU0 supplement."""
import json
import re
from statistics import median

NAME = 'supplement-16wave-smem-narrow/measurements.json'


def load(root, hashes, device, error):
    # load_tables first verifies all manifest-declared sources. Legacy roots
    # must not opt in implicitly just because a loose file is present.
    if NAME not in hashes or device.get('wave_size') != 64:
        return {}, {}, None
    data = json.loads((root / NAME).read_text())
    if (data.get('schema') != 'bw1000-16wave-smem-narrow-v1'
            or data.get('unit') != 'clock64_timer_tick'
            or data.get('independent_of_operator_timings') is not True
            or data['acceptance']['status'] != 'pass'):
        raise error('Invalid BW1000 supplement calibration contract')
    narrow = {(r['opcode'], r['width_bytes'], r['address_mode'], r['policy'], r['cache']): r for r in data['narrow']}
    smem = {(r['opcode'], r['width_bytes']): r for r in data['smem'] if r['scene'] == 'flushed_32MiB'}
    barrier = data['barrier']
    mhz = data['acceptance']['calibrations_mhz']
    ticks = median(ns * mhz[str(batch)] / 1000 for batch, ns in enumerate(barrier['isolated_event_ns'], 1))
    return narrow, smem, (barrier['waves'], ticks)


def vmem_address_mode(opcode, operands):
    """Recognize the physical addressing modes witnessed by the supplement."""
    # Full native GLOBAL operands include either `off` or an SGPR pair in
    # the SADDR slot. TTGIR hints without that slot cannot prove the mode.
    if opcode.startswith('global_load_'):
        parts = operands.split(',', 2)
        slot = parts[2].split(maxsplit=1)[0] if len(parts) == 3 and parts[2].strip() else ''
        if slot == 'off':
            return 'vgpr64'
        if re.fullmatch(r's\[\d+:\d+\]', slot):
            return 'sgpr_vgpr'
    elif opcode.startswith('buffer_'):
        idxen = bool(re.search(r'\bidxen\b', operands))
        offen = bool(re.search(r'\boffen\b', operands))
        if idxen or offen:
            return 'idxen_offen' if idxen and offen else 'idxen' if idxen else 'offen'
    return None


def legacy_address_mode(mode):
    # The old tables used 'offen' for Global and unknown source addressing.
    return mode if mode in ('offen', 'idxen', 'idxen_offen') else 'offen'


def narrow_price(cal, price_type, opcode, width, cache, policy, mode):
    rows = getattr(cal, 'bw1000_narrow', {})
    row = rows.get((opcode, width, mode, policy, cache))
    if row is None:
        return None
    use_fit = row['stable_issue_fit']
    issue = median(row['issue_fit_ticks'] if use_fit else row['issue_ticks'])
    latency = median(row['total_ticks'])
    notes = ('Single-request wave0 target−control completion; measured issue fit at N=4,8,16.' if use_fit else
             'Single-request wave0 target−control completion and issue; batch issue fit failed the stability gate.')
    return price_type(max(latency, issue), issue, 'VMEM', f'{NAME}:narrow:{opcode}:{mode}:{policy}:{cache}',
                      'measured' if use_fit else 'measured_single_request_scene', notes)


def smem_completion_price(cal, price_type, inst):
    if re.search(r'\b(?:glc|slc|dlc|nv)\b', inst.operands):
        return None
    row = getattr(cal, 'bw1000_smem', {}).get((inst.opcode, inst.width))
    if row is None:
        return None
    issue = median(row['issue_ticks'])
    latency = median(row['total_ticks'])
    return price_type(max(latency, issue), issue, 'SALU', f'{NAME}:smem:{inst.opcode}:flushed_32MiB',
                      'measured_backing_scene', 'Single-request wave0 target−control; cold backing scenario for '
                      'unproved scalar locality. Per-wave issue only; no shared SMEM bandwidth inferred.', counter='lgkm')


def barrier_price(cal, price_type, waves):
    row = getattr(cal, 'bw1000_barrier', None)
    if row is None or row[0] != waves:
        return None
    return price_type(row[1], 0., 'SYNC', NAME + ':barrier:waves=16:isolated_event', 'measured_isolated_scene',
                      'Empty-queue single-barrier event slope converted with the same batch timer calibration; '
                      'no extra issue or memory drain cost.')
