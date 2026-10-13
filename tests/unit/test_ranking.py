import unittest
from cost_model_mix.ranking import derive,cycles

def edge(a,b,r='left_better'):return {'left':a,'right':b,'relation':r}

class RankingTests(unittest.TestCase):
    def test_partial_order_not_tie(self):
        r=derive(['a','b','c'],[edge('a','c'),edge('b','c'),edge('a','b','insufficient_evidence')])
        self.assertEqual(r['best_candidate_set'],['a','b']);self.assertTrue(r['partial_order']['same_level_does_not_mean_tied'])
        self.assertEqual(r['indistinguishable_pairs'],[])
    def test_explicit_tie_separate(self):
        r=derive(['a','b'],[edge('a','b','indistinguishable')]);self.assertEqual(r['indistinguishable_pairs'],[['a','b']])
    def test_cycle_does_not_choose_arbitrary_winner(self):
        edges=[edge('a','b'),edge('b','c'),edge('c','a')]
        self.assertEqual(cycles(['a','b','c'],edges),[['a','b','c']]);self.assertEqual(derive(['a','b','c'],edges)['best_candidate_set'],['a','b','c'])
    def test_strict_evidence_winner(self):
        r=derive(['a','b','c'],[edge('a','b'),edge('a','c'),edge('b','c')]);self.assertEqual(r['best_candidate_set'],['a'])
    def test_right_better_orientation(self):self.assertEqual(derive(['a','b'],[edge('a','b','right_better')])['best_candidate_set'],['b'])
    def test_no_cross_edge_cost_accumulation(self):
        r=derive(['a','b','c'],[edge('a','b'),edge('b','c')]);self.assertNotIn('scores',r)
