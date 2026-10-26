"""Conservative affected-region intervals, with explicit applicability gaps.

Primitive sample spans are not operator confidence intervals. An absent range
stays absent. Analytical slot assumptions are not promoted to measurements.
"""
from dataclasses import dataclass
from pathlib import Path
import csv, math, re
from .storage import read_json, digest

@dataclass(frozen=True)
class Interval:
    low: float
    high: float
    def __post_init__(self):
        if not math.isfinite(self.low+self.high) or self.low>self.high: raise ValueError('Invalid interval')
    def subtract(self,other):return Interval(self.low-other.high,self.high-other.low)
    def as_list(self):return [self.low,self.high]

class BoundRegistry:
    def __init__(self,contracts,calibration):
        if contracts.get('independent_of_operator_timings') is not True:raise ValueError('Bounds require independent primitive provenance')
        self.contracts=contracts.get('contracts',{});self.calibration=calibration
        self.cache={};self.evidence={};self.raw_domains={}
        raw=contracts.get('raw_domain_manifest')
        if raw:
            if digest(raw['path'])!=raw['sha256']:raise ValueError('Raw primitive domain manifest changed')
            data=read_json(raw['path'])
            if data.get('independent_of_operator_timings') is not True:raise ValueError('Raw primitive domains are not independent')
            self.raw_domains={r['source_file']:r for r in data['records']}
            # Prices retain original independent source URIs as provenance.
            source_map=read_json(raw['source_map'])
            for entry in source_map['records']:
                if entry['frozen'] in self.raw_domains:self.raw_domains[entry['original']]=self.raw_domains[entry['frozen']]
    def factor(self,price):
        source=price.get('source','');key=(source,price.get('evidence'))
        if key in self.cache:return self.cache[key]
        explicit=self.contracts.get(source)
        if explicit:
            path=Path(explicit['evidence_file'])
            if digest(path)!=explicit['evidence_sha256']:raise ValueError('Primitive bound evidence changed')
            factors=tuple(explicit['scale_bounds'])
            if not 0<=factors[0]<=1<=factors[1] or not math.isfinite(sum(factors)):raise ValueError('Invalid primitive scale bounds')
            self.evidence[source]={'file':str(path),'sha256':digest(path),'contract':explicit.get('metric_contract')}
            self.cache[key]=factors;return factors
        # Native scalar/VALU/SFU producers use a raw CSV with several count
        # settings, not a summary table. Retain exact metric/stream/wave/count
        # domains rather than treating count scaling as measurement noise.
        marker=source.find('.csv')
        raw=self.raw_domains.get(source[:marker+4]) if marker>=0 else None
        if raw and price.get('evidence')=='measured':
            if digest(raw['source_file'])!=raw['source_sha256']:raise ValueError('Primitive raw source drift')
            domains=[d for d in raw['domains'] if d['waves']==1 and
                     ((d['metric']=='dependent_normalized' and d['streams']==1) or
                      (d['metric'] in ('independent_issue','issue_constant_input') and d['streams']==8))]
            if domains and all(d['positive'] and d['point']>0 for d in domains):
                result=(min([1.]+[d['low']/d['point'] for d in domains]),max([1.]+[d['high']/d['point'] for d in domains]))
                self.cache[key]=result
                self.evidence[source]={'file':raw['source_file'],'sha256':raw['source_sha256'],
                                      'contract':'observed normalized variability within exact metric/stream/wave/count domains; nominal count-slope and applicability remain model assumptions',
                                      'domain_count':len(domains)}
                return result
        # Only explicit observed min/max spans in the selected primitive table
        # are usable; p5/p95 alone are diagnostics, not hard time guarantees.
        if price.get('evidence') not in ('measured','measured_burst_scene','measured_completion_context'):
            self.cache[key]=None;return None
        table=next((name for name in self.calibration.tables if source.startswith(name+':') or source==name),None)
        if table is None:self.cache[key]=None;return None
        rows=self.calibration.tables[table]
        tail=source[len(table):].lstrip(':')
        operation=tail.split(':')[0]
        rows=[r for r in rows if not operation or any(str(r.get(k))==operation for k in ('instruction','opcode','operation','kernel','op'))] or rows
        conditions=dict(re.findall(r'([\w]+)=([^: ]+)',tail))
        for k,v in conditions.items():
            matched=[r for r in rows if str(r.get(k))==v]
            if matched:rows=matched
        spans=[]
        for row in rows:
            for mid in row:
                if not mid.startswith('median_'):continue
                suffix=mid[len('median_'):]
                try:
                    m=float(row[mid]);lo=float(row['min_'+suffix]);hi=float(row['max_'+suffix])
                except (KeyError,ValueError,TypeError):continue
                if m>0 and 0<=lo<=m<=hi and math.isfinite(lo+hi):spans.append((lo/m,hi/m))
        result=(min([1.]+[x[0] for x in spans]),max([1.]+[x[1] for x in spans])) if spans else None
        self.cache[key]=result
        if result:self.evidence[source]={'table':table,'sha256':self.calibration.hashes[table],
                                        'contract':'observed primitive min/max variability under selected table conditions; model applicability remains explicit'}
        return result
    def side_interval(self,region,side,context):
        envelope=region.get(side+'_context_envelope')
        lookups=region.get(side+'_lookups',[])
        if envelope is None:raise ValueError('Missing affected-region envelope')
        missing=[];factors=[(1.,1.)]
        for lookup in lookups:
            price=lookup.get('price',{})
            factor=self.factor(price)
            if factor is None:missing.append({'source':price.get('source'),'evidence':price.get('evidence'),
                                            'opcode':lookup.get('opcode',lookup.get('primitive'))})
            else:factors.append(factor)
        service=max([0.]+list(envelope.get('service',{}).values()))
        tail=max(envelope.get('dependency_exposed',0.),service)+envelope.get('barrier',0.)
        length=max(context.get('incoming_blocks',1.),1.)
        cost=tail+(length-1)*service
        if cost<0 or not math.isfinite(cost):raise ValueError('Invalid affected-region cost')
        if cost and not lookups:missing.append({'source':'positive work without primitive lookup evidence'})
        # All operations in this retained causal suffix have monotone positive
        # latency/service contributions. Broad extrema cover every lookup,
        # not just a correlated low/low scenario.
        return Interval(cost*min(f[0] for f in factors),cost*max(f[1] for f in factors)),missing
    def analyze(self,prediction):
        total_b=Interval(0.,0.);total_c=Interval(0.,0.);gaps=[];regions=[]
        for kernel in prediction.get('kernel_differences',[]):
            if kernel.get('cancelled'):continue
            if kernel.get('discharged_symbolic_loop_gaps'):
                gaps.append({'source':'finite interval unavailable for symbolic all-count certificate'});continue
            for row in kernel.get('regions',[]):
                if row.get('cancelled'):continue
                if row.get('entire_stage_changed'):
                    gaps.append({'source':'changed-launch interval not independently calibrated'});continue
                b,bg=self.side_interval(row,'baseline',kernel.get('baseline_context',{}))
                c,cg=self.side_interval(row,'candidate',kernel.get('candidate_context',{}))
                total_b=Interval(total_b.low+b.low,total_b.high+b.high);total_c=Interval(total_c.low+c.low,total_c.high+c.high)
                gaps+=bg+cg;regions.append({'baseline':b.as_list(),'candidate':c.as_list()})
        delta=total_c.subtract(total_b)
        return {'baseline_interval':total_b.as_list(),'candidate_interval':total_c.as_list(),
                'difference_interval':delta.as_list(),'regions':regions,'missing_bound_evidence':gaps,
                'interval_kind':'affected-region conservative primitive/model range; not operator confidence probability'}

def decide(prediction,bounds,resolution=1e-9):
    if prediction.get('result')=='insufficient_evidence' or prediction.get('unpriced_differential'):
        return 'insufficient_evidence'
    if prediction.get('result')=='requires_isa':return 'requires_isa'
    if bounds['missing_bound_evidence']:return 'insufficient_evidence'
    lo,hi=bounds['difference_interval']
    if hi < -resolution:return 'right_better'
    if lo > resolution:return 'left_better'
    return 'indistinguishable'

def local_gap(bounds):
    b=bounds['baseline_interval'];c=bounds['candidate_interval']
    if min(b+c)<=0:return {'defined':False,'reason':'zero/negative affected cost or interval crosses zero'}
    bp=sum(b)/2;cp=sum(c)/2
    return {'defined':True,'value':max(bp,cp)/min(bp,cp)-1,'basis':'affected region only'}
