"""Content-verified, relocatable primitive resources shared by CLI and compiler.

Historical paths are provenance identifiers, never fallback locations. Runtime
assets are installed with this package; no compiler, device or Git is imported.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
ASSET_ROOT = PACKAGE_ROOT / '_assets'
MANIFEST = ASSET_ROOT / 'MANIFEST.json'
TARGET = {'arch': 'gfx936', 'wave_size': 64}
_ALIASES = (
    (Path('/home/li/dcu/microbench-v2/results/gfx936'), ASSET_ROOT/'data/microbench/gfx936'),
    (Path('/home/li/dcu/cost-model-mix'), ASSET_ROOT),
)


def reference_root(layer=None):
    root = ASSET_ROOT/'data/prepared/reference'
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
    for path in sorted(PACKAGE_ROOT.rglob('*')):
        relative = path.relative_to(PACKAGE_ROOT)
        if '_assets' in relative.parts:
            continue
        if path.is_file() and (path.suffix == '.py' or (include_bytecode and path.suffix == '.pyc')):
            yield path


def _digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


@lru_cache(maxsize=1)
def verify_bundle():
    """Verify once per immutable deployment/process, before the read firewall."""
    if MANIFEST.is_symlink():
        raise ValueError('Symlinked model manifest')
    manifest = json.loads(MANIFEST.read_text())
    if manifest.get('schema') != 'cost-model-resources.v1' or manifest.get('target') != TARGET:
        raise ValueError('Unsupported model resource manifest/target')
    seen = set()
    for row in manifest['files']:
        relative = Path(row['path'])
        if relative.is_absolute() or '..' in relative.parts or row['path'] in seen:
            raise ValueError('Unsafe or duplicate model resource path')
        seen.add(row['path'])
        asset = PACKAGE_ROOT/relative
        if any(p.is_symlink() for p in (asset, *asset.parents) if p != PACKAGE_ROOT.parent):
            raise ValueError('Symlinked model resource')
        if not asset.resolve().is_relative_to(PACKAGE_ROOT):
            raise ValueError('External model resource')
        if _digest(asset) != row['sha256']:
            raise ValueError('Model resource changed: '+row['path'])
    actual = {p.relative_to(PACKAGE_ROOT).as_posix() for p in code_files()}
    declared = {p for p in seen if p.endswith('.py') and not p.startswith('_assets/')}
    if actual != declared:
        raise ValueError('Model code inventory differs from manifest')
    return {'file_count': len(seen), 'target': TARGET,
            'upstream_commit': manifest['upstream_commit'],
            'manifest_sha256': _digest(MANIFEST)}


def prediction_config(config=None):
    """Resolve the bundled marker and exact historical primitive-root URI."""
    if config is None:
        config = json.loads((ASSET_ROOT/'configs/native-ranking-v1.json').read_text())['prediction']
    config = dict(config)
    value = config.get('calibration_root', '@bundled')
    config['calibration_root'] = str(ASSET_ROOT/'data/microbench/gfx936') if value == '@bundled' else str(resource_path(value).expanduser().resolve())
    return config
