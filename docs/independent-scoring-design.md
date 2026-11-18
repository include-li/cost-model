# 原生多候选评分与选优：当前契约

> 历史契约（2026-11-09）。当前默认实现、分层失败规则和验收口径已由 [2026-11-17 重构报告](reconstruction-results-20261117.md) 及 [当前结构](design.md) 取代；以下不作为本轮运行要求。

更新：2026-11-09。当前实现 `ttgir-structural-contracts-v50`，继续使用唯一 native-ranking.v1 机制。756 项机制检查通过；完整回归只完成 2/78 池，已按用户要求停止。当前证据及授权见 [HANDOFF](../HANDOFF/README.md)，结构见 [design.md](design.md)。

- 请求可包含同一实例的一个或任意 k 个不同 layout；ID 与工件身份唯一。完整执行方案包括必要预处理、中间 kernel 与后处理。
- 每候选在固定层独立评分。成本依据独立原语、依赖、地址、布局和资源；有限 launch 使用驻留 CTA 阶段日历。模型分数不承诺准确绝对 GPU 耗时。
- 未知数据以可行范围及显式不确定性保留，不设置谓词概率、随机 bank residue、路由分布或利用率权重。迭代估算仅在两层对同源循环均未知并满足读取和 runtime 依赖证明时允许。
- TTGIR 的可行最优前沿与未判定候选按分层规则进入 ISA；必要时沿 TTGIR 后继层补入候选。两层分数不混排，backend witnesses 不因运行时估算开关被跳过。
- 最终并列保留证据支持的候选，以中性 layout identity/ID 选择稳定执行代表。未知与并列分开，未判定和缺证据不能被描述为全池已证最优。
- 未定价的公共 stage 或 launch 偏移必须有相同公共工作合同，不能凭缺失成本制造胜者。完整输入、代码、配置、校准及本 stage 迭代合同绑定复用身份。
- 模型缺口、粗控制上界、backend 歧义、执行失败和超时分别披露；超时不是模型证明。预测入口不读取算子实测性能或冻结标签。

公开入口为 `cost_model_mix.api.Predictor`，`ranking_api.RankingPredictor` 是同一类的别名。`selection_strategy=independent-score` 与 `independent_score_policy=native-ranking` 是固定身份字段；`diagnostics=full|minimal` 和 `output_mode=fast|evidence` 改变输出范围。旧双 layout 比较器及策略切换不恢复。

本轮原验收口径是 78 个可信冻结池：77 个多候选池作质量分母，1 个单候选池单列，另披露 5 个缺可信输入的入口。3%近优按实际返回代表的冻结 GPU 中位时间计算，同时报告严格 Top-1、1%/5%、regret、返回/未判定及 best set；不得在 best set 中按标签另选赢家，也不得移除未返回或未评分池来提高指标。

历史保存版、2026-10-30 提速结果及 v49 完整回归均使用各自冻结身份，不是 v50 的质量结果。当前没有继续验证的执行任务，也没有完整 v50 准确率结论。
