"""Independent hard81 statistical adapters; never imported by prediction."""
import json, math, random, statistics
from pathlib import Path
from collections import defaultdict

def sample_stat(values):return statistics.median(values)

def independent_interval(b,c,seed=0,repetitions=2000):
    rng=random.Random(seed); ratios=[]
    for _ in range(repetitions):
        bb=sample_stat(rng.choices(b,k=len(b)));cc=sample_stat(rng.choices(c,k=len(c)))
        ratios.append(bb/cc)
    ratios.sort();return [ratios[int(.025*repetitions)],ratios[min(repetitions-1,int(.975*repetitions))]]

def paired_block_interval(groups,seed=0,repetitions=4000):
    """Hierarchical paired log-ratio bootstrap, shared block/round indices."""
    if not groups or any(not group for group in groups):raise ValueError('Empty paired block group')
    if any(b<=0 or c<=0 or not math.isfinite(b+c) for group in groups for b,c in group):raise ValueError('Invalid paired timing')
    logs=[[math.log(b/c) for b,c in group] for group in groups];rng=random.Random(seed);draws=[]
    for _ in range(repetitions):
        chosen=[rng.choice(logs) for _ in logs]
        draws.append(math.exp(statistics.mean(statistics.mean(rng.choices(group,k=len(group))) for group in chosen)))
    draws.sort();point=math.exp(statistics.mean(statistics.mean(group) for group in logs))
    return [draws[int(.025*repetitions)],draws[min(repetitions-1,int(.975*repetitions))]],point

def independent_group_interval(groups,seed=0,repetitions=4000):
    """Matched process/batch groups, independent samples inside each group."""
    if not groups or any(not b or not c for b,c in groups):raise ValueError('Empty timing group')
    if any(v<=0 or not math.isfinite(v) for b,c in groups for v in b+c):raise ValueError('Invalid timing group sample')
    rng=random.Random(seed);draws=[]
    for _ in range(repetitions):
        chosen=[rng.choice(groups) for _ in groups]
        logs=[math.log(sample_stat(rng.choices(b,k=len(b)))/sample_stat(rng.choices(c,k=len(c)))) for b,c in chosen]
        draws.append(math.exp(statistics.mean(logs)))
    draws.sort();point=math.exp(statistics.mean(math.log(sample_stat(b)/sample_stat(c)) for b,c in groups))
    return [draws[int(.025*repetitions)],draws[min(repetitions-1,int(.975*repetitions))]],point

