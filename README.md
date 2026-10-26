# cost-model-mix

## 已保存基线：native-ranking.v1（2026-10-26）

同冻结池的完整验证已完成377/377组。新 Mix 的 **macro 全池3%近优成功率89.0243%，返回率100%**，高于旧 Mix 的88.2073%及原 ISA-only 的87.8922%，但**尚未达到90%，quality_targets_met=false**。

保存标识 `native-ranking-v1-20261026-89p0243`；归档/校验清单在 `predictions/checkpoints/native-ranking-v1-20261026-89p0243/`，小型索引在 `validation/checkpoints/native-ranking-v1-20261026-89p0243.json`。完整主结果仍在 `predictions/hard81-native-ranking-v1/`。归档是否完成以 checkpoint 的 `manifest.json` 为准。后续实验必须使用新目录，不能覆盖本版。

本基线使用 Q18 的原生相对排序分，明确披露循环/CFG近似，不宣称完整耗时；原 ISA 快照、价格和 pairwise 默认不改。新入口为：

```bash
PYTHONPATH=src python3 -m cost_model_mix.ranking_api \
  --config configs/native-ranking-v1.json --request "$REQUEST" \
  --output "$NEW_OUTPUT" --mode mix
```

Python 接口是 `cost_model_mix.ranking_api.RankingPredictor`，配置显式写入 `independent_score_policy=native-ranking`；`strict-complete` 保留严格完整成本诊断。**下方旧 CLI/Predictor 的 independent-score 仍为严格诊断，不等同于本基线的 native 排序分。** 未合入的 `/tmp` 循环候选不属于本版。


独立 Python 混合 Layout 代价模型，结合 TTGIR 与必要时的 ISA 分析。提供两种**显式可切换**的候选选择机制：

| `--selection-strategy` | 行为 |
|---|---|
| `pairwise` | **原默认**：穷尽两两比较，输出关系图、部分排名及最佳候选集合；原 ISA 快照契约不变 |
| `independent-score` | 新机制：复用原成本计算，为候选独立评分，采用 TTGIR 最佳/未决集合选择性晋级 ISA；支持实际 k 个候选，至少60个，不强造全池全序 |

新机制**不新增经验混合权重**，不使用 hard81 或新增算子实测拟合原语价格、权重、门控或算子特例。成本单位为 `normalized primitive cycles`，不是已验证的 ns/us。TTGIR/ISA 分数分别保存，不直接跨层混排。

**当前实现、完整验证、质量目标与资源阻塞统一见 [HANDOFF/README.md](HANDOFF/README.md)。** 工程支持60候选、原 ISA 回归通过、真实60候选硬件实测、选优质量达标是不同结论，不能互相替代。

## 显式切换：可直接运行的示例

在本项目根目录执行，使用已冻结的无性能标签请求，并给每次运行新输出位置：

```bash
REQUEST=data/prepared/pools/hard81-restored-v2/requests/00cc34a440590e9a02e42ec9bd886958f4edcf838283149af336339ba476271b.json
OUT=$(mktemp -d /tmp/cost-model-mix-example.XXXXXX)

# 原有两两比较机制（默认）
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/local.json --request "$REQUEST" --output "$OUT/pairwise.json" \
  --selection-strategy pairwise --mode mix

# 独立评分与选择性晋级
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/local.json --request "$REQUEST" --output "$OUT/independent.json" \
  --selection-strategy independent-score --mode mix
```

`--mode` 仍然选择分析层，**不与新旧机制开关混用**：新模式支持 `mix`、`ttgir-only`、`isa-only`；`reference-ttgir`/`reference-isa` 保留为旧 pairwise 对照。

也可显式配置 `prediction.selection_strategy`；CLI 参数覆盖配置，未配置/未指定时仍使用 `pairwise`。`configs/independent-score-v1.json` 明确启用新策略，文件名/配置/输出都会标记，不是自动回退切换。旧的 `ttgir_verdict_policy=interval` 属于 pairwise 对照，不作为新模式的额外全域区间门槛。

