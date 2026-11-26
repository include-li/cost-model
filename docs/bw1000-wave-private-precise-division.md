# BW1000：precise FP32 除法的 wave 内状态与端口占用分开

旧模型对一个 wave 的整段 precise 除法同时预约 VALU 和 SFU。这个模型有正确的总工作量，但把实测位于不同阶段的两种预约绑在同一个发射时钟上；另一 wave 必须等两个端口都空，才能开始其实只用 VALU 的缩放。

LLVM `f6ded0be89` 的 `SITargetLowering::LowerFDIV32`：先分别缩放分子和分母，用缩放后的分母求倒数，再用乘法/FMA 校正，最后 `DIV_FMAS` 和 `DIV_FIXUP`。`DIV_FMAS` 读取分子缩放的条件位；不是把 precise 除法改成近似倒数。gfx936 独立 `880964` 把三个 `v_div_*_f32` 操作配在 VALU；`880647` 把 `v_rcp_f32` 配在 SFU。这里只复用同一价格；没有把其他架构的数字或冻结候选的反汇编送入定价。保留与原价相同的 IEEE 场景，未从 TTGIR 推断未知编译选项或可跨组件复用 VCC。

对完整 wave 归属、每 wave 单组件、共用 SIMD 且具备经校准 wave 发射时钟的情况，按 lowering 源顺序合并相邻的同端口指令，复用三个有依赖的 wave phase：缩放 → 倒数 → 校正与 fixup。一个 phase 的区间采用该阶段的原工作量，完成保守等待同阶段内部祖先和前阶段完成，并不是称组内每条指令都能自由重排。最后一段完成后释放该 wave 私有状态；已知其他 wave 不等待它。后续请求若没有 owner 证明，保守保留所有相关 wave 的释放边。多组件、缺发射时钟、不完整归属等沿用原报价。回归核对了分阶段依赖、服务总量守恒、同 wave 释放边和无归属回退。

## v112 验证，不是 3% 验收通过

智源 `ff047b83529e`：1,284 项 CPU 检查，651/651 TTGIR 有效，0 ISA。先冻结预测，再复核原 GPU 均值；三个实际选择未变，仍 **1/3**。总壁钟 377.73 秒（v111 374.50 秒，+0.86%）。`mhc_post` 的 231 个分数逐位相同。

- Qwen 首档两个同码项仍同分。独立的 8-wave 窄读近优项 `9e6e5cea` 与首档的间隔由 542.081 降到 389.069 ticks；`f9239eca` 与首档由 259.649 降到 248.372 ticks，仍均未翻转。
- Silu 4-wave 首选分数不变；8-wave `621a7a16` 与 16-wave `801e389e` 的分数各上升约 6.735 ticks。这条修正没有解决 Silu。
- 冻结结构的事后审计：唯一 4-wave Qwen 近优 `bef93512` 是实际最快，主读写分别为 5 条 dwordx4 和 4 条 dwordx4；两个首档 8-wave 代表都是 dwordx2。4-wave 候选在同一核上代表了另一种真实访存几何，而非首档标签冲突的替代决胜。Silu 的 25 个近优包含 3 个 8-wave、22 个 16-wave；8-wave 代表有 9 次真实 barrier，不能用删同步来补差距。

[汇总](../validation/cost-reconstruction-fused-store-v112-20261126/evaluation/summary.json) · [后验结构对照](../validation/cost-reconstruction-fused-store-v112-20261126/frozen-near-structural-audit.json)

## v127：单 CTA 的同 wave 真实校正 DAG

对已证明的单组件、全 wave、共享 SIMD 以及明确单 CTA 的场景，复用 `LowerFDIV32` 指令依赖而非整段占住 VALU 校正预约。缩放、倒数、FMA 校正及 fixup 都保持原 opcode 与独立 gfx936 原价和依赖；同 wave 私有状态仍要等最后的 fixup 结果才释放，不能跨组件抢占 VCC。已定事件预算外或非单 CTA 仍走生产 phase 方案，不把分数组合特化为某个候选。

智源 `708c98ae64df` 完整 651/651 TTGIR、0 ISA、1,303 项检查，385.08 秒（v126 379.75）；1/3。8-wave `621a7a16` 2474.73→2465.43 ticks，16-wave `801e389e` 基本不变，4-wave 首选不变；MHC/Qwen 全分数不变。[完整结果](../validation/cost-reconstruction-fused-store-v127-20261126/evaluation/summary.json) · [实际 wave circuit](../validation/cost-reconstruction-fused-store-v127-20261126/silu-divide-provenance.jsonl)
