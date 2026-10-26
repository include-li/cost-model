"""Freeze the lowered-artifact and compiler-provenance closure for a run.
No validation file or timing payload is imported. Copies keep original source
paths/hashes as provenance, while upper-IR proof references use immutable blobs.
"""
import hashlib,json,shutil
from pathlib import Path
from .storage import allowed_path, sha256
from ..projections import proof_bytes
class Freezer:
    def __init__(self,dest):
        self.root=Path(dest)/'inputs';self.root.mkdir();self.blobs=self.root/'provenance';self.blobs.mkdir();self.kernels=self.root/'kernels';self.kernels.mkdir();self.records=[];self.cache={}
    def blob(self,path):
        path=allowed_path(path);key=str(path.resolve())
        if key in self.cache:return self.cache[key]
        original_hash=sha256(path);raw,removed=proof_bytes(path);h=hashlib.sha256(raw).hexdigest();dest=self.blobs/(h+path.suffix)
        if not dest.exists():dest.write_bytes(raw)
        self.records.append({'original':key,'frozen':str(dest),'original_sha256':original_hash,'sha256':h,'removed_fields':removed});self.cache[key]=str(dest);return str(dest)
    def proof(self,p,field='source'):
        p['original_'+field]=p[field];original_hash=sha256(p[field]);p[field]=self.blob(p[field]);new_hash=sha256(p[field])
        for key in (field+'_sha256','sha256','frontend_sha256' if field=='producer' else field+'_sha256'):
            if key in p and p[key]==original_hash:
                p['original_'+key]=p[key];p[key]=new_hash
    def upper(self,path):
        original=allowed_path(path);ir=json.loads(original.read_text());self.proof(ir);self.proof(ir,'producer')
        for entry in ir.get('dependency_sources',[])+ir.get('automatic_module_bindings',[]):self.proof(entry)
        alias=ir.get('native_callable_aliases')
        if alias:self.proof(alias);self.proof(alias,'resolver')
        attestation=ir.get('backend_path_attestation')
        if attestation:self.proof(attestation)
        projection=ir.get('automatic_scope_projection',{})
        for proof in projection.get('omitted_native_stages',[]):self.proof(proof,'metadata');self.proof(proof,'amdgcn')
        for proof in projection.get('compiler_state_sources',[])+projection.get('native_registry_sources',[]):self.proof(proof)
        for op in ir.get('operations',[]):
            if op.get('op')=='host.opaque_gpu_effect':self.proof(op)
        data=(json.dumps(ir,indent=2)+'\n').encode();h=hashlib.sha256(data).hexdigest();dest=self.root/(h+'_upper.json');dest.write_bytes(data)
        self.records.append({'original':str(original),'frozen':str(dest),'original_sha256':sha256(original),'frozen_sha256':h,'kind':'genuine upper IR with immutable proof paths'});return str(dest)
    def kernel(self,record):
        original={key:allowed_path(path) for key,path in record.items()};hashes={key:sha256(path) for key,path in original.items()};tag=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest();folder=self.kernels/tag;folder.mkdir(exist_ok=True);frozen={}
        for key,path in original.items():
            out=folder/('metadata.json' if key=='metadata' else 'kernel.'+key)
            if not out.exists():shutil.copyfile(path,out)
            frozen[key]=str(out);self.records.append({'original':str(path),'frozen':str(out),'sha256':hashes[key],'kind':'native lowered input'})
        parent=original['amdgcn'].parent
        for name in ('kernel.py','kernel.source'):
            source=parent/name
            if source.is_file():
                out=folder/name
                if not out.exists():shutil.copyfile(source,out)
                self.records.append({'original':str(source),'frozen':str(out),'sha256':sha256(source),'kind':'automatic native callable signature source'})
        return frozen
    def case(self,data):
        data=json.loads(json.dumps(data))
        for proof in data.get('provenance',{}).get('historical_full_compiler_identity',[]):
            source=allowed_path(proof['source'])
            if sha256(source)!=proof['source_sha256']:raise ValueError('Historical compiler proof source changed')
            metadata=json.loads(source.read_text())
            if metadata.get('hash')!=proof['compiler_hash']:raise ValueError('Historical compiler key/proof differs')
            kernel=data[proof['side']]['kernels'][proof['stage']]
            for kind,expected in proof['native_artifact_sha256'].items():
                if sha256(kernel[kind])!=expected:raise ValueError('Historical native proof bundle changed')
            self.proof(proof)
        for side in ('baseline','candidate'):data[side]['kernels']=[self.kernel(r) for r in data[side]['kernels']]
        if data.get('upper_ir'):data['upper_ir']={key:self.upper(value) for key,value in data['upper_ir'].items()}
        return data
    def save(self):
        out=self.root/'closure_manifest.json';out.write_text(json.dumps({'validation_payloads_copied':False,'records':self.records},indent=2)+'\n');return str(out)
