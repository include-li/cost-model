# BW1000：precise FP32 除法的 wave 内状态与端口占用分开

旧模型对一个 wave 的整段 precise 除法同时预约 VALU 和 SFU。这个模型有正确的总工作量，但把实测位于不同阶段的两种预约绑在同一个发射时钟上；另一 wave 必须等两个端口都空，才能开始其实只用 VALU 的缩放。

LLVM `f6ded0be89` 的 `SITargetLowering::LowerFDIV32`：先分别缩放分子和分母，用缩放后的分母求倒数，再用乘法/FMA 校正，最后 `DIV_FMAS` 和 `DIV_FIXUP`。`DIV_FMAS` 读取分子缩放的条件位；不是把 precise 除法改成近似倒数。gfx936 独立 `880964` 把三个 `v_div_*_f32` 操作配在 VALU；`880647` 把 `v_rcp_f32` 配在 SFU。这里只复用同一价格；没有把其他架构的数字或冻结候选的反汇编送入定价。保留与原价相同的 IEEE 场景，未从 TTGIR 推断未知编译选项或可跨组件复用 VCC。

v112 对完整 wave 归属、每 wave 单组件、共用 SIMD 且具备经校准 wave 发射时钟的情况，按 lowering 源顺序合并相邻的同端口指令，复用三个有依赖的 wave phase：缩放 → 倒数 → 校正与 fixup。一个 phase 的区间采用该阶段的原工作量，完成保守等待同阶段内部祖先和前阶段完成，并不是称组内每条指令都能自由重排。最后一段完成后释放该 wave 私有状态；已知其他 wave 不等待它。后续请求若没有 owner 证明，保守保留所有相关 wave 的释放边。多组件、缺发射时钟、不完整归属等沿用原报价。回归核对了分阶段依赖、服务总量守恒、同 wave 释放边和无归属回退。

## v112 验证，不是 3% 验收通过

智源 `ff047b83529e`：1,284 项 CPU 检查，651/651 TTGIR 有效，0 ISA。先冻结预测，再复核原 GPU 均值；三个实际选择未变，仍 **1/3**。总壁钟 377.73 秒（v111 374.50 秒，+0.86%）。`mhc_post` 的 231 个分数逐位相同。

- Qwen 首档两个同码项仍同分。独立的 8-wave 窄读近优项 `9e6e5cea` 与首档的间隔由 542.081 降到 389.069 ticks；`f9239eca` 与首档由 259.649 降到 248.372 ticks，仍均未翻转。
- Silu 4-wave 首选分数不变；8-wave `621a7a16` 与 16-wave `801e389e` 的分数各上升约 6.735 ticks。这条修正没有解决 Silu。
- 冻结结构的事后审计：唯一 4-wave Qwen 近优 `bef93512` 是实际最快，主读写分别为 5 条 dwordx4 和 4 条 dwordx4；两个首档 8-wave 代表都是 dwordx2。4-wave 候选在同一核上代表了另一种真实访存几何，而非首档标签冲突的替代决胜。Silu 的 25 个近优包含 3 个 8-wave、22 个 16-wave；8-wave 代表有 9 次真实 barrier，不能用删同步来补差距。

[汇总](../validation/cost-reconstruction-fused-store-v112-20261126/evaluation/summary.json) · [后验结构对照](../validation/cost-reconstruction-fused-store-v112-20261126/frozen-near-structural-audit.json)

## v127：单 CTA 的同 wave 真实校正 DAG

对已证明的单组件、全 wave、共享 SIMD 以及明确单 CTA 的场景，复用 `LowerFDIV32` 指令依赖而非整段占住 VALU 校正预约。缩放、倒数、FMA 校正及 fixup 都保持原 opcode 与独立 gfx936 原价和依赖；同 wave 私有状态仍要等最后的 fixup 结果才释放，不能跨组件抢占 VCC。已定事件预算外或非单 CTA 仍走生产 phase 方案，不把分数组合特化为某个候选。

智源 `708c98ae64df` 完整 651/651 TTGIR、0 ISA、1,303 项检查，385.08 秒（v126 379.75）；1/3。8-wave `621a7a16` 2474.73→2465.43 ticks，16-wave `801e389e` 基本不变，4-wave 首选不变；MHC/Qwen 全分数不变。[完整结果](../validation/cost-reconstruction-fused-store-v127-20261126/evaluation/summary.json) · [实际 wave circuit](../validation/cost-reconstruction-fused-store-v127-20261126/silu-divide-provenance.jsonl)

## v128：单独处理 FP32 exp 的 scale→SFU 边

