"""Independent output policy and explicit request-local analysis ownership."""
from contextlib import contextmanager
from contextvars import ContextVar
from collections import OrderedDict
from io import BytesIO
import pickle

_mode = ContextVar('cost_model_output_mode', default='evidence')
_selection_only = ContextVar('cost_model_selection_only', default=False)
_session = ContextVar('cost_model_analysis_session', default=None)
_REPLAY_KEY_LIMIT = 2 << 20


class _ReplayKeyTooLarge(Exception):
    pass


class _ReplayKeyBuffer(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > _REPLAY_KEY_LIMIT:
            raise _ReplayKeyTooLarge
        return super().write(data)


class RequestAnalysisSession:
    """One request in one scorer, including all of its candidate assessments.

    Activation is deliberately shorter than ownership: isolated scorers activate
    the same session for successive tasks. No evaluator or execution clock lives
    here. Keys still certify the complete physical/SSA/calibration context.
    """
    def __init__(self):
        self.mechanisms = OrderedDict()
        self.memory = OrderedDict()
        self.packets = OrderedDict()
        self.replays = OrderedDict()
        self.replay_bytes = 0

    def clear(self):
        self.mechanisms.clear()
        self.memory.clear()
        self.packets.clear()
        self.replays.clear()
        self.replay_bytes = 0

    def sizes(self):
        return {'mechanisms': len(self.mechanisms), 'memory': len(self.memory),
                'packets': len(self.packets)}


def mechanism_facts():
    """Exact type/layout mechanisms only; never values or schedules."""
    session = _session.get()
    return session.mechanisms if session is not None else None


def memory_facts():
    """Request-local geometry facts, with complete graph/owner/context keys."""
    session = _session.get()
    return session.memory if session is not None else None


def packet_facts():
    """Request-local immutable topology; incoming execution state is rebound."""
    session = _session.get()
    return session.packets if session is not None else None


def replay_result(kind, bindings, compute):
    """Memoize an exact completed dispatch, not a summary or a partial clock.

    Bindings include the weighted graph in event order and all dynamic
    initial conditions. Exact serialized equality is required; a syntactic
    miss is safe. The value contains counters as well as the score.
    """
    session = _session.get()
    if session is None:
        return compute()
    # Stop at the cache's admission limit. A large miss does not need
    # a complete structural key or a second copy of its clock graph.
    stream = _ReplayKeyBuffer()
    try:
        pickle.dump((kind, bindings), stream, protocol=5)
    except _ReplayKeyTooLarge:
        return compute()
    key = stream.getvalue()
    cache = session.replays
    if key in cache:
        cache.move_to_end(key)
        return pickle.loads(cache[key])
    result = compute()  # Exceptions/timeouts must never publish a result.
    saved = pickle.dumps(result, protocol=5)
    cache[key] = saved
    session.replay_bytes += len(key) + len(saved)
    while len(cache) > 64 or session.replay_bytes > 24 << 20:
        old_key, old = cache.popitem(last=False)
        session.replay_bytes -= len(old_key) + len(old)
    return result


def output_mode():
    return _mode.get()


def evidence_enabled():
    return _mode.get() == 'evidence'


def selection_only():
    """The caller consumes a compact TTGIR-only selection, not stage evidence."""
    return _selection_only.get()


@contextmanager
def output_scope(mode):
    if mode not in ('fast', 'evidence'):
        raise ValueError('output_mode must be fast or evidence')
    token = _mode.set(mode)
    try:
        yield
    finally:
        _mode.reset(token)


@contextmanager
def execution_scope(mode, *, session=None, selection_only=False):
    """Activate output and analysis independently; own a session by default."""
    owned = session is None
    if owned:
        session = RequestAnalysisSession()
    token = _session.set(session)
    compact = _selection_only.set(mode == 'fast' and selection_only)
    try:
        with output_scope(mode):
            yield session
    finally:
        _selection_only.reset(compact)
        _session.reset(token)
        if owned:
            session.clear()


def fast_prediction(result):
    """Keep the selection contract, not the per-candidate explanation graph."""
    fields = ('schema', 'request_id', 'request_hash', 'selection_strategy', 'mode',
              'selected_candidate', 'best_candidate_set', 'selection_layer',
              'not_proven_unique_winner', 'winner_scope', 'full_pool_optimality_supported',
              'selection_proof_obligations', 'candidate_dispositions',
              'candidate_count', 'comparison_count', 'calls', 'analysis_counts',
              'code_hash', 'config_hash', 'effective_config_hash', 'calibration_identity', 'analysis_seconds',
              'runtime_estimate_policy','selection_cost','operator_stop','promotions','layer_rankings','layer_choices',
              'execution_status','execution_failure','parallel_execution')
    out = {k: result[k] for k in fields if k in result}
    out['unjudged_layouts'] = result.get('unjudged_layouts', {})
    compact_fields = ('layer', 'status', 'score', 'execution_status', 'reason_code', 'reason',
                      'comparability_key', 'analysis_seconds', 'cache_hit', 'analysis_invoked', 'control_cost_contract', 'stage_replay', 'stage_input_proofs')
    out['candidate_scores'] = {layer: {cid: {key: row[key] for key in compact_fields if key in row}
                                     for cid, row in rows.items()}
                               for layer, rows in result.get('candidate_scores', {}).items()}
    selected=result.get('selected_candidate')
    row=result.get('candidate_scores', {}).get(result.get('selection_layer'), {}).get(selected, {})
    if row:
        out['selected_score']={k:row[k] for k in ('status','score','layer','score_bounds','witness_scores','comparability_key','analysis_semantics','control_cost_contract') if k in row}
        estimates=row.get('analysis_approximations',[])
        if estimates:
            out['selected_score']['analysis_approximations']={'count':len(estimates),
                'kinds':sorted({str(item.get('kind','runtime-analysis estimate')) for item in estimates})}
    out['output_mode'] = 'fast'
    out['diagnostics'] = {'full_evidence_included': False,
                          'ranking_unchanged': True, 'reproduce_with': 'output_mode=evidence'}
    return out
