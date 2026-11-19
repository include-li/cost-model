"""Shared single-stage context and resource arithmetic for TTGIR scoring."""

from dataclasses import dataclass
import math

from ..resources import Context,context as resource_context
from ...core.hardware_contract import HardwareContract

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

    def __init__(self,calibration):
        self.cal=calibration
        self.scene_cache={}
        self.hardware_contract=HardwareContract.from_device(getattr(calibration,'device',{}))

    def context(self,kernel,instance,upper_grid=None):
        return resource_context(self.cal,kernel,instance,upper_grid)

    def _service_capacity(self,resource,context):
        # Latency hiding and service capacity are separate. The initial resource
        # capacity envelope is bounded by available waves, not a tuned op weight.
        return self.hardware_contract.service_capacity(resource,context.effective_waves)

    def _envelope(self,region,context):
        service={k:v/self._service_capacity(k,context) for k,v in region.resource_demand.items()}
        hiding=max(1,min(context.effective_waves,4))
        # Other waves hide aggregate pipeline stalls; they cannot shorten the
        # true RAW dependency chain of this wave/region. Dividing the critical
        # path by residency would violate its latency lower bound.
        exposed=region.critical_latency
        return max([exposed]+list(service.values())+[0])+region.barrier_cycles,{'service':service,'dependency_exposed':exposed,'barrier':region.barrier_cycles,'latency_hiding_waves':hiding,'critical_chain_not_divided_by_other_waves':True}
