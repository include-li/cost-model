"""Freeze a performance-informed candidate pool and disjoint safe requests.

No model call occurs here. Existing comparisons are merged only when runtime,
root, dtype/target and measurement protocol identities all agree.
"""
from collections import defaultdict, Counter
from contextlib import contextmanager
from pathlib import Path
import copy, json, math, re, statistics
from ..storage import digest, identity, read_json, write_json
from ..models.ttgir.ttgir_inputs import TTGIRFreezer
from .native_freezer import Freezer
from . import truth_adapters as truth

@contextmanager
def selection_only():
    """Skip bootstrap solely for pool selection, never for quality evaluation."""
    names = ['independent_interval', 'paired_block_interval', 'independent_group_interval']
    saved = {n: getattr(truth, n) for n in names}
    def independent(b,c,**kw):
        p = statistics.median(b)/statistics.median(c); return [p,p]
    def paired(groups,**kw):
        p=math.exp(statistics.mean(statistics.mean(math.log(b/c) for b,c in g) for g in groups)); return [p,p],p
    def grouped(groups,**kw):
        p=math.exp(statistics.mean(math.log(statistics.median(b)/statistics.median(c)) for b,c in groups)); return [p,p],p
    truth.independent_interval=independent; truth.paired_block_interval=paired; truth.independent_group_interval=grouped
    try: yield
    finally:
        for n,f in saved.items():setattr(truth,n,f)

def neutral_instance(value):
    # Provenance about problem sizes is not a license to expose timing files.
    if isinstance(value,dict):
        return {k:neutral_instance(v) for k,v in value.items() if k not in ('provenance','source')}
    if isinstance(value,list):return [neutral_instance(v) for v in value]
    return value

def _at(data,pointer):
    for key in pointer:data=data[key]
    return data

def verify_linkage(row,case,initial_audits):
    checks=[]; errors=[]
    for link in row.get('native_linkage',[]):
        try:
            expected=_at(read_json(link['source']),link['pointer'])
            k=case[link['side']]['kernels'][link.get('stage',0)];meta=read_json(k['metadata'])
            actual=meta.get('hash') if link['kind']=='compiler_hash' else meta.get('name')
            if actual is None and link['kind']=='native_symbol':
                match=re.search(r'^\s*\.globl\s+(\S+)',Path(k['amdgcn']).read_text(),re.M);actual=match.group(1) if match else None
            matched=(actual in expected) if isinstance(expected,list) else actual==expected
            checks.append({'side':link['side'],'stage':link.get('stage',0),'kind':link['kind'],
                           'source':link['source'],'source_sha256':digest(link['source']),'matched':bool(actual and matched)})
            if not actual or not matched:errors.append('Native/measurement identity mismatch')
        except (OSError,KeyError,TypeError,IndexError) as exc:errors.append(str(exc))
    if not checks and not initial_audits.get(row['id']):
        # Capture names from the *selected* measurement row/round, not an
        # arbitrary global search or the existence of a compiler cache entry.
        spec=row['validation'];sources=spec.get('round_sources',[spec['source']])
        for source in sources:
            raw=read_json(source)
            selected=raw[spec['index']] if isinstance(raw,list) else raw[spec.get('collection','cases')][spec['index']]
            variants=defaultdict(list)
            def captured(value):
                if not isinstance(value,(dict,list)):return []
                if isinstance(value,list):return [name for x in value for name in captured(x)]
                names=[]
                for key,child in value.items():
                    if key in ('kernel_names','kernel_name','native_symbol'):
                        names.extend(child if isinstance(child,list) else [child])
                    elif key in ('metadata','artifacts','kernels','stages'):
                        if isinstance(child,dict) and child.get('name'):names.append(child['name'])
                        names.extend(captured(child))
                return [n for n in names if isinstance(n,str)]
            def collect(value):
                if isinstance(value,dict):
                    for side in ('baseline','candidate'):
                        label=spec.get(side)
                        if label in value:
                            names=captured(value[label])
                            if names:variants[side].append(names)
                    for child in value.values():collect(child)
                elif isinstance(value,list):
                    for child in value:collect(child)
            collect(selected)
            for side,round_names in variants.items():
                actual=[read_json(k['metadata']).get('name') for k in case[side]['kernels']]
                matched=all(all(name is not None and name in names for name in actual) for names in round_names)
                checks.append({'side':side,'kind':'selected_measurement_round_native_symbols','source':source,
                               'source_sha256':digest(source),'rounds':len(round_names),'matched':matched})
                if not matched:errors.append('Selected measured native symbols differ from compiler bundle')
    if not checks:
        audit=initial_audits.get(row['id'],{})
        if audit.get('input_sha256')!=digest(row['input']):
            errors.append('Initial linkage attestation does not cover current input bytes')
        else:
            for item in audit.get('checks',[]):
                if item.get('matched') is not True:continue
                side=item['side'];actual=[read_json(k['metadata']).get('hash') for k in case[side]['kernels']]
                matched=actual==item.get('expected')
                checks.append({'side':side,'kind':'frozen_initial_linkage_attestation','matched':matched,
                               'source':item['source'],'source_sha256':digest(item['source'])})
                if not matched:errors.append('Compiler hash changed since linkage attestation')
    sides={c['side'] for c in checks if c['matched']}
    if sides != {'baseline','candidate'}:errors.append('Missing measured compiler identity on one or both sides')
    return {'verified':not errors,'checks':checks,'errors':errors}

