#!/usr/bin/env python3
"""Audit all frozen ISA-only/reference-ISA/Mix-fallback costs and relations."""
import argparse
from itertools import combinations
from pathlib import Path
import json
import sys

from cost_model_mix.storage import read_json,digest,identity,write_json


def audit(run,output):
    run=Path(run).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable audit output exists')
    manifest=read_json(run/'run_manifest.json')
    if manifest['status']!='finished' or manifest.get('mutated_files'):raise ValueError('Incomplete or mutated run')
    pool=read_json(manifest['pool'])
    if digest(manifest['pool'])!=manifest['pool_sha256']:raise ValueError('Frozen pool changed')
    errors=[];groups=0;pairs=0;fallbacks=0;completed_isa=0;rows=[]
    for group in pool['groups']:
        if group['status']!='ready':continue
        groups+=1;request=read_json(group['request']);expected_pairs={frozenset((a['id'],b['id'])) for a,b in combinations(request['candidates'],2)}
        baseline=None
        for mode in ('reference-isa','isa-only','mix'):
            path=run/'predictions'/mode/(group['id']+'.json')
            if digest(path)!=manifest['prediction_hashes'][str(path)]:raise ValueError('Frozen prediction changed')
            prediction=read_json(path)
            if prediction['request_hash']!=identity(request):raise ValueError('Frozen prediction/request mismatch')
            actual_pairs={frozenset((r['left'],r['right'])) for r in prediction['pairwise_relations']}
            if actual_pairs!=expected_pairs or len(prediction['pairwise_relations'])!=len(expected_pairs):raise ValueError('Not exhaustive pairwise comparison')
            compact=[]
            for row in prediction['pairwise_relations']:
                key=(row['left'],row['right']);traces=[t for t in row['traces'] if t['layer']=='isa']
                hashes=[identity(t['evidence']) for t in traces if t.get('execution_status')=='completed' and 'evidence' in t]
                if mode in ('reference-isa','isa-only'):
                    if not traces or not hashes or any(t.get('verdict_policy')!='original-isa' or t.get('bounds') is not None or t.get('error_type') for t in traces):
                        errors.append({'group':group['id'],'pair':key,'mode':mode,'error':'ISA not completed original verdict'})
                elif traces:fallbacks+=1
                compact.append({'pair':key,'relation':row['relation'],'isa_evidence_hashes':hashes,'decided_by':row['decided_by']})
            if mode=='reference-isa':
                baseline=compact;pairs+=len(compact);completed_isa+=sum(bool(r['isa_evidence_hashes']) for r in compact)
            else:
                for ref,current in zip(baseline,compact):
                    if current['isa_evidence_hashes'] and current['isa_evidence_hashes']!=ref['isa_evidence_hashes']:
                        errors.append({'group':group['id'],'pair':current['pair'],'mode':mode,'error':'Raw ISA cost evidence differs'})
                    if mode=='isa-only' or current['isa_evidence_hashes']:
                        if current['relation']!=ref['relation']:errors.append({'group':group['id'],'pair':current['pair'],'mode':mode,'error':'ISA relation differs'})
            del prediction
        rows.append({'group_id':group['id'],'pairs':len(expected_pairs)})
    report={'schema':'mix-full-isa-branch-consistency.v1','status':'failed' if errors else 'passed','run_manifest_sha256':digest(run/'run_manifest.json'),
            'groups_checked':groups,'comparisons_checked':pairs,'completed_original_isa_comparisons':completed_isa,'mix_isa_fallback_comparisons':fallbacks,
            'cost_evidence_comparison':'all complete canonical JSON fields, zero numerical tolerance','source_oracle_is_separate':True,'errors':errors,'rows':rows}
    write_json(output,report)
    return {k:report[k] for k in ('status','groups_checked','comparisons_checked','completed_original_isa_comparisons','mix_isa_fallback_comparisons')}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    result=audit(a.run,a.output);print(json.dumps(result));sys.exit(0 if result['status']=='passed' else 1)
