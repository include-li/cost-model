"""Bank-equivalent same-address pairs do not leak between opcode scene tables."""
import hashlib
from pathlib import Path
import unittest
from cost_model_ttgir.models.ttgir.lds_dual_calibration import load_b64_dual
from cost_model_ttgir.models.ttgir.ttgir_lds_dual import b64_bank_route, dual_store_opcode

PHASES=tuple(tuple(range(b,b+16)) for b in range(0,64,16))


class PhysicalDual(unittest.TestCase):
    def test_offsets_must_be_encodable_and_use_measured_spacing(self):
        self.assertEqual(dual_store_opcode(0,128),'ds_write2_b64')
        self.assertEqual(dual_store_opcode(512,4608),'ds_write2st64_b64')
        for a,b in ((0,8),(0,256),(2048,2176),(8,4104),(0,8192)):
            self.assertIsNone(dual_store_opcode(a,b))

    def test_full_bank_distribution_cannot_be_replaced_by_a_degree_two_wave(self):
        full=tuple(8192*w+256*(l//16)+16*(l%8)+8*((l//8)%2) for w in range(4) for l in range(64))
        half=tuple(8192*w+256*(l//16)+16*(l%8)+128*((l//8)%2) for w in range(4) for l in range(64))
        self.assertEqual(b64_bank_route(full,PHASES),1)
        self.assertEqual(b64_bank_route(half,PHASES),2)
        changed=half[:64]+tuple(a+8 for a in half[64:])
        self.assertIsNone(b64_bank_route(changed,PHASES))

    def test_use_raw_correctness_flags_and_verified_immediates(self):
        root=Path(__file__).resolve().parents[2]/'data/prepared/reference/ttgir/calibration/lds_dual_b64'
        rows=load_b64_dual(root,{'gcnArchName':'gfx936'},{},lambda p:hashlib.sha256(p.read_bytes()).hexdigest(),ValueError)
        self.assertEqual(set(rows),{('ds_write2_b64',1,128,2),('ds_write2_b64',1,128,4)})
        self.assertEqual(rows['ds_write2_b64',1,128,4].service_ticks,40.)
        self.assertEqual(rows['ds_write2_b64',1,128,4].tail_ticks,36.)
