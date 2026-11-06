# cost_model 当前交接

更新：2026-11-06。**iteration 23 已完成并回收审计：五种算子、六个代表 case、330 个候选全部评分且正常退出。四种算子的五个 case 低于 600 秒，TopK decode 仍为 876.115 秒，优化目标尚未全部完成。** 当前工作区已是未验证的 v44；本轮性能只属于冻结 v43。本次按用户要求交付文档和汇报，没有继续运行模型。

## 最新报告、结果与指纹

详细原因、各算子方案与剩余问题见 [本轮报告](../../../validation/cost-model-runtime-20261106/REPORT.md)，运行约束与证据位置见 [本轮实验交接](../../../validation/cost-model-runtime-20261106/HANDOFF/README.md)。机器可读入口为 [results.csv](../../../validation/cost-model-runtime-20261106/results.csv)、[results.json](../../../validation/cost-model-runtime-20261106/results.json)、[final-audit.json](../../../validation/cost-model-runtime-20261106/final-audit.json)。

| case | 完整候选数 | 选优秒数 | 外层秒数 | 600 秒目标 |
|---|---:|---:|---:|---|
| gdn_m45 | 39 | 31.232 | 33.158 | 达到 |
| hc_head_s09 | 51 | 103.522 | 106.102 | 达到 |
| rwkv_k4096 | 88 | 260.201 | 263.720 | 达到 |
| rwkv_k16384 | 88 | 198.805 | 201.575 | 达到 |
| prefill_full32 | 3 | 68.202 | 70.203 | 达到 |
| decode_full4 | 61 | 876.115 | 888.746 | 未达到 |

选优秒数为 worker 内完整模型调用；外层秒数包含启动、初始化、诊断收尾及退出等开销。全部六池 TTGIR scored/completed、ISA0、无未评项，完整池最优性标记为 true；所有 worker/driver exit0，队列终态 completed。这里指模型评分最优，没有新 GPU 计时证明真实最优。

冻结 iteration 23：

```text
version     ttgir-coordinate-proof-bounds-v43
code_hash   52cd5d2a76df52cf4229fb0c2405642040f22ac283a198de243812b5875aba24
config_hash 0d2f9552e11aca06c01efa3b0289ed36d7f36794473c21709f0e7856b95f05e5
```

[源码包](../../../validation/cost-model-runtime-20261106/iteration-23-overlay.tar.gz) 与 [241 文件 SHA 清单](../../../validation/cost-model-runtime-20261106/iteration-23-source-sha256.json) 对应远端快照。14 模块、170 项集中检查通过，runner 7.157 秒、gate 外层 7.474 秒；**仅代表冻结 v43**。72 文件证据回收 SHA 全通过，见 [回收审计](../../../validation/cost-model-runtime-20261106/iteration-23-collection-audit.json) 和 [完整证据](../../../validation/cost-model-runtime-20261106/iteration-23-final-evidence/)。

原始 request 与 scores 已独立核对：330 个候选恰好覆盖一次，保留全部 stage occurrence；与 iteration 20 相比，全部 score/witness_scores 逐值 0 差异，六池选中候选相同，见 [比较文件](../../../validation/cost-model-runtime-20261106/iteration-20-to-23-score-comparison.json)。该比较不代表与原始旧模型或 GPU 标签一致。

## 当前工作区：v44，未验证

当前 VERSION 为 `ttgir-geometry-activity-pass-v44`，Python 内容 code hash 为 `e83d72e8aafaf9a389252b93de756c1337c2acaed7e7bc9e9b92e5bd7e6d178a`。相对冻结有以下变化：

- `src/cost_model_mix/models/ttgir/geometry.py` 合并 wave/phase32/offset_min 扫描，保留特殊 wave 与短 active 列表行为。
- 同目录 `mask_templates.py` 合并整波/半波的期望 cache-line 统计；`predicate_estimates.py` 新增仅求概率的 activity 路径，混合未知 boolean 仍保留事件身份；`runtime_atomics.py` 改用 activity 计数；`ttgir_model.py` 更新版本。
- `tests/reference_ttgir/test_runtime_data_facts.py`、`test_ttgir_fact_reuse.py` 已增加相应检查，尚未运行。

[逐文件 SHA 与差异清单](../../../validation/cost-model-runtime-20261106/workspace-v44-unvalidated.json) 共 5 个代码文件、2 个测试文件。v44 没有正确性或性能结论，不得沿用 v43 的通过结果。packet 几何寄存器 union 的新路径尚未实现。

v43 本轮也只运行了 fast，**尚未做同快照 fast/evidence 一致性验证**；不得用 2026-11-01 的旧结果补足。尚未重新评估新模型的 GPU 选优精度，未重跑 671 池矩阵。

## 已实现机制与正确性边界

