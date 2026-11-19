# 归约/通道混合：物理请求与 CTA 调度的两轮复验

2026-11-19。**九项进最优 3% 的目标没有达成。r36 是研究检查点，不宜以整体更准确为由替代 r34。** 从 r34 根因审计实施了可验证的地址、访存定价与并发语义修正；个别算子改善，但其他算子回退。未使用按算子、候选或冻结时延拟合的参数，没有更改布局池、选择规则、算子精度或硬件测量表。

## 同一冻结计时口径下的完整池复验

三版都请求九池各自的全部 3,192 个候选，两层各请求一次；同一 3,191 个候选有有效冻结计时。百分比为**返回代表的冻结实测均值 / 本池最快均值 − 1**。每版先生成、保存预测，再由独立评估读取计时；以下不拼接不同版本来择优。

| 快照 | TTGIR ≤3% / 严格最快 | 完整 ISA ≤3% / 严格最快 | 实际 mix ≤3% / 严格最快 | mix 平均超最优 |
|---|---:|---:|---:|---:|
| [r34](../validation/cost-reconstruction-r34/evaluation-verified/summary.json) | 3/9 · 0/9 | 4/9 · 0/9 | 4/9 · 0/9 | 6.86% |
| [r35](../validation/cost-reconstruction-r35/evaluation-verified/summary.json) | 4/9 · 1/9 | 4/9 · 0/9 | 4/9 · 0/9 | 13.18% |
| [r36](../validation/cost-reconstruction-r36/evaluation-verified/summary.json) | 3/9 · 0/9 | 4/9 · 0/9 | 4/9 · 0/9 | 13.53% |

| 算子 | r36 TTGIR | r36 完整 ISA | r36 实际 mix | r34 实际 mix |
|---|---:|---:|---:|---:|
| `fused_add_rms_norm` | +2.28% | +2.28% | **+2.28%** | +2.28% |
| `fused_inv_rope_fp8_quant` | +4.00% | +15.90% | +15.90% | +15.63% |
| `hc_head_fused_kernel` | +1204.14% | +56.75% | +56.75% | +0.17% |
| `mean_pooling` | +15.05% | +15.05% | +15.05% | +8.90% |
| `mhc_bwd` | +27.48% | +10.61% | +10.61% | +10.61% |
| `mhc_post` | +5.81% | +1.69% | **+1.69%** | +5.81% |
| `mhc_pre` | +17.77% | +18.79% | +18.79% | +17.60% |
| `rms_norm` | +0.43% | +0.43% | **+0.43%** | +0.43% |
| `rms_norm_w8a16_fp8` | +1.62% | +0.29% | **+0.29%** | +0.29% |

r36 的实际 mix 九项均走 ISA，不是按层挑结果。九项均返回。两层有效评分分别为 TTGIR 2,667、ISA 2,613；其余保留失败原因，无回退成功。112（r35）和 115（r36）项定向检查通过；回收时分别核验 814 和 815 个部署文件，独立验收核验 9 个传输清单、3,192 个计时记录、127,640 个原始计时样本。只在智源私有容器做 CPU 评分/检查，无新增 GPU 测量，未测其余 46 池。r36 代码身份 `b038630450de9cb1b561b0c655c5cb2f0fd848de94d0defcceca7a40d20f66ca`。

## 修正了什么，及哪些解释被推翻

