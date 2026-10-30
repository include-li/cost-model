# 原生多候选评分与选优：当前契约

Q1–Q18 已确认并实施；当前仍是唯一 native-ranking.v1 机制，2026-10-30 已加入首次选优提速。保存版 `native-ranking-v1-20261026-89p0243` 是不可变历史基线，不是本轮源码身份。2026-10-26 用户最新指令删除原双 Layout 版本，已取代此前“保留旧默认/策略开关/strict-complete”的兼容约定。当前实现与证据见 `../HANDOFF/README.md`，架构见 `design.md`。

- 请求包含同一实例的一个或任意 k 个不同 Layout；ID 与工件身份唯一，没有旧五候选上限。完整执行方案可以包含必要预处理、中间 kernel 与后处理，不能以主 kernel 冒充完整方案。
- 每个候选在固定层独立评分。成本来自原语校准、依赖、资源、occupancy 和流式公式，不来自对手差分、不引入经验混合权重，也不承诺精确绝对耗时。
- TTGIR 最佳集合 W 与未判断集合 U 全部晋级 ISA；若 W 在 ISA 全部失败，才按 TTGIR 排名逐层补入后继候选。每候选每层最多一次分析，不能恢复全 pair。
- 最终并列保留全部证据支持的候选，按中性 layout identity / ID 选择稳定执行代表。未知与并列分开，不把可判断子集最优宣称为全池已证最优。
- 两层分数不混排。未定价的公共阶段或 launch 偏移必须有相同公共工作契约，不能凭缺失成本制造胜者。
- 主评估是 macro 全池 3% 近优成功率，另报返回率、严格命中和相对损失；不因无法评分或未晋级而移除合法实测候选。3% 是评估容差，不是预测器可读取的门控标签。
- 原生循环/CFG 近似、缺价/缺工件、后端见证、执行失败与超时分别披露。不得用执行超时伪造模型证据不足。
- 预测入口不读取算子实测性能；候选准备可性能知情，但必须标注，不能宣称盲测。

公开入口：`cost_model_mix.api.Predictor`；保存版入口 `cost_model_mix.ranking_api.RankingPredictor` 仅为同一类的别名。`selection_strategy=independent-score` 和 `independent_score_policy=native-ranking` 只是固定身份字段，不提供另一模型分支。旧比较基线只读已有冻结 JSON，不支持重新生成。

## 2026-10-30 当前补充

`Predictor.predict` 新增 keyword-only `diagnostics="full"|"minimal"`，只是输出级别；原模式/独立评分语义与唯一入口不变。质量/设备授权以 `../HANDOFF/requirements.md` 为准：本轮最低成功率为同池保存版的 95%，并保持返回率与 P95/最大损失保护；不能用旧 90% 或“不低于旧 Pair”文字替换本轮合同。完整新 live 结果与非零准确率代价必须同时披露。
