import tempfile,unittest
from pathlib import Path
from cost_model_mix.benchmark.pool import variant_identity,verify_linkage
from cost_model_mix.storage import write_json

class PoolIdentityTests(unittest.TestCase):
    def test_names_and_compiler_hashes_do_not_make_distinct_layouts(self):
        with tempfile.TemporaryDirectory() as d:
            specs=[]
            for i in range(2):
                folder=Path(d)/str(i);folder.mkdir();name='function'+str(i)
                (folder/'kernel.ttgir').write_text('@'+name+'() { return }')
                (folder/'kernel.amdgcn').write_text('.globl '+name+'\n'+name+':\ns_endpgm\n')
                write_json(folder/'metadata.json',{'name':name,'hash':str(i),'num_warps':1})
                specs.append({'kernels':[{'ttgir':str(folder/'kernel.ttgir'),'amdgcn':str(folder/'kernel.amdgcn'),'metadata':str(folder/'metadata.json')}]})
            self.assertEqual(variant_identity(specs[0]),variant_identity(specs[1]))
    def test_selected_round_names_are_verified_not_global_presence(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);write_json(root/'meta.json',{'name':'correct'})
            write_json(root/'measurements.json',{'cases':[{'rounds':[{'b':{'kernel_names':['wrong']},'c':{'kernel_names':['correct']}}]}, {'rounds':[{'b':{'kernel_names':['correct']}}]}]})
            case={side:{'kernels':[{'metadata':str(root/'meta.json')}]} for side in ['baseline','candidate']}
            row={'id':'x','input':str(root/'meta.json'),'validation':{'source':str(root/'measurements.json'),'index':0,'baseline':'b','candidate':'c'}}
            result=verify_linkage(row,case,{})
            self.assertFalse(result['verified']);self.assertTrue(result['checks'])
