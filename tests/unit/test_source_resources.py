from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cost_model_ttgir import _resources as resources


class SourceResourceTests(unittest.TestCase):
    def test_source_tree_contains_calibration_proofs(self):
        self.assertEqual(len(list((resources.ROOT/'data/microbench/gfx936').rglob('*.csv'))),18)
        self.assertGreater(len(list(resources.primitive_root().rglob('*.s'))),0)
        for root in (resources.reference_root(), resources.primitive_root()):
            self.assertTrue((root/'calibration/hardware_profile.json').is_file())
        self.assertFalse((resources.PACKAGE_ROOT/'_assets').exists())

    def test_historical_resources_never_fall_back(self):
        path=resources.resource_path('/home/li/dcu/cost-model-mix/not-a-resource.json')
        self.assertEqual(path, Path('/home/li/dcu/cost-model-mix/not-a-resource.json'))
        self.assertFalse(path.exists())
        self.assertEqual(resources.resource_path('/home/li/dcu/cost-model-mix-other/x'),Path('/home/li/dcu/cost-model-mix-other/x'))

    def test_relative_and_historical_calibration_config(self):
        expected=str(resources.ROOT/'data/microbench/gfx936')
        for value in ('data/microbench/gfx936','/home/li/dcu/microbench-v2/results/gfx936'):
            self.assertEqual(resources.prediction_config({'calibration_root':value})['calibration_root'],expected)

    def test_content_identity_detects_edits_without_generated_manifests(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);package=root/'src/cost_model_ttgir';package.mkdir(parents=True)
            (package/'__init__.py').write_text('# code\n')
            (root/'configs').mkdir();(root/'configs/ttgir-ranking-v1.json').write_text('{"prediction": {"calibration_root": "data/microbench/gfx936"}}')
            (root/'data/prepared/reference/ttgir').mkdir(parents=True)
            (root/'data/prepared/reference/primitive').mkdir()
            primitive=root/'data/microbench/gfx936';primitive.mkdir(parents=True)
            table=primitive/'prices.csv';table.write_text('cost\n1\n')
            try:
                with patch.object(resources,'ROOT',root),patch.object(resources,'PACKAGE_ROOT',package):
                    resources.model_identity.cache_clear();before=resources.model_identity()
                    (root/'experiments').mkdir();(root/'experiments/not-model.txt').write_text('unrelated')
                    resources.model_identity.cache_clear();self.assertEqual(before,resources.model_identity())
                    table.write_text('cost\n2\n');resources.model_identity.cache_clear()
                    self.assertNotEqual(before,resources.model_identity())
            finally:resources.model_identity.cache_clear()

    def test_code_inventory_is_local_analyzer_code(self):
        paths=list(resources.code_files())
        self.assertTrue(any(p.name=='api.py' for p in paths))
        self.assertTrue(all(p.is_relative_to(resources.PACKAGE_ROOT) for p in paths))
        self.assertFalse(any(p.is_relative_to(resources.reference_root()) for p in paths))
