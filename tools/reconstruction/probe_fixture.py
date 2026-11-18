"""Inspect a mechanism fixture without GPU execution or performance labels."""
import json
from pathlib import Path
import sys
import tempfile
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'tests/integration'))
from frozen_fixture import materialize
with tempfile.TemporaryDirectory() as directory:
    request = materialize(directory)
    predictor = Predictor(prediction_config())
    result = predictor.predict(request, 'ttgir-only')
    for cid, row in result['candidate_scores']['ttgir'].items():
        print(json.dumps({'candidate': cid, **{key: row.get(key) for key in
                          ('status', 'score', 'reason_code', 'reason', 'evidence_gaps', 'error_type')}}))
