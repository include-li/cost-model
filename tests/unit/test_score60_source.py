"""Prove the supplement caller is extracted from source, not invented grid IR."""
import importlib.util
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('score60_prepare',ROOT/'tools/prepare_score60_pool.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class Score60SourceTests(unittest.TestCase):
    def test_source_grid_and_static_family(self):
        layout={'size_per_thread':[1,1],'threads_per_warp':[1,64],'warps_per_cta':[1,4],'order':[1,0]}
        launch,bindings=module.shape_caller((ROOT/'experiments/score60/gluon_affine60.py').read_text(),layout,[256,4096])
        self.assertEqual(launch['grid'],[4,64]);self.assertEqual(launch['kernel_symbol'],'affine2d')
        self.assertEqual(launch['argument_formals'],['X','Y','M','N','S0','S1','T0','W0'])
    def test_unproven_shape_rejected(self):
        layout={'size_per_thread':[1,1],'threads_per_warp':[1,64],'warps_per_cta':[1,4],'order':[1,0]}
        with self.assertRaises(ValueError):module.shape_caller((ROOT/'experiments/score60/gluon_affine60.py').read_text(),layout,[128,4096])

class FinalCenterSourceTests(unittest.TestCase):
    def test_second_and_last_fixed_operator_is_extracted_from_its_own_ast(self):
        layout={'size_per_thread':[1,1],'threads_per_warp':[1,64],'warps_per_cta':[1,4],'order':[1,0]}
        launch,bindings=module.shape_caller((ROOT/'experiments/score60/gluon_center60.py').read_text(),layout,[1024,1024])
        self.assertEqual(launch['grid'],[256]);self.assertEqual(launch['kernel_symbol'],'center2d')
        self.assertEqual(launch['argument_formals'],['X','Y','M','N','S0','S1','T0','W0'])
