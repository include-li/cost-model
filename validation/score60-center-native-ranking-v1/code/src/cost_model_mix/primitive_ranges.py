"""Independent raw primitive sample ranges, preserving measurement domains."""
from pathlib import Path
from collections import defaultdict
import csv,math,statistics
from .storage import read_json,digest

class RawPrimitiveRanges:
    def __init__(self,manifest):
        data=read_json(manifest)
        if data.get('independent_of_operator_timings') is not True:raise ValueError('Primitive range provenance is not independent')
        self.files={r['original']:(r['frozen'],r['sha256']) for r in data['records'] if r['frozen'].endswith('.csv')}
        self.cache={}
    def resolve(self,source):
        marker=source.find('.csv')
        if marker<0:return None
        original=source[:marker+4]
        return self.files.get(original)
    def describe(self,source):
        record=self.resolve(source)
        if record is None:return None
        path,expected=record
        if path in self.cache:return self.cache[path]
        if digest(path)!=expected:raise ValueError('Primitive raw source hash changed')
        groups=defaultdict(list)
        for row in csv.DictReader(Path(path).open()):
            required=('opcode','metric','streams','rounds','measured_ticks','control_ticks','effective_ticks')
            if any(k not in row for k in required):raise ValueError('Unsupported primitive raw schema')
            observed=float(row['measured_ticks'])-float(row['control_ticks'])
            if observed!=float(row['effective_ticks']):raise ValueError('Matched-control primitive delta corrupted')
            count=int(row['rounds'])*8*int(row['streams'])
            key=(row['opcode'],row['metric'],int(row['streams']),int(row.get('waves',1)),int(row['rounds']))
            value=observed/count
            if not math.isfinite(value):raise ValueError('Invalid primitive normalized sample')
            groups[key].append(value)
        domains=[]
        for (opcode,metric,streams,waves,rounds),values in sorted(groups.items()):
            point=statistics.median(values)
            domains.append({'opcode':opcode,'metric':metric,'streams':streams,'waves':waves,'rounds':rounds,
                            'sample_count':len(values),'low':min(values),'point':point,'high':max(values),
                            'positive':min(values)>0,'normalization':'matched-control ticks/(rounds*8*streams)'})
        result={'source_file':path,'source_sha256':expected,'domains':domains,
                'interpretation':'observed primitive min/max under exact count/stream/wave domains; not operator confidence intervals'}
        self.cache[path]=result
        return result
