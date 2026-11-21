# TTGIR LDS publication、循环预取与整卡请求回放

2026-11-22（北京时间）。用户验收线仍是**同一版本 TTGIR-only 六池实际所选都在 3% 内**。当前默认留在 v14（3/6）。最新完整研究快照为独立本地分支 `bw1000-ttgir-lds-schedule` 的 v20（`5a95001`），**2/6**；平均超最优从 v14 的 21.78% 降到 11.46%，但掉了一个达标项，不替换默认，也不把版本的赢家拼起来汇报。

| 冻结算子 | 实测最快（µs） | v20 选中（µs） | v14 → v20 超最优 |
|---|---:|---:|---:|
| `chunk_gdn2` | 758.780 | 822.883 | 57.72% → **8.45%** |
| `flash_mla_sparse_fwd` | 38.200 | 53.428 | 0% → **39.86%（回退）** |
| `fp8_fp4_paged_mqa_logits` | 55.408 | 56.056 | 1.17% → 1.17% |
| `fused_experts_impl` | 23.092 | 25.248 | 9.34% → 9.34% |
| `mean_pooling` | 73.504 | 80.019 | 61.38% → **8.86%** |
| `router_gemm` | 74.076 | 74.864 | 1.06% → 1.06% |

## 修正的模型误差

- **显式 LDS allocation，还要计发布/再用等待。** HCU [Membar](../../third_party/hcu/triton/Analysis/Membar.cpp) 会在相交分配上检查 RAW、WAR、WAW；[LocalBarrier lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/MemoryOpToLLVM.cpp) 对 gfx936 走 `lgkmcnt(0)` 与 workgroup `s_barrier`。v15 继续用 TTGIR 可追溯 allocation，而不是猜 allocator 重用地址。沿控制流 join、循环 backedge 推出一个静态同步点；对已识别纯 LDS 发布点等待当前 CTA 已发射的指令及 LDS/SMEM 的 LGKM 队列，不隐式等整个 VMEM 或无关 VALU 写回。这把 `chunk_gdn2` 的误选从 8-wave 变回了 2-wave，但 v15 同时暴露了 flash 缺失压力成本，选中 +703.77% 的方案。v16 给跨 lane/warp 的数据布局转换记一个真正的物化值，纯 register 重新编号合并回旧值的生命周期，消除了该极端回退；后续沿浮点和加载数据派生的整数张量继续跟踪压力（不把纯 shape 算术全算进 VGPR）。实际 `s_waitcnt(n>0)` 的阈值、隐式 scratch 地址重用仍没有从 TTGIR 证明。
- **循环下一轮才读的布局转换，不必把本轮后续计算一起等住。** 固定依赖诊断发现 `chunk_gdn2` 实测最快项第二段的稳定迭代约 321.5 ticks 误差集中在一处 LDS 数据发布。对应 TTGIR 是当前预取 `u_wy` 后直接做 `ttg.convert_layout`，但转换结果只交给 `scf.yield`，本轮使用的是上轮值。v18 把有此 SSA 证明、无跨越显式 fence 且不扩大打包 register footprint 的纯转换作为整体放在循环尾部，保留原位置的 VMEM load。预测最快项第二段从 1,093,643 缩到约 1,011,125 ticks，与当前所选第二段约 1,011,290 ticks 接近。没有声称拿到了后端精确指令次序。剩余约 12.25k ticks 的排序差主要来自第一段 HBM 估计；v20 在这两个关键布局的整卡事件预算均不够，回到通道包络，不是已证实的真实访存排序。
- **把整卡流量预算正确分到逐个到达的 VMEM 请求。** 在初始驻留装不下的 streaming launch 上按各 CU 的 issue/LDS 时钟和整卡 HBM/L2 端口排队，消费仍等所有所需 SSA 数据。不改变已计总流量。v17 首次尝试发现 `mean_pooling` 的 16 B 基址对齐证明不足以保证 64 B 对齐：指针对齐于 0 的逐包估计共 8 KiB，但可行的最大 footprint 是 12 KiB，多数候选因此没有包回放，排名仍有大同档。v20 用**同一个基址相位**按各包首次触达的行分配总 footprint，不把不同 phase 的各自最坏情况混叠。不可展开的包仍输入同一个设备调度器而不是无条件免去排队；展开超过事件预算可用原批次图。149/216 个 `mean_pooling` 候选实际进入逐包或批次整卡回放，另 67 个未触发 HBM 主导路径。最终 80.019 µs，仍大于 3% 上限 75.709 µs。当前事件图不等于真实内存控制器仲裁。

## 实验边界和当前未解决项

- GPU0 仅做了一个 `ds_read_b32` + 独立 VALU XOR 组合，用现有 GPU 锁和两次空闲核对，1,248 条成功校验的采样。8-waves、N=16 的控制相减完成时间是 LDS 256、混合 256 ticks；1/4-wave 控制相减里有不稳定场景（如 4-wave 混合的 N=16 时间小于 N=8）。**只支持“该场景可以重叠”，不足以定独立加时比例或新架构常量**，没有接入默认校准；没有新增任何用户算子 GPU 跑分。[探针协议](../validation/cost-reconstruction-lds-issue-mix-v2-20261122/protocol.json) · [结果与哈希](../validation/cost-reconstruction-lds-issue-mix-v2-20261122/summary.json)。
- `flash_mla_sparse_fwd` v20 的两个关键解释不同：4-wave 所选由估计私存 store/reload 各 10 字/每 lane 推到 HBM 26,604 ticks；8-wave 实测赢家由局部发布后的回放 26,695 ticks 主导，反序仅 91 ticks。不要加经验 spill 系数跨这个差距；应查 CTA 发布前后的真实可重叠指令与生成后的暂存包。
- `fused_experts_impl` 仍 +9.34%。已核对一个 W4 近优与错误选择第二段的静态端点指令，矩阵和全局加载数近似，但 `ds_write2_b64` 与 `ds_write2st64_b64` 分组不同。非同址 lane/opcode/offset 配对不能拿随意的两个独立 DS 或组包价格来调分，旧 v7 双地址试验不是有效结论。

## 验证与存档

v20 完整六池，1,009 项检查通过，1,019 次 TTGIR / 0 次 ISA 评分；所有候选及 40,760 个冻结样本、844 个部署文件、61 个证据文件均核对，TTGIR 评分没有打开候选 LLIR/AMDGCN/HSACO。v15/v16/v17/v18 各自 2/6，v19 发现 reference reuse 缓存结构不等，未评分；v20 已修并通过。所有任务已结束，未推送。只对六池结论负责。[v20 汇总](../validation/cost-reconstruction-ttgir-lds-v20-20261122/evaluation/summary.json) · [逐池](../validation/cost-reconstruction-ttgir-lds-v20-20261122/evaluation/operators.csv) · [回收收据](../validation/cost-reconstruction-ttgir-lds-v20-20261122/evidence-receipt.json) · [默认 v14](bw1000-ttgir-lds-continuation-20261122.md)。
