"""Check the exact deployed source/config/hardware-data identity before tests."""
import hashlib
import json
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve()
manifest = json.loads((root.parent / 'source-identity.json').read_text())
for name, expected in manifest.items():
    path = (root / name).resolve()
    if not path.is_relative_to(root.parent):
        raise ValueError('Source receipt escapes private snapshot')
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('Snapshot file changed: ' + name)
print(json.dumps({'verified_files': len(manifest), 'python': sys.version}))
