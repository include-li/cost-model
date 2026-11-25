# BW1000：入口读不等待另一套尚未使用的布局索引

v115 的 Qwen 整卡只读追踪中，`f9239eca` 的末尾 CTA 第一条主读从 351.5 ticks 入队，首档代表从 144.3；两份归档在原生首条主读前的指令序列几乎相同。TTGIR 的异码版本在入口同时定义主布局和另一布局的 `tt.make_range`、位址及掩码；后一分支只在较晚的有独立地址的访问使用。旧回放按源码出现顺序发射两路 VALU，导致第一批读为未来地址付出了过早的依赖。

v117 只从同一连续基本块中移动可证明为纯整数地址/掩码、且第一批访问不消费的 tensor 分支。移动到真正要用的指令前，最晚停在可能生成 LDS 发布的 `convert_layout` 之前。控制、显式同步、局部生命周期和原子是边界。保留所有发射工作、SSA、访存顺序和副作用；独立入口读只是更早被发射。已有外部地址值不能凭空延长活跃期；按全部移动结果和临时 word 的和检查原驻留，失败回退。这里不启用 arbitrary backend scheduling，亦不使用归档汇编定价。

v116 首轮全池分数逐位不变。守卫证据表明，已同批移动的地址 producer/consumer 可能拥有两个分别合法的目标位置，旧守卫把不同位置误判成外部输入延长；v117 允许这类依赖，只要保持拓扑顺序且新活跃量仍包含在临时 word 上界内。

v117 (`1f7abd6d5a92`) 固定三池：651/651 有效 TTGIR、0 ISA、1,292 项 CPU 检查通过，共 388.17 秒（v115 388.83）。MHC 和 Silu 所有分数逐位不变。Qwen 的 `f9239eca` 8261.03→8106.36；两项不同实现 `16fcb385` 和 `f1a365a3` 都从 8229.15 降至 7969.83，超过原第一档。实际仍选了慢代表 `16fcb385`（16.340 / 12.516 µs），不能把档内另一个 12.760 µs 的候选当实选。此轮总验收仍 1/3。

[原追踪](../validation/cost-reconstruction-fused-store-v115-20261126/transport-audit.jsonl) · [完整结果](../validation/cost-reconstruction-fused-store-v117-20261126/evaluation/summary.json)

## v118 对照：不保留单独的 DS lane 索引拆价

两个 v117 首档只交换了不同的 lane 位对（低位或高位）。HCU `ConvertLayoutOpToLLVM` 先 `applyLinearLayout` 得到 lane，`TritonHCUGPUToLLVM/Utility.cpp` 的 `bpermute` 随后乘 4。v118 因此将 lane 投影和 DS 字节缩放分开，低位交换可复用现有 BFE 规则，而非任意同分决胜。

`7c48fb76a995` 智源原三池 651/651 TTGIR、0 ISA、1,293 项检查全过；392.85 秒。该变体虽然把近优 `f1a365a3` 的末批 HBM 完成从约 7659.1 提前到 7651.1 ticks，最终评分却从 7969.834 升到 7975.441；高位交换的慢候选保持 7969.834，赢面没翻转，Silu 也不变。不要把低位指令条数的减少当作整卡关键路径收益。生产恢复到 v117，v118 [完整验证](../validation/cost-reconstruction-fused-store-v118-20261126/evaluation/summary.json)、[事后追踪](../validation/cost-reconstruction-fused-store-v118-20261126/tied-pair-transport.jsonl)与 [实验补丁](../validation/cost-reconstruction-fused-store-v118-20261126/unscaled-lane-index.diff)仅作诊断。
