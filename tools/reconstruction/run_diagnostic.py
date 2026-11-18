"""Execute one diagnostic script in an existing frozen CPU snapshot."""
import argparse
from pathlib import Path
import shlex
import sys
sys.path.insert(0,'/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

parser=argparse.ArgumentParser()
parser.add_argument('script',type=Path)
parser.add_argument('output',type=Path)
parser.add_argument('--epoch',default='cost-reconstruction-r7')
parser.add_argument('--arguments',nargs=argparse.REMAINDER,default=[])
args=parser.parse_args()
if not args.epoch.startswith('cost-reconstruction-') or '/' in args.epoch:raise ValueError('Invalid private epoch')
model='/work/full-layout-e2e-20261113/'+args.epoch+'/cost_model'
command=('source /work/env.sh\nexport HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES= PYTHONDONTWRITEBYTECODE=1\n'
         'export PYTHONPATH='+shlex.quote(model+'/src')+'\n/work/modified/venv/bin/python -B - '+shlex.join(args.arguments))
with args.script.open('rb') as stream:
    result=run('docker exec -i tle-dev-lihaide-20261023 bash -c '+shlex.quote(command),stdin=stream,timeout=55)
args.output.write_bytes(result.stdout)
args.output.with_suffix('.stderr').write_bytes(result.stderr)
print('exit='+str(result.returncode)+' output='+str(args.output)+' bytes='+str(len(result.stdout)))
print(result.stdout.decode()[:4000])
print(result.stderr.decode()[-1000:])
raise SystemExit(result.returncode)
