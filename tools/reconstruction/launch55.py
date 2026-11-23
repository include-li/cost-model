"""Start a checked CPU campaign only when its deployed snapshot is current."""
import argparse
from pathlib import Path
import shlex
import sys

from snapshot_source import epoch_name, verify_sources
from validation_gate import PYTHON, WORK, background, checked_pid, docker_shell, preflight

sys.path.insert(0, '/home/li/dcu/compiler/validation/full-layout-e2e-20261113')
from remote import run

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('epoch', type=epoch_name)
    parser.add_argument('--operators', nargs='+')
    parser.add_argument('--input-facts')
    parser.add_argument('--mode', choices=('mix', 'ttgir-only', 'isa-only'), default='mix')
    parser.add_argument('--compact-ttgir', action='store_true')
    parser.add_argument('--jobs', type=int, choices=range(1, 17), default=8, metavar='1..16')
    args = parser.parse_args()
    _, identity = verify_sources(ROOT, ROOT / 'validation' / args.epoch / 'source-identity.json')
    root = WORK + '/' + args.epoch
    model = root + '/cost_model'
    command = [PYTHON, '-B', model + '/tools/reconstruction/run55.py',
               WORK + '/cost-reconstruction-pools55', root + '/campaign', '--jobs', str(args.jobs), '--mode', args.mode]
    if args.operators:
        command.extend(('--operators', *args.operators))
    if args.input_facts:
        command.extend(('--input-facts', args.input_facts))
    if args.compact_ttgir:
        if args.mode != 'ttgir-only':
            parser.error('--compact-ttgir requires --mode ttgir-only')
        command.append('--compact-ttgir')
    payload = '\n'.join((shlex.join(command), 'campaign_status=$?',
                         'printf "%s\\n" "$campaign_status" > ' + shlex.quote(root + '/campaign.exit'),
                         'exit "$campaign_status"'))
    new_campaign = tuple('test ! -e ' + shlex.quote(root + '/' + name)
                         for name in ('campaign', 'campaign.exit', 'campaign.start'))
    ready = 'test "$(head -c 20 ' + shlex.quote(model + '/checks/complete.exit') + ')" = 0'
    script = '\n'.join((preflight(root, identity),
                       'if ! ( ' + ' && '.join((ready, *new_campaign)) + ' ); then\n'
                       '  echo "Checks must pass and the epoch must be unused before launch" >&2; exit 1\nfi',
                       'printf "%s\\n" ' + shlex.quote(identity) + ' > ' + shlex.quote(root + '/campaign.start'),
                       background(payload, root + '/campaign.log')))
    pid = checked_pid(docker_shell(run, script))
    print(f'Started current {args.mode} campaign: {root} (snapshot {identity[:12]}, wrapper {pid})')


if __name__ == '__main__':
    main()
