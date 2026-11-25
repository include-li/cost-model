# BW1000：复用访存计划时，逐 wave 地址必须同步重绑定

在 TTGIR 中，两个访存操作若有相同的布局、活跃 lane 与缓存行相位，可复用价表和相对事务几何。**相对形状相同不等于物理地址相同**。将访存计划平移时，之前的 `clone_summary` 只平移整条指令的地址区间和各行最小地址，没有平移 `issue_packets` 的 `WaveLines`。由此重新构造缓存 identity 时会误把不同对象的行标记为已填充；用于调度的主 memory region 反而已经是正确地址。

实例：冻结 Qwen 的四个 residual 向量读在首个 CTA 类的 TTGIR 整体区间分别从 0、5,120、10,240、15,360 字节开始；每段 4,096 字节，两两不重叠。v114 首档代表的同一 wave 热路记录却使用同一组首段地址，误认 384 个向量读的已完成填充。调换一次 lane 编码后的异码代表 v114 误认 256 个，因为那次访问不能复用同一个相对计划。此差异是模型的缓存绑定错误，不是硬件布局优点。旧回放中的同一组 scalar gate 缓存行另外有 384 次命中，与它们无关。

v115 让逐 wave 地址与父计划使用同一个平移量。保留 affine 项、masked/空 wave、相对事务和既有原价；只在原行相位成立时重绑定，不能继续证明地址的子包回退。不会按 traced layout、算子名字或输出实测值改分。回归直接检查缓存模板平移/回移和不同行不能复用已填充 identity。

在同一只观察请求路由、不修改评分的 CPU 对照中，四个代表的 residual 向量假命中全部归零；scalar gate 的 384 个同一行命中保留。首档代表的预计 HBM 服务从 3,699.16 增到 3,978.51 ticks，真实字节仍按原端口价格收费。由于受错价的向量返回没有决定这些路径的最后完成时钟，首档仍是 8078.40 ticks，`f9239eca` 仍是 8261.03。没有把热路修正误报成排名改善。

智源快照 `39e61c02218d`：651/651 TTGIR 有效，0 ISA，1,289 项 CPU 检查通过。三池共 388.83 秒（v114 374.23 秒），其中 Qwen 从 103.48 到 116.62 秒。MHC 和 Silu 的全部分数不变；Qwen 136 个候选改变分数，实际选择不变；仍 **1/3，尚未达到验收**。

[完整结果](../validation/cost-reconstruction-fused-store-v115-20261126/evaluation/summary.json) · [修复前观测](../validation/cost-reconstruction-fused-store-v114-20261126/route-audit.jsonl) · [修复后观测](../validation/cost-reconstruction-fused-store-v115-20261126/route-audit.jsonl)
