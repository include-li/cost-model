#include <hip/hip_runtime.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <vector>
#ifndef OP_ID
#define OP_ID 0
#endif
#ifndef DEGREE
#define DEGREE 1
#endif
#ifndef OP_NAME
#define OP_NAME "ds_read_b32"
#endif
using u32x2=uint32_t __attribute__((ext_vector_type(2)));
using u32x3=uint32_t __attribute__((ext_vector_type(3)));
using u32x4=uint32_t __attribute__((ext_vector_type(4)));
constexpr uint32_t INIT=0xa5a5a5a5u,WRITE=0x12345a5au;

#if OP_ID == 0
using Value=u32x2;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=2,FOOTPRINT=2,ROW_BYTES=64,BITS=32,SEPARATION=4,TAIL=8;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 1
using Value=u32x4;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=4,FOOTPRINT=2,ROW_BYTES=64,BITS=64,SEPARATION=128,TAIL=136;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 2
using Value=u32x2;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=2,FOOTPRINT=1,ROW_BYTES=512,BITS=32,SEPARATION=256,TAIL=260;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 3
using Value=u32x4;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=4,FOOTPRINT=2,ROW_BYTES=512,BITS=64,SEPARATION=4096,TAIL=4104;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 4
using Value=u32x4;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=4,FOOTPRINT=4,ROW_BYTES=64,BITS=128,SEPARATION=0,TAIL=16;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 5
using Value=uint32_t;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=32,SEPARATION=0,TAIL=4;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 6
using Value=u32x2;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=2,FOOTPRINT=2,ROW_BYTES=64,BITS=64,SEPARATION=0,TAIL=8;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 7
using Value=u32x3;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=3,FOOTPRINT=3,ROW_BYTES=64,BITS=96,SEPARATION=0,TAIL=12;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 8
using Value=uint32_t;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=16,SEPARATION=0,TAIL=2;
constexpr uint32_t EXPECTED=0x0000a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 9
using Value=uint32_t;
constexpr bool IS_WRITE=false;
#define IS_READ 1
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=8,SEPARATION=0,TAIL=1;
constexpr uint32_t EXPECTED=0x000000a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 10
using Value=u32x2;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=2,FOOTPRINT=2,ROW_BYTES=64,BITS=32,SEPARATION=4,TAIL=8;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 11
using Value=u32x4;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=4,FOOTPRINT=4,ROW_BYTES=64,BITS=64,SEPARATION=8,TAIL=16;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 12
using Value=u32x2;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=2,FOOTPRINT=1,ROW_BYTES=512,BITS=32,SEPARATION=256,TAIL=260;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 13
using Value=u32x4;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=4,FOOTPRINT=2,ROW_BYTES=512,BITS=64,SEPARATION=512,TAIL=520;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 14
using Value=u32x4;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=4,FOOTPRINT=4,ROW_BYTES=64,BITS=128,SEPARATION=0,TAIL=16;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED,EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1]+x[2]+x[3];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 15
using Value=uint32_t;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=16,SEPARATION=0,TAIL=2;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 16
using Value=uint32_t;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=16,SEPARATION=0,TAIL=2;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 17
using Value=uint32_t;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=32,SEPARATION=0,TAIL=4;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif

#if OP_ID == 18
using Value=u32x2;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=2,FOOTPRINT=2,ROW_BYTES=64,BITS=64,SEPARATION=0,TAIL=8;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return Value{EXPECTED,EXPECTED};}
__device__ __forceinline__ uint32_t sum_value(Value x){return x[0]+x[1];}
__device__ __forceinline__ uint32_t first_value(Value x){return x[0];}
#endif