def truth_from_spec(spec):
    source=Path(spec['source']);d=json.loads(source.read_text());adapter=spec.get('adapter','sample_versions')
    if adapter=='semantic_control':
        row=d[spec.get('collection','cases')][spec['index']]
        if row.get('scope_role')!='semantic_control' or spec.get('reason')!='source_sequence_grid_incomplete':raise ValueError('Unproven semantic-control declaration')
        coverage=[a.get('source_launch_coverage',{}) for a in row.get('artifacts',{}).values()]
        if len(coverage)!=2 or any(c.get('complete') is not False or c.get('actual_sequences',0)<=c.get('actual_N',0) for c in coverage):raise ValueError('Actual source grid mismatch not proven independently of timing')
        return {'direction':None,'semantic_control':True,'reason':'Original baseline/candidate launches do not cover the declared sequence task. No equivalent Gluon performance-direction truth exists; native diagnostics retained.',
                'source':str(source),'source_grid_coverage':coverage,'performance_values_not_used':True}
    if adapter=='component_summary_ci':
        if spec.get('ci_unit')!='percentage_speedup':raise ValueError('Component summary needs an explicit producer-audited CI unit')
        row=d[spec['collection']][spec['index']]
        comparison=row['comparisons'][spec['comparison']][spec['component']]
        ci=comparison[spec['ci_key']]
        if len(ci)!=2 or any(not math.isfinite(v) for v in ci) or ci[0]>ci[1]:raise ValueError('Invalid source component confidence interval')
        return {'direction':'candidate_better' if ci[0]>0 else 'baseline_better' if ci[1]<0 else 'indistinguishable',
                'ci95_improvement_percent':ci,'neutral_value':0.,'median_ratio_baseline_over_candidate':comparison.get('geometric_speedup'),
                'source':str(source),'component':spec['component'],'method':'producer paired hierarchical log-ratio component CI; explicit percentage unit with neutral zero, no model-price fitting'}
    if adapter=='root_variant_samples':
        row=d[spec['index']]
        if row.get('status') not in ('ok','passed'):raise ValueError('Failed declared comparison correctness/status')
        bs=row[spec['baseline']]['samples_us'];cs=row[spec['candidate']]['samples_us']
        if not bs or not cs or any(v<=0 or not math.isfinite(v) for v in bs+cs):raise ValueError('Invalid unpaired native samples')
        ci=independent_interval(bs,cs,seed=spec['index']);point=sample_stat(bs)/sample_stat(cs)
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':str(source),'method':'unpaired median bootstrap of actual root-level Gluon variants; no unproven pairing or TLE timing'}
    if adapter in ('identified_process_round_samples','independent_stage_process_totals'):
        groups=[];staged=[]
        for path in spec['round_sources']:
            raw=json.loads(Path(path).read_text())
            rows=raw[spec.get('collection','cases')]
            matches=[row for row in rows if all(row.get(key)==value for key,value in spec['identity_fields'].items())]
            if len(matches)!=1:raise ValueError('Process-round case identity is not unique')
            row=matches[0]
            if adapter=='identified_process_round_samples':
                versions=row[spec.get('versions_field','versions')]
                groups.append((versions[spec['baseline']]['samples_us'],versions[spec['candidate']]['samples_us']))
            else:
                stages=[]
                for field in spec['versions_fields']:
                    versions=row[field]
                    b=versions[spec['baseline']]['samples_us'];c=versions[spec['candidate']]['samples_us']
                    if not b or not c or any(v<=0 or not math.isfinite(v) for v in b+c):raise ValueError('Invalid independent stage samples')
                    stages.append((b,c))
                staged.append(stages)
        if adapter=='identified_process_round_samples':
            ci,point=independent_group_interval(groups,seed=spec.get('index',0));method='source-defined process rounds; independent within-round samples; exact declared case identity'
        else:
            if not staged:raise ValueError('Missing complete process/stage samples')
            rng=random.Random(spec.get('index',0));draws=[]
            for _ in range(4000):
                selected=rng.choices(staged,k=len(staged));logs=[]
                for stages in selected:
                    b=sum(sample_stat(rng.choices(x,k=len(x))) for x,y in stages)
                    c=sum(sample_stat(rng.choices(y,k=len(y))) for x,y in stages)
                    logs.append(math.log(b/c))
                draws.append(math.exp(statistics.mean(logs)))
            draws.sort();ci=[draws[100],draws[3900]]
            point=math.exp(statistics.mean(math.log(sum(sample_stat(b) for b,c in stages)/sum(sample_stat(c) for b,c in stages)) for stages in staged))
            method='independently bootstrapped sum of stage medians per process; no fabricated sample pairing; explicit partial benchmark task, not full backward operator'
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable',
                'ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':spec['round_sources'],'method':method}
    if adapter=='embedded_process_round_samples':
        row=d[spec.get('collection','cases')][spec['index']]
        groups=[]
        for process in row[spec.get('round_field','rounds')]:
            versions=process[spec['round_versions_field']] if spec.get('round_versions_field') else process
            b=versions[spec['baseline']]['samples_us'];c=versions[spec['candidate']]['samples_us']
            groups.append((b,c))
        ci,point=independent_group_interval(groups,seed=spec.get('index',0))
        unit=spec.get('round_unit','source_defined_round')
        if unit not in ('source_defined_round','order_balanced_batch','independent_process'):raise ValueError('Unknown source-defined sampling group unit')
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable',
                'ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':str(source),
                'sampling_groups':len(groups),'sampling_group_unit':unit,'process_rounds':len(groups) if unit=='independent_process' else None,
                'method':'hierarchical source-defined '+unit+' bootstrap; independent per-version samples inside each group, no invented pairing or process independence'}
    if adapter=='phase_native_chain_samples':
        groups=[]
        for path in spec['round_sources']:
            raw=json.loads(Path(path).read_text())
            if spec.get('case_spec') is not None and raw['case']!=spec['case_spec']:
                raise ValueError('Native chain shape/specialization changed between processes')
            events=defaultdict(list)
            for item in raw['samples']:
                if item.get('phase')==spec['phase'] and item['version'] in (spec['baseline'],spec['candidate']):
                    events[item['version'],item['sample']].append(item)
            samples=defaultdict(list)
            for (version,sample),chain in sorted(events.items()):
                side='baseline' if version==spec['baseline'] else 'candidate'
                expected=spec['stage_counts'][side] if spec.get('stage_counts') else sum(call.get('phase')==spec['phase'] for call in raw['calls'][version])
                if len(chain)!=expected:
                    raise ValueError('Incomplete phase-specific native chain in a sample')
                durations=[event['duration_us'] for event in chain]
                if any(v<=0 or not math.isfinite(v) for v in durations):
                    raise ValueError('Invalid native stage duration')
                samples[version].append(sum(durations))
            groups.append((samples[spec['baseline']],samples[spec['candidate']]))
        ci,point=independent_group_interval(groups,seed=spec.get('index',0))
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable',
                'ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':spec['round_sources'],
                'process_rounds':len(groups),'phase':spec['phase'],
                'method':'hierarchical process-round bootstrap of complete phase-specific native chains; independent samples within process, no invented inter-version pairing'}
    if adapter=='forward_reverse_pass_samples':
        row=d[spec.get('collection','cases')][spec['index']];groups=[]
        for record in row['passes']:
            versions=record['versions'];groups.append((versions[spec['baseline']]['samples_us'],versions[spec['candidate']]['samples_us']))
        ci,point=independent_group_interval(groups,seed=spec['index'])
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':str(source),'passes':len(groups),'method':'hierarchical forward/reverse pass bootstrap; independent within-pass samples, no fabricated pairing','pass_provenance':spec['pass_provenance']}
    if adapter=='balanced_batch_samples':
        row=d[spec.get('collection','cases')][spec['index']];versions=row.get('versions',row.get('timings',{}));b=versions[spec['baseline']]['samples_us'];c=versions[spec['candidate']]['samples_us'];batch=spec['samples_per_batch'];count=spec['batch_count']
        if len(b)!=batch*count or len(c)!=batch*count:raise ValueError('Producer-attested batch sample count mismatch')
        groups=[(b[i*batch:(i+1)*batch],c[i*batch:(i+1)*batch]) for i in range(count)];ci,point=independent_group_interval(groups,seed=spec['index'])
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'batch_count':count,'samples_per_batch':batch,'source':str(source),'method':'hierarchical resampling of producer-attested order-balanced batches; within-batch measurements resampled independently, not claimed paired','batch_provenance':spec['batch_provenance']}
    if adapter=='multi_process_sample_versions':
        groups=[]
        for path in spec['round_sources']:
            raw=json.loads(Path(path).read_text());matches=[r for r in raw[spec.get('collection','cases')] if r['case']==spec['case_spec']]
            if len(matches)!=1:raise ValueError('Shape specialization does not match independently collected process round')
            versions=matches[0].get('versions',matches[0].get('timings',{}));groups.append((versions[spec['baseline']]['samples_us'],versions[spec['candidate']]['samples_us']))
        ci,point=independent_group_interval(groups,seed=spec.get('index',0))
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':spec['round_sources'],'process_rounds':len(groups),'method':'hierarchical process-round bootstrap, independent per-variant samples within each process; not unproven measurement pairing'}
    if adapter=='native_chain_samples':
        groups=[]
        for path in spec['round_sources']:
            raw=json.loads(Path(path).read_text());values=defaultdict(list)
            for item in raw['samples']:
                if item['version'] in (spec['baseline'],spec['candidate']):values[item['version'],item['sample']].append(item)
            byversion=defaultdict(list)
            for (version,sample),events in sorted(values.items()):
                if sorted(e['stage'] for e in events)!=list(range(spec['stage_count'])):raise ValueError('Incomplete logical-operator native stages in a sample')
                byversion[version].append(sum(e['duration_us'] for e in events))
            groups.append((byversion[spec['baseline']],byversion[spec['candidate']]))
        ci,point=independent_group_interval(groups,seed=spec.get('index',0))
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'source':spec['round_sources'],'process_rounds':len(groups),'method':'hierarchical process-round bootstrap of complete native-chain samples; resets excluded by actual ROCtracer protocol; within-round measurements independent'}
    if adapter in ('paired_native_stage_blocks','paired_graph_blocks'):
        groups=[];sources=spec.get('round_sources',[str(source)])
        for path in sources:
            raw=json.loads(Path(path).read_text());records=raw['block_metrics'] if adapter=='paired_native_stage_blocks' else raw['timing'];by=defaultdict(dict)
            for row in records:
                version=row['version']
                if version not in (spec['baseline'],spec['candidate']):continue
                key=(row.get('round',raw.get('round',0)),row['block']);value=row[spec.get('metric','time_us')]
                if version in by[key]:raise ValueError('Duplicate version/block metric')
                by[key][version]=value
            perround=defaultdict(list)
            for (round_id,block),values in sorted(by.items()):
                if set(values)!={spec['baseline'],spec['candidate']}:raise ValueError('Unpaired block identity')
                perround[round_id].append((values[spec['baseline']],values[spec['candidate']]))
            groups.extend(perround.values())
        ci,point=paired_block_interval(groups,seed=spec.get('index',0))
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95_speedup_ratio':ci,'median_ratio_baseline_over_candidate':point,'process_rounds_or_batches':len(groups),'paired_blocks':[len(g) for g in groups],'source':sources,'method':'paired hierarchical bootstrap of per-block log ratios, shared block/round identities and rotated variant order','metric':spec.get('metric','time_us'),'scope':spec.get('scope')}
    if adapter=='missing':return {'direction':None,'reason':'Paired Gluon validation data not present in declared local evidence.'}
    if adapter=='cross_file_sample_versions':
        other=json.loads(Path(spec['candidate_source']).read_text())
        b=d[spec.get('collection','cases')][spec['index']]['timings'][spec['baseline']]
        c=other[spec.get('collection','cases')][spec['candidate_index']]['timings'][spec['candidate']]
        bs=b['samples_us'];cs=c['samples_us'];ci=independent_interval(bs,cs,seed=spec['index'])
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95':ci,'median_ratio_baseline_over_candidate':sample_stat(bs)/sample_stat(cs),'method':'cross-file unpaired bootstrap; source and specialization correspondence must be independently audited','source':str(source),'candidate_source':spec['candidate_source']}
    if adapter=='round_metric_records':
        records=[r for r in d['records'] if r['case']==spec['case_id']]
        b=[r[spec['metric']] for r in records if r['kind']==spec['baseline']];c=[r[spec['metric']] for r in records if r['kind']==spec['candidate']]
        if not b or not c:return {'direction':None,'reason':'Missing declared Gluon variant round metrics'}
        ci=independent_interval(b,c)
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95':ci,'median_ratio_baseline_over_candidate':sample_stat(b)/sample_stat(c),'source':str(source),'method':'independent bootstrap over process-round means; not measurement-level pairing'}
    if adapter=='pipeline_round_summary':
        rec=d[spec.get('collection','cases')][spec['index']];rounds=rec['rounds'];b=[r['versions'][spec['baseline']]['chain']['median_us'] for r in rounds];c=[r['versions'][spec['candidate']]['chain']['median_us'] for r in rounds]
        ci=independent_interval(b,c)
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95':ci,'median_ratio_baseline_over_candidate':sample_stat(b)/sample_stat(c),'source':str(source),'method':'independent bootstrap of process-round chain medians; raw paired audit remains required'}
    if adapter=='separate_variant_samples':
        other=json.loads(Path(spec['candidate_source']).read_text())
        bs=d[spec['baseline_field']];cs=other[spec['candidate_field']]
        ci=independent_interval(bs,cs)
        return {'direction':'candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable','ci95':ci,'median_ratio_baseline_over_candidate':sample_stat(bs)/sample_stat(cs),'source':str(source),'candidate_source':spec['candidate_source'],'method':'unpaired median bootstrap of Gluon variant samples from independent files'}
    if adapter=='summary_ci':
        rec=d[spec.get('collection','cases')][spec['index']]
        if spec.get('scope'):rec=rec[spec['scope']]
        comparison=rec.get('comparisons',rec)[spec['comparison']]
        if 'paired_log_analysis' in comparison:comparison=comparison['paired_log_analysis']
        if spec.get('ci_key'):
            ci=comparison[spec['ci_key']];point=comparison.get(spec.get('ratio_key','paired_speedup'))
            # Names such as `paired_speedup` are not units. In the archived
            # producer exp(mean(log(b/c)))-1 has neutral ZERO, not ONE.
            # Require an explicit, producer-audited unit; never infer it from
            # the measured sign or range, or from a desired prediction.
            unit=spec.get('ci_unit')
            if unit not in ('fractional_speedup','ratio'):
                return {'direction':None,'reason':'Summary CI requires producer-audited ci_unit (fractional_speedup or ratio).'}
            neutral=0. if unit=='fractional_speedup' else 1.
            direction='candidate_better' if ci[0]>neutral else 'baseline_better' if ci[1]<neutral else 'indistinguishable'
            return {'direction':direction,'ci95_speedup':ci,'ci_unit':unit,'neutral_value':neutral,'median_ratio_baseline_over_candidate':None if point is None else point+1 if unit=='fractional_speedup' else point,'method':'existing paired hierarchical bootstrap summary; explicit producer-audited neutral value; parameters not read by predictor','source':str(source),'unit_provenance':spec.get('ci_unit_provenance')}
        if 'bootstrap_95_ci_percent' in comparison:
            ci=comparison['bootstrap_95_ci_percent'];direction='candidate_better' if ci[0]>0 else 'baseline_better' if ci[1]<0 else 'indistinguishable'
            return {'direction':direction,'ci95_improvement_percent':ci,'median_ratio_baseline_over_candidate':comparison.get('geometric_speedup'),'method':'existing paired log-ratio bootstrap summary','source':str(source)}
        return {'direction':None,'reason':'Declared summary needs an explicit CI semantic adapter.'}
    if adapter in ('timing_rows','timing_rows_by_batch'):
        groups=[]
        for path in spec.get('round_sources',[str(source)]):
            raw=json.loads(Path(path).read_text());r=raw[spec['collection']][spec['index']] if spec.get('collection') else raw
            samples=r['timing']
            if adapter=='timing_rows_by_batch':
                if 'batch' not in spec:raise ValueError('Scale-specific timing adapter needs an explicit problem batch; pooling different grids is forbidden')
                samples=[v for v in samples if v.get('batch')==spec['batch']]
            bs=[v['time_us'] for v in samples if v['version']==spec['baseline']];cs=[v['time_us'] for v in samples if v['version']==spec['candidate']]
            if bs and cs:groups.append((bs,cs))
        if not groups:return {'direction':None,'reason':'Requested baseline/candidate sample version not found'}
        # A conservative process-round comparison. Within-round pairing is not
        # asserted unless the protocol adapter proves index correspondence.
        ratios=[sample_stat(b)/sample_stat(c) for b,c in groups];cis=[independent_interval(b,c,seed=i) for i,(b,c) in enumerate(groups)];lo=min(x[0] for x in cis);hi=max(x[1] for x in cis)
        return {'direction':'candidate_better' if lo>1 else 'baseline_better' if hi<1 else 'indistinguishable','ci95_envelope_of_round_intervals':[lo,hi],'median_ratio_baseline_over_candidate':sample_stat(ratios),'source':spec.get('round_sources',[str(source)]),'method':'conservative envelope of separate process-round bootstrap intervals'}
    rec=d[spec.get('collection','cases')][spec['index']]
    container=spec.get('sample_container')
    if container is not None and container not in ('timings','versions'):raise ValueError('Unknown explicit sample container')
    versions=rec[container] if container is not None else rec.get('versions',rec.get('timings',{}));b=versions[spec['baseline']];c=versions[spec['candidate']]
    bs=b.get('samples_us',[]);cs=c.get('samples_us',[])
    if not bs or not cs:return {'direction':None,'reason':'raw sample adapter missing'}
    if any(not isinstance(x,(int,float)) or x<=0 for x in bs+cs):return {'direction':None,'reason':'invalid nonpositive sample'}
    ci=independent_interval(bs,cs,seed=spec['index'])
    direction='candidate_better' if ci[0]>1 else 'baseline_better' if ci[1]<1 else 'indistinguishable'
    return {'direction':direction,'median_ratio_baseline_over_candidate':sample_stat(bs)/sample_stat(cs),'ci95':ci,'baseline_samples':len(bs),'candidate_samples':len(cs),'method':'unpaired empirical bootstrap of medians; no paired correspondence assumed','source':str(source)}
