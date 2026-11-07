"""Common affine translation representation with explicit proof domains.

The root remains opaque: an exact SSA form and a distribution-prior signature
never acquire equality merely because their translations coincide.
"""
from collections import namedtuple


AffineAddressForm = namedtuple('AffineAddressForm', 'root shift')

def translate(form, delta):
    return AffineAddressForm(form[0], form[1] + delta) if form is not None else None


GeometryTranslation = namedtuple('GeometryTranslation', 'domain key origin')

def geometry_translation(hw, op, runtime=None):
    if runtime is None:
        from .geometry_reuse import translation_key
        result = translation_key(hw, op)
        domain = 'symbolic-full-grid'
    else:
        from .runtime_facts import translated_memory
        result = translated_memory(hw, op, runtime)
        domain = 'bound-runtime-frame'
    return GeometryTranslation(domain, *result) if result is not None else None
