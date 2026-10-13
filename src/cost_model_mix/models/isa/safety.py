from pathlib import Path
import hashlib,json
PROJECT_ROOT=(Path(__file__).resolve().parents[4]/'data/prepared/reference/isa')
# The copied workspace must never fall back to its legacy sibling.
FORBIDDEN=(Path('/home/li/dcu/cost_model'),Path('/home/li/dcu/cost_model-v2'),PROJECT_ROOT.parent/'cost_model-op')
class InputError(ValueError):pass

def allowed_path(value):
    p=Path(value).expanduser().resolve()
    if any(p==root or p.is_relative_to(root) for root in FORBIDDEN):
        raise InputError('Forbidden legacy-model dependency: '+str(p))
    return p

def sha256(path):
    h=hashlib.sha256()
    with allowed_path(path).open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()

def load_json(path):return json.loads(allowed_path(path).read_text())

METADATA_KEYS={'arch','backend_name','target','warp_size','num_warps','num_ctas','num_stages','waves_per_eu','shared','name','hash','triton_version','matrix_instr_nonkdim','kpack','mmac_layout_force','profile_scratch_size','profile_scratch_align','cluster_dims','allow_flush_denorm','optimize_epilogue','enable_fp_fusion'}
def project_metadata(data):
    if not isinstance(data,dict):return {}
    src=data.get('metadata',data)
    return {k:v for k,v in src.items() if k in METADATA_KEYS}

FORBIDDEN_FEATURES={'median_us','mean_us','time_us','latency_us','speedup','improvement','accepted','rejected','winner','ground_truth','timings','timing','samples_us','performance','final_performance_h3_vs_equivalent','trials'}
def check_case(data):
    allowed={'schema','id','baseline','candidate','instance','changed_layout_locations','provenance','upper_ir'}
    extra=set(data)-allowed
    if extra:raise InputError('Unknown case fields: '+','.join(sorted(extra)))
    def walk(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if k in FORBIDDEN_FEATURES:raise InputError('Performance/label leakage: '+k)
                walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(data)
    instance=data.get('instance',{})
    permitted_instance={'sizes','tensor_shapes','provenance'}
    if set(instance)-permitted_instance:
        raise InputError('Unsupported/manual instance context: '+','.join(sorted(set(instance)-permitted_instance)))
    forbidden_size_keys={'programs','grid','strides','stride','grid_x','grid_y','num_warps','num_stages','waves_per_eu','cache_hit_rate','addresses','dependencies','distribution'}
    disguised=[key for key in instance.get('sizes',{}) if any(token in key.lower() for token in ('stride','address','cache_hit','dependency','distribution'))]
    if disguised:raise InputError('Manual runtime context is not a problem dimension: '+','.join(disguised))
    for formal,binding in instance.get('tensor_shapes',{}).items():
        if isinstance(binding,dict) and set(binding)-{'shape','source','dtype','provenance'}:
            raise InputError('Tensor binding admits shapes/dtype provenance only, not observed strides/addresses or tensor values: '+formal)
    if set(instance.get('sizes',{})) & forbidden_size_keys:
        raise InputError('Launch/address/runtime context cannot be disguised as problem dimensions.')
    for side in ('baseline','candidate'):
        if side not in data:raise InputError('Missing '+side)
        for kernel in data[side].get('kernels',[]):
            for key in ('ttgir','llir','amdgcn','metadata'):
                if kernel.get(key):allowed_path(kernel[key])
    return data
