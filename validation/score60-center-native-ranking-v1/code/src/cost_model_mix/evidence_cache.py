"""Read-only cache of completed, frozen original-ISA cost evidence.

Keys bind the exact comparison case, copied ISA source bytes, calibration
closure, and Python version. This is model evidence, never operator timing.
The cache manifest and each payload are integrity checked before reuse.
"""
from pathlib import Path
import sys

from .storage import digest, identity, read_json
from .models.isa_reference.output import expand_geometry


def isa_source_hash(root):
    package=Path(root)/'src/cost_model_mix/models/isa_reference'
    return identity({p.name:digest(p) for p in sorted(package.glob('*.py'))})


def evidence_key(case,source_hash,calibration_hashes):
    return identity({'schema':'mix-isa-evidence-key.v1','case':case,
                     'isa_source_hash':source_hash,'calibration':calibration_hashes,
                     'python':list(sys.version_info[:3])})


class FrozenISAEvidenceCache:
    def __init__(self,manifest_path,expected_sha256,source_hash):
        self.path=Path(manifest_path).resolve()
        if digest(self.path)!=expected_sha256:raise ValueError('ISA cache manifest hash changed')
        manifest=read_json(self.path)
        if not isinstance(manifest,dict) or manifest.get('schema')!='mix-isa-evidence-cache.v1':raise ValueError('Unknown ISA evidence cache schema')
        if manifest.get('isa_source_hash')!=source_hash:raise ValueError('ISA cache belongs to different ISA code')
        self.entries=manifest['entries']

    def path_for(self,key):
        row=self.entries.get(key)
        if row is None:return None
        path=(self.path.parent/row['file']).resolve()
        if not path.is_relative_to(self.path.parent):raise ValueError('ISA cache payload escapes its directory')
        return path

    def get(self,key):
        path=self.path_for(key)
        if path is None:return None
        row=self.entries[key]
        if digest(path)!=row['sha256']:raise ValueError('ISA cached evidence hash changed')
        payload=read_json(path)
        if not isinstance(payload,dict) or payload.get('key')!=key or payload.get('execution_status')!='completed':
            raise ValueError('ISA cache is not completed evidence for this input')
        evidence=expand_geometry(payload['evidence'])
        if identity(evidence)!=payload['evidence_sha256']:raise ValueError('ISA evidence reconstruction changed')
        return evidence
