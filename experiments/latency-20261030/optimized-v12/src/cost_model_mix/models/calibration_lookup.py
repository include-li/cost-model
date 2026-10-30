"""Read-only indexed queries of independently hash-bound primitive tables."""

def rows(calibration,name,conditions):
    table=calibration.tables.get(name,[])
    # Fixtures/unbound mutable tables retain ordinary fresh evaluation.
    if name not in getattr(calibration,'hashes',{}):
        return [r for r in table if all(str(r.get(k))==str(v) for k,v in conditions.items())]
    cache=getattr(calibration,'_frozen_row_queries',None)
    if cache is None:cache={};calibration._frozen_row_queries=cache
    key=name,tuple(sorted((k,str(v)) for k,v in conditions.items()))
    old=cache.get(key)
    if old is not None and old[0] is table and old[1]==len(table):return list(old[2])
    selected=tuple(r for r in table if all(str(r.get(k))==str(v) for k,v in conditions.items()))
    if len(cache)>=4096:cache.clear()
    cache[key]=(table,len(table),selected)
    return list(selected)
