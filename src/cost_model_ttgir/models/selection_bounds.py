"""Source/primitive envelopes for finite-CTA pruning, without GPU labels.

The endpoints assume this model's inferred single-CTA DAG and primitive
contracts. They are not hardware timing confidence limits, an allocator proof,
or an oracle for unavailable runtime payloads.
"""
import math


def region_lower(model,region,context,upper):
    if not getattr(context,'grid_shape',()):return upper,{'scope':'uninstantiated launch; retain supplied model point'}
    blocks=max(1,math.ceil(context.grid_estimate/max(context.active_compute_units_estimate,1.)))
    resident=min(blocks,max(1,int(context.resident_blocks)))
    savings=getattr(region,'eliminable_demand',{})
    services={family:max(0.,value-savings.get(family,0.))/model._service_capacity(family,context)
              for family,value in region.resource_demand.items()}
    dependency=max(0.,region.critical_latency-getattr(region,'eliminable_latency',0.))
    work=blocks*max(services.values(),default=0.)
    lifetime=math.ceil(blocks/resident)*dependency
    lower=min(upper,max(work,lifetime,dependency))
    return lower,dict(scope='fixed inferred SSA/primitive service envelope',
        CTAs_on_completion_CU=blocks,resident_CTA_limit=resident,
        resource_work_lower=work,dependency_lifetime_lower=lifetime,
        single_CTA_dependency_lower=dependency,eliminable_resource_work=dict(savings),
        eliminable_dependency_tail=getattr(region,'eliminable_latency',0.),
        statistical_confidence_interval=False,physical_register_allocation_proved=False)
