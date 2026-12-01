"""Configuration and candidate budgets for the TTGIR scorer."""
import math

CONFIG_SCHEMA = 'ttgir-config.v1'
DEFAULT_TTGIR_TIMEOUT = 180


def validate_prediction_config(config):
    allowed = {'calibration_root', 'runtime_analysis', 'ttgir_timeout_seconds',
               'analysis_timeout_seconds', 'pool_deadline_seconds'}
    if set(config) - allowed:
        raise ValueError('Unknown TTGIR prediction configuration: ' + ', '.join(sorted(set(config) - allowed)))
    for name in ('ttgir_timeout_seconds', 'analysis_timeout_seconds', 'pool_deadline_seconds'):
        value = config.get(name)
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value <= 0):
            raise ValueError(name + ' must be a finite positive number of seconds or null')
    if 'runtime_analysis' in config:
        from .analysis_policy import validate_policy
        validate_policy(config['runtime_analysis'])
    return config


def candidate_timeout(config, remaining=None):
    limits = (config.get('ttgir_timeout_seconds', DEFAULT_TTGIR_TIMEOUT),
              config.get('analysis_timeout_seconds'), remaining)
    return min((limit for limit in limits if limit is not None), default=None)
