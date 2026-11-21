"""Start the complete CPU campaign only after the snapshot's checks pass."""
import argparse
import shlex
import sys
sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

parser = argparse.ArgumentParser()
parser.add_argument('epoch')
parser.add_argument('--operators',nargs='+')
parser.add_argument('--input-facts')
parser.add_argument('--mode', choices=('mix', 'ttgir-only', 'isa-only'), default='mix')
parser.add_argument('--jobs', type=int, choices=range(1, 17), default=8, metavar='1..16')
args = parser.parse_args()
if not args.epoch.startswith('cost-reconstruction-') or '/' in args.epoch:
    raise ValueError('Invalid private epoch')
root = '/work/full-layout-e2e-20261113/' + args.epoch
ready = 'test "$(head -c 20 ' + shlex.quote(root + '/cost_model/checks/complete.exit') + ')" = 0'
preflight = run('docker exec tle-dev-lihaide-20261023 bash -c ' + shlex.quote(
    ready + ' && test ! -e ' + shlex.quote(root + '/campaign') + ' && test ! -e ' + shlex.quote(root + '/campaign.exit')))
if preflight.returncode:
    raise RuntimeError('Checks must pass and campaign must not exist before launch. ' + preflight.stderr.decode()[:500])
script = '\n'.join([
    'source /work/env.sh',
    ready + ' || exit 1',
    'export HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES= PYTHONDONTWRITEBYTECODE=1',
    'export PYTHONPATH=' + shlex.quote(root + '/cost_model/src'),
    '/work/modified/venv/bin/python -B ' + shlex.quote(root + '/cost_model/tools/reconstruction/run55.py') +
        ' /work/full-layout-e2e-20261113/cost-reconstruction-pools55 ' + shlex.quote(root + '/campaign') +
        f' --jobs {args.jobs} --mode {args.mode}' + (' --operators '+shlex.join(args.operators) if args.operators else '') +
        (' --input-facts '+shlex.quote(args.input_facts) if args.input_facts else '') +
        ' > ' + shlex.quote(root + '/campaign.log') + ' 2>&1',
    'campaign_status=$?',
    'printf "%s\\n" "$campaign_status" > ' + shlex.quote(root + '/campaign.exit'),
    'exit "$campaign_status"'])
result = run('docker exec -d tle-dev-lihaide-20261023 bash -c ' + shlex.quote(script))
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:1000])
print('Started '+('focused complete-pool' if args.operators else 'complete 55-pool')+' campaign: ' + root)
