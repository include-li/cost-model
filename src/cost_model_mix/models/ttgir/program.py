"""TTGIR artifact, caller and compile facts shared without a scoring engine."""
import json

from .model import TTGIRBaseModel
from .safety import provenance_sha256, load_json, sha256
from .ttgir_ir import parse_program, program_artifacts
from .ttgir_atomic_contracts import ttgir_calibration
from .expression_reuse import (ExpressionFacts, LogicalFacts, acyclic_fact_graph,
                               expression_key, logical_fact_key)


class TTGIRProgramModel(TTGIRBaseModel):
    def __init__(self, calibration):
        super().__init__(ttgir_calibration(calibration))
        self.program_cache = {}
        self.expression_families = {}
        self.logical_families = {}

    def program(self,record):
        # No backend hash or cached native prediction participates in this key.
        artifacts = program_artifacts(record)
        key = tuple(artifacts)
        program = self.program_cache.get(key)
        if program is None or any(program.hashes[path] != entry[0] for path, entry in artifacts.items()):
            program = parse_program(artifacts)
            family_key = expression_key(program)
            family = self.expression_families.get(family_key)
            if family is None:
                if len(self.expression_families) >= 8:
                    self.expression_families.pop(next(iter(self.expression_families)))
                family = ExpressionFacts(family_key)
                self.expression_families[family_key] = family
            program.expression_facts = family if acyclic_fact_graph(program) else None
            if key not in self.program_cache and len(self.program_cache) >= 64:
                self.program_cache.pop(next(iter(self.program_cache)))
            self.program_cache[key] = program
        resolution=getattr(self,'iteration_resolution',None)
        program.analysis_policy=dict(getattr(self,'analysis_policy',{}))
        program.iteration_permissions = resolution.permissions.get(id(program), {}) if resolution is not None else {}
        from .runtime_estimates import prepare_dependencies
        prepare_dependencies(program)
        if not hasattr(program,'logical_fact_identity'):program.logical_fact_identity=logical_fact_key(program)
        logical_key=(program.logical_fact_identity,repr(program.analysis_policy))
        if logical_key not in self.logical_families:
            if len(self.logical_families)>=8:self.logical_families.pop(next(iter(self.logical_families)))
            self.logical_families[logical_key]=LogicalFacts()
        program.logical_facts=self.logical_families[logical_key]
        return program

    def check_caller(self, spec, instance):
        caller_path = spec.get('upper_ir')
        records = spec.get('kernels', [])
        count = len(records)
        if not caller_path:
            return 'Missing genuine caller IR.'
        try:
            ir = load_json(caller_path)
            dialect = ir.get('dialect')
            if dialect not in ('symbolic_python_caller.v1', 'host_ast_ssa.v1'):
                return 'Unsupported caller IR dialect.'
            if ir.get('handwritten_callgraph') is not False:
                return 'Caller graph must be automatically produced.'
            if dialect == 'symbolic_python_caller.v1' and (ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False):
                return 'Caller must be shape-only compilation, not runtime tensor observation.'
            if provenance_sha256(ir['source'], ir.get('source_sha256')) != ir.get('source_sha256'):
                return 'Caller source hash changed.'
            if provenance_sha256(ir['producer'], ir.get('frontend_sha256', ir.get('producer_sha256'))) != ir.get('frontend_sha256', ir.get('producer_sha256')):
                return 'Caller producer hash changed.'
            for dep in ir.get('dependency_sources', []) + ir.get('automatic_module_bindings', []):
                if provenance_sha256(dep['source'], dep.get('source_sha256')) != dep.get('source_sha256'):
                    return 'Caller dependency changed.'
            if ir.get('source_projection_proof'):
                for key, value in ir.get('bindings', {}).items():
                    if instance.get('sizes', {}).get(key) != value:
                        return 'Source caller specialization differs from case dimensions.'
                if ir.get('runtime_grid_supplied') is not False:
                    return 'Runtime grid injection is not a source projection.'
            ops = ir['operations']
            launches = [ops[i] for i in ir['launches']] if dialect == 'symbolic_python_caller.v1' else [{op['result']: op for op in ops}[i] for i in ir['launches']]
            if len(launches) != count:
                return 'Caller/kernel stage coverage differs.'
            if any((launch.get('control_conditions') for launch in launches)):
                return 'Caller control requires source specialization.'
            mapping = {}
            alias = ir.get('native_callable_aliases')
            if alias:
                if provenance_sha256(alias['source'], alias.get('source_sha256')) != alias.get('source_sha256') or provenance_sha256(alias['resolver'], alias.get('resolver_sha256')) != alias.get('resolver_sha256'):
                    return 'Source callable alias proof changed.'
                mapping = alias['aliases']
            for record, launch in zip(records, launches):
                name = self.program(record).symbol
                symbol = launch['kernel_symbol']
                linked = name == symbol or name.startswith(symbol + '_') or any(((name == fn or name.startswith(fn + '_')) and symbol in originals for fn, originals in mapping.items()))
                if not linked:
                    return 'Caller/TTGIR symbol identity is not established.'
                proof = launch.get('argument_formals_provenance')
                if proof and provenance_sha256(proof['source'], proof.get('source_sha256')) != proof.get('source_sha256'):
                    return 'Frontend argument signature source changed.'
            projection = ir.get('automatic_scope_projection', {})
            effects = [op for op in ops if op.get('op') == 'host.opaque_gpu_effect']
            for effect in effects:
                if provenance_sha256(effect['source'], effect.get('source_sha256')) != effect.get('source_sha256'):
                    return 'Source-opaque effect source changed.'
            if effects and (not projection.get('serial_default_stream_required')):
                return 'Common opaque cancellation needs serial source ordering.'
            omitted = projection.get('omitted_ttgir_stages', [])
            if projection.get('omitted_native_stages') and (not omitted):
                return 'Common stage proof must be projected to TTGIR, not native metadata.'
            for proof in omitted:
                if sha256(proof['ttgir']) != proof['ttgir_sha256']:
                    return 'Common TTGIR stage changed.'
        except (KeyError, ValueError, OSError, TypeError) as exc:
            return 'Invalid caller IR: ' + str(exc)
        return None

    def caller_instance(self,record,instance,launch):
        derived = json.loads(json.dumps(instance)); program = self.program(record)
        formals = launch.get('argument_formals')
        if formals:
            supplied = dict(zip(formals,enumerate(launch.get('arguments',[]))))
        else:
            # Standalone frontends can attach actual runtime formals directly
            # to caller IR; a missing adapter is not a license to read LLVM ABI.
            supplied = {v.name.lstrip('%'):(i,x) for i,(v,x) in enumerate(zip(program.arguments,launch.get('arguments',[])))}
        for formal in program.arguments:
            name = formal.name.lstrip('%'); entry = supplied.get(name)
            if entry is None: continue
            index,value = entry
            if isinstance(value,dict) and 'shape' in value:
                derived.setdefault('tensor_shapes',{})[name] = {'shape':value['shape'],'source':'verified automatic caller argument shape'}
            elif isinstance(value,(int,float)) and not isinstance(value,bool):
                proof = launch.get('argument_derivations',{}).get(str(index))
                if 'stride' not in name or isinstance(proof,dict) and proof.get('derivation') in ('source allocator','source view/slice propagation','source entry assert contiguity contract'):
                    derived.setdefault('sizes',{})[name] = value
                    if 'stride' in name: derived.setdefault('provenance',{}).setdefault('strides_derived_from_verified_source_ir',{})[name] = proof
        return derived
