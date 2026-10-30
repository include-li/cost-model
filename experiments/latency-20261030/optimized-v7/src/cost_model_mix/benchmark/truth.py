"""Timing-derived truth for evaluation only; never imported by prediction."""
from contextlib import contextmanager
from functools import partial
import math
from ..storage import digest
from . import truth_adapters as adapters

@contextmanager
def repetitions(count):
    names=['independent_interval','paired_block_interval','independent_group_interval']
    saved={n:getattr(adapters,n) for n in names}
    for n,f in saved.items():setattr(adapters,n,partial(f,repetitions=count))
    try:yield
    finally:
        for n,f in saved.items():setattr(adapters,n,f)

def truth_for(record,config):
    for path,expected in record['timing_source_hashes'].items():
        if digest(path)!=expected:raise ValueError('Frozen timing source changed: '+path)
    with repetitions(config.get('bootstrap_repetitions',4000)):
        truth=adapters.truth_from_spec(record['validation'])
    ratio=truth.get('median_ratio_baseline_over_candidate')
    if ratio is None and truth.get('median_improvement_percent') is not None:ratio=1+truth['median_improvement_percent']/100
    if ratio is None or not math.isfinite(ratio) or ratio<=0:raise ValueError('No usable observed ratio for tolerance assessment')
    truth['relative_gap']=max(ratio,1/ratio)-1
    truth['main_direction_eligible']=truth.get('direction') in ('baseline_better','candidate_better') and truth['relative_gap']>config['relative_tolerance']
    truth['small_gap']=truth['relative_gap']<config['relative_tolerance']
    return truth
