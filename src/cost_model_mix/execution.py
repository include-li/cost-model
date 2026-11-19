"""Independent output policy and explicit request-local analysis ownership."""
from contextlib import contextmanager
from contextvars import ContextVar
from collections import OrderedDict

_mode = ContextVar('cost_model_output_mode', default='evidence')
_session = ContextVar('cost_model_analysis_session', default=None)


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

    def clear(self):
        self.mechanisms.clear()
        self.memory.clear()
        self.packets.clear()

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


def output_mode():
    return _mode.get()


def evidence_enabled():
    return _mode.get() == 'evidence'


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
def execution_scope(mode, *, session=None):
    """Activate output and analysis independently; own a session by default."""
    owned = session is None
    if owned:
        session = RequestAnalysisSession()
    token = _session.set(session)
    try:
        with output_scope(mode):
            yield session
    finally:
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
              'runtime_estimate_policy','selection_cost','operator_stop','promotions','layer_rankings','layer_choices')
    out = {k: result[k] for k in fields if k in result}
    out['unjudged_layouts'] = result.get('unjudged_layouts', {})
    compact_fields = ('layer', 'status', 'score', 'execution_status', 'reason_code', 'reason',
                      'comparability_key', 'analysis_seconds', 'cache_hit', 'analysis_invoked', 'control_cost_contract')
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
