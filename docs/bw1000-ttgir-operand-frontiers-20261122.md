# gfx936 TTGIR：把装置填充、LDS 返回和消费时刻分开

2026-11-22（北京时间）。`graph-replay-cost.v26`：六个冻结池完整、同一快照 TTGIR-only，**3/6，未通过**。保住三项达标，`chunk_gdn2` 由超最快 7.94% 降至 5.34%，全组六项平均超最快 4.73%→4.30%。1,033 项智源 CPU 检查通过，1,019 次 TTGIR、0 次 ISA，验证 40,760 个原始实测样本与 872 个部署文件。见[汇总](../validation/cost-reconstruction-ttgir-lds-v26-20261122/evaluation/summary.json)与[实际选择](../validation/cost-reconstruction-ttgir-lds-v26-20261122/evaluation/operators.csv)。未重跑用户算子，不根据算子名、候选 ID 或时间标签定价。

## 本次实现和物理边界

1. **相邻读请求和 HBM 首次填充不是同一账。** 独立 [GPU0 对照](../validation/cost-reconstruction-vmem-line-burst-20261122/summary.json) 保持 `global_load_dwordx4` 四条、一 wave 两 lane/64 B 行、同一末尾 `vmcnt(0)`，只改变两两共行还是四组不同冷行。在 0/16/32/48 B 基址偏移、默认/GLC、每项 7 次下 112 条都校验正确，同一组共行用时为不同冷行的 57.3%–58.8%，各组范围分离。以 TTGIR 的同 wave、两对地址相差 16 B、掩码相等、两套行不交叠作为窄匹配条件。仍计完整 VMEM 发射与完成依赖，在允许 phase 的最坏首次填充之外的请求另占 L2 预算。不是硬件计数器观测，也不外推不同 wave、cache policy 或任意宽度。`chunk_gdn2` 一处典型的 8 KiB 包请求拆成 5 KiB 首次填充、3 KiB 重复请求；之前失败的远距离写后读驻留判定保持独立。
2. **部分 LDS 结果可以喂给 MMAC，不必付第二遍 LDS。** 按固定 HCU [`LowerLocalLdSt`](../../lib/Conversion/TritonGPUToLLVM/Utility.cpp) 的连续及 additive 列动作和 [`MMAC.cpp`](../../third_party/hcu/lib/TritonHCUGPUToLLVM/DotOpToLLVM/MMAC.cpp) 的 BF16 K 递推证明寄存器包；逐 wave 枚举验证满 16×16 操作数片段。未知 stage slot 的绝对 LDS 地址不妨碍 `getMaskSpanOffsets` 为零的整块 packet 排列；未知 alias、LDS bank 整体占用、RAW/WAR 和 LGKM 发布都不提前释放。为已经返回的包前缀额外传递 SSA 时钟，不分摊或重复收费；每输出累加器自身的 K 链保留。是合法依赖回放见证，不声称看到 LLVM 最终 ISA 发射顺序。
3. **VMEM→BF16 扩展→本线程归约不要等整份张量。** 在足迹和寄存器包遍历都完整的 acyclic stream，按 `arith.extf` 的同一 layout、归约轴及寄存器组重建独立折叠，保留每组原元素顺序。跨 lane 和跨 wave 区段、原来的 LDS scratch/发布等待仍在本地部分和之后；有压力回填、控制或 packet 证据不足时保持 v23 的 SSA 合并。展开上限绑定总边数，不因为一条链更长就误认为事件数更大。v24 独立六池实验在 `mean_pooling` 缩小局部分差但没有达标，[留档](../validation/cost-reconstruction-ttgir-lds-v24-20261122/evaluation/summary.json)；只用 v26 本身的选择判定当前精度。

## 已定位的剩余差距

- `chunk_gdn2`：从 +7.94% 到 +5.34%。实测最快从模型第 33 到第 4，当前模型分差只 0.158%。首段差约 462 ticks，后段差约 1,596 ticks；不能把首段的缓存对照当成整个算子已解决。第二段要解释同一 W2 计划中 publication 前后流水的真实交叠。
- `fused_experts_impl`：+9.34%，最先近优第 3（模型差约 0.405%）。第二段中，近优项主循环快约 315 ticks，但因为 prologue 中还合成了一次索引 layout 转换及随后的重复 VMEM 消费，进循环前落后约 375 ticks。独立的 LDS→MMAC 改动不能解释该 prologue。
- `mean_pooling`：+8.90%，近优最快第 19（模型差约 1.59%）。W4 实测最快方案有生效的 VMEM→本线程部分和；另外三项近优 W1 仍未通过直接 load/extend/reduce 链证明。需区分前置真实布局转换和本线程串行链的等待，不能调独立 VMEM 带宽贴标签。
