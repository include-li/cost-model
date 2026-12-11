"""Primitive measurements, typed metrics and immutable provenance.
Only microbenchmark data is loaded here; operator results are forbidden.
"""
from ..._resources import reference_root, resource_path, prediction_config
from ..calibration_lookup import rows as _calibration_rows
from .. import bw1000_supplement as supplement
from .. import bw1000_gpu3 as gpu3
from ..buffer_l2_feed import load as load_buffer_l2_feed
from ..primitive_tables import (VMEM_ATOMIC_ASSET, VMEM_SADDR_ATOMIC_ASSET, PrimitiveMeasurements, cache_plateaus,
                                load_vmem_atomics, read_enqueue_topology, topology)
from ..bank_conflicts import memoized_phase_conflict,phase_rows,serialized_bank_price
from ..resource_scopes import issue_scope, service_scope, counter_for
from ...core.hardware_contract import HardwareContract
from .lds_dual_calibration import load_b64_dual
from .store_reload_calibration import read_store_window
from .vmem_line_burst import load_burst
from .vmem_strided_feed import load_strided_feed
from .wide_reply_calibration import NAME as wide_reply_asset, load as load_wide_reply
from .lds_broadcast_calibration import NAME as lds_broadcast_asset, load as load_lds_broadcast
from pathlib import Path
from dataclasses import dataclass,asdict
from statistics import median
from collections import defaultdict
import csv,math,json,re
from .safety import allowed_path,sha256,InputError

from typing import NamedTuple


class VmemMeasurement(NamedTuple):
    opcode: str
    width: int
    cache: str
    policy: str
    address_mode: str | tuple
    method: str


@dataclass(frozen=True)
class Price:
    latency:float
    interval:float
    resource:str
    source:str
    evidence:str='measured'
    notes:str=''
    service_interval:object=None
    issue_batch_cycles:tuple=()
    service_resource:object=None
    issue_scope:object=None
    service_scope:object=None
    counter:str=''
    measurement: VmemMeasurement | None = None

    def __post_init__(self):
        if self.issue_scope is None:
            object.__setattr__(self, 'issue_scope', issue_scope(self.resource))
        service_resource = self.service_resource or self.resource
        if self.service_scope is None:
            object.__setattr__(self, 'service_scope', service_scope(service_resource))
        if not self.counter:
            object.__setattr__(self, 'counter', counter_for(self.resource))
    def as_dict(self):
        values=(self.latency,self.interval,self.resource,self.source,self.evidence,self.notes,
                self.service_interval,self.issue_batch_cycles,self.service_resource,
                self.issue_scope,self.service_scope,self.counter)
        scalar=lambda value:type(value) in (int,float,str,type(None))
        pairs=self.issue_batch_cycles
        immutable=(type(pairs) is tuple and all(type(row) is tuple and len(row)==2 and
                   all(type(v) in (int,float) for v in row) for row in pairs))
        if all(scalar(v) for v in values[:7]+values[8:]) and immutable:
            result = dict(zip(('latency','interval','resource','source','evidence','notes','service_interval',
                             'issue_batch_cycles','service_resource','issue_scope','service_scope','counter'),values))
            if self.measurement is not None:
                result['measurement'] = self.measurement
            return result
        return asdict(self)

