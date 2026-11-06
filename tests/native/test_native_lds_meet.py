import random
import unittest
from cost_model_mix.models.native.native_lds import IntegerSlice


class IntegerMeetProperties(unittest.TestCase):
    def test_missing_predecessor_fact_and_unknown_are_conservative(self):
        h=IntegerSlice(4)
        self.assertEqual(h.join([{'v0':(1,2,None,4)},{}]),{})
        self.assertEqual(h.join([{'v0':h.unknown}]),{})
        self.assertEqual(h.join([{'v0':(1,2,None,4)},{'v0':(1,3,None,4)}]),{'v0':(1,None,None,4)})

    def test_meet_retains_exactly_the_facts_agreed_by_all_paths(self):
        rng=random.Random(51);h=IntegerSlice(128)
        for _ in range(20):
            states=[]
            for _ in range(3):
                states.append({r:tuple(rng.choice([None,0,1,2]) for _ in range(128)) for r in ('v0','s0','exec') if rng.random()>0.1})
            actual=h.join(states)
            for reg in ('v0','s0','exec'):
                for lane in range(128):
                    facts=[state.get(reg,h.unknown)[lane] for state in states]
                    agreed=facts[0] if len(set(facts))==1 else None
                    self.assertEqual(actual.get(reg,h.unknown)[lane],agreed)
