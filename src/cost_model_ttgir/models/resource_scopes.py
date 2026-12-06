"""Primitive work units and the target's independent execution domains.

The scalar/vector arithmetic and transcendental calibrations are single-wave
measurements. An SFU instruction's measured wave interval already includes its
quarter-rate execution; it is not a CU-wide serialized transaction. LDS atomic
service, SYNC and other explicitly shared budgets remain CU-scoped.
"""

from ..core.hardware_contract import GFX936


SIMD_RESOURCES = frozenset(('VALU', 'SALU', 'MATRIX', 'VMEM', 'LGKM', 'SFU'))
SHARED_RESOURCES = frozenset(('LDS_MEMORY', 'LDS_ATOMIC_SHARED', 'VMEM_ATOMIC_CU', 'SYNC'))


def issue_capacity(resource, available_waves):
    return GFX936.issue_capacity(resource, available_waves)


def service_capacity(resource, available_waves):
    return GFX936.service_capacity(resource, available_waves)


def resource_scope(resource):
    if resource in SIMD_RESOURCES:
        return 'simd_issue'
    if resource in SHARED_RESOURCES or resource.startswith('MEMORY_'):
        return 'cu_or_device_shared'
    return 'serial'


def counter_for(resource):
    if resource in ('VMEM', 'VMEM_ATOMIC_CU') or resource.startswith('MEMORY_'):
        return 'vmem'
    if resource in {'LGKM', 'LDS_MEMORY', 'LDS_ATOMIC_SHARED'}:
        return 'lgkm'
    return ''


def issue_scope(resource):
    return 'simd_issue' if resource in SIMD_RESOURCES else resource_scope(resource)


def service_scope(resource):
    return resource_scope(resource)
