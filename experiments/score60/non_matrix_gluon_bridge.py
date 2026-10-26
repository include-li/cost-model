"""Narrow process-local workaround for a verified FlagTree name-lookup defect.

The fixed HCU extension's GluonLayouts constructor unconditionally requests
HCUMFMALayout/HCUWMMALayout, while its paired Python module exports AMD* names.
For this NON-MATRIX experiment only, install guards for the missing names.
Blocked/Slice decoding remains the original implementation. A real request for
an MFMA/WMMA layout raises immediately: no matrix semantics are aliased/guessed,
no compiler files or passes are modified, and no kernel is substituted.
"""
import re


def install(namespace=None):
    if namespace is None:
        from triton.experimental.gluon.language.amd import _layouts as namespace
    installed=[]
    for name in ('HCUMFMALayout','HCUWMMALayout'):
        if hasattr(namespace,name):continue
        def reject(self,*args,**kwargs):
            raise RuntimeError('A matrix layout was requested by a strictly non-matrix experiment; refuse instead of guessing')
        guard=type(name,(namespace.DistributedLayout,),{'__init__':reject,'__module__':__name__})
        setattr(namespace,name,guard);installed.append(name)
    return {'installed_missing_names':installed,'matrix_layout_construction_is_rejected':True,
            'compiler_files_modified':False,'compiler_passes_modified':False}


def verify_non_matrix_artifacts(ttgir,assembly):
    if re.search(r'#(?:ttg|gluon)\.[A-Za-z_]*(?:mfma|wmma)\b|\btt(?:g)?\.dot\b',ttgir,re.I):
        raise ValueError('Unexpected matrix operation/encoding in the non-matrix experiment')
    if re.search(r'^\s*v_(?:[A-Za-z0-9]+_)*(?:mfma|wmma)[A-Za-z0-9_]*\b',assembly,re.M|re.I):
        raise ValueError('Unexpected native matrix instruction in the non-matrix experiment')
