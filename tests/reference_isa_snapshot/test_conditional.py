import unittest
from cost_model_mix.models.isa_reference.conditional import stream_conditions
class ConditionalStreamTests(unittest.TestCase):
    def test_latency_vs_service_crossover_is_hardware_algebra(self):
        c=stream_conditions(-20,4);self.assertEqual(c['symbolic_delta']['crossover_stream_length'],6);self.assertEqual([b['result'] for b in c['branches']],['candidate_better','indistinguishable','baseline_better'])
    def test_reverse_crossover(self):
        c=stream_conditions(20,-4);self.assertEqual([b['result'] for b in c['branches']],['baseline_better','indistinguishable','candidate_better'])
    def test_no_fake_threshold_for_same_sign(self):
        c=stream_conditions(-20,-4);self.assertIsNone(c['symbolic_delta']['crossover_stream_length']);self.assertEqual(c['branches'][0]['result'],'candidate_better')
    def test_context_domain_is_not_silently_extrapolated(self):
        c=stream_conditions(-4,4,valid_from=4);self.assertEqual(len(c['branches']),1);self.assertEqual(c['branches'][0]['condition'],'L >= 4')
