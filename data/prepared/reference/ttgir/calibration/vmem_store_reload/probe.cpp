// Independent gfx936 store/reload cache test. No operator payload or timings.
// A cold scrub precedes each trial. Compare a cold read, read-primed control,
// dword-store and full-line-store primes, and disjoint intervening traffic.
#include <hip/hip_runtime.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>

using u4=uint32_t __attribute__((ext_vector_type(4)));
constexpr uint32_t base_value=0xc3c3c3c3u;
constexpr uint32_t written=0x276b4781u;
constexpr unsigned max_stream=32u<<20;
constexpr unsigned target_bytes=64*64;

__device__ __forceinline__ u4 resource(const void *p, unsigned bytes) {
    uint64_t a=reinterpret_cast<uint64_t>(p);
    return {uint32_t(a),uint32_t(a>>32),bytes,(7u<<12)|(4u<<15)};
}
__global__ void touch(const uint32_t *p, unsigned bytes) {
    auto d=resource(p,bytes);
    const unsigned tid=blockIdx.x*blockDim.x+threadIdx.x;
    // Complete independent fixed-size streams, not concurrent user kernels.
    #pragma unroll
    for (unsigned r=0;r<8;++r) {
        const unsigned a=(tid*8+r)*16;
        if (a<bytes) {
            u4 v;
            asm volatile("buffer_load_dwordx4 %0, %1, %2, 0 offen" : "=v"(v):"v"(a),"s"(d):"memory");
        }
    }
    asm volatile("s_waitcnt vmcnt(0)" ::: "memory");
}
template<int Mode> __global__ void prime(uint32_t* ptr) {
    auto d=resource(ptr,target_bytes);
    const unsigned a=threadIdx.x*64;
    if constexpr (Mode==1) {
        uint32_t v;
        asm volatile("buffer_load_dword %0, %1, %2, 0 offen glc" :"=v"(v):"v"(a),"s"(d):"memory");
    }
    if constexpr (Mode==2)
        asm volatile("buffer_store_dword %0, %1, %2, 0 offen" ::"v"(written),"v"(a),"s"(d):"memory");
    if constexpr (Mode==3) {
        u4 v{written,written,written,written};
        #pragma unroll
        for (unsigned p=0;p<64;p+=16) {
            unsigned offset=a+p;
            asm volatile("buffer_store_dwordx4 %0, %1, %2, 0 offen" ::"v"(v),"v"(offset),"s"(d):"memory");
        }
    }
    asm volatile("s_waitcnt vmcnt(0)" ::: "memory");
}
struct Observation {uint64_t ticks; uint32_t value;};
template<bool GLC> __global__ void timed(const uint32_t* ptr, Observation* out) {
    auto d=resource(ptr,target_bytes);
    unsigned a=threadIdx.x*64;
    uint64_t first, last;
    uint32_t v;
#ifdef TIMED_GLOBAL
    auto address=reinterpret_cast<uint64_t>(ptr)+a;
#define GLOBAL_BODY(SFX) "s_memtime %0\ns_waitcnt lgkmcnt(0)\n" \
  "global_load_dword %2, %3, off" SFX "\ns_waitcnt vmcnt(0)\ns_memtime %1\ns_waitcnt lgkmcnt(0)"
    if constexpr(GLC) asm volatile(GLOBAL_BODY(" glc"):"=&s"(first),"=&s"(last),"=&v"(v):"v"(address):"memory");
    else asm volatile(GLOBAL_BODY(""):"=&s"(first),"=&s"(last),"=&v"(v):"v"(address):"memory");
#undef GLOBAL_BODY
#else
#define BODY(SFX) "s_memtime %0\ns_waitcnt lgkmcnt(0)\n" \
  "buffer_load_dword %2, %3, %4, 0 offen" SFX "\ns_waitcnt vmcnt(0)\ns_memtime %1\ns_waitcnt lgkmcnt(0)"
    if constexpr(GLC) asm volatile(BODY(" glc"):"=&s"(first),"=&s"(last),"=&v"(v):"v"(a),"s"(d):"memory");
    else asm volatile(BODY(""):"=&s"(first),"=&s"(last),"=&v"(v):"v"(a),"s"(d):"memory");
#undef BODY
#endif
    out[threadIdx.x]={last-first,v};
}

int main(){
    hipDeviceProp_t p{};
    if(hipGetDeviceProperties(&p,0)!=hipSuccess || p.pciBusID!=0x09 || p.pciDeviceID!=0 ||
       std::strncmp(p.gcnArchName,"gfx936",6)!=0) return 1;
    uint32_t *target=nullptr,*stream=nullptr;
    Observation *device=nullptr,h[64];
#define CHECK(X) if ((X)!=hipSuccess)return 2
    CHECK(hipMalloc(&target,target_bytes));CHECK(hipMalloc(&stream,max_stream));CHECK(hipMalloc(&device,sizeof(h)));
    CHECK(hipMemset(stream,0x49,max_stream));CHECK(hipDeviceSynchronize());
    fprintf(stderr,"pci=0000:%02x:%02x arch=%s target=%u stream=%u\n",p.pciBusID,p.pciDeviceID,p.gcnArchName,target_bytes,max_stream);
    puts("mode,glc,intervening_bytes,repeat,clock64_ticks,correct");
    bool ok=true;
    for(int glc:{0,1}) for(unsigned gap:{0u,1u<<20,4u<<20,8u<<20,16u<<20}) {
        for(int rep=-2;rep<11;++rep) for(int p=0;p<4;++p) {
            const int mode=(p+rep+4)%4;
            CHECK(hipMemset(target,0xc3,target_bytes));
            hipLaunchKernelGGL(touch,dim3(max_stream/(64*8*16)),dim3(64),0,0,stream,max_stream);
            CHECK(hipGetLastError());
            if(mode==1)hipLaunchKernelGGL((prime<1>),dim3(1),dim3(64),0,0,target);
            if(mode==2)hipLaunchKernelGGL((prime<2>),dim3(1),dim3(64),0,0,target);
            if(mode==3)hipLaunchKernelGGL((prime<3>),dim3(1),dim3(64),0,0,target);
            CHECK(hipGetLastError());
            if(gap)hipLaunchKernelGGL(touch,dim3(gap/(64*8*16)),dim3(64),0,0,stream,gap);
            CHECK(hipGetLastError());
            if(glc)hipLaunchKernelGGL((timed<true>),dim3(1),dim3(64),0,0,target,device);
            else hipLaunchKernelGGL((timed<false>),dim3(1),dim3(64),0,0,target,device);
            CHECK(hipGetLastError());CHECK(hipDeviceSynchronize());CHECK(hipMemcpy(h,device,sizeof(h),hipMemcpyDeviceToHost));
            bool good=true;
            uint32_t expected=mode>=2?written:base_value;
            for(auto &r:h) good&=r.value==expected;
            ok&=good;
            if(rep>=0)printf("%d,%d,%u,%d,%llu,%u\n",mode,glc,gap,rep,(unsigned long long)h[0].ticks,unsigned(good));
        }
    }
    CHECK(hipFree(target));CHECK(hipFree(stream));CHECK(hipFree(device));return ok?0:3;
#undef CHECK
}
