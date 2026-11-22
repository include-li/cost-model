"""Deploy an immutable private CPU-validation snapshot through verified SSH."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shlex
import sys
import tarfile

from snapshot_source import epoch_name, receipt_id, source_paths, verify_sources
from validation_gate import PYTHON, WORK, background, checked_pid, docker_shell, preflight

sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

ROOT = Path(__file__).resolve().parents[2]
HOST = '/public-flash/lihaide/full-layout-e2e-20261113/'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('epoch', type=epoch_name)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--facts', action='store_true')
    args = parser.parse_args()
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
        for key, member, path in source_paths(ROOT):
            contents = path.read_bytes()
            source[key] = hashlib.sha256(contents).hexdigest()
            entry = bundle.gettarinfo(str(path), arcname=member)
            if not entry.isfile():
                raise ValueError(f'Source was replaced during capture: {path}')
            entry.size = len(contents)
            bundle.addfile(entry, io.BytesIO(contents))
        payload = json.dumps(source, sort_keys=True).encode()
        receipt = tarfile.TarInfo('source-identity.json')
        receipt.size = len(payload)
        bundle.addfile(receipt, io.BytesIO(payload))
    (out / 'source-identity.json').write_text(json.dumps(source, indent=2))
    identity = receipt_id(source)
    target = HOST + args.epoch
    epoch = WORK + '/' + args.epoch
    result = run('mkdir -m 700 ' + shlex.quote(target), timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:1000])
    with archive.open('rb') as stream:
        result = run('tar -xzf - -C ' + shlex.quote(target), stdin=stream, timeout=55)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:1000])
    validation_pid = None
    if args.run:
        # Upload can take time. Recheck the entire live tree before tests.
        verify_sources(ROOT, out / 'source-identity.json', identity)
        root = epoch + '/cost_model'
        command = shlex.join(('bash', root + '/tools/reconstruction/run_checks.sh', root))
        if args.facts:
            fact = shlex.join((PYTHON, '-B', root + '/tools/reconstruction/fact_cases.py',
                              epoch + '/diagnostic-cases.json', epoch + '/facts'))
            command += ('\nif [ "$(head -c 20 ' + shlex.quote(root + '/checks/complete.exit') + ')" = 0 ]; then\n'
                        + fact + ' > ' + shlex.quote(epoch + '/facts.log') + ' 2>&1\n'
                        'fact_status=$?\nprintf "%s\\n" "$fact_status" > ' + shlex.quote(epoch + '/facts.exit') + '\nfi')
        validation_pid = checked_pid(docker_shell(
            run, preflight(epoch, identity) + '\n' + background(command, epoch + '/checks.log')))
    print(json.dumps({'epoch': args.epoch, 'files': len(source), 'archive_bytes': archive.stat().st_size,
                      'host': target, 'container': epoch, 'source_identity': identity, 'validation_pid': validation_pid}))


if __name__ == '__main__':
    main()
