import unittest
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout


class NativeLoweringScopeTests(unittest.TestCase):
    def layout(self,shape,register,lane,warp=()):
        return LinearLayout((shape,),(tuple((v,) for v in register),tuple((v,) for v in lane),tuple((v,) for v in warp),()))

    def test_static_register_permutation_is_free(self):
        a=self.layout(256,[1,2],[4,8,16,32,64,128])
        b=self.layout(256,[2,1],[4,8,16,32,64,128])
        self.assertEqual(a.conversion_to(b)['kind'],'register')

    def test_lane_dependent_register_selection_is_not_a_static_permutation(self):
        a=self.layout(64,[1,2,4],[0,0,0,8,16,32])
        b=self.layout(64,[],[1,2,4,8,16,32])
        proof=a.conversion_to(b)
        self.assertEqual(proof['mathematical_reachability_kind'],'register')
        self.assertEqual(proof['kind'],'wave')
        self.assertFalse(proof['fixed_hardware_dimensions_identical']['lane'])

    def test_warp_dependent_register_selection_uses_native_shared_path(self):
        a=self.layout(128,[1,2,4,8,16,32,64],[0]*6,[0,0])
        b=self.layout(128,[1,2,4,8,16],[0]*6,[32,64])
        proof=a.conversion_to(b)
        self.assertEqual(proof['mathematical_reachability_kind'],'register')
        self.assertEqual(proof['kind'],'workgroup')
        self.assertEqual(len(proof['source']['bases']['warp']),2)


if __name__=='__main__':unittest.main()
