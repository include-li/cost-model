"""Primitive measurements, typed metrics and immutable provenance.
Only microbenchmark data is loaded here; operator results are forbidden.
"""
from ..._resources import reference_root, resource_path, prediction_config
from ..calibration_lookup import rows as _calibration_rows
from .. import bw1000_supplement as supplement
from .. import bw1000_gpu3 as gpu3
from ..primitive_tables import load_tables, cache_plateaus, topology
from ..lds_wave_cohorts import derive_wave_cohorts
from pathlib import Path
from dataclasses import dataclass,asdict
from statistics import median
from collections import defaultdict
import csv,math,json,re
from ..bank_conflicts import memoized_phase_conflict,phase_rows,serialized_bank_price
from ..resource_scopes import issue_scope, service_scope, counter_for
from ...core.hardware_contract import HardwareContract
from .safety import allowed_path,sha256,InputError

@dataclass(frozen=True)
class Price:
    latency:float
    interval:float
    resource:str
    source:str
    evidence:str='measured'
    notes:str=''
    service_interval:float|None=None
    issue_batch_cycles:tuple=()
    service_resource:str|None=None
    issue_scope:str|None=None
    service_scope:str|None=None
    counter:str=''

    def __post_init__(self):
        if self.issue_scope is None:
            object.__setattr__(self, 'issue_scope', issue_scope(self.resource))
        service_resource = self.service_resource or self.resource
        if self.service_scope is None:
            object.__setattr__(self, 'service_scope', service_scope(service_resource))
        if not self.counter:
            object.__setattr__(self, 'counter', counter_for(self.resource))
    def as_dict(self):
        # All measured contracts have scalar fields and an immutable numeric
        # issue-batch tuple. Avoid recursive deepcopy per native instruction.
        values=(self.latency,self.interval,self.resource,self.source,self.evidence,self.notes,
                self.service_interval,self.issue_batch_cycles,self.service_resource,
                self.issue_scope,self.service_scope,self.counter)
        points=self.issue_batch_cycles
        immutable=(type(points) is tuple and all(type(v) in (int,float) or
                   type(v) is tuple and len(v)==2 and all(type(x) in (int,float) for x in v) for v in points))
        if all(type(v) in (int,float,str,type(None)) for v in values[:7]+values[8:]) and immutable:
            return dict(zip(('latency','interval','resource','source','evidence','notes','service_interval',
                             'issue_batch_cycles','service_resource','issue_scope','service_scope','counter'),values))
        return asdict(self)

