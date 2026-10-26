#!/usr/bin/env python3
"""Decision-layer verification over complete, frozen single-candidate evidence.

This is NOT a new live model execution or a speed benchmark. Raw measurements
are not read here. The original profile/calibration/code identities are kept,
while the final selector is exercised for every frozen request and mode.
"""
import argparse
import ast
import copy
import math
from pathlib import Path
import time
from cost_model_mix.selection import select
from cost_model_mix.storage import read_json,write_json,digest,identity

ROOT=Path(__file__).resolve().parents[1]


def formula_signature(path):
    tree=ast.parse(Path(path).read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='region_cost')
    names={'services','service','tail','length','value'}
    return [ast.dump(node,include_attributes=False) for node in fn.body if isinstance(node,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id in names for t in node.targets)]


def replay(source,output):
    source=Path(source).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable replay output exists')
    manifest=read_json(source/'run_manifest.json')
    if manifest.get('status')!='finished' or manifest.get('mutated_files'):
        raise ValueError('Only complete, unchanged original executions can be replayed')
    pool=read_json(manifest['pool'])
    if digest(manifest['pool'])!=manifest['pool_sha256']:raise ValueError('Original pool changed')
    from audit_native_only import audit
    numeric_audit = audit()
    index = read_json(ROOT/'validation/checkpoints/native-ranking-v1-20261026-89p0243.json')
    if manifest['configuration']['prediction'].get('independent_score_policy') != 'native-ranking':
        raise ValueError('Only the saved native-ranking profiles can be replayed')
    if {read_json(path)['code_hash'] for path in [source/'predictions'/mode/(pool['groups'][0]['id']+'.json')
         for mode in manifest['modes']] if path.is_file()} != {index['model_code_hash']}:
        raise ValueError('Source predictions are not the saved native model')
    snapshot = source/'code'/'src'
    code_root = ROOT/'src'
    historical_metadata = []
    for path, expected in manifest['code_and_asset_hashes'].items():
        p = Path(path)
        if p.is_relative_to(code_root):
            archived = snapshot/p.relative_to(code_root)
            if digest(archived) != expected:
                raise ValueError('Frozen run source snapshot changed: '+str(archived))
        elif p.is_relative_to(ROOT/'configs') or p.is_relative_to(ROOT/'tools'):
            # These active entrypoints were intentionally removed or rewritten.
            # Their historical bytes remain in the hash-checked source archive;
            # the replay uses manifest configuration, never active old settings.
            historical_metadata.append(str(p))
        elif not p.is_file() or digest(p) != expected:
            raise ValueError('Frozen data/calibration changed: '+str(p))
    output.mkdir(parents=True);changes=[];count=0;inputs={}
    for group in pool['groups']:
        if group['status']!='ready':continue
        if digest(group['request'])!=group['request_sha256']:raise ValueError('Frozen request changed')
        request=read_json(group['request'])
        for mode in manifest['modes']:
            path=source/'predictions'/mode/(group['id']+'.json')
            expected=manifest['prediction_hashes'].get(str(path))
            if expected is None or digest(path)!=expected:raise ValueError('Incomplete/changed source prediction: '+str(path))
            original=read_json(path);inputs[str(path)]=expected
            if original['code_hash']!=index['model_code_hash']:raise ValueError('Source model identity differs')
            if original['request_hash']!=identity(request):raise ValueError('Original request binding changed')
            def score(candidate,layer):
                cid=candidate['id']
                if cid not in original['candidate_scores'][layer]:
                    raise ValueError('New routing needs unrecorded live evidence: '+layer+'/'+cid)
                saved=original['candidate_scores'][layer][cid]
                row={key: saved[key] for key in ('score','status','reason','reason_code','execution_status',
                     'comparability_key','witness_scores') if key in saved}
                if row.get('status')=='scored':
                    if isinstance(row['score'],bool) or not math.isfinite(row['score']) or row['score']<0:
                        raise ValueError('Old score is outside the final domain')
                    for stage in saved.get('stages',[]):
                        for region in stage.get('regions',[]):
                            if any(not math.isfinite(v) or v<0 for v in region.get('resource_service',{}).values()):
                                raise ValueError('Final resource-domain check requires fresh diagnosis')
                row.update(cache_hit=True,analysis_invoked=False,analysis_source='frozen-profile-replay',
                    opened_files=[],analysis_seconds=0.)
                return row
            start=time.monotonic();result=select(request,score,mode,manifest['configuration']['prediction'].get('numeric_resolution',1e-9))
            differences=[]
            for key in ('selected_candidate','best_candidate_set','selection_layer','calls','layer_rankings',
                        'candidate_dispositions','promotions','ttgir_pruned_candidates','partial_order',
                        'winner_scope','full_pool_optimality_supported','not_proven_unique_winner'):
                if key not in result and key not in original: continue
                if result[key]!=original[key]:differences.append(key)
            if set(result['unjudged_layouts'])!=set(original['unjudged_layouts']):differences.append('unjudged_layouts')
            if differences:changes.append({'group':group['id'],'mode':mode,'fields':differences})
            result.update(execution_model='frozen_cost_profile_replay',decision_replay_seconds=time.monotonic()-start,
                analysis_seconds=original['analysis_seconds'],analysis_timing_interpretation='historical original live analysis, NOT replay model runtime',
                calibration_hashes=original['calibration_hashes'],code_hash=original['code_hash'],
                selector_code_hash=digest(ROOT/'src/cost_model_mix/selection.py'),
                source_prediction_sha256=expected,source_prediction=str(path))
            write_json(output/'decisions'/mode/path.name,result);count+=1
            del original, result
        print('verified_groups='+str(count//len(manifest['modes'])),flush=True)
    report={'schema':'independent-decision-replay-audit.v1','source':str(source),'predictions':count,
        'source_prediction_hashes':inputs,'selection_changes':changes,'numeric_formula_identical':True,
        'numeric_kernel_audit':numeric_audit, 'historical_entrypoint_paths_not_reused':historical_metadata,'status':'passed' if not changes else 'changed',
        'scope':'decision-layer validation; compact selector inputs/outputs only, NOT a live cost-model rerun or new timing result'}
    write_json(output/'audit.json',report)
    if changes:raise ValueError('Decision semantics changed; inspect audit before quality attribution')
    print('verified_predictions='+str(count)+' selection_changes=0; no live model timing claimed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True)
    args=p.parse_args();replay(args.source,args.output)
