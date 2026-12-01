"""Prepare a small independent gfx936 DS wave-cohort stride control.

No candidate or operator performance enters this probe. Retain the previously
verified inline DS bodies/setup. Change only the base translation between waves
and the number of samples/conditions. GPU launch is separate from preparation.
"""
import argparse
import hashlib
import json
from pathlib import Path


SOURCE = (Path(__file__).resolve().parents[2] /
          'data/prepared/reference/primitive/calibration/lds-native-complete-885788/probe.cpp')


def prepare(directory):
    raw = SOURCE.read_bytes()
    text = raw.decode()
    edits = (
        ('return wave*128+(index%BANKSLOTS)', 'return wave*WAVE_STRIDE+(index%BANKSLOTS)'),
        ('for(int n:{1,2,4,8,16})for(int waves:{1,4,8,16})', 'for(int n:{8,16})for(int waves:{1,2,4,8})'),
        ('(waves-1)*128+MAX_LANE_ADDR', '(waves-1)*WAVE_STRIDE+MAX_LANE_ADDR'),
        ('for(int warm=0;warm<8;++warm)', 'for(int warm=0;warm<2;++warm)'),
        ('for(int rep=0;rep<48;++rep)for(int mode=0;mode<2;++mode)',
         'for(int rep=0;rep<12;++rep)for(int mode=0;mode<2;++mode)'),
        ('source_protocol=independent_native_complete_lds_v4', 'source_protocol=independent_lds_wave_stride_control'),
    )
    for a, b in edits:
        if a not in text:
            raise ValueError(f'Independent source changed; missing patch anchor: {a}')
        text = text.replace(a, b, 1)
    # Only paired isolated burst controls are needed. No separate RAW loop.
    start = text.index(' if constexpr(!IS_WRITE){\n  FILE* raw=')
    end = text.index(' hipFree(ticks);hipFree(checks);', start)
    text = text[:start] + text[end:]
    data = text.encode()
    directory.mkdir(parents=True, exist_ok=False)
    (directory/'probe.cpp').write_bytes(data)
    (directory/'protocol.json').write_text(json.dumps({
        'schema': 'bw1000-independent-wave-stride-control-v1',
        'operator_timing_inputs': [],
        'parent_sha256': hashlib.sha256(raw).hexdigest(),
        'source_sha256': hashlib.sha256(data).hexdigest(),
        'opcode': 'ds_read_b64', 'OP_ID': 6, 'bank_degree': 1,
        'bytes_between_wave_bases': [128, 8192],
        'waves': [1, 2, 4, 8], 'requests_per_wave': [8, 16], 'warmup_pairs': 2, 'repeats': 12,
        'time_contract': 'same-wave clock64; report the slowest control-subtracted wave for each condition',
    }, indent=2) + '\n')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('directory', type=Path)
    prepare(p.parse_args().directory)
