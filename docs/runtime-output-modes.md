# 原生 Layout 评分：快速输出、完整证据与运行复用

更新：2026-11-07。当前 v45 已完成结构整理、735 项集中检查，以及 GDN/RWKV/decode 三组单 scorer fast/evidence 对照。正式 21 个完整代表池共 1287 个候选，均使用 fast、单 scorer、逐算子串行运行并正常退出；最长 decode 外层 816.963 秒，没有触发 1200 秒限制。完整数据见 [当前报告](../../../validation/cost-model-structure-20261107/REPORT.md) 与 [交接](../HANDOFF/README.md)。本轮正式矩阵不是全 21 池的双模式重放，也没有新增 GPU 计时。

## 显式运行时分析策略

发布配置中的 `prediction.runtime_analysis`，普通模型对象或不含该配置的显式Predictor配置仍可使用严格路径：

```json
{
  "runtime_data_estimates": true,
  "unknown_predicate_probability": 0.5,
  "sample_loop_geometry": true,
  "loop_exact_iterations": 3,
  "loop_cost_tolerance": 0.02,
  "prefer_ttgir_runtime_estimates": true,
  "nonlinear_runtime_value_atoms": true
}
```

运行时数据依赖由SSA和循环回边计算，不把缺失的普通参数或不支持的静态操作当成数据先验。已知尺寸保持真实计数；运行时未知循环上界使用caller尺寸、TTGIR算术和显式cap建立区间估计。不可观测谓词使用显式概率先验，并保留SSA view/broadcast相关性；未知非线性数据用坐标类别原子表示，编译器已证明的精确整数事实不被覆盖。未知路由的LDS add原子保留编码owner/request数量，以独立测量cohort作路由和服务量拟合，不读取输入payload或算子性能记录。

`prefer_ttgir_runtime_estimates`只有在全部候选均已完成TTGIR评分、具有同一可比域且包含运行时数据估计时才生效：在TTGIR按保留backend witnesses的最大成本选择，返回`runtime_estimate_policy`和`selection_cost`。这避免ISA对同一不可观测输入重新作庞大分析。其他未知/不支持工作保持原来的ISA分层处理；不把部分评分作为完整候选池的最优结果。

机器字段 `analysis_semantics` 独立记录 runtime-data estimate 与 loop summary；选择器读取明确语义，旧 kind 名称只在兼容边界解释。

此时`selected_score`仍包含原始nominal和witness分数，`selection_cost`说明实际决策用的保守包络。fast和evidence使用同一策略；`analysis_approximations`保留假设及出现次数。模型内完整选优不等于已知真实运行时输入或GPU实测最优。

当前新增机制还包括：独立于mask的规则地址模板；跨SSA epoch的静态layout机制复用；按官方三种下降路径定价的TLE exclusive-cumsum；显式workgroup barrier发布；native紧凑uniform值、重复操作数复用和最后SSA使用后的释放。TTGIR到native的访存指导要求完整source/kind/width匹配，覆盖不足仍分析LLVM。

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
export HCU_LAYOUT_TTGIR_TIMEOUT=180      # 可增大；必须为有限正数
```

或显式构造：

```python
OperatorModelAdapter(output_mode='evidence', ttgir_timeout=360, model_jobs=1)
```

显式 adapter 默认 evidence 以兼容旧有工具；自动 OperatorSearch 才默认 fast。输出模式与 timeout 都绑定 prepared-selection 缓存身份；对已准备 operator 修改这些环境参数会要求重新 prepare，不能静默复用旧预算/旧输出模式的选择。

TTGIR 默认预算从60秒改为180秒。一个候选的两种 backend witness 共用这一预算，外层整个搜索 deadline 仍生效。源码已证明不适用的 TTGIR 不会因为增大预算而变得适用；这类候选以及真正未完成/有歧义的候选，仍按原规则进入 ISA。超时与执行错误不作为可复用的否定结论缓存。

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

`RequestAnalysisSession` 管理请求内 mechanism/memory/packet 缓存，`output_scope()` 只管理输出。直接 API 由整个 predict 拥有会话；编译器 scorer 的同请求任务激活同一会话。每次请求都有新 token，同路径的后续请求也重新加载并清理；异常和超时清除部分事实。会话及 ProgramFacts/FrameFacts 的详细边界见 [结构说明](design.md)。精确机制和证明复用不再受循环采样/数据先验开关控制。

- SSA frame 绑定完整参数、pid/grid、epoch 和 carried bindings；地址平移复用须有 mask、整数范围、对齐与64字节相位证明。不跨不明 SSA 周期共享近似值。
- 严格路径保留逐轮动态issue、RAW和memory visibility。开启循环摘要时，对首/中/末帧的资源量作一致性检查，小幅差异在配置容差内时使用显式recurrence/resource/publication包络；保持已知trip count，记录`not_exact_dynamic_unroll`。差异较大时回到完整传递，不能将首轮零工作复制为整段零工作。
- 精确 frame 复用只对可能有第二 witness 的程序启用；逐坐标的额外全局缓存默认关闭，避免比局部 evaluator cache 更贵。
- Native CFG 复用结构但重新绑定当前 instruction/loop weights；LLVM 静态事实与保守 LDS reaching-payload 闭包可复用；整数表达式身份/哈希不改变原数值语义；opaque interning 保留旧表达式精确表示，不能把 `1`/`1.0`、正负零或有理数表示误合并。
- fast 的 native 分析保留用于数值计算的不可变原语价格，不为每条指令复制完整解释记录；evidence 输出仍保留完整价表来源。
- CPU service 常驻校准，进程内串行处理请求；一个编译器进程至多一个活动 scorer pool、最多8个scorer。跨请求清理模型状态、stage store 不跨请求复用。单线程 Linux service 可 fork 共享只读校准；不满足条件时使用 spawn。
- 请求内跨进程 stage store 有单项/总容量上限；同一精确 stage single-flight。每候选的 caller、闭包和实际文件哈希验证在缓存命中前仍执行。
- deadline/取消会销毁整个模型进程组，不只终止协调器。代码/配置/校准身份变化后须重启模型/编译进程，不能把活动进程变成混合版本。

## 性能与正确性解释

模型分数是候选池内的相对硬件成本，不是 GPU 实测 elapsed time；数值检查通过也不等于候选池内实测最快。

消除 TTGIR 超时可能让原本没有分数的候选变得可评分，进而改变最终选择，即使价表和公式不变。验收应检查新覆盖、共同有效分数、全部 witnesses、数值正确性和两种输出模式的一致性，而不是强迫保留旧的超时/ISA 路由结果。

当前实现与实测结果以 [当前交接](../HANDOFF/README.md) 和 [本轮报告](../../../validation/cost-model-runtime-20261106/REPORT.md) 为准；不能把不同快照、阶段或机器的耗时拼成一份冷编译实测。
