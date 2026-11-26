"""Compact, timing-free selection evidence; detailed diagnostics are optional."""
from .storage import identity


def compact_prediction(result):
    out={k:v for k,v in result.items() if k not in ('candidate_scores','calibration_hashes')}
    fields=('layer','status','score','execution_status','explicit_budget_seconds','reason_code','reason',
            'comparability_key','witness_scores','cache_hit','analysis_invoked','analysis_source',
            'model_conditions','scoring_policy','ranking_version','scope','score_kind','unit','assumptions',
            'not_a_complete_elapsed_time_prediction','mechanism','dpp_eligible','analysis_seconds', 'stage_replay', 'stage_input_proofs')
    out['candidate_scores']={}
    for layer,rows in result['candidate_scores'].items():
        out['candidate_scores'][layer]={}
        for cid,row in rows.items():
            summary={k:row[k] for k in fields if k in row}
            summary['stage_artifacts']=[s.get('artifact_hashes',{}) for s in row.get('stages',[])]
            disclosures=[]
            for stage in row.get('stages',[]):
                native=stage.get('native_ranking') or {}
                scheduling=native.get('scheduling') or {}
                disclosures.append({'scope':stage.get('scope'), 'source_warnings':stage.get('source_warnings',[]),
                    'native_approximations':native.get('approximations',[]),
                    'native_refinement':{k:scheduling[k] for k in ('method','refinement_status','reason') if k in scheduling},
                    'recurrence_proof_count':len(native.get('recurrence_proofs',[])),
                    'not_a_complete_elapsed_time_prediction':native.get('not_a_complete_elapsed_time_prediction',False)})
            summary['stage_disclosures']=disclosures

            if row.get('evidence_gaps'):
                summary['evidence_gaps_identity']=identity(row['evidence_gaps'])
                summary['evidence_gaps']={k:v for k,v in row['evidence_gaps'].items()
                    if k in ('unknown_work','failed_stage_index','diagnostic_is_not_selection_score','applicability_preflight')}
            out['candidate_scores'][layer][cid]=summary
    out['calibration_identity']=identity(result.get('calibration_hashes',{}))
    out['diagnostics']={'level':'minimal','full_evidence_included':False,
        'provenance':'request/artifact, code/config/calibration identities retained; reproduce with diagnostics=full'}
    return out
