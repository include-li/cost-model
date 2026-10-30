import unittest
from cost_model_mix.benchmark.selection_evaluate import calibration_identity
from cost_model_mix.storage import identity

class CompactCalibrationIdentityTests(unittest.TestCase):
    def test_full_and_minimal_bind_exactly_the_same_assets(self):
        hashes={'ttgir':{'a':'sha'},'isa':{'b':'other'}}
        self.assertEqual(calibration_identity({'calibration_hashes':hashes}),calibration_identity({'calibration_identity':identity(hashes)}))
        self.assertEqual(calibration_identity({'calibration_hashes':hashes,'calibration_identity':identity(hashes)}),identity(hashes))
    def test_missing_empty_and_conflicting_bindings_do_not_pass(self):
        for d in ({},{'calibration_hashes':{}},{'calibration_identity':identity({})},{'calibration_identity':'invalid'}):self.assertIsNone(calibration_identity(d))
        with self.assertRaises(ValueError):calibration_identity({'calibration_hashes':{'a':'b'},'calibration_identity':'0'*64})
