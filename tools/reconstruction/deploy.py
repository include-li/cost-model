"""Deploy an immutable private CPU-validation snapshot through verified SSH."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shlex
import sys
import tarfile
sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

ROOT = Path(__file__).resolve().parents[2]
HOST = '/public-flash/lihaide/full-layout-e2e-20261113/'
CONTAINER = '/work/full-layout-e2e-20261113/'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('epoch')
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--facts', action='store_true')
    args = parser.parse_args()
    if not args.epoch.startswith('cost-reconstruction-') or '/' in args.epoch:
        raise ValueError('Invalid private epoch')
    out = ROOT / 'validation' / args.epoch
    out.mkdir(parents=True, exist_ok=False)
    source = {}
    archive = out / 'source.tar.gz'
    with tarfile.open(archive, 'w:gz') as bundle:
        if args.facts:
            original=json.loads((ROOT/'validation/reconstruction-analysis-20261117/cases.json').read_text())
            names={'conv2d','fused_inv_rope_fp8_quant','hc_head_fused_kernel','rwkv_mm_sparsity','flash_mla_sparse_fwd','rms_norm'}
            cases=[{'operator':row['operator'],'candidate':item['id'],'role':role}
                   for row in original if row['operator'] in names for role,item in row['selected_and_best'].items()]
            payload=json.dumps(cases).encode();entry=tarfile.TarInfo('diagnostic-cases.json');entry.size=len(payload)
            bundle.addfile(entry,io.BytesIO(payload))
        for directory in ('src', 'configs', 'data/prepared/reference', 'data/microbench/gfx936-zhiyuan-20261026',
                          'data/microbench/gfx936', 'data/validation', 'tests', 'tools', 'experiments/score60'):
            for path in sorted((ROOT / directory).rglob('*')):
                if not path.is_file() or '__pycache__' in path.parts:
                    continue
                relative = path.relative_to(ROOT).as_posix()
                source[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
                bundle.add(path, arcname='cost_model/' + relative, recursive=False)
        for directory in ('third_party/hcu/backend', 'third_party/hcu/python/test/layout_search'):
            for path in sorted((ROOT.parent / directory).rglob('*')):
                if not path.is_file() or '__pycache__' in path.parts:
                    continue
                relative = path.relative_to(ROOT.parent).as_posix()
                source['../' + relative] = hashlib.sha256(path.read_bytes()).hexdigest()
                bundle.add(path, arcname=relative, recursive=False)
        payload = json.dumps(source, sort_keys=True).encode()
        receipt = tarfile.TarInfo('source-identity.json')
        receipt.size = len(payload)
        bundle.addfile(receipt, io.BytesIO(payload))
    (out / 'source-identity.json').write_text(json.dumps(source, indent=2))
    target = HOST + args.epoch
    result = run('mkdir -m 700 ' + shlex.quote(target), timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:1000])
    with archive.open('rb') as stream:
        result = run('tar -xzf - -C ' + shlex.quote(target), stdin=stream, timeout=55)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:1000])
    if args.run:
        root = CONTAINER + args.epoch + '/cost_model'
        command = ('source /work/env.sh\nexport PYTHONDONTWRITEBYTECODE=1 HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES=\n'
                   'export PYTHONPATH=' + shlex.quote(root + '/src') + '\n'
                   'export PATH=/work/modified/venv/bin:$PATH\n'
                   'bash ' + shlex.quote(root + '/tools/reconstruction/run_checks.sh') + ' ' + shlex.quote(root))
        if args.facts:
            command+=('\nif [ "$(head -c 20 '+shlex.quote(root+'/checks/complete.exit')+')" = 0 ]; then\n'
                '/work/modified/venv/bin/python -B '+shlex.quote(root+'/tools/reconstruction/fact_cases.py')+' '+
                shlex.quote(CONTAINER+args.epoch+'/diagnostic-cases.json')+' '+shlex.quote(CONTAINER+args.epoch+'/facts')+
                ' > '+shlex.quote(CONTAINER+args.epoch+'/facts.log')+' 2>&1\n'
                'fact_status=$?\nprintf "%s\\n" "$fact_status" > '+shlex.quote(CONTAINER+args.epoch+'/facts.exit')+'\nfi')
        launch = 'cd ' + shlex.quote(target) + '; nohup docker exec tle-dev-lihaide-20261023 bash -c ' + shlex.quote(command) + ' > checks.log 2>&1 < /dev/null &'
        result = run(launch, timeout=30)
        if result.returncode:
            raise RuntimeError(result.stderr.decode()[:1000])
    print(json.dumps({'epoch': args.epoch, 'files': len(source), 'archive_bytes': archive.stat().st_size,
                      'host': target, 'container': CONTAINER + args.epoch}))


if __name__ == '__main__':
    main()
