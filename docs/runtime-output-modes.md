# 原生 Layout 评分：快速输出、完整证据与运行复用

更新：2026-11-09。当前实现 `ttgir-structural-contracts-v50`。最新 756 项机制检查通过，78 池回归仅完成 2 池，已按用户要求停止；没有当前版本的完整质量或 GPU 计时结论。当前状态见 [HANDOFF](../HANDOFF/README.md)，已有证据见 [验证目录说明](../../../validation/cost-model-structural-20261108/README.md)。

## 显式运行时分析策略

发布配置 `prediction.runtime_analysis` 当前仅接受四个布尔字段：

```json
{
  "runtime_data_estimates": true,
  "sample_loop_geometry": true,
  "nonlinear_runtime_value_atoms": true,
  "allow_unknown_iteration_fallback": true
}
```

`runtime_data_estimates` 保留历史名称，普通不可见数据按可行范围处理，不赋予概率。`sample_loop_geometry` 控制可证明的 affine/congruence 迭代类摘要，使用准确类基数；它不再表示首/中/末取样或 2% 变化容差。`nonlinear_runtime_value_atoms` 保留不覆盖精确整数事实的结构原子。

`allow_unknown_iteration_fallback` 只有在请求协调层对同源循环分别核查 TTGIR 和 ISA、确认两层均无法确定次数且依赖不可见 runtime payload 时才允许迭代估算。普通未知参数、缺工件或预算耗尽不直接获得例外权限。TTGIR 评分不读取候选 ISA 成本或资源。

旧字段 `unknown_predicate_probability`、`loop_exact_iterations`、`loop_cost_tolerance`、`prefer_ttgir_runtime_estimates` 已移除，配置校验会拒绝它们。运行时估算不再屏蔽 backend witnesses 或 ISA 精化。

`analysis_semantics` 独立保留 `runtime_data_estimates`、`runtime_data_bounds`、`loop_phase_summaries` 和 `backend_uncertainty`。`DecisionFacts` 在分析阶段聚合这些字段，fast/evidence 使用相同事实和选择规则；诊断裁剪不决定是否晋级 ISA。

未知谓词保留 SSA/view/broadcast 相关性及反条件；未知 LDS bank、原子和共同地址平移保留结构或独立测量条件的范围。TTGIR 到 native 的访存指导要求 source/kind/width 匹配；单个已知循环帧还需共享 SSA 几何不变性证明，覆盖不足使用 LLVM 分析。模型结果不表示已知真实 payload 或 GPU 实测最优。

## 直接模型 API / CLI

```python
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

config = prediction_config()
config['analysis_timeouts_by_layer']['ttgir'] = 180
predictor = Predictor(config)

fast = predictor.predict(request, mode='mix', output_mode='fast')
# selected_candidate, selected_layout_identity, selected_score,
# best_candidate_set, selection_layer, calls, analysis_counts,
# unjudged_layouts, code/config/request identities

full = predictor.predict(request, mode='mix', output_mode='evidence')
# 与原 API 兼容：candidate_scores 中有完整 stage / geometry / lookups。
```

直接 API 和 CLI 默认 `evidence`，保留旧调用者预期。`diagnostics='minimal'` 仍是旧有的结果压缩选项，不等同于避免构造/输出证据的 fast 执行路径。

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST.json \
  --output FAST.json --mode mix --output-mode fast --ttgir-timeout 180
```

`selected_layout_identity` 是请求声明的布局身份，不是模型臆造的新布局。用 `selected_candidate` 回查原请求即可获取其 kernel TTGIR/caller 工件。编译器返回的 WinnerBundle 则包含每个 callsite 的选中工件目录，目录中保留 `plan.json`、`final.ttgir`、ABI 与来源证明。

## 编译器集成

编译器自动搜索默认 `fast`：只发布选中代表、最优集合、评分/覆盖摘要和强身份；不写每候选完整模型证据。编译所需的候选/选中 IR、ABI、哈希清单不属于可随意删除的模型诊断，仍按原编译流程保留。

```bash
export HCU_LAYOUT_OUTPUT_MODE=fast       # 或 evidence
export HCU_LAYOUT_TTGIR_TIMEOUT=180      # 默认；本轮回归固定为 180 秒
```

或显式构造：

```python
OperatorModelAdapter(output_mode='evidence', ttgir_timeout=180, model_jobs=1)
```

显式 adapter 默认 evidence 以兼容旧有工具；自动 OperatorSearch 才默认 fast。输出模式与 timeout 都绑定 prepared-selection 缓存身份；对已准备 operator 修改这些环境参数会要求重新 prepare，不能静默复用旧预算/旧输出模式的选择。

TTGIR 默认预算为 180 秒，同一候选的 backend/resource witnesses 共用候选层预算，外层整个搜索 deadline 仍生效。本轮整池预算固定为 1200 秒。源码已证明不适用的 TTGIR 不会因为增大预算而变得适用；这类候选以及真正未完成/有歧义的候选，仍按原规则进入 ISA。超时与执行错误不作为可复用的否定结论缓存。

## 完整证据格式

编译器 worker 的 evidence 模式使用 `hcu-independent-score-evidence.v2`：

- 候选记录保留全部原始字段；完整 stage 按精确内容身份只写一次。
- 每个 stage occurrence 仍存在并按原 caller 顺序求和，不把重复调用当成零次调用。
- 摘要中的 `compiler_evidence` 绑定候选/层、请求、代码、配置、压缩文件哈希。
- stage reference 绑定精确 stage key、独立文件哈希与完整原始 stage。
- 旧 v1 文件继续可读；不要手动忽略引用中的哈希。

```python
from triton.backends.hcu.layout_search.score_evidence import load_score