def variant_identity(spec):
    # Compilation labels and cache hashes cannot manufacture a second Layout.
    rows=[]
    for k in spec.get('kernels',[]):
        meta=read_json(k['metadata']);name=meta.get('name')
        tt=Path(k['ttgir']).read_text();native=Path(k['amdgcn']).read_text()
        if name:
            pattern=r'(?<![\w])'+re.escape(name)+r'(?![\w])'
            tt=re.sub(pattern,'neutral_kernel',tt);native=re.sub(pattern,'neutral_kernel',native)
        config={key:value for key,value in meta.items() if key not in ('name','hash','triton_version')}
        rows.append({'ttgir':identity(tt),'amdgcn':identity(native),'configuration':config})
    return identity(rows)

def _root(row,case,canonical):
    if row.get('scope_key'):
        return row['scope_key']
    # Exact source provenance, never fuzzy operator-name matching. Compiled
    # bundles may be local reexports; their measured source is still hard81.
    locations=[str(k.get('ttgir','')) for side in ('baseline','candidate') for k in case[side]['kernels']]
    locations.extend(_source_hashes(row.get('validation',{})))
    matches={r['scope_key'] for r in canonical if any(p.startswith(r['root']+'/') for p in locations)}
    if len(matches) > 1:
        raise ValueError('Ambiguous canonical root across compiler/measurement provenance')
    return next(iter(matches)) if matches else None