1. **请求事实与 backing service 分开。** `core/machine.py` 使用 GFX9 固定点地址切片对 SGPR base + per-lane byte offset 作证明，不用 debug 近似匹配；位置缺失时可以得到相对事务几何。未知地址相位不假设对齐。`fused_inv_rope_fp8_quant` 的窄化 uniform dword 从每 wave 回退 64 条线降至至多 2 条，`d4b3249a` 和 `19670ac0` 的静态 VMEM 请求量都是 2,176 B，模型 HBM 服务从 893.40 降到 222.83 ticks/CTA（其中也含通道参考口径改变）。实际 ISA 排序未反转。TTGIR 只从 `i64 load → 低位封闭运算 → trunci` 的 SSA 证明估计 dword，请求字节改为 4，保留指针步长 8。
2. **通道不再套用 buffer→global 同宽流费率。** 用原表同方向、同缓存场景最快的独立流作为字节服务参考，单宽持续流仅作为单独场景记录；参考不是实测片外流量或总时间下界。`mhc_post` 的两个见证都是 7,680 B/CTA，ISA 服务从 846.02/989.67 改为同 791.82 ticks/CTA；旧反向倍率消失，r35 +0.013%、r36 +1.69%。反例也很明显：`hc_head_fused_kernel` 的 `0c550dd2` 和 `e8144127` 现在同为 33,974.5 HBM ticks/CTA，而短包方案后端发射需求更大、实测慢很多，共同字节参考没有解释这段吞吐差。不能把修复 `mhc_post` 的结果泛化成“字节相同即可准确预测”。
3. **SMEM 独立保留。** ISA `s_load_dword[xN]` 带 SGPR RAW 和 LGKM 请求。TTGIR 依据固定 LLVM 版 `AMDGPUAnnotateUniformValues` / `isUniformLoad` 的入口 live-on-entry、uniform global pointer、simple dword 条件预测 SMEM；没有通过读取 ISA 或测量反推。`mhc_post` 的 20 个源系数读已不按 40/80 波 VMEM 请求定价，而是源 SMEM 请求；native 的 2 个合并系数指令与 kernarg 读另列，未把源码合并数猜成 2。没有独立的 SMEM 完成延迟，目前只计入 admission 和顺序事实，不拿 VMEM latency 替代。源选优从 r35 +13.80% 改至 r36 +5.81%，仍未过线。
4. **同一依赖代数的端口发射日历。** `core/calendar.py` 将 Work 的 RAW/控制/计数器就绪表达成端口事件；可证明必经的 CFG 块展开，未知分支及紧凑 Loop 转移仍保守预约。两 CTA 的 `M4→C4` 与 `M2→C2→M2→C2` 现在分别为 12 与 10，非同分。`mean_pooling/0fa12070` 的 TTGIR 分数减去 `B×MEMORY_HBM` 从约 27.6k 降至 1.23k ticks，原先的整 phase 锁步因素确实减弱；最快与误选在 r36 仍有约 190 ticks 反向分差，不能把剩下的误排都归给锁步。

## 剩余误排定位

- `hc_head_fused_kernel` 的 TTGIR 新误选 `05493400` 源 typed-liveness 估计 272 个 VGPR words，却没有可计价的 spill 事实；实际 native 为 256 VGPR、每线程 1,692 B private frame，汇编中有 848 条 Folded Spill/Reload 标记。源层遗漏不是新 SMEM 规则导致（其读仍是 global/buffer）；字节率统一后大量窄包与布局引起的溢出没有足够的成本区分，约 0.14% 模型优势选到了远慢方案。typed liveness 本身不是确切寄存器分配，不应事后给 272 推一个赢家拟合罚分。
- `mhc_bwd` 的请求复用未证明：两个 ISA 见证仍计 192 KiB 请求线，容量计价改变但 32 个近优布局的 load 仍是 unattributed envelope。两方案大部分 load 在首次 VMEM wait 前已发射；同一行或 12 KiB 逻辑有效载荷不证明在途合并或真实 HBM 服务量。
- `mhc_pre` 的两层对紧凑循环/分支保守预约仍敏感。r35 TTGIR 恰好选到严格第一，r36 加入真实 live-in 约束后不再复现。r36 ISA 对实际误选与严格最佳约 172.3k / 177.3k ticks；后者 backing 估计还更小，真实主要差异不能从目前的剩余调度尾项断言。
- `fused_inv_rope_fp8_quant` 现阶段 TTGIR 距门槛最近（+4.00%），ISA 修固定位宽/地址证据后仍误排。源层到 native 等待、shuffle/LDS 与前端窗口的对账仍不闭合；共同地址误差消除不是排序修复。

[根因基线](reduction-r34-ranking-root-cause-20261119.md) · [r36 逐池](../validation/cost-reconstruction-r36/evaluation-verified/operators.json) · [r36 回收验签](../validation/cost-reconstruction-r36/evidence-receipt.json)
