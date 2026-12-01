"""Source/ABI validation and comparison identity, independent of the scorer."""
from .models.ttgir.safety import UnsupportedTarget
from .storage import read_bound_json as read_json, identity
from .compiler_graph import comparison_proof, stages as compiler_stages
from .launch_projection import validate_ttgir_launch_projection


class Unscorable(ValueError):
    """Missing model evidence, distinct from an execution failure."""
    def __init__(self, message, code='insufficient_evidence', details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}

def _caller(model, spec, instance):
    records = spec.get('kernels', [])
    if not records:
        raise Unscorable('missing prepared kernel artifacts', 'missing_artifacts')
    upper = spec.get('upper_ir')
    if not upper:
        if len(records) != 1:
            raise Unscorable('multi-stage plan requires genuine caller IR', 'missing_caller')
        return [(records[0], instance, None)], [], [
            'complete supplied single-stage task; task-boundary completeness is an input-preparation obligation',
            'bare TTGIR uses declared CTA grid or interprets sizes.total_items as CTA count']
    ir = read_json(upper)
    if ir.get('dialect') == 'compiler_operator_graph.v1':
        try:
            return compiler_stages(model, spec, instance)
        except UnsupportedTarget:
            raise
        except (ValueError, KeyError, TypeError, OSError) as error:
            raise Unscorable(str(error), 'caller_rejected') from error
    if ir.get('dialect') == 'source_launch_geometry.v1' and hasattr(model, 'program'):
        reason = validate_ttgir_launch_projection(ir, records, instance, model.program(records[0]).symbol)
    else:
        reason = model.check_caller(spec, instance)
    if reason:
        raise Unscorable(reason, 'caller_rejected')
    ir = read_json(upper)
    if ir.get('dialect') == 'compiler_operator_graph.v1':
        try:
            return compiler_stages(model, spec, instance)
        except UnsupportedTarget:
            raise
        except (ValueError, KeyError, TypeError, OSError) as error:
            raise Unscorable(str(error), 'caller_rejected') from error
    operations = ir['operations']
    if ir.get('dialect') == 'host_ast_ssa.v1':
        by_id = {op['result']: op for op in operations}
        launches = [by_id[i] for i in ir['launches']]
    else:
        launches = [operations[i] for i in ir['launches']]
    projection = ir.get('automatic_scope_projection', {})
    terms = []
    # These cannot be pretended to have zero cost. Identical source/native
    # proofs define a shared additive offset, separately from priced hardware.
    omitted = projection.get('omitted_native_stages', []) + projection.get('omitted_ttgir_stages', [])
    effects = [op for op in operations if op.get('op') == 'host.opaque_gpu_effect']
    if omitted or effects:
        if not projection.get('serial_default_stream_required'):
            raise Unscorable('omitted work lacks a serial common-work contract', 'unproven_common_work')
        terms.append({'kind': 'source_proven_common_work', 'identity': identity([omitted, effects]),
                      'proof': projection, 'interpretation': 'unpriced additive term, not zero'})
    if len(records) > 1 and not projection.get('serial_default_stream_required'):
        # A genuine linear source launch trace has default-stream ordering.
        # Explicit stream changes/async operations are not covered by it.
        if any('stream' in str(op.get('op', '')).lower() or 'async' in str(op.get('op', '')).lower()
               for op in operations):
            raise Unscorable('overlapping/unknown multi-stream plan cannot be summed', 'unsupported_execution_graph')
    stages = []
    for record, launch in zip(records, launches):
        grid = launch.get('grid')
        if grid is not None and (not isinstance(grid, (list, tuple)) or
                any(not isinstance(x, int) or isinstance(x, bool) or x < 0 for x in grid)):
            raise Unscorable('caller grid is not instantiated', 'unbound_grid')
        stages.append((record, model.caller_instance(record, instance, launch), grid))
    assumptions = ['source launch order, serial default stream; no inter-stage cache-state simulation']
    if ir.get('scope'):
        assumptions.append('caller proof scope: '+str(ir['scope'])+'; a launch-extent proof alone is not a full-callgraph certificate')
    return stages, terms, assumptions

def comparison_domain(common_terms, *, compiler_graph=False):
    """Bind full cost contracts, not filenames/order of hash-checked evidence.

    The caller validator has already hash-checked these source and producer
    attestations. Preserve their content hashes and all execution semantics;
    canonicalize only the known provenance fields. Raw evidence stays intact.
    """
    terms = []
    for term in common_terms:
        normalized = dict(term)
        proof = term.get('proof')
        if term.get('kind') == 'source_proven_common_work' and isinstance(proof, dict):
            canonical = comparison_proof(proof) if compiler_graph else dict(proof)
            if compiler_graph:
                # The compiler's raw fixed-work digest also contains the paths.
                normalized['identity'] = identity(canonical)
            for field in ('compiler_state_sources', 'native_registry_sources'):
                rows = proof.get(field)
                if not isinstance(rows, list):
                    continue
                evidence = []
                for row in rows:
                    if isinstance(row, dict) and isinstance(row.get('sha256'), str) and row['sha256']:
                        evidence.append({key: value for key, value in row.items()
                                         if key not in ('source', 'original_source')})
                    else:
                        evidence.append(row)
                canonical[field] = sorted(evidence, key=identity)
            normalized['proof'] = canonical
        terms.append(normalized)
    return identity(terms)
