"""Private, read-only snapshots for TTGIR request inputs and primitive prices.

Only the coordinator creates these files. Workers decode the declarations they
use and keep all mutable analysis state outside the mapped bytes.
"""
from collections import Counter
from collections.abc import Mapping
from contextlib import contextmanager
from copy import copy
from hashlib import sha256
import mmap
import os
from pathlib import Path
import pickle

from . import candidate_inputs
from ._resources import resource_path
from .inputs import record_read
from .storage import VerifiedInputs, identity


class _Pack:
    def __init__(self, stream):
        self.stream = stream

    def append(self, data):
        offset = self.stream.tell()
        self.stream.write(data)
        return offset, len(data)

    def dump(self, value):
        return self.append(pickle.dumps(value, protocol=5))

    def read(self, span):
        offset, length = span
        return os.pread(self.stream.fileno(), length, offset)


class _MappedPack:
    def __init__(self, mapping):
        self.mapping = mapping

    def read(self, span):
        offset, length = span
        return self.mapping[offset:offset + length]

    def load(self, span):
        return pickle.loads(self.read(span))


@contextmanager
def _open_snapshot(root):
    with (root / 'index').open('rb') as stream:
        index = pickle.load(stream)
    with (root / 'blocks').open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        yield index, _MappedPack(data)


def _save_index(root, index):
    with (root / 'index').open('wb') as stream:
        pickle.dump(index, stream, protocol=5)


class _FreezingInputs(VerifiedInputs):
    def __init__(self, pack):
        super().__init__()
        self.pack = pack
        self.blobs = {}
        self.checked = {}
        self.edges = {}

    def verify(self, path, expected):
        path = resource_path(path).resolve()
        record_read(path)
        if path not in self.checked:
            try:
                raw = path.read_bytes()
            except OSError as exc:
                self.checked[path] = exc
            else:
                actual = sha256(raw).hexdigest()
                if actual == expected:
                    if actual not in self.blobs:
                        self.blobs[actual] = self.pack.append(raw)
                    self.files[path] = actual, self.blobs[actual]
                self.checked[path] = actual
        actual = self.checked[path]
        if isinstance(actual, OSError):
            raise actual.with_traceback(None)
        return actual == expected

    def contents(self, span):
        return self.pack.read(span)

    def dependencies(self, path, contract):
        if path not in self.edges:
            self.edges[path] = candidate_inputs.json_dependencies(path, contract)
        return self.edges[path]


class _FrozenInputs(VerifiedInputs):
    def __init__(self, pack, files, parsed):
        super().__init__()
        self.files, self.pack, self.parsed = files, pack, parsed

    def contents(self, span):
        return self.pack.read(span)

    def parsed_json(self, path):
        if path not in self.json and path in self.parsed:
            self.json[path] = self.pack.load(self.parsed[path])
        return super().parsed_json(path)


def freeze_request(root, request, contract):
    """Return ordinal -> packed task; equal tasks share an offset, not an ID."""
    records = Counter()
    tasks = []
    shared_tasks = {}
    common = {key: request[key] for key in ('instance', 'input_facts') if key in request}
    with (root / 'blocks').open('w+b', buffering=0) as stream:
        # The writer also serves checked JSON to the closure walker, without
        # retaining a second copy of every TTGIR file in the coordinator.
        pack = _Pack(stream)
        inputs = _FreezingInputs(pack)
        with inputs.activate():
            for candidate in request['candidates']:
                spec = candidate['layers'].get('ttgir')
                binding = candidate_inputs.Binding({}, set())
                error = None
                try:
                    candidate_inputs.bind(spec, common.get('input_facts'), 'ttgir', contract, inputs, binding,
                                          dependencies=inputs.dependencies)
                except Exception as exc:
                    # Deliver this error only if selection reaches this ordinal.
                    error = exc
                key = identity((spec, binding.closure)) if error is None else None
                # All other score inputs (model identity, instance, output
                # policy) are constant within this request.
                if key is None or key not in shared_tasks:
                    task = pack.dump((spec, binding, error))
                    if key is not None:
                        shared_tasks[key] = task
                else:
                    task = shared_tasks[key]
                tasks.append(task)
                kernels = (spec or {}).get('kernels')
                if error is None and isinstance(kernels, (list, tuple)):
                    records.update(identity(record) for record in kernels if isinstance(record, dict))
        parsed = {path: pack.dump(obj) for path, obj in inputs.json.items()}
    repeated = frozenset(key for key, count in records.items() if count > 1)
    _save_index(root, (common, tasks, inputs.files, parsed, repeated))
    return tasks


@contextmanager
def open_request(root):
    with _open_snapshot(root) as (index, pack):
        common, tasks, files, parsed, repeated = index
        yield common, tasks, pack, _FrozenInputs(pack, files, parsed), repeated


class _Tables(Mapping):
    """An index into the shared primitive pack; decoded tables are worker-local."""
    def __init__(self, entries):
        self.entries = entries
        self.decoded = {}

    def __getitem__(self, name):
        if name not in self.decoded:
            self.decoded[name] = self.pack.load(self.entries[name])
        return self.decoded[name]

    def __iter__(self):
        return iter(self.entries)

    def __len__(self):
        return len(self.entries)


def _pack_tables(calibration, pack):
    private = copy(calibration)
    for key in ('_frozen_row_queries', 'primitive_prices', 'lookup_log'):
        if key in vars(private):
            setattr(private, key, [] if key == 'lookup_log' else {})
    if hasattr(private, 'tables'):
        private.tables = _Tables({name: pack.dump(rows) for name, rows in private.tables.items()})
    if hasattr(private, 'independent_calibration'):
        private.independent_calibration = _pack_tables(private.independent_calibration, pack)
    return private


def freeze_model(root, settings, calibration):
    from .models.ttgir.ttgir_atomic_contracts import TTGIRCalibrationView

    with (root / 'blocks').open('wb') as stream:
        pack = _Pack(stream)
        if isinstance(calibration, TTGIRCalibrationView):
            view = copy(calibration)
            view.base = _pack_tables(calibration.base, pack)
        else:
            view = _pack_tables(calibration, pack)
        state = pack.dump((settings, view))
    _save_index(root, state)


@contextmanager
def open_model(root):
    from .models.ttgir.ttgir_atomic_contracts import TTGIRCalibrationView

    with _open_snapshot(root) as (state, pack):
        settings, view = pack.load(state)
        calibration = view.base if isinstance(view, TTGIRCalibrationView) else view
        for raw in (calibration, getattr(calibration, 'independent_calibration', None)):
            if isinstance(getattr(raw, 'tables', None), _Tables):
                raw.tables.pack = pack
        yield settings, view
