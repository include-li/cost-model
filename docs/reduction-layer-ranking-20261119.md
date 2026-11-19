# 归约类 Layout：TTGIR 和 ISA 分层验收（r34）

2026-11-19（北京时间）。只处理[原分类](layout-selection-failure-taxonomy-20261119.md)的归约/通道混合九池。目标是 TTGIR 尽量单独命中，必要时 ISA 能选出最优；**尚未达到**。r34 是同版完整池，不是跨版本拼接。3% 与实际执行代表的严格第一分别报告。

| 路径 | 完整池请求 | 返回 | 严格最优 | 3% 内 | 最低分档含严格最优 |
|---|---:|---:|---:|---:|---:|
| TTGIR 独立选择 | 9/9 | 9/9 | 0/9 | 3/9 | 1/9 |
| ISA 独立选择 | 9/9 | 9/9 | 0/9 | 4/9 | 2/9 |
| 当前 mix 实际返回 | 9/9 | 9/9 | 0/9 | 4/9 | 2/9（均走 ISA） |

同一次求分中两层各收到 3,192 个请求；只有 ISA 真的请求整个池时才作为 ISA 独立验收，不以缩小搜索集的结果代替。冻结有效实测 3,191 项；TTGIR/ISA 有效分分别 2,667/2,613。层代表先用 selector 的稳定 layout identity 选出，再读冻结标签。最低分档包含实测最优和真正返回该候选是两回事。

| 算子 | TTGIR r33 | TTGIR r34 | 完整 ISA / mix r34 |
|---|---:|---:|---:|
| `fused_add_rms_norm` | +15.34% | +2.35% | +2.28% |
| `fused_inv_rope_fp8_quant` | +15.63% | +15.63% | +15.63% |
| `hc_head_fused_kernel` | +44.92% | +11.43% | +0.17% |
| `mean_pooling` | +22.53% | +12.36% | +8.90% |
| `mhc_bwd` | +15.81% | +27.48% | +10.61% |
| `mhc_post` | +12.81% | +11.05% | +5.81% |
| `mhc_pre` | +17.56% | +17.60% | +17.60% |
| `rms_norm` | +6.86% | +0.78% | +0.43% |
| `rms_norm_w8a16_fp8` | +3.54% | +0.29% | +0.29% |

TTGIR 平均 Regret 从 r32 的 17.22%、r33 的 17.22% 降到 r34 的 11.00%。`fused_add_rms_norm`、`rms_norm`、`rms_norm_w8a16_fp8` 单独运行已在 3% 内；`mhc_bwd` TTGIR 反而从 +15.81% 退到 +27.48%。ISA 达标数仍为 4；`mhc_post` 从 r31/r32 的 +11.05% 降为 r33/r34 的 +5.81%，仍未达标。`hc_head_fused_kernel` 和 `rms_norm_w8a16_fp8` 的 ISA 严格最优都进入最低分档，稳定代表则分别慢 +0.17% 和 +0.29%。不从标签调 tie-break。

## 三轮变更与证据

- **r32，事务包和两层验收。** TTGIR 把访问拆为预期降低后的物理 packet，逐 wave 查独立几何条件、累积本 wave 的 issue 工作，舍弃依据已绑定运行时地址相等推断 CSE 的做法。满包才能采用同宽通道条件；受谓词影响不猜概率。两层全池分数和代表独立冻结。TTGIR 仍 0/9 近优，混合选择保持 r31 的 4/9。
- **r33，HCU lowering 事实和 native launch 类。** 从固定版 HCU `LoadStoreOpToLLVM.cpp`、`Utility.cpp`、`AxisInfo.cpp`、`AxisInfoExt.cpp` 对照 vectorization。某些 reshape/join 没有 AxisInfo transfer；运行时相邻不能替代 compiler 证明。`mhc_bwd` 的 `0598329b` 从错误的 16 个 wave 级 dwordx4 请求恢复为 64 个 wave 级 dword 请求（2 wave × 32 条发射 dword，实际 ISA 静态 32 条）。ISA 对可证类先分别查满包/尾块带宽与 issue，再按精确 launch 基数合成；归因不相容时仍用包络。
- **r34，足迹和通道服务分开。** `Traffic` 的 line union 是 compulsory footprint，并不保证尚未完成的各物理请求只消费一次服务。按预测 packet 分别核算 bytes 和满包资格；只有已有已完成复用证明才切到缓存场景。TTGIR 从 0/9 提高到 3/9，未读候选的 ISA；其原生几何仍可用于 ISA 的既有交叉绑定，两层不共享点分。所有混合结果与 r33 相同。没有降低 ISA 精化的覆盖要求。

## 当前边界

- 还不能把通过的三个算子按名字放进 TTGIR 白名单。其余六项 source 代表未达 3%，而且 3% 通过的三个也尚非严格最快。提前终止要有与候选无关的覆盖/支配证明，当前没有。
- ISA 五项失败均有近优候选可评分，不是扩大前沿能解决。`mhc_bwd` 的物理请求数校准了，但 source 和 native 的地址归因/可证明缓存复用仍不一致；ISA 的两个方案有约相同 22k ticks/CTA HBM 服务估计。`mhc_post` 有 scalar load/SMEM 合并，未取得独立 SMEM 完成价格，不把 VMEM 时延说成 SMEM 量测。`mhc_pre` 近优与误选的 per-op global packet 包络相同，尚不能用现有证据解释其排序；`mean_pooling` 和 `fused_inv_rope_fp8_quant` 亦仍误排。
- 有效 ISA 并列由稳定 identity 选择，不用冻结最快 ID。静态评分无法把实测差异保证成精确最优。16-wave barrier 仍缺独立条件，未补猜测值。

## 证据和复现

- [r34 汇总](../validation/cost-reconstruction-r34/evaluation-verified/summary.json) · [逐算子两层分数](../validation/cost-reconstruction-r34/evaluation-verified/operators.json) · [快照收据](../validation/cost-reconstruction-r34/evidence-receipt.json)
- [r32](../validation/cost-reconstruction-r32/evaluation-verified/summary.json) · [r33](../validation/cost-reconstruction-r33/evaluation-verified/summary.json) · [修改前的假设](../validation/reduction-layer-iteration-notes-20261119.md)

r34 有 109 项针对性机制/集成检查通过，812 个部署文件已回收核对。仅智源私有容器 CPU 评分，禁用可见 GPU；没有修改候选、数学精度、新增测量，或验证其他 46 池。全部队列均结束。全 55 的旧 r7/v1 结果不用于这次验收。
