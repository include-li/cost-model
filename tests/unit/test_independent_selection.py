import unittest
from collections import Counter

from cost_model_ttgir.inputs import validate_request
from cost_model_ttgir.selection import select


def request(n=3):
    return {'schema': 'ttgir-request.v1', 'id': 'pool', 'instance': {'sizes': {'N': 64}}, 'read_contract': {},
            'candidates': [{'id': str(i), 'layout_identity': str(i).zfill(4), 'ttgir': {}} for i in range(n)]}


def good(score, domain='common', **fields):
    return dict(status='scored', score=score, comparability_key=domain, **fields)


def bad(reason='missing'):
    return dict(status='unscorable', score=None, reason=reason)


class SelectionTests(unittest.TestCase):
    def test_scheduling_resolution_requires_both_lower_resources_and_a_complete_pool(self):
        def uncertain(score, hbm, issue, window):
            profile = dict(response_window_ticks=window, hbm_service_ticks=hbm, frontend_issue_ticks=issue)
            return good(score, stage_replay=[{'scheduling_comparison': profile}])

        rows = {'0': uncertain(100., 60., 50., 6.), '1': uncertain(105., 60., 40., 10.),
                '2': uncertain(108., 50., 40., 10.)}
        run = lambda: select(request(), lambda candidate: rows[candidate['id']])
        result = run()
        self.assertEqual(result['selected_candidate'], '2')
        self.assertEqual(result['candidate_scores']['2']['score'], 108.)
        self.assertEqual(result['scheduling_comparison']['nominal_best_candidates'], ['0'])
        rows['2'] = uncertain(108., 50., 40., 7.)
        self.assertEqual(run()['selected_candidate'], '0')
        rows.update({'1': bad(), '2': uncertain(108., 50., 40., 10.)})
        self.assertEqual(run()['selected_candidate'], '0')

    def test_point_score_only_and_exact_ties(self):
        req = request()
        req['candidates'][0]['layout_identity'] = 'last'
        rows = {'0': good(100., score_bounds={'lower': 20, 'upper': 100}),
                '1': good(100., score_bounds={'lower': 70, 'upper': 120}),
                '2': good(100.0000001, witness_scores={'only': 1.})}
        result = select(req, lambda candidate: rows[candidate['id']])
        self.assertEqual(result['best_candidate_set'], ['1', '0'])
        self.assertEqual(result['selected_candidate'], '1')
        self.assertEqual(result['ranking'], [['0', '1'], ['2']])

    def test_scoring_eligibility_is_not_reinterpreted_by_ranking(self):
        result = select(request(), lambda candidate: good(int(candidate['id']),
                        analysis_semantics={'unmatched_memory_service': True}))
        self.assertTrue(result['full_pool_optimality_supported'])
        self.assertFalse(result['not_proven_unique_winner'])

    def test_budget_limited_head_is_refined_at_the_affected_stage(self):
        stage = {'common_grid_service_ticks': 10.}
        fallback = dict(stage, device_budget_limited=True)
        rows = {'0': good(18., stage_replay=[stage, stage]),
                '1': good(13., stage_replay=[stage, fallback]),
                '2': good(15., stage_replay=[stage, stage])}
        calls = []

        def refine(candidate, stages):
            calls.append((candidate['id'], stages))
            return good(22., stage_replay=[stage, stage])

        result = select(request(), lambda candidate: rows[candidate['id']], refine=refine)
        self.assertEqual(calls, [('1', (1,))])
        self.assertEqual(result['selected_candidate'], '2')
        self.assertEqual(result['replay_refinement']['attempts'][0]['original_score'], 13.)
        self.assertTrue(result['full_pool_optimality_supported'])

    def test_unresolved_competitive_replay_does_not_choose_the_fallback(self):
        rows = {'0': good(18., stage_replay=[{}]),
                '1': good(13., stage_replay=[{'device_budget_limited': True}])}
        result = select(request(2), lambda candidate: rows[candidate['id']])
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(result['winner_scope'], 'unresolved_replay_precision')
        self.assertIn('1', result['unjudged_layouts'])
        rows['1']['score'] = 30.
        result = select(request(2), lambda candidate: rows[candidate['id']])
        self.assertEqual(result['selected_candidate'], '0')
        self.assertFalse(result['full_pool_optimality_supported'])

    def test_replay_refinement_has_a_pool_wide_stage_limit(self):
        fallback = {'device_budget_limited': True}
        result = select(request(8), lambda candidate: good(float(candidate['id']), stage_replay=[fallback]),
                        refine=lambda candidate, stages: good(20., stage_replay=[fallback]))
        self.assertEqual(len(result['replay_refinement']['attempts']), 4)
        self.assertIsNone(result['selected_candidate'])

    def test_residency_refinement_reuses_budget_and_preserves_nominal_scores(self):
        step = {'point_ticks': 12., 'residency': {'changes_launch_admission': True}, 'device_event_budget': 2**21}
        rows = {'0': good(12., stage_replay=[step]), '1': good(15., stage_replay=[{'point_ticks': 15.}])}
        calls = []

        def refine(candidate, replay, *, packed_stages):
            calls.append((candidate['id'], replay, packed_stages))
            return good(18., stage_replay=[{'point_ticks': 18.}])

        result = select(request(2), lambda candidate: rows[candidate['id']], refine=refine)
        self.assertEqual(calls, [('0', (0,), (0,))])
        self.assertEqual(result['candidate_scores']['0']['score'], 12.)
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(result['winner_scope'], 'unresolved_residency_scenario')

    def test_opaque_backing_scenario_can_withhold_rank_without_repricing(self):
        rows = {'0': good(80., stage_replay=[{'point_ticks': 80., 'opaque_traffic': {'proved_backing_score': 50.}}]),
                '1': good(79., stage_replay=[{'point_ticks': 79., 'opaque_traffic': {'proved_backing_score': 65.}}])}
        result = select(request(2), lambda candidate: rows[candidate['id']])
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(result['candidate_scores']['1']['score'], 79.)
        self.assertEqual(result['winner_scope'], 'unresolved_opaque_traffic')
        self.assertEqual(result['opaque_traffic_comparison']['proved_backing_leaders'], ['0'])
        rows['1']['stage_replay'][0]['opaque_traffic']['proved_backing_score'] = 45.
        result = select(request(2), lambda candidate: rows[candidate['id']])
        self.assertEqual(result['selected_candidate'], '1')
        self.assertFalse(result['full_pool_optimality_supported'])

    def test_domains_are_not_mixed(self):
        rows = {'0': good(1., 'one-launch'), '1': good(2., 'two-launches'), '2': bad()}
        result = select(request(), lambda candidate: rows[candidate['id']])
        self.assertIsNone(result['selected_candidate'])
        self.assertEqual(len(result['unjudged_layouts']), 3)
        self.assertEqual(result['unjudged_layouts']['0']['reason_code'], 'incomparable_domains')

    def test_137_distinct_candidates_without_pair_prediction_or_cap(self):
        req = request(137)
        validate_request(req, verify_hashes=False)
        counts = Counter()

        def score(candidate):
            cid = candidate['id']
            counts[cid] += 1
            return good(137 - int(cid))

        result = select(req, score)
        self.assertEqual(result['candidate_count'], 137)
        self.assertEqual(result['selected_candidate'], '136')
        self.assertEqual(result['analysis_counts']['score_requests'], 137)
        self.assertEqual(set(counts.values()), {1})
