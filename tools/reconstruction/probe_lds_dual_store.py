"""Independent gfx936 b64 dual-store bank/spacing checks, not layout timers."""
import argparse
import hashlib
import json
from pathlib import Path
import re


PARENT = (Path(__file__).resolve().parents[2] /
          'data/prepared/reference/primitive/calibration/lds-native-complete-885788/probe.cpp')


def prepare(path):
    data = PARENT.read_bytes()
    source = data.decode()
    # b64 operands both hit the same banks. Measure a bank-complete phase
    # and a half-bank phase with two distinct words per used bank. The two
    # templates differ in encoded immediate units, and use the same VALU
    # control/timer/wait instructions as the verified parent probe.
    substitutions = (
        ('WORDS=4,FOOTPRINT=4,ROW_BYTES=64,BITS=64,SEPARATION=8,TAIL=16',
         'WORDS=4,FOOTPRINT=2,ROW_BYTES=64,BITS=64,SEPARATION=128,TAIL=136'),
        ('WORDS=4,FOOTPRINT=2,ROW_BYTES=512,BITS=64,SEPARATION=512,TAIL=520',
         'WORDS=4,FOOTPRINT=2,ROW_BYTES=512,BITS=64,SEPARATION=4096,TAIL=4104'),
        ('return wave*128+(index%BANKSLOTS)*FOOTPRINT*4+(index/BANKSLOTS)*128;',
         'return wave*8192 + (index/16)*256 + (index%8)*16 + ((index/8)%2)*(DEGREE==1?8:128);'),
        ('(waves-1)*128+MAX_LANE_ADDR', '(waves-1)*8192+1024'),
        ('for(int n:{1,2,4,8,16})for(int waves:{1,4,8,16})','for(int n:{1,4,8})for(int waves:{1,2,4})'),
        ('for(int warm=0;warm<8;++warm)','for(int warm=0;warm<2;++warm)'),
        ('for(int rep=0;rep<48;++rep)for(int mode=0;mode<2;++mode)',
         'for(int rep=0;rep<12;++rep)for(int mode=0;mode<2;++mode)'),
        ('source_protocol=independent_native_complete_lds_v4','source_protocol=independent_b64_dual_same_bank'),
    )
    for a,b in substitutions:
        if a not in source:
            raise ValueError(f'Parent probe changed: {a}')
        source = source.replace(a,b,1)
    for opcode,increment in (('ds_write2_b64',16),('ds_write2st64_b64',8)):
        pattern = r'(' + opcode + r' %0, %1, %1 offset0:(\d+) offset1:)\d+'
        source, found = re.subn(pattern,lambda m: m[1]+str(int(m[2])+increment),source)
        if found != 31:
            raise ValueError(f'Unexpected immediate templates: {opcode} {found}')
    source = source.replace('#include <cstdio>','#include <cstdio>\n#include <cstring>',1)
    where = 'fprintf(stderr,"device=%s arch=%s clockRate_khz=%d source_protocol='
    idx = source.index(where)
    source = source[:idx] + ('if (prop.pciBusID!=0x09 || prop.pciDeviceID!=0 || '
        'std::strncmp(prop.gcnArchName,"gfx936",6)!=0) return 4;\n ') + source[idx:]
    raw = source.encode()
    path.mkdir(parents=True,exist_ok=False)
    (path/'probe.cpp').write_bytes(raw)
    (path/'protocol.json').write_text(json.dumps({'schema':'gfx936-independent-b64-dual-same-bank-v1',
        'operator_timing_inputs':[], 'posix_gpu_pci':'0000:09:00.0', 'parent_sha256':hashlib.sha256(data).hexdigest(),
        'source_sha256':hashlib.sha256(raw).hexdigest(), 'degree':[1,2], 'waves':[1,2,4], 'N':[1,4,8],
        'cases':{'11':['ds_write2_b64',128], '13':['ds_write2st64_b64',4096]},
        'wave_orientation':'identical 128-byte phase; 8192-byte disjoint wave stripe at N<=4',
        'timer':'clock64 timer ticks; issue and lgkm(0) completion, paired control',
        'repeats':12,'warmup_pairs':2},indent=2)+'\n')


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);prepare(p.parse_args().directory)
