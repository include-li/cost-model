# BW1000 TTGIR LDS 六池：地址、wave 并发与寄存器压力

2026-11-22（北京时间）。本轮快照采用 `graph-replay-cost.v14`，实现提交 `3488184`。固定同一 1,019 候选、同一冻结计时与 3% 标准，正式只执行 `ttgir-only`。**3/6 达标，其中 1 项严格最快；6/6 是验收标准，尚未通过。** v8 对照为 2/6。未改候选池、稳定决胜规则或阈值。

| 算子 | 候选 | 冻结最快 / v14 选中（µs） | v8 → v14 超最优 |
|---|---:|---:|---:|
| `chunk_gdn2` | 352 | 758.780 / 1196.743 | +8.46% → **+57.72%**（回退） |
| `flash_mla_sparse_fwd` | 180 | 38.200 / 38.200 | +70.48% → **+0.00%** |
| `fp8_fp4_paged_mqa_logits` | 107 | 55.408 / 56.056 | +1.17% → **+1.17%** |
| `fused_experts_impl` | 100 | 23.092 / 25.248 | +22.92% → +9.34% |
| `mean_pooling` | 216 | 73.504 / 118.619 | +61.38% → +61.38% |
| `router_gemm` | 64 | 74.076 / 74.864 | +1.06% → **+1.06%** |

## 生效的 TTGIR 机制

1. **保留轮换 LDS 槽的基址和对齐。** [HCU 共用的 MemDescIndex lowering](../../lib/Conversion/TritonGPUToLLVM/ViewOpToLLVM.cpp) 对整页、无 padding 的索引使用尾部实际 allocation shape 计算步长。未知槽号仍可推出共享分配身份和低位对齐。模型沿 region/CFG 转发、循环 carry 和 yield 合并来源、对齐及偏移步长；保留未知来源，混合来源不认作单一分配，不认作不同阶段必然不相交。诸如 `fused_experts_impl` 中原本被算成逐元素 `ds_read_u16` 的大部分访存回到 `ds_read_b64`。仅修复槽对齐的 v11 为 1/6：正确的 LDS 形态暴露了另一个全局访问宽度错误。
2. **使用独立多 wave LDS 实验，而非把单 wave 完成间隔直接加 W 次。** 原 [已验证的 LDS 探针](../data/prepared/reference/isa/calibration/lds-native-complete-885788/lds_native_complete_protocol.json) 同时覆盖 1/4/8/16 waves 中满足寄存器域的场景。对相同 opcode 和名义 bank degree 提取 slowest wave 的 control-subtracted N=8→16 服务斜率。`ds_read_b64`、无冲突场景的 1/4/8 wave 斜率约为 12/19.5/35.5 ticks（斜率乘每 wave 的请求数，**不是再乘 wave 数**）。连续 W 用斜率插值；混合/不完整 phase、超 bank 度数不拿并发折扣。仍保留单 wave enqueue、RAW 依赖和同一个 CU 共享端口。加并发服务的 v12 为 1/6，flash +39.86%、fused +9.34%，但 `chunk_gdn2` 的模型错排扩大；不能说每项都因多 wave 改善。
3. **取余结果保留 HCU 编译器明示的连续性。** [AxisInfo](../../include/triton/Analysis/AxisInfo.h) 的 `tt.contiguity` 表示组长，`tt.divisibility` 是组首的可整除性；[HCU VMEM 宽度](../../third_party/hcu/lib/TritonHCUGPUToLLVM/Utility.cpp) 同时受这类 offset 信息、pointer 对齐和布局约束。`router_gemm` 的 `%B` 偏移取余有 `dense<64>` 提示，旧抽象把每个 lane 的取余都变成独立且可能不对齐的未知值，结果连实测使用宽加载的布局也都按 `buffer_load_ushort` 计价。现把显式、合法的单连续轴余数抽象成“对齐的符号组首 + 组内偏移”；不跨组推地址，不读取数值。相同 v13 `router_gemm` 恢复到 +1.06%，总体 2/6。
4. **增加有条件的寄存器压力成本，而不是把 typed VGPR 超限判成不可运行。** DTK gfx936 汇编器确认 `v255` 可编码而 `v256` 不可编码（[汇编检查](../validation/cost-reconstruction-ttgir-lds-v14-20261122/gfx936-vgpr-assembler.txt)）；256 是普通 VGPR 命名空间，不是 CU 总物理寄存器数。只对无未展开控制的一块 TTGIR，跟踪已物化的打包加载/归约/MMAC 值及别名，用未来 use 排出超过容量的字；已保存且未改的 SSA 字不重复写。private store/reload 进入 SSA 依赖与 VMEM/整卡访存合成。scratch 没有确证缓存驻留时沿用独立 buffer 服务的 backing 情景，**不是**预测到了后端真实 spill 位置和命中率。v13 选中的 4-wave flash 在该情景需要每 lane 额外 store/reload 各 8 字，整卡 HBM 估计 24,911→26,266 ticks；8-wave 布局无该估计开销，v14 因而选中实测最快项。实际后端仍可能有 spill，不能把场景中的零当成无 spill 证明。

