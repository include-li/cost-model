"""Generate a tiny gfx936 isolated-vs-mixed packet issue control.

A single CTA, disjoint 4 KiB LDS stripe per wave, independent dword reads
and independent VALU XORs. No operator or inferred layout enters the input.
The assembler statements hold timing and instruction composition constant.
"""
import argparse
import hashlib
import json
from pathlib import Path


HEADER = r'''
#include <hip/hip_runtime.h>
#include <stdint.h>
#include <stdio.h>

constexpr uint32_t Pattern = 0xa51d33efu;
struct Record { uint64_t issued, drained; uint32_t valid; };

template<int M, int N>
__global__ __launch_bounds__(512) void probe(Record *result) {
    __shared__ volatile uint32_t memory[8192];
    for (int i=threadIdx.x; i<8192; i+=blockDim.x) memory[i] = Pattern;
    __syncthreads();
    uint32_t lane = threadIdx.x & 63, wave = threadIdx.x >> 6;
    uint32_t address = static_cast<uint32_t>(reinterpret_cast<uintptr_t>(memory)) + wave * 4096 + lane * 4;
    uint32_t a = threadIdx.x + 3, b = lane * 19 + 7;
    uint64_t first, enqueued, done;
    uint32_t reads[N], values[N];
'''
FOOTER = r'''
    bool valid = enqueued >= first && done >= enqueued;
    #pragma unroll
    for (int i=0; i<N; ++i) {
        if constexpr (M & 1) valid &= reads[i]==Pattern;
        if constexpr (M & 2) valid &= values[i]==(a ^ b);
    }
    result[threadIdx.x] = {enqueued-first, done-first, valid};
}

template<int N> void launch(int mode, int waves, Record *d) {
    if (mode == 0) hipLaunchKernelGGL((probe<0,N>),dim3(1),dim3(waves*64),0,0,d);
    if (mode == 1) hipLaunchKernelGGL((probe<1,N>),dim3(1),dim3(waves*64),0,0,d);
    if (mode == 2) hipLaunchKernelGGL((probe<2,N>),dim3(1),dim3(waves*64),0,0,d);
    if (mode == 3) hipLaunchKernelGGL((probe<3,N>),dim3(1),dim3(waves*64),0,0,d);
}
int main() {
    hipDeviceProp_t p{}; if (hipGetDeviceProperties(&p,0)!=hipSuccess) return 1;
    fprintf(stderr,"pci=%04x:%02x:%02x arch=%s\n",p.pciDomainID,p.pciBusID,p.pciDeviceID,p.gcnArchName);
    if (p.pciBusID!=0x09 || p.pciDeviceID!=0) return 1;
    Record *device=nullptr, h[512];
    if (hipMalloc(&device,sizeof(h))!=hipSuccess) return 1;
    bool okay=true;
    printf("waves,N,repeat,mode,wave,issue_ticks,drain_ticks,correct\n");
    for(int n: {8,16}) for(int w:{1,4,8}) {
        for(int trial=-2;trial<12;++trial) for(int slot=0;slot<4;++slot) {
            int mode=(slot+trial+4)%4;
            if(n==8) launch<8>(mode,w,device); else launch<16>(mode,w,device);
            if(hipGetLastError()!=hipSuccess||hipDeviceSynchronize()!=hipSuccess||
               hipMemcpy(h,device,w*64*sizeof(Record),hipMemcpyDeviceToHost)!=hipSuccess) return 2;
            for(int wave=0;wave<w;++wave) {
                bool checked=true;
                for (int lane=0;lane<64;++lane) checked &= h[wave*64+lane].valid!=0;
                okay &= checked;
                if(trial>=0) printf("%d,%d,%d,%d,%d,%llu,%llu,%u\n",w,n,trial,mode,wave,
                   (unsigned long long)h[wave*64].issued,(unsigned long long)h[wave*64].drained,unsigned(checked));
            }
        }
    }
    hipFree(device); return okay?0:3;
}
'''


def prepare(path):
    blocks = []
    for n in (8, 16):
        for m in range(4):
            outputs = ['"=&s"(first)', '"=&s"(enqueued)', '"=&s"(done)']
            ds_at = len(outputs)
            if m & 1:
                outputs.extend(f'"=&v"(reads[{i}])' for i in range(n))
            xor_at = len(outputs)
            if m & 2:
                outputs.extend(f'"=&v"(values[{i}])' for i in range(n))
            addr, av, bv = range(len(outputs), len(outputs)+3)
            instructions = ['s_memtime %0', 's_waitcnt lgkmcnt(0)']
            for i in range(n):
                if m & 1:
                    instructions.append(f'ds_read_b32 %{ds_at+i}, %{addr} offset:{i*256}')
                if m & 2:
                    instructions.append(f'v_xor_b32_e32 %{xor_at+i}, %{av}, %{bv}')
            instructions += ['s_memtime %1', 's_waitcnt lgkmcnt(0)', 's_memtime %2', 's_waitcnt lgkmcnt(0)']
            asm='\\n'.join(instructions)+'\\n'
            blocks.append(f'    if constexpr (N=={n} && M=={m}) asm volatile("{asm}"\n'
                          f'       : {", ".join(outputs)} : "v"(address), "v"(a), "v"(b) : "memory");\n')
    source = ('#include <initializer_list>\n' + HEADER + ''.join(blocks) + FOOTER).encode()
    path.mkdir(parents=True, exist_ok=False)
    (path/'probe.cpp').write_bytes(source)
    (path/'protocol.json').write_text(json.dumps({'schema':'gfx936-independent-lds-valu-issue-mix-v1',
      'operator_timing_inputs':[], 'mode':{'0':'control','1':'LDS','2':'VALU','3':'interleaved independent LDS and VALU'},
      'waves':[1,4,8], 'N':[8,16], 'repeats':12, 'warmups_each':2,
      'source_sha256':hashlib.sha256(source).hexdigest(),
      'timer':'inline s_memtime, explicit lgkmcnt(0); no operator payload'},indent=2)+'\n')


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);prepare(p.parse_args().directory)
