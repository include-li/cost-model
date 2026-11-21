// Independent gfx936 VMEM feed check. No operator inputs, layouts or times.
// Full Wave64, 8 KiB per CTA, exactly one raw-buffer read stream, cold tile
// rotation and a fixed small output. No LDS accesses; change residency only.
#include <hip/hip_runtime.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include <vector>

constexpr size_t bytes = 32u << 20;
constexpr unsigned tile = 8192;
constexpr unsigned num_ctas = bytes / tile;
using v2u = uint32_t __attribute__((ext_vector_type(2)));
using v4u = uint32_t __attribute__((ext_vector_type(4)));

// HCU BufferOpsEmitter.cpp CDNA flags: no swizzle, stride 0, fmt = 7 / 4.
template<unsigned W, unsigned B>
__global__ __launch_bounds__(W*64) void feed(const uint32_t* in, uint32_t* out) {
    const uint64_t address = reinterpret_cast<uint64_t>(in);
    const v4u rsrc = {uint32_t(address), uint32_t(address >> 32), uint32_t(bytes), (7u << 12) | (4u << 15)};
    constexpr unsigned requests = tile / (W*64*B);
    uint32_t answer = 0;
    #pragma unroll
    for (unsigned r=0; r<requests; ++r) {
        const uint32_t offset = (blockIdx.x * tile) + (r * W*64 + threadIdx.x) * B;
        if constexpr (B==8) {
            v2u dst;
            asm volatile("buffer_load_dwordx2 %0, %1, %2, 0 offen" : "=v"(dst) : "v"(offset), "s"(rsrc) : "memory");
            if (r==0) answer=dst[0];
        } else {
            v4u dst;
            asm volatile("buffer_load_dwordx4 %0, %1, %2, 0 offen" : "=v"(dst) : "v"(offset), "s"(rsrc) : "memory");
            if (r==0) answer=dst[0];
        }
    }
    asm volatile("s_waitcnt vmcnt(0)" ::: "memory");
    if (threadIdx.x==0) out[blockIdx.x]=answer;
}

void launch(unsigned w,unsigned b,unsigned lds,const uint32_t* in,uint32_t* out) {
#define HERE(W,B) if (w==W && b==B) hipLaunchKernelGGL((feed<W,B>),dim3(num_ctas),dim3(W*64),lds,0,in,out)
    HERE(1,8); HERE(1,16); HERE(2,8); HERE(2,16); HERE(4,8); HERE(4,16);
#undef HERE
}

int main() {
    hipDeviceProp_t p{};
    if (hipGetDeviceProperties(&p,0)!=hipSuccess || p.pciBusID!=0x09 || p.pciDeviceID!=0 ||
        std::strncmp(p.gcnArchName,"gfx936",6)!=0) return 1;
    uint32_t *buffers[2]{}, *output=nullptr;
    for (unsigned i=0;i<2;++i)
        if (hipMalloc(&buffers[i],bytes)!=hipSuccess || hipMemset(buffers[i],i?0x0f:0xa5,bytes)!=hipSuccess) return 2;
    if (hipMalloc(&output,num_ctas*4)!=hipSuccess || hipDeviceSynchronize()!=hipSuccess) return 2;
    hipEvent_t start,end;
    if (hipEventCreate(&start)!=hipSuccess || hipEventCreate(&end)!=hipSuccess) return 2;
    fprintf(stderr,"pci=0000:%02x:%02x arch=%s input_bytes=%zu num_ctas=%u\n",p.pciBusID,p.pciDeviceID,p.gcnArchName,bytes,num_ctas);
    printf("waves,width_bytes,reserved_lds,repeat,gpu_ms,correct\n");
    std::vector<uint32_t> test(num_ctas);
    bool ok=true;
    for (unsigned w:{1u,2u,4u}) for (unsigned b:{8u,16u}) for (unsigned lds:{0u,8192u}) {
        for (int i=-2;i<9;++i) {
            unsigned which=(i+2)&1;
            if (hipEventRecord(start)!=hipSuccess) return 3;
            launch(w,b,lds,buffers[which],output);
            if (hipGetLastError()!=hipSuccess || hipEventRecord(end)!=hipSuccess || hipEventSynchronize(end)!=hipSuccess) return 3;
            float ms;
            if (hipEventElapsedTime(&ms,start,end)!=hipSuccess ||
                hipMemcpy(test.data(),output,num_ctas*4,hipMemcpyDeviceToHost)!=hipSuccess) return 3;
            uint32_t expected=which?0x0f0f0f0fu:0xa5a5a5a5u;
            bool good=ms>0;
            for (uint32_t v:test) good&=v==expected;
            ok&=good;
            if (i>=0) printf("%u,%u,%u,%d,%.9g,%u\n",w,b,lds,i,ms,unsigned(good));
        }
    }
    if (hipFree(output)!=hipSuccess || hipFree(buffers[0])!=hipSuccess || hipFree(buffers[1])!=hipSuccess) return 5;
    return ok?0:4;
}
