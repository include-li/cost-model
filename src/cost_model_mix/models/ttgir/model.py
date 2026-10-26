"""Shared single-stage context and resource arithmetic for TTGIR scoring."""

from dataclasses import dataclass
import math

@dataclass
class Context:
    waves:int
    resident_blocks:float
    incoming_blocks:float
    effective_waves:float
    grid_estimate:float
    evidence:list
    grid_shape:tuple=()
    active_compute_units_estimate:float=0.

@dataclass
class Region:
    fingerprint:str
    kind_counts:dict
    resource_demand:dict
    critical_latency:float
    barrier_cycles:float
    unknown:dict
    lookups:list
    geometry:list
    warning:list

class TTGIRBaseModel:

    def __init__(self,calibration):self.cal=calibration;self.scene_cache={}

    def context(self,kernel,instance,upper_grid=None):
        h=self.cal.device;r=kernel.resources;w=r['num_waves'];ws=r['wavefront_size'];cu=h['compute_units']
        g=int(h.get('allocation_granule_vgpr',4));regs=math.ceil(max(r['vgpr'],1)/g)*g
        limits=[float(h.get('max_blocks_per_cu',16)),h.get('max_waves_per_cu',40)/max(w,1),h.get('vgpr_words_per_cu',196608)/(regs*w*ws)]
        if r['shared_bytes']:limits.append(h.get('lds_bytes_per_cu',65536)/r['shared_bytes'])
        resident=max(1,math.floor(min(limits)))
        sizes=instance.get('sizes',{});evidence=[]
        if upper_grid is not None:
            grid=float(math.prod(upper_grid));evidence.append('Actual launch extent from verified automatic upper IR, not supplied runtime grid.')
        elif 'total_items' in sizes:
            grid=float(sizes['total_items']);evidence.append('Problem task extent supplied with provenance; task/CTA identity requires upper launch verification.')
        else:
            # A provisional geometry envelope, not a hidden runtime measurement.
            extents=[float(v) for key,v in sizes.items() if isinstance(v,(int,float)) and not isinstance(v,bool) and v>0]
            grid=max(extents or [cu*resident]);evidence.append('Shape-derived workload envelope; exact launch expression not yet recovered.')
        incoming=max(grid/cu,0.)
        # A small grid does not give every CU a fractional wave. It occupies
        # fewer CUs, each with at least one whole workgroup. Service capacity
        # is per active CU; overall stream length remains a separate quantity.
        active_cus=min(float(cu),max(grid,0.));per_active=grid/active_cus if active_cus else 0.
        active=min(resident,per_active);ew=w*active
        evidence.append('Per-active-CU service occupancy; inactive CUs do not dilute a resident workgroup into fractional waves.')
        if h.get('provisional_attributes'):evidence.extend(h['provisional_attributes'])
        return Context(w,resident,incoming,ew,grid,evidence,tuple(upper_grid) if upper_grid is not None else (),active_cus)

    def _service_capacity(self,resource,context):
        # Latency hiding and service capacity are separate. The initial resource
        # capacity envelope is bounded by available waves, not a tuned op weight.
        if resource in ('VALU','SALU'):return max(1,min(context.effective_waves,4))
        if resource=='MATRIX':return max(1,min(context.effective_waves,4))
        if resource in ('VMEM','LGKM'):return max(1,min(context.effective_waves,4))
        return 1.0

    def _envelope(self,region,context):
        service={k:v/self._service_capacity(k,context) for k,v in region.resource_demand.items()}
        hiding=max(1,min(context.effective_waves,4))
        # Other waves hide aggregate pipeline stalls; they cannot shorten the
        # true RAW dependency chain of this wave/region. Dividing the critical
        # path by residency would violate its latency lower bound.
        exposed=region.critical_latency
        return max([exposed]+list(service.values())+[0])+region.barrier_cycles,{'service':service,'dependency_exposed':exposed,'barrier':region.barrier_cycles,'latency_hiding_waves':hiding,'critical_chain_not_divided_by_other_waves':True}
