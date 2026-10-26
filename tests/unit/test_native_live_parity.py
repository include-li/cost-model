import copy
import importlib.util
import math
from pathlib import Path
import tempfile
import unittest
from cost_model_mix.storage import write_json

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('native_live_parity', ROOT/'tools/audit_native_live_parity.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class LiveParityTests(unittest.TestCase):
    def fixture(self, root):
        before = {field:None for field in tool.DECISION_FIELDS}
        before.update(candidate_scores={'ttgir':{},'isa':{'a':{
            'score':1.,'status':'scored','stages':[{'regions':[{'geometry':{'lanes':64}}]}],
            'model_conditions':{'class':'historical.native'},'analysis_seconds':4.}}})
        return before

    def compare(self, mutate):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before = self.fixture(root)
            after = copy.deepcopy(before)
            mutate(after)
            write_json(root/'old/isa-only/group.json', before)
            write_json(root/'new/isa-only/group.json', after)
            return tool.audit(root/'old', root/'new')

    def test_execution_and_namespace_metadata_can_change(self):
        def mutate(after):
            row = after['candidate_scores']['isa']['a']
            row.update(analysis_seconds=.2, model_conditions={'class':'current.native'},cache_hit=True)
        report = self.compare(mutate)
        self.assertEqual(report['status'],'passed')
        self.assertEqual(report['candidate_layer_scores_checked'],1)

    def test_one_ulp_score_change_is_not_hidden_by_a_tolerance(self):
        report = self.compare(lambda after: after['candidate_scores']['isa']['a'].update(score=math.nextafter(1.,2.)))
        self.assertEqual(report['status'],'changed')
        self.assertIn('score',str(report['differences']))

    def test_complete_stage_geometry_is_checked(self):
        def mutate(after):
            after['candidate_scores']['isa']['a']['stages'][0]['regions'][0]['geometry']['lanes']=32
        self.assertEqual(self.compare(mutate)['status'],'changed')

    def test_empty_current_directory_cannot_claim_success(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                tool.audit(directory,directory)


if __name__ == '__main__':
    unittest.main()
