"""Validate existing source-only launch slices without relabeling their dialect.

A TTGIR projection deliberately excludes native payloads. Its source/shape
launch proof can still be checked against its *own* TTGIR identity. This is not
an importer for arbitrary handwritten call graphs and proves only one launch.
"""
from pathlib import Path
import hashlib


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_ttgir_launch_projection(ir, records, instance, symbol):
    """Return a rejection reason or None; read no assembly, metadata or timing."""
    if ir.get('dialect') != 'source_launch_geometry.v1':
        return 'Not a source launch projection'
    if len(records) != 1 or ir.get('scope') != 'single_native_launch_extent_not_full_callgraph':
        return 'A scalar launch slice proves exactly one modeled kernel extent'
    for field in ('handwritten_callgraph', 'operator_timing_used', 'gpu_body_execution', 'tensor_values_available'):
        if ir.get(field) is not False:
            return 'Source launch slice is not attested shape-only: ' + field
    if not ir.get('scalar_ssa_slice') or not ir.get('source_callback_proof'):
        return 'Source launch slice lacks a scalar dependency/callback proof'
    projection = ir.get('ttgir_projection', {})
    if projection.get('backend_payloads_available_to_predictor') is not False or projection.get('operator_measurements_read') is not False:
        return 'TTGIR launch projection lacks backend/timing isolation'
    if ir.get('automatic_scope_projection'):
        return 'A single-launch source slice cannot establish omitted multi-stage work'
    try:
        for key, digest in [('source', 'source_sha256'), ('producer', 'producer_sha256')]:
            if not ir.get(digest) or _sha(ir[key]) != ir[digest]:
                return 'Source launch projection provenance changed: ' + key
        for proof in ir.get('dependency_sources', []):
            if not proof.get('source_sha256') or _sha(proof['source']) != proof['source_sha256']:
                return 'Source launch dependency provenance changed'
        if not projection.get('producer_sha256') or _sha(projection['producer']) != projection['producer_sha256']:
            return 'TTGIR projection producer provenance changed'
        if _sha(records[0]['ttgir']) != ir.get('native_artifact_sha256', {}).get('ttgir'):
            return 'Source launch projection TTGIR binding changed'
        operations = ir['operations']
        if ir['launches'] != [0] or len(operations) != 1:
            return 'Source launch slice does not cover exactly one operation'
        launch = operations[0]
        if launch.get('op') != 'gpu.launch' or launch.get('ordinal') != 0 or launch.get('control_conditions'):
            return 'Source launch projection has unsupported operation/control'
        linked = launch['kernel_symbol']
        if not linked or not (symbol == linked or symbol.startswith(linked + '_')):
            return 'Source launch projection/TTGIR symbol identity differs'
        grid = launch['grid']
        if not isinstance(grid, list) or not 1 <= len(grid) <= 3 or any(type(n) is not int or n < 0 for n in grid):
            return 'Source launch projection grid is not instantiated'
        # Reuse the source-specialized input bindings, never runtime tensor
        # contents. A binding absent from the instance cannot be asserted equal;
        # the source producer already attests compiler-only constants.
        sizes = instance.get('sizes', {})
        def verify(value):
            if not isinstance(value, dict):
                return True
            for name, item in value.items():
                if type(item) is int and name in sizes and item != sizes[name]:
                    return False
                if isinstance(item, dict) and not verify(item):
                    return False
            return True
        if not verify(ir.get('input_bindings', {})):
            return 'Source launch specialization differs from the request instance'
        guards = ir.get('source_callback_proof', {}).get('control_guards', [])
        if guards:
            return 'Conditional source launch requires specialized control evidence'
    except (KeyError, TypeError, ValueError, OSError) as error:
        return 'Malformed source launch projection: ' + str(error)
    return None
