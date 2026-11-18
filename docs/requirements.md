# 当前需求入口

更新：2026-11-18。用户明确以全部 55 项验收，至少 50 项所选方案在同池冻结实测最优的 3% 内；未返回计失败，B0 回退不计模型成功。先记录原因，集中修改共性机制，再测相关完整候选池；长测试约 15 分钟检查。保持简洁可维护，不以目标时间/赢家拟合价格，不做新 GPU/原语测量。

用户最新要求是停下并汇报、更新文档；当前已停止，不自动恢复。实际实现、质量与限制见 [进展报告](reconstruction-progress-20261118.md)；接续信息见 [HANDOFF/README.md](../HANDOFF/README.md)。[重构讨论 Q1–Q14](cost-model-reconstruction-discussion.md) 和 [原方案](cost-model-reconstruction-plan.md) 保留历史需求依据，其中有限分支一律停止、旧晋级合同等已被后续实现替代；当前实际合同见 [design.md](design.md)，直接用户指令优先。
