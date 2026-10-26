"""Lossless large-geometry deduplication for reproducible batch artifacts.

Calculation is never truncated. Repeated lane maps are stored once by content
hash; each reference can be expanded to the original exact JSON structure.
Prediction labels/prices/CI/shape scopes are untouched by this storage codec.
"""
import hashlib,json

GEOMETRY_ARRAY_KEYS={'lds_lane_offsets'}

def compact_geometry(result):
    pool={};objects={}
    def visit(value,key=None):
        if isinstance(value,list) and key in GEOMETRY_ARRAY_KEYS and len(value)>64:
            identity=id(value)
            if identity not in objects:
                encoded=json.dumps(value,separators=(',',':'),sort_keys=True).encode()
                digest=hashlib.sha256(encoded).hexdigest();objects[identity]=digest
                if digest not in pool:pool[digest]=value
            return {'geometry_array_ref':objects[identity]}
        if isinstance(value,dict):return {k:visit(v,k) for k,v in value.items()}
        if isinstance(value,list):return [visit(x) for x in value]
        return value
    compact=visit(result)
    if pool:
        compact['geometry_array_storage']={'schema':'lossless_geometry_arrays.v1','hash':'sha256 canonical sorted-key compact JSON','arrays':pool}
    return compact

def expand_geometry(result):
    storage=result.get('geometry_array_storage') or {};pool=storage.get('arrays',{})
    if storage and storage.get('schema')!='lossless_geometry_arrays.v1':raise ValueError('Unknown geometry storage schema')
    verified=set()
    def visit(value):
        if isinstance(value,dict) and set(value)=={'geometry_array_ref'}:
            key=value['geometry_array_ref']
            if key not in pool:raise ValueError('Missing complete geometry array')
            if key not in verified:
                digest=hashlib.sha256(json.dumps(pool[key],separators=(',',':'),sort_keys=True).encode()).hexdigest()
                if digest!=key:raise ValueError('Geometry content identity mismatch')
                verified.add(key)
            return pool[key]
        if isinstance(value,dict):return {k:visit(v) for k,v in value.items() if k!='geometry_array_storage'}
        if isinstance(value,list):return [visit(x) for x in value]
        return value
    return visit(result)
