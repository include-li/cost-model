"""Copy data-independent reference regression tests, with explicit omissions."""
from pathlib import Path
import hashlib, json, re
ROOT=Path(__file__).resolve().parents[1]
records=[]
for layer in ['isa','ttgir']:
    folder=ROOT/'tests'/('reference_'+layer);folder.mkdir(exist_ok=True)
    for src in sorted((ROOT.parent/('cost-model-'+layer)/'tests').glob('test*.py')):
        text=src.read_text()
        if src.name!='test_ttgir_hardware.py' and re.search(r'\bROOT\b|parents\[|/home/li/dcu|from tools|import tools|sys\.path|fixtures/',text):
            records.append({'source':str(src),'status':'not_copied','reason':'requires project-specific data/tool/path fixtures; not silently counted as verified'});continue
        dest=folder/src.name
        transformed=text.replace('cost_model_op.',f'cost_model_mix.models.{layer}.')
        if src.name=='test_ttgir_hardware.py':transformed=transformed.replace('Path(__file__).resolve().parents[1]','Path(__file__).resolve().parents[2]')
        dest.write_text(transformed)
        records.append({'source':str(src),'mix_path':str(dest.relative_to(ROOT)),'source_sha256':hashlib.sha256(text.encode()).hexdigest(),
                        'migrated_sha256':hashlib.sha256(transformed.encode()).hexdigest(),'status':'copied','modification':'import namespace only'})
(ROOT/'docs/reference-test-map.json').write_text(json.dumps(records,indent=2)+'\n')
print(json.dumps({'copied':sum(r['status']=='copied' for r in records),'omitted':sum(r['status']=='not_copied' for r in records)}))
