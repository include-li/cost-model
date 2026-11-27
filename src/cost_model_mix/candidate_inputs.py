"""Walk a candidate's declared closure without expanding its read authority."""
from dataclasses import dataclass
from pathlib import Path

from .inputs import _walk, read_guard
from .plan_inputs import Unscorable
from .storage import digest, read_bound_json


@dataclass
class Binding:
    closure: dict
    opened: set


def references(value, contract):
    if isinstance(value, dict):
        for child in value.values():
            yield from references(child, contract)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from references(child, contract)
    elif isinstance(value, str):
        if value in contract:
            yield value
        elif '/' in value and '\n' not in value:
            try:
                path = str(Path(value).resolve())
            except (OSError, ValueError):
                return
            if path in contract:
                yield path


def json_dependencies(path, contract):
    data = read_bound_json(path)
    _walk(data)
    return tuple(references(data, contract))


def bind(spec, input_facts, layer, contract, verified, binding, *, dependencies=json_dependencies):
    """Populate a binding (including the reads preceding any input error)."""
    def visit(paths):
        for path in paths:
            if path in binding.closure:
                continue
            expected = contract[path]
            matches = verified.verify(path, expected) if verified is not None else digest(path) == expected
            if not matches:
                raise Unscorable('Frozen candidate input changed: ' + path,
                                 'artifact_hash_mismatch', {'path': path})
            binding.closure[path] = expected
            if Path(path).suffix == '.json':
                visit(dependencies(path, contract))

    if not spec or spec.get('error'):
        raise Unscorable('Missing prepared ' + layer + ' layer: ' + str((spec or {}).get('error', '')),
                         'missing_layer')
    with read_guard(contract, canonical=True) as opened:
        try:
            visit(references(spec, contract))
            if input_facts:
                visit(references(input_facts, contract))
            if layer == 'isa':
                for record in spec.get('kernels', []):
                    if record.get('amdgcn'):
                        for name in ('kernel.py', 'kernel.source'):
                            visit(references(str(Path(record['amdgcn']).parent / name), contract))
        finally:
            binding.opened.update(opened)
