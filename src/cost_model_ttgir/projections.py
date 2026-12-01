"""Performance-free proof snapshots, produced only during data preparation."""
import hashlib,json
from pathlib import Path
from .inputs import _FORBIDDEN

def proof_bytes(path):
    path=Path(path);raw=path.read_bytes();removed=[]
    if path.suffix=='.json':
        data=json.loads(raw)
        def strip(value,location=''):
            if isinstance(value,dict):
                result={}
                for key,child in value.items():
                    if key.lower().replace('-','_') in _FORBIDDEN:removed.append(location+'.'+key)
                    else:result[key]=strip(child,location+'.'+key)
                return result
            if isinstance(value,list):return [strip(child,location+'[]') for child in value]
            return value
        projected=strip(data)
        if removed:
            projected['ttgir_proof_projection']={'original_content_sha256':hashlib.sha256(raw).hexdigest(),
                                                'removed_field_paths':removed,'operator_values_available':False}
            raw=(json.dumps(projected,indent=2,sort_keys=True)+'\n').encode()
    return raw,removed
