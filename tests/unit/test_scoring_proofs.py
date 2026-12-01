import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from cost_model_ttgir.launch_projection import validate_ttgir_launch_projection


class SourceLaunchProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        files = {}
        for name in ('source', 'producer', 'ttgir', 'projection_producer'):
            p = root / name
            p.write_text(name)
            files[name] = str(p)
        self.files = files
        sha = lambda k: hashlib.sha256(Path(files[k]).read_bytes()).hexdigest()
        self.ir = {'dialect': 'source_launch_geometry.v1',
            'scope': 'single_native_launch_extent_not_full_callgraph',
            'handwritten_callgraph': False, 'operator_timing_used': False,
            'gpu_body_execution': False, 'tensor_values_available': False,
            'source': files['source'], 'source_sha256': sha('source'),
            'producer': files['producer'], 'producer_sha256': sha('producer'),
            'scalar_ssa_slice': [{'source_expression': '(rows,)'}],
            'source_callback_proof': {'source_entry': 'launch'},
            'input_bindings': {'cfg': {'rows': 5}},
            'native_artifact_sha256': {'ttgir': sha('ttgir')},
            'ttgir_projection': {'producer': files['projection_producer'],
                'producer_sha256': sha('projection_producer'),
                'backend_payloads_available_to_predictor': False, 'operator_measurements_read': False},
            'operations': [{'op': 'gpu.launch', 'kernel_symbol': 'affine', 'grid': [5], 'ordinal': 0}],
            'launches': [0]}
        self.record = {'ttgir': files['ttgir']}

    def validate(self, ir=None):
        return validate_ttgir_launch_projection(ir or self.ir, [self.record], {'sizes': {'rows': 5}}, 'affine_123')

    def test_valid_existing_dialect_without_native_payloads(self):
        self.assertIsNone(self.validate())
        self.assertEqual(self.ir['dialect'], 'source_launch_geometry.v1')

    def test_timing_and_tensor_execution_are_never_accepted(self):
        for key in ('operator_timing_used', 'tensor_values_available', 'gpu_body_execution', 'handwritten_callgraph'):
            ir = copy.deepcopy(self.ir); ir[key] = True
            self.assertIsNotNone(self.validate(ir))

    def test_provenance_tamper_and_ttgir_tamper(self):
        for key in ('source', 'producer', 'ttgir', 'projection_producer'):
            p = Path(self.files[key]); original = p.read_text(); p.write_text('tampered')
            self.assertIsNotNone(self.validate()); p.write_text(original)

    def test_grid_symbol_instance_and_stage_coverage(self):
        mutations = [lambda x: x['operations'][0].update(grid=[True]),
            lambda x: x['operations'][0].update(kernel_symbol='unrelated'),
            lambda x: x['input_bindings']['cfg'].update(rows=6),
            lambda x: x.update(launches=[]),
            lambda x: x['operations'].append({'op': 'host.opaque_gpu_effect'})]
        for mutate in mutations:
            ir = copy.deepcopy(self.ir); mutate(ir); self.assertIsNotNone(self.validate(ir))

    def test_unknown_control_and_omitted_work_not_silently_summed(self):
        ir = copy.deepcopy(self.ir); ir['source_callback_proof']['control_guards'] = ['dynamic_flag']
        self.assertIsNotNone(self.validate(ir))
        ir = copy.deepcopy(self.ir); ir['automatic_scope_projection'] = {'serial_default_stream_required': True}
        self.assertIsNotNone(self.validate(ir))




if __name__ == '__main__':
    unittest.main()
