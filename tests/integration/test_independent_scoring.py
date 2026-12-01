"""Actual native scoring for 60 distinct synthetic artifacts, not GPU evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cost_model_ttgir.api import Predictor
from cost_model_ttgir.storage import read_json, digest

ROOT=Path(__file__).resolve().parents[2]


class IndependentScoringIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor=Predictor(read_json(ROOT/'configs/ttgir-ranking-v1.json')['prediction'])


    def test_actual_frozen_ttgir_score_no_backend_reads(self):
        from frozen_fixture import materialize
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        req=materialize(temporary.name);p=self.predictor
        with patch.object(p.model,'compare',create=True,side_effect=AssertionError('No pairwise compare allowed')):
            result=p.predict(req)
        # This historical fixture contains separately authored caller programs;
        # it certifies layer isolation, not common graph dispatch overhead.
        self.assertIsNone(result['selected_candidate'])
        self.assertTrue(all(row['reason_code']=='incomparable_domains' for row in result['unjudged_layouts'].values()))
        for row in result['candidate_scores'].values():
            self.assertEqual(row['status'],'scored',row.get('reason'))
            self.assertFalse(any(Path(path).suffix in ('.llir','.amdgcn','.hsaco') or Path(path).name=='metadata.json' for path in row['opened_files']))
