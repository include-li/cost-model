# Tile 内归约与通道混合：定向优化结果

2026-11-19（北京时间）。初始版本和 `.gitignore` 审核后的验证摘要提交为 `97bbc92`；候选池归档、部署归档和展开日志仅保存在本地/私有运行目录，不进 Git。后续改动在工作区，未提交或推送。

## 验收结果

**未达到 9/9。** 最新同一快照 r31 只跑本类 9 个完整池：3,192 个候选提交两层独立分析，3,191 个有冻结有效计时，9/9 返回，**4/9 进入冻结最优均值的 3%**。100 项针对性机制检查通过；无候选评分进程仍在运行。完整池的 2,613 条有效 ISA 分及 579 条明确不可评分记录保留，不等于所有方案均有分。

| 算子 | r27 | r30 | r31 | r31 所选 / 冻结最优 (µs) |
|---|---:|---:|---:|---:|
| `fused_add_rms_norm` | +2.28% | +2.28% | +2.28% | 12.004 / 11.736 |
| `fused_inv_rope_fp8_quant` | +0.30% | +15.63% | +15.63% | 32.112 / 27.772 |
| `hc_head_fused_kernel` | +56.75% | +0.17% | +0.17% | 310.335 / 309.823 |
| `mean_pooling` | +15.05% | +10.17% | +8.90% | 80.043 / 73.504 |
| `mhc_bwd` | +10.61% | +10.61% | +10.61% | 15.924 / 14.396 |
| `mhc_post` | +0.01% | +5.81% | +11.05% | 98.388 / 88.600 |
| `mhc_pre` | +17.60% | +17.60% | +17.60% | 119.348 / 101.484 |
| `rms_norm` | +0.43% | +0.43% | +0.43% | 11.296 / 11.248 |
| `rms_norm_w8a16_fp8` | +0.29% | +0.29% | +0.29% | 13.836 / 13.796 |

- r27：5/9 近优，平均 Regret 11.48%。完整 ISA 精化恢复了之前没有入围的近优候选。
- r28：只复测 r27 未达标的 4 池，其中 `hc_head_fused_kernel` 近优；不能将结果和 r27 拼成当前版本的 6/9。
- r29：只复测剩下 3 池，0/3；恢复 `mhc_bwd` 的 LLVM dword 地址匹配，但排序未修好。
- r30：同版本 4/9，平均 Regret 7.00%。r31 同版本仍 4/9，平均 7.44%，最高 17.60%。r31 没有恢复 r27 的 `fused_inv_rope_fp8_quant` 和 `mhc_post` 近优结果，不能宣称各项单调改善。

## 已证实并修复的机制错误

1. **粗粒度签名不是归约/layout conversion 的支配证明。** 这类 lowering 保留有资格在 native 层独立比较的完整池；没有用算子名、B0 优惠、经验 top-k 或固定赢家 ID。所有 r31 的失败池均已有冻结近优候选进入有效 ISA 排名；接续工作不是扩前沿。
2. **ISA 层原来有错误的时钟依赖。** 保留 native 循环退出后仍活跃的物理寄存器，校正 VCC/EXEC/SCC/carry 的读写角色；`waitcnt` 的发射占用 SALU，但等待完成依赖原 counter。LDS 的后端完成服务不覆盖 LGKM 发射服务；HBM/LDS 后端忙不等于不能发射下一条独立指令。已证必经的外层同步点可切 phase，不丢前面未等待的 VMEM 状态。
3. **LLVM 与 native 的地址识别不全。** 一层分类错把 `.f32` 当 1 字节，`mhc_bwd` 的 32 个 load 和 16 个 store 原先全部失配。还修正零行调试位置、可证的 affine OR/XOR 低位更新，以及实际发射的 bitreverse/xor-add。buffer OOB 保留发射但不增加事务；逐 wave 分析，与整幅 packet 条件匹配后才组合同宽 backing 服务。
4. **效果和局限并存。** `hc_head` 的布局具备成组满幅向量访存，r28 起选择近优；`mhc_bwd` 最优布局的 LDS 后端占用估计从 13,253 降至约 1,095 ticks/CTA，r30 分数从 40,525 降至 27,628，相对误选仍未反转。没有因修复事实就把精度记为通过。

## 尚不能定因的排序差异

- `mean_pooling`：r31 四个近优全部有 ISA 分，最佳样本待在排名之后。补齐同步切分和包条件后依然错排。分解应区分有限 phase 的前端/队列与实际 backing 服务，不能再把 w4 与 w1/w2 差异归因于近优未入围。
- `mhc_bwd`：唯一近优已可评分；过去极端的未知 bank fallback 已消除，两个布局的 HBM 服务还近似相同且占主导。保留 LLVM 与 native 叶子访问、编译 SSA mask、已完成复用之间的差额，不凭 8KiB LDS 选择方案。
- `mhc_pre`：r31 8 个近优均可评分，所选没有 LDS；近优的 LDS 版本或 shuffle 版本均有独立价格和可评分 ISA。从保存的逐指令账目看，最优/误选的 global-memory 几何包络仍相同，真实差距无法由现有包络解释。需要进一步对账合并位置的访存、动态等待与队列；没有证据给寄存器或 shuffle 增添经验惩罚。
- `mhc_post`、`fused_inv_rope_fp8_quant`：按 r27 与 r31 做回归。r31 的满包检查不等同于完整 launch 类别价格；尾波/路径混合后再查表可能丢失条件。`fused_inv_rope` 最新误选与 r27 近优的 global 请求包络相同，需单独复核不同 LDS/重排序列的实际依赖与服务，而不是撤销已经证实的 bank 地址修复来拟合时序。

## 证据

- [r31 汇总](../validation/cost-reconstruction-r31/evaluation-verified/summary.json) · [r31 逐算子](../validation/cost-reconstruction-r31/evaluation-verified/operators.json) · [r31 回收收据](../validation/cost-reconstruction-r31/evidence-receipt.json)
- [r27](../validation/cost-reconstruction-r27/evaluation-verified/summary.json) · [r28](../validation/cost-reconstruction-r28/evaluation-verified/summary.json) · [r29](../validation/cost-reconstruction-r29/evaluation-verified/summary.json) · [r30](../validation/cost-reconstruction-r30/evaluation-verified/summary.json)
- [修改前假设与反例](../validation/reduction-iteration-notes-20261119.md) · [r29 逐指令归因](../validation/reduction-r29-fact-ledger.jsonl) · [r30 逐指令归因](../validation/reduction-r30-fact-ledger.jsonl)

所有算子评分在智源私有容器运行，禁用可见 GPU。仅独立标签合并阶段访问冻结计时，未跑其他 46 池、未新增 GPU 测量或给 16-wave barrier 填价。这里只报告定向结果，不代表全 55 质量。
