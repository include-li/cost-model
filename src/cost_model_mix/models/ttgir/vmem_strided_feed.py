"""Independent default-buffer rectangular streaming measurements for gfx936.

A feed interval is not the number of HBM transactions. Matched scenes read the
same logical bytes with different Wave64 request shapes and row pitches. Each
phase uses its fastest validated repeat to avoid pricing incidental stalls.
"""
import csv
import itertools
import json
import math
import re


ROWS = 64
ROW_BYTES = 128
PROBE_CTAS = 4096
PITCHES = (128, 512, 4096)
PHASES = (0, 16, 32, 48)
WAVES = (1, 4)
WIDTHS = (8, 16)
REPEATS = 7
FILES = {f'{name}-{i}.{ext}' for i in range(2) for name, ext in (
    ('samples', 'csv'), ('device', 'log'), ('gpu0-exit', 'txt'), ('compile-exit', 'txt'),
    ('emitted', 's'), ('probe', 'cpp'))}


def assembly_shapes(text):
    header = re.compile(r'^_Z9read_tileILj(\d+)ELj(\d+)ELj(\d+)EE\w*:', re.M)
    load = re.compile(r'^\s*buffer_load_dwordx(2|4) v\[(\d+):(\d+)\], v(\d+), s\[\d+:\d+\], 0 offen\s*$', re.M)
    shapes = set()
    for match in header.finditer(text):
        waves, width, pitch = map(int, match.groups())
        body = text[match.end():].split('.Lfunc_end', 1)[0]
        repeat = re.search(r'^\s*\.rept\s+(\d+)\s*$', body, re.M)
        n_repeat = load.findall(body[repeat.end():].split('.endr', 1)[0]) if repeat else []
        groups = load.findall(body)
        nloads = len(groups) + (int(repeat[1]) - 1) * len(n_repeat) if repeat else len(groups)
        addresses = {int(addr) for _, _, _, addr in groups}
        destinations = {reg for _, lo, hi, _ in groups for reg in range(int(lo), int(hi)+1)}
        if (nloads * waves * 64 * width == ROWS * ROW_BYTES and all(int(code)*4 == width for code, *_ in groups)
                and not addresses & destinations and re.search(r'^\s*s_waitcnt vmcnt\(0\)\s*$', body, re.M)):
            shapes.add((pitch, waves, width))
    return shapes


def feed_resolution(samples):
    """Distinguish shapes only when repeat ranges separate at every phase.

    If two shapes can swap under a legal phase/noise realization, the raw
    feed cannot resolve their order in a mixed kernel. Take the slower
    fast-repeat envelope within the unresolved class, without inferring a
    small per-width advantage from an isolated run. Transitive unresolved
    comparisons are pooled as well.
    """
    rates = {}
    modes = tuple(itertools.product(WAVES, WIDTHS))
    for pitch in PITCHES:
        runs = {(mode,phase): tuple(samples[(pitch,phase,*mode,rep)] for rep in range(REPEATS))
                for phase in PHASES for mode in modes}
        unresolved = {mode:{mode} for mode in modes}
        for a,b in itertools.combinations(modes,2):
            if not (all(max(runs[a,p]) < min(runs[b,p]) for p in PHASES) or
                    all(max(runs[b,p]) < min(runs[a,p]) for p in PHASES)):
                union = unresolved[a] | unresolved[b]
                for mode in union:
                    unresolved[mode] = union
        for (waves,width), group in unresolved.items():
            for phase in PHASES:
                rates[pitch,phase,waves,width] = max(min(runs[m,phase]) for m in group) * 1e6 / PROBE_CTAS
    return rates


def load_strided_feed(root, device, hashes, digest, error):
    manifest = root / 'manifest.json'
    if not manifest.is_file() or str(device.get('gcnArchName', 'gfx936')).split(':', 1)[0] != 'gfx936':
        return {}
    try:
        m = json.loads(manifest.read_text())
        required = dict(schema='gfx936-independent-buffer-rectangle-feed-v1', gfx_arch='gfx936', wave_size=64,
                        ctas=PROBE_CTAS, rows_per_cta=ROWS, row_bytes=ROW_BYTES, device_pci='0000:09:00.0',
                        pitches=list(PITCHES), phases=list(PHASES), waves=list(WAVES), widths=list(WIDTHS),
                        repeats=REPEATS, operator_timing_inputs=[])
        if any(m.get(k) != v for k, v in required.items()) or set(m.get('files_sha256', ())) != FILES:
            raise error('Unsupported gfx936 rectangular feed probe')
        for file, expected in m['files_sha256'].items():
            if digest(root / file) != expected:
                raise error('Rectangular feed probe identity changed: ' + file)
            hashes['vmem_strided_feed/' + file] = expected
        hashes['vmem_strided_feed/manifest'] = digest(manifest)
        samples = {}
        for i in range(2):
            if (any((root / f'{step}-exit-{i}.txt').read_text().strip() != '0' for step in ('compile', 'gpu0')) or
                    'pci=0000:09:00 arch=gfx936' not in (root / f'device-{i}.log').read_text() or
                    assembly_shapes((root / f'emitted-{i}.s').read_text()) != set(itertools.product(PITCHES, WAVES, WIDTHS))):
                raise error('Unverified gfx936 rectangular feed run')
            with (root / f'samples-{i}.csv').open(newline='') as stream:
                for row in csv.DictReader(stream):
                    key = tuple(int(row[k]) for k in ('pitch_bytes','base_phase','waves','width_bytes','repeat'))
                    elapsed = float(row['gpu_ms'])
                    if key in samples or row['correct'] != '1' or not math.isfinite(elapsed) or elapsed <= 0:
                        raise error('Invalid or unverified rectangular feed sample')
                    samples[key] = elapsed
        keys = set(itertools.product(PITCHES, PHASES, WAVES, WIDTHS))
        if set(samples) != {(*key, repeat) for key in keys for repeat in range(REPEATS)}:
            raise error('Incomplete rectangular feed samples')
        return feed_resolution(samples)
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise error('Malformed gfx936 rectangular feed evidence') from exc
