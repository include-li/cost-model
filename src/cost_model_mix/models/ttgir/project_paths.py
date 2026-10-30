"""Local path relocation without touching historical evidence bytes.

Legacy project URIs always resolve into the current checkout, even when the
legacy directory still exists. There is deliberately no fallback to it.
"""
from ..._resources import reference_root, resource_path
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sys

PROJECT_ROOT = reference_root('ttgir')
LEGACY_PROJECT_ROOTS = (
    Path('/home/li/dcu/cost_model-op-non-compile'),
    Path('/home/li/dcu/cost_model-op'),
)


def resolve_project_path(value, root=None):
    """Resolve only complete legacy root components, never similar prefixes."""
    path = resource_path(os.path.normpath(Path(value).expanduser()))
    absolute = Path(os.path.abspath(path))
    target = Path(root) if root is not None else PROJECT_ROOT
    for legacy in LEGACY_PROJECT_ROOTS:
        if target == legacy or target.is_relative_to(legacy):
            target = PROJECT_ROOT / target.relative_to(legacy)
            break
    for legacy in LEGACY_PROJECT_ROOTS:
        if absolute == legacy or absolute.is_relative_to(legacy):
            return target / absolute.relative_to(legacy)
    return path


class ProjectPath(type(Path())):
    """Path-compatible adapter for tools that read paths directly from JSON."""
    def __new__(cls, *parts):
        return super().__new__(cls, resolve_project_path(Path(*parts)))

    def __init__(self, *parts):
        # pathlib moved its parsing from __new__ to __init__ in Python 3.12.
        if sys.version_info >= (3, 12):
            super().__init__(resolve_project_path(Path(*parts)))

    def __fspath__(self):
        return str(resolve_project_path(super().__str__()))

    def __truediv__(self, key):
        return type(self)(super().__truediv__(key))

    def joinpath(self, *parts):
        return type(self)(super().joinpath(*parts))


@lru_cache(maxsize=None)
def _producer_manifest(root):
    path = Path(root) / 'inputs/producer_sources/manifest.json'
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())
    return {(row['original_relative_path'], row['sha256']): row['snapshot']
            for row in data['records']}


def provenance_path(value, expected_sha256, root=None):
    """Select an explicitly preserved producer version, not a changed tool.

    Only recorded project producer paths and matching expected digests qualify.
    Ordinary source files and unknown digests keep normal drift detection.
    """
    target = resolve_project_path(root) if root is not None else PROJECT_ROOT
    path = resolve_project_path(value, target)
    if not isinstance(expected_sha256, str) or not path.is_relative_to(target):
        return path
    relative = path.relative_to(target).as_posix()
    snapshot = _producer_manifest(str(target)).get((relative, expected_sha256))
    if snapshot is None:
        return path
    candidate = (target / snapshot).resolve()
    if not candidate.is_relative_to((target / 'inputs/producer_sources').resolve()):
        raise ValueError('Producer snapshot escapes its evidence directory')
    h = hashlib.sha256()
    with candidate.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    if h.hexdigest() != expected_sha256:
        raise ValueError('Preserved producer snapshot hash changed: ' + str(candidate))
    return candidate
