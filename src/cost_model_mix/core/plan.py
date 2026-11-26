"""Serial graph composition; every actual call occurrence contributes once."""
import math
from ..storage import read_bound_json as read_json, identity
from ..plan_inputs import Unscorable, _caller, comparison_domain
from ..stage_scoring import score_stage as memoized_stage
from . import VERSION


def score_plan(model, spec, instance, layer):
    from .source import score_stage as source_stage, check_control
    from .machine import score_stage as machine_stage
    if spec.get('error'):
        raise Unscorable(spec['error'], 'missing_artifacts')
    stages, common, assumptions = _caller(model, spec, instance)
    stages = [(record, bound, grid if grid is not None else
               [bound['sizes']['total_items']] if 'total_items' in bound.get('sizes', {}) else None)
              for record, bound, grid in stages]
    if layer == 'ttgir':
        # Check every call before scoring any stage: a price gap in an earlier
        # kernel must not hide tensor-dependent control in a later kernel.
        for record, bound, grid in stages:
            check_control(model.program(record), bound, grid)
    rows = []
    compute = source_stage if layer == 'ttgir' else machine_stage
    for index, (record, bound, grid) in enumerate(stages):
        try:
            row = memoized_stage(model, record, bound, grid, layer,
                                  lambda: compute(model, record, bound, grid))
        except Unscorable as error:
            error.details.update(failed_stage_index=index)
            raise
        rows.append(row)
    total = math.fsum(row['score'] for row in rows)
    if not math.isfinite(total) or total < 0:
        raise Unscorable('Invalid complete graph cost', 'invalid_cost_domain')
    caller = read_json(spec['upper_ir']) if spec.get('upper_ir') else None
    if caller and caller.get('dialect') == 'compiler_operator_graph.v1':
        # Common dispatch work is justified by an identical, source-attested
        # graph, ABI, bindings, ordering and callsite identity, not node count.
        dispatch = {key: caller[key] for key in ('operator_graph_id', 'source', 'schedule', 'buffers', 'controls', 'prefix')}
        dispatch['calls'] = [{key: op.get(key) for key in ('callsite', 'grid', 'compiler_argument_bindings')}
                             for op in caller['operations']]
    else:
        dispatch = {'caller': caller, 'instance': instance,
                    'launches': [grid for _, _, grid in stages],
                    'scope': 'declared complete supplied task'}
    common.append({'kind': 'source_bound_graph_dispatch', 'identity': identity(dispatch),
                   'interpretation': 'Layout-invariant graph/ABI dispatch offset, omitted; CPU launch is outside replay scope'})
    if instance.get('source_constant_buffers'):
        common.append({'kind':'source_initializer_contract','identity':identity(instance['source_constant_buffers']),
                       'interpretation':'Read-only source expressions bound to ABI; no tensor payload observation'})
    return {'score': total, 'unit': 'independent primitive timer ticks (ranking cost)',
            'stages': rows, 'stage_replay': [row.get('replay_choice') for row in rows], 'common_terms': common, 'comparability_key': comparison_domain(common),
            'scope': 'complete serial graph replay', 'ranking_version': VERSION,
            'control_cost_contract': 'feasible-path upper envelope' if any(
                row.get('control_cost_contract')=='feasible-path upper envelope' for row in rows) else 'statically bound control',
            'hardware_parameters': model.cal.device,
            'refinement_key': [row.get('physical_signature') for row in rows] if layer=='ttgir' else None,
            'native_refinement_required': layer == 'ttgir' and any(row.get('native_refinement_required') for row in rows),
            'scoring_policy': 'native-ranking', 'dpp_eligible': False,
            'assumptions': assumptions + ['No tensor payloads; unknown memory uses constrained feasible traffic',
                                         'Fixed source/ABI graph dispatch is an unpriced common additive term'],
            'mechanism': 'SSA/ISA dependency clocks and measured resource service; algebraic finite repetition',
            'empirical_weights': None, 'not_a_complete_elapsed_time_prediction': True}
