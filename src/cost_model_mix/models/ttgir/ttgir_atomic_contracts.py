"""Independent LDS atomic contracts for TTGIR inference only.

The native Calibration and CLI are unchanged. A matched finite cohort pays one
measured completion endpoint; shared-address service is CU work and is NEVER
also divided by the number of SIMD/wave streams. No candidate backend payload,
physical allocation, operator latency, name, winner, or file hint is consulted.
"""
from ..._resources import reference_root, resource_path
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

from .calibration import Calibration, Price
from .safety import allowed_path, InputError

ATOMIC_RESOURCE='LDS_ATOMIC_SHARED'
DEFAULT_ASSET=reference_root('ttgir')/'calibration/ttgir_atomic_burst_887246_v2.json'


def resource_capacity(resource,waves):
    """Same resource scope in SCF, packets and the inherited stream envelope.

    The existing four-stream frontend assumptions are preserved, not tuned.
    New CU-shared atomic work (and pre-existing SFU) is not frontend work.
    """
    return max(1.,min(float(waves),4.)) if resource in ('VALU','SALU','MATRIX','VMEM','LGKM') else 1.


def interpolate(points,count):
    n=float(count);samples=sorted((int(k),float(v)) for k,v in points.items() if int(k)>0)
    if not math.isfinite(n) or not samples or n<samples[0][0] or n>samples[-1][0]:return None
    for k,v in samples:
        if n==k:return v,False
    for (a,va),(b,vb) in zip(samples,samples[1:]):
        if a<n<b:return va+(vb-va)*(n-a)/(b-a),True
    return None


@dataclass(frozen=True)
class AtomicCohort:
    price: Price
    completion: float
    service_work: float
    proof: dict


