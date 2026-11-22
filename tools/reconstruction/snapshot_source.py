"""Canonical source closure for frozen reconstruction snapshots.

Receipt verification must check for extra as well as changed files: a new
Python module or calibration file is part of the current model too.
"""
import hashlib
import json
from pathlib import Path
import re

MODEL_PATHS = (
    'src', 'configs', 'data/prepared/reference', 'data/microbench/gfx936-zhiyuan-20261026',
    'data/microbench/gfx936', 'data/validation', 'tests', 'tools', 'experiments/score60',
)
COMPILER_PATHS = ('third_party/hcu/backend', 'third_party/hcu/python/test/layout_search')


def epoch_name(value):
    if not re.fullmatch(r'cost-reconstruction-[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}', value):
        raise ValueError('Invalid private epoch')
    return value


def source_paths(root):
    """Yield receipt key, archive member and actual file (no link escapes)."""
    for parent, base, directories in ((False, root, MODEL_PATHS), (True, root.parent, COMPILER_PATHS)):
        for directory in directories:
            scope = base / directory
            if scope.is_symlink():
                raise ValueError(f'Validation source directory is a link: {scope}')
            for path in sorted(scope.rglob('*')):
                if '__pycache__' in path.parts:
                    continue
                if path.is_symlink():
                    raise ValueError(f'Validation source contains a link: {path}')
                if not path.is_file():
                    continue
                if not path.resolve().is_relative_to(base.resolve()):
                    raise ValueError(f'Validation source escapes its workspace: {path}')
                relative = path.relative_to(base).as_posix()
                yield ('../' + relative if parent else relative,
                       relative if parent else 'cost_model/' + relative, path)


def digest_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def source_receipt(root):
    return {key: digest_file(path) for key, _, path in source_paths(root)}


def receipt_id(receipt):
    data = json.dumps(receipt, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


def verify_sources(root, receipt_file, expected_identity=None):
    receipt = json.loads(receipt_file.read_text())
    if not isinstance(receipt, dict) or not receipt:
        raise ValueError('Invalid source-identity receipt')
    result = receipt_id(receipt)
    if expected_identity is not None and result != expected_identity:
        raise ValueError('Remote receipt differs from the latest local source-identity receipt')
    current = source_receipt(root)
    added = sorted(current.keys() - receipt.keys())
    removed = sorted(receipt.keys() - current.keys())
    changed = sorted(k for k in current.keys() & receipt.keys() if current[k] != receipt[k])
    if added or removed or changed:
        raise ValueError('Source snapshot is not current: ' + '; '.join(
            f'{name}={len(files)} {files[:4]}' for name, files in (
                ('added', added), ('removed', removed), ('changed', changed)) if files))
    return len(current), result


def live_scorers(namespace, proc=Path('/proc')):
    """Reject already-running legacy campaigns, which predate the lock."""
    namespaces = {namespace, namespace.resolve()}
    for process in proc.iterdir():
        if not process.name.isdecimal():
            continue
        try:
            with (process / 'cmdline').open('rb') as f:
                argv = f.read(4096).decode(errors='replace').split('\0')
        except (ProcessLookupError, FileNotFoundError, PermissionError):
            continue
        if not Path(argv[0]).name.startswith('python'):
            continue
        for arg in argv[1:]:
            if (arg.endswith('/cost_model/tools/reconstruction/run55.py')
                    and any(Path(arg).is_relative_to(root) for root in namespaces)):
                yield process.name
                break
