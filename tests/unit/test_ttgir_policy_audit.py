import importlib.util
from pathlib import Path
import tempfile
import unittest

from cost_model_mix.storage import digest, identity, write_json
from test_isa_verdict_contract import Harness, request

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('ttgir_policy_audit', ROOT / 'tools/audit_ttgir_policy.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class NativePolicyAuditTests(unittest.TestCase):
    def fixture(self, root, raw='candidate_better'):
        req = request()
        path = root / 'request.json'
        write_json(path, req)
        pool_path = root / 'pool.json'
        write_json(pool_path, {'groups': [{'status': 'ready', 'id': req['id'],
                                         'request': str(path), 'request_sha256': digest(path)}]})
        p = Harness()
        p.models['ttgir'].result = raw
        hashes = {}
        for mode in ('reference-ttgir', 'ttgir-only', 'mix'):
            path = root / 'predictions' / mode / (req['id'] + '.json')
            write_json(path, p.predict(req, mode))
            hashes[str(path)] = digest(path)
        manifest = {'status': 'finished', 'mutated_files': [], 'pool': str(pool_path),
                    'pool_sha256': digest(pool_path), 'prediction_hashes': hashes,
                    'configuration': {'prediction': {'ttgir_verdict_policy': 'native'}}}
        write_json(root / 'run_manifest.json', manifest)
        return root / 'predictions/mix' / (req['id'] + '.json'), manifest

    def rewrite(self, root, path, manifest, change):
        from cost_model_mix.storage import read_json
        prediction = read_json(path)
        change(prediction['pairwise_relations'][0])
        write_json(path, prediction)
        manifest['prediction_hashes'][str(path)] = digest(path)
        write_json(root / 'run_manifest.json', manifest)

    def test_direct_fidelity_passes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root)
            report = module.audit(root, root / 'audit.json')
            self.assertEqual(report['status'], 'passed')
            self.assertEqual(report['mix_direct_comparisons'], 1)
            self.assertEqual(report['native_traces_checked'], 2)

    def test_native_refusal_fallback_passes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root, 'requires_isa')
            report = module.audit(root, root / 'audit.json')
            self.assertEqual(report['status'], 'passed')
            self.assertEqual(report['mix_isa_comparisons'], 1)

    def test_changed_raw_evidence_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path, manifest = self.fixture(root)
            self.rewrite(root, path, manifest,
                         lambda row: row['traces'][0]['evidence'].update(delta_cost=-99.))
            report = module.audit(root, root / 'audit.json')
            self.assertEqual(report['status'], 'failed')

    def test_auxiliary_gate_cannot_be_hidden_in_native_trace(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path, manifest = self.fixture(root)
            self.rewrite(root, path, manifest,
                         lambda row: row['traces'][0].update(bounds={'difference_interval': [-1, 1]}))
            self.assertEqual(module.audit(root, root / 'audit.json')['status'], 'failed')

    def test_unsupported_direct_termination_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path, manifest = self.fixture(root, 'indistinguishable')
            self.rewrite(root, path, manifest,
                         lambda row: row.update(decided_by='ttgir', relation='indistinguishable',
                                                traces=row['traces'][:1]))
            self.assertEqual(module.audit(root, root / 'audit.json')['status'], 'failed')

    def test_unfrozen_prediction_mutation_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path, manifest = self.fixture(root)
            path.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'Frozen prediction changed'):
                module.audit(root, root / 'audit.json')
