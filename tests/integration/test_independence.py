import json, os, subprocess, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

class IndependenceTests(unittest.TestCase):
    def test_real_models_run_with_reference_file_reads_denied(self):
        script='''
from pathlib import Path
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json
from cost_model_mix.inputs import read_guard,InputError
import sys
from types import SimpleNamespace
root=Path(sys.argv[1]);pool=read_json(root/'data/prepared/pools/smoke-02/manifest.json');request=read_json(pool['groups'][0]['request'])
p=Predictor(read_json(root/'configs/local.json')['prediction'])
predictions={}
for mode in ('reference-ttgir','reference-isa','isa-only','mix'):
 r=p.predict(request,mode);predictions[mode]=r
 assert len(r['pairwise_relations'])==1
 for pair in r['pairwise_relations']:
  for trace in pair['traces']:
   assert 'error_type' not in trace,trace
   assert not any('cost-model-ttgir/' in f or 'cost-model-isa/' in f for f in trace['opened_files'])
assert predictions['reference-isa']['pairwise_relations'][0]['relation']==predictions['isa-only']['pairwise_relations'][0]['relation']
mixed=predictions['mix']['pairwise_relations'][0]
if mixed['decided_by']=='ttgir':
 assert mixed['relation']==predictions['reference-ttgir']['pairwise_relations'][0]['relation']
 assert predictions['mix']['calls']['isa']==0
else:
 assert mixed['relation']==predictions['isa-only']['pairwise_relations'][0]['relation']
assert p.models['isa'].__class__.__module__=='cost_model_mix.models.isa_reference.model'
assert not hasattr(p.models['isa'],'interval_registry')
with read_guard([]):
 price=p.models['isa'].cal.native_valu(SimpleNamespace(opcode='v_mul_f32',kind='valu',operands='v0, v1, 0x3eaaaaab'))
 assert price.source.endswith(':operand_scene=literal_inline'),price
assert not any(m.startswith('cost_model_mix.benchmark') for m in sys.modules)
with read_guard([]):
 try:(root.parent/'cost-model-isa/pyproject.toml').read_text()
 except InputError:pass
 else:raise AssertionError('Reference paths were accessible')
print('independence verified')
'''
        self.assertTrue((ROOT/'data/prepared/pools/smoke-02/manifest.json').is_file(), 'Prepared legal smoke fixture is required')
        result=subprocess.run([sys.executable,'-c',script,str(ROOT)],cwd='/tmp',env=dict(os.environ,PYTHONPATH=str(ROOT/'src')),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout.decode()[-4000:])

    def test_real_native_ttgir_ends_without_isa_or_interval_reads(self):
        script='''
from pathlib import Path
from unittest.mock import patch
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json
import sys
root=Path(sys.argv[1])
request=read_json(root/'data/prepared/pools/hard81-restored-v2/requests/00cc34a440590e9a02e42ec9bd886958f4edcf838283149af336339ba476271b.json')
p=Predictor(read_json(root/'configs/local.json')['prediction'])
assert p.config['ttgir_verdict_policy']=='native'
explicit=dict(p.config);explicit['ttgir_verdict_policy']='native'
assert Predictor(explicit).config_hash==p.config_hash
with patch.object(p.models['isa'],'compare',side_effect=AssertionError('Unexpected ISA analysis')), patch.object(p.bounds['ttgir'],'analyze',side_effect=AssertionError('Unexpected interval gate')):
 r=p.predict(request,'mix')
row=r['pairwise_relations'][0];trace=row['traces'][0]
assert row['relation'] in ('left_better','right_better'),row
assert row['decided_by']=='ttgir'
assert r['calls']=={'ttgir':1,'isa':0}
assert trace['verdict_policy']=='original-ttgir'
assert trace['bounds'] is None and trace['local_gap'] is None
assert trace['evidence']['backend_artifacts_read'] is False
assert trace['evidence']['backend_resources_read'] is False
assert not any(Path(f).suffix in ('.llir','.amdgcn') or Path(f).name=='metadata.json' for f in trace['opened_files'])
ref=p.predict(request,'reference-ttgir')['pairwise_relations'][0]
assert trace['evidence']==ref['traces'][0]['evidence']
print('native TTGIR independence verified')
'''
        result=subprocess.run([sys.executable,'-B','-c',script,str(ROOT)],cwd='/tmp',env=dict(os.environ,PYTHONPATH=str(ROOT/'src')),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout.decode()[-4000:])
