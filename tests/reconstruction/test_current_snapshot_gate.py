"""Pure gate tests: no deployment, SSH, score engine or hardware work."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'reconstruction'))
from snapshot_source import epoch_name, live_scorers, receipt_id, source_receipt, verify_sources
from validation_gate import checked_pid


class CurrentSnapshotGateTests(unittest.TestCase):
    def test_snapshot_closure_includes_added_removed_and_changed_files(self):
        with TemporaryDirectory() as tmp:
            family = Path(tmp)
            root = family / 'cost_model'
            src = root / 'src'
            src.mkdir(parents=True)
            core, price = src / 'core.py', src / 'price.py'
            core.write_text('version = 55\n')
            price.write_text('interval = 3\n')
            parent = family / 'third_party' / 'hcu' / 'backend'
            parent.mkdir(parents=True)
            adapter = parent / 'adapter.py'
            adapter.write_text('layout = True\n')
            receipt = source_receipt(root)
            self.assertEqual(set(receipt), {'src/core.py', 'src/price.py', '../third_party/hcu/backend/adapter.py'})
            saved = family / 'source-identity.json'
            saved.write_text(json.dumps(receipt, indent=2))
            self.assertEqual(verify_sources(root, saved, receipt_id(receipt)), (3, receipt_id(receipt)))
            with self.assertRaisesRegex(ValueError, 'Remote receipt differs'):
                verify_sources(root, saved, 'a' * 64)
            cache = src / '__pycache__'
            cache.mkdir()
            (cache / 'core.pyc').write_bytes(b'ignored')
            self.assertEqual(verify_sources(root, saved)[0], 3)
            (src / 'new_module.py').write_text('new = True\n')
            core.write_text('version = 56\n')
            adapter.unlink()
            with self.assertRaisesRegex(ValueError, r'added=1.*removed=1.*changed=1'):
                verify_sources(root, saved)

    def test_guard_observes_exact_private_python_scoring_handle(self):
        with TemporaryDirectory() as tmp:
            proc = Path(tmp)
            namespace = Path('/work/private')
            leaf = 'trial/cost_model/tools/reconstruction/run55.py'
            argv = {1: ['/bin/python3', '-B', str(namespace / leaf)],
                    2: ['/bin/bash', '-c', 'python3 -B ' + str(namespace / leaf)],
                    3: ['python', '-B', '/unrelated/' + leaf], 4: []}
            for pid, args in argv.items():
                process = proc / str(pid)
                process.mkdir()
                (process / 'cmdline').write_bytes(('\0'.join(args) + '\0').encode())
            self.assertEqual(list(live_scorers(namespace, proc)), ['1'])

    def test_rejections_do_not_claim_to_have_launched(self):
        with self.assertRaisesRegex(RuntimeError, 'still running'):
            checked_pid(CompletedProcess([], 73, b'', b'A cost-model validation is still running'))
        with self.assertRaisesRegex(RuntimeError, r'126.*OCI failure'):
            checked_pid(CompletedProcess([], 126, b'OCI failure', b''))
        with self.assertRaisesRegex(RuntimeError, 'did not acknowledge'):
            checked_pid(CompletedProcess([], 0, b'no PID', b''))
        self.assertEqual(checked_pid(CompletedProcess([], 0, b'{"verified_files":2}\nvalidation_pid=42\n', b'')), 42)
        for invalid in ('cost-reconstruction-', 'cost-reconstruction-../old', 'cost-reconstruction-a\n'):
            with self.assertRaises(ValueError):
                epoch_name(invalid)
