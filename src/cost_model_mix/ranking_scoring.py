"""Q18 single-candidate ranking scores, with explicit original ISA approximations.

Strict full-cost scoring remains available in scoring.py. Neither policy reads
operator timing, pairwise verdicts, opponents, or the current pool composition.
"""
from dataclasses import asdict
import math

from .models.isa_reference.extract import extract_kernel
from .native_ranking import native_regions, VERSION
from .scoring import Unscorable, _caller, region_cost, comparison_domain, score_plan as strict_score_plan


def _native_stage(model, record, instance, grid):
    kernel = extract_kernel(record, instance)
    context = model.context(kernel, instance, grid)
    if grid is not None and math.prod(grid) == 0:
        return {'score': 0., 'zero_grid': True, 'context': asdict(context)}
    if not record.get('amdgcn') or not kernel.instructions:
        raise Unscorable('missing emitted native instructions for a nonzero launch', 'missing_native_body')
    if (any('function' in warning.lower() or 'entry descriptor' in warning.lower() for warning in kernel.warnings)
            or any(inst.opcode in ('s_swappc_b64', 's_call_b64') for inst in kernel.instructions)):
        raise Unscorable('native call requires callgraph-aware expansion', 'unsupported_native_callgraph',
                         {'warnings': kernel.warnings})
    kernel, regions, trace = native_regions(model, kernel, instance, context)
    rows = []
    cost = 0.
    for region in regions:
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)
               or v < 0 for v in region.unknown.values()):
            raise Unscorable('invalid unknown-work multiplicity', 'invalid_cost_domain')
        unknown = {k: v for k, v in region.unknown.items() if abs(v) > 1e-9}
        if unknown:
            raise Unscorable('unpriced native work: ' + repr(unknown), 'unpriced_or_unbound_work',
                {'unknown_work': unknown, 'native_ranking': trace,
                 'diagnostic_priced_regions': rows, 'diagnostic_score': cost,
                 'diagnostic_is_not_selection_score': True})
        value, components = region_cost(model, region, context)
        cost += value
        rows.append(dict(components, score=value, lookups=region.lookups,
                         geometry=region.geometry, warnings=region.warning))
    return {'score': cost, 'context': asdict(context), 'regions': rows,
            'artifact_hashes': kernel.hashes, 'source_warnings': kernel.warnings,
            'scope': 'uncut supplied stage, original ISA ranking applicability', 'native_ranking': trace}


def score_plan(model, spec, instance, layer):
    if layer == 'ttgir':
        # Q18 authorizes native ISA approximations, not removal of TTGIR's
        # semantic/geometry gaps. Preserve the original upper-layer contract.
        result = strict_score_plan(model, spec, instance, layer)
        result['scoring_policy'] = 'native-ranking'
        return result
    if layer != 'isa':
        raise ValueError('Unknown score layer')
    if spec.get('error'):
        raise Unscorable(spec['error'], 'missing_artifacts')
    stages, common_terms, assumptions = _caller(model, spec, instance)
    total = 0.
    rows = []
    for index, (record, stage_instance, grid) in enumerate(stages):
        try:
            row = _native_stage(model, record, stage_instance, grid)
        except Unscorable as exc:
            exc.details.update(failed_stage_index=index, completed_stages=rows,
                               diagnostic_priced_stage_total=total, diagnostic_is_not_selection_score=True)
            raise
        total += row['score']
        if not math.isfinite(total):
            raise Unscorable('nonfinite plan ranking score', 'invalid_cost_domain')
        rows.append(row)
    executed = sum(not row.get('zero_grid') for row in rows)
    if executed:
        common_terms.append({'kind': 'uncalibrated_serial_launch', 'count': executed,
                             'interpretation': 'shared offset only for equal launch contracts'})
    assumptions += ['original ISA cache/topology/occupancy and per-resource service envelopes',
                    'native CFG/recurrence approximations are explicit per stage; relative ranking, not predicted elapsed time']
    return {'score': total, 'unit': 'relative primitive-cycle ranking units (not elapsed time)',
            'stages': rows, 'common_terms': common_terms,
            'comparability_key': comparison_domain(common_terms), 'assumptions': assumptions,
            'dpp_eligible': False, 'scope': 'supplied execution plan under original ISA applicability assumptions',
            'score_kind': 'native relative ranking score', 'scoring_policy': 'native-ranking',
            'ranking_version': VERSION, 'mechanism': 'original single-sided F=T+(L-1)*S; path/counter refinements',
            'empirical_weights': None, 'not_a_complete_elapsed_time_prediction': True}
