# Cost Model 当前交接

更新：2026-11-07。用户要求的结构整理和 21 算子代表 case 选优已完成。当前版本 `ttgir-request-facts-and-reuse-v45`，最终证据为 `cost-model-structure-20261107/iteration-04`。735 项集中检查通过；21 个完整冻结池、1287 个候选均正常完成选优，0 超时、0 执行失败、0 未评候选。最长 decode 外层 816.963 秒，低于本次 1200 秒上限。

[最终报告](../../../validation/cost-model-structure-20261107/REPORT.md)、[CSV](../../../validation/cost-model-structure-20261107/results.csv)、[JSON](../../../validation/cost-model-structure-20261107/results.json)、[最终审计](../../../validation/cost-model-structure-20261107/final-evidence/final-audit.json)、[本地回收审计](../../../validation/cost-model-structure-20261107/collection-audit.json)。JSON 保留输入实例、全部 best set/并列标记、nominal/witness/实际决策成本、模型身份和本地布局文件定位。

当前冻结身份：

```text
code_hash   c403f3fb5b4c9fede85b9a21974fdec03b014cb6ed8de46e9f2da835bf83341f
config_hash 322f64d349aaf3adb637c54ace67b91c76f926ca8fa72373f411dc60fb50f4a0
```

源码与测试 304 文件清单、源码包见验证目录 `iteration-04-source-sha256.json` / `iteration-04-source.tar.gz`；`before-source.tar.gz` 保留开始时相关实现。1836 份证据文件的回收 SHA 全通过，22 份选中 TTGIR 和 130 份选中工件已在 `final-evidence/selected-artifacts/` 回收。原始输入和校准仍保持只读。

本轮结构职责已明确：

| 位置 | 职责与边界 |
|---|---|
| `execution.py` / 编译器 `model_worker.py` | `RequestAnalysisSession` 管理三类请求缓存；输出模式独立。任务间激活同一会话，每次请求使用新 token，同路径也重建；失败清理。 |
| `models/ttgir/analysis_context.py` | `ProgramFacts` 持有静态证明与身份，`FrameFacts` 按 bindings/sizes/epoch/pid/grid/symbolic 版本统一失效。 |
| `models/ttgir/plan_reuse.py` | 归拢复用资格、优先级、缓存管理和模板物化；硬件模块负责定价和 issue scope，调度每次重新计算。 |
| `address_forms.py` / `runtime_geometry.py` | 统一地址平移表示，保留精确证明与 prior 的域及准入证书。 |
| `coordinate_maps.py` / `predicate_reference.py` | 预编译 view 投影；保留 compiled/event/activity 专门路径和独立参考回退。 |
| `models/memory_geometry.py` | TTGIR/Native 共用 wave/phase32 精确扫描，保留各自 IR/atomic/debug 附加事实。 |
| `decision_facts.py` / `scoring.py` / `selection.py` | 独立聚合 `analysis_semantics`、DPP 资格及估计假设；兼容旧 kind；修复结构化地址估计名称漏识别和来源位置覆盖。 |

精确机制、整数证明和 packet 复用不再由循环采样/数据先验开关控制。硬件下降分支、完整物理布局 key、canonical writer、未知事件相关性、精确循环/采样回退及 single-witness 低开销路径保留。没有新增算子/布局赢家查表，没有修改原语 CSV、未知数据 prior 参数或成本公式。源码部署允许已声明模块的合法 bytecode sidecar 探测，未知文件仍受 read guard 约束。

验证为 unit 179、integration 8、native 105、reference_ttgir 412、编译器相关集成 31，共 735 项。GDN/RWKV 各两候选和一个真实 decode 候选通过单 scorer fast/evidence 分数、全部 witnesses 及选择一致性。正式 21 池仅运行一次 fast：1287 次 TTGIR 请求中 1165 有效评分，122 个层内不可评分结果保留；137 次 ISA 评分完成，全池选择均有模型证据。不能把层内不适用当执行失败，也不能把全池模型最优称为 GPU 实测最优。

与冻结 v43 重叠的 GDN、hc_head、RWKV sparsity、decode、prefill 共 242 个候选，nominal/witness 分数逐值零差异；5 池选中候选也相同。该比较支持既有数值机制得到保留；v43 为直接 API，本轮为编译器单 scorer worker，历史时间不作为同入口重复 A/B。当前正式矩阵未新增 GPU 计时，未覆盖所有 shape 或 671 个历史池。

代表池延续 2026-11-05 的冻结输入，GDN 使用 chain，mean_pooling 使用 forward。每池候选全部保留。最慢 decode worker 815.543 秒、外层 816.963 秒；其余全部外层低于 255 秒。外层总计 2160.349 秒，中位 67.006 秒。两个池存在并列最佳，交付保留完整 best set 和执行代表。

远端根 `/work/cost-model-structure-20261107/iteration-04`，宿主 `/root/lihaide/tle-dev/cost-model-structure-20261107/iteration-04`；容器 `tle-dev-lihaide-20261023`，Python `/work/upstream/venv/bin/python`。SSH 配置 `/home/li/dcu/flagos/tle-dev/ssh_config`，凭据仅在 flagos/LOGIN.md，不能输出密码或关闭其他任务的连接。代码/配置/校准变化后重启模型进程。复现需新建私有 epoch，不能覆盖当前冻结源码、结果或原始池。评估工具和逐项 1200 秒进程组看门狗已随验证目录保存，失败项会记录并继续后续项。

本次所有评分进程均已退出，driver exit0，队列终态 completed；不要按旧 active.json/PID 重新启动。较早 iteration-02 是中断诊断，不计正式矩阵。当前没有用户授权的新待办。后续继续遵循：实际代码只在 flagtree-layout 修改；本地阅读/编辑/整理证据，实际运行与测试在智源；不执行 Git 写操作、不初始化 LLVM、不改官方安装/原始输入/校准；集中修改后定向验证，日志完整保存并记录原退出码。

候选构建侧有独立 v25 工作，见主仓库 [CANDIDATE_OPTIMIZATION.md](../../HANDOFF/CANDIDATE_OPTIMIZATION.md)。本轮只验收 Cost Model 和评分 worker，候选数量/构建性能及其 native 变更使用其独立验收口径。[结构说明](../docs/design.md)、[源码入口](../docs/source-map.md)、[输出与复用 API](../docs/runtime-output-modes.md) 已同步。
