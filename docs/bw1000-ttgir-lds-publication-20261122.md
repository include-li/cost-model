# gfx936 TTGIR：LDS 发布前后的读完成与逐包归约

2026-11-22（北京时间）。同一份 `graph-replay-cost.v29`、同一组六个冻结池、**仅 TTGIR 实际返回的 layout** 在各池最快实测均值 **3% 内：4/6（66.7%），尚未达到 6/6**。六项平均超最快 4.73%（v23）→4.30%（v26）→2.94%（v29）；平均值不是验收标准。

| 算子 | 冻结最快均值（µs） | v29 所选均值（µs） | 超最快 | 3% |
|---|---:|---:|---:|:---:|
| `chunk_gdn2` | 758.780 | 799.335 | +5.34% | 否 |
| `flash_mla_sparse_fwd` | 38.200 | 38.200 | 0.00% | 是 |
| `fp8_fp4_paged_mqa_logits` | 55.408 | 56.056 | +1.17% | 是 |
| `fused_experts_impl` | 23.092 | 23.356 | +1.14% | 是 |
| `mean_pooling` | 73.504 | 80.043 | +8.90% | 否 |
| `router_gemm` | 74.076 | 74.864 | +1.06% | 是 |

智源私有容器 1,040 项检查通过；1,019 个候选全部可评分，1,019 次 TTGIR、0 次 ISA；回收校对 874 个部署文件和 61 个证据文件，同源冻结真值核验 40,760 个样本。未开候选 LLIR/ISA/HSACO 进行评分，未重跑用户算子。 [汇总与校验](../validation/cost-reconstruction-ttgir-lds-v29-20261122/evaluation/summary.json) · [逐项结果](../validation/cost-reconstruction-ttgir-lds-v29-20261122/evaluation/operators.csv) · [归档回执](../validation/cost-reconstruction-ttgir-lds-v29-20261122/evidence-receipt.json)。

## 为什么这样计

- 智源 gfx936 为 Wave64、80 CU、64 KiB LDS、8 MiB L2（[设备枚举](../../../../flagos/HARDWARE.md)）。LLVM [AMDGPUUsage 的 GFX7–GFX9 内存模型](https://llvm.org/docs/AMDGPUUsage.html#amdgpu-amdhsa-memory-model) 区分 CU 内的 vector L1、跨 CU 的 L2 以及 LDS/LGKM；它用于解释域和等待关系，不代替海光实测延迟。HCU 的 [MemoryOpToLLVM](../../third_party/hcu/lib/TritonHCUGPUToLLVM/MemoryOpToLLVM.cpp) 给 LDS 发布加 workgroup 同步，而 [WaitCntHCUUtility](../../third_party/hcu/lib/TritonHCUGPUToLLVM/WaitCntHCUUtility.cpp) 明确不能把 `s_barrier` 当 VMEM drain。默认 `buffer_load_dword` 的同机 L1/冷读时间来自原有 `buffer_global/load_latency.csv` 直接 dependent pointer chase。
- **只有发布依赖的读已完成。** 仅 sparse launch 的同 CU 场景、同一已证明 CFG 基本块内，同一 backing storage 的 dword 地址及读谓词覆盖才给 L1 返回时间。基本块接收前驱的最大可能流量前缀，不继承任何“已热”记录；未知副作用、写入、超出测得窗口、或新增压力 spill 都撤销见证。只改 VMEM RAW，保留独立 backing 端口预算，未给 `s_barrier` 新增 VMEM 同步。`fused_experts_impl` v29 所选第二段两处默认小读，在同一前序索引读经 LDS 发布后被证明可复用。第一处 RAW 455.58→104.00 ticks；证据前缀 1,024 B，完整依赖和 L2/HBM 占用预算不变。该算子从 v26 的 +9.34% 变为 +1.14%。
- **转换同一 wave 的 LDS 读结果可逐包消费。** 对一个完整 scratch tile、一个 wave、一个 repetition 的 BF16 布局转换，按 [ConvertLayoutOpToLLVM](../../lib/Conversion/TritonGPUToLLVM/ConvertLayoutOpToLLVM.cpp) 和 [LowerLdSt](../../lib/Conversion/TritonGPUToLLVM/Utility.cpp) 证明 vector/permutation 以及 bank burst。逐组结果可发射扩展及 [ReduceOpToLLVM](../../lib/Conversion/TritonGPUToLLVM/ReduceOpToLLVM.cpp) 同线程折叠；原 store→read phase 边、完整 bank 占用和 wave/CTA 同步保留。66 个 `mean_pooling` 域/候选记录进入 LDS→局部折叠路径，近优 W1 对照 134,807→133,789 ticks，但排序仍未达标。
- 继承 [v26](bw1000-ttgir-operand-frontiers-20261122.md) 的 DS 部分返回到独立 MMAC 累加器，以及独立 GPU0 的 [四包同缓存行对照](../validation/cost-reconstruction-vmem-line-burst-20261122/summary.json)（112 个正确样本）对 HBM 首次填充与重复请求分别计费；这不是精确缓存计数器。v23 中两个 440 样本的[写后读驻留对照](bw1000-ttgir-store-reload-20261122.md)仍限于 4 MiB 见证，不靠放宽窗口救分。当前全部保留原选择接口和数值语义，不按算子、候选 ID、冻结计时或实测赢家定价。

## 尚未解释的排序

- `chunk_gdn2`：最先近优第 4，比分首高 0.158%；第一段约 462 ticks、第二段约 1,596 ticks。第二段两者都是 W2、32 CTA、254 次主体迭代、同样的 BF16 MMAC 数；累加 LDS bank 工作相差约 64 ticks，剩余差不能仅靠总 LDS bytes 或涨带宽解释。CPU 局部试验放开固定 CU 块数可缩小分差，仍选不中，也压低了 `mean_pooling` 近优的相对排序，未接入。
- `mean_pooling`：最先近优第 19，较模型第一高 1.587%；三项近优 W1 布局在全局读和扩展/折叠之间有一次真实的 wave 内 LDS 布局转换。独立 CPU 对照让 scratch store 也逐包等 VMEM，只把一个近优 W1 对照压到约 133,294 ticks，仍比当前首选的 131,217 高约 2,077 ticks，未接入、不能算六池验证。冻结实例输入只保证 16 B 对齐，不当作 64 B。
