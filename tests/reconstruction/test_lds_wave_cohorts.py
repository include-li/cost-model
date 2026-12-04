"""Raw primitive probes: no layout pool, timing labels, or backend input."""
import unittest
from types import SimpleNamespace

from cost_model_ttgir.models.lds_wave_cohorts import derive_wave_cohorts, matching_wave_cohort
from cost_model_ttgir.models.ttgir.lds_broadcast_calibration import apply_conflicted_b128_price
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


def probe(waves, start, finish, short=()):
    for n, increment in (*short, (8, start), (16, finish)):
        for w in range(waves):
            for mode in ('control', 'test'):
                yield dict(N=n, waves=waves, wave=w, mode=mode,
                           completion={'count': 48, 'median': 42. + (increment if mode == 'test' else 0.)})


class ConcurrentLDS(unittest.TestCase):
    def evidence(self):
        return {'complete': True, 'operator_timings_read': False, 'ops': [
            {'verified': True, 'opcode': 'ds_read_b64', 'nominal_bank_degree': 1,
             'statistics': [*probe(1, 96, 192), *probe(4, 156, 312), *probe(8, 276, 560)]},
            {'verified': True, 'opcode': 'ds_read_b64', 'nominal_bank_degree': 4,
             'statistics': [*probe(1, 164, 332), *probe(4, 540, 1076)]},
        ]}

    def test_summed_isolated_wave_work_is_not_measured_cu_work(self):
        profiles = derive_wave_cohorts(self.evidence())
        c = profiles['ds_read_b64', 1]
        self.assertEqual(c.points, ((1, 12.), (4, 19.5), (8, 35.5)))
        self.assertEqual(c.service_ratio(1), 1)
        self.assertAlmostEqual(c.service_ratio(4) * 4 * 12., 19.5)
        self.assertAlmostEqual(c.service_ratio(2) * 2 * 12., 14.5)
        self.assertEqual(c.service_ratio(16), c.service_ratio(8))
        self.assertGreater(profiles['ds_read_b64', 4].service_ratio(4), c.service_ratio(4))

    def test_only_verified_full_homogeneous_phases_receive_credit(self):
        d = self.evidence()
        profiles = derive_wave_cohorts(d)
        def match(phases): return matching_wave_cohort(profiles, 'ds_read_b64', phases, 4)
        self.assertIsNotNone(match((1, 1, 1, 1)))
        self.assertEqual(match((3, 3, 3, 3))['anchor_bank_degree'], 4)
        for phase in ((), (0, 1), (1, 4), (16, 16)):
            self.assertIsNone(match(phase))
        d['operator_timings_read'] = True
        self.assertEqual(derive_wave_cohorts(d), {})

    def test_missing_wave_does_not_make_a_concurrency_point(self):
        d = self.evidence()
        d['ops'][0]['statistics'].pop(6)
        self.assertNotIn(('ds_read_b64', 1), derive_wave_cohorts(d))

    def test_short_b128_preserves_the_measured_completion_and_enqueue_work(self):
        evidence = self.evidence()
        evidence['ops'].append({
            'verified': True, 'opcode': 'ds_read_b128', 'nominal_bank_degree': 2,
            'statistics': [*probe(1, 200, 408, ((1, 28), (2, 48), (4, 96))),
                           *probe(4, 568, 1164, ((1, 64), (2, 132), (4, 276)))],
        })
        curves = derive_wave_cohorts(evidence)
        profile = curves['ds_read_b128', 2]
        self.assertEqual(profile.short_read(2), (40., 76., 156.))
        self.assertIsNone(profile.short_read(8))
        cal = SimpleNamespace(source_lds_short_read=lambda op, degree: curves.get((op, degree)))
        plan = Plan(demand={'LGKM': 16., 'LDS_MEMORY': 170.},
                    issue_demand={'LGKM': 16., 'LDS_MEMORY': 170.})
        self.assertTrue(apply_conflicted_b128_price(cal, plan, 2, 2, 4))
        self.assertEqual(plan.demand['LGKM'], 16.)
        self.assertEqual(plan.demand['LDS_MEMORY'] + plan.lds_completion_tail, 156.)
        self.assertEqual(plan.latency, 96.)
