"""Serial graph composition; every actual call occurrence contributes once."""
import math
from ..storage import read_bound_json as read_json, identity
from ..plan_inputs import Unscorable, _caller, comparison_domain
from ..compiler_graph import DIALECT, comparison_proof
from ..models.ttgir.ttgir_ir import UnsupportedSyntax
from ..stage_scoring import score_stage as memoized_stage
from . import VERSION


def adjacent_access_opportunities(caller, rows):
    """Intersect proved address spans for adjacent ABI-bound GPU calls."""
    schedule = {site: index for index, site in enumerate(caller['schedule'])}
    sites = [schedule[operation['callsite']] for operation in caller['operations']]
    opportunities = []
    for index, (producer, consumer) in enumerate(zip(rows, rows[1:])):
        if sites[index + 1] != sites[index] + 1:
            continue
        writes = {storage: (lo, hi) for storage, mode, lo, hi
                  in producer.get('abi_access_spans') or () if mode == 'store'}
        for storage, mode, lo, hi in consumer.get('abi_access_spans') or ():
            if mode != 'load' or storage not in writes:
                continue
            start, stop = max(lo, writes[storage][0]), min(hi, writes[storage][1])
            if start < stop:
                opportunities.append({'producer_stage': index, 'consumer_stage': index + 1,
                                      'storage': storage, 'overlapping_span_bytes': stop - start})
    return opportunities


def score_plan(model, spec, instance, *, refine_stages=(), packed_stages=()):
    from .calendar import DEVICE_REFINEMENT_EVENT_BUDGET
    from .source import score_stage as compute, check_control
    if spec.get('error'):
        raise Unscorable(spec['error'], 'missing_artifacts')
    stages, common, assumptions = _caller(model, spec, instance)
    if not spec.get('upper_ir'):
        record, bound, _ = stages[0]
        supplied = bound.get('grid')
        if supplied is not None and (not isinstance(supplied, (list, tuple)) or not 1 <= len(supplied) <= 3
                                     or any(type(n) is not int or n < 0 for n in supplied)):
            raise Unscorable('Expected one to three nonnegative CTA counts', 'invalid_grid')
        stages = [(record, dict(bound, unbound_pointer_aliases=True), supplied)]
    grid_sources = ['total_items_assumed_ctas' if grid is None else
                    'caller' if spec.get('upper_ir') else 'declared_ctas' for _, _, grid in stages]
    stages = [(record, bound, grid if grid is not None else
               [bound['sizes']['total_items']] if 'total_items' in bound.get('sizes', {}) else None)
              for record, bound, grid in stages]
    # Check every call before scoring any stage: a price gap in an earlier
    # kernel must not hide tensor-dependent control in a later kernel.
    checked = []
    for index, (record, bound, grid) in enumerate(stages):
        try:
            program = model.program(record)
            checked.append((program, check_control(program, bound, grid)))
        except UnsupportedSyntax as error:
            error.stage_index = index
            raise
        except Unscorable as error:
            error.details['failed_stage_index'] = index
            raise
    rows = []
    for index, (record, bound, grid) in enumerate(stages):
        program, control = checked[index]
        budget = DEVICE_REFINEMENT_EVENT_BUDGET if index in refine_stages else None
        packed = index in packed_stages
        try:
            row = memoized_stage(model, record, bound, grid,
                                  lambda: compute(model, record, bound, grid, program=program, control=control,
                                                  device_event_budget=budget, packed_residency=packed),
                                  device_event_budget=budget, packed_residency=packed)
        except Unscorable as error:
            error.details.update(failed_stage_index=index)
            raise
        row = dict(row, input_proof={
            'grid_source': grid_sources[index] if grid is not None else 'unbound',
            'grid_ctas': grid,
            'target': row.get('target_proof'),
            'storage': ('ABI bindings; unbound pointers may alias' if bound.get('unbound_pointer_aliases')
                        else 'ABI bindings; distinct unbound parameter names assumed disjoint'),
            'control': row.get('control_cost_contract', 'statically bound control'),
            'residency': row.get('residency_contract', 'zero_grid' if row.get('zero_grid') else 'unspecified'),
        })
        rows.append(row)
    total = math.fsum(row['score'] for row in rows)
    if not math.isfinite(total) or total < 0:
        raise Unscorable('Invalid complete graph cost', 'invalid_cost_domain')
    caller = read_json(spec['upper_ir']) if spec.get('upper_ir') else None
    compiler_graph = caller is not None and caller.get('dialect') == DIALECT
    if compiler_graph:
        # Common dispatch work is justified by an identical, source-attested
        # graph, ABI, bindings, ordering and callsite identity, not node count.
        dispatch = {key: caller[key] for key in ('operator_graph_id', 'source', 'schedule', 'buffers', 'controls', 'prefix')}
        dispatch['calls'] = [{key: op.get(key) for key in ('callsite', 'grid', 'compiler_argument_bindings')}
                             for op in caller['operations']]
    else:
        dispatch = {'caller': caller, 'instance': instance,
                    'launches': [grid for _, _, grid in stages],
                    'scope': 'declared complete supplied task'}
    common.append({'kind': 'source_bound_graph_dispatch',
                   'identity': identity(comparison_proof(dispatch) if compiler_graph else dispatch),
                   'interpretation': 'Layout-invariant graph/ABI dispatch offset, omitted; CPU launch is outside replay scope'})
    if instance.get('source_constant_buffers'):
        common.append({'kind':'source_initializer_contract','identity':identity(instance['source_constant_buffers']),
                       'interpretation':'Read-only source expressions bound to ABI; no tensor payload observation'})
    controls = {row.get('control_cost_contract', 'statically bound control') for row in rows}
    control = next((kind for kind in ('fixed-case per-loop maximum and symbolic address envelope',
                                      'fixed-case correlated loop counts and symbolic address envelope',
                                      'feasible-path upper envelope') if kind in controls), 'statically bound control')
    result = {'score': total, 'unit': 'independent primitive timer ticks (ranking cost)',
            'stages': rows, 'stage_replay': [dict(row['replay_choice'], point_ticks=row['score'])
                                            if 'replay_choice' in row else None for row in rows], 'common_terms': common,
            'comparability_key': comparison_domain(common, compiler_graph=compiler_graph),
            'scope': 'complete serial graph replay', 'ranking_version': VERSION,
            'control_cost_contract': control,
            'stage_input_proofs': [row['input_proof'] for row in rows if 'input_proof' in row],
            'hardware_parameters': model.cal.device,
            'scoring_policy': 'ttgir-ranking', 'dpp_eligible': False,
            'assumptions': assumptions + ['No tensor payloads; unknown memory uses constrained feasible traffic',
                                         'Fixed source/ABI graph dispatch is an unpriced common additive term'],
            'mechanism': 'TTGIR dependency clocks and measured resource service; algebraic finite repetition',
            'empirical_weights': None, 'not_a_complete_elapsed_time_prediction': True}
    if compiler_graph and len(rows) > 1:
        result['inter_stage_cache'] = {
            'state': 'unbound_incoming_residency', 'priced_cache_credit': False,
            'adjacent_span_opportunities': adjacent_access_opportunities(caller, rows),
        }
    if any('comparison_evidence' in row for row in rows):
        result['comparison_evidence'] = [row.get('comparison_evidence') for row in rows]
    return result