row = prediction['candidate_scores'][layer][candidate_id]
full_row = load_score(row, candidate_id=candidate_id, layer=layer,
                      request_hash=prediction['request_hash'])
```

`full_row` 无损恢复原来的 JSON 形式记录。fast 模式没有这份完整证据，不能把 fast JSON 当作完整审计档案；需要时从冻结请求用 evidence 模式重放。

## 复用与取消边界

`RequestAnalysisSession` 管理请求内 mechanism/memory/packet 缓存，`output_scope()` 只管理输出。直接 API 由整个 predict 拥有会话；编译器 scorer 的同请求任务激活同一会话。每次请求都有新 token，同路径的后续请求也重新加载并清理；异常和超时清除部分事实。会话及 ProgramFacts/FrameFacts 的详细边界见 [结构说明](design.md)。精确机制和证明复用由其证明条件控制。

- SSA frame 绑定完整参数、pid/grid、epoch 和 carried bindings；地址平移复用须有 mask、整数范围、对齐与64字节相位证明。不跨不明 SSA 周期共享近似值。
- 循环分析保留动态 issue、RAW 和 memory visibility。摘要依据可证明的 affine/congruence 类及其准确基数，显式计算 recurrence/resource/publication 约束；不以少数帧相近代替不变性证明。不能证明摘要时保留完整传递或机制缺口，不能把首轮零工作复制为整个循环。
- 精确 frame 复用只对可能有第二 witness 的程序启用；逐坐标的额外全局缓存默认关闭，避免比局部 evaluator cache 更贵。
- Native CFG 复用结构但重新绑定当前 instruction/loop weights；LLVM 静态事实与保守 LDS reaching-payload 闭包可复用；整数表达式身份/哈希不改变原数值语义；opaque interning 保留旧表达式精确表示，不能把 `1`/`1.0`、正负零或有理数表示误合并。
- fast 的 native 分析保留用于数值计算的不可变原语价格，不为每条指令复制完整解释记录；evidence 输出仍保留完整价表来源。
- CPU service 常驻校准，进程内串行处理请求；一个编译器进程至多一个活动 scorer pool、最多8个scorer。跨请求清理模型状态、stage store 不跨请求复用。单线程 Linux service 可 fork 共享只读校准；不满足条件时使用 spawn。
- 请求内跨进程 stage store 有单项/总容量上限；同一精确 stage single-flight。每候选的 caller、闭包和实际文件哈希验证在缓存命中前仍执行。
- deadline/取消会销毁整个模型进程组，不只终止协调器。代码/配置/校准身份变化后须重启模型/编译进程，不能把活动进程变成混合版本。

## 性能与正确性解释

模型分数是候选池内的相对硬件成本，不是 GPU 实测 elapsed time；数值检查通过也不等于候选池内实测最快。

消除 TTGIR 超时可能让原本没有分数的候选变得可评分，进而改变最终选择，即使价表和公式不变。验收应检查新覆盖、共同有效分数、全部 witnesses、数值正确性和两种输出模式的一致性，而不是强迫保留旧的超时/ISA 路由结果。

当前实现、部分验证及停止状态以 [当前交接](../HANDOFF/README.md) 和 [本轮证据说明](../../../validation/cost-model-structural-20261108/README.md) 为准。本轮没有完整验收报告；历史结果保留其各自日期、快照和机器边界。文中的 API/命令是使用说明，不表示当前授权恢复验证。