Python API：

```python
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json

predictor = Predictor(read_json("configs/local.json")["prediction"])
request = read_json("path/to/frozen-request.json")
result = predictor.predict(request, mode="mix", selection_strategy="independent-score")
print(result["selected_candidate"], result["unjudged_layouts"])
```

## 新选择流程与输出语义

1. 对全部 k 个候选分别进行 TTGIR 成本分析。
2. 可以明确选出唯一最佳且没有未决候选时直接结束；否则并列最佳集合 W 与未判断集合 U 共同进入 ISA。
3. 若 W 的代表在 ISA 全部无法判断，则按 TTGIR 已知顺序逐层补入后继，直到得到可判断代表或耗尽该组。
4. 从最终可比且证据充足的 ISA 候选中选优，无法判断者明确列出；全无有效候选时返回 `selected_candidate=null`。
5. 最终并列保留 `best_candidate_set`，用稳定中性身份规则选择执行代表，不声称已证唯一赢家。

每个候选每层至多独立分析一次，结果可复用缓存。未进入 ISA 的 TTGIR 候选不会被误写成 ISA 已判较差或 ISA 无法判断。

主要输出：`selected_candidate`、`best_candidate_set`、`selection_layer`、`candidate_scores`、`layer_rankings`、`partial_order`、`unjudged_layouts`、`promotions`、`calls`、`selection_strategy`。存在无法判断候选时，仅声称**可判断子集最优**，不声称全池已证最优。

## 候选准备、预测、独立评估

候选池准备与评估组成基准子系统，预测独立且不导入基准模块。池构建可读取 timing；预测请求及工件证明必须无 timing/winner/gap；预测冻结后再独立评估。

```bash
# 新模式保留全部已记录、正确、身份可追溯且可比的候选，不再截取五个
PYTHONPATH=src python3 -m cost_model_mix build-candidate-pool \
  --config configs/independent-score-v1.json --selection-strategy independent-score \
  --output data/prepared/pools/NEW-UNUSED-POOL

# 串行全量预测，保存真实阶段状态及完整日志，复用候选/解析缓存
PYTHONPATH=src python3 tools/run_independent_serial.py \
  --config configs/independent-score-v1.json \
  --pool data/prepared/pools/hard81-restored-v2/manifest.json \
  --output predictions/NEW-UNUSED-RUN
```

该配置的旧 Mix/ISA-only 对照指向同一 `hard81-restored-v2` 冻结请求；**另建池后必须在新请求上重新生成匹配基线**，不能挪用旧请求 hash 不同的预测。所有池、运行和评估使用新目录，不覆盖历史冻结结果。

新主指标：逻辑算子等权的全池3%近优成功率，目标≥90%且不低于同池旧 Mix/ISA-only 的执行选择对照；严格命中、相对损失、可判断率和返回率另报。有完整真值而没有选择时计失败，无法判断候选的真值不从分母删除。旧成对 accuracy/coverage 与集合指标单列，不能改名。

## 验证与文档

```bash
bash tools/run_verification.sh NEW-UNUSED-VERIFICATION

# 60个不同合成native工件的真实CPU评分器规模测试，不是GPU性能证据
PYTHONPATH=src python3 tools/benchmark_independent_cpu.py \
  --count 60 --legacy-pairwise --output validation/NEW-UNUSED-CPU60
```

- [已确认的独立评分方案](docs/independent-scoring-design.md)
- [需求与约束](docs/requirements.md)
- [源码核查及访谈决策](docs/layout-scoring-discussion.md)
- [术语](GLOSSARY.md)、[架构决策](docs/adr/)、[参考源码迁移映射](docs/source-map.md)

必要模型代码直接复制在本项目，不运行时 import 相邻参考项目或使用 symlink。原 `isa_reference`、参考项目、hard81 与校准价格不因新增选择机制而被改写。
