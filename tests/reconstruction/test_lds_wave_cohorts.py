"""Raw primitive probes: no layout pool, timing labels, or backend input."""
import unittest

from cost_model_ttgir.models.lds_wave_cohorts import derive_wave_cohorts, matching_wave_cohort


def probe(waves, start, finish):
    for n, increment in ((8, start), (16, finish)):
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
