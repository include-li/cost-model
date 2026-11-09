"""Local resources of the source Git checkout; no installer or Git subprocess."""
from functools import lru_cache
import hashlib
import importlib.util
import json
import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
ROOT = PACKAGE_ROOT.parent.parent
_ALIASES = (
    (Path('/home/li/dcu/microbench-v2/results/gfx936'), ROOT/'data/microbench/gfx936'),
    (Path('/home/li/dcu/cost-model-mix'), ROOT),
)


def reference_root(layer=None):
    root = ROOT/'data/prepared/reference'
    if layer is not None:
        if layer not in ('isa', 'ttgir'):
            raise ValueError('Unknown reference resource layer')
        root = root/layer
    return root


def resource_path(value):
    path = Path(value)
    if path.is_absolute():
        for old, new in _ALIASES:
            try:
                return new/path.relative_to(old)
            except ValueError:
                pass
    return path


def relocate_data(value):
    if isinstance(value, dict):
        return {relocate_data(k): relocate_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [relocate_data(v) for v in value]
    if isinstance(value, str) and value.startswith('/'):
        return str(resource_path(value))
    return value


def code_files(*, include_bytecode=False):
    for directory, names, files in os.walk(PACKAGE_ROOT):
        names[:] = sorted(n for n in names if include_bytecode or n != '__pycache__')
        for name in sorted(files):
            path = Path(directory)/name
            if path.suffix == '.py' or (include_bytecode and path.suffix == '.pyc'):
                yield path
                if include_bytecode and path.suffix == '.py':
                    # Import checks this exact sidecar even with -B and when
                    # it does not exist. Authorize the declared module's cache
                    # probe so a clean source deployment can reach its .py.
                    yield Path(importlib.util.cache_from_source(str(path)))


def prediction_config(config=None):
    if config is None:
        config = json.loads((ROOT/'configs/native-ranking-v1.json').read_text())['prediction']
    config = dict(config)
    path = resource_path(config.get('calibration_root', 'data/microbench/gfx936-zhiyuan-20261026')).expanduser()
    config['calibration_root'] = str((path if path.is_absolute() else ROOT/path).resolve())
    return config


@lru_cache(maxsize=1)
def model_identity():
    """Automatic content identity for selection caches, once per process.

    Editing source/calibration needs no generated manifest. Restart the compiler
    after edits: each process deliberately owns an immutable model snapshot.
    """
    files = list(code_files()) + [ROOT/'configs/native-ranking-v1.json']
    for directory in (reference_root(), Path(prediction_config()['calibration_root'])):
        if not directory.is_dir():
            raise ValueError('Missing cost-model source resources: '+str(directory))
        files += [p for p in directory.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc']
    identity = hashlib.sha256()
    for path in sorted(set(files)):
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError('External cost-model resource: '+str(path))
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1 << 20), b''):
                digest.update(block)
        identity.update(path.relative_to(ROOT).as_posix().encode()+b'\0'+digest.digest())
    return identity.hexdigest()
