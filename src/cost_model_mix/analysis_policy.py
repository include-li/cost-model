"""Explicit CPU-analysis policy; estimates never consume tensor payloads.

Strict standalone model objects retain their previous behavior. The shipped
Predictor configuration enables the bounded runtime-data estimates requested
for layout selection. Every estimate is also carried by the stage evidence.
"""


DEFAULT_POLICY = {
    'runtime_data_estimates': True,
    'sample_loop_geometry': True,
    'nonlinear_runtime_value_atoms': True,
    'allow_unknown_iteration_fallback': True,
}


def validate_policy(value):
    if not isinstance(value, dict) or set(value)-set(DEFAULT_POLICY):
        raise ValueError('Invalid runtime_analysis policy fields')
    policy = dict(DEFAULT_POLICY, **value)
    for name in DEFAULT_POLICY:
        if type(policy[name]) is not bool:raise ValueError(name+' must be boolean')
    return policy
