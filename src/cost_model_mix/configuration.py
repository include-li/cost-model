"""The only executable model is native-ranking.v1."""
MODES=('mix','isa-only','ttgir-only')

def validate_modes(modes):
    modes=[x.strip() for x in modes.split(',')] if isinstance(modes,str) else list(modes)
    if not modes or any(m not in MODES for m in modes):
        raise ValueError('Modes must be selected from '+', '.join(MODES))
    if len(set(modes))!=len(modes):
        raise ValueError('Duplicate modes would overwrite immutable predictions')
    return modes


def validate_prediction_config(config):
    """Reject retired runtime settings rather than silently ignoring them."""
    allowed={'calibration_root','mode','numeric_resolution','analysis_timeout_seconds','analysis_timeouts_by_layer','selection_strategy','independent_score_policy','runtime_analysis','pool_deadline_seconds'}
    if set(config)-allowed:
        raise ValueError('Unknown native prediction configuration: '+', '.join(sorted(set(config)-allowed)))
    deadline=config.get('pool_deadline_seconds')
    if deadline is not None and (not isinstance(deadline,(int,float)) or isinstance(deadline,bool) or deadline<=0):
        raise ValueError('pool_deadline_seconds must be a positive number of seconds or absent')
    if config.get('selection_strategy','independent-score')!='independent-score':
        raise ValueError('Only native independent candidate ranking is supported')
    if config.get('independent_score_policy','native-ranking')!='native-ranking':
        raise ValueError('Only native-ranking.v1 is supported')
    if config.get('mode','mix') not in MODES:
        raise ValueError('Unsupported native inference mode')
    if 'runtime_analysis' in config:
        from .analysis_policy import validate_policy
        validate_policy(config['runtime_analysis'])
    return config
