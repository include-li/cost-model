"""Request-local output policy and exact facts, with identical mode pricing."""
from contextlib import contextmanager
from contextvars import ContextVar
from collections import OrderedDict

_mode = ContextVar('cost_model_output_mode', default='evidence')
_mechanisms = ContextVar('cost_model_exact_mechanisms', default=None)
_memory_facts = ContextVar('cost_model_memory_facts', default=None)
_packet_facts = ContextVar('cost_model_packet_facts', default=None)


def mechanism_facts():
    """Exact type/layout mechanisms only; never values or schedules."""
    return _mechanisms.get()


def memory_facts():
    """Request-local geometry facts, with complete graph/owner/context keys."""
    return _memory_facts.get()


def packet_facts():
    """Request-local immutable topology; incoming execution state is rebound."""
    return _packet_facts.get()


def output_mode():
    return _mode.get()


def evidence_enabled():
    return _mode.get() == 'evidence'


@contextmanager
def execution_scope(mode):
    if mode not in ('fast', 'evidence'):
        raise ValueError('output_mode must be fast or evidence')
    token = _mode.set(mode)
    mechanism_token=_mechanisms.set(OrderedDict())
    memory_token=_memory_facts.set(OrderedDict())
    packet_token=_packet_facts.set(OrderedDict())
    try:
        yield
    finally:
        _packet_facts.reset(packet_token)
        _memory_facts.reset(memory_token)
        _mechanisms.reset(mechanism_token)
        _mode.reset(token)


def fast_prediction(result):
    """Keep the selection contract, not the per-candidate explanation graph."""
    fields = ('schema', 'request_id', 'request_hash', 'selection_strategy', 'mode',
              'selected_candidate', 'best_candidate_set', 'selection_layer',
              'not_proven_unique_winner', 'winner_scope', 'full_pool_optimality_supported',
              'candidate_count', 'comparison_count', 'calls', 'analysis_counts',
              'code_hash', 'config_hash', 'effective_config_hash', 'analysis_seconds',
              'runtime_estimate_policy','selection_cost')
    out = {k: result[k] for k in fields if k in result}
    out['unjudged_layouts'] = {cid: {k: v for k, v in reason.items() if k in ('layer', 'reason_code')}
                              for cid, reason in result.get('unjudged_layouts', {}).items()}
    selected=result.get('selected_candidate')
    row=result.get('candidate_scores', {}).get(result.get('selection_layer'), {}).get(selected, {})
    if row:
        out['selected_score']={k:row[k] for k in ('score','layer','witness_scores','comparability_key') if k in row}
        estimates=row.get('analysis_approximations',[])
        if estimates:
            out['selected_score']['analysis_approximations']={'count':len(estimates),
                'kinds':sorted({str(item.get('kind','runtime-analysis estimate')) for item in estimates})}
    out['output_mode'] = 'fast'
    out['diagnostics'] = {'full_evidence_included': False,
                          'ranking_unchanged': True, 'reproduce_with': 'output_mode=evidence'}
    return out