class Calibration:
    def attach_independent_calibration(self,calibration):
        """Share validated hardware probes, never a candidate native kernel."""
        self.independent_calibration=calibration
        self.primitive_prices.clear()
        self.hashes.update({'shared_independent_'+k:v for k,v in calibration.hashes.items()})
        p=calibration.generic_valu
        self.generic_valu=Price(p.latency,p.interval,p.resource,p.source,p.evidence,p.notes,
                               p.service_interval,tuple(p.issue_batch_cycles),p.service_resource)

    def __init__(self, root, device=None, *, measurements=None):
        self.root=allowed_path(prediction_config({'calibration_root':str(root)})['calibration_root'])
        if not (self.root/'manifest.json').is_file() and 'microbench' not in str(self.root):
            raise InputError('Legacy primitive tables require a declared microbenchmark root')
        hardware=reference_root()/'calibration/hardware_profile.json'
        self.device=device if device is not None else json.loads(hardware.read_text())
        self.measurements = PrimitiveMeasurements.for_root(self.root, self.device, InputError, measurements)
        self.tables = self.measurements.tables
        self.hashes = dict(self.measurements.hashes)
        self.measurement_contract = self.measurements.contract
        self.enqueue_topology = (
            read_enqueue_topology(self, hardware.parent/'vmem_enqueue_topology_gpu4.json', InputError)
            + read_enqueue_topology(self, hardware.parent/'vmem_load_enqueue_topology.json', InputError)
        )
        self.buffer_l2_feed = load_buffer_l2_feed(self.root, self.hashes, self.device, InputError)
        self.buffer_wide_default_reply = load_wide_reply(reference_root()/'calibration'/wide_reply_asset,
                                                        self.device,self.hashes,sha256,InputError)
        self.bw1000_narrow, self.bw1000_smem, self.bw1000_barrier = self.measurements.supplement
        self.gpu3_narrow, self.gpu3_smem, self.gpu3_smem_cohorts = self.measurements.gpu3
        self.lds_b64_dual = load_b64_dual(reference_root()/'calibration/lds_dual_b64',
                                          self.device,self.hashes,sha256,InputError)
        self.lds_uniform_b128 = load_lds_broadcast(reference_root()/'calibration'/lds_broadcast_asset,
                                                   self.device,self.hashes,sha256,InputError)
        self.vmem_store_reload_window = read_store_window(reference_root()/'calibration/vmem_store_reload',
                                                           self.device,self.hashes,sha256,InputError)
        self.vmem_line_burst = load_burst(reference_root()/'calibration/vmem_line_burst',
                                         self.device,self.hashes,sha256,InputError)
        self.vmem_strided_feed = load_strided_feed(reference_root()/'calibration/vmem_strided_feed',
                                                  self.device,self.hashes,sha256,InputError)
        if device is None:self.hashes['declared_target_hardware_profile']=sha256(hardware)
        sfu_path=reference_root()/'calibration/sfu_measurements.json'
        self.sfu={}
        if sfu_path.exists():
            self.sfu=json.loads(sfu_path.read_text()).get('ops',{})
            self.hashes['independent_sfu_880647']=sha256(sfu_path)
        division_path=reference_root()/'calibration/division_measurements.json'
        if division_path.exists():
            self.sfu.update(json.loads(division_path.read_text()).get('ops',{}))
            self.hashes['independent_division_880964']=sha256(division_path)
        iflag_path=reference_root()/'calibration/iflag_measurements.json'
        if iflag_path.exists():
            self.sfu.update(json.loads(iflag_path.read_text()).get('ops',{}))
            self.hashes['independent_rcp_iflag_881217']=sha256(iflag_path)
        atomic_path=reference_root()/'calibration/atomic_measurements.json'
        self.atomics=[]
        if atomic_path.exists():
            self.atomics=json.loads(atomic_path.read_text()).get('measurements',[])
            self.hashes['independent_atomic_881286']=sha256(atomic_path)
        self.vmem_atomics = {
            mode: load_vmem_atomics(hardware.parent / asset, self.device, self.hashes, InputError)
            for mode, asset in (('vgpr64', VMEM_ATOMIC_ASSET), ('sgpr_vgpr', VMEM_SADDR_ATOMIC_ASSET))
        }
        atomic_port = hardware.parent / 'vmem_atomic_device_word_gpu7.json'
        self.device_atomic_word_ticks = None
        if atomic_port.is_file():
            contract = json.loads(atomic_port.read_bytes())
            ticks = contract['device_ticks_per_wave']
            if (contract['schema'] != 'bw1000-hot-dword-atomic-port.v1'
                    or contract['target'] != 'gfx936' or contract['active_lanes_per_wave'] != 64
                    or contract['opcode'] != 'global_atomic_add'
                    or contract['returning'] is not True
                    or contract['unit'] != 's_memtime_timer_tick' or not math.isfinite(ticks) or ticks <= 0):
                raise InputError('Invalid device shared atomic word calibration')
            self.device_atomic_word_ticks = ticks
            self.hashes[atomic_port.name] = sha256(atomic_port)
        mmac_asset = hardware.parent / 'mmac_f32_16x16x8_gpu7.json'
        self.mmac_fp32 = None
        if mmac_asset.is_file():
            measured = json.loads(mmac_asset.read_bytes())
            latency, interval = measured['dependency_ticks'], measured['issue_ticks']
            if (measured['schema'] != 'bw1000-fp32-mmac-chains.v1'
                    or measured['opcode'] != 'v_mmac_16x16x8_f32'
                    or measured['target'] != 'gfx936' or measured['wave_size'] != 64
                    or measured['unit'] != 's_memtime_timer_tick'
                    or not all(math.isfinite(value) and value > 0 for value in (latency, interval))):
                raise InputError('Invalid FP32 MMAC calibration')
            self.mmac_fp32 = Price(latency, interval, 'MATRIX', mmac_asset.name,
                                   notes='One and four accumulator chains, paired N128 and N512 slopes.')
            self.hashes[mmac_asset.name] = sha256(mmac_asset)
        self.cache_knees=self._cache_knees()
        self.generic_valu=self._generic_valu()
        self.lookup_log=[]
        self.primitive_prices={}
        self.cache_immutable_prices=True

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
        rows=self.rows('lane_local/lane_summary.csv',instruction='2xv_add_f16',category='dependent',streams=1,waves=1)
        latency=median([self.number(r,'ticks_per_instruction') for r in rows if self.number(r,'ticks_per_instruction') is not None]) if rows else None
        rows=self.rows('lane_local/lane_summary.csv',instruction='2xv_add_f16',category='issue',streams=8,waves=1)
        interval=median([self.number(r,'ticks_per_instruction') for r in rows if self.number(r,'ticks_per_instruction') is not None]) if rows else None
        if latency is None or interval is None:raise InputError('Missing independent simple-VALU family measurement')
        return Price(latency,interval,'VALU','lane_local/lane_summary.csv:2xv_add_f16','mechanism_derived','Shared simple-vector-ALU class extrapolation; native F32/integer opcode-specific refinement is independent of operator labels.')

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
        if opcode == 'v_mmac_16x16x8_f32':
            return self.mmac_fp32
        kind = {
            'v_mmac_i32_16x16x32_i8': 'i8',
            'v_mmac_f32_16x16x16_bf16': 'bf16',
            'v_mmac_f32_16x16x16_f16': 'bf16',
        }.get(opcode)
        if kind is None:
            return None
        rows=self.rows('mma/stats.csv',config=kind+'_acc1');issue=self.rows('mma/stats.csv',config=kind+'_acc4')
        if not rows or not issue:raise InputError('No matrix-family primitive measurement')
        return Price(self.number(rows[0],'effective_cycle_per_mmac_median'),self.number(issue[0],'effective_cycle_per_mmac_median'),'MATRIX','mma/stats.csv:'+kind,'measured' if kind in opcode else 'mechanism_derived','F16 uses the independently measured BF16 schedule of the same native shape.')

    def barrier(self,waves):
        price = supplement.barrier_price(self, Price, waves)
        if price is not None:
            return price
        rows=self.tables.get('barrier_waitcnt/current/barrier_base.csv',[])
        if not rows:raise InputError('No barrier data')
        w=min(set(int(r['waves']) for r in rows),key=lambda x:abs(x-waves))
        val=median([self.number(r,'net_cycles_per_barrier') for r in rows if int(r['waves'])==w])
        return Price(max(val,0),max(val,0),'SYNC','barrier_waitcnt/current/barrier_base.csv:waves='+str(w))

    def atomic(self,opcode,operands,unique_addresses=None,address_mode=None):
        from ..primitive_tables import atomic_price
        return atomic_price(self,Price,opcode,operands,unique_addresses,address_mode)

    def price(self,inst,cache='L2',conflict=1):
        if inst.kind == 'smem_load':
            from ..primitive_tables import smem_price
            return smem_price(self, Price, inst)
        independent=getattr(self,'independent_calibration',None)
        if independent is not None and inst.kind in ('valu','conversion','lds_load','lds_store'):
            native=independent.price(inst,conflict=conflict)
            if native is None:
                return None
            return Price(native.latency,native.interval,native.resource,native.source,
                         'mechanism_derived_independent_native_primitive' if native.evidence == 'measured' else native.evidence,
                         'TTGIR-inferred opcode/operand witness; no candidate backend artifact. '+native.notes,
                         native.service_interval,tuple(native.issue_batch_cycles),native.service_resource)
        k=inst.kind
        if k=='matrix':return self.matrix(inst.opcode)
        if k=='shuffle':return self.shuffle(inst.opcode)
        if k in ('lds_load','lds_store'):return self.lds(inst.opcode,inst.width,conflict)
        if k.startswith('vmem') or k.startswith('scratch'):
            glc=bool(re.search(r'\bglc\b',inst.operands));slc=bool(re.search(r'\bslc\b',inst.operands))
            policy='glc_slc' if glc and slc else 'glc' if glc else 'slc' if slc else 'default'
            address=supplement.vmem_address_mode(inst.opcode, inst.operands)
            if (condition := getattr(inst, 'memory_condition', None)) is not None:
                policy, address = condition
            return self.vmem(inst.opcode,inst.width,'L1' if k.startswith('scratch') else cache,k.endswith('store'),policy,address)
        if k=='barrier':return self.barrier(1)
        if k=='wait':
            from ..primitive_tables import scalar_price
            return scalar_price(self,Price,wait=True)
        if k in ('control','salu'):
            from ..primitive_tables import scalar_price
            return scalar_price(self,Price)
        if k=='sfu':
            native=re.sub(r'_(?:e32|e64)$','',inst.opcode)
            row=self.sfu.get(native)
            if row:return Price(row['latency_increment_normalized'],row['issue_interval'],row.get('resource','SFU'),row['source_raw']+' / independent native primitive','measured',row['metric_contract'])
            return None
        if k == 'atomic':
            if inst.width != 4:
                return None
            condition = getattr(inst, 'memory_condition', None)
            unique = condition[1] if condition and condition[0] == 'warm-wave' else None
            return self.atomic(inst.opcode, inst.operands, unique_addresses=unique)
        if k == 'lds_atomic':
            return self.atomic(inst.opcode, inst.operands)
        if k=='instrumentation':return Price(0,0,'NONE','not a production primitive','mechanism_derived')
        return self.lane(inst.opcode)

    def manifest(self):return {'source_root':str(self.root),'tables':self.hashes,'device':self.device,'cache_knees':self.cache_knees,'measurement_unit':self.measurement_contract.get('unit','legacy_clock64_timer_tick'),'generic_valu':self.generic_valu.as_dict(),'hardware_contract':HardwareContract.from_device(self.device).__dict__,
        'independent_native_primitive_calibration':hasattr(self,'independent_calibration')}
