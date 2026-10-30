# Copyright 2026 FlagOS Contributors
# SPDX-License-Identifier: Apache-2.0
# Kernel derived from FlagGems-vllm f771e65aba3bba8f9683e409b5e6355e14213371,
# src/flaggems_vllm/ops/deepseek_v4_attention_combine_topk_swa_indices.py.
# Only the explicit distributed layouts and num_warps vary between candidates.
"""Independent Gluon experiment. No FlagGems or project-local Python imports."""
import argparse
import gzip
import hashlib
import json
import os
import re
import statistics
from pathlib import Path

import numpy as np
import torch
import triton
from triton.experimental import gluon as g
from triton.experimental.gluon import language as gl
from triton.experimental.gluon.language import BlockedLayout

CANDIDATE = 'w4_t1_k1_s16'
NUM_WARPS = 4
TAIL_SPT = 1
TOPK_SPT = 1
SWA_SPT = 16
NUM_STAGES = 2
SEED = 20261028


@g.jit
def combine_kernel(
    combined_ptr, combined_stride, lens_ptr, topk_ptr, topk_stride,
    query_start_loc_ptr, seq_lens_ptr, gather_lens_ptr, M, N,
    TOP_K: gl.constexpr, COMPRESS_RATIO: gl.constexpr, WINDOW_SIZE: gl.constexpr,
    PADDED_TOP_K: gl.constexpr, PADDED_WINDOW_SIZE: gl.constexpr,
    COMBINED_TOPK: gl.constexpr, PADDED_COMBINED_TOPK: gl.constexpr,
    W: gl.constexpr, T: gl.constexpr, K: gl.constexpr, S: gl.constexpr,
):
    batch_idx = gl.program_id(0)
    worker_idx = gl.program_id(1)
    num_workers = gl.num_programs(1)
    base = gl.load(query_start_loc_ptr)
    query_start = gl.load(query_start_loc_ptr + batch_idx) - base
    query_end = gl.load(query_start_loc_ptr + batch_idx + 1) - base
    query_len = query_end - query_start
    seq_len = gl.load(seq_lens_ptr + batch_idx)
    gather_len = gl.load(gather_lens_ptr + batch_idx)
    start_pos = seq_len - query_len
    gather_start = seq_len - gather_len
    for token_idx in range(query_start + worker_idx, query_end, num_workers):
        token_in_query = token_idx - query_start
        pos = start_pos + token_in_query
        topk_len = gl.minimum((pos + 1) // COMPRESS_RATIO, TOP_K)
        swa_len = gl.minimum(pos + 1, WINDOW_SIZE)
        valid_len = topk_len + swa_len
        tail_offs = gl.arange(0, PADDED_COMBINED_TOPK,
                             layout=BlockedLayout([T], [64], [W], [0]))
        gl.store(combined_ptr + token_idx * combined_stride + tail_offs, -1,
                 mask=(tail_offs >= valid_len) & (tail_offs < COMBINED_TOPK))
        offs = gl.arange(0, PADDED_TOP_K,
                        layout=BlockedLayout([K], [64], [W], [0]))
        mask = offs < topk_len
        topk_vals = gl.load(topk_ptr + token_idx * topk_stride + offs,
                           mask=mask, other=-1)
        gl.store(combined_ptr + token_idx * combined_stride + offs,
                 topk_vals + M * batch_idx, mask=mask)
        swa_offs = gl.arange(0, PADDED_WINDOW_SIZE,
                            layout=BlockedLayout([S], [64], [W], [0]))
        gl.store(combined_ptr + token_idx * combined_stride + topk_len + swa_offs,
                 M * batch_idx + N + swa_offs + pos - swa_len + 1 - gather_start,
                 mask=(swa_offs < swa_len) & (swa_offs < WINDOW_SIZE))
        gl.store(lens_ptr + token_idx, topk_len + swa_len)


def assert_environment():
    assert torch.cuda.device_count() == 1, 'Exactly one visible GPU is required'
    assert torch.cuda.current_device() == 0
    import triton._C.libtriton as native
    expected = 'd595ac09880229a3016fc415c0e6f9b813220e09242c20350b5b6ebfeb5c0114'
    actual = hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest()
    assert actual == expected, 'This experiment requires the pinned official compiler'
    return {'python': os.sys.executable, 'triton': triton.__file__,
            'native': native.__file__, 'native_sha256': actual,
            'device': str(torch.cuda.get_device_properties(0)),
            'visible_device_count': torch.cuda.device_count()}


def definitions():
    # All two full functional cases plus all seven benchmark cases. The optional
    # vLLM cross-check repeats test_a; it adds no input shape or behavior axis.
    return [
        dict(id='test_a', origin='tests:accuracy[0]', q=[2,1], seq=[8,10], gather=[8,10],
             topk=4, window=4, ratio=2, M=64, N=16,
             values=[[1,2,3,4],[5,6,7,8],[9,10,11,12]]),
        dict(id='test_b', origin='tests:accuracy[1]', q=[3,2], seq=[6,4], gather=[4,3],
             topk=4, window=3, ratio=2, M=20, N=8,
             values=[[100,101,102,103],[110,111,112,113],[120,121,122,123],
                     [130,131,132,133],[140,141,142,143]]),
        dict(id='bench_0', origin='benchmark:set_shapes[0]', q=[3,2], seq=[6,4], gather=[4,3],
             topk=4, window=4, ratio=2, M=20, N=8),
        dict(id='bench_1', origin='benchmark:set_shapes[1]', q=[128], seq=[512], gather=[256],
             topk=32, window=128, ratio=4, M=42240, N=40960),
        dict(id='bench_2', origin='benchmark:set_shapes[2]', q=[512,256], seq=[2048,1024],
             gather=[1024,512], topk=64, window=256, ratio=4, M=45056, N=40960),
        dict(id='bench_3', origin='benchmark:set_shapes[3]', q=[4096], seq=[4096], gather=[4096],
             topk=128, window=256, ratio=4, M=45056, N=40960),
        dict(id='bench_4', origin='benchmark:set_shapes[4]', q=[1024,1024], seq=[8192,4096],
             gather=[2048,1024], topk=128, window=256, ratio=4, M=45056, N=40960),
        dict(id='bench_5', origin='benchmark:set_shapes[5]', q=[128], seq=[4096], gather=[512],
             topk=32, window=256, ratio=128, M=5632, N=1280),
        dict(id='bench_6', origin='benchmark:set_shapes[6]', q=[4096], seq=[4096], gather=[4096],
             topk=128, window=256, ratio=128, M=8448, N=1280),
    ]


def make_workloads():
    result = []
    for i, d in enumerate(definitions()):
        n, k = sum(d['q']), d['topk']
        if 'values' in d:
            x = np.asarray(d['values'], dtype=np.int32)
        else:
            x = np.random.default_rng(SEED+i).integers(-1, max(d['N'],1), (n,k), dtype=np.int32)
        q = np.asarray([0] + list(np.cumsum(d['q'])), dtype=np.int32)
        tensors = [torch.tensor(a, device='cuda', dtype=torch.int32)
                   for a in (x, q, d['seq'], d['gather'])]
        args = (*tensors, d['window'], d['ratio'], k, d['M'], d['N'])
        width = triton.cdiv(k+d['window'],128)*128
        expected = np.full((n,width), -1, dtype=np.int32)
        expected_lens = np.empty(n, dtype=np.int32)
        for b, qlen in enumerate(d['q']):
            begin, end = int(q[b]), int(q[b+1])
            pos = d['seq'][b]-qlen+np.arange(qlen, dtype=np.int32)
            tk = np.minimum((pos+1)//d['ratio'],k)
            sw = np.minimum(pos+1,d['window'])
            expected_lens[begin:end] = tk+sw
            cols = np.arange(k)[None,:]
            expected[begin:end,:k] = np.where(cols<tk[:,None],x[begin:end]+d['M']*b,-1)
            j = np.arange(d['window'])[None,:]
            valid = j<sw[:,None]
            row = np.broadcast_to(np.arange(begin,end)[:,None],valid.shape)
            col = tk[:,None]+j
            val = d['M']*b+d['N']+j+pos[:,None]-sw[:,None]+1-(d['seq'][b]-d['gather'][b])
            expected[row[valid],col[valid]] = val[valid]
        meta = {key:value for key,value in d.items() if key!='values'}
        meta.update(shape=[list(t.shape) for t in tensors], dtype='int32',
                    strides=[list(t.stride()) for t in tensors],seed=SEED+i,
                    combined_width=width, grid=[len(d['seq']),128])
        result.append(dict(id=d['id'],args=args,metadata=meta,
                           expected=(torch.from_numpy(expected),torch.from_numpy(expected_lens))))
    return result


def allocate_and_pack(args):
    x,q,s,gather,window,ratio,k,M,N = args
    width = triton.cdiv(k+window,128)*128
    y = torch.empty((x.shape[0],width),device=x.device,dtype=torch.int32)
    lens = torch.empty((x.shape[0],),device=x.device,dtype=torch.int32)
    packed = (y,y.stride(0),lens,x,x.stride(0),q,s,gather,M,N)
    resolved_tail = TAIL_SPT or max(1,triton.next_power_of_2(width)//256)
    kw = dict(TOP_K=k,COMPRESS_RATIO=ratio,WINDOW_SIZE=window,
              PADDED_TOP_K=max(1,triton.next_power_of_2(x.shape[-1])),
              PADDED_WINDOW_SIZE=max(1,triton.next_power_of_2(window)),
              COMBINED_TOPK=width,PADDED_COMBINED_TOPK=triton.next_power_of_2(width),
              W=NUM_WARPS,T=resolved_tail,K=TOPK_SPT,S=SWA_SPT,
              num_warps=NUM_WARPS,num_stages=NUM_STAGES)
    return (y,lens),packed,kw,(s.shape[0],128)


def compile_only(args):
    outputs,packed,kw,grid = allocate_and_pack(args)
    return combine_kernel.warmup(*packed,grid=grid,**kw)


def operation(*args):
    outputs,packed,kw,grid = allocate_and_pack(args)
    with torch.cuda.device(args[0].device):
        combine_kernel[grid](*packed,**kw)
    return outputs


def parse_ranges(ir):
    aliases = dict(re.findall(r'^(#[\w]+) = (#ttg\.[^\n]+)',ir,re.M))
    result=[]
    for line in ir.splitlines():
        if 'tt.make_range' not in line: continue
        end=int(re.search(r'end = (\d+)',line).group(1))
        alias=re.search(r'tensor<\d+xi32, (#[\w]+)>',line).group(1)
        desc=aliases[alias]
        fields={field:[int(x) for x in re.search(field+r' = \[([^]]+)\]',desc).group(1).split(',')]
                for field in ('sizePerThread','threadsPerWarp','warpsPerCTA','order')}
        result.append(dict(end=end,layout=fields))
    return result


def validate_ir(compiled, args):
    ir=compiled.asm['ttgir']
    ranges=parse_ranges(ir)
    # CSE legitimately merges topk/SWA ranges when their shapes and layouts agree.
    x,_,_,_,window,_,k,_,_=args
    expected_ends=[triton.next_power_of_2(triton.cdiv(k+window,128)*128),
                   triton.next_power_of_2(x.shape[-1]),triton.next_power_of_2(window)]
    resolved_tail=TAIL_SPT or max(1,expected_ends[0]//256)
    expected_ranges=[dict(end=end,layout=dict(sizePerThread=[spt],threadsPerWarp=[64],
                          warpsPerCTA=[NUM_WARPS],order=[0]))
                     for spt,end in zip((resolved_tail,TOPK_SPT,SWA_SPT),expected_ends)]
    canonical=lambda r:json.dumps(r,sort_keys=True)
    assert {canonical(r) for r in ranges}=={canonical(r) for r in expected_ranges}, ranges
    # Where SSA semantic names survive, also verify their stream ownership.
    aliases=dict(re.findall(r'^(#[\w]+) = (#ttg\.[^\n]+)',ir,re.M))
    for role,expected in zip(('tail_offs','offs','swa_offs'),expected_ranges):
        line=next((x for x in ir.splitlines() if re.search(r'%'+role+r' = tt.make_range',x)),None)
        if line:
            alias=re.search(r'tensor<\d+xi32, (#[\w]+)>',line).group(1)
            assert re.search(r'sizePerThread = \['+str(expected['layout']['sizePerThread'][0])+r'\]',aliases[alias])
    assert int(re.search(r'"ttg.num-warps" = (\d+)',ir).group(1))==NUM_WARPS
    assert compiled.metadata.num_stages==NUM_STAGES
    # Normalize alias names and source locations, retain operation-level tensor
    # layouts and convert-layout edges, not candidate names or SSA identifiers.
    aliases=dict(re.findall(r'^(#[\w]+) = (#ttg\.[^\n]+)',ir,re.M))
    operations=[]
    for line in ir.splitlines():
        if not line.startswith(' '): continue
        line=re.sub(r' loc\(.*','',line)
        layouts=re.findall(r'tensor<[^>]*(?:>[^>,]*)?, #[\w]+>',line)
        if not layouts: continue
        op=re.search(r'(?:= )?((?:tt|ttg|hcug|arith|scf|math)\.[\w]+)',line)
        if not op: continue
        for alias in sorted(aliases,key=len,reverse=True):
            layouts=[re.sub(re.escape(alias)+r'\b',aliases[alias],t) for t in layouts]
        operations.append([op.group(1),layouts])
    normalized=dict(num_warps=NUM_WARPS,ranges=ranges,operations=operations)
    sig=hashlib.sha256(json.dumps(normalized,sort_keys=True).encode()).hexdigest()
    return ir,dict(stage='compiled_kernel.asm[ttgir]',
                   stage_boundary='HCU gluon_to_ttgir; subsequent make_llir passes still run',
                   sha256=hashlib.sha256(ir.encode()).hexdigest(),signature=sig,
                   range_layouts=ranges,num_warps=NUM_WARPS,
                   shared_bytes=compiled.metadata.shared,n_regs=getattr(compiled,'n_regs',None))


def check_correctness(actual,expected):
    torch.cuda.synchronize()
    for got,want in zip(actual,expected):
        cpu=got.cpu()
        assert torch.equal(cpu,want), 'Exact int32 equality failed (including all padding and lengths)'


class GraphTimer:
    """All GPU work of the complete entry; warm-reuse graph replay, not host latency."""
    def __init__(self,fn,unroll=64):
        self.unroll=unroll
        self.graph=torch.cuda.CUDAGraph()
        for _ in range(3): fn()
        torch.cuda.synchronize()
        with torch.cuda.graph(self.graph):
            for _ in range(unroll): fn()
        self.start=torch.cuda.Event(enable_timing=True)
        self.end=torch.cuda.Event(enable_timing=True)
        for _ in range(5): self.graph.replay()
        torch.cuda.synchronize()

    def sample(self,repeats=7):
        # Re-establish warm-reuse state after measuring another implementation.
        self.graph.replay()
        self.graph.replay()
        values=[]
        for _ in range(repeats):
            self.start.record()
            self.graph.replay()
            self.end.record()
            self.end.synchronize()
            values.append(self.start.elapsed_time(self.end)*1000/self.unroll)
        return values


def summary(rounds):
    medians=[statistics.median(r) for r in rounds]
    return dict(round_us=medians,median_us=statistics.median(medians),
                round_spread_pct=(max(medians)-min(medians))/statistics.median(medians)*100,
                min_us=min(min(r) for r in rounds),max_us=max(max(r) for r in rounds))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,default=Path(CANDIDATE+'_results.json'))
    ns=ap.parse_args()
    environment=assert_environment()
    results=[]
    ns.out.parent.mkdir(parents=True,exist_ok=True)
    for w in make_workloads():
        compiled=compile_only(w['args'])
        ir,info=validate_ir(compiled,w['args'])
        ir_name=CANDIDATE+'_'+w['id']+'.ttgir.gz'
        (ns.out.parent/ir_name).write_bytes(gzip.compress(ir.encode(),mtime=0))
        check_correctness(operation(*w['args']),w['expected'])
        timer=GraphTimer(lambda:operation(*w['args']))
        rounds=[timer.sample() for _ in range(3)]
        results.append(dict(workload=w['metadata'],ir=dict(info,path=ir_name),
                            correctness='exact_pass',timing=summary(rounds),samples_us=rounds))
        del timer
    ns.out.write_text(json.dumps(dict(candidate=CANDIDATE,environment=environment,
                       timing_scope='entry_gpu_cudagraph_warm_reuse',results=results),indent=2)+'\n')
    print(json.dumps({'candidate':CANDIDATE,'passed_workloads':len(results),'out':str(ns.out)}))


if __name__=='__main__':
    main()
