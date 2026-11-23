"""Serialize starts in this private container, before any regression/scoring."""
import shlex

CONTAINER = 'tle-dev-lihaide-20261023'
WORK = '/work/full-layout-e2e-20261113'
PYTHON = '/work/modified/venv/bin/python'


def docker_shell(run, script, *, timeout=55):
    return run(shlex.join(('docker', 'exec', CONTAINER, 'bash', '-c', script)), timeout=timeout)


def preflight(root, identity):
    model = root + '/cost_model'
    check = shlex.join((PYTHON, '-B', model + '/tools/reconstruction/check_snapshot.py',
                        model, '--expected-identity', identity, '--reject-active-scores'))
    return '\n'.join((
        'source /work/env.sh || exit 1',
        'set -e',
        'export HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES= PYTHONDONTWRITEBYTECODE=1',
        'export PYTHONPATH=' + shlex.quote(model + '/src'),
        'export PATH=/work/modified/venv/bin:$PATH',
        'exec 9>>' + shlex.quote(WORK + '/.cost-model-validation.lock'),
        'if ! flock -n 9; then echo "A cost-model validation is still running" >&2; exit 73; fi',
        check,
    ))


def background(command, log):
    # Open FD 9 is inherited by the background wrapper for its full lifetime.
    # Redirect all streams before it starts, so the preflight caller returns.
    return ('nohup bash -c ' + shlex.quote(command) + ' >' + shlex.quote(log) + ' 2>&1 </dev/null &\n'
            'printf "validation_pid=%s\\n" "$!"')


def checked_pid(result):
    if result.returncode:
        stderr = result.stderr.decode(errors='replace').strip()[:700]
        stdout = result.stdout.decode(errors='replace').strip()[-400:]
        detail = ' | '.join(x for x in (stderr, stdout) if x) or 'no container diagnostic'
        raise RuntimeError(f'Validation start exited {result.returncode}: {detail}')
    markers = [line.split(b'=', 1)[1] for line in result.stdout.splitlines()
               if line.startswith(b'validation_pid=')]
    if len(markers) != 1 or not markers[0].isdigit() or int(markers[0]) <= 0:
        raise RuntimeError('The private validation did not acknowledge its start')
    return int(markers[0])
