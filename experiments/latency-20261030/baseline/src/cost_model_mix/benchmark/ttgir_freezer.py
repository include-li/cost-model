"""Pure-TTGIR input/provenance projection and immutable closure freezing.

This migration adapter preserves genuine source caller IR, but removes native
metadata/state and replaces omitted-common-stage proofs with actual TTGIR
identity. It does not read any .llir/.amdgcn/.hsaco, resource metadata, or operator
measurement payload. Source signatures are used only to adapt the pre-existing
Python caller's full argument list to TTGIR runtime formals, never for costing.
"""
from pathlib import Path
import ast
import hashlib
import json
import shutil
import re

from ..models.ttgir.safety import allowed_path, sha256, InputError
from .source_record import check_source_record
from ..models.ttgir.ttgir_ir import read_program
from ..projections import proof_bytes
from ..models.ttgir.project_paths import resolve_project_path, provenance_path

BACKEND_SUFFIXES = {'.llir','.amdgcn','.hsaco','.cubin','.ptx','.bc','.s','.o'}
BACKEND_FIELDS = {'llir','amdgcn','hsaco','metadata','compiler_metadata','kernel_metadata','backend_path_attestation',
                  'compiler_state_sources','native_registry_sources','compiled_hash','metadata_sha256','native_sha256',
                  'same_compiler_hash_in_both_variants','vgpr','sgpr','private_bytes','profile_scratch_size','shared'}
ROOT = (Path(__file__).resolve().parents[3]/'data/prepared/reference/ttgir')


def relocate(path,root=ROOT):
    return allowed_path(resolve_project_path(path, root))


def strip_backend(data):
    if isinstance(data,dict): return {key:strip_backend(value) for key,value in data.items() if key not in BACKEND_FIELDS}
    if isinstance(data,list): return [strip_backend(value) for value in data]
    return data


def source_launch_override(case,record):
    """Attach source-produced caller IR without changing original case bytes.

    This is an identity/asset projection, never a cost-model operator dispatch.
    Both TTGIR bundle hashes must match; existing caller graphs are not silently
    replaced, and no numeric runtime grid is accepted by this interface.
    """
    if record is None:return case
    if record.get('id')!=case.get('id'):raise InputError('Source launch identity mismatch')
    if case.get('upper_ir'):raise InputError('Source launch override cannot replace an existing caller graph')
    for side in ('baseline','candidate'):
        hashes=[sha256(relocate(kernel['ttgir'])) for kernel in case[side]['kernels']]
        if hashes!=record.get('ttgir_hashes',{}).get(side):raise InputError('Source launch/TTGIR identity differs')
    caller=record.get('upper_ir',{})
    if set(caller)!= {'baseline','candidate'} or any(not isinstance(p,str) for p in caller.values()):raise InputError('Source caller paths, not numeric grids, are required')
    out=json.loads(json.dumps(case));out['upper_ir']={side:str(relocate(path)) for side,path in caller.items()}
    return out


