# BW1000：入口读不等待另一套尚未使用的布局索引

v115 的 Qwen 整卡只读追踪中，`f9239eca` 的末尾 CTA 第一条主读从 351.5 ticks 入队，首档代表从 144.3；两份归档在原生首条主读前的指令序列几乎相同。TTGIR 的异码版本在入口同时定义主布局和另一布局的 `tt.make_range`、位址及掩码；后一分支只在较晚的有独立地址的访问使用。旧回放按源码出现顺序发射两路 VALU，导致第一批读为未来地址付出了过早的依赖。

v117 只从同一连续基本块中移动可证明为纯整数地址/掩码、且第一批访问不消费的 tensor 分支。移动到真正要用的指令前，最晚停在可能生成 LDS 发布的 `convert_layout` 之前。控制、显式同步、局部生命周期和原子是边界。保留所有发射工作、SSA、访存顺序和副作用；独立入口读只是更早被发射。已有外部地址值不能凭空延长活跃期；按全部移动结果和临时 word 的和检查原驻留，失败回退。这里不启用 arbitrary backend scheduling，亦不使用归档汇编定价。

v116 首轮全池分数逐位不变。守卫证据表明，已同批移动的地址 producer/consumer 可能拥有两个分别合法的目标位置，旧守卫把不同位置误判成外部输入延长；v117 允许这类依赖，只要保持拓扑顺序且新活跃量仍包含在临时 word 上界内。

v117 (`1f7abd6d5a92`) 固定三池：651/651 有效 TTGIR、0 ISA、1,292 项 CPU 检查通过，共 388.17 秒（v115 388.83）。MHC 和 Silu 所有分数逐位不变。Qwen 的 `f9239eca` 8261.03→8106.36；两项不同实现 `16fcb385` 和 `f1a365a3` 都从 8229.15 降至 7969.83，超过原第一档。实际仍选了慢代表 `16fcb385`（16.340 / 12.516 µs），不能把档内另一个 12.760 µs 的候选当实选。此轮总验收仍 1/3。

[原追踪](../validation/cost-reconstruction-fused-store-v115-20261126/transport-audit.jsonl) · [完整结果](../validation/cost-reconstruction-fused-store-v117-20261126/evaluation/summary.json)

## v118 对照：不保留单独的 DS lane 索引拆价

两个 v117 首档只交换了不同的 lane 位对（低位或高位）。HCU `ConvertLayoutOpToLLVM` 先 `applyLinearLayout` 得到 lane，`TritonHCUGPUToLLVM/Utility.cpp` 的 `bpermute` 随后乘 4。v118 因此将 lane 投影和 DS 字节缩放分开，低位交换可复用现有 BFE 规则，而非任意同分决胜。

`7c48fb76a995` 智源原三池 651/651 TTGIR、0 ISA、1,293 项检查全过；392.85 秒。该变体虽然把近优 `f1a365a3` 的末批 HBM 完成从约 7659.1 提前到 7651.1 ticks，最终评分却从 7969.834 升到 7975.441；高位交换的慢候选保持 7969.834，赢面没翻转，Silu 也不变。不要把低位指令条数的减少当作整卡关键路径收益。生产恢复到 v117，v118 [完整验证](../validation/cost-reconstruction-fused-store-v118-20261126/evaluation/summary.json)、[事后追踪](../validation/cost-reconstruction-fused-store-v118-20261126/tied-pair-transport.jsonl)与 [实验补丁](../validation/cost-reconstruction-fused-store-v118-20261126/unscaled-lane-index.diff)仅作诊断。

## v120：给被延长的地址输入计费，而非拒绝整个分支

v117 的 Silu [守卫追踪](../validation/cost-reconstruction-fused-store-v117-20261126/silu-address-motion-guard.jsonl)表明，延迟后续地址分支时，先前产出的整数索引可能多活一段时间。原来一旦发现未移动的输入需要活到更后，就拒绝全部沉降。保留 v117 的数据／地址用途和同步边界，不松驻留；v120 将原位置与新位置放在同一序列，给移动后结果、指令临时字和外部输入额外存活区间逐项计费。按最坏重叠的额外 word 加到原静态压力上界；不能维持实际驻留槽数则回退。不会扣减原先已计内存、发射或真实屏障。

[实际守卫追踪](../validation/cost-reconstruction-fused-store-v120-20261126/silu-address-pressure.jsonl)：4-wave、8-wave、16-wave 三个定点分别移动 35、70、35 项；静态字预算 40+30、50+28、38+22，均守住实际一个驻留 CTA 的约束。Silu 8-wave 近优 `621a7a16` 2740.91→2491.83 ticks，4-wave 首选 1849.14→1791.67，间隔缩小 191.60；16-wave `801e389e` 2919.76→2923.87，没有收益。

v119 还联合试验了独立 lane 投影、字节缩放与 pinned LLVM `ThreeOp_i32_Pats<or, or, V_OR3_B32_e64>` 的单发射合并。三池完整、1,294 项检查通过，但 Qwen 近优从同分变成慢实现之后 +4.02 ticks，实际选优不变。没有把这个近似调度的价格变化认作待保留的性能改进：[v119 验证](../validation/cost-reconstruction-fused-store-v119-20261126/evaluation/summary.json) · [独立 lane 补丁](../validation/cost-reconstruction-fused-store-v119-20261126/lane-or3.diff)。v120 只保留压力改进并独立重评；Qwen 两个异码首档仍同分。

v120 智源 `fe66390ba144`：651/651 有效 TTGIR、0 ISA、1,293 项检查通过，389.56 秒（v117 388.17，+0.36%）。三个选择相同，实际仍 **1/3**，没有重测 GPU 样本。[v120 完整结果](../validation/cost-reconstruction-fused-store-v120-20261126/evaluation/summary.json)
