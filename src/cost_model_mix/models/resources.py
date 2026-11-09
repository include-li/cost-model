"""One target-resource and verified-launch context for both cost layers."""
from dataclasses import dataclass
import math
from .grid_domain import DomainError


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


def context(calibration,kernel,instance,upper_grid=None):
    hardware=calibration.device;resource=kernel.resources
    waves=resource['num_waves'];width=resource['wavefront_size'];units=hardware['compute_units']
    granule=int(hardware['allocation_granule_vgpr'])
    registers=math.ceil(max(resource['vgpr'],1)/granule)*granule
    limits=[float(hardware['max_blocks_per_cu']),hardware['max_waves_per_cu']/max(waves,1),
            hardware['vgpr_words_per_cu']/(registers*waves*width)]
    if resource['shared_bytes']:limits.append(hardware['lds_bytes_per_cu']/resource['shared_bytes'])
    resident=max(1,math.floor(min(limits)))
    if upper_grid is not None:
        grid=float(math.prod(upper_grid));proof='Actual launch extent from verified caller IR.'
    elif 'total_items' in instance.get('sizes',{}):
        grid=float(instance['sizes']['total_items']);proof='Declared source task extent; no invented launch dimensions.'
    else:raise DomainError('No verified launch extent; tensor dimensions are not a CTA-count estimate')
    active_cus=min(float(units),max(grid,0.));per_active=grid/active_cus if active_cus else 0.
    active=min(resident,per_active)
    evidence=[proof,'Target resource limits and per-active-CU residency; no occupancy multiplier.']
    evidence.extend(hardware.get('provisional_attributes',()))
    return Context(waves,resident,max(grid/units,0.),waves*active,grid,evidence,
                   tuple(upper_grid) if upper_grid is not None else (),active_cus)