#if OP_ID == 19
using Value=uint32_t;
constexpr bool IS_WRITE=true;
#define IS_READ 0
constexpr int WORDS=1,FOOTPRINT=1,ROW_BYTES=64,BITS=8,SEPARATION=0,TAIL=1;
constexpr uint32_t EXPECTED=0xa5a5a5a5u;
__device__ __forceinline__ Value initial_value(){return EXPECTED;}
__device__ __forceinline__ uint32_t sum_value(Value x){return x;}
__device__ __forceinline__ uint32_t first_value(Value x){return x;}
#endif
constexpr int MAX_THREADS=(WORDS>=3)?512:1024;
constexpr int BANKSLOTS=32/(FOOTPRINT*DEGREE);
constexpr int MAX_LANE_ADDR=((63%BANKSLOTS)*FOOTPRINT+32*(63/BANKSLOTS))*4;
__device__ __forceinline__ uint32_t lane_address(uint32_t index,uint32_t wave=0){return wave*8192 + (index/16)*256 + (index%8)*16 + ((index/8)%2)*(DEGREE==1?8:128);}
template<bool TEST,int N> __device__ __forceinline__ void burst(uint32_t address,Value (&values)[N]) {
 if constexpr(!TEST){
#pragma unroll
  for(int j=0;j<N;++j)values[j]=initial_value();asm volatile("" ::: "memory");
 } else {
#if OP_ID == 0
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b32 %0, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b32 %0, %2 offset0:0 offset1:1\nds_read2_b32 %1, %2 offset0:16 offset1:17\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b32 %0, %4 offset0:0 offset1:1\nds_read2_b32 %1, %4 offset0:16 offset1:17\nds_read2_b32 %2, %4 offset0:32 offset1:33\nds_read2_b32 %3, %4 offset0:48 offset1:49\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b32 %0, %8 offset0:0 offset1:1\nds_read2_b32 %1, %8 offset0:16 offset1:17\nds_read2_b32 %2, %8 offset0:32 offset1:33\nds_read2_b32 %3, %8 offset0:48 offset1:49\nds_read2_b32 %4, %8 offset0:64 offset1:65\nds_read2_b32 %5, %8 offset0:80 offset1:81\nds_read2_b32 %6, %8 offset0:96 offset1:97\nds_read2_b32 %7, %8 offset0:112 offset1:113\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b32 %0, %16 offset0:0 offset1:1\nds_read2_b32 %1, %16 offset0:16 offset1:17\nds_read2_b32 %2, %16 offset0:32 offset1:33\nds_read2_b32 %3, %16 offset0:48 offset1:49\nds_read2_b32 %4, %16 offset0:64 offset1:65\nds_read2_b32 %5, %16 offset0:80 offset1:81\nds_read2_b32 %6, %16 offset0:96 offset1:97\nds_read2_b32 %7, %16 offset0:112 offset1:113\nds_read2_b32 %8, %16 offset0:128 offset1:129\nds_read2_b32 %9, %16 offset0:144 offset1:145\nds_read2_b32 %10, %16 offset0:160 offset1:161\nds_read2_b32 %11, %16 offset0:176 offset1:177\nds_read2_b32 %12, %16 offset0:192 offset1:193\nds_read2_b32 %13, %16 offset0:208 offset1:209\nds_read2_b32 %14, %16 offset0:224 offset1:225\nds_read2_b32 %15, %16 offset0:240 offset1:241\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 1
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b64 %0, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b64 %0, %2 offset0:0 offset1:1\nds_read2_b64 %1, %2 offset0:8 offset1:9\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b64 %0, %4 offset0:0 offset1:1\nds_read2_b64 %1, %4 offset0:8 offset1:9\nds_read2_b64 %2, %4 offset0:16 offset1:17\nds_read2_b64 %3, %4 offset0:24 offset1:25\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b64 %0, %8 offset0:0 offset1:1\nds_read2_b64 %1, %8 offset0:8 offset1:9\nds_read2_b64 %2, %8 offset0:16 offset1:17\nds_read2_b64 %3, %8 offset0:24 offset1:25\nds_read2_b64 %4, %8 offset0:32 offset1:33\nds_read2_b64 %5, %8 offset0:40 offset1:41\nds_read2_b64 %6, %8 offset0:48 offset1:49\nds_read2_b64 %7, %8 offset0:56 offset1:57\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2_b64 %0, %16 offset0:0 offset1:1\nds_read2_b64 %1, %16 offset0:8 offset1:9\nds_read2_b64 %2, %16 offset0:16 offset1:17\nds_read2_b64 %3, %16 offset0:24 offset1:25\nds_read2_b64 %4, %16 offset0:32 offset1:33\nds_read2_b64 %5, %16 offset0:40 offset1:41\nds_read2_b64 %6, %16 offset0:48 offset1:49\nds_read2_b64 %7, %16 offset0:56 offset1:57\nds_read2_b64 %8, %16 offset0:64 offset1:65\nds_read2_b64 %9, %16 offset0:72 offset1:73\nds_read2_b64 %10, %16 offset0:80 offset1:81\nds_read2_b64 %11, %16 offset0:88 offset1:89\nds_read2_b64 %12, %16 offset0:96 offset1:97\nds_read2_b64 %13, %16 offset0:104 offset1:105\nds_read2_b64 %14, %16 offset0:112 offset1:113\nds_read2_b64 %15, %16 offset0:120 offset1:121\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 2
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b32 %0, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b32 %0, %2 offset0:0 offset1:1\nds_read2st64_b32 %1, %2 offset0:2 offset1:3\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b32 %0, %4 offset0:0 offset1:1\nds_read2st64_b32 %1, %4 offset0:2 offset1:3\nds_read2st64_b32 %2, %4 offset0:4 offset1:5\nds_read2st64_b32 %3, %4 offset0:6 offset1:7\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b32 %0, %8 offset0:0 offset1:1\nds_read2st64_b32 %1, %8 offset0:2 offset1:3\nds_read2st64_b32 %2, %8 offset0:4 offset1:5\nds_read2st64_b32 %3, %8 offset0:6 offset1:7\nds_read2st64_b32 %4, %8 offset0:8 offset1:9\nds_read2st64_b32 %5, %8 offset0:10 offset1:11\nds_read2st64_b32 %6, %8 offset0:12 offset1:13\nds_read2st64_b32 %7, %8 offset0:14 offset1:15\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b32 %0, %16 offset0:0 offset1:1\nds_read2st64_b32 %1, %16 offset0:2 offset1:3\nds_read2st64_b32 %2, %16 offset0:4 offset1:5\nds_read2st64_b32 %3, %16 offset0:6 offset1:7\nds_read2st64_b32 %4, %16 offset0:8 offset1:9\nds_read2st64_b32 %5, %16 offset0:10 offset1:11\nds_read2st64_b32 %6, %16 offset0:12 offset1:13\nds_read2st64_b32 %7, %16 offset0:14 offset1:15\nds_read2st64_b32 %8, %16 offset0:16 offset1:17\nds_read2st64_b32 %9, %16 offset0:18 offset1:19\nds_read2st64_b32 %10, %16 offset0:20 offset1:21\nds_read2st64_b32 %11, %16 offset0:22 offset1:23\nds_read2st64_b32 %12, %16 offset0:24 offset1:25\nds_read2st64_b32 %13, %16 offset0:26 offset1:27\nds_read2st64_b32 %14, %16 offset0:28 offset1:29\nds_read2st64_b32 %15, %16 offset0:30 offset1:31\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 3
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b64 %0, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b64 %0, %2 offset0:0 offset1:1\nds_read2st64_b64 %1, %2 offset0:1 offset1:2\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b64 %0, %4 offset0:0 offset1:1\nds_read2st64_b64 %1, %4 offset0:1 offset1:2\nds_read2st64_b64 %2, %4 offset0:2 offset1:3\nds_read2st64_b64 %3, %4 offset0:3 offset1:4\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b64 %0, %8 offset0:0 offset1:1\nds_read2st64_b64 %1, %8 offset0:1 offset1:2\nds_read2st64_b64 %2, %8 offset0:2 offset1:3\nds_read2st64_b64 %3, %8 offset0:3 offset1:4\nds_read2st64_b64 %4, %8 offset0:4 offset1:5\nds_read2st64_b64 %5, %8 offset0:5 offset1:6\nds_read2st64_b64 %6, %8 offset0:6 offset1:7\nds_read2st64_b64 %7, %8 offset0:7 offset1:8\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read2st64_b64 %0, %16 offset0:0 offset1:1\nds_read2st64_b64 %1, %16 offset0:1 offset1:2\nds_read2st64_b64 %2, %16 offset0:2 offset1:3\nds_read2st64_b64 %3, %16 offset0:3 offset1:4\nds_read2st64_b64 %4, %16 offset0:4 offset1:5\nds_read2st64_b64 %5, %16 offset0:5 offset1:6\nds_read2st64_b64 %6, %16 offset0:6 offset1:7\nds_read2st64_b64 %7, %16 offset0:7 offset1:8\nds_read2st64_b64 %8, %16 offset0:8 offset1:9\nds_read2st64_b64 %9, %16 offset0:9 offset1:10\nds_read2st64_b64 %10, %16 offset0:10 offset1:11\nds_read2st64_b64 %11, %16 offset0:11 offset1:12\nds_read2st64_b64 %12, %16 offset0:12 offset1:13\nds_read2st64_b64 %13, %16 offset0:13 offset1:14\nds_read2st64_b64 %14, %16 offset0:14 offset1:15\nds_read2st64_b64 %15, %16 offset0:15 offset1:16\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 4
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b128 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b128 %0, %2 offset:0\nds_read_b128 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b128 %0, %4 offset:0\nds_read_b128 %1, %4 offset:64\nds_read_b128 %2, %4 offset:128\nds_read_b128 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b128 %0, %8 offset:0\nds_read_b128 %1, %8 offset:64\nds_read_b128 %2, %8 offset:128\nds_read_b128 %3, %8 offset:192\nds_read_b128 %4, %8 offset:256\nds_read_b128 %5, %8 offset:320\nds_read_b128 %6, %8 offset:384\nds_read_b128 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b128 %0, %16 offset:0\nds_read_b128 %1, %16 offset:64\nds_read_b128 %2, %16 offset:128\nds_read_b128 %3, %16 offset:192\nds_read_b128 %4, %16 offset:256\nds_read_b128 %5, %16 offset:320\nds_read_b128 %6, %16 offset:384\nds_read_b128 %7, %16 offset:448\nds_read_b128 %8, %16 offset:512\nds_read_b128 %9, %16 offset:576\nds_read_b128 %10, %16 offset:640\nds_read_b128 %11, %16 offset:704\nds_read_b128 %12, %16 offset:768\nds_read_b128 %13, %16 offset:832\nds_read_b128 %14, %16 offset:896\nds_read_b128 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 5
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b32 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b32 %0, %2 offset:0\nds_read_b32 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b32 %0, %4 offset:0\nds_read_b32 %1, %4 offset:64\nds_read_b32 %2, %4 offset:128\nds_read_b32 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b32 %0, %8 offset:0\nds_read_b32 %1, %8 offset:64\nds_read_b32 %2, %8 offset:128\nds_read_b32 %3, %8 offset:192\nds_read_b32 %4, %8 offset:256\nds_read_b32 %5, %8 offset:320\nds_read_b32 %6, %8 offset:384\nds_read_b32 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b32 %0, %16 offset:0\nds_read_b32 %1, %16 offset:64\nds_read_b32 %2, %16 offset:128\nds_read_b32 %3, %16 offset:192\nds_read_b32 %4, %16 offset:256\nds_read_b32 %5, %16 offset:320\nds_read_b32 %6, %16 offset:384\nds_read_b32 %7, %16 offset:448\nds_read_b32 %8, %16 offset:512\nds_read_b32 %9, %16 offset:576\nds_read_b32 %10, %16 offset:640\nds_read_b32 %11, %16 offset:704\nds_read_b32 %12, %16 offset:768\nds_read_b32 %13, %16 offset:832\nds_read_b32 %14, %16 offset:896\nds_read_b32 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 6
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b64 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b64 %0, %2 offset:0\nds_read_b64 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b64 %0, %4 offset:0\nds_read_b64 %1, %4 offset:64\nds_read_b64 %2, %4 offset:128\nds_read_b64 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b64 %0, %8 offset:0\nds_read_b64 %1, %8 offset:64\nds_read_b64 %2, %8 offset:128\nds_read_b64 %3, %8 offset:192\nds_read_b64 %4, %8 offset:256\nds_read_b64 %5, %8 offset:320\nds_read_b64 %6, %8 offset:384\nds_read_b64 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b64 %0, %16 offset:0\nds_read_b64 %1, %16 offset:64\nds_read_b64 %2, %16 offset:128\nds_read_b64 %3, %16 offset:192\nds_read_b64 %4, %16 offset:256\nds_read_b64 %5, %16 offset:320\nds_read_b64 %6, %16 offset:384\nds_read_b64 %7, %16 offset:448\nds_read_b64 %8, %16 offset:512\nds_read_b64 %9, %16 offset:576\nds_read_b64 %10, %16 offset:640\nds_read_b64 %11, %16 offset:704\nds_read_b64 %12, %16 offset:768\nds_read_b64 %13, %16 offset:832\nds_read_b64 %14, %16 offset:896\nds_read_b64 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 7
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b96 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b96 %0, %2 offset:0\nds_read_b96 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b96 %0, %4 offset:0\nds_read_b96 %1, %4 offset:64\nds_read_b96 %2, %4 offset:128\nds_read_b96 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b96 %0, %8 offset:0\nds_read_b96 %1, %8 offset:64\nds_read_b96 %2, %8 offset:128\nds_read_b96 %3, %8 offset:192\nds_read_b96 %4, %8 offset:256\nds_read_b96 %5, %8 offset:320\nds_read_b96 %6, %8 offset:384\nds_read_b96 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_b96 %0, %16 offset:0\nds_read_b96 %1, %16 offset:64\nds_read_b96 %2, %16 offset:128\nds_read_b96 %3, %16 offset:192\nds_read_b96 %4, %16 offset:256\nds_read_b96 %5, %16 offset:320\nds_read_b96 %6, %16 offset:384\nds_read_b96 %7, %16 offset:448\nds_read_b96 %8, %16 offset:512\nds_read_b96 %9, %16 offset:576\nds_read_b96 %10, %16 offset:640\nds_read_b96 %11, %16 offset:704\nds_read_b96 %12, %16 offset:768\nds_read_b96 %13, %16 offset:832\nds_read_b96 %14, %16 offset:896\nds_read_b96 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 8
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u16 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u16 %0, %2 offset:0\nds_read_u16 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u16 %0, %4 offset:0\nds_read_u16 %1, %4 offset:64\nds_read_u16 %2, %4 offset:128\nds_read_u16 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u16 %0, %8 offset:0\nds_read_u16 %1, %8 offset:64\nds_read_u16 %2, %8 offset:128\nds_read_u16 %3, %8 offset:192\nds_read_u16 %4, %8 offset:256\nds_read_u16 %5, %8 offset:320\nds_read_u16 %6, %8 offset:384\nds_read_u16 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u16 %0, %16 offset:0\nds_read_u16 %1, %16 offset:64\nds_read_u16 %2, %16 offset:128\nds_read_u16 %3, %16 offset:192\nds_read_u16 %4, %16 offset:256\nds_read_u16 %5, %16 offset:320\nds_read_u16 %6, %16 offset:384\nds_read_u16 %7, %16 offset:448\nds_read_u16 %8, %16 offset:512\nds_read_u16 %9, %16 offset:576\nds_read_u16 %10, %16 offset:640\nds_read_u16 %11, %16 offset:704\nds_read_u16 %12, %16 offset:768\nds_read_u16 %13, %16 offset:832\nds_read_u16 %14, %16 offset:896\nds_read_u16 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 9
 if constexpr(N==1) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u8 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]) : "v"(address) : "memory");
 }
 if constexpr(N==2) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u8 %0, %2 offset:0\nds_read_u8 %1, %2 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]) : "v"(address) : "memory");
 }
 if constexpr(N==4) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u8 %0, %4 offset:0\nds_read_u8 %1, %4 offset:64\nds_read_u8 %2, %4 offset:128\nds_read_u8 %3, %4 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]) : "v"(address) : "memory");
 }
 if constexpr(N==8) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u8 %0, %8 offset:0\nds_read_u8 %1, %8 offset:64\nds_read_u8 %2, %8 offset:128\nds_read_u8 %3, %8 offset:192\nds_read_u8 %4, %8 offset:256\nds_read_u8 %5, %8 offset:320\nds_read_u8 %6, %8 offset:384\nds_read_u8 %7, %8 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]) : "v"(address) : "memory");
 }
 if constexpr(N==16) {
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_read_u8 %0, %16 offset:0\nds_read_u8 %1, %16 offset:64\nds_read_u8 %2, %16 offset:128\nds_read_u8 %3, %16 offset:192\nds_read_u8 %4, %16 offset:256\nds_read_u8 %5, %16 offset:320\nds_read_u8 %6, %16 offset:384\nds_read_u8 %7, %16 offset:448\nds_read_u8 %8, %16 offset:512\nds_read_u8 %9, %16 offset:576\nds_read_u8 %10, %16 offset:640\nds_read_u8 %11, %16 offset:704\nds_read_u8 %12, %16 offset:768\nds_read_u8 %13, %16 offset:832\nds_read_u8 %14, %16 offset:896\nds_read_u8 %15, %16 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" : "=&v"(values[0]),"=&v"(values[1]),"=&v"(values[2]),"=&v"(values[3]),"=&v"(values[4]),"=&v"(values[5]),"=&v"(values[6]),"=&v"(values[7]),"=&v"(values[8]),"=&v"(values[9]),"=&v"(values[10]),"=&v"(values[11]),"=&v"(values[12]),"=&v"(values[13]),"=&v"(values[14]),"=&v"(values[15]) : "v"(address) : "memory");
 }
