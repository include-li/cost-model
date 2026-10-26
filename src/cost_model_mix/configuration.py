"""Explicit strategy/mode contracts shared by CLI and serial drivers.

No data, models, evaluation labels, or implicit strategy fallback are loaded.
"""
STRATEGIES = ('pairwise', 'independent-score')
PAIRWISE_MODES = ('mix', 'ttgir-only', 'isa-only', 'reference-ttgir', 'reference-isa')
SCORE_MODES = ('mix', 'isa-only', 'ttgir-only')


def resolve_strategy(prediction, override=None):
    strategy = override if override is not None else prediction.get('selection_strategy', 'pairwise')
    if strategy not in STRATEGIES:
        raise ValueError('selection_strategy must be pairwise or independent-score')
    return strategy


def validate_modes(modes, strategy):
    resolve_strategy({'selection_strategy': strategy})
    if isinstance(modes, str):
        modes = [x.strip() for x in modes.split(',')]
    else:
        modes = list(modes)
    allowed = SCORE_MODES if strategy == 'independent-score' else PAIRWISE_MODES
    if not modes or any(m not in allowed for m in modes):
        raise ValueError('Modes for '+strategy+' must be selected explicitly from '+', '.join(allowed))
    if len(set(modes)) != len(modes):
        raise ValueError('Duplicate modes would overwrite predictions inside an immutable run')
    return modes
