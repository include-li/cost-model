"""A bounded first-fill scene for the measured gfx936 four-packet load burst.

The witness is two pairs of dwordx4 requests, two lanes per 64 B line in
one Wave64. Neither a generic cache hit-rate nor a miss-merging guarantee
is inferred. Preserve wider packet service and the original SSA RAW tail.
"""
import csv
from collections import defaultdict
import json
import math
import re


PHASES = (0, 16, 32, 48)
FILES = {'probe.cpp', 'samples.csv', 'emitted.s'}
BASE_OFFSETS = {0: (-4096, -2032, 0, 2064), 1: (-4096, -4080, -2048, -2032)}


def _emitted_cases(assembly):
    load = re.compile(r'^\s*global_load_dwordx4\s+[^\n]*\boff\s+offset:(-?[0-9]+)(\s+glc)?\s*$')
    out = set()
    pending = []
    for line in assembly.splitlines():
        m = load.fullmatch(line)
        if m is not None:
            pending.append((int(m[1]), bool(m[2])))
        elif pending:
            if (len(pending) == 4 and len({glc for _, glc in pending}) == 1 and
                    line.strip() == 's_waitcnt vmcnt(0)'):
                out.add((tuple(offset for offset, _ in pending), pending[0][1]))
            pending.clear()
    return out


def load_burst(root, device, hashes, digest, error):
    manifest = root / 'manifest.json'
    if not manifest.is_file() or str(device.get('gcnArchName', 'gfx936')).split(':', 1)[0] != 'gfx936':
        return False
    try:
        m = json.loads(manifest.read_text())
        if (m.get('schema') != 'gfx936-global-read-line-burst-v1' or m.get('gfx_arch') != 'gfx936' or
                m.get('op') != 'global_load_dwordx4' or m.get('wave_size') != 64 or
                m.get('waves_per_cta') != 1 or m.get('requests_per_wave') != 4 or
                m.get('line_bytes') != 64 or m.get('phases_bytes') != list(PHASES) or m.get('repeats') != 7 or
                m.get('operator_timing_inputs') != [] or m.get('ctas') != 8192 or
                m.get('cta_stride_bytes') != 8192 or m.get('scrub_bytes') != (32 << 20) or
                set(m.get('files_sha256', ())) != FILES):
            raise error('Unsupported gfx936 line-burst probe')
        for name, expected in m['files_sha256'].items():
            value = digest(root / name)
            if value != expected:
                raise error('Line-burst probe input identity changed: ' + name)
            hashes['vmem_line_burst/' + name] = value
        hashes['vmem_line_burst/manifest'] = digest(manifest)
        actual = _emitted_cases((root / 'emitted.s').read_text())
        if not {(o, g) for o in BASE_OFFSETS.values() for g in (False, True)} <= actual:
            raise error('Line-burst probe ISA does not prove all default/GLC four-load cases')
        rows = {}
        with (root / 'samples.csv').open(newline='') as stream:
            for row in csv.DictReader(stream):
                try:
                    key = tuple(int(row[k]) for k in ('phase_bytes', 'glc', 'paired', 'repeat'))
                    time = float(row['elapsed_us'])
                except (ValueError, TypeError) as exc:
                    raise error('Malformed line-burst sample') from exc
                if key in rows or row['correct'] != '1' or not math.isfinite(time) or time <= 0:
                    raise error('Unverified line-burst sample')
                rows[key] = time
        if set(rows) != {(p, g, c, r) for p in PHASES for g in (0, 1) for c in (0, 1) for r in range(7)}:
            raise error('Missing line-burst samples')
        return all(max(rows[p, g, 1, r] for r in range(7)) < min(rows[p, g, 0, r] for r in range(7))
                   for p in PHASES for g in (0, 1))
    except (OSError, TypeError, KeyError, json.JSONDecodeError) as e:
        raise error('Malformed line-burst calibration') from e


def paired_line_fill(packets, alignment):
    """Per-affine-class maximum first-fill bytes over allowed alignment phases.

    Use a worst phase independently for unrelated symbolic rows. Logical
    equality of masks is required for each pair; feasible-active lanes are
    never taken as proof of equality. All four packets remain in the plan.
    """
    if len(packets) != 4 or alignment % 16 or any(w != 16 or len(a) != 64 for w, a in packets):
        return None
    linesets = []
    groups = defaultdict(set)
    for (_, before), (_, after) in ((packets[0], packets[1]), (packets[2], packets[3])):
        sectors = defaultdict(set)
        for (w, terms, off, mask), (w2, other, end, second) in zip(before, after):
            if (w != 0 or w2 != 0 or terms != other or off + 16 != end or mask is None or mask != second or
                    off % 64 not in (0, 32) or any(v % 64 for _, v in terms)):
                return None
            key = (terms, off // 64)
            sectors[key].add(off % 64)
            groups[terms].add(off)
            groups[terms].add(end)
        if len(sectors) != 32 or any(pair != {0, 32} for pair in sectors.values()):
            return None
        linesets.append(frozenset(sectors))
    if linesets[0] & linesets[1]:
        return None
    phase_step = math.gcd(64, alignment)
    total = 0
    for offsets in groups.values():
        lines = []
        for phase in range(0, 64, phase_step):
            # All 16 B pieces are aligned and cannot straddle a line.
            lines.append(len({(o + phase) // 64 for o in offsets}))
        total += max(lines)
    return total * 64
