"""Default-policy wide raw-buffer replies on the independently checked GPU3."""
from dataclasses import dataclass
import csv
import json
import math
from statistics import median


NAME = 'vmem_wide_default_gpu3'
WIDTHS = {8: 'buffer_load_dwordx2', 16: 'buffer_load_dwordx4'}
SCENES = {'L1': 4096, 'L2': 1 << 20, 'HBM': 32 << 20}


@dataclass(frozen=True)
class WideReply:
    warm: float
    backing_range: tuple[float, float]


def load(root, device, hashes, sha256, error):
    """Accept only paired, correctly separated default-policy controls."""
    path, tape = root/'manifest.json', root/'samples.csv'
    if not path.exists() or device.get('wave_size') != 64:
        return {}
    manifest = json.loads(path.read_text())
    if (manifest.get('schema') != 'gfx936-buffer-wide-default-reply-v1'
            or manifest.get('opcode_target') != 'gfx936'
            or manifest.get('physical_gpu') != 3 or manifest.get('device_pci') != '0000:77:00.0'
            or manifest.get('wave_size') != 64 or manifest.get('policy') != 'default'
            or manifest.get('operator_timing_inputs') != [] or manifest.get('emission_verified') is not True
            or manifest.get('payload_verified') is not True or manifest.get('samples_per_condition') != 15):
        raise error('Invalid gfx936 wide reply provenance')
    if manifest.get('windows') != {str(w): {'opcode': op, 'address_mode': 'offen', 'policy': 'default',
                                         'timed_load_instructions': 1, 'timed_wait': 'vmcnt(0)'}
                                   for w, op in WIDTHS.items()}:
        raise error('Wide reply source has no matching waited raw-buffer instruction')
    tape_hash = sha256(tape)
    if manifest.get('files_sha256') != {'samples.csv': tape_hash}:
        raise error('Wide reply sample hash mismatch')
    groups = {(width, scene): {} for width in WIDTHS for scene in SCENES}
    with tape.open(newline='') as stream:
        for row in csv.DictReader(stream):
            key = (int(row['width']), row['scene'])
            size, ordinal, steps = (int(row[field]) for field in ('working_set_bytes','ordinal','steps'))
            timed, control = int(row['timed_ticks']), int(row['control_ticks'])
            timer = float(row['timer_mhz'])
            if (key not in groups or ordinal in groups[key] or size != SCENES[key[1]]
                    or steps != max(4096, size//64) or not 0 < control < timed
                    or not (math.isfinite(timer) and 1450 < timer < 1550)):
                raise error('Invalid wide reply timing condition')
            groups[key][ordinal] = (timed-control)/steps
    if any(set(samples) != set(range(15)) for samples in groups.values()):
        raise error('Incomplete wide reply controls')
    replies = {}
    for width in WIDTHS:
        l1, l2, hbm = (groups[width, level].values() for level in ('L1','L2','HBM'))
        if not max(l1)<min(l2)<=max(l2)<min(hbm):
            raise error('Default-policy warm control has no separated residency evidence')
        replies[width] = WideReply(median(l2), (min(hbm), max(hbm)))
    hashes[NAME+'/manifest.json'] = sha256(path)
    hashes[NAME+'/samples.csv'] = tape_hash
    return replies