class Calibration:
    def __init__(self,root,device=None):
        self.root=allowed_path(prediction_config({'calibration_root':str(root)})['calibration_root'])
        if not (self.root/'manifest.json').is_file() and 'microbench' not in str(self.root):
            raise InputError('Legacy primitive tables require a declared microbenchmark root')
        self.tables={};self.hashes={}
        hardware=reference_root('isa')/'calibration/hardware_profile.json'
        self.device=device if device is not None else json.loads(hardware.read_text())
        names=('lane_local/lane_summary.csv','wave_cross_lane/wave_summary.csv','mma/stats.csv','global_cache_lds/current/lds_core_performance.csv','global_cache_lds/current/lds_extended_performance.csv','global_cache_lds/current/lds_phase_model.csv','global_cache_lds/current/lds_throughput.csv','global_cache_lds/current/cache_capacity_curve.csv','global_cache_lds/current/global_dependent_latency.csv','global_cache_lds/current/global_bandwidth.csv','buffer_global/issue_summary.csv','buffer_global/issue_batches.csv','buffer_global/load_latency.csv','buffer_global/topology_summary.csv','buffer_global/active_lane_summary.csv','buffer_global/alignment_summary.csv','buffer_global/multiwave_summary.csv','barrier_waitcnt/current/barrier_base.csv')
        self.tables,self.hashes,self.measurement_contract=load_tables(self.root,names,InputError)
        self.bw1000_narrow, self.bw1000_smem, self.bw1000_barrier = supplement.load(
            self.root, self.hashes, self.device, InputError)
        self.gpu3_narrow, self.gpu3_smem, self.gpu3_smem_cohorts = gpu3.load(self.root, self.hashes, self.device, InputError)
        if device is None:self.hashes['declared_target_hardware_profile']=sha256(hardware)
        sfu_path=reference_root('isa')/'calibration/sfu_measurements.json'
        self.sfu={}
        if sfu_path.exists():
            self.sfu=json.loads(sfu_path.read_text()).get('ops',{})
            self.hashes['independent_sfu_880647']=sha256(sfu_path)
        division_path=reference_root('isa')/'calibration/division_measurements.json'
        if division_path.exists():
            self.sfu.update(json.loads(division_path.read_text()).get('ops',{}))
            self.hashes['independent_division_880964']=sha256(division_path)
        iflag_path=reference_root('isa')/'calibration/iflag_measurements.json'
        if iflag_path.exists():
            self.sfu.update(json.loads(iflag_path.read_text()).get('ops',{}))
            self.hashes['independent_rcp_iflag_881217']=sha256(iflag_path)
        native_path=reference_root('isa')/'calibration/native_primitive_measurements.json'
        self.native_primitives={}
        if native_path.exists():
            native_data=json.loads(native_path.read_text())
            if native_data.get('schema')!='bw1000-independent-native-primitives-v1' or native_data.get('independent_of_operator_timings') is not True:
                raise InputError('Native primitive table needs an independent hardware calibration contract.')
            self.native_primitives=native_data.get('ops',{})
            self.hashes['independent_native_primitives']=sha256(native_path)
        valu_path=reference_root('isa')/'calibration/valu_native_measurements.json'
        self.valu_native={}
        if valu_path.exists():
            valu_data=json.loads(valu_path.read_text())
            if valu_data.get('schema')!='bw1000-independent-native-valu-v1' or valu_data.get('independent_of_operator_timings') is not True:
                raise InputError('Native VALU curves need independently measured hardware provenance.')
            self.valu_native=valu_data['scenes'];self.hashes['independent_native_valu_885074_885092']=sha256(valu_path)
        atomic_path=reference_root('isa')/'calibration/atomic_measurements.json'
        self.atomics=[]
        if atomic_path.exists():
            self.atomics=json.loads(atomic_path.read_text()).get('measurements',[])
            self.hashes['independent_atomic_881286']=sha256(atomic_path)
        self.cache_knees=self._cache_knees()
        self.generic_valu=self._generic_valu()
        # Exact native immediate-offset burst calibration; no operator times.
        self.native_lds={};self.lds_wave_cohorts={};self.source_files={name:str(self.root/name) for name in self.hashes if (self.root/name).is_file()}
        for key,path in [('independent_sfu_880647',sfu_path),('independent_division_880964',division_path),('independent_rcp_iflag_881217',iflag_path),('independent_native_primitives',native_path),('independent_native_valu_885074_885092',valu_path),('independent_atomic_881286',atomic_path)]:
            if key in self.hashes:self.source_files[key]=str(path)
        burst_path=reference_root('isa')/'calibration/lds_native_burst_prices.json'
        if burst_path.exists():
            burst=json.loads(burst_path.read_text())
            if burst.get('schema') not in ('bw1000-independent-native-lds-price-v1','bw1000-independent-native-lds-price-v2','bw1000-independent-native-lds-price-v3') or burst.get('independent_of_operator_timings') is not True:raise InputError('Native LDS calibration needs an independent protocol')
            def add_source(key,path,expected=None):
                path=Path(path)
                if not path.is_absolute():path=reference_root('isa')/path
                path=allowed_path(path);actual=sha256(path)
                if expected is not None and actual!=expected:raise InputError('Native LDS calibration proof changed: '+str(path))
                self.hashes[key]=actual;self.source_files[key]=str(path)
            add_source('independent_native_lds_prices_'+str(burst['job_id']),burst_path)
            for field in ('evidence','producer','analyzer','protocol','phase_audit','measurement_source','raw_control','raw_control_measurements','opcode_inventory'):
                if field in burst:add_source('native_lds_'+field,burst[field],burst[field+'_sha256'])
            evidence=json.loads(Path(self.source_files['native_lds_evidence']).read_text())
            if evidence.get('complete') is not True or evidence.get('operator_timings_read') is not False:raise InputError('Native LDS raw/ISA/correctness evidence incomplete')
            self.native_lds=burst['ops']
            self.lds_wave_cohorts = derive_wave_cohorts(evidence)
            for opcode,entry in self.native_lds.items():
                profiles=entry.get('bank_profiles',{str(entry.get('bank_conflict',1)):entry})
                for conflict,row in profiles.items():
                    add_source('native_lds_csv_'+opcode+'_c'+conflict,row['source'],row['source_sha256'])
                    add_source('native_lds_asm_'+opcode+'_c'+conflict,row['native_asm'],row['native_asm_sha256'])
                    if row.get('raw_source'):add_source('native_lds_raw_'+opcode+'_c'+conflict,row['raw_source'],row['raw_source_sha256'])
                    if conflict=='1':
                        add_source('native_lds_csv_'+opcode,row['source'],row['source_sha256'])
                        add_source('native_lds_asm_'+opcode,row['native_asm'],row['native_asm_sha256'])
        self.lookup_log=[]

    @staticmethod
    def number(row,key,default=None):
        try:
            v=float(row[key]);return v if math.isfinite(v) else default
        except (ValueError,TypeError,KeyError):return default

    def rows(self,name,**conditions):
        return _calibration_rows(self,name,conditions)

    def _cache_knees(self):
        return cache_plateaus(self)

    def _generic_valu(self):
        if self.valu_native:
            row=self.valu_native['register']['v_add_u32']
            return Price(row['latency_increment_normalized'],row['issue_interval'],'VALU',row['source_raw']+':generic-simple-integer-VALU','mechanism_derived','Unmeasured simple VALU opcodes use the independently measured integer add register-source class; no operator-label coefficients. Multiwave data confirm approximately four aggregate service streams, not sixteen.')
        rows=self.rows('lane_local/lane_summary.csv',instruction='2xv_add_f16',category='dependent',streams=1,waves=1)
        latency=median([self.number(r,'ticks_per_instruction') for r in rows if self.number(r,'ticks_per_instruction') is not None]) if rows else None
        rows=self.rows('lane_local/lane_summary.csv',instruction='2xv_add_f16',category='issue',streams=8,waves=1)
        interval=median([self.number(r,'ticks_per_instruction') for r in rows if self.number(r,'ticks_per_instruction') is not None]) if rows else None
        if latency is None or interval is None:raise InputError('Missing independent simple-VALU family measurement')
        return Price(latency,interval,'VALU','lane_local/lane_summary.csv:2xv_add_f16','mechanism_derived','Shared simple-vector-ALU class extrapolation; native F32/integer opcode-specific refinement is independent of operator labels.')

    def native_valu(self,inst):
        native=re.sub(r'_(?:e32|e64)$','',inst.opcode)
        if not self.valu_native or native not in self.valu_native['register'] or inst.kind not in ('valu','conversion'):return None
        # The independent probes distinguish register-source and literal/inline
        # operand forms. Opcode suffix alone is not an operand-distribution or
        # winner feature. Unmeasured SGPR/inline substitutions are disclosed.
        operands=[v.strip().split(' ')[0] for v in inst.operands.split(',')[1:]]
        literal=False;nonregister=False
        for token in operands:
            if re.fullmatch(r'[vs](?:\d+|\[\d+:\d+\])|vcc|exec|scc',token):
                nonregister|=token.startswith('s');continue
            nonregister=True
            try:
                if token.lower().startswith('0x'):
                    number=int(token,16);signed=number if number<2**31 else number-2**32
                    if native.endswith('f32'):
                        import struct
                        number=struct.unpack('<f',struct.pack('<I',number&0xffffffff))[0]
                    else:number=signed
                else:number=float(token) if any(ch in token.lower() for ch in '.e') else int(token)
                inline=number in (0.,.5,1.,2.,4.,-.5,-1.,-2.,-4.) if native.endswith('f32') else isinstance(number,int) and -16<=number<=64
                if not inline:literal=True
            except (ValueError,OverflowError):pass
        scene='literal_inline' if literal and native!='v_fma_f32' else 'register'
        row=self.valu_native[scene][native]
        evidence='measured' if not nonregister else 'mechanism_derived'
        notes=row['metric_contract']+' '+('Exact measured register-source opcode family.' if not nonregister else 'Nearest independently measured operand/encoding form; arbitrary SGPR/inline operands are not claimed individually measured.')
        return Price(row['latency_increment_normalized'],row['issue_interval'],'VALU',row['source_raw']+':operand_scene='+scene,evidence,notes)

    def lane(self,opcode):
        key=opcode
        if opcode.startswith('v_perm_'):key='v_perm_b32'
        rows=self.rows('lane_local/lane_summary.csv',instruction=key,waves=1)
        dep=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='dependent' and r.get('streams')=='1']
        issue=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='issue' and r.get('streams')=='8']
        dep=[v for v in dep if v is not None and v>=0];issue=[v for v in issue if v is not None and v>=0]
        if dep:return Price(median(dep),median(issue) if issue else median(dep),'VALU','lane_local/lane_summary.csv:'+key)
        if opcode.startswith('v_cvt_'):
            rows=self.rows('lane_local/lane_summary.csv',instruction='v_cvt_f16_f32+v_cvt_f32_f16',waves=1)
            dep=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='dependent'];issue=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='issue' and r.get('streams')=='8']
            dep=[v for v in dep if v is not None];issue=[v for v in issue if v is not None]
            return Price(median(dep),median(issue) if issue else self.generic_valu.interval,'VALU','lane_local/lane_summary.csv:conversion pair','mechanism_derived','Conversion-family extrapolation from measured native per-instruction accounting.')
        return self.generic_valu

    def shuffle(self,opcode,pattern=None):
        key=opcode if opcode.startswith('ds_') else 'v_mov_b32_dpp'
        rows=self.rows('wave_cross_lane/wave_summary.csv',instruction=key,waves=1)
        if pattern:
            narrowed=[r for r in rows if r.get('pattern')==pattern]
            if narrowed:rows=narrowed
        dep=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='dependent' and r.get('streams')=='1']
        issue=[self.number(r,'ticks_per_instruction') for r in rows if r.get('category')=='issue' and int(r.get('streams',1))>=8]
        dep=[v for v in dep if v is not None];issue=[v for v in issue if v is not None]
        if not dep:return Price(self.generic_valu.latency,self.generic_valu.interval,'VALU','wave_cross_lane/wave_summary.csv','mechanism_derived','Fused DPP-family instruction.')
        return Price(max(dep),max(issue) if issue else max(dep),'LGKM' if key.startswith('ds_') else 'VALU','wave_cross_lane/wave_summary.csv:'+key,'measured' if pattern else 'scenario_assumed','Unspecified patterns retain the measured pattern-family envelope, without a routing distribution.')

    @serialized_bank_price
    def lds(self,opcode,width,conflict=1):
        entry=self.native_lds.get(opcode)
        native=entry.get('bank_profiles',{}).get(str(conflict)) if entry is not None and 'bank_profiles' in entry else entry
        # An exact native opcode need not exist in the historical width tables
        # (notably b96 and b16_d16_hi). Do not discard genuine new measurements.
        if native is not None and 'latency' in native and conflict==native['bank_conflict']:
            return Price(native['latency'],native['issue_interval'],'LGKM',native['source']+':native-complete-burst:conflict='+str(conflict),'measured',native['latency_metric']+'; '+native['notes'],native['completion_service_interval'],tuple(tuple(x) for x in native['issue_batch_cycles']))
        rows=[]
        for table in ('global_cache_lds/current/lds_core_performance.csv','global_cache_lds/current/lds_extended_performance.csv'):
            rows.extend((table,r) for r in self.rows(table,instruction=opcode,bank_conflict=conflict))
        if not rows:
            # Read/write width-family fallback from same target measured table.
            kind='write' if 'write' in opcode else 'read'
            for table in ('global_cache_lds/current/lds_core_performance.csv','global_cache_lds/current/lds_extended_performance.csv'):
                rows.extend((table,r) for r in self.tables.get(table,[]) if int(r['width_bytes'])==width and kind in r['instruction'] and int(r['bank_conflict'])==conflict)
        if not rows:raise InputError('No LDS measurement for '+opcode)
        t,r=rows[0]
        lat=self.number(r,'dependent_adjusted_median_cycles',self.number(r,'completion_adjusted_median_cycles',self.number(r,'completion_raw_median_cycles',0)))
        issue=self.number(r,'issue_steady_slope_cycles',self.number(r,'issue_low_load_slope_cycles',self.number(r,'issue_initial_interval_cycles',lat)))
        entry=self.native_lds.get(opcode)
        native=entry.get('bank_profiles',{}).get(str(conflict)) if entry is not None and 'bank_profiles' in entry else entry
        if native is not None and conflict==native['bank_conflict']:
            return Price(max(lat,0),native['issue_interval'],'LGKM',native['source']+':native-immediate-burst:conflict='+str(conflict),'measured','Separate issue frontend and completion service; dependent RAW latency retained from '+t+'. Single-wave finite profiles; multiwave raw samples/limitations retained.',native['completion_service_interval'],tuple(tuple(x) for x in native['issue_batch_cycles']))
        return Price(max(lat,0),max(issue,0),'LGKM',t+':'+r['instruction']+':conflict='+str(conflict),'measured' if r['instruction']==opcode else 'mechanism_derived')

    @memoized_phase_conflict
    def phase_conflict(self,opcode,geometry):
        from ..bank_conflicts import phase_bound
        return phase_bound(self,opcode,geometry)


    def vmem(self,opcode,width,cache='L2',store=False,policy='default',address_mode='offen'):
        if not store:
            price = supplement.narrow_price(self, Price, opcode, width, cache, policy, address_mode)
            if price is None:
                price = gpu3.narrow_price(self, Price, opcode, width, cache, policy, address_mode)
            if price is not None:
                return price
        address_mode = supplement.legacy_address_mode(address_mode)
        op='store' if store else 'load'
        path='buffer' if opcode.startswith(('buffer','scratch')) else 'global'
        rows=self.rows('buffer_global/issue_summary.csv',path=path,op=op,width_bytes=width)
        if not rows:rows=self.rows('buffer_global/issue_summary.csv',op=op,width_bytes=width)
        if not rows:raise InputError('No memory-width issue measurement '+opcode)
        r=rows[0];issue=self.number(r,'issue_interval_cycles',0)
        if store:
            # Drained batch tail is a completion context, not paid for every store.
            batches=self.rows('buffer_global/issue_batches.csv',path=path,op=op,width_bytes=width)
            latency=self.number(r,'n32_total_cycles_per_request',issue)
            return Price(max(latency,issue),issue,'VMEM','buffer_global/issue_summary.csv:'+r['instruction'],'measured','Store drain charged at synchronization/region endpoint, not once per instruction.')
        candidates=self.rows('buffer_global/load_latency.csv',path=path,width_bytes=width,state=cache)
        if not candidates:candidates=self.rows('buffer_global/load_latency.csv',width_bytes=width,state=cache)
        # Measurement contracts differ: do not pool descriptor/idxen/offen or
        # policy variants into an arbitrary median of unrelated experiments.
        exact=[r for r in candidates if r.get('policy')==policy and r.get('address_mode')==address_mode]
        matched=bool(exact)
        if not exact:
            exact=[r for r in candidates if r.get('address_mode')==address_mode]
        if not exact:exact=candidates
        method='dependent_delta_chain' if width<4 else 'direct_pointer_chase'
        chosen=[r for r in exact if r.get('method')==method]
        if chosen:exact=chosen
        finite=[self.number(r,'median') for r in exact if self.number(r,'median') is not None]
        if not finite:raise InputError('No memory latency measurement '+str((width,cache,policy,address_mode)))
        return Price(median(finite),issue,'VMEM','buffer_global/load_latency.csv:'+cache+':width='+str(width)+':'+address_mode+':'+method,'measured' if matched else 'mechanism_derived','Policy '+policy+'; '+('exact native mode/policy' if matched else 'nearest available policy at native address mode; no operator-specific latency')+'. Narrow delta-chain metrics retain their original contract.')

    def topology(self,width,store=False,active_lanes=64,lines=None,cache='L2',pattern=None,phase32_lines=None,path=None):
        return topology(self,width,store,active_lanes,lines,cache,pattern,phase32_lines,path)

    def matrix(self,opcode):
        kind='i8' if ('i8' in opcode or 'i32' in opcode) else 'bf16'
        rows=self.rows('mma/stats.csv',config=kind+'_acc1');issue=self.rows('mma/stats.csv',config=kind+'_acc4')
        if not rows or not issue:raise InputError('No matrix-family primitive measurement')
        return Price(self.number(rows[0],'effective_cycle_per_mmac_median'),self.number(issue[0],'effective_cycle_per_mmac_median'),'MATRIX','mma/stats.csv:'+kind,'measured' if kind in opcode else 'mechanism_derived','Non-BF16 floating format initially uses measured same-shape MMAC family; exact critical gaps require local-source audit/refinement.')

    def barrier(self,waves):
        price = supplement.barrier_price(self, Price, waves)
        if price is not None:
            return price
        rows=self.tables.get('barrier_waitcnt/current/barrier_base.csv',[])
        if not rows:raise InputError('No barrier data')
        available=set(int(r['waves']) for r in rows)
        if int(waves) not in available:
            raise InputError('No exact independent barrier wave count: '+str(waves))
        w=int(waves)
        val=median([self.number(r,'net_cycles_per_barrier') for r in rows if int(r['waves'])==w])
        return Price(max(val,0),max(val,0),'SYNC','barrier_waitcnt/current/barrier_base.csv:waves='+str(w))

    def atomic(self,opcode,operands,unique_addresses=None):
        from ..primitive_tables import atomic_price
        return atomic_price(self,Price,opcode,operands,unique_addresses)

    def price(self,inst,cache='L2',conflict=1,atomic_unique_addresses=None):
        native=re.sub(r'_(?:e32|e64)$','',inst.opcode)
        if native in self.native_primitives:
            row=self.native_primitives[native]
            latency=float(row['latency_increment_normalized']);interval=float(row['issue_interval'])
            if not math.isfinite(latency+interval) or latency<=0 or interval<=0:
                raise InputError('Invalid measured native primitive price: '+native)
            return Price(latency,interval,row['resource'],row['source_raw']+' / independent native primitive','measured',row['metric_contract']+' '+row.get('resource_assignment',''))
        measured_valu=self.native_valu(inst)
        if measured_valu is not None:return measured_valu
        k=inst.kind
        if k=='matrix':return self.matrix(inst.opcode)
        if k=='shuffle':return self.shuffle(inst.opcode)
        if k in ('lds_load','lds_store'):return self.lds(inst.opcode,inst.width,conflict)
        if k.startswith('vmem') or k.startswith('scratch'):
            glc=bool(re.search(r'\bglc\b',inst.operands));slc=bool(re.search(r'\bslc\b',inst.operands))
            policy='glc_slc' if glc and slc else 'glc' if glc else 'slc' if slc else 'default'
            address=supplement.vmem_address_mode(inst.opcode, inst.operands)
            return self.vmem(inst.opcode,inst.width,'L1' if k.startswith('scratch') else cache,k.endswith('store'),policy,address)
        if k=='barrier':return self.barrier(1)
        if k=='wait':
            from ..primitive_tables import scalar_price
            return scalar_price(self,Price,wait=True)
        if k == 'smem_load':
            from ..primitive_tables import smem_price
            return smem_price(self, Price, inst)
        if k in ('control','salu'):
            from ..primitive_tables import scalar_price
            return scalar_price(self,Price)
        if k=='sfu':
            native=re.sub(r'_(?:e32|e64)$','',inst.opcode)
            row=self.sfu.get(native)
            if row:return Price(row['latency_increment_normalized'],row['issue_interval'],row.get('resource','SFU'),row['source_raw']+' / independent native primitive','measured',row['metric_contract'])
            return None
        if k in ('atomic','lds_atomic'):return self.atomic(inst.opcode,inst.operands,atomic_unique_addresses)
        if k=='instrumentation':return Price(0,0,'NONE','not a production primitive','mechanism_derived')
        return self.lane(inst.opcode)

    def manifest(self):return {'source_root':str(self.root),'tables':self.hashes,'source_files':self.source_files,'device':self.device,'cache_knees':self.cache_knees,'measurement_unit':self.measurement_contract.get('unit','legacy_clock64_timer_tick'),'generic_valu':self.generic_valu.as_dict(),'hardware_contract':HardwareContract.from_device(self.device).__dict__}
