import unittest
from cost_model_mix.models.isa_reference.safety import check_case,InputError
class RuntimeBoundaryTests(unittest.TestCase):
    def c(self,instance):return {'schema':'bw1000-delta-v1','baseline':{'kernels':[]},'candidate':{'kernels':[]},'instance':instance}
    def test_manual_stride_cannot_be_renamed_as_scale(self):
        for key in ('input_stride_token','address_offset','cache_hit_model','data_distribution'):
            with self.assertRaises(InputError):check_case(self.c({'sizes':{key:64}}))
    def test_manual_tensor_values_and_strides_rejected(self):
        for key in ('values','strides','data_ptr'):
            with self.assertRaises(InputError):check_case(self.c({'tensor_shapes':{'A':{'shape':[64],key:[1]}}}))
    def test_problem_shapes_and_scale_still_allowed(self):
        c=self.c({'sizes':{'M':32,'topk':64},'tensor_shapes':{'A':{'shape':[32,64],'dtype':'bfloat16','source':'explicit shape contract'}}});self.assertEqual(check_case(c),c)
