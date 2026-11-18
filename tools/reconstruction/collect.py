"""Recover finished CPU evidence and verify the tested snapshot locally."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import sys
import tarfile
sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

parser = argparse.ArgumentParser()
parser.add_argument('epoch')
parser.add_argument('--allow-local-changes', action='store_true',
                    help='Verify the immutable deployment archive; disclose later local changes')
args = parser.parse_args()
if not args.epoch.startswith('cost-reconstruction-') or '/' in args.epoch:
    raise ValueError('Invalid epoch')
root = Path(__file__).resolve().parents[2]
out = root / 'validation' / args.epoch
host = '/public-flash/lihaide/full-layout-e2e-20261113/' + args.epoch
command = ('test -f ' + shlex.quote(host + '/campaign.exit') + ' && tar -czf - -C ' + shlex.quote(host) +
           ' campaign campaign.log campaign.exit checks.log cost_model/checks source-identity.json')
result = run(command, timeout=180)
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:2000])
archive = out / 'evidence.tar.gz'
archive.write_bytes(result.stdout)
evidence = out / 'evidence'
evidence.mkdir(exist_ok=False)
with tarfile.open(archive) as bundle:
    bundle.extractall(evidence, filter='data')
manifest = json.loads((evidence / 'source-identity.json').read_text())
changed = []
with tarfile.open(out / 'source.tar.gz') as source:
    for name, expected in manifest.items():
        archived = name[3:] if name.startswith('../') else 'cost_model/' + name
        if hashlib.sha256(source.extractfile(archived).read()).hexdigest() != expected:
            raise ValueError('Deployment archive differs from tested snapshot: ' + name)
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            changed.append(name)
if changed and not args.allow_local_changes:
    raise ValueError('Local source differs from tested snapshot: ' + ', '.join(changed))
files = {path.relative_to(evidence).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
         for path in evidence.rglob('*') if path.is_file()}
receipt = {'archive_sha256': hashlib.sha256(result.stdout).hexdigest(), 'archive_bytes': len(result.stdout),
           'source_files_verified': len(manifest), 'later_local_changes': changed, 'evidence_files': files}
(out / 'evidence-receipt.json').write_text(json.dumps(receipt, indent=2))
print(json.dumps({key: value for key, value in receipt.items() if key != 'evidence_files'}))
print('evidence_files=' + str(len(files)))