## 少量 GPU0 辅助测量

只重复一个独立 `ds_read_b64` 无冲突探针，对比 wave 基址相隔 128 B 和相隔 8 KiB（后者各 wave 片段不重叠），现有 GPU 锁及两次空闲检查均通过。2/4/8 waves 的斜率分别为 12/20/36 与 13/21/37 ticks，说明在这一条件下多 wave 重叠并不依赖波之间读同一字。1-wave 的控制相减曲线异常（斜率 2.5/1.5），不并入校准；v14 继续使用归档的完整原语套件。1440 条正确性、条件和身份已复核。[原语探针协议](../validation/cost-reconstruction-lds-wave-stride-20261122/protocol.json) · [汇总与哈希](../validation/cost-reconstruction-lds-wave-stride-20261122/summary.json)。未重新运行用户算子或增加它们的 GPU 计时。

## 剩余失选与边界

- `chunk_gdn2`：v14 的代表与实测最快候选第一段相同，第二段选了 8-wave 而非 2-wave；模型估计该段约 894k vs 988k ticks，实测全图却慢 57.72%。同 wave 成批独立探针不能证明循环中的 LGKM 等待、LDS publication、矩阵/访存重叠可以按同样速率实现；这是回退，不把一个静态 bank 计数当因果。
- `fused_experts_impl`：最早近优候选在第 4，模型成本仅比所选高约 0.46%，实际所选仍超最优 9.34%。需要更精确地分开流水发射与 LDS→MMAC 的消费依赖，不能靠更换 ID 决胜规则计作修复。
- `mean_pooling`：85 项 HBM 主导精确同分，包含实测最快但稳定代表未选中。旧独立 v10 整卡事件试验 +12.36% 仍不达标，不合并各模型的最好结果。

## 同版本验证

智源私有容器，CPU 评分和机制/集成/编译器接口检查；**996 项通过，1,019 条 TTGIR 全评分、0 条 ISA 评分**；评分日志无打开候选 AMDGCN/LLIR/HSACO。复核了 837 个部署文件、61 个证据文件和 40,760 个冻结样本（40/候选）。代码哈希 `e3ece40cb5cb0e9983aedc2d213f4dc013d64401f74c5dcddc539eb9e7109df5`。只验证这六池，最近完整 55 池仍为 v3，不做新版全域推断。[v14 汇总](../validation/cost-reconstruction-ttgir-lds-v14-20261122/evaluation/summary.json) · [逐池](../validation/cost-reconstruction-ttgir-lds-v14-20261122/evaluation/operators.csv) · [回收收据](../validation/cost-reconstruction-ttgir-lds-v14-20261122/evidence-receipt.json) · [v8 基线](bw1000-ttgir-lds-20261122.md)。
