"""Explicit CPU-analysis policy; estimates never consume tensor payloads.

Strict standalone model objects retain their previous behavior. The shipped
Predictor configuration enables the bounded runtime-data estimates requested
for layout selection. Every estimate is also carried by the stage evidence.
"""
import math


DEFAULT_POLICY = {
    'runtime_data_estimates': True,
    'unknown_predicate_probability': 0.5,
    'sample_loop_geometry': True,
    'loop_exact_iterations': 3,
    'loop_cost_tolerance': 0.02,
    'prefer_ttgir_runtime_estimates': True,
    'nonlinear_runtime_value_atoms': True,
}


def validate_policy(value):
    if not isinstance(value, dict) or set(value)-set(DEFAULT_POLICY):
        raise ValueError('Invalid runtime_analysis policy fields')
    policy = dict(DEFAULT_POLICY, **value)
    for name in ('runtime_data_estimates', 'sample_loop_geometry','prefer_ttgir_runtime_estimates','nonlinear_runtime_value_atoms'):
        if type(policy[name]) is not bool:raise ValueError(name+' must be boolean')
    if type(policy['loop_exact_iterations']) is not int or policy['loop_exact_iterations']<1:
        raise ValueError('loop_exact_iterations must be positive')
    for name,lo,hi in [('unknown_predicate_probability',0.,1.),('loop_cost_tolerance',0.,0.1)]:
        number=policy[name]
        if isinstance(number,bool) or not isinstance(number,(int,float)) or not math.isfinite(number) or not lo<=number<=hi:
            raise ValueError('Invalid '+name)
    return policy
