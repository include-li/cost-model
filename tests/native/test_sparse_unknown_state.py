import unittest
from cost_model_mix.models.native.native_lds import IntegerSlice

class SparseUnknownStateTests(unittest.TestCase):
    def test_unknown_write_over_unknown_does_not_change_any_EXEC_scene(self):
        h=IntegerSlice(64)
        for mask in (0,(1<<64)-1,0x5555555555555555,None):
            state={'exec':(mask,)*64};before=dict(state)
            for dest in ('v0','s1','v[2:3]'):
                h.put(state,dest,h.unknown,vector=dest.startswith('v'))
                self.assertEqual(state,before)
    def test_unknown_write_still_kills_known_live_registers(self):
        h=IntegerSlice(64);state={'exec':((1<<64)-1,)*64,'v4':(3,)*64}
        h.put(state,'v4',h.unknown,vector=True);self.assertNotIn('v4',state)
        state={'exec':(0,)*64,'v4':(3,)*64};h.put(state,'v4',h.unknown,vector=True)
        self.assertEqual(state['v4'],(3,)*64)
