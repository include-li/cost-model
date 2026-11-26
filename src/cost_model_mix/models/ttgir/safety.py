from pathlib import Path
import hashlib,json
from .project_paths import resolve_project_path, provenance_path
FORBIDDEN=(Path('/home/li/dcu/cost_model'),Path('/home/li/dcu/cost_model-v2'))
from ...inputs import InputError


class UnsupportedTarget(InputError):
    pass

def allowed_path(value):
    p=resolve_project_path(value).resolve()
    if any(p==root or p.is_relative_to(root) for root in FORBIDDEN):
        raise InputError('Forbidden legacy-model dependency: '+str(p))
    return p
def sha256(path):
    h=hashlib.sha256()
    with allowed_path(path).open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def provenance_sha256(path, expected):
    return sha256(provenance_path(path, expected))
def load_json(path):return json.loads(allowed_path(path).read_text())
METADATA_KEYS={'arch','backend_name','target','warp_size','num_warps','num_ctas','num_stages','waves_per_eu','shared','name','hash','triton_version','matrix_instr_nonkdim','kpack','mmac_layout_force','profile_scratch_size','profile_scratch_align','cluster_dims','allow_flush_denorm','optimize_epilogue','enable_fp_fusion'}
def project_metadata(data):
    if not isinstance(data,dict):return {}
    src=data.get('metadata',data)
    return {k:v for k,v in src.items() if k in METADATA_KEYS}
FORBIDDEN_FEATURES={'median_us','mean_us','time_us','latency_us','speedup','improvement','accepted','rejected','winner','ground_truth','timings','timing','samples_us','performance','final_performance_h3_vs_equivalent','trials'}
