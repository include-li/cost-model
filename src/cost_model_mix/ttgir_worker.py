"""A scoring process: one calibrated TTGIR model, one candidate at a time."""
from contextlib import contextmanager
import ctypes
from multiprocessing.connection import Connection
import os
from pathlib import Path
import pickle
import signal
import sys

from .core import calendar
from .core.source import SourceModel
from .execution import RequestAnalysisSession, execution_scope
from .candidate_scoring import CandidateScoring
from .shared_stages import SharedStageStore
from .stage_scoring import StageScoreMemo
from .ttgir_snapshots import open_model, open_request


def model_snapshot(predictor):
    model = predictor.models['ttgir']
    calibration = model.cal.base if isinstance(model, SourceModel) else predictor.calibrations['ttgir']
    options = {name: getattr(model, name) for name in ('analysis_policy', 'backend_scenario', 'assess_backend')
               if hasattr(model, name)}
    metadata = dict(config=predictor.config, code_hash=predictor.code_hash, config_hash=predictor.config_hash,
                    calibration_files={'ttgir': predictor.calibration_files['ttgir']},
                    _code_read_files=predictor._code_read_files,
                    _calibration_fingerprints={'ttgir': predictor._calibration_fingerprints['ttgir']})
    return (type(model), options, metadata, (calendar._EVENT_BUDGET, calendar._DEVICE_EVENT_BUDGET)), calibration


class _WorkerScorer(CandidateScoring):
    def __init__(self, settings, calibration):
        model_class, options, metadata, budgets = settings
        calendar._EVENT_BUDGET, calendar._DEVICE_EVENT_BUDGET = budgets
        self.__dict__.update(metadata)
        model = model_class(calibration)
        for name, value in options.items():
            setattr(model, name, value)
        self.models = {'ttgir': model}
        self.calibrations = {'ttgir': calibration}
        self.stage_score_memos = {'ttgir': StageScoreMemo()}


@contextmanager
def request_scores(scorer, root, mode, compact, memo_bytes, *, shared=False):
    with open_request(root) as (request, tasks, pack, inputs, repeated):
        session = RequestAnalysisSession()
        memo = scorer.stage_score_memos['ttgir']
        old_store, old_bytes = memo.shared_store, memo.max_bytes
        memo.shared_store = SharedStageStore(root / 'stages') if shared and repeated else None
        memo.max_bytes = memo_bytes
        memo.clear()

        def score(ordinal, candidate_id=None):
            spec, binding, error = pack.load(tasks[ordinal])
            candidate = {'id': ordinal if candidate_id is None else candidate_id, 'layers': {'ttgir': spec}}
            with execution_scope(mode, session=session, selection_only=compact):
                row = scorer.score_ttgir(request, candidate, prepared=(binding, error), verified=inputs,
                                         repeated=repeated, cache_result=False)
            if row.get('reason_code') == 'artifact_hash_mismatch':
                row['execution_status'] = 'failed'
            return row

        try:
            yield score
        finally:
            session.clear()
            memo.clear()
            memo.shared_store, memo.max_bytes = old_store, old_bytes
            if shared:
                # Drop request-derived programs and facts, not calibrated prices.
                model = scorer.models['ttgir']
                for name in ('program_cache', 'expression_families', 'logical_families', 'scene_cache'):
                    cache = getattr(model, name, None)
                    if cache is not None:
                        cache.clear()


def _serve(connection, scorer):
    while True:
        root, mode, compact, memo_bytes = connection.recv()
        with request_scores(scorer, root, mode, compact, memo_bytes, shared=True) as score:
            while (ordinal := connection.recv()) is not None:
                payload = pickle.dumps(score(ordinal), protocol=5)
                if len(payload) > 64 << 10:
                    name = f'row-{os.getpid()}-{ordinal}'
                    (root / name).write_bytes(payload)
                    payload = name
                connection.send((ordinal, payload))
        connection.send(None)  # The old request mappings have been released.


def main():
    model_root, fd, parent_pid = sys.argv[1:]
    if sys.platform == 'linux':
        # EOF handles an idle worker; an active replay also exits if its
        # coordinator dies before it can close the connection.
        ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)  # PR_SET_PDEATHSIG
        if os.getppid() != int(parent_pid):
            return
    with Connection(int(fd)) as connection, open_model(Path(model_root)) as (settings, calibration):
        try:
            _serve(connection, _WorkerScorer(settings, calibration))
        except (EOFError, BrokenPipeError):
            pass


if __name__ == '__main__':
    main()