- **循环与未知数据分开处理。** 已知 trip/规模保留；首/中/末循环摘要在 2% 资源变化容差内使用 recurrence/resource/publication 包络，变化过大仍拒绝摘要。只有真实不可见运行时数据/规模才可使用显式 prior，普通缺失 formal 不猜。runtime 数据由 SSA/回边识别。
- **尽量在 TTGIR 完成。** 全池均评分、可比且含运行时估计时，使用保留 backend witnesses 的最大成本包络，避免 ISA 重复分析相同不可见输入。GDN/hc_head 本轮保持已有完整池模型证据选择路径，RWKV/TopK 使用显式 runtime-estimate 策略。未评分候选不被忽略。
- **结构化值与纯编译证明复用。** 不展开 payload 数值 DAG，保留已知整数、范围/同余、affine/view/broadcast、变量关系及已知 mask。`fact_axes` 区分数值坐标与证明坐标。静态需求使用显式栈；GF(2) owner 投影、寄存器组需求、坐标反解仅复用纯几何事实。共享 symbolic 图在把 block/loop formal 设为 opaque 边界后先证明无环，同名跨 scope formal 保留 UID。
- **访存缓存保留完整上下文。** 请求级有界缓存使用完整依赖 SSA 切片、opcode/attrs/类型、共享编码、formal/已知绑定、未知变量 incidence、runtime/编译 mask、真实 ownership、target/waves、策略和校准。纯 layout conversion 可去除，无关 SSA 编号不破坏命中。命中时重绑 allocation base 和合法绝对地址平移，不复用旧 memory identity。不可见 load/非线性节点按 evaluator frame 与 SSA incidence 识别；未知 carried tensor 未获可用绑定时拒绝复用。
- **机制与执行时序分开。** 按完整物理类型/layout/target/waves/calibration/combiner 复用 conversion、cumsum、barrier、reduction。packet topology 命中后重绑当前别名、RAW、seed、输入就绪和 issue/wave/memory/control clocks，不缓存执行时间。请求结束清理共享状态。
- **谓词保持相关性。** 每 SSA/frame 编译一次，保留参考解释器。整数事实先于 unavailable；全坐标 literal proof 失败且确为 runtime data 后，才能压缩为概率与 SSA/view/broadcast 事件类。boolean 组合、已知 mask、编译域分开约束。`no_coordinate_bounds` 仅证明上下界在编译事实格中不可用，仍保留同余；signed-order 失败证明不放松 unsigned/eq/ne 语义。
- **原子先验有入口约束。** 只有成功生成显式 routing summary 的计划可进入相应缓存，域、allocation、owner、wave、活动计数、return-used、校准等入键。独立测量 routing anchor 仅用于显式 prior，不放松严格 cohort 证书。
- **补齐真实下降机制。** TLE exclusive-cumsum 对应官方三条下降路径，gpu.barrier 显式发布，窄 conversion/reduction LDS 使用 b8/b16/u8/u16 等对应机制，ub.poison 无定义指令成本但值仍 unknown。[源码身份](../../../validation/cost-model-runtime-20261106/iteration-02-collected/upstream-source-identity.json) 和 [reduction 身份](../../../validation/cost-model-runtime-20261106/reduction-source-identity.json) 保留只读核对。官方本地 worktree 元数据异常未修复，以实际源码 SHA 为准。
- **Native 路径。** 已有 LDS liveness slice、稀疏 reaching-payload meet、增量传播、uniform lane、重复操作数及最后使用释放；借用 TTGIR guidance 要求完整 source/kind/width 覆盖。此次六池全部留在 TTGIR，ISA0 不能作为 Native 全面性能验证。

## 剩余问题与已知运行故障边界

decode 全池仍需减少约 31.5% 的选优时间才到 600 秒。已有 v43 单候选函数级诊断约 2516 万次调用：memory 累计 11.618 秒，packet dependencies 5.664 秒，predicate estimate 4.491 秒，integer facts 2.951 秒；geometry 0.410 秒、expected_lines 0.239 秒。累计时间相互包含，不能相加或直接外推全池。主证据指向访存/谓词与依赖解析，见 [诊断摘要](../../../validation/cost-model-runtime-20261106/decode-profile-summary.json)。v44 是否显著改善仍未知。

iteration 20 虽已导出六池 330 条评分，但 decode 清理期被 SIGUSR1 终止（-10），队列 execution_failed，不能称为干净完成。工具随后先设 SIGUSR1 为 ignore 再注册 faulthandler，避免 unregister 后迟到采样信号杀死 worker。21 的 decode 855.581 秒、prefill 67.771 秒均 exit0；其余队列已停止并有记录。23 六池均正常返回，但不能凭单次 876.115 秒断言比 21 更快。14 的 SIGSEGV(-11) 根因不由该信号修复证明。旧迭代诊断保留在实验目录，不恢复旧队列。

## 当前用户要求与操作约束

