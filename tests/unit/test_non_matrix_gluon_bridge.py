import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('non_matrix_bridge',ROOT/'experiments/score60/non_matrix_gluon_bridge.py')
bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)

class NonMatrixBridgeTests(unittest.TestCase):
    def test_only_missing_names_installed_and_true_matrix_layouts_refused(self):
        existing=object(); namespace=SimpleNamespace(DistributedLayout=object,HCUMFMALayout=existing)
        report=bridge.install(namespace)
        self.assertIs(namespace.HCUMFMALayout,existing)
        self.assertEqual(report['installed_missing_names'],['HCUWMMALayout'])
        with self.assertRaises(RuntimeError):namespace.HCUWMMALayout(1,False,[4,1],[16,16,16])
        self.assertFalse(report['compiler_files_modified'])
        self.assertEqual(bridge.install(namespace)['installed_missing_names'],[])
    def test_blocked_and_slice_with_ordinary_native_alu_are_unchanged(self):
        bridge.verify_non_matrix_artifacts('#b=#ttg.blocked<{sizePerThread=[1,1]}>\n#s=#ttg.slice<{dim=0,parent=#b}>','v_add_f32 v0,v1,v2\n')
    def test_any_actual_matrix_encoding_or_native_instruction_is_rejected(self):
        for tt,assembly in [('#x=#ttg.amd_mfma<{}>',''),('tt.dot %a, %b',''),('', 'v_mfma_f32_16x16x16f16 v0,v1,v2,v3')]:
            with self.assertRaises(ValueError):bridge.verify_non_matrix_artifacts(tt,assembly)
