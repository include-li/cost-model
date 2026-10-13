"""Prepare machine-readable raw contracts, without any operator I/O."""
from pathlib import Path
import json
from cost_model_mix.primitive_ranges import RawPrimitiveRanges
from cost_model_mix.storage import write_json
ROOT=Path(__file__).resolve().parents[1]
registry=RawPrimitiveRanges(ROOT/'data/prepared/primitive-ranges/manifest.json')
records=[]
for source in sorted(registry.files):records.append(registry.describe(source))
write_json(ROOT/'data/prepared/primitive-ranges/contracts.json',{'schema':'mix-raw-primitive-domains.v1','independent_of_operator_timings':True,'records':records})
print(json.dumps({'sources':len(records),'domains':sum(len(r['domains']) for r in records),'nonpositive_domains':sum(not d['positive'] for r in records for d in r['domains'])}))
