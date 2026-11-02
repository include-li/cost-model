"""Output policy only: both modes execute the same ranking and witnesses."""
from contextlib import contextmanager
from contextvars import ContextVar

_mode = ContextVar('cost_model_output_mode', default='evidence')


def output_mode():
    return _mode.get()


def evidence_enabled():
    return _mode.get() == 'evidence'


@contextmanager
def execution_scope(mode):
    if mode not in ('fast', 'evidence'):
        raise ValueError('output_mode must be fast or evidence')
    token = _mode.set(mode)
    try:
        yield
    finally:
        _mode.reset(token)


def fast_prediction(result):
    """Keep the selection contract, not the per-candidate explanation graph."""
    fields = ('schema', 'request_id', 'request_hash', 'selection_strategy', 'mode',
              'selected_candidate', 'best_candidate_set', 'selection_layer',
              'not_proven_unique_winner', 'winner_scope', 'full_pool_optimality_supported',
              'candidate_count', 'comparison_count', 'calls', 'analysis_counts',
              'code_hash', 'config_hash', 'effective_config_hash', 'analysis_seconds')
    out = {k: result[k] for k in fields if k in result}
    out['unjudged_layouts'] = {cid: {k: v for k, v in reason.items() if k in ('layer', 'reason_code')}
                              for cid, reason in result.get('unjudged_layouts', {}).items()}
    selected=result.get('selected_candidate')
    row=result.get('candidate_scores', {}).get(result.get('selection_layer'), {}).get(selected, {})
    if row: out['selected_score']={k:row[k] for k in ('score','layer','witness_scores','comparability_key') if k in row}
    out['output_mode'] = 'fast'
    out['diagnostics'] = {'full_evidence_included': False,
                          'ranking_unchanged': True, 'reproduce_with': 'output_mode=evidence'}
    return out
