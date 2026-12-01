"""Upload and verify the timing-free frozen pool package in our private area."""
import argparse
import json
from pathlib import Path, PurePosixPath
import shlex
import sys
sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

parser = argparse.ArgumentParser()
parser.add_argument('archive', type=Path)
parser.add_argument('target', type=PurePosixPath, help='Fresh directory under /public-flash/lihaide')
args = parser.parse_args()
workspace = PurePosixPath('/public-flash/lihaide')
if args.target == workspace or not args.target.is_relative_to(workspace) or '..' in args.target.parts:
    parser.error('Expected a fresh private target under /public-flash/lihaide')
target = str(args.target)
result = run('mkdir -m 700 ' + shlex.quote(target))
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:1000])
with args.archive.open('rb') as source:
    result = run('tar -xzf - -C ' + shlex.quote(target), stdin=source, timeout=3600)
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:1000])
code = '''
import hashlib,json
from pathlib import Path, PurePosixPath
root=Path(ROOT)
manifest=json.loads((root/'manifest.json').read_text())
for name,expected in manifest.items():
 actual=hashlib.sha256((root/name).read_bytes()).hexdigest()
 if actual!=expected:raise ValueError(name)
print(json.dumps({'verified_files':len(manifest),'operators':len(json.loads((root/'index.json').read_text()))}))
'''.replace('ROOT', repr(target))
result = run('python3 -c ' + shlex.quote(code), timeout=3600)
print(result.stdout.decode()[:1000])
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:1000])