#endif
#if OP_ID == 10
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b32 %0, %1, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2_b32 %0, %1, %1 offset0:16 offset1:17\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2_b32 %0, %1, %1 offset0:16 offset1:17\nds_write2_b32 %0, %1, %1 offset0:32 offset1:33\nds_write2_b32 %0, %1, %1 offset0:48 offset1:49\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2_b32 %0, %1, %1 offset0:16 offset1:17\nds_write2_b32 %0, %1, %1 offset0:32 offset1:33\nds_write2_b32 %0, %1, %1 offset0:48 offset1:49\nds_write2_b32 %0, %1, %1 offset0:64 offset1:65\nds_write2_b32 %0, %1, %1 offset0:80 offset1:81\nds_write2_b32 %0, %1, %1 offset0:96 offset1:97\nds_write2_b32 %0, %1, %1 offset0:112 offset1:113\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2_b32 %0, %1, %1 offset0:16 offset1:17\nds_write2_b32 %0, %1, %1 offset0:32 offset1:33\nds_write2_b32 %0, %1, %1 offset0:48 offset1:49\nds_write2_b32 %0, %1, %1 offset0:64 offset1:65\nds_write2_b32 %0, %1, %1 offset0:80 offset1:81\nds_write2_b32 %0, %1, %1 offset0:96 offset1:97\nds_write2_b32 %0, %1, %1 offset0:112 offset1:113\nds_write2_b32 %0, %1, %1 offset0:128 offset1:129\nds_write2_b32 %0, %1, %1 offset0:144 offset1:145\nds_write2_b32 %0, %1, %1 offset0:160 offset1:161\nds_write2_b32 %0, %1, %1 offset0:176 offset1:177\nds_write2_b32 %0, %1, %1 offset0:192 offset1:193\nds_write2_b32 %0, %1, %1 offset0:208 offset1:209\nds_write2_b32 %0, %1, %1 offset0:224 offset1:225\nds_write2_b32 %0, %1, %1 offset0:240 offset1:241\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 11
 if constexpr(N==1) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b64 %0, %1, %1 offset0:0 offset1:16\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b64 %0, %1, %1 offset0:0 offset1:16\nds_write2_b64 %0, %1, %1 offset0:8 offset1:24\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b64 %0, %1, %1 offset0:0 offset1:16\nds_write2_b64 %0, %1, %1 offset0:8 offset1:24\nds_write2_b64 %0, %1, %1 offset0:16 offset1:32\nds_write2_b64 %0, %1, %1 offset0:24 offset1:40\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b64 %0, %1, %1 offset0:0 offset1:16\nds_write2_b64 %0, %1, %1 offset0:8 offset1:24\nds_write2_b64 %0, %1, %1 offset0:16 offset1:32\nds_write2_b64 %0, %1, %1 offset0:24 offset1:40\nds_write2_b64 %0, %1, %1 offset0:32 offset1:48\nds_write2_b64 %0, %1, %1 offset0:40 offset1:56\nds_write2_b64 %0, %1, %1 offset0:48 offset1:64\nds_write2_b64 %0, %1, %1 offset0:56 offset1:72\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2_b64 %0, %1, %1 offset0:0 offset1:16\nds_write2_b64 %0, %1, %1 offset0:8 offset1:24\nds_write2_b64 %0, %1, %1 offset0:16 offset1:32\nds_write2_b64 %0, %1, %1 offset0:24 offset1:40\nds_write2_b64 %0, %1, %1 offset0:32 offset1:48\nds_write2_b64 %0, %1, %1 offset0:40 offset1:56\nds_write2_b64 %0, %1, %1 offset0:48 offset1:64\nds_write2_b64 %0, %1, %1 offset0:56 offset1:72\nds_write2_b64 %0, %1, %1 offset0:64 offset1:80\nds_write2_b64 %0, %1, %1 offset0:72 offset1:88\nds_write2_b64 %0, %1, %1 offset0:80 offset1:96\nds_write2_b64 %0, %1, %1 offset0:88 offset1:104\nds_write2_b64 %0, %1, %1 offset0:96 offset1:112\nds_write2_b64 %0, %1, %1 offset0:104 offset1:120\nds_write2_b64 %0, %1, %1 offset0:112 offset1:128\nds_write2_b64 %0, %1, %1 offset0:120 offset1:136\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 12
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b32 %0, %1, %1 offset0:0 offset1:1\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2st64_b32 %0, %1, %1 offset0:2 offset1:3\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2st64_b32 %0, %1, %1 offset0:2 offset1:3\nds_write2st64_b32 %0, %1, %1 offset0:4 offset1:5\nds_write2st64_b32 %0, %1, %1 offset0:6 offset1:7\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2st64_b32 %0, %1, %1 offset0:2 offset1:3\nds_write2st64_b32 %0, %1, %1 offset0:4 offset1:5\nds_write2st64_b32 %0, %1, %1 offset0:6 offset1:7\nds_write2st64_b32 %0, %1, %1 offset0:8 offset1:9\nds_write2st64_b32 %0, %1, %1 offset0:10 offset1:11\nds_write2st64_b32 %0, %1, %1 offset0:12 offset1:13\nds_write2st64_b32 %0, %1, %1 offset0:14 offset1:15\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b32 %0, %1, %1 offset0:0 offset1:1\nds_write2st64_b32 %0, %1, %1 offset0:2 offset1:3\nds_write2st64_b32 %0, %1, %1 offset0:4 offset1:5\nds_write2st64_b32 %0, %1, %1 offset0:6 offset1:7\nds_write2st64_b32 %0, %1, %1 offset0:8 offset1:9\nds_write2st64_b32 %0, %1, %1 offset0:10 offset1:11\nds_write2st64_b32 %0, %1, %1 offset0:12 offset1:13\nds_write2st64_b32 %0, %1, %1 offset0:14 offset1:15\nds_write2st64_b32 %0, %1, %1 offset0:16 offset1:17\nds_write2st64_b32 %0, %1, %1 offset0:18 offset1:19\nds_write2st64_b32 %0, %1, %1 offset0:20 offset1:21\nds_write2st64_b32 %0, %1, %1 offset0:22 offset1:23\nds_write2st64_b32 %0, %1, %1 offset0:24 offset1:25\nds_write2st64_b32 %0, %1, %1 offset0:26 offset1:27\nds_write2st64_b32 %0, %1, %1 offset0:28 offset1:29\nds_write2st64_b32 %0, %1, %1 offset0:30 offset1:31\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 13
 if constexpr(N==1) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b64 %0, %1, %1 offset0:0 offset1:8\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b64 %0, %1, %1 offset0:0 offset1:8\nds_write2st64_b64 %0, %1, %1 offset0:1 offset1:9\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b64 %0, %1, %1 offset0:0 offset1:8\nds_write2st64_b64 %0, %1, %1 offset0:1 offset1:9\nds_write2st64_b64 %0, %1, %1 offset0:2 offset1:10\nds_write2st64_b64 %0, %1, %1 offset0:3 offset1:11\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b64 %0, %1, %1 offset0:0 offset1:8\nds_write2st64_b64 %0, %1, %1 offset0:1 offset1:9\nds_write2st64_b64 %0, %1, %1 offset0:2 offset1:10\nds_write2st64_b64 %0, %1, %1 offset0:3 offset1:11\nds_write2st64_b64 %0, %1, %1 offset0:4 offset1:12\nds_write2st64_b64 %0, %1, %1 offset0:5 offset1:13\nds_write2st64_b64 %0, %1, %1 offset0:6 offset1:14\nds_write2st64_b64 %0, %1, %1 offset0:7 offset1:15\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 u32x2 value={WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write2st64_b64 %0, %1, %1 offset0:0 offset1:8\nds_write2st64_b64 %0, %1, %1 offset0:1 offset1:9\nds_write2st64_b64 %0, %1, %1 offset0:2 offset1:10\nds_write2st64_b64 %0, %1, %1 offset0:3 offset1:11\nds_write2st64_b64 %0, %1, %1 offset0:4 offset1:12\nds_write2st64_b64 %0, %1, %1 offset0:5 offset1:13\nds_write2st64_b64 %0, %1, %1 offset0:6 offset1:14\nds_write2st64_b64 %0, %1, %1 offset0:7 offset1:15\nds_write2st64_b64 %0, %1, %1 offset0:8 offset1:16\nds_write2st64_b64 %0, %1, %1 offset0:9 offset1:17\nds_write2st64_b64 %0, %1, %1 offset0:10 offset1:18\nds_write2st64_b64 %0, %1, %1 offset0:11 offset1:19\nds_write2st64_b64 %0, %1, %1 offset0:12 offset1:20\nds_write2st64_b64 %0, %1, %1 offset0:13 offset1:21\nds_write2st64_b64 %0, %1, %1 offset0:14 offset1:22\nds_write2st64_b64 %0, %1, %1 offset0:15 offset1:23\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 14
 if constexpr(N==1) {
 Value value=Value{WRITE,WRITE,WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b128 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 Value value=Value{WRITE,WRITE,WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b128 %0, %1 offset:0\nds_write_b128 %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 Value value=Value{WRITE,WRITE,WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b128 %0, %1 offset:0\nds_write_b128 %0, %1 offset:64\nds_write_b128 %0, %1 offset:128\nds_write_b128 %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 Value value=Value{WRITE,WRITE,WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b128 %0, %1 offset:0\nds_write_b128 %0, %1 offset:64\nds_write_b128 %0, %1 offset:128\nds_write_b128 %0, %1 offset:192\nds_write_b128 %0, %1 offset:256\nds_write_b128 %0, %1 offset:320\nds_write_b128 %0, %1 offset:384\nds_write_b128 %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 Value value=Value{WRITE,WRITE,WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b128 %0, %1 offset:0\nds_write_b128 %0, %1 offset:64\nds_write_b128 %0, %1 offset:128\nds_write_b128 %0, %1 offset:192\nds_write_b128 %0, %1 offset:256\nds_write_b128 %0, %1 offset:320\nds_write_b128 %0, %1 offset:384\nds_write_b128 %0, %1 offset:448\nds_write_b128 %0, %1 offset:512\nds_write_b128 %0, %1 offset:576\nds_write_b128 %0, %1 offset:640\nds_write_b128 %0, %1 offset:704\nds_write_b128 %0, %1 offset:768\nds_write_b128 %0, %1 offset:832\nds_write_b128 %0, %1 offset:896\nds_write_b128 %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 15
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16 %0, %1 offset:0\nds_write_b16 %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16 %0, %1 offset:0\nds_write_b16 %0, %1 offset:64\nds_write_b16 %0, %1 offset:128\nds_write_b16 %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16 %0, %1 offset:0\nds_write_b16 %0, %1 offset:64\nds_write_b16 %0, %1 offset:128\nds_write_b16 %0, %1 offset:192\nds_write_b16 %0, %1 offset:256\nds_write_b16 %0, %1 offset:320\nds_write_b16 %0, %1 offset:384\nds_write_b16 %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16 %0, %1 offset:0\nds_write_b16 %0, %1 offset:64\nds_write_b16 %0, %1 offset:128\nds_write_b16 %0, %1 offset:192\nds_write_b16 %0, %1 offset:256\nds_write_b16 %0, %1 offset:320\nds_write_b16 %0, %1 offset:384\nds_write_b16 %0, %1 offset:448\nds_write_b16 %0, %1 offset:512\nds_write_b16 %0, %1 offset:576\nds_write_b16 %0, %1 offset:640\nds_write_b16 %0, %1 offset:704\nds_write_b16 %0, %1 offset:768\nds_write_b16 %0, %1 offset:832\nds_write_b16 %0, %1 offset:896\nds_write_b16 %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 16
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16_d16_hi %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16_d16_hi %0, %1 offset:0\nds_write_b16_d16_hi %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16_d16_hi %0, %1 offset:0\nds_write_b16_d16_hi %0, %1 offset:64\nds_write_b16_d16_hi %0, %1 offset:128\nds_write_b16_d16_hi %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16_d16_hi %0, %1 offset:0\nds_write_b16_d16_hi %0, %1 offset:64\nds_write_b16_d16_hi %0, %1 offset:128\nds_write_b16_d16_hi %0, %1 offset:192\nds_write_b16_d16_hi %0, %1 offset:256\nds_write_b16_d16_hi %0, %1 offset:320\nds_write_b16_d16_hi %0, %1 offset:384\nds_write_b16_d16_hi %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b16_d16_hi %0, %1 offset:0\nds_write_b16_d16_hi %0, %1 offset:64\nds_write_b16_d16_hi %0, %1 offset:128\nds_write_b16_d16_hi %0, %1 offset:192\nds_write_b16_d16_hi %0, %1 offset:256\nds_write_b16_d16_hi %0, %1 offset:320\nds_write_b16_d16_hi %0, %1 offset:384\nds_write_b16_d16_hi %0, %1 offset:448\nds_write_b16_d16_hi %0, %1 offset:512\nds_write_b16_d16_hi %0, %1 offset:576\nds_write_b16_d16_hi %0, %1 offset:640\nds_write_b16_d16_hi %0, %1 offset:704\nds_write_b16_d16_hi %0, %1 offset:768\nds_write_b16_d16_hi %0, %1 offset:832\nds_write_b16_d16_hi %0, %1 offset:896\nds_write_b16_d16_hi %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 17
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b32 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b32 %0, %1 offset:0\nds_write_b32 %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b32 %0, %1 offset:0\nds_write_b32 %0, %1 offset:64\nds_write_b32 %0, %1 offset:128\nds_write_b32 %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b32 %0, %1 offset:0\nds_write_b32 %0, %1 offset:64\nds_write_b32 %0, %1 offset:128\nds_write_b32 %0, %1 offset:192\nds_write_b32 %0, %1 offset:256\nds_write_b32 %0, %1 offset:320\nds_write_b32 %0, %1 offset:384\nds_write_b32 %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b32 %0, %1 offset:0\nds_write_b32 %0, %1 offset:64\nds_write_b32 %0, %1 offset:128\nds_write_b32 %0, %1 offset:192\nds_write_b32 %0, %1 offset:256\nds_write_b32 %0, %1 offset:320\nds_write_b32 %0, %1 offset:384\nds_write_b32 %0, %1 offset:448\nds_write_b32 %0, %1 offset:512\nds_write_b32 %0, %1 offset:576\nds_write_b32 %0, %1 offset:640\nds_write_b32 %0, %1 offset:704\nds_write_b32 %0, %1 offset:768\nds_write_b32 %0, %1 offset:832\nds_write_b32 %0, %1 offset:896\nds_write_b32 %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 18
 if constexpr(N==1) {
 Value value=Value{WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b64 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 Value value=Value{WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b64 %0, %1 offset:0\nds_write_b64 %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 Value value=Value{WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b64 %0, %1 offset:0\nds_write_b64 %0, %1 offset:64\nds_write_b64 %0, %1 offset:128\nds_write_b64 %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 Value value=Value{WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b64 %0, %1 offset:0\nds_write_b64 %0, %1 offset:64\nds_write_b64 %0, %1 offset:128\nds_write_b64 %0, %1 offset:192\nds_write_b64 %0, %1 offset:256\nds_write_b64 %0, %1 offset:320\nds_write_b64 %0, %1 offset:384\nds_write_b64 %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 Value value=Value{WRITE,WRITE};
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b64 %0, %1 offset:0\nds_write_b64 %0, %1 offset:64\nds_write_b64 %0, %1 offset:128\nds_write_b64 %0, %1 offset:192\nds_write_b64 %0, %1 offset:256\nds_write_b64 %0, %1 offset:320\nds_write_b64 %0, %1 offset:384\nds_write_b64 %0, %1 offset:448\nds_write_b64 %0, %1 offset:512\nds_write_b64 %0, %1 offset:576\nds_write_b64 %0, %1 offset:640\nds_write_b64 %0, %1 offset:704\nds_write_b64 %0, %1 offset:768\nds_write_b64 %0, %1 offset:832\nds_write_b64 %0, %1 offset:896\nds_write_b64 %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
#if OP_ID == 19
 if constexpr(N==1) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b8 %0, %1 offset:0\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==2) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b8 %0, %1 offset:0\nds_write_b8 %0, %1 offset:64\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==4) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b8 %0, %1 offset:0\nds_write_b8 %0, %1 offset:64\nds_write_b8 %0, %1 offset:128\nds_write_b8 %0, %1 offset:192\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==8) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b8 %0, %1 offset:0\nds_write_b8 %0, %1 offset:64\nds_write_b8 %0, %1 offset:128\nds_write_b8 %0, %1 offset:192\nds_write_b8 %0, %1 offset:256\nds_write_b8 %0, %1 offset:320\nds_write_b8 %0, %1 offset:384\nds_write_b8 %0, %1 offset:448\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
 if constexpr(N==16) {
 uint32_t value=WRITE;
 asm volatile("; CMOP_NATIVE_DS_BURST_BEGIN\nds_write_b8 %0, %1 offset:0\nds_write_b8 %0, %1 offset:64\nds_write_b8 %0, %1 offset:128\nds_write_b8 %0, %1 offset:192\nds_write_b8 %0, %1 offset:256\nds_write_b8 %0, %1 offset:320\nds_write_b8 %0, %1 offset:384\nds_write_b8 %0, %1 offset:448\nds_write_b8 %0, %1 offset:512\nds_write_b8 %0, %1 offset:576\nds_write_b8 %0, %1 offset:640\nds_write_b8 %0, %1 offset:704\nds_write_b8 %0, %1 offset:768\nds_write_b8 %0, %1 offset:832\nds_write_b8 %0, %1 offset:896\nds_write_b8 %0, %1 offset:960\n; CMOP_NATIVE_DS_BURST_END\n" :: "v"(address),"v"(value) : "memory");
 }
#endif
 }
}
__device__ __forceinline__ Value raw_read(uint32_t address) {
#if OP_ID == 0
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read2_b32 %0, %1 offset0:0 offset1:1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 1
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read2_b64 %0, %1 offset0:0 offset1:1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 2
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read2st64_b32 %0, %1 offset0:0 offset1:1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 3
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read2st64_b64 %0, %1 offset0:0 offset1:1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 4
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_b128 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 5
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_b32 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 6
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_b64 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 7
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_b96 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 8
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_u16 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 9
 Value result;asm volatile("; CMOP_NATIVE_DS_RAW_READ_BEGIN\nds_read_u8 %0, %1\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_DS_RAW_READ_END\n" : "=&v"(result) : "v"(address) : "memory");return result;
#endif
#if OP_ID == 10
 return initial_value();
#endif
#if OP_ID == 11
 return initial_value();
#endif
#if OP_ID == 12
 return initial_value();
#endif
#if OP_ID == 13
 return initial_value();
#endif
#if OP_ID == 14
 return initial_value();
#endif
#if OP_ID == 15
 return initial_value();
#endif
#if OP_ID == 16
 return initial_value();
#endif
#if OP_ID == 17
 return initial_value();
#endif
#if OP_ID == 18
 return initial_value();
#endif
#if OP_ID == 19
 return initial_value();
#endif
}
template<bool TEST,int N> __global__ __launch_bounds__(MAX_THREADS) void probe(uint64_t* ticks,uint32_t* checks) {
 __shared__ volatile uint32_t data[16384];
 for(unsigned i=threadIdx.x;i<16384;i+=blockDim.x)data[i]=INIT;
 __syncthreads();
 unsigned lane=threadIdx.x&63,wave=threadIdx.x>>6;
 uint32_t address=lane_address(lane,wave);
 asm volatile("" : "+v"(address) :: "memory");
 asm volatile("s_waitcnt lgkmcnt(0)" ::: "memory");
 uint64_t t0=clock64();
 Value values[N];burst<TEST,N>(address,values);
 uint64_t ti=clock64();
 asm volatile("s_waitcnt lgkmcnt(0)" ::: "memory");
 uint64_t td=clock64();
 __syncthreads();
 bool good=true;
 if constexpr(IS_WRITE) {
  for(int j=0;j<N;++j) {
   unsigned word=(address+j*ROW_BYTES)/4;
#if OP_ID == 10
 if(data[word+0]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+0]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 11
 if(data[word+0]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+0]!=(TEST?WRITE:INIT))good=false;
 if(data[word+1]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+1]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 12
 if(data[word+0]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+0]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 13
 if(data[word+0]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+0]!=(TEST?WRITE:INIT))good=false;
 if(data[word+1]!=(TEST?WRITE:INIT)||data[word+SEPARATION/4+1]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 14
 for(int k=0;k<WORDS;++k)if(data[word+k]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 15
 if((data[word]&65535u)!=(TEST?(WRITE&65535u):(INIT&65535u)))good=false;
#endif
#if OP_ID == 16
 if((data[word]&65535u)!=(TEST?((WRITE>>16)&65535u):(INIT&65535u)))good=false;
#endif
#if OP_ID == 17
 for(int k=0;k<WORDS;++k)if(data[word+k]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 18
 for(int k=0;k<WORDS;++k)if(data[word+k]!=(TEST?WRITE:INIT))good=false;
#endif
#if OP_ID == 19
 if((data[word]&255u)!=(TEST?(WRITE&255u):(INIT&255u)))good=false;
#endif

  }
 } else {
  uint32_t sum=0;
#pragma unroll
 for(int j=0;j<N;++j)sum+=sum_value(values[j]);
  if(sum!=uint32_t(uint64_t(N)*WORDS*EXPECTED))good=false;
 }
 checks[threadIdx.x]=good?1:0;
 if((threadIdx.x&63)==0){ticks[2*(threadIdx.x/64)]=ti-t0;ticks[2*(threadIdx.x/64)+1]=td-t0;}
}
int launch(int n,bool test,int threads,uint64_t* ticks,uint32_t* checks) {
 if(hipMemset(checks,0,1024*sizeof(uint32_t))!=hipSuccess||hipMemset(ticks,255,32*sizeof(uint64_t))!=hipSuccess)return 1;
#define LAUNCH(K) case K: if(test)hipLaunchKernelGGL((probe<true,K>),dim3(1),dim3(threads),0,0,ticks,checks);else hipLaunchKernelGGL((probe<false,K>),dim3(1),dim3(threads),0,0,ticks,checks);break;
 switch(n){LAUNCH(1) LAUNCH(2) LAUNCH(4) LAUNCH(8) LAUNCH(16) default:return 1;}
 if(hipGetLastError()!=hipSuccess || hipDeviceSynchronize()!=hipSuccess)return 1;
 return 0;
}

#if IS_READ
template<bool TEST> __global__ __launch_bounds__(64) void raw_probe(uint64_t* ticks,uint32_t* checks) {
 __shared__ volatile uint32_t data[16384];
 for(unsigned j=threadIdx.x;j<16384;j+=blockDim.x)data[j]=INIT;
 __syncthreads();uint32_t original=threadIdx.x&63;uint32_t address=lane_address(original);
 data[address/4]=original;__syncthreads();asm volatile("s_waitcnt lgkmcnt(0)" ::: "memory");
 uint32_t index=original;uint64_t t0=clock64();
#pragma clang loop unroll(disable)
 for(int k=0;k<256;++k){
  if constexpr(TEST)index=first_value(raw_read(address));
  else {
   uint32_t temp,next;
   asm volatile("; CMOP_NATIVE_CTRL_XOR_BEGIN\n"
    "v_xor_b32 %0,%2,%3\nv_xor_b32 %1,%0,%3\ns_waitcnt lgkmcnt(0)\n; CMOP_NATIVE_CTRL_XOR_END\n"
    : "=&v"(temp),"=&v"(next) : "v"(index),"v"(address));index=next;
  }
  address=lane_address(index);
 }
 asm volatile("s_waitcnt lgkmcnt(0)" ::: "memory");uint64_t t1=clock64();
 checks[threadIdx.x]=(index==original && address==lane_address(original))?1:0;
 if(threadIdx.x==0)ticks[0]=t1-t0;
}
int launch_raw(bool test,uint64_t* ticks,uint32_t* checks){
 if(hipMemset(checks,0,1024*sizeof(uint32_t))!=hipSuccess||hipMemset(ticks,255,32*sizeof(uint64_t))!=hipSuccess)return 1;
 if constexpr(IS_WRITE)return 1;
 else {
  if(test)hipLaunchKernelGGL((raw_probe<true>),dim3(1),dim3(64),0,0,ticks,checks);
  else hipLaunchKernelGGL((raw_probe<false>),dim3(1),dim3(64),0,0,ticks,checks);
  return hipGetLastError()!=hipSuccess || hipDeviceSynchronize()!=hipSuccess;
 }
}
#else
int launch_raw(bool,uint64_t*,uint32_t*){return 1;}
#endif
int main() {
 hipDeviceProp_t prop{};if(hipGetDeviceProperties(&prop,0)!=hipSuccess)return 2;
 if (prop.pciBusID!=0x09 || prop.pciDeviceID!=0 || std::strncmp(prop.gcnArchName,"gfx936",6)!=0) return 4;
 fprintf(stderr,"device=%s arch=%s clockRate_khz=%d source_protocol=independent_b64_dual_same_bank\n",prop.name,prop.gcnArchName,prop.clockRate);
 uint64_t* ticks=nullptr;uint32_t* checks=nullptr;
 if(hipMalloc(&ticks,32*sizeof(uint64_t))!=hipSuccess||hipMalloc(&checks,1024*sizeof(uint32_t))!=hipSuccess)return 2;
 std::vector<uint64_t> ht(32);std::vector<uint32_t> hc(1024);int failed=0;
 printf("opcode,degree,N,waves,repeat,mode,wave,issue_cycles,completion_cycles,correct\n");
 for(int n:{1,4,8})for(int waves:{1,2,4}) {
  int threads=waves*64;
  if(threads>MAX_THREADS){fprintf(stderr,"ineligible_register_launch_domain N=%d waves=%d max_threads=%d\n",n,waves,MAX_THREADS);continue;}
  if((n-1)*ROW_BYTES+(waves-1)*8192+1024+TAIL>65536){fprintf(stderr,"ineligible_capacity N=%d waves=%d\n",n,waves);continue;}
  bool fixture_failed=false;
  for(int warm=0;warm<2;++warm)for(bool test:{false,true})if(launch(n,test,threads,ticks,checks))fixture_failed=true;
  for(int rep=0;rep<12;++rep)for(int mode=0;mode<2;++mode){
   bool test=((rep%2)?mode==0:mode==1); // Alternating control/test order.
   if(launch(n,test,threads,ticks,checks)){fixture_failed=true;continue;}
   if(hipMemcpy(ht.data(),ticks,2*waves*sizeof(uint64_t),hipMemcpyDeviceToHost)!=hipSuccess||hipMemcpy(hc.data(),checks,threads*sizeof(uint32_t),hipMemcpyDeviceToHost)!=hipSuccess){fixture_failed=true;continue;}
   bool good=true;for(int i=0;i<threads;++i)good&=hc[i]==1;
   fixture_failed|=!good;
   for(int wave=0;wave<waves;++wave)printf("%s,%d,%d,%d,%d,%s,%d,%llu,%llu,%d\n",OP_NAME,DEGREE,n,waves,rep,test?"test":"control",wave,(unsigned long long)ht[2*wave],(unsigned long long)ht[2*wave+1],good?1:0);
  }
  failed+=fixture_failed;
 }
 if constexpr(!IS_WRITE){
  FILE* raw=std::fopen(std::getenv("RAW_OUTPUT"),"w");if(!raw)return 3;
  std::fprintf(raw,"opcode,degree,iterations,repeat,mode,cycles,correct\n");
  for(int w=0;w<8;++w)for(bool test:{false,true})if(launch_raw(test,ticks,checks))++failed;
  for(int rep=0;rep<48;++rep)for(int mode=0;mode<2;++mode){
   bool test=((rep%2)?mode==0:mode==1);bool good=true;
   if(launch_raw(test,ticks,checks)){++failed;continue;}
   if(hipMemcpy(ht.data(),ticks,sizeof(uint64_t),hipMemcpyDeviceToHost)!=hipSuccess||hipMemcpy(hc.data(),checks,64*sizeof(uint32_t),hipMemcpyDeviceToHost)!=hipSuccess){++failed;continue;}
   for(int k=0;k<64;++k)good&=hc[k]==1;failed+=!good;
   std::fprintf(raw,"%s,%d,256,%d,%s,%llu,%d\n",OP_NAME,DEGREE,rep,test?"test":"control",(unsigned long long)ht[0],good?1:0);
  }
  std::fclose(raw);
 }
 hipFree(ticks);hipFree(checks);return failed?1:0;
}
