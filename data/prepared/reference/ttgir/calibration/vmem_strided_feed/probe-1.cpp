// Independent Wave64 VMEM issue/feed study. Each workgroup covers a fixed
// byte rectangle. Compare ownership, pitch and base phase with identical
// logical reads across variants; no operator program or timing input.
#include <hip/hip_runtime.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

constexpr unsigned bytes=32u<<20, width=128, tile_rows=64, blocks=bytes/(width*tile_rows);
using u2=uint32_t __attribute__((ext_vector_type(2)));
using u4=uint32_t __attribute__((ext_vector_type(4)));

template<unsigned W, unsigned B, unsigned Pitch> __global__ __launch_bounds__(W*64)
void read_tile(const uint8_t* in, uint32_t* out) {
    constexpr unsigned ncol=width/B, nrow=64/ncol, count=tile_rows/(W*nrow);
    // Place two neighbouring column tiles together before traversing rows.
    // Device traffic is the entire allocation for every pitch/ownership.
    constexpr unsigned pairs=Pitch>=256?Pitch/256:1;
    constexpr unsigned adjacent=Pitch>=256?2:1;
    constexpr unsigned groups=blocks/(pairs*adjacent);
    const uint32_t cta=blockIdx.x;
    const uint32_t group=(cta/adjacent)%groups, stripe=(cta/adjacent)/groups;
    const uint64_t base=reinterpret_cast<uint64_t>(in);
    const u4 descriptor={uint32_t(base),uint32_t(base>>32),bytes,(7u<<12)|(4u<<15)};
    unsigned lane=threadIdx.x&63, warp=threadIdx.x>>6;
    const uint32_t start=(group*tile_rows+warp*nrow+lane/ncol)*Pitch+
                         (stripe*adjacent+cta%adjacent)*width+(lane%ncol)*B;
    // Keep the raw VMEM destination groups separate from the advancing
    // address. The compiler cannot infer asynchronous VGPR defs in isolated
    // inline asm statements. Read all used results only after the raw wait.
#define BURST(OP) \
    OP " %[first], %[base], %[desc], 0 offen\n" \
    "v_mov_b32_e32 %[next], %[base]\n" \
    ".rept %c[middle]\n" \
    "v_add_u32_e32 %[next], %[step], %[next]\n" \
    OP " %[discard], %[next], %[desc], 0 offen\n" \
    ".endr\n" \
    "v_add_u32_e32 %[next], %[step], %[next]\n" \
    OP " %[last], %[next], %[desc], 0 offen\n" \
    "s_waitcnt vmcnt(0)"
    uint32_t cursor;
    uint32_t answer;
    if constexpr(B==8){
        u2 first,last,discard;
        asm volatile(BURST("buffer_load_dwordx2")
            :[first]"=&v"(first),[last]"=&v"(last),[discard]"=&v"(discard),[next]"=&v"(cursor)
            :[base]"v"(start),[desc]"s"(descriptor),[step]"s"(unsigned(W*nrow*Pitch)),[middle]"n"(count-2):"memory");
        answer=first[0]+last[1];
        if constexpr(count>2) answer ^= discard[0]^last[0];
    }else{
        u4 first,last,discard;
        asm volatile(BURST("buffer_load_dwordx4")
            :[first]"=&v"(first),[last]"=&v"(last),[discard]"=&v"(discard),[next]"=&v"(cursor)
            :[base]"v"(start),[desc]"s"(descriptor),[step]"s"(unsigned(W*nrow*Pitch)),[middle]"n"(count-2):"memory");
        answer=first[0]+last[3];
        if constexpr(count>2) answer ^= discard[0]^last[0];
    }
#undef BURST
    if(lane==0) out[cta*W+warp]=answer^(cursor^(start+(count-1)*W*nrow*Pitch));
}

struct Case {unsigned w,b,p,s;};
void launch(Case c,const uint8_t* in,uint32_t* out){
#define CASE(W,B,P) if(c.w==W&&c.b==B&&c.p==P) hipLaunchKernelGGL((read_tile<W,B,P>),dim3(blocks),dim3(W*64),0,0,in+c.s,out)
#define PITCH(P) CASE(1,8,P);CASE(1,16,P);CASE(4,8,P);CASE(4,16,P)
    PITCH(128);PITCH(512);PITCH(4096);
#undef PITCH
#undef CASE
}

int main(){
    hipDeviceProp_t d{};
    if(hipGetDeviceProperties(&d,0)!=hipSuccess || d.pciBusID!=0x09 || d.pciDeviceID!=0 || std::strncmp(d.gcnArchName,"gfx936",6)) return 1;
    uint8_t *in[2]{};
    uint32_t *out=nullptr;
    for(unsigned i=0;i<2;++i)
        if(hipMalloc(&in[i],bytes+64)!=hipSuccess || hipMemset(in[i],i?0x0d:0x38,bytes+64)!=hipSuccess) return 2;
    if(hipMalloc(&out,blocks*4*sizeof(*out))!=hipSuccess || hipDeviceSynchronize()!=hipSuccess) return 2;
    hipEvent_t a,e;
    if(hipEventCreate(&a)!=hipSuccess||hipEventCreate(&e)!=hipSuccess) return 2;
    fprintf(stderr,"pci=0000:%02x:%02x arch=%s bytes=%u blocks=%u\n",d.pciBusID,d.pciDeviceID,d.gcnArchName,bytes,blocks);
    printf("waves,width_bytes,pitch_bytes,base_phase,repeat,gpu_ms,correct\n");
    std::vector<uint32_t> check(blocks*4);
    std::vector<Case> cases;
    for(unsigned p:{128u,512u,4096u}) for(unsigned s:{32u,48u})
        for(unsigned w:{1u,4u}) for(unsigned b:{8u,16u}) cases.push_back({w,b,p,s});
    bool good=true;
    for(int trial=-2;trial<7;++trial){
        std::rotate(cases.begin(),cases.begin()+7,cases.end());
        for(size_t k=0;k<cases.size();++k){
            Case c=cases[k]; unsigned source=(k+trial+2)&1u;
            if(hipEventRecord(a)!=hipSuccess) return 3;
            launch(c,in[source],out);
            if(hipGetLastError()!=hipSuccess||hipEventRecord(e)!=hipSuccess||hipEventSynchronize(e)!=hipSuccess) return 3;
            float ms=0;
            if(hipEventElapsedTime(&ms,a,e)!=hipSuccess||hipMemcpy(check.data(),out,blocks*c.w*4,hipMemcpyDeviceToHost)!=hipSuccess) return 3;
            uint32_t expected=source?0x1a1a1a1au:0x70707070u;
            bool ok=ms>0 && std::all_of(check.begin(),check.begin()+blocks*c.w,[&](uint32_t x){return x==expected;});
            good &= ok;
            if(trial>=0) printf("%u,%u,%u,%u,%d,%.9g,%u\n",c.w,c.b,c.p,c.s,trial,ms,unsigned(ok));
        }
    }
    if(hipFree(out)!=hipSuccess||hipFree(in[0])!=hipSuccess||hipFree(in[1])!=hipSuccess) return 5;
    return good?0:4;
}
