"""Copy independently measured raw/producer assets for typed range extraction."""
from pathlib import Path
import hashlib,json,shutil
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT.parent/'cost-model-isa/calibration'
TARGET=ROOT/'data/prepared/primitive-ranges'
records=[]
for folder in ['valu-register-885092','valu-wave-885074','sfu-880647','division-880964','iflag-881217']:
    base=SOURCE/folder
    chosen=list((base/'results').glob('*.csv'))+list((base/'results').glob('*.exit'))+list((base/'results').glob('*.exit_code'))
    chosen+=list((base/'logs').glob('*.run.log'))+list((base/'logs').glob('*.compile.exit_code'))+list((base/'logs').glob('*.asm.exit_code'))
    chosen+=list((base/'build').glob('*.s'))
    if (base/'probe.cpp').is_file():chosen.append(base/'probe.cpp')
    for original in sorted(set(chosen)):
        dest=TARGET/folder/original.relative_to(base);dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(original,dest)
        h=hashlib.sha256(original.read_bytes()).hexdigest()
        if hashlib.sha256(dest.read_bytes()).hexdigest()!=h:raise RuntimeError('Copy drift')
        records.append({'original':str(original.resolve()),'frozen':str(dest.resolve()),'sha256':h,'kind':'independent raw primitive/provenance asset'})
manifest={'schema':'mix-primitive-range-sources.v1','independent_of_operator_timings':True,'records':records}
(TARGET/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps({'copied_assets':len(records),'csv_files':sum(r['frozen'].endswith('.csv') for r in records),'total_bytes':sum(Path(r['frozen']).stat().st_size for r in records)}))
