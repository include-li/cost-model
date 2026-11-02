# 原生 Layout 评分：快速输出、完整证据与运行复用

更新：2026-11-01。两种输出模式使用同一套 native-ranking.v1 公式、原语价表、候选集、backend witnesses 和分层选择规则。`fast` 不是近似模型、top-k 筛选器或第二种选择策略。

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
OperatorModelAdapter(output_mode='evidence', ttgir_timeout=360, model_jobs=8)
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

- SSA frame 绑定完整参数、pid/grid、epoch 和 carried bindings；地址平移复用须有 mask、整数范围、对齐与64字节相位证明。不跨不明 SSA 周期共享近似值。
- 动态 issue、RAW、memory visibility 和循环迭代顺序始终重新调度。没有“首轮成本×次数”的未经证明替代。
- 精确 frame 复用只对可能有第二 witness 的程序启用；逐坐标的额外全局缓存默认关闭，避免比局部 evaluator cache 更贵。
- Native CFG 复用结构但重新绑定当前 instruction/loop weights；LLVM 静态事实与保守 LDS reaching-payload 闭包可复用；整数表达式身份/哈希不改变原数值语义；opaque interning 保留旧表达式精确表示，不能把 `1`/`1.0`、正负零或有理数表示误合并。
- fast 的 native 分析保留用于数值计算的不可变原语价格，不为每条指令复制完整解释记录；evidence 输出仍保留完整价表来源。
- CPU service 常驻校准，进程内串行处理请求；一个编译器进程至多一个活动 scorer pool、最多8个scorer。跨请求清理模型状态、stage store 不跨请求复用。单线程 Linux service 可 fork 共享只读校准；不满足条件时使用 spawn。
- 请求内跨进程 stage store 有单项/总容量上限；同一精确 stage single-flight。每候选的 caller、闭包和实际文件哈希验证在缓存命中前仍执行。
- deadline/取消会销毁整个模型进程组，不只终止协调器。代码/配置/校准身份变化后须重启模型/编译进程，不能把活动进程变成混合版本。

## 性能与正确性解释

模型分数是候选池内的相对硬件成本，不是 GPU 实测 elapsed time；数值检查通过也不等于候选池内实测最快。

消除 TTGIR 超时可能让原本没有分数的候选变得可评分，进而改变最终选择，即使价表和公式不变。验收应检查新覆盖、共同有效分数、全部 witnesses、数值正确性和两种输出模式的一致性，而不是强迫保留旧的超时/ISA 路由结果。

当前实现与实测结果以 `HANDOFF/README.md` 及父仓 `HANDOFF/COST_MODEL_RUNTIME.md` 指向的最终验收为准；不能把不同阶段/机器的耗时拼成一份冷编译实测。
