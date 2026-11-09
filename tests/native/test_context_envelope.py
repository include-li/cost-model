import unittest
from types import SimpleNamespace
from cost_model_mix.models.native.extract import parse_assembly
if __name__=='__main__':unittest.main()


class CausalLatencyEnvelopeTests(unittest.TestCase):
    def test_other_waves_do_not_divide_a_raw_chain_latency(self):
        from cost_model_mix.models.native.model import NativeModel,Region,Context
        model=NativeModel(SimpleNamespace())
        region=Region('x',{}, {'VALU':32.},80.,0.,{},[],[],[])
        one=Context(1,1,1,1,80,[]);many=Context(1,8,8,8,640,[])
        a,why_a=model._envelope(region,one);b,why_b=model._envelope(region,many)
        self.assertEqual(a,80.);self.assertEqual(b,80.);self.assertEqual(why_b['dependency_exposed'],80.)

if __name__=='__main__':unittest.main()



class ActiveCUOccupancyTests(unittest.TestCase):
    def setUp(self):
        from cost_model_mix.models.native.model import NativeModel
        self.model=NativeModel(SimpleNamespace(device={'compute_units':80,'wave_size':64,'vgpr_words_per_cu':196608,'lds_bytes_per_cu':65536,'max_waves_per_cu':40,'max_blocks_per_cu':16,'allocation_granule_vgpr':4}))
        self.kernel=SimpleNamespace(resources={'num_waves':4,'wavefront_size':64,'vgpr':32,'shared_bytes':0})
    def test_one_cta_has_four_whole_waves_on_one_active_cu(self):
        c=self.model.context(self.kernel,{},(1,));self.assertEqual(c.effective_waves,4);self.assertEqual(c.active_compute_units_estimate,1);self.assertEqual(c.incoming_blocks,1/80)
    def test_large_grid_uses_all_cus_and_resident_streams(self):
        c=self.model.context(self.kernel,{},(160,));self.assertEqual(c.effective_waves,8);self.assertEqual(c.active_compute_units_estimate,80)
    def test_verified_zero_grid_has_no_executing_waves(self):
        c=self.model.context(self.kernel,{},(0,));self.assertEqual(c.effective_waves,0);self.assertEqual(c.active_compute_units_estimate,0)

