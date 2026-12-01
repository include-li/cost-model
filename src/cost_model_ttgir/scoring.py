"""Explicit reference cost engine; production Predictor uses core.plan."""
from dataclasses import asdict
from pathlib import Path
import math
from .storage import read_json, identity
from .plan_inputs import Unscorable, _caller, comparison_domain
from .stage_scoring import score_stage
from .execution import evidence_enabled
from .decision_facts import merge_semantics

def region_cost(model, region, context):
    """The same finite phase/resource contract for both inference layers."""
    from .models.stream_cost import cost
    terms=list(region.resource_demand.values())+[region.critical_latency,region.barrier_cycles,context.incoming_blocks]
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<0 for v in terms):
        raise Unscorable('nonfinite or negative primitive/context contribution','invalid_cost_domain')
    value,components=cost(model,region,context)
    quantities=[value,components['tail'],components['service']]+list(components['resource_service'].values())
    if any(not math.isfinite(quantity) or quantity<0 for quantity in quantities):
        raise Unscorable('nonfinite or negative single-sided hardware cost', 'invalid_cost_domain')
    return value,components

def approximation_summary(items):
    """Preserve distinct assumptions and their occurrence count, not copies."""
    unique={};counts={}
    for item in items:
        key=identity(item)
        if key not in unique:unique[key]=item;counts[key]=0
        counts[key]+=1
    return [dict(item,occurrences=counts[key]) for key,item in unique.items()]

def _ttgir_stage(model, record, instance, grid):
    if hasattr(model, 'program'):
        from .models.ttgir.preflight import unbound_root_loop
        gap = unbound_root_loop(model.program(record), instance, grid)
        if gap is not None:
            raise Unscorable('source-proven TTGIR applicability gap',
                             'unpriced_or_unbound_work', {'applicability_preflight':gap})
    program, kernel = model.kernel(record, instance)
    resources=getattr(kernel,'resources',{})
    context = model.context(kernel, instance, grid)
    if grid is not None and math.prod(grid) == 0:
        return ({'score': 0.0, 'zero_grid': True, 'context': asdict(context)}, False)
    expansion_trace = None
    region, trace = model.regions(program, instance, context)
    regions = [region] if region is not None else []
    cost = 0.0
    resource_lower_cost=0.
    envelope_lower=0.
    envelope_upper=0.
    bound_terms=[]
    region_rows = []
    dpp = False
    from .decision_facts import DecisionFacts
    decisions=DecisionFacts()
    approximations=[]
    for region in regions:
        from .decision_facts import DecisionFacts
        facts=getattr(region,'decision_facts',None)
        if facts is None:
            # Compatibility with explicit model factories and saved fixtures.
            facts=DecisionFacts().collect(region.geometry)
            for point in trace:
                for item in point.get('loops',[]):
                    if item.get('bound_evidence',{}).get('runtime_estimate'):
                        facts.add({'kind':'runtime-data loop bound',**item['bound_evidence']},item.get('ttgir_line'))
        decisions.merge(facts)
        approximations.extend(facts.approximations)
        if any((not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v<0 for v in region.unknown.values())):
            raise Unscorable('invalid unknown-work multiplicity', 'invalid_cost_domain')
        unknown = {k: v for k, v in region.unknown.items() if v!=0}
        if unknown:
            raise Unscorable('unpriced or uninstantiated single-candidate work: ' + repr(unknown), 'unpriced_or_unbound_work', {'unknown_work': unknown, 'diagnostic_priced_regions': region_rows, 'diagnostic_score': cost, 'diagnostic_is_not_selection_score': True})
        value, components = region_cost(model, region, context)
        lower_context=context
        if resources.get('vgpr_lower') is not None and resources['vgpr_lower']!=resources.get('vgpr'):
            from types import SimpleNamespace
            lower_kernel=SimpleNamespace(resources=dict(resources,vgpr=resources['vgpr_lower']))
            lower_context=model.context(lower_kernel,instance,grid)
        alternative,_=region_cost(model,region,lower_context)
        resource_lower_cost+=min(value,alternative)
        from .models.selection_bounds import region_lower
        lower,terms=region_lower(model,region,lower_context,min(value,alternative))
        envelope_lower+=lower;envelope_upper+=max(value,alternative);bound_terms.append(terms)
        # Runtime-conditional memory service is feasible execution but not a
        # known cost: it widens the feasible upper side without entering the
        # ranking point or the resource lower envelope.
        conditional=sum(getattr(region,'conditional_demand',{}) or {}.values())
        if conditional>0:
            envelope_upper+=conditional
            bound_terms.append({'scope':'runtime-conditional feasible memory service',
                'conditional_service_ticks':conditional,'statistical_confidence_interval':False})
        decisions.backend_uncertainty |= alternative!=value
        cost += value
        dpp |= facts.dpp_eligible
        region_rows.append(dict(components, score=value, lookups=region.lookups if evidence_enabled() else [], geometry=region.geometry if evidence_enabled() else [], warnings=region.warning))
    approximations=approximation_summary(approximations)
    bounds=dict(lower=envelope_lower,upper=envelope_upper,terms=bound_terms,
                scope='source-supported finite resource/dependency model envelope')
    if not evidence_enabled():
        return ({'score':cost,'score_bounds':bounds,'resource_lower_score':resource_lower_cost,'artifact_hashes':kernel.hashes,'scope':'complete uncut supplied stage','analysis_approximations':approximations,'analysis_semantics':decisions.semantics()},dpp)
    return ({'score': cost,'score_bounds':bounds,'resource_lower_score':resource_lower_cost, 'context': asdict(context),'inferred_resources':resources, 'regions': region_rows, 'artifact_hashes': kernel.hashes, 'scope': 'complete uncut supplied stage', 'analysis_approximations':approximations,'analysis_semantics':decisions.semantics(), 'source_warnings': getattr(kernel, 'warnings', []), 'native_recurrence': None, 'native_recurrence_proofs': None, 'native_exact_expansion': expansion_trace}, dpp)

