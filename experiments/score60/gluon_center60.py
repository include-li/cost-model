"""Second and final fixed FP32 rowwise-center operator, <=60 configurations.

Use only an authorized, idle allocated DCU and the project's shared GPU lock.
No performance-informed layout selection, extra shapes or unbounded retries.
"""
import dataclasses
import ctypes
import hashlib
import itertools
import json
import os
from pathlib import Path
import statistics
import sys
import traceback

os.environ.setdefault('GLUON_OPTIMIZE','1')
os.environ.setdefault('GLUON_PIPELINE','1')
os.environ.setdefault('GLUON_BUFFEROPS','1')
from non_matrix_gluon_bridge import install,verify_non_matrix_artifacts
bridge_report=install()
bridge_file=Path(__file__).with_name('non_matrix_gluon_bridge.py')
compat_enabled=False
import torch
import triton
from triton.experimental import gluon as g
from triton.experimental.gluon import language as gl


@g.jit
def center2d(X,Y,M:gl.constexpr,N:gl.constexpr,S0:gl.constexpr,S1:gl.constexpr,T0:gl.constexpr,W0:gl.constexpr):
    layout:gl.constexpr=gl.BlockedLayout([S0,S1],[T0,64//T0],[W0,4//W0],[1,0])
    r=gl.program_id(0)*4+gl.arange(0,4,layout=gl.SliceLayout(1,layout))
    c=gl.arange(0,1024,layout=gl.SliceLayout(0,layout))
    offsets=r[:,None]*N+c[None,:]
    mask=(r[:,None]<M)&(c[None,:]<N)
    x=gl.load(X+offsets,mask=mask,other=0.)
    mean=gl.sum(x,1)/N
    gl.store(Y+offsets,x-mean[:,None],mask=mask)


def _metadata(compiled):
    meta=compiled.metadata
    meta=dataclasses.asdict(meta) if dataclasses.is_dataclass(meta) else meta._asdict() if hasattr(meta,'_asdict') else vars(meta)
    meta=dict(meta)
    cache_hash=getattr(compiled,'hash',None)
    if not meta.get('hash'):
        if not cache_hash:raise RuntimeError('Compiler did not expose an auditable cache identity')
        meta['hash']=cache_hash
    if not isinstance(meta.get('name'),str) or not meta['name']:
        raise RuntimeError('Compiler did not expose a kernel symbol')
    return meta,cache_hash


def run():
    if not torch.cuda.is_available():raise RuntimeError('No allocated DCU; no candidate attempts performed')
    device_count=torch.cuda.device_count()
    if device_count!=1:raise RuntimeError('Exactly one visible DCU is required; no candidate attempts performed')
    expected_path=Path(__file__).with_name('expected_pci.txt')
    expected_pci=os.environ.get('SCORE60_EXPECT_PCI') or (expected_path.read_text().strip() if expected_path.is_file() else None)
    if not expected_pci:raise RuntimeError('Explicit physical PCI identity is required before any candidate attempt')
    hip=ctypes.CDLL('libamdhip64.so')
    pci_buffer=ctypes.create_string_buffer(64)
    hip.hipDeviceGetPCIBusId.argtypes=[ctypes.c_char_p,ctypes.c_int,ctypes.c_int]
    hip.hipDeviceGetPCIBusId.restype=ctypes.c_int
    pci_status=hip.hipDeviceGetPCIBusId(pci_buffer,64,0)
    physical_pci=pci_buffer.value.decode().lower()
    if pci_status!=0 or physical_pci!=expected_pci.lower():
        raise RuntimeError(f'Physical DCU mapping not established: status={pci_status} pci={physical_pci} expected={expected_pci}; no candidate attempts')
    properties=torch.cuda.get_device_properties(0)
    root=Path(os.environ.get('SCORE60_OUTPUT','output')).resolve()
    root.mkdir(parents=True,exist_ok=False)
    torch.manual_seed(20261025)
    m,n=1024,1024
    x=torch.randn((m,n),device='cuda',dtype=torch.float32)
    expected=x-x.mean(dim=1,keepdim=True)
    variants=[];calls=[];outputs=[]
    configs=list(itertools.product(((1,1),(1,2),(2,1),(2,2),(1,4),(4,1)),(1,2,4,8,16),(1,4)))
    assert len(configs)==60
    state={'status':'running','stage':'compile_and_correctness'}
    def save():
        payload={'schema':'gluon-layout-score60.v1','operator':'gluon_rowwise_center','shape':[m,n],
            'dtype':'float32','grid':[m//4],'torch':torch.__version__,'triton':triton.__version__,
            'device':torch.cuda.get_device_name(0),'properties':str(properties),
            'visible_device_count':device_count,'physical_pci':physical_pci,'expected_physical_pci':expected_pci,
            'compute_units':getattr(properties,'multi_processor_count',None),
            'compatibility_codegen_used':compat_enabled,
            'process_local_non_matrix_bridge':bridge_report,'bridge_sha256':hashlib.sha256(bridge_file.read_bytes()).hexdigest(),
            'operator_budget_index':2,'previous_operator_attempted_configurations':60,'maximum_operators':2,
            'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'source_basename':Path(__file__).name,
            'source_configurations':len(configs),'sampling_protocol':
            '30 rotated interleaved default-stream rounds; complete device kernel event mapping; unpaired medians',
            'variants':variants,**state}
        temp=root/'results.json.tmp';temp.write_text(json.dumps(payload,indent=2));temp.replace(root/'results.json')
    save()
    try:
        for index,((s0,s1),t0,w0) in enumerate(configs):
            vid=f'layout-{index:03d}'
            row={'id':vid,'layout':{'size_per_thread':[s0,s1],'threads_per_warp':[t0,64//t0],
                'warps_per_cta':[w0,4//w0],'order':[1,0]},'correctness':False,'status':'running'}
            variants.append(row)
            try:
                y=torch.empty_like(x)
                def call(y=y,s0=s0,s1=s1,t0=t0,w0=w0):
                    return center2d[(m//4,)](x,y,m,n,s0,s1,t0,w0,num_warps=4,num_stages=1)
                compiled=call()
                if isinstance(compiled,tuple):compiled=compiled[0]
                torch.cuda.synchronize()
                torch.testing.assert_close(y,expected,atol=1e-6,rtol=1e-6)
                row['correctness']=True
                required=('ttgir','llir','amdgcn')
                if any(k not in compiled.asm for k in required):
                    raise RuntimeError('Missing required actual compiler artifacts: '+repr(list(compiled.asm)))
                folder=root/vid;folder.mkdir();paths={}
                for kind in required:
                    value=compiled.asm[kind]
                    if isinstance(value,bytes):value=value.decode('utf-8')
                    path=folder/('kernel.'+kind);path.write_text(value);paths[kind]=str(path)
                if isinstance(compiled.asm.get('hsaco'),bytes):
                    binary=folder/'kernel.hsaco';binary.write_bytes(compiled.asm['hsaco']);paths['hsaco']=str(binary)
                verify_non_matrix_artifacts(compiled.asm['ttgir'],compiled.asm['amdgcn'])
                meta,cache_hash=_metadata(compiled)
                (folder/'metadata.json').write_text(json.dumps(meta,indent=2,default=str))
                paths['metadata']=str(folder/'metadata.json')
                (folder/'kernel.py').write_bytes(Path(__file__).read_bytes())
                row.update(status='compiled_correct',artifacts=paths,compiler_hash=meta['hash'],
                    runtime_cache_hash=cache_hash,kernel_name=meta['name'],
                    artifact_sha256={k:hashlib.sha256(Path(v).read_bytes()).hexdigest() for k,v in paths.items()})
                calls.append((vid,call));outputs.append(y)
                print(vid,'compiled_correct',flush=True)
            except Exception:
                row.update(status='failed',error=traceback.format_exc());print(vid,'failed',flush=True)
            save()
        if not calls:raise RuntimeError('No correct artifact-complete compilations; no extra configurations attempted')
        state['stage']='warmup';save()
        for _ in range(5):
            for _,call in calls:call()
        torch.cuda.synchronize()
        state['stage']='profile';save();order=[]
        with torch.profiler.profile(activities=[torch.profiler.ProfilerActivity.CPU,torch.profiler.ProfilerActivity.CUDA]) as profiler:
            for repeat in range(30):
                shift=repeat%len(calls)
                for vid,call in calls[shift:]+calls[:shift]:order.append(vid);call()
            torch.cuda.synchronize()
        wanted={row['kernel_name'] for row in variants if row.get('status')=='compiled_correct'}
        device_events=[e for e in profiler.events() if str(e.device_type).endswith('CUDA')]
        unexpected=[{'name':e.name,'duration_us':float(e.device_time_total)} for e in device_events if e.name not in wanted]
        if unexpected:
            (root/'unexpected_device_events.json').write_text(json.dumps(unexpected,indent=2))
            raise RuntimeError('Unexpected GPU activities: cannot certify a complete one-kernel task measurement')
        events=sorted(device_events,key=lambda e:e.time_range.start)
        if len(events)!=len(order):raise RuntimeError(f'Complete device-event mapping failed: {len(events)} != {len(order)}')
        samples={vid:[] for vid,_ in calls};mapping=[]
        for index,(vid,event) in enumerate(zip(order,events)):
            duration=float(event.device_time_total)
            if duration<=0:raise RuntimeError('Nonpositive device duration')
            samples[vid].append(duration)
            mapping.append({'ordinal':index,'round':index//len(calls),'variant':vid,
                'kernel_name':event.name,'start':event.time_range.start,'duration_us':duration})
        for row in variants:
            if row.get('status')=='compiled_correct':
                row.update(status='sampled',samples_us=samples[row['id']],median_us=statistics.median(samples[row['id']]))
        (root/'device_events.json').write_text(json.dumps(mapping))
        state.update(status='finished',stage='complete',sampled_candidates=len(calls));save()
        print('completed',len(calls),'correct variants; no performance-based filtering',flush=True)
    except Exception:
        state.update(status='failed',failure=traceback.format_exc());save();raise


if __name__=='__main__':run()
