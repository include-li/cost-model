# BW1000 gfx936：TTGIR 循环入口发布与跨步读取供给

2026-11-22（北京时间）。`graph-replay-cost.v31` 完整通过此任务的验收：**同一份代码、六个原冻结池、不评分 ISA，实际返回的 6 个 layout 全部在各池最快实测均值的 3% 内**。其中 3 个严格最快，最差超最快 **1.17%**，平均超最快 **0.56%**。这不是对完整 55 池、其他硬件或绝对时延误差的结论。

| 算子 | 冻结最快均值 (µs) | v31 所选均值 (µs) | 比最快慢 |
|---|---:|---:|---:|
| `chunk_gdn2` | 758.780 | 758.780 | 0.00% |
| `flash_mla_sparse_fwd` | 38.200 | 38.200 | 0.00% |
| `fp8_fp4_paged_mqa_logits` | 55.408 | 56.056 | +1.17% |
| `fused_experts_impl` | 23.092 | 23.356 | +1.14% |
| `mean_pooling` | 73.504 | 73.504 | 0.00% |
| `router_gemm` | 74.076 | 74.864 | +1.06% |

[各池结果](../validation/cost-reconstruction-ttgir-lds-v31-20261122/evaluation/operators.csv) · [汇总](../validation/cost-reconstruction-ttgir-lds-v31-20261122/evaluation/summary.json) · [完成审计](../validation/cost-reconstruction-ttgir-lds-v31-20261122/evaluation/acceptance-audit.json) · [回收回执](../validation/cost-reconstruction-ttgir-lds-v31-20261122/evidence-receipt.json)。智源私有容器 1,046 项检查通过。890 个部署文件和 61 个证据文件按 SHA256 核对，无验证后源码差异；1,019 个候选全部完成 TTGIR 评分、0 次 ISA 评分，候选工件读取均为 TTGIR，核验同一冻结池索引、候选 ID 和 40,760 个已有 GPU 样本。没有重跑这六个算子或改测量口径。

## 物理依据与实现

- 以 [智源设备枚举](../../../../flagos/HARDWARE.md) 的 gfx936 / Wave64 / 80 CU / 64 KiB LDS 为目标。LLVM [GFX7–GFX9 内存模型](https://llvm.org/docs/AMDGPUUsage.html#amdgpu-amdhsa-memory-model) 只用于解释 Wave、LDS LGKM 与 VMEM 完成域；实际 ticks 和跨步供给用同机独立数据，不从 AMD 架构名外推海光时延。HCU [ReorderInstructions](../../third_party/hcu/lib/TritonHCUGPUTransforms/ReorderInstructions.cpp) 说明布局转换移动受 SSA 使用位置、LDS 分配生命周期和 prologue 预取制约。
- **循环入参的纯转换到第一次使用才发布。** `source_prefetch.retime_loop_entries` 只接受同基本块、直接来自全局读取、单一 SSA 使用且仅作为 `scf.for` 入参的 `ttg.convert_layout`；不跨显式等待、分支或 LDS allocation 生命周期边界，不增大保留的每 lane 寄存器负载。不重排读、写、分配或删除发布；一起推迟的是转换的写 / barrier / 读，依原图重建隐式 LDS hazards。`chunk_gdn2` 关键布局第二段第 241/315 行只用于第 344 行循环入参；独立的后继 VMEM 不再被这两次提前发布挡住，模型二段 1,011,125→1,002,068 ticks。实际所选从 799.335→758.780 µs。这是可行的依赖回放，不声称预测 LLVM 最终指令顺序。
- **先证实地址和请求形状，再用对应的跨步供给。** [独立矩形探针输入、汇编与 336 条正确记录](../data/prepared/reference/ttgir/calibration/vmem_strided_feed/manifest.json) 固定每 CTA 的 64×128 B 逻辑读取、默认 raw buffer load、W1/W4、8/16 B，比较行距 128/512/4096 B 和 0/16/32/48 B 基址相位。使用已有宿主锁并确认 GPU0（09:00.0）空闲；只做两份验证通过的小批次。初版探针指针 VGPR 与异步写目标重用而未过正确性门槛，未入库。后续用一段 asm 保持地址与目标寄存器分离并等待 `vmcnt(0)`，保存发出的指令核查。4 KiB 行距下，16 B 的 W1 四个相位最佳重复为 35.198/38.238/40.160/39.200 µs，同相位 W4 两宽度的较慢最佳重复为 30.238/33.118/33.120/32.640 µs（每次读取 32 MiB）；两波数的样本区间稳定分开，同 W4 不足以证明两宽度的稳定优势。这里只是同一逻辑数据量的有效供给时间，不是 HBM 交易量或 cache 命中计数器。
- **v31 用同样的整卡回放比较。** `source_stream_feed` 通过 TTGIR 证明分离的 tile/CTA 地址、默认策略、lane 和 vector 所有权、不混入其他流和重叠写、各 launch class 全活跃以及相邻列 tile 的遍历。只有对应实测几何才替换原有读供给；所有允许的基址相位都参与最差取值。在所有相位都不能证明采样区间严格分开的形状，用同一个保守供给曲线，不把单次测到的窄幅差外推到混合 kernel。保留 VMEM issue/RAW 和实际写服务。任何使用此曲线的候选都要把 LDS/计算与设备端口一起回放；回放失败则撤销整项供给替代。此路在 `mean_pooling` 的 54 个候选使用。实测最快方案模型首选 106,053 ticks，实际 73.504 µs。

5/6 的 [v30 负对照](../validation/cost-reconstruction-ttgir-lds-v30-20261122/evaluation/summary.json) 保住原四项并修好 `chunk_gdn2`，但替换供给时仍用“HBM 必须主导”才作整卡回放的旧门槛，导致一些重 LDS 候选只按两个下界排序，`mean_pooling` 误选 +56.04%。**不推广 v30、不拼各版本成绩**；v31 只用同一份代码的六个实际选择验收。继承 [v29](bw1000-ttgir-lds-publication-20261122.md) 已验证的 LDS 到 MMAC/归约就绪证明，以及仅在已证明完成的重复读上采用的 L1 返回。所有新判定依赖静态 IR、有效发射/内存形状和独立原语数据，不按算子名、候选 ID、冻结时间标签或实测赢家定价。
