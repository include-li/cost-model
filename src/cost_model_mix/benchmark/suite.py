"""Serial, failure-tolerant process runner with full logs and real exit codes."""
from pathlib import Path
import os, shutil, subprocess, sys, time
from ..storage import read_json, write_json, digest, identity
from ..configuration import resolve_strategy, validate_modes
ROOT=Path(__file__).resolve().parents[3]

def run(pool_path,config_path,output,modes=None,selection_strategy=None):
    output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable suite output exists')
    config=read_json(config_path)
    if selection_strategy:config['prediction']['selection_strategy']=selection_strategy
    strategy=resolve_strategy(config['prediction'])
    modes=validate_modes(config['suite']['modes'] if modes is None else modes,strategy)
    pool=read_json(pool_path)
    baseline_proof=None
    if strategy=='independent-score' and config.get('evaluation',{}).get('pairwise_baselines'):
        from .selection_evaluate import baseline_preflight
        baseline_proof=baseline_preflight(pool,config['evaluation'])
    output.mkdir(parents=True)
    snapshot=output/'config.json';write_json(snapshot,config)
    code=output/'code';shutil.copytree(ROOT/'src',code,ignore=shutil.ignore_patterns('__pycache__'))
    # Module-local copied asset paths still point into this project; their hashes
    # are frozen below and checked again at the end of the run.
    freeze={str(p):digest(p) for p in (ROOT/'src').rglob('*.py')}
    freeze.update({str(p):digest(p) for p in (ROOT/'data/prepared/reference').rglob('*') if p.is_file()})
    # Freeze every requested layer and primitive input, not just source code.
    freeze[str(Path(pool_path).resolve())]=digest(pool_path)
    freeze[str(Path(config_path).resolve())]=digest(config_path)
    freeze.update({str(p):digest(p) for p in Path(config['prediction']['calibration_root']).rglob('*.csv')})
    bound_path=Path(config['prediction']['bound_contracts'])
    if not bound_path.is_absolute():bound_path=ROOT/bound_path
    freeze[str(bound_path)]=digest(bound_path)
    for contract in read_json(bound_path).get('contracts',{}).values():
        freeze[contract['evidence_file']]=digest(contract['evidence_file'])
    raw=read_json(bound_path).get('raw_domain_manifest')
    if raw:
        freeze[raw['path']]=digest(raw['path']);freeze[raw['source_map']]=digest(raw['source_map'])
        for row in read_json(raw['path'])['records']:freeze[row['source_file']]=row['source_sha256']
    cached=config['prediction'].get('isa_evidence_cache')
    if cached:
        if digest(cached['manifest'])!=cached['sha256']:raise ValueError('ISA cache manifest changed')
        freeze[cached['manifest']]=cached['sha256']
        cache_root=Path(cached['manifest']).resolve().parent
        for entry in read_json(cached['manifest'])['entries'].values():
            path=(cache_root/entry['file']).resolve()
            if not path.is_relative_to(cache_root):raise ValueError('ISA cache path escapes manifest directory')
            freeze[str(path)]=entry['sha256']
    for group in pool['groups']:
        if group['status']!='ready':continue
        freeze[group['request']]=digest(group['request'])
        if freeze[group['request']]!=group['request_sha256']:
            raise ValueError('Prepared request changed before suite: '+group['id'])
        for files in read_json(group['request'])['read_contract'].values():
            for path,expected in files.items():
                if path in freeze and freeze[path]!=expected:raise ValueError('Inconsistent frozen input identity')
                freeze[path]=expected
    changed_before=[p for p,h in freeze.items() if not Path(p).is_file() or digest(p)!=h]
    if changed_before:raise ValueError('Inputs changed before suite: '+repr(changed_before[:5]))
    if baseline_proof:freeze.update(baseline_proof['hashes'])
    statuses=[]
    write_json(output/'run_manifest.json',{'schema':'mix-run.v1','pool':str(Path(pool_path).resolve()),'pool_sha256':digest(pool_path),
                                          'configuration':config,'selection_strategy':config['prediction'].get('selection_strategy','pairwise'),'code_and_asset_hashes':freeze,'modes':modes,'status':'running'})
    for index,g in enumerate(pool['groups']):
        if g['status']!='ready':continue
        log=output/'logs'/(g['id']+'.log');log.parent.mkdir(parents=True,exist_ok=True)
        command=[sys.executable,'-m','cost_model_mix','predict-suite-group','--config',str(snapshot),
                 '--request',g['request'],'--output',str(output/'predictions'),'--modes',','.join(modes)]
        env=dict(os.environ,PYTHONPATH=str(ROOT/'src'))
        start=time.monotonic();timed_out=False
        with log.open('wb') as f:
            try:
                process=subprocess.Popen(command,stdout=f,stderr=subprocess.STDOUT,env=env,start_new_session=True)
                returncode=process.wait(timeout=config['suite'].get('per_group_timeout_seconds'))
            except subprocess.TimeoutExpired:
                # A bounded worker never owns remote jobs. Kill only its process
                # group, preserving the actual signal exit code and timeout fact.
                import signal
                os.killpg(process.pid,signal.SIGTERM)
                try:returncode=process.wait(timeout=5)
                except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);returncode=process.wait()
                timed_out=True
            except OSError as exc:returncode=127;f.write((str(exc)+'\n').encode())
        status={'group_id':g['id'],'log':str(log),'command':command,'exit_code':returncode,
                'timed_out':timed_out,'elapsed_seconds':time.monotonic()-start}
        write_json(log.with_suffix('.exit.json'),status)
        statuses.append(status);write_json(output/'statuses.json',statuses)
        print(f'group={g["id"]} exit_code={returncode} timeout={timed_out} elapsed={status["elapsed_seconds"]:.3f}',flush=True)
    changed=[p for p,h in freeze.items() if not Path(p).is_file() or digest(p)!=h]
    output_hashes={str(p):digest(p) for p in (output/'predictions').rglob('*.json')}
    run_manifest=read_json(output/'run_manifest.json');run_manifest.update(status='failed_input_mutation' if changed else 'finished',
                                                                         prediction_hashes=output_hashes,
                                                                         mutated_files=changed,statuses_path=str(output/'statuses.json'))
    write_json(output/'run_manifest.json',run_manifest)
    return {'output':str(output),'groups':len(statuses),'failed_groups':sum(s['exit_code']!=0 for s in statuses),
            'mutated_files':changed,'finished':not changed,'successful':not changed and all(s['exit_code']==0 for s in statuses)}
