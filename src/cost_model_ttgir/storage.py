"""Shared byte identity and atomic output primitives (no benchmark dependency)."""
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib, io, json, os, tempfile
from ._resources import resource_path, relocate_data

_verified = ContextVar('cost_model_verified_inputs', default=None)


class VerifiedInputs:
    """One candidate's checked bytes, never a promise that a path stays stable."""
    def __init__(self):
        self.files = {}
        self.json = {}

    def verify(self, path, expected):
        p = resource_path(path).resolve()
        # Other proof files are only hashed by the TTGIR scorer, not parsed.
        data = p.read_bytes() if p.suffix in ('.json', '.ttgir', '.mlir') else None
        actual = hashlib.sha256(data).hexdigest() if data is not None else digest(p)
        if actual != expected:
            return False
        self.files[p] = actual, data
        return True

    def contents(self, data):
        return data

    def parsed_json(self, path):
        if path not in self.json:
            self.json[path] = read_json(path)
        return self.json[path]

    @contextmanager
    def activate(self):
        token = _verified.set(self)
        try:
            yield
        finally:
            _verified.reset(token)


def _verified_entry(path):
    snapshot = _verified.get()
    if snapshot is not None:
        canonical = path.resolve()
        entry = snapshot.files.get(canonical)
        if entry is not None:
            # Serving from memory must not widen the current read guard or
            # omit the path from its receipt.
            from .inputs import record_read
            record_read(canonical)
            return canonical, entry
    return path, None


def artifact_bytes(path):
    """Return the raw bytes and their digest from the same read."""
    p, entry = _verified_entry(resource_path(path))
    if entry is not None and entry[1] is not None:
        return entry[0], _verified.get().contents(entry[1])
    data = p.read_bytes()
    return hashlib.sha256(data).hexdigest(), data


def digest(path):
    p, entry = _verified_entry(resource_path(path))
    if entry is not None:
        return entry[0]
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''): h.update(block)
    return h.hexdigest()

def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def read_text(path):
    p, entry = _verified_entry(resource_path(path))
    if entry is not None and entry[1] is not None:
        with io.TextIOWrapper(io.BytesIO(_verified.get().contents(entry[1])), newline=None) as text:
            return text.read()  # Same encoding and newline handling as Path.read_text.
    return p.read_text()


def read_json(path):
    return relocate_data(json.loads(read_text(path)))


def read_bound_json(path):
    """Read-only view for validators; callers that mutate use read_json()."""
    p, entry = _verified_entry(resource_path(path))
    if entry is None or entry[1] is None:
        return read_json(p)
    return _verified.get().parsed_json(p)

def write_json(path, value):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + '.', dir=p.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(value, f, indent=2, sort_keys=True, allow_nan=False); f.write('\n')
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
