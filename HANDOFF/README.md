# Cost Model 当前交接

更新：2026-11-09。第四轮（`ttgir-bw1000-r4`）完成 asm 级根因分析 → 8 项机制修复 → 机制检查 → 九池完整重判；随后 **ISA 调度预算修复（`isa-scheduling-budget-fix`）**：定位并修复了 ISA 精化在掩码展开类候选上的指数状态空间爆炸（`scheduling.py:run()` 预算不覆盖 O(F²) 支配比较；`MAX_RETAINED_STATES=128` 与比较预留补全边界），并判定"驱动内 ISA 分数漂移"为合法差异（旧探针代码过期；新鲜进程与驱动逐位一致，无跨候选污染）。修复后 777 项机制检查通过、qwen ISA 前沿 25/25 全覆盖、九池累计判断 3201.7→1243.7 秒、其余 8 池结果逐位不变。**mean 13.87%、qwen 26.50%（原 9.21%，新序如实报告）、head 5.30% 三池仍未达标**，其精确机制缺口见 [ACTIVE_OPTIMIZATION](ACTIVE_OPTIMIZATION.md) 第 3 节（qwen 剩余缺口 = linear 家族 ISA/TTGIR 计数偏差）。

- [当前实现、结果和三个未达标池的精确缺口](ACTIVE_OPTIMIZATION.md)
- [当前有效要求](requirements.md)
- [ISA 调度预算修复报告（最新）](../../reports/isa-scheduling-budget-fix-20261109/REPORT.md)
- [第四轮完整报告](../../reports/ttgir-bw1000-r4-20261109/REPORT.md)
- [第三轮报告（历史）](../../reports/ttgir-bw1000-20261109/REPORT.md)
- [结构说明](../docs/design.md)

默认独立原语根仍为 `data/microbench/gfx936-zhiyuan-20261026`，测量和原始配置字节未修改。没有新 GPU 测速，没有候选/算子修改；Git 只读、无 LLVM 初始化、无子 Agent。远端本任务 driver 已终态（isa-fix epoch completed，driver.exit=0）；第四轮三轮运行与过期 probe 目录保留。旧 78 池任务没有恢复。

## 分层选择协议已合并（2026-11-12）

用户授权将 `modular` 合并到父仓库 `layout`。本子模块已快进到 `21eae1675a95fdd7aff9a260ea0cd28d76b880a5`：有效 TTGIR 赢家不会因 ISA 精化未完成而进入 unjudged，跨层失败保留在 `candidate_dispositions.eligibility_reasons`，fast/evidence 均保留状态和原因，编译器仍严格校验可选性。

父仓库合并提交 `173ef7bfc`；本副本原有 memory_geometry、ISA scheduling、native_ranking 测试修改均保留为原有工作区修改，没有被纳入模型协议提交。合并后智源 CPU 回归 145 项全部通过，其中含上述 native 修复的 24 项检查；无新 GPU 测速。完整状态与证据见 [layout 协议交接](../../HANDOFF/SELECTION_PROTOCOL.md)。
