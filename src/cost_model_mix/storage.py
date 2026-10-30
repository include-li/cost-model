"""Shared byte identity and atomic output primitives (no benchmark dependency)."""
from pathlib import Path
import hashlib, json, os, tempfile
from ._resources import resource_path, relocate_data

def digest(path):
    h = hashlib.sha256()
    with resource_path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''): h.update(block)
    return h.hexdigest()

def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def read_json(path): return relocate_data(json.loads(resource_path(path).read_text()))

def write_json(path, value):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + '.', dir=p.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(value, f, indent=2, sort_keys=True, allow_nan=False); f.write('\n')
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
