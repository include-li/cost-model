// Independent gfx936 GMEM probe. Four default dwordx4 loads, Wave64,
// two lanes per line. Only change immediate offsets: two pairs of common
// lines vs. four disjoint line sets. Run an equivalent GLC control too.
#include <hip/hip_runtime.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

using u4=uint32_t __attribute__((ext_vector_type(4)));
constexpr unsigned blocks=8192, stride=8192, scrub_mib=32;
__host__ __device__ uint32_t val(unsigned word) { return (word*2654435761u) ^ (word >> 7); }
__host__ __device__ uint32_t accumulate(uint32_t dst, uint32_t v) { return (dst << 7 | dst >> 25) + v; }
__global__ void fill(uint32_t* p, unsigned n) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i<n) p[i]=val(i);
    return;
}
__global__ void touch(const uint32_t* p) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    u4 x;
    asm volatile("global_load_dwordx4 %0, %1, off" : "=v"(x) : "v"(p+4*i) : "memory");
    asm volatile("s_waitcnt vmcnt(0)" ::: "memory");
    return;
}

template<bool Paired, bool GLC> __global__ void probe(const uint8_t* p, uint32_t* out) {
    const unsigned l=threadIdx.x;
    const auto* addr=p+blockIdx.x*stride+(l/2)*64+(l%2)*32+4096;
    u4 a,b,c,d;
#define BODY(O1,O2,O3,FLAGS) \
    "global_load_dwordx4 %0, %4, off offset:-4096" FLAGS "\n\t" \
    "global_load_dwordx4 %1, %4, off offset:" O1 FLAGS "\n\t" \
    "global_load_dwordx4 %2, %4, off offset:" O2 FLAGS "\n\t" \
    "global_load_dwordx4 %3, %4, off offset:" O3 FLAGS "\n\t" \
    "s_waitcnt vmcnt(0)" : "=&v"(a), "=&v"(b), "=&v"(c), "=&v"(d) : "v"(addr) : "memory"
    if constexpr(Paired && GLC) asm volatile(BODY("-4080","-2048","-2032"," glc"));
    if constexpr(Paired && !GLC) asm volatile(BODY("-4080","-2048","-2032",""));
    if constexpr(!Paired && GLC) asm volatile(BODY("-2032","0","2064"," glc"));
    if constexpr(!Paired && !GLC) asm volatile(BODY("-2032","0","2064",""));
#undef BODY
    if (l==0 || l==63) {
        uint32_t sum=0;
        for (auto v:{a,b,c,d}) for (unsigned j=0;j<4;++j) sum=accumulate(sum,v[j]);
        out[2*blockIdx.x+(l==63)]=sum;
    }
    return;
}

int main() {
#define CHECK(expr) do { const auto e=(expr); if(e!=hipSuccess){std::fprintf(stderr,"%s: %s\n",#expr,hipGetErrorString(e)); return 2;}} while(0)
    hipDeviceProp_t info{};
    CHECK(hipGetDeviceProperties(&info,0));
    if (info.pciBusID!=0x09 || info.pciDeviceID!=0 || std::strncmp(info.gcnArchName,"gfx936",6)!=0 || info.warpSize!=64) return 1;
    std::fprintf(stderr,"pci=0000:%02x:%02x arch=%s blocks=%u stride=%u\n",info.pciBusID,info.pciDeviceID,info.gcnArchName,blocks,stride);
    constexpr unsigned bytes=blocks*stride+64, clean=scrub_mib<<20;
    uint32_t *p=nullptr,*scrub=nullptr,*out=nullptr;
    CHECK(hipMalloc(&p,bytes)); CHECK(hipMalloc(&scrub,clean)); CHECK(hipMalloc(&out,2*blocks*sizeof(uint32_t)));
    if (reinterpret_cast<uintptr_t>(p)%64) return 3;
    fill<<<(bytes/4+255)/256,256>>>(p,bytes/4); CHECK(hipMemset(scrub,0,clean)); CHECK(hipDeviceSynchronize());
    hipEvent_t first,last; CHECK(hipEventCreate(&first)); CHECK(hipEventCreate(&last));
    std::vector<uint32_t> h(2*blocks);
    std::puts("phase_bytes,glc,paired,repeat,elapsed_us,correct");
    for (int r=-1;r<7;++r) for (unsigned phase:{0u,16u,32u,48u}) for (unsigned i=0;i<4;++i) {
        bool pair=(((i + (r+1)%4) % 4) & 1), glc=(((i+(r+1)%4)%4)&2);
        // Disjoint 32 MiB read stream before each event, outside measurement.
        touch<<<clean/(16*256),256>>>(scrub);
        CHECK(hipEventRecord(first));
        auto* in=reinterpret_cast<const uint8_t*>(p)+phase;
        if (pair) {
            if (glc) probe<true,true><<<blocks,64>>>(in,out);
            else probe<true,false><<<blocks,64>>>(in,out);
        } else {
            if (glc) probe<false,true><<<blocks,64>>>(in,out);
            else probe<false,false><<<blocks,64>>>(in,out);
        }
        CHECK(hipGetLastError()); CHECK(hipEventRecord(last)); CHECK(hipEventSynchronize(last));
        float ms=0; CHECK(hipEventElapsedTime(&ms,first,last));
        CHECK(hipMemcpy(h.data(),out,h.size()*sizeof(h[0]),hipMemcpyDeviceToHost));
        bool ok=true;
        std::array<unsigned,4> offsets=pair?std::array<unsigned,4>{0,16,2048,2064}:std::array<unsigned,4>{0,2064,4096,6160};
        for (unsigned b=0;b<blocks;++b) for (unsigned l:{0u,63u}) {
            const unsigned base=phase+b*stride+(l/2)*64+(l%2)*32;
            uint32_t expect=0;
            for (auto o:offsets) for (unsigned j=0;j<4;++j) expect=accumulate(expect,val((base+o)/4+j));
            ok &= h[2*b+(l==63)]==expect;
        }
        if (r>=0) std::printf("%u,%u,%u,%d,%.5f,%d\n",phase,unsigned(glc),unsigned(pair),r,ms*1000.,int(ok));
        if (!ok) return 4;
    }
    CHECK(hipEventDestroy(first)); CHECK(hipEventDestroy(last));
    CHECK(hipFree(p)); CHECK(hipFree(scrub)); CHECK(hipFree(out));
}
