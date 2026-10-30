# Copyright 2026 FlagOS Contributors
# SPDX-License-Identifier: Apache-2.0
"""Standalone layout-only reshape_and_cache experiment (generated configuration)."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import random
import re
import statistics
import time

import torch
import triton
from triton.experimental import gluon as g
from triton.experimental.gluon import language as gl
from triton.experimental.gluon.language import BlockedLayout

CONFIG = {'id': 'c106', 'warps': 16, 'load': 2, 'key_store': 1, 'value_store': 2, 'intent': 'follow-up: more waves vs conversion and resource cost'}
BASELINE_LAYOUTS = {}
# Five input skeletons, each yields TWO complete shape combinations (x=8/x=4).
SKELETONS = [(64, 8, 1024), (80, 16, 10000), (120, 32, 1024),
             (256, 8, 10000), (256, 32, 1024)]
DTYPES = [torch.float16, torch.bfloat16, torch.float32]


@g.jit
def reshape_kernel(key, value, key_cache, value_cache, slot_mapping,
                   key_stride, value_stride, num_heads, head_size, block_size, x,
                   k_scale, v_scale, n: gl.constexpr,
                   LI: gl.constexpr, LK: gl.constexpr, LV: gl.constexpr):
    token_idx = gl.program_id(0)
    slot_idx = gl.load(slot_mapping + token_idx)
    if slot_idx < 0:
        return
    block_idx = slot_idx // block_size
    block_offset = slot_idx % block_size
    i = gl.arange(0, triton.next_power_of_2(n), layout=LI)
    mask = i < n
    src_key_idx = token_idx * key_stride + i
    src_value_idx = token_idx * value_stride + i
    tgt_key = gl.load(key + src_key_idx, mask=mask)
    tgt_value = gl.load(value + src_value_idx, mask=mask)
    ik = gl.convert_layout(i, LK)
    iv = gl.convert_layout(i, LV)
    head_idx = ik // head_size
    head_offset = ik % head_size
    x_idx = head_offset // x
    x_offset = head_offset % x
    tgt_key_idx = (block_idx * num_heads * (head_size // x) * block_size * x
                   + head_idx * (head_size // x) * block_size * x
                   + x_idx * block_size * x + block_offset * x + x_offset)
    tgt_value_idx = (block_idx * num_heads * head_size * block_size
                     + (iv // head_size) * head_size * block_size
                     + (iv % head_size) * block_size + block_offset)
    gl.store(key_cache + tgt_key_idx, gl.convert_layout(tgt_key, LK), mask=ik < n)
    gl.store(value_cache + tgt_value_idx, gl.convert_layout(tgt_value, LV), mask=iv < n)


def matrix():
    for si, (head, block, blocks) in enumerate(SKELETONS):
        for dtype in DTYPES:
            x = 16 // torch.empty((), dtype=dtype).element_size()
            yield dict(id=f's{si}-{str(dtype).split(".")[-1]}', tokens=42, heads=8,
                       head=head, block=block, blocks=blocks, dtype=str(dtype), x=x,
                       shape_id=f's{si}-x{x}', seed=2025,
                       key_shape=[42, 8, head], key_stride=[24 * head, head, 1],
                       key_cache_shape=[blocks, 8, head // x, block, x],
                       value_cache_shape=[blocks, 8, head, block],
                       mapping_shape=[42], scale_shape=[])


def make_inputs(w):
    dtype = getattr(torch, w['dtype'].split('.')[-1])
    random.seed(w['seed'])
    torch.manual_seed(w['seed'])
    qkv = torch.randn(w['tokens'], 3, w['heads'], w['head'],
                      dtype=dtype, device='cuda')
    _, key, value = qkv.unbind(1)
    slots = random.sample(range(w['blocks'] * w['block']), w['tokens'])
    mapping = torch.tensor(slots, dtype=torch.long, device='cuda')
    scale = w['head'] ** -0.5
    initial_k = torch.empty(w['key_cache_shape'], dtype=dtype, device='cuda').uniform_(-scale, scale)
    initial_v = torch.empty(w['value_cache_shape'], dtype=dtype, device='cuda').uniform_(-scale, scale)
    key_cache, value_cache = initial_k.clone(), initial_v.clone()
    expected_k, expected_v = initial_k.clone(), initial_v.clone()
    expected_negative_k, expected_negative_v = initial_k.clone(), initial_v.clone()
    for i, slot in enumerate(slots):
        b, off = divmod(slot, w['block'])
        row = key[i].reshape(w['heads'], w['head'] // w['x'], w['x'])
        expected_k[b, :, :, off, :] = row
        expected_v[b, :, :, off] = value[i]
        if i not in (0, w['tokens'] - 1):
            expected_negative_k[b, :, :, off, :] = row
            expected_negative_v[b, :, :, off] = value[i]
    negative_mapping = mapping.clone()
    negative_mapping[0] = -1
    negative_mapping[-1] = -1
    k_scale, v_scale = (key.amax() / 64).float(), (value.amax() / 64).float()
    args = (key, value, key_cache, value_cache, mapping,
            key.stride(0), value.stride(0), w['heads'], w['head'],
            w['block'], w['x'], k_scale, v_scale, w['heads'] * w['head'])
    return dict(args=args, slots=slots, initial=(initial_k, initial_v),
                expected=(expected_k, expected_v),
                expected_negative=(expected_negative_k, expected_negative_v),
                negative_mapping=negative_mapping)


def layouts(w):
    c = BASELINE_LAYOUTS[w['id']] if CONFIG['id'] == 'baseline' and BASELINE_LAYOUTS else CONFIG
    warps = c['warps']
    return c, tuple(BlockedLayout([c[key]], [64], [warps], [0])
                    for key in ('load', 'key_store', 'value_store'))


def compile_kernel(w, data):
    c, ls = layouts(w)
    compiled = reshape_kernel.warmup(*data['args'], *ls, grid=(w['tokens'],),
                                     num_warps=c['warps'], num_stages=2)
    return compiled, c


def invoke(w, data, negative=False):
    c, ls = layouts(w)
    args = list(data['args'])
    if negative:
        args[4] = data['negative_mapping']
    return reshape_kernel[(w['tokens'],)](*args, *ls, num_warps=c['warps'], num_stages=2)


def ir_layout(text):
    definitions = {}
    for alias, body in re.findall(r'^(#[\w]+) = (#ttg\.blocked<[^\n]+)', text, re.M):
        fields = {}
        for key in ('sizePerThread', 'threadsPerWarp', 'warpsPerCTA', 'order'):
            m = re.search(key + r' = \[([^\]]+)\]', body)
            fields[key] = [int(v.strip()) for v in m.group(1).split(',')]
        definitions[alias] = fields
    loads, stores, operations = [], [], []
    for line in text.splitlines():
        if line.startswith('#') or 'tensor<' not in line:
            continue
        aliases = re.findall(r'#[A-Za-z_]\w*', re.sub(r'loc\(.*$', '', line))
        assigned = [definitions[a] for a in aliases if a in definitions]
        if not assigned:
            continue
        if re.search(r'(?:tt\.load|hcug\.buffer_load)\s', line):
            loads.append(assigned[-1])
        elif re.search(r'(?:tt\.store|hcug\.buffer_store)\s', line):
            stores.append(assigned[-1])
        # Keep the complete ordered operation/encoding graph, not alias names.
        m = re.search(r'\b((?:tt|ttg|arith|scf|hcug)\.[A-Za-z_]+)', line)
        if m:
            operations.append([m.group(1), assigned])
    m = re.search(r'"ttg.num-warps" = (\d+)', text)
    return dict(loads=loads, stores=stores, warps=int(m.group(1)), operations=operations)


def check_layout(text, config):
    actual = ir_layout(text)
    expected = lambda sp: dict(sizePerThread=[sp], threadsPerWarp=[64],
                               warpsPerCTA=[config['warps']], order=[0])
    assert actual['warps'] == config['warps'], (actual, config)
    assert actual['loads'] == [expected(config['load'])] * 2, (actual['loads'], config)
    assert actual['stores'] == [expected(config['key_store']), expected(config['value_store'])], (actual['stores'], config)
    return actual


def save_ir(text, output):
    digest = hashlib.sha256(text.encode()).hexdigest()
    path = output / 'ttgir' / f'{digest}.ttgir.gz'
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with gzip.open(path, 'wt') as f:
            f.write(text)
    return dict(stage='compiled_kernel.asm["ttgir"]', sha256=digest,
                path=str(path.relative_to(output)))


def check_correctness(w, data, call):
    for negative, ref in ((False, data['expected']), (True, data['expected_negative'])):
        for dst, initial in zip(data['args'][2:4], data['initial']):
            dst.copy_(initial)
        call(negative)
        torch.cuda.synchronize()
        assert torch.equal(data['args'][2], ref[0]), f'key cache mismatch negative={negative}'
        assert torch.equal(data['args'][3], ref[1]), f'value cache mismatch negative={negative}'
    return dict(reference='independent PyTorch indexing, matching repository reference',
                comparison='bitwise full cache incl. untouched cells',
                negative_slot='first and last token skipped',
                input_stride=list(data['args'][0].stride()), alias='original in-place outputs')


def measure(call, rep_ms=40):
    # Warm-cache GPU timeline. CUDA graph removes Python launch gaps; one kernel
    # is the complete entry in this operator. No preparations/validation in graph.
    from triton.testing import do_bench_cudagraph
    return float(do_bench_cudagraph(call, rep=rep_ms, return_mode='median')) * 1000


def standalone_main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, default=Path('standalone-results'))
    p.add_argument('--workload', default='all')
    p.add_argument('--rep-ms', type=int, default=40)
    opts = p.parse_args()
    opts.output.mkdir(parents=True, exist_ok=True)
    assert torch.cuda.device_count() == 1, 'Expose exactly one GPU'
    rows = []
    for w in matrix():
        if opts.workload not in ('all', w['id']):
            continue
        row = dict(candidate=CONFIG['id'], workload=w)
        try:
            data = make_inputs(w)
            row['phase'] = 'compile'
            kernel, config = compile_kernel(w, data)
            text = kernel.asm['ttgir']
            row['ir'] = save_ir(text, opts.output)
            row['phase'] = 'layout'
            row['layout'] = check_layout(text, config)
            row['phase'] = 'correctness'
            row['correctness'] = check_correctness(w, data, lambda neg: invoke(w, data, neg))
            row['phase'] = 'measurement'
            row['rounds_us'] = [measure(lambda: invoke(w, data), opts.rep_ms) for _ in range(3)]
            row['median_us'] = statistics.median(row['rounds_us'])
            row['status'] = 'pass'
        except Exception as e:
            row['status'] = 'fail'
            row['error'] = f'{type(e).__name__}: {e}'[:2000]
        rows.append(row)
        (opts.output / 'results.json').write_text(json.dumps(rows, indent=2))
        print(w['id'], row['status'], row.get('median_us', row.get('error')), flush=True)
        if 'data' in locals():
            del data
        torch.cuda.empty_cache()
    return 0 if rows and all(r['status'] == 'pass' for r in rows) else 1


if __name__ == '__main__':
    raise SystemExit(standalone_main())
