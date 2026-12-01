"""Same-Wave64 repeated lines retain normal VMEM RAW and separate service."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.source_access import bound_packets, price_paired_lines
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.models.memory_service import BackingCharge
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.memory_access import AccessPackets
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.vmem_line_burst import load_burst, paired_line_fill


def four_packets():
    atom = Expr.symbol('this-exact-runtime-predicate')
    out = []
    for group in range(2):
        points = tuple((0, (('row:' + str(group * 8 + row), 256),), 64*line + sector, atom)
                       for row in range(8) for line in range(4) for sector in (0, 32))
        out.extend(((16, points), (16, tuple((w, t, a + 16, p) for w,t,a,p in points))))
    return out


class ReadLineBurst(unittest.TestCase):
    def test_same_w64_matching_four_packets_pay_one_fill_per_line(self):
        packets = four_packets()
        self.assertEqual(paired_line_fill(packets, 64), 4096)
        self.assertEqual(paired_line_fill(packets, 16), 5120)
        self.assertIsNone(paired_line_fill(packets, 8))
        self.assertIsNone(paired_line_fill(packets[:2], 64))

    def test_rejects_different_predicates_missing_lane_or_shifted_geometry(self):
        for change in ('predicate', 'lane', 'offset', 'affine'):
            packets = four_packets()
            edits = list(packets[1][1])
            w, t, o, m = edits[0]
            if change == 'predicate':
                edits[0] = (w, t, o, Expr.symbol('different-ssa-value'))
            elif change == 'lane':
                edits.pop()
            elif change == 'offset':
                edits[0] = (w, t, o + 16, m)
            else:
                edits[0] = (w, (('row:else', 256),), o, m)
            packets[1] = (16, tuple(edits))
            self.assertIsNone(paired_line_fill(packets, 64), change)

    def test_equal_symbolic_masks_route_bytes_without_shortening_raw(self):
        op = SimpleNamespace(opcode='tt.load', attrs={}, results=[SimpleNamespace(typ=None)])
        example = AccessPackets('global_load', 16, tuple(four_packets()))
        plan = Plan(latency=120., lookups=[{'kind': 'vmem_load', 'primitive': 'global_load_dwordx4'}],
                    issue_packets=[{'vector_elements': 4}] * 4, geometry=[{'unknown_control': True}],
                    demand={'VMEM': 6., 'MEMORY_HBM': 8192.},
                    backing_charges=(BackingCharge('MEMORY_HBM', 8192),))
        def bound(n, op, scene, *_):
            return 'MEMORY_' + scene, float(n), {'physical_channel_lower_ticks': float(n)}
        cal = SimpleNamespace(memory_service_contract=SimpleNamespace(bound=bound))
        hw = SimpleNamespace(cal=cal, active_cus=1, layout=lambda _: SimpleNamespace(extent=lambda _: 16))
        with patch('cost_model_ttgir.core.source_access.bind_packets', return_value=example):
            witness, primitive = bound_packets(hw, op, plan, local_return=False, paired_reads=True,
                                                prime_stores=None, storage='global:input')
        self.assertEqual(witness, example)
        plan.access_packets = witness
        result = price_paired_lines(hw, plan, primitive)
        self.assertEqual(result.latency, plan.latency)
        self.assertEqual(result.backing_charges, (BackingCharge('MEMORY_HBM', 5120), BackingCharge('MEMORY_L2', 3072)))

    def test_real_sample_contract_and_mixed_wire_without_second_discount(self):
        data = Path(__file__).resolve().parents[2] / 'data/prepared/reference/ttgir/calibration/vmem_line_burst'
        hashes = {}
        digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertTrue(load_burst(data, {'gcnArchName':'gfx936'}, hashes, digest, ValueError))
        self.assertEqual(len(hashes), 4)
        self.assertFalse(load_burst(data, {'gcnArchName':'gfx942'}, {}, digest, ValueError))
        w = Wire(8192, 120., port_bytes=(('MEMORY_HBM', 5120), ('MEMORY_L2', 3072)))
        self.assertEqual(w.port('MEMORY_HBM'), Wire(5120, 120.))
        self.assertEqual(w.port('MEMORY_L2'), Wire(3072, 120.))
        self.assertIsNone(w.port('MEMORY_X'))
