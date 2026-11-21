#!/usr/bin/env python3
"""Count static native sites matching the BW1000 supplement; read no timings."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from cost_model_mix._resources import prediction_config
from cost_model_mix.models.bw1000_supplement import vmem_address_mode
from cost_model_mix.models.native.calibration import Calibration

SITE = re.compile(r'^\s*((?:global|buffer|flat)_load_(?:sbyte|ubyte|sshort|ushort)(?:_d16(?:_hi)?)?'
                  r'|s_load_dword(?:x(?:2|4|8|16))?)\b([^;\n]*)', re.M)


def audit(root, cal):
    counts, files = Counter(), Counter()
    total = 0
    for path in root.rglob('*.amdgcn'):
        total += 1
        seen = set()
        for opcode, operands in SITE.findall(path.read_text()):
            flags = set(operands.split()).intersection(('glc', 'slc', 'dlc', 'nv'))
            policy = '_'.join(sorted(flags)) or 'default'
            if opcode.startswith('s_load'):
                matched = not flags and any(opcode == op for op, _ in cal.bw1000_smem)
                mode = 'scalar'
            else:
                mode = vmem_address_mode(opcode, operands) or 'unproved_or_unmeasured'
                width = 1 if 'byte' in opcode else 2
                matched = (opcode, width, mode, policy, 'HBM') in cal.bw1000_narrow
            key = (opcode, policy, mode, matched)
            counts[key] += 1
            seen.add(key)
        files.update(seen)
    if not total:
        raise ValueError('No .amdgcn artifacts found')
    return dict(artifacts=total, basis='static opcode, policy and address mode; no cache or dynamic frequency claim',
                sites=[dict(opcode=op, policy=policy, mode=mode, supplement_match=match, instructions=n,
                            artifacts=files[op, policy, mode, match]) for (op, policy, mode, match), n in counts.most_common()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifacts', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.artifacts, Calibration(prediction_config()['calibration_root'])), indent=2))


if __name__ == '__main__':
    main()