class AtomicContracts:
    def __init__(self,data,source):
        if data.get('schema')!='ttgir-independent-atomic-contracts.v2':raise InputError('Unsupported atomic hardware contract schema')
        if data.get('operator_results_used') is not False or data.get('candidate_backend_artifacts_used') is not False:
            raise InputError('Atomic contract cannot contain operator/backend prediction features')
        if data.get('target')!='hip:gfx936' or data.get('clock_domain')!='native_s_memtime_ticks' or data.get('wave_size')!=64 or data.get('active_lanes_per_wave')!=64:
            raise InputError('Atomic primitive target/clock/geometry mismatch')
        if not data.get('gates') or any(value is not True for value in data['gates'].values()):raise InputError('Atomic measurement gates not certified')
        self.source=source;self.data=data
        self.curves={(row['returning'],row['issued_waves'],row['unique_addresses_per_wave'],row['address_scene']):row for row in data['curves']}
        self.services={(row['returning'],row['unique_addresses_per_wave'],row['address_scene']):row for row in data['shared_services']}
        if len(self.curves)!=112:raise InputError('Missing/duplicate independently measured atomic conditions')

    def cohort(self,opcode,count,waves,unique,active_lanes=64,scene='shared_wave_addresses'):
        if opcode not in ('ds_add_u32','ds_add_rtn_u32') or count<=0 or active_lanes!=64:return None
        returning=opcode=='ds_add_rtn_u32'
        row=self.curves.get((returning,waves,unique,scene));service=self.services.get((returning,unique,scene))
        if row is None or service is None or service['scope']!='CU_shared_address_set' or not service['exact_wave_scaling_certificate']:return None
        done=interpolate(row['completion_medians'],count);issued=interpolate(row['issue_medians'],count)
        if done is None or issued is None:return None
        completion,completion_interpolated=done;issue,issue_interpolated=issued
        rate=service['cycles_per_native_request_per_issued_wave'];work=rate*count*waves
        proof={'contract':'Finite native LDS add-u32 cohort completion; independent shared-address service is CU-scoped, not four independent SIMD engines.',
            'source':self.source,'instruction':opcode,'returning':returning,'requests_per_issued_wave':count,'issued_waves':waves,
            'active_lanes_per_wave':active_lanes,'unique_addresses_per_wave':unique,'address_scene':scene,
            'measured_completion_delta_ticks':completion,'measured_last_issue_delta_ticks':issue,
            'service_cycles_per_native_request_per_issued_wave':rate,'CU_shared_service_work':work,
            'completion_interpolated':completion_interpolated,'issue_interpolated':issue_interpolated,
            'completion_extrapolated':False,'resource_capacity':1,
            'no_double_count':'Completion already includes issue/backpressure and drain; issue endpoint is diagnostic, not another latency fee.',
            'application_scene':'Actual address values are not observed; modulo-uniform routing is a disclosed scene, not a guarantee of input distribution.'}
        price=Price(completion,rate,ATOMIC_RESOURCE,self.source+':'+opcode+':finite cohort','measured_finite_atomic_cohort',proof['contract'])
        return AtomicCohort(price,completion,work,proof)

    def routing_anchor(self,opcode,count,waves,unique,active_lanes=64,scene='shared_wave_addresses'):
        """Condition-matched point for an explicit runtime routing estimate.

        Wide-address cohorts have valid completion measurements even though
        their one-wave and many-wave normalized rates differ. Use the slope
        for THIS measured wave count; never manufacture a wave-invariant
        certificate or weaken the strict cohort() contract.
        """
        exact=self.cohort(opcode,count,waves,unique,active_lanes,scene)
        if exact is not None:return exact
        if opcode not in ('ds_add_u32','ds_add_rtn_u32') or count<=0 or active_lanes!=64:return None
        row=self.curves.get((opcode=='ds_add_rtn_u32',waves,unique,scene))
        if row is None:return None
        done=interpolate(row['completion_medians'],count)
        issue=interpolate(row['issue_medians'],count)
        slope=row.get('completion_service_cycles_per_iteration')
        if done is None or issue is None or type(slope) not in (int,float) or not math.isfinite(slope) or slope<=0:return None
        completion,interpolated=done;work=slope*count
        proof={'contract':'Condition-matched finite LDS cohort anchor for an explicitly estimated runtime routing scene.',
            'source':self.source,'instruction':opcode,'returning':opcode=='ds_add_rtn_u32',
            'requests_per_issued_wave':count,'issued_waves':waves,'active_lanes_per_wave':64,
            'unique_addresses_per_wave':unique,'address_scene':scene,
            'measured_completion_delta_ticks':completion,'measured_last_issue_delta_ticks':issue[0],
            'completion_interpolated':interpolated,'completion_extrapolated':False,
            'service_basis':'completion slope conditioned on the measured anchor wave count',
            'service_cycles_per_anchor_iteration':slope,'CU_shared_service_work':work,
            'completion_fit_max_residual_ticks':row.get('completion_line_max_residual_ticks'),
            'exact_wave_scaling_certificate':False,'runtime_prior_anchor_only':True,
            'resource_capacity':1,'no_double_count':'Completion includes issue/backpressure and drain; issue endpoint is diagnostic only.'}
        price=Price(completion,slope/max(waves,1),ATOMIC_RESOURCE,self.source+':'+opcode+':wave-conditioned anchor',
                    'condition_matched_runtime_atomic_anchor',proof['contract'])
        return AtomicCohort(price,completion,work,proof)


class TTGIRCalibrationView:
    """Read once before the prediction firewall, share immutable data in witnesses."""
    def __init__(self,base,asset=DEFAULT_ASSET):
        self.base=base;self.asset_path=allowed_path(asset)
        payload=self.asset_path.read_bytes();self.asset_sha256=hashlib.sha256(payload).hexdigest()
        self.atomic_contracts=AtomicContracts(json.loads(payload),str(self.asset_path))
        self.hashes={**base.hashes,'ttgir_independent_atomic_887246_v2':self.asset_sha256}

    def __getattr__(self,key):return getattr(self.base,key)

    def atomic_burst_contract(self,*args,**kwargs):return self.atomic_contracts.cohort(*args,**kwargs)

    def atomic_routing_anchor(self,*args,**kwargs):return self.atomic_contracts.routing_anchor(*args,**kwargs)

    def manifest(self):
        result={**self.base.manifest(),'tables':dict(self.hashes)}
        result['ttgir_atomic_contract']={'asset':str(self.asset_path),'sha256':self.asset_sha256,
            'job':887246,'scope':'independent primitive conditions only; no operator or backend kernel features'}
        return result


def ttgir_calibration(base):
    if isinstance(base,TTGIRCalibrationView):return base
    # Controlled synthetic fixtures already declare their own complete physical
    # equations. Do not silently load real benchmark prices into those tests.
    return TTGIRCalibrationView(base) if isinstance(base,Calibration) else base
