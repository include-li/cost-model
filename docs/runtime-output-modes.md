# TTGIR 评分输出

`Predictor.predict(..., output_mode="fast" | "evidence")` 只改变证据量，不改变评分依据或选择。选优使用 `ttgir-selection.v1`：`selected_candidate` 是一个可执行代表，`best_candidate_set` 保存精确并列者，`ranking` 列出同一评分域的档位。所有候选仍有按 ID 索引的 `candidate_scores`；不可评分候选的状态和理由仍在输出中。

`fast` 用于准备算子时获取紧凑结论。`evidence` 带每个调用的依赖、访存和校准证明，也可用 `diagnostics="minimal"` 只保留关键证据摘要。FlagTree 的隔离证据过程可将较大的候选记录按摘要保存在旁车文件中；请求、候选和阶段摘要必须匹配后才可读取。

对于用已校准响应窗口比较硬件工作量的完整池，`scheduling_comparison` 记录点分头名、分差和响应窗口，`ranking` 的首档是实际选择档。`candidate_scores.*.score` 始终保留名义时钟。

`jobs` 控制候选级并发，不扩大搜索预算。数据依赖导致缺证与 CPU Worker/预算失败是不同状态。有界有序执行器会在要求的分析失败时报告 `incomplete`，而不会先取部分候选的头名。
