import json
from pathlib import Path
import sys
import unittest
from cost_model_mix import _resources as resources


class ResourceBundleTests(unittest.TestCase):
    def test_complete_immutable_primitive_closure(self):
        result=resources.verify_bundle()
        self.assertEqual(result['upstream_commit'],'2821c1fc2c9e52bdb26ed53c51fcd9ad5d9b832a')
        manifest=json.loads(resources.MANIFEST.read_text())
        self.assertFalse(manifest['operator_timing_assets_copied'])
        paths=[row['path'] for row in manifest['files']]
        self.assertGreater(len([p for p in paths if p.endswith('.s')]),0)
        self.assertEqual(len([p for p in paths if p.startswith('_assets/data/microbench/') and p.endswith('.csv')]),18)
        self.assertFalse(any('/predictions/' in p or '/experiments/' in p or '/pools/' in p for p in paths))

    def test_historical_resources_never_fall_back(self):
        path=resources.resource_path('/home/li/dcu/cost-model-mix/not-a-resource.json')
        self.assertEqual(path,resources.ASSET_ROOT/'not-a-resource.json')
        self.assertFalse(path.exists())
        self.assertEqual(resources.resource_path('/home/li/dcu/cost-model-mix-other/x'),Path('/home/li/dcu/cost-model-mix-other/x'))

    def test_portable_and_historical_calibration_config(self):
        expected=str(resources.ASSET_ROOT/'data/microbench/gfx936')
        for value in ('@bundled','/home/li/dcu/microbench-v2/results/gfx936'):
            self.assertEqual(resources.prediction_config({'calibration_root':value})['calibration_root'],expected)

    def test_primitive_data_bytes_preserved(self):
        from cost_model_mix.storage import digest
        for layer in ('ttgir','isa'):
            self.assertTrue((resources.reference_root(layer)/'calibration/hardware_profile.json').is_file())
        manifest=json.loads(resources.MANIFEST.read_text())
        for row in manifest['files']:
            if row['path'].startswith('_assets/'):
                self.assertEqual(digest(resources.PACKAGE_ROOT/row['path']),row['sha256'])
