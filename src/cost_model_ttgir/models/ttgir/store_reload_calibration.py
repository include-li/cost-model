"""Verify the independent default buffer-store/global-load L2 witness."""
import csv
import json
import re


def read_store_window(root,device,hashes,sha256,error):
    manifest=root/'manifest.json'
    if not manifest.is_file() or str(device.get('gcnArchName','gfx936')).split(':',1)[0]!='gfx936':
        return 0
    try:
        m=json.loads(manifest.read_text())
    except (OSError, ValueError) as exc:
        raise error('Malformed store-reload manifest') from exc
    if (m.get('schema')!='gfx936-verified-store-reload-cache-window-v1' or m.get('operator_timing_inputs')!=[]
            or m.get('gfx_arch')!='gfx936' or m.get('bytes_per_line')!=64
            or m.get('writer')!='buffer_store_dwordx4' or m.get('reader')!='global_load_dword'
            or m.get('assembly_qualifier')!='default'
            or set(m.get('files_sha256',{}))!={'probe.cpp','samples.csv','emitted.s'}):
        raise error('Unsupported independent store-reload probe')
    for name,want in m['files_sha256'].items():
        if not (root/name).is_file():raise error('Missing store-reload probe input: '+name)
        actual=sha256(root/name)
        if actual!=want:raise error('Store-reload probe input identity changed: '+name)
        hashes['vmem_store_reload/'+name]=actual
    hashes['vmem_store_reload/manifest']=sha256(manifest)
    code=(root/'emitted.s').read_text()
    if not re.search(r'\bbuffer_store_dwordx4\b[^\n]*\boffen\s*(?:\n|$)',code) or not re.search(
            r'\bglobal_load_dword\b[^\n]*\boff\s*(?:\n|$)',code):
        raise error('Store-reload assembly does not contain the default target pair')
    gaps=(0,1<<20,4<<20,8<<20,16<<20); reps=11; table={}
    if m.get('intervening_bytes')!=list(gaps) or m.get('repeats')!=reps:
        raise error('Store-reload probe sample domain changed')
    with (root/'samples.csv').open(newline='') as f:
        for row in csv.DictReader(f):
            try:
                k=tuple(int(row[x]) for x in ('mode','glc','intervening_bytes','repeat'))
                t=int(row['clock64_ticks'])
                correct=row['correct']
            except (ValueError, KeyError, TypeError) as exc:
                raise error('Malformed store-reload sample') from exc
            if k in table or correct!='1' or t<=0:
                raise error('Unverified store-reload sample')
            table[k]=t
    if set(table)!={(m,g,d,i) for m in range(4) for g in (0,1) for d in gaps for i in range(reps)}:
        raise error('Incomplete store-reload samples')
    # Both default and L1-bypass diagnostic reads must have every measured
    # full-line reload faster than the cold range. A small partial store is
    # NOT a primer; that control is specifically not used for qualification.
    good=0
    for d in gaps:
        if any(max(table[3,g,d,i] for i in range(reps)) >= min(
                   table[m,g,d,i] for m in (0,2) for i in range(reps)) for g in (0,1)):
            break
        good=d
    return good
