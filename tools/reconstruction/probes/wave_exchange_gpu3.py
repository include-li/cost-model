"""Emit a small, independent gfx936 DS_BPERMUTE overlap calibration."""
import argparse
import hashlib
import json
from pathlib import Path


LENGTHS = (8, 24)
WAVES = (1, 4, 8, 16)
HEADER = r'''
#include <hip/hip_runtime.h>
#include <initializer_list>
#include <cstdint>
#include <cstdio>
#include <cstring>

struct Record { uint64_t issue, complete; uint32_t correct; };

template<int M, int N>
__global__ __launch_bounds__(1024) void micro(Record *records) {
    const uint32_t id = threadIdx.x, lane = id & 63;
    uint32_t address = (lane ^ 1) * 4, a = id + 3, b = lane * 19 + 7;
    uint64_t start, issued, done;
    uint32_t moved[N], valu[N];
    __syncthreads();
'''
FOOTER = r'''
    bool valid = issued >= start && done >= issued;
    #pragma unroll
    for (int i=0;i<N;++i) {
        if constexpr (M & 1) valid &= moved[i] == ((id ^ 1) + 3);
        if constexpr (M & 2) valid &= valu[i] == (a ^ b);
    }
    records[id] = {issued-start, done-start, uint32_t(valid)};
}

template<int N> void launch(int mode, int waves, Record *result) {
    dim3 grid(1), block(waves*64);
    switch (mode) {
      case 0: hipLaunchKernelGGL((micro<0,N>),grid,block,0,0,result); break;
      case 1: hipLaunchKernelGGL((micro<1,N>),grid,block,0,0,result); break;
      case 2: hipLaunchKernelGGL((micro<2,N>),grid,block,0,0,result); break;
      case 3: hipLaunchKernelGGL((micro<3,N>),grid,block,0,0,result); break;
    }
}

int main() {
    hipDeviceProp_t p{};
    int devices=0;
    if(hipGetDeviceCount(&devices)!=hipSuccess || devices!=1 || hipGetDeviceProperties(&p,0)!=hipSuccess) return 1;
    std::fprintf(stderr,"pci=%04x:%02x:%02x arch=%s visible=%d\n",p.pciDomainID,p.pciBusID,p.pciDeviceID,p.gcnArchName,devices);
    if(p.pciDomainID!=0 || p.pciBusID!=0x77 || p.pciDeviceID!=0 || std::strncmp(p.gcnArchName,"gfx936",6)!=0) return 2;
    Record *result=nullptr, host[1024];
    if(hipMalloc(&result,sizeof(host))!=hipSuccess) return 3;
    std::puts("waves,N,trial,mode,wave,issue_ticks,complete_ticks,correct");
    bool all=true;
    for (int n: {8,24}) for (int waves: {1,4,8,16}) {
        for (int trial=-2;trial<10;++trial) for (int part=0;part<4;++part) {
            const int mode=(part+trial+4)%4;
            if (n==8) launch<8>(mode,waves,result); else launch<24>(mode,waves,result);
            if(hipGetLastError()!=hipSuccess || hipDeviceSynchronize()!=hipSuccess ||
               hipMemcpy(host,result,waves*64*sizeof(Record),hipMemcpyDeviceToHost)!=hipSuccess) return 4;
            for(int w=0;w<waves;++w) {
                bool correct=true;
                for(int lane=0;lane<64;++lane) correct &= host[w*64+lane].correct!=0;
                all &= correct;
                if(trial>=0) std::printf("%d,%d,%d,%d,%d,%llu,%llu,%u\n",waves,n,trial,mode,w,
                    (unsigned long long)host[w*64].issue,(unsigned long long)host[w*64].complete,unsigned(correct));
            }
        }
    }
    hipFree(result);
    return all ? 0 : 5;
}
'''


def emit(output):
    chunks = [HEADER]
    for n in LENGTHS:
        for mode in range(4):
            registers = ['"=&s"(start)', '"=&s"(issued)', '"=&s"(done)']
            ds_at = len(registers)
            if mode & 1:
                registers.extend(f'"=&v"(moved[{i}])' for i in range(n))
            valu_at = len(registers)
            if mode & 2:
                registers.extend(f'"=&v"(valu[{i}])' for i in range(n))
            addr, a, b = range(len(registers), len(registers)+3)
            ops = ['s_memtime %0', 's_waitcnt lgkmcnt(0)']
            for i in range(n):
                if mode & 1:
                    ops.append(f'ds_bpermute_b32 %{ds_at+i}, %{addr}, %{a}')
                if mode & 2:
                    ops.append(f'v_xor_b32_e32 %{valu_at+i}, %{a}, %{b}')
            ops.extend(('s_memtime %1', 's_waitcnt lgkmcnt(0)', 's_memtime %2', 's_waitcnt lgkmcnt(0)'))
            asm = '\\n'.join(ops) + '\\n'
            chunks.append(f'    if constexpr (N=={n} && M=={mode}) asm volatile("{asm}"\n'
                          f'      : {", ".join(registers)} : "v"(address), "v"(a), "v"(b) : "memory");\n')
    source = (''.join(chunks) + FOOTER).encode()
    output.mkdir(parents=True, exist_ok=False)
    (output/'probe.hip').write_bytes(source)
    (output/'protocol.json').write_text(json.dumps({'schema':'gfx936-wave-exchange-overlap-v1',
        'source_sha256':hashlib.sha256(source).hexdigest(), 'pci':'0000:77:00.0',
        'layout_candidates':0, 'waves':WAVES, 'instructions_per_family':LENGTHS,
        'warmups':2, 'trials':10, 'modes':['empty','exchange','VALU','independent interleave']}, indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    emit(parser.parse_args().directory)