HCU `ElementwiseOpToLLVM.cpp::ExpOpConversionApprox` 明确为 `fmul(log2(e), x)` 后调用 `llvm.exp2.f32`。把原有 nominal `v_mul_f32` / `v_exp_f32` 计费接成两顶点 SSA DAG，将 VALU 和 SFU 的预约及其返回分开；不推断 FTZ 或改动既有 denorm 时延假设。同类管线沿用 wave owner、原 work 和内部／外部寄存器就绪证明。没有连带启用旧 v109 的 BF16 corridor、地址对照或未确认的 log 规则。

智源 `75805949e349` 重评全部 651 TTGIR（0 ISA）、通过 1,304 项 CPU 检查，380.98 秒。Qwen 实选从 `31b8066b` 的 14.796 µs 改成 16-wave 无 shuffle `e30cc48f` 的 13.248 µs，仍比同池冻结最快 12.516 µs 慢 **5.85%**，尚未过 3%。MHC 逐位不变且过 3%；Silu 实选未变。Qwen 三代表同一物理 CTA 128、图细节 `packets_and_waves`，都保持 384 次 scalar L2 RAW 改写、640 次冷重叠；排序变化不来自停用 cache 证明或缩减回放范围。[全池](../validation/cost-reconstruction-fused-store-v128-20261126/evaluation/summary.json) · [回放核对](../validation/cost-reconstruction-fused-store-v128-20261126/exp-retime-audit.jsonl)

## v130：未保留扩大到同驻留窗口的试验

将 v127 的同 wave VCC 指令级依赖试探性扩展到单驻留窗口的多 CTA。MHC 与 Silu 全分数相同，但 Qwen 的实际选择由 `e30cc48f`（13.248 µs）退到 `10fc35f4`（15.252 µs）；651/651 TTGIR、0 ISA、1,305 项检查通过，总壁钟 398.04 秒（v129 386.29）。[完整结果](../validation/cost-reconstruction-fused-store-v130-20261126/evaluation/summary.json)

这不是图粗化或少回放导致的现象：[关键点复核](../validation/cost-reconstruction-fused-store-v130-20261126/resident-divide-audit.jsonl)仍为 `packets_and_waves`、128 个物理 CTA，16-wave 仍为 6144 次暖响应和 640 次冷重叠。`e30cc48f` 上升到 7747.79、`f1a365a3` 上升到 7451.96，单 CTA 的检查不能证明扩展在共同驻留时给出更好的选择。生产保留 v129 的独立逐 wave 标量报告，恢复 v127 单 CTA 除法事件范围。[仅供复盘的实验差异](../validation/cost-reconstruction-fused-store-v130-20261126/resident-detail.diff)

## v131：在 DIV_FMAS 完成时释放缩放谓词

固定 LLVM `f6ded0be89` 的 `LowerFDIV32` 将缩放谓词接到 `DIV_FMAS`，`VOP3Instructions.td` 也声明 `V_DIV_FMAS_F32` 读取 VCC；`V_DIV_FIXUP_F32` 不读取这一谓词，但仍依赖 `DIV_FMAS` 的数值结果和原操作数。不能把 VCC 的最后使用点和除法结果可用点当成同一个时钟。

v131 在指令 DAG 将保护标到 `DIV_FMAS` **完成**，在粗 phase 也于同一边界拆开同为 VALU 的校正和 fixup。fixup 的发射、端口服务、数值依赖和最终结果均保留；不能证明最后使用点时继续等原有结果边。测试核对两条路径的 release、结果依赖和服务总量。精确图仍只用于原已证明的单 CTA 范围，没有带回 v130。

智源快照 `67cb53f1072e7147cc4535b52ef1e980ea3c29d829e188d2a5a48fb05ebbefe0` 与归档源码、测试清单共 992 项核对一致。651/651 TTGIR、0 ISA、1,305 项 CPU 检查通过；整轮 392.28 秒，比 v129 的 386.29 秒慢 1.55%。MHC、Silu 全分数逐位不变，Qwen 94 项改分；`e30cc48f` 6733.55→6778.22，独立近优 `f1a365a3` 6914.52→7024.90，分差约 181→247 ticks。三个实际所选 layout 的冻结均值完全不变，仍 1/3 进入 3%。因此保留有 lowering 依据的发射依赖修正，不把它报告为选优改善。没有重跑 GPU 或调整冻结标签。

[逐算子](../validation/cost-reconstruction-fused-store-v131-20261126/evaluation/operators.csv) · [验证汇总](../validation/cost-reconstruction-fused-store-v131-20261126/evaluation/summary.json) · [核验收据](../validation/cost-reconstruction-fused-store-v131-20261126/evidence-receipt.json)
