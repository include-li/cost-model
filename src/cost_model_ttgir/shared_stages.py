"""Private request-scoped, bounded cross-process stage single-flight store.

Only infrastructure I/O suspends the candidate-file audit. The computation is
ALWAYS called with its original read guard active; unknown candidate reads are
not authorized by the existence of this store. Payloads are trusted private
process output, never request-supplied pickle files.
"""
from contextlib import contextmanager
from pathlib import Path
import fcntl
import hashlib
import json
import os
import pickle
import stat
import zlib


@contextmanager
def infrastructure_io():
    from .inputs import _state
    token = _state.set(None)
    try: yield
    finally: _state.reset(token)


class SharedStageStore:
    def __init__(self, root, max_bytes=1 << 30, max_entry_bytes=8 << 20):
        self.root = Path(root)
        self.max_bytes = max_bytes
        self.max_entry_bytes = max_entry_bytes
        with infrastructure_io():
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            st = self.root.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise ValueError('Stage store must be an owned private directory')
    def _open(self, path, flags):
        return os.open(path, flags | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    def resolve(self, key, compute_entry):
        if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
            raise ValueError('Invalid exact stage identity')
        path = self.root/(key+'.stage')
        with infrastructure_io():
            # An expensive miss holds this lock through computation. Distinct
            # stages must not serialize just because their digests share a byte.
            fd = self._open(self.root/(key+'.lock'), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with infrastructure_io():
                try:
                    with os.fdopen(self._open(path, os.O_RDONLY), 'rb') as stream: data = stream.read(self.max_entry_bytes + 65)
                except FileNotFoundError: data = None
                if data is not None:
                    if len(data) < 65 or hashlib.sha256(data[65:]).hexdigest().encode() != data[:64]:
                        raise ValueError('Shared stage payload integrity failure')
                    decompressor = zlib.decompressobj()
                    payload = decompressor.decompress(data[65:], self.max_entry_bytes + 1)
                    if not decompressor.eof or len(payload) > self.max_entry_bytes:
                        raise ValueError('Oversized or incomplete shared stage payload')
                    entry = pickle.loads(payload)
                    return entry, payload, True
            # Do NOT execute this callback in infrastructure_io.
            entry = compute_entry()
            payload = pickle.dumps(entry, protocol=5)
            if len(payload) <= self.max_entry_bytes:
                packed = zlib.compress(payload, 1)
                # Deflate may expand an incompressible small payload. Never
                # write a frame larger than our own bounded reader accepts.
                if len(packed) > self.max_entry_bytes: return entry, payload, False
                data = hashlib.sha256(packed).hexdigest().encode()+b'\n'+packed
                with infrastructure_io():
                    ledger_fd = self._open(self.root/'ledger.lock', os.O_CREAT | os.O_RDWR)
                    try:
                        fcntl.flock(ledger_fd, fcntl.LOCK_EX)
                        ledger_path = self.root/'ledger.json'
                        ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
                        # Refuse additional entries once the bounded request store
                        # is full. No deletion races, no unbounded disk footprint.
                        if len(ledger) < 2048 and sum(ledger.values()) + len(data) <= self.max_bytes:
                            tmp = path.with_suffix('.'+str(os.getpid())+'.tmp')
                            try:
                                with os.fdopen(self._open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY), 'wb') as stream: stream.write(data)
                                # Reserve space atomically before publication. A terminated
                                # producer can leave a reservation, not a torn ledger or
                                # an unaccounted published stage.
                                ledger[key] = len(data)
                                reservation = tmp.with_suffix('.ledger-tmp')
                                try:
                                    reservation.write_text(json.dumps(ledger, separators=(',', ':')))
                                    reservation.replace(ledger_path)
                                finally:
                                    reservation.unlink(missing_ok=True)
                                tmp.replace(path)
                            finally:
                                if tmp.exists(): tmp.unlink()
                    finally: os.close(ledger_fd)
            return entry, payload, False
        finally:
            os.close(fd)
