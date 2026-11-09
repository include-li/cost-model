"""Primitive work units and the target's independent SIMD issue domains.

The scalar/vector arithmetic and transcendental calibrations are single-wave
measurements. An SFU instruction's measured wave interval already includes its
quarter-rate execution; it is not a CU-wide serialized transaction. LDS atomic
service, SYNC and other explicitly shared budgets remain CU-scoped.
"""

SIMD_RESOURCES = frozenset(('VALU', 'SALU', 'MATRIX', 'VMEM', 'LGKM', 'SFU', 'LDS_MEMORY'))


def service_capacity(resource, available_waves):
    return max(1., min(float(available_waves), 4.)) if resource in SIMD_RESOURCES else 1.