def _source_hashes(spec):
    out={}
    def walk(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k in ('source','candidate_source') and isinstance(x,str) and Path(x).is_file():out[x]=digest(x)
                elif k=='round_sources':
                    for p in x:out[p]=digest(p)
                else:walk(x)
        elif isinstance(v,list):
            for x in v:walk(x)
    walk(spec);return out

def build(config,dest,limit=None,selection_strategy="pairwise"):
    if selection_strategy not in ('pairwise','independent-score'):raise ValueError('Unknown selection_strategy')
    dest=Path(dest).resolve()
    if dest.exists():raise ValueError('Immutable pool destination already exists: '+str(dest))
    rows=read_json(config['source_ledger']);inventory=read_json(config['source_inventory'])
    canonical=[{k:r[k] for k in ('operator','root','scope_key')} for r in inventory['canonical_operators']]
    initial={r['id']:r for r in read_json(config['source_linkage_audit'])}
    dest.mkdir(parents=True)
    native_dest=dest/'native';native_dest.mkdir();native=Freezer(native_dest)
    tt_dest=dest/'ttgir';tt_dest.mkdir();tt=TTGIRFreezer(tt_dest)
    groups={};records=[];selected_rows=rows if limit is None else rows[:limit]
    for row in selected_rows:
        rec={'source_id':row['id'],'operator':row['operator'],'role':row.get('scope_role','primary'),
             'validation':copy.deepcopy(row['validation']),'input_sha256':digest(row['input']),
             'source_ledger_status':row.get('status'),'errors':[]}
        records.append(rec)
        try:
            case=read_json(row['input']);rec['scope_key']=_root(row,case,canonical)
            if not case['baseline']['kernels'] or not case['candidate']['kernels']:raise ValueError('Missing paired artifacts')
            rec['linkage']=verify_linkage(row,case,initial)
            rec['timing_source_hashes']=_source_hashes(row['validation'])
            with selection_only():label=truth.truth_from_spec(row['validation'])
            if label.get('semantic_control') or rec['role']!='primary':
                rec['status']='control_or_diagnostic';continue
            ratio=label.get('median_ratio_baseline_over_candidate')
            if ratio is None:
                improvement=label.get('median_improvement_percent')
                if improvement is not None:ratio=1+improvement/100
            if ratio is None or not math.isfinite(ratio) or ratio<=0:raise ValueError('Missing comparable observed point for candidate selection')
            rec['selection_ratio']=ratio
            if not rec['linkage']['verified']:
                rec['status']='insufficient_identity_evidence';rec['errors']=rec['linkage']['errors'];continue
            instance=neutral_instance(case['instance'])
            metas=[read_json(k['metadata']) for side in ('baseline','candidate') for k in case[side]['kernels']]
            targets=sorted({str(m.get('arch',m.get('target'))) for m in metas})
            # A different adapter or stage/component boundary is never silently joined.
            protocol={k:row['validation'].get(k) for k in ('adapter','collection','index','case_id','component','ci_unit','ci_encoding','samples_per_batch','batch_count')}
            # Different measurement files/batches retain separate identity; cross-file pairs stay intact.
            protocol['sources']=sorted(rec['timing_source_hashes'])
            key=identity([rec['scope_key'],row['operator'],instance,targets,protocol])
            group=groups.setdefault(key,{'id':key,'operator':row['operator'],'scope_key':rec['scope_key'],
                                        'instance':instance,'protocol':protocol,'variants':{},'comparisons':[]})
            frozen_native=native.case(case)
            try:frozen_tt=tt.case(case);tt_error=None
            except (OSError,ValueError,TypeError,KeyError,IndexError) as exc:frozen_tt=None;tt_error=str(exc)
            ids={}
            for side in ('baseline','candidate'):
                vid=variant_identity(case[side]);ids[side]=vid
                if vid not in group['variants']:
                    layers={'isa':dict(frozen_native[side])}
                    if frozen_native.get('upper_ir'):layers['isa']['upper_ir']=frozen_native['upper_ir'][side]
                    if frozen_tt:
                        layers['ttgir']=dict(frozen_tt[side])
                        if frozen_tt.get('upper_ir'):layers['ttgir']['upper_ir']=frozen_tt['upper_ir'][side]
                    else:layers['ttgir']={'kernels':[],'error':tt_error}
                    group['variants'][vid]={'layers':layers,'original_labels':[]}
                group['variants'][vid]['original_labels'].append({'label':row['validation'].get(side),'side':side,'source_id':row['id']})
            rec['status']='prepared';rec['group_id']=key;rec['variant_ids']=ids
            group['comparisons'].append(rec)
        except (OSError,ValueError,KeyError,TypeError,IndexError,ZeroDivisionError) as exc:
            rec['status']='insufficient_evidence';rec['errors'].append(str(exc))
    prepared=[]
    for key,group in sorted(groups.items()):
        variants=group['variants'];originals={vid for vid,v in variants.items() if any(
            x['side']=='baseline' and (x['label'] is None or x['label'] in ('baseline','equivalent','gluon_equivalent','gluon_baseline','baseline_gluon','equivalent_gluon','e0'))
            for x in v['original_labels'])}
        # Recover candidate observed costs only along measured comparisons; never invent cross-protocol timings.
        costs={vid:1. for vid in originals};changed=True
        while changed:
            changed=False
            for c in group['comparisons']:
                a,b=c['variant_ids']['baseline'],c['variant_ids']['candidate'];ratio=c['selection_ratio']
                if a in costs and b not in costs:costs[b]=costs[a]/ratio;changed=True
                elif b in costs and a not in costs:costs[a]=costs[b]*ratio;changed=True
        if len(originals)!=1 or len(variants)<2 or len(costs)!=len(variants):
            group['status']='insufficient_candidate_pool_evidence';group['reason']='Need one traceable original and >=2 distinct candidates connected by same-protocol measurements'
            group.pop('variants');prepared.append(group);continue
        original=next(iter(originals));best=min(costs,key=lambda v:(costs[v],v))
        chosen=list(dict.fromkeys([original,best]+sorted(variants,key=lambda v:(costs[v],v))))
        if selection_strategy=='pairwise':chosen=chosen[:5]
        elif selection_strategy!='independent-score':raise ValueError('Unknown selection_strategy')
        neutral={v:f'c{i:03d}' for i,v in enumerate(sorted(chosen))}
        candidates=[{'id':neutral[v],'layout_identity':v,'layers':variants[v]['layers']} for v in sorted(chosen)]
        request={'schema':'mix-request.v1','id':key,'instance':group['instance'],'candidates':candidates,
                 'read_contract':{},'comparison_kind':'layout_and_associated_configuration'}
        for layer in ('isa','ttgir'):
            files={}
            def close(value):
                if isinstance(value,dict):
                    for field,child in value.items():
                        if not field.startswith('original_'):close(child)
                elif isinstance(value,list):
                    for child in value:close(child)
                elif isinstance(value,str):
                    p=Path(value)
                    if not p.is_absolute() or not p.is_relative_to(dest) or not p.is_file():return
                    if str(p) in files:return
                    files[str(p)]=digest(p)
                    if p.suffix=='.json':close(read_json(p))
                    if p.name.startswith('kernel.'):
                        for name in ('kernel.py','kernel.source'):
                            adjacent=p.parent/name
                            if adjacent.is_file():files[str(adjacent)]=digest(adjacent)
            for candidate in candidates:close(candidate['layers'].get(layer,{}))
            request['read_contract'][layer]=files
        request_path=dest/'requests'/f'{key}.json';write_json(request_path,request)
        group.pop('variants');group['status']='ready';group['request']=str(request_path);group['request_sha256']=digest(request_path)
        group['candidate_ids']=neutral;group['original_candidate']=neutral[original];group['observed_best_candidate']=neutral[best]
        group['selection_costs']=costs;group['performance_informed_selection']=True
        prepared.append(group)
    root_counts=Counter(g['scope_key'] for g in prepared if g['status']=='ready')
    for r in canonical:r['ready_groups']=root_counts[r['scope_key']];r['status']='available' if r['ready_groups'] else 'insufficient_evidence'
    manifest={'schema':'mix-evaluation-pool.v1','selection_strategy':selection_strategy,'configuration':config,'source_ledger_sha256':digest(config['source_ledger']),
              'source_inventory_sha256':digest(config['source_inventory']),'roots':canonical,'groups':prepared,'records':records,
              'status_counts':dict(Counter(r['status'] for r in records)),
              'scope':{'canonical_roots':len(canonical),'logical_operators':len({r['operator'] for r in canonical}),
                       'source_comparisons':len(rows),'processed_comparisons':len(selected_rows),'catalog_expansion_separate':True}}
    write_json(dest/'manifest.json',manifest);native.save();tt.save()
    return {'manifest':str(dest/'manifest.json'),'ready_groups':sum(g['status']=='ready' for g in prepared),
            'status_counts':manifest['status_counts'],'scope':manifest['scope']}