def score_plan(model, spec, instance):
    """Original single-sided arithmetic; never a weighted proxy or pair delta.

    Already-priced stages are retained as diagnostics if a later stage lacks
    evidence. Such partial numbers NEVER become a valid selection score.
    """
    if spec.get('error'):
        raise Unscorable(spec['error'], 'missing_artifacts')
    stages, common_terms, assumptions = _caller(model, spec, instance)
    rows = []
    total = 0.
    dpp = False
    for index, (record, stage_instance, grid) in enumerate(stages):
        try:
            row, eligible = score_stage(model, record, stage_instance, grid,
                                        lambda: _ttgir_stage(model, record, stage_instance, grid))
        except Unscorable as exc:
            exc.details.update(failed_stage_index=index, completed_stages=rows,
                               diagnostic_priced_stage_total=total,
                               diagnostic_is_not_selection_score=True)
            raise
        total += row['score']
        rows.append(row)
        dpp |= eligible
    executed = sum(not row.get('zero_grid') for row in rows)
    if executed:
        common_terms.append({'kind': 'uncalibrated_serial_launch', 'count': executed,
                             'interpretation': 'shared offset only for equal launch contracts'})
    from .decision_facts import merge_semantics
    return {'score': total, 'unit': 'normalized primitive timer-tick ranking units (not GPU core cycles)', 'stages': rows,
            'score_bounds':{'lower':sum(row.get('score_bounds',{}).get('lower',row['score']) for row in rows),
                            'upper':sum(row.get('score_bounds',{}).get('upper',row['score']) for row in rows),
                            'scope':'complete supplied stages; fixed SSA/primitive model envelope'},
            'resource_lower_score':sum(row.get('resource_lower_score',row['score']) for row in rows),
            'analysis_approximations':[item for row in rows for item in row.get('analysis_approximations',[])],
            'analysis_semantics':merge_semantics(rows),
            'common_terms': common_terms, 'comparability_key': comparison_domain(common_terms),
            'assumptions': assumptions, 'dpp_eligible': dpp, 'scope': 'complete supplied execution plan',
            'score_kind': 'known hardware cost with explicit common-offset contract',
            'mechanism': 'unchanged single-sided dependency/resource stream cost',
            'empirical_weights': None}
