"""Compact, timing-free selection evidence; detailed diagnostics are optional."""
from .storage import identity


def compact_prediction(result):
    out={k:v for k,v in result.items() if k not in ('candidate_scores','calibration_hashes')}
    fields=('status','score','execution_status','explicit_budget_seconds','reason_code','reason',
            'comparability_key','witness_scores','cache_hit','analysis_invoked','analysis_source',
            'model_conditions','scoring_policy','ranking_version','scope','score_kind','unit','assumptions',
            'not_a_complete_elapsed_time_prediction','mechanism','dpp_eligible','analysis_seconds', 'stage_replay', 'stage_input_proofs',
            'comparison_evidence', 'inter_stage_cache')
    out['candidate_scores']={}
    for cid, row in result['candidate_scores'].items():
        summary = {k: row[k] for k in fields if k in row}
        summary['stage_artifacts'] = [stage.get('artifact_hashes', {}) for stage in row.get('stages', [])]
        if row.get('evidence_gaps'):
            summary['evidence_gaps_identity'] = identity(row['evidence_gaps'])
            summary['evidence_gaps'] = {k: v for k, v in row['evidence_gaps'].items()
                                        if k in ('unknown_work', 'failed_stage_index', 'line', 'artifact',
                                                 'diagnostic_is_not_selection_score', 'applicability_preflight')}
        out['candidate_scores'][cid] = summary
    out['diagnostics']={'level':'minimal','full_evidence_included':False,
        'provenance':'request/artifact, code/config/calibration identities retained; reproduce with diagnostics=full'}
    return out
