"""Mechanism-specific backend witness comparison, entirely timing-blind.

This is not an error-conditioned confidence knob. Source-supported DPP
lowering alternatives use the unchanged primitive calibration. Disagreement
requires backend inspection; agreement does not prove that every other backend
mechanism is known. A separate evaluator, never this module, checks the user's
strict >5% measured-gap eligibility. No cases leave the original denominators.
"""
import copy
import math

DIRECTIONAL={'candidate_better','baseline_better'}
WITNESS_RESULTS=DIRECTIONAL|{'indistinguishable'}


def eligible_dpp_choices(prediction):
    choices=[];seen=set()
    for stage,difference in enumerate(prediction.get('kernel_differences',[])):
        for region in difference.get('regions',[]):
            for side in ('baseline','candidate'):
                if 'change' in difference and difference['change'] not in ('added_ttgir_stage' if side=='candidate' else 'removed_ttgir_stage',):continue
                for geometry in region.get(side+'_geometry',region.get('geometry',[])):
                    evidence=geometry.get('backend_choice',{})
                    if evidence.get('kind')!='dpp_combiner_fusion' or evidence.get('eligible_steps',0)<=0:continue
                    key=(stage,side,evidence.get('ttgir_line'))
                    if key not in seen:
                        choices.append({'stage':stage,'side':side,**evidence});seen.add(key)
    return choices


def assess_dpp_witnesses(separate,fused,choices):
    out=copy.deepcopy(separate)
    witnesses=[]
    for name,prediction in (('separate_dpp',separate),('fused_dpp',fused)):
        witnesses.append({'policy':name,'result':prediction.get('result'),'delta_cost':prediction.get('delta_cost'),
                          'unpriced_differential':prediction.get('unpriced_differential',{})})
    usable=all(w['result'] in WITNESS_RESULTS and isinstance(w['delta_cost'],(int,float)) and math.isfinite(w['delta_cost']) and not w['unpriced_differential'] for w in witnesses)
    disagreement=usable and witnesses[0]['result']!=witnesses[1]['result']
    out['backend_sensitivity']={'mechanism':'dpp_combiner_fusion','witnesses':witnesses,'ttgir_evidence':choices,
                                'ranking_disagrees':disagreement,'witness_scope':'Two source-supported discrete lowering witnesses, not an exhaustive numeric error interval.',
                                'timings_used':False,'operator_identity_used':False,'fitted_parameters':False,
                                'limitation':'Fusion-family prices are structural max(routing, ALU) primitive contracts; actual selected instructions and scheduling require backend evidence.'}
    if disagreement:
        out.update(result='requires_isa',reason='需要使用 ISA 继续判断：源代码支持的 DPP/combiner 后端融合选择给出不同 layout 排序。',
                   reason_code='backend_dpp_fusion_changes_ranking',ttgir_estimate_delta_cost=out.get('delta_cost'),delta_cost=None,
                   isa_requirement={'missing_information':['actual DPP/combiner fusion decisions','final instruction dependencies and old-value preservation'],
                                    'evidence_kind':'source-pinned discrete backend witnesses disagree',
                                    'measured_gap_gate':'Independent evaluator must verify slower/faster - 1 > 0.05; predictor never reads measurements.',
                                    'denominator_policy':'Keep this pair in full corpus, directional truth denominator and coverage denominator.'})
    return out