- 目标是优化 GDN、hc_head、RWKV、TopK decode/prefill 的完整池选优，优先每 case 低于 600 秒；先不考虑并行化、不删候选。每 case 外层最多 1800 秒，超时停止并重新分析。
- 用户要求深入分析、积累实质代码修改后才集中验证代表 case，不得小改即测。本次要求为更新文档并汇报，不自动启动 v44 验证或恢复队列。
- 本地阅读/修改/整理证据；实际运行与测试在智源。实际编译器代码只改 `compiler/flagtree-layout`；原始输入/校准、官方编译器只读，Git 只读，不用子 Agent，不操作其他任务。
- 证据根 `/home/li/dcu/compiler/validation/cost-model-runtime-20261106/`；SSH `/home/li/dcu/random-layout/attn/tools/ssh_attn.py`；容器 `tle-dev-lihaide-20261023`；Python `/work/upstream/venv/bin/python`。本轮快照 `/work/cost-model-runtime-20261106/iteration-23/`，原始输入 `/work/random-layout-cost-model-20261105/`，宿主前缀 `/root/lihaide/tle-dev/`。
- 所有本轮进程已有终态；不用残留 active.json/PID/watcher 会话重启。本地只读审计入口为 [audit_iteration23.py](../../../validation/cost-model-runtime-20261106/audit_iteration23.py)，不导入/执行模型。旧 `/tmp/audit_cost_model_final.py` 要求当前不存在的 evidence 和工作区等于冻结，不适用于本轮。

## 模型 API 与编译器集成

仍为 FlagTree 的源码子模块和同一 Predictor，保留 mix/ttgir-only/isa-only，不改原语 CSV，不用候选 GPU 计时选优。`predict(..., output_mode='fast'|'evidence')`：独立 API/CLI 和显式 adapter 默认 evidence，自动编译器搜索默认 fast。fast 保留选择、覆盖和强身份；完整 evidence 可经 v1/v2 loader 恢复。

TTGIR 默认预算 180 秒，可由 CLI `--ttgir-timeout`、adapter 或 `HCU_LAYOUT_TTGIR_TIMEOUT` 覆盖。输出模式和预算绑定 prepared/live operator 生命周期，超时/执行错误不做否定缓存；代码、配置或校准改变后重启进程。请求级 stage store、single-flight 和常驻校准服务保留精确 caller/内容哈希、原调用次数及求和顺序；既有 scorer≤8 上限不代表本轮用了并行评分。详细 API 与复用边界见 [runtime-output-modes.md](../docs/runtime-output-modes.md)。

## 历史独立选优评估：2026-11-05

原评估采用 21 算子各 1 个代表 case、每池 fast/evidence 各 1 次，共 42 调用，600 秒外层看门狗。其他 59 个已测 case 单列，总计 80 个；没有完成原 671 池矩阵，没有新增 GPU 计时。

主结果为 3% 近优 8/21（38.10%，超时保留分母），返回 16/21；返回池中近优 8/16（50%），严格 Top-1 为 4/21。五个代表池两模式均超时；其余 16 对全部逐值评分/选择一致。已返回首次选优中位 86.300 秒，初始化中位 0.583 秒。该冻结 code hash 为 `1c5ff75182e9fad3b2b9748734238643a2f5034f31ef2262818aea4a1c06b1a4`，config hash 为 `2ee3d6c3555d90f887df6dbe98baf06524c06cf824707e12061a1c9e880d3a68`；**不代表 v43/v44 精度**。

入口：[实验交接](../../../validation/random-layout-cost-model-20261105/HANDOFF/README.md)、[原报告](../../../validation/random-layout-cost-model-20261105/REPORT.md)、[全部 80 case 明细](../../../validation/random-layout-cost-model-20261105/OPERATOR_CASE_DETAILS.md)、[CSV](../../../validation/random-layout-cost-model-20261105/all-tested-case-details.csv)、[实际 layout 编码与源码 JSON](../../../validation/random-layout-cost-model-20261105/all-tested-case-details.json)。原始结果与标签保持原样。

## 旧运行效率与输出模式验证：2026-11-01

以下仅适用于旧独立快照，不作本轮 v43/v44 验收：

- CPU 本任务 841 项通过（模型 596 + 隔离规则基线集成 245）；8 固定 case 冷编译/GPU 数值通过，另一个修复后 conv 冷 case 通过，Marlin 完整 8-call。
- 8 个完整真实候选池 fast/evidence 共 16 调用通过，1064 条 score/witness 逐值一致；code hash 为 `1c5ff75182e9fad3b2b9748734238643a2f5034f31ef2262818aea4a1c06b1a4`。
- 首轮 8 例编译准备 3324.511→2026.221 秒；conv 第二轮冷测 128.870 秒不能混入首轮总数。MV 84 个 TTGIR 完成，ISA43→0；不外推所有算子或 shape。

[旧最终报告](../../../validation/layout-fast-evidence-20261101/FINAL-REPORT.md)、[旧汇总](../../../validation/layout-fast-evidence-20261101/FINAL-SUMMARY.json)、[旧回收证据](../../../validation/layout-fast-evidence-20261101/remote-evidence-final/) 为权威。远端旧快照 `/work/layout-fast-evidence-20261101/runtime-final/src`，native SHA 为 `2908d34eb67adda9f0df81fc18982a9edba17ad9121fbb90f3063fa18b4dc5d8`，本次未覆盖部署。20261031 compile-speed 报告也仅作历史基线。