class TTGIRFreezer:
    def __init__(self,dest,source_root=ROOT):
        self.dest = Path(dest); self.root = self.dest/'inputs'; self.root.mkdir(parents=True)
        self.blobs = self.root/'provenance'; self.blobs.mkdir(); self.kernels = self.root/'kernels'; self.kernels.mkdir()
        self.source_root = Path(source_root); self.records = []; self.cache = {}; self.programs = {}

    def source(self,path): return relocate(path,self.source_root)

    def blob(self,path,kind='source/frontend proof'):
        p = self.source(path)
        if p.suffix in BACKEND_SUFFIXES or p.name == 'metadata.json' or 'compiler_metadata' in p.parts:
            raise InputError('Backend artifact/resource metadata must not enter TTGIR closure: '+str(p))
        key = str(p)
        if key in self.cache: return self.cache[key]
        original_hash=sha256(p);raw,removed=proof_bytes(p);digest=hashlib.sha256(raw).hexdigest();dest=self.blobs/(digest+p.suffix)
        if not dest.exists():dest.write_bytes(raw)
        self.records.append({'original':key,'frozen':str(dest),'original_sha256':original_hash,'sha256':digest,'removed_fields':removed,'kind':kind});self.cache[key]=str(dest)
        return str(dest)

    def proof(self,entry,field='source',kind='source/frontend proof'):
        entry['original_'+field] = entry[field]
        expected = entry.get('frontend_sha256',entry.get('producer_sha256')) if field == 'producer' else entry.get(field+'_sha256',entry.get('sha256'))
        original=provenance_path(entry[field],expected,self.source_root)
        original_hash=sha256(original)
        if expected is not None and expected!=original_hash:raise InputError('Proof source hash changed before projection')
        entry[field]=self.blob(original,kind);new_hash=sha256(entry[field])
        for key in (field+'_sha256','sha256','frontend_sha256' if field=='producer' else field+'_sha256'):
            if key in entry and entry[key]==original_hash:
                entry['original_'+key]=entry[key];entry[key]=new_hash

    def kernel(self,record):
        stages = record.get('ttgir_stages') or []
        paths = [s.get('path') if isinstance(s,dict) else s for s in stages]
        if record.get('ttgir') and record['ttgir'] not in paths: paths.append(record['ttgir'])
        if not paths: raise InputError('Missing TTGIR in source case')
        frozen = []
        for path in paths:
            original = self.source(path)
            if original.suffix not in ('.ttgir','.mlir'): raise InputError('Invalid TTGIR process stage extension')
            digest = sha256(original); folder = self.kernels/digest; folder.mkdir(exist_ok=True); out = folder/('kernel'+original.suffix)
            if not out.exists(): shutil.copyfile(original,out)
            self.records.append({'original':str(original),'frozen':str(out),'sha256':digest,'kind':'TTGIR process stage'})
            frozen.append(str(out))
        result = {'ttgir':frozen[-1]}
        if len(frozen)>1: result['ttgir_stages'] = [{'path':p,'ordinal':i} for i,p in enumerate(frozen)]
        return result

    def signature(self,record,launch):
        program = read_program({'ttgir':str(self.source(record['ttgir']))})
        parent = self.source(record['ttgir']).parent
        source = next((parent/n for n in ('kernel.py','kernel.source') if (parent/n).is_file()),None)
        if source:
            try: tree = ast.parse(source.read_text())
            except SyntaxError: tree = ast.Module(body=[],type_ignores=[])
            functions = [n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
            matches = [fn for fn in functions if fn.name == program.symbol or program.symbol.startswith(fn.name+'_')]
            fn = max(matches,key=lambda n:len(n.name)) if matches else functions[0] if len(functions)==1 else None
            if fn:
                launch['argument_formals'] = [v.arg for v in fn.args.posonlyargs+fn.args.args]
                launch['argument_formals_provenance'] = {'source':self.blob(source,'automatic frontend signature source'),'source_sha256':sha256(source),
                                                        'derivation':'actual GPU callable source AST; runtime formals cross-checked against TTGIR'}
                return
        # The source caller can itself carry formals; otherwise retain a direct
        # runtime ABI only when no constexpr positional arguments were dropped.
        if len(launch.get('arguments',[])) == len(program.arguments):
            launch['argument_formals'] = [v.name.lstrip('%') for v in program.arguments]

    def upper(self,path,kernels):
        original = self.source(path); ir = json.loads(original.read_text())
        projection = ir.get('automatic_scope_projection',{})
        omitted = projection.get('omitted_native_stages',[])
        ttgir_proofs = []
        # Re-freezing an already pure TTGIR caller must retain its common-stage
        # proofs, rather than erase them because no native locator remains.
        for original_proof in projection.get('omitted_ttgir_stages',[]):
            proof=json.loads(json.dumps(original_proof))
            ttgir=self.source(proof['ttgir'])
            if sha256(ttgir)!=proof.get('ttgir_sha256'):raise InputError('Omitted TTGIR stage proof hash changed')
            proof['ttgir']=self.blob(ttgir,'omitted-common TTGIR stage proof')
            ttgir_proofs.append(proof)
        for proof in omitted:
            # The suffix is an identity locator only. No native bytes or
            # compiler-resource metadata are read to reconstruct the proof.
            ttgir = self.source(proof['amdgcn']).with_suffix('.ttgir')
            if not ttgir.is_file(): raise InputError('Missing TTGIR for common omitted stage; native proof is not sufficient: '+str(ttgir))
            index = proof['operation_index']; launch = ir['operations'][index]
            launch = {key:value for key,value in launch.items() if key in ('kernel_symbol','arguments','keywords','grid','argument_derivations')}
            ttgir_proofs.append({'ttgir':self.blob(ttgir,'omitted-common TTGIR stage proof'),'ttgir_sha256':sha256(ttgir),'operation_index':index,'launch':launch})
        ir = strip_backend(ir)
        if ir.get('automatic_scope_projection'):
            ir['automatic_scope_projection'].pop('omitted_native_stages',None)
            ir['automatic_scope_projection']['omitted_ttgir_stages'] = ttgir_proofs
            ir['automatic_scope_projection']['method'] = 'source caller scope; omitted stages require identical TTGIR bytes and identical launch arguments/grid'
        launches = [ir['operations'][i] for i in ir.get('launches',[])] if ir.get('dialect') == 'symbolic_python_caller.v1' else []
        for record,launch in zip(kernels,launches):
            self.signature(record,launch)
            # An existing signature proof can survive a migration when the
            # original frontend file is not adjacent to the frozen TTGIR. Its
            # path must still be re-frozen into this run's read allow-list.
            if launch.get('argument_formals_provenance'):
                self.proof(launch['argument_formals_provenance'])
        self.proof(ir); self.proof(ir,'producer')
        for entry in ir.get('dependency_sources',[])+ir.get('automatic_module_bindings',[]): self.proof(entry)
        for operation in ir.get('operations',[]):
            if operation.get('op') == 'host.opaque_gpu_effect': self.proof(operation)
        alias = ir.get('native_callable_aliases')
        if alias:
            # Only a callable-name identity map survives the projection. The
            # native-registry JSON (which may mix backend state) is not read or
            # copied. Projection attestation is explicit, not misattributed to
            # the old registry producer.
            aliases = alias['aliases']; producer = Path(__file__).resolve()
            ir['native_callable_aliases'] = {'aliases':aliases,'source':self.blob(producer),'source_sha256':sha256(producer),
                                            'resolver':self.blob(producer),'resolver_sha256':sha256(producer),
                                            'derivation':'project existing automatic source callable map; retain identity names only, cross-check names with TTGIR symbols'}
        producer = Path(__file__).resolve()
        ir['ttgir_projection'] = {'producer':self.blob(producer),'producer_sha256':sha256(producer),'source_upper_sha256':sha256(original),
                                 'backend_payloads_available_to_predictor':False,'operator_measurements_read':False}
        data = (json.dumps(ir,indent=2)+'\n').encode(); digest = hashlib.sha256(data).hexdigest(); out = self.root/(digest+'_upper.json'); out.write_bytes(data)
        self.records.append({'original':str(original),'frozen':str(out),'original_sha256':sha256(original),'frozen_sha256':digest,'kind':'source caller IR projected to pure TTGIR scope'})
        return str(out)

    def case(self,data):
        check_source_record(data); data = json.loads(json.dumps(data)); original_kernels = {side:data[side]['kernels'] for side in ('baseline','candidate')}
        if data.get('upper_ir'):
            data['upper_ir'] = {side:self.upper(data['upper_ir'][side],original_kernels[side]) for side in ('baseline','candidate')}
        for side in ('baseline','candidate'): data[side]['kernels'] = [self.kernel(record) for record in original_kernels[side]]
        data['schema'] = 'bw1000-ttgir-delta-v1'
        data['provenance'] = {'kind':'TTGIR-only projection of the unchanged comparison identity','backend_features_projected':False,'timing_features_projected':False}
        audit_ttgir_case(data)
        return data

    def save(self):
        out = self.root/'closure_manifest.json'
        out.write_text(json.dumps({'inference_layer':'TTGIR','backend_artifacts_copied':False,'backend_resource_metadata_copied':False,'validation_payloads_copied':False,'records':self.records},indent=2)+'\n')
        return str(out)


def audit_ttgir_case(case):
    check_source_record(case)
    for side in ('baseline','candidate'):
        for record in case[side]['kernels']:
            if set(record)-{'ttgir','ttgir_stages'}: raise InputError('Non-TTGIR kernel field in strict input: '+str(set(record)-{'ttgir','ttgir_stages'}))
            for path in [record.get('ttgir')]+[s.get('path') if isinstance(s,dict) else s for s in record.get('ttgir_stages',[])]:
                if path and allowed_path(path).suffix not in ('.ttgir','.mlir'): raise InputError('Non-TTGIR kernel path in strict input')
    return {'ttgir_only':True,'backend_payloads_required':False}
