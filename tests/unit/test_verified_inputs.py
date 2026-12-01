"""Verified bytes can replace repeated I/O, not the per-candidate firewall."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cost_model_ttgir.inputs import InputError, read_guard
from cost_model_ttgir.storage import VerifiedInputs, digest, read_bound_json, read_json, read_text


class ImmutableInputs(unittest.TestCase):
    def test_validation_and_consumption_use_the_same_bytes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            original = b'{\r\n"target": 59\r\n}\r\n'
            path.write_bytes(original)
            expected = hashlib.sha256(original).hexdigest()
            snapshot = VerifiedInputs()
            with read_guard([path]) as opened:
                self.assertTrue(snapshot.verify(path, expected))
            self.assertEqual(opened, {str(path)})
            path.write_text('{"target":60}')
            with read_guard([path]) as opened, snapshot.activate():
                self.assertEqual(digest(path), expected)
                self.assertEqual(read_text(path), original.decode().replace('\r\n', '\n'))
                self.assertIs(read_bound_json(path), read_bound_json(path))
                self.assertEqual(read_bound_json(path), {'target': 59})
                read_json(path)['target'] = 96
                self.assertEqual(read_bound_json(path), {'target': 59})
            self.assertEqual(opened, {str(path)})
            with read_guard([path]):
                self.assertFalse(VerifiedInputs().verify(path, expected))
            self.assertEqual(read_json(path), {'target': 60})
            with read_guard([]), snapshot.activate():
                for fn in (read_bound_json, digest, read_text):
                    with self.assertRaises(InputError):
                        fn(path)
