#include <hip/hip_runtime.h>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <algorithm>
#ifndef OP_ID
#define OP_ID 0
#endif
#ifndef OP_NAME
#define OP_NAME "v_add_f32"
#endif
__device__ __forceinline__ float native(float x) {
 float y;uint32_t u=__float_as_uint(x),v;
#if OP_ID == 0
 asm volatile("v_add_f32 %0, %2, %1" : "=v"(y) : "v"(x),"v"(0.125f));return y;
#elif OP_ID == 1
 asm volatile("v_mul_f32 %0, %2, %1" : "=v"(y) : "v"(x),"v"(1.25f));return y;
#elif OP_ID == 2
 asm volatile("v_fma_f32 %0, %1, %2, %3" : "=v"(y) : "v"(x),"v"(2.0f),"v"(0.5f));return y;
#elif OP_ID == 3
 asm volatile("v_add_u32 %0, %2, %1" : "=v"(v) : "v"(u),"v"(5U));return __uint_as_float(v);
#elif OP_ID == 4
 asm volatile("v_and_b32 %0, %2, %1" : "=v"(v) : "v"(u),"v"(0xfffffffeU));return __uint_as_float(v);
#elif OP_ID == 5
 asm volatile("v_xor_b32 %0, %2, %1" : "=v"(v) : "v"(u),"v"(0x00010001U));return __uint_as_float(v);
#elif OP_ID == 6
 asm volatile("v_lshlrev_b32 %0, %2, %1" : "=v"(v) : "v"(u),"v"(1U));return __uint_as_float(v);
#elif OP_ID == 7
 asm volatile("v_lshrrev_b32 %0, %2, %1" : "=v"(v) : "v"(u),"v"(1U));return __uint_as_float(v);
#endif
}
__device__ __forceinline__ float normalize(float x) {
 uint32_t v,u=__float_as_uint(x);
 asm volatile("v_and_b32 %0, 0x007fffff, %1" : "=v"(v) : "v"(u));
 asm volatile("v_or_b32 %0, 0x3f800000, %1" : "=v"(u) : "v"(v));return __uint_as_float(u);
}
template<int S> __device__ __forceinline__ void keep(float (&x)[S]) {
 if constexpr(S==1)asm volatile("" : "+v"(x[0]));
 else if constexpr(S==8)asm volatile("" : "+v"(x[0]),"+v"(x[1]),"+v"(x[2]),"+v"(x[3]),"+v"(x[4]),"+v"(x[5]),"+v"(x[6]),"+v"(x[7]));
 else if constexpr(S==16)asm volatile("" : "+v"(x[0]),"+v"(x[1]),"+v"(x[2]),"+v"(x[3]),"+v"(x[4]),"+v"(x[5]),"+v"(x[6]),"+v"(x[7]),"+v"(x[8]),"+v"(x[9]),"+v"(x[10]),"+v"(x[11]),"+v"(x[12]),"+v"(x[13]),"+v"(x[14]),"+v"(x[15]));
 else if constexpr(S==32)asm volatile("" : "+v"(x[0]),"+v"(x[1]),"+v"(x[2]),"+v"(x[3]),"+v"(x[4]),"+v"(x[5]),"+v"(x[6]),"+v"(x[7]),"+v"(x[8]),"+v"(x[9]),"+v"(x[10]),"+v"(x[11]),"+v"(x[12]),"+v"(x[13]),"+v"(x[14]),"+v"(x[15]),"+v"(x[16]),"+v"(x[17]),"+v"(x[18]),"+v"(x[19]),"+v"(x[20]),"+v"(x[21]),"+v"(x[22]),"+v"(x[23]),"+v"(x[24]),"+v"(x[25]),"+v"(x[26]),"+v"(x[27]),"+v"(x[28]),"+v"(x[29]),"+v"(x[30]),"+v"(x[31]));
}
template<int S,bool TEST,bool DEP> __global__ void probe(uint64_t* ticks,uint32_t* sink,int rounds) {
 float x[S];
 #pragma unroll
 for(int s=0;s<S;s++)x[s]=1.125f+0.01f*s;
 __syncthreads();uint64_t begin=clock64();
 #pragma unroll 1
 for(int r=0;r<rounds;r++) {
  #pragma unroll
  for(int u=0;u<8;u++) {
   #pragma unroll
   for(int s=0;s<S;s++) {
    if constexpr(DEP) {if constexpr(TEST)x[s]=native(x[s]);x[s]=normalize(x[s]);}
    else {if constexpr(TEST)x[s]=native(1.25f+0.01f*s);else asm volatile("" : "+v"(x[s]));}
   }
   keep(x);
  }
 }
 uint64_t end=clock64();uint32_t sum=0;
 #pragma unroll
 for(int s=0;s<S;s++)sum+=__float_as_uint(x[s]);
 ticks[threadIdx.x]=end-begin;sink[threadIdx.x]=sum;
}
#define CHECK(x) do{hipError_t e=(x);if(e!=hipSuccess){fprintf(stderr,"HIP error: %s\n",hipGetErrorString(e));exit(2);}}while(0)
uint32_t bits(float x){uint32_t v;std::memcpy(&v,&x,4);return v;}
float from_bits(uint32_t v){float x;std::memcpy(&x,&v,4);return x;}
float cpu_native(float x) {
 uint32_t v=bits(x);
#if OP_ID == 0
 return x+0.125f;
#elif OP_ID == 1
 return x*1.25f;
#elif OP_ID == 2
 return std::fma(x,2.0f,0.5f);
#elif OP_ID == 3
 return from_bits(v+5);
#elif OP_ID == 4
 return from_bits(v&0xfffffffeU);
#elif OP_ID == 5
 return from_bits(v^0x00010001U);
#elif OP_ID == 6
 return from_bits(v<<1);
#elif OP_ID == 7
 return from_bits(v>>1);
#endif
}
template<int S,bool DEP> void run(uint64_t* d,uint32_t* out,int waves,int rounds) {
 int threads=64*waves;std::vector<uint64_t> h(threads);std::vector<uint32_t> values(threads);uint32_t expected=0;
 for(int s=0;s<S;s++) {
  float x=DEP ? 1.125f+0.01f*s : cpu_native(1.25f+0.01f*s);
  if constexpr(DEP)for(int r=0;r<rounds*8;r++){x=cpu_native(x);x=from_bits((bits(x)&0x007fffffU)|0x3f800000U);}
  expected+=bits(x);
 }
 auto test=[&](){hipLaunchKernelGGL((probe<S,true,DEP>),dim3(1),dim3(threads),0,0,d,out,rounds);CHECK(hipDeviceSynchronize());CHECK(hipMemcpy(h.data(),d,threads*sizeof(uint64_t),hipMemcpyDeviceToHost));auto time=*std::max_element(h.begin(),h.end());CHECK(hipMemcpy(values.data(),out,threads*sizeof(uint32_t),hipMemcpyDeviceToHost));for(int lane=0;lane<threads;lane++)if(values[lane]!=expected){fprintf(stderr,"correctness failure op=%s streams=%d dep=%d waves=%d rounds=%d lane=%d actual=%x expected=%x\n",OP_NAME,S,int(DEP),waves,rounds,lane,values[lane],expected);exit(3);}return time;};
 auto control=[&](){hipLaunchKernelGGL((probe<S,false,DEP>),dim3(1),dim3(threads),0,0,d,out,rounds);CHECK(hipDeviceSynchronize());CHECK(hipMemcpy(h.data(),d,threads*sizeof(uint64_t),hipMemcpyDeviceToHost));return *std::max_element(h.begin(),h.end());};
 for(int warmup=0;warmup<5;warmup++)test();
 for(int rep=0;rep<30;rep++){uint64_t measured,base;if(rep%2==0){base=control();measured=test();}else{measured=test();base=control();}
  printf("%s,%s,%d,%d,%d,%d,%llu,%llu,%lld\n",OP_NAME,DEP?"dependent_normalized":"independent_issue",S,waves,rounds,rep,(unsigned long long)measured,(unsigned long long)base,(long long)measured-(long long)base);
 }
}
int main(){hipDeviceProp_t props;CHECK(hipGetDeviceProperties(&props,0));fprintf(stderr,"device=%s arch=%s compute_units=%d wave_size=%d\n",props.name,props.gcnArchName,props.multiProcessorCount,props.warpSize);uint64_t*d;uint32_t*out;CHECK(hipMalloc(&d,1024*sizeof(uint64_t)));CHECK(hipMalloc(&out,1024*sizeof(uint32_t)));puts("opcode,metric,streams,waves,rounds,repeat,measured_ticks,control_ticks,effective_ticks");
 for(int n:{128,256,512}){run<1,true>(d,out,1,n);for(int waves:{1,2,4,8,16}){run<8,false>(d,out,waves,n);run<16,false>(d,out,waves,n);run<32,false>(d,out,waves,n);}}
 CHECK(hipFree(d));CHECK(hipFree(out));}
