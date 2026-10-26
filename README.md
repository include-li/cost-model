# cost-model-mix

## 唯一运行版本

当前仅保留 **`native-ranking-v1-20261026-89p0243`** 的原生多 Layout 独立评分与选优机制。旧两两比较器、strict-complete 诊断模型、reference 模式和切换开关已从活动代码删除；不是把旧版本隐藏在非默认分支中。

冻结完整结果中，新 Mix 的 **macro 全池 3% 近优成功率为 89.0243%，返回率为 100%**。这是 `predictions/hard81-native-ranking-v1/` 的 377 组完整运行结果（主评估 364 组），**尚未达到 90%，`quality_targets_met=false`**。本次删除兼容代码没有重新跑完整 live hard81，不能把选择重放当作新质量运行。

保存版与归档：`predictions/checkpoints/native-ranking-v1-20261026-89p0243/`；索引：`validation/checkpoints/native-ranking-v1-20261026-89p0243.json`。原始源码、结果和 SHA256 均保持不变；当前源码因接口删除与命名空间迁移而具有新的代码身份，不冒用归档源码 hash。

## 使用

在项目根目录执行，工件和校准路径见 `configs/native-ranking-v1.json`：

```bash
REQUEST=data/prepared/pools/hard81-restored-v2/requests/00cc34a440590e9a02e42ec9bd886958f4edcf838283149af336339ba476271b.json
OUT=$(mktemp -d /tmp/cost-model-mix-native.XXXXXX)
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request "$REQUEST" \
  --output "$OUT/prediction.json" --mode mix
```

```python
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json

predictor = Predictor(read_json("configs/native-ranking-v1.json")["prediction"])
result = predictor.predict(read_json(request_path), mode="mix")
```

- 模式仅有 `mix`、`isa-only`、`ttgir-only`。
- 请求支持一个、两个以及任意 k 个不同候选；没有五候选上限。60 候选能力已有真实工件与合成工件验证。
- `cost_model_mix.ranking_api.RankingPredictor` 是同一个 `Predictor` 的别名，不是另一套实现；保存版 `python3 -m cost_model_mix.ranking_api` 命令仍可用。
- 不再有 `--selection-strategy`、`--policy` 或 `predict(..., strategy)`；旧配置直接报错，不静默迁移或回退。
- `selection_strategy=independent-score` 与 `independent_score_policy=native-ranking` 只是固定的身份元数据，可在 Python 预测配置中省略，不是可切换的模型策略。唯一正式配置为 `configs/native-ranking-v1.json`。

## 模型边界

每个候选独立计算同实例可比的原生相对排序分。沿用独立原语价格、依赖、资源、occupancy 与 `F=T+(L-1)*S`，不新增经验混合权重，不根据算子实测胜负调价或设置算子特例。排序分不是完整或准确的执行耗时。

Mix 保留 TTGIR 优先、必要时晋级 ISA 的分层策略；TTGIR 并列最佳与未判断候选共同晋级，必要时逐层补晋级。两层分数不直接混排，每候选每层至多分析一次。缺工件、缺价格、非法成本、无法展开的调用图等仍明确拒绝；超时与执行失败不冒充模型证据不足。

预测只读声明且 hash 绑定的工件闭包，拒绝 timing/winner/gap 等性能标签。原始测量记录中的 baseline/candidate 字段和冻结历史比较结果只由准备/评估子系统读取，不包含可运行的旧预测器。

## 代码与验证

| 路径 | 职责 |
|---|---|
| `api.py` / `scoring.py` | 唯一预测器与单候选评分 |
| `native_ranking.py` | 保存版原生 CFG、循环与路径调度精化 |
| `models/native/` | 必需的 ISA 解析、校准、几何与资源机制，不含布局比较 API |
| `models/ttgir/` | 单候选 TTGIR 语义、布局与调度机制 |
| `selection.py` | 逐层选优与部分排名 |
| `benchmark/` | 工件冻结、测量真值、独立评估及历史基线读取 |

```bash
# 使用未存在的验证前缀；各阶段完整保存日志和真实退出码。
bash tools/run_verification.sh NEW_NATIVE_VERIFICATION_PREFIX

# 只在确需新 CPU 全量运行时执行；不能指向已冻结或已完成目录。
PYTHONPATH=src python3 tools/run_independent_parallel.py \
  --config configs/native-ranking-v1.json \
  --pool data/prepared/pools/hard81-restored-v2/manifest.json \
  --output predictions/NEW_NATIVE_RUN --workers 2
```

本次清理后的汇总报告：`validation/native-only-cleanup-verification-v1.json`。验证结果：
- **523 项测试通过**：unit 137、integration 8、native 81、TTGIR 297。
- 保存版 **393 个函数、298 项常量** 的数值内核审计通过；TTGIR 的提取分支按原单侧代码做静态特化核对。
- **377 组 × 3 模式 = 1131 份**冻结选择重放，选择、排名、晋级与部分序均无变化。这不是完整 live 重跑。
- 两组新 live 驱动 smoke，六份预测、12 个候选层评分及完整阶段证据与冻结版精确匹配。
- 真实 60 候选池重新执行 ISA CPU 评分，60 次 cold live 分析、60 次 hot cache 命中，仍选择 **c041**；全部 60 份评分及完整阶段证据与保存版精确匹配。未新增 GPU 工作；冷/热耗时不能冒充算法加速或全池质量验收。

最新状态、证据路径、已知覆盖缺口与资源限制见 [HANDOFF/README.md](HANDOFF/README.md)。历史源码快照只作为不可变归档保留，不能重新作为运行入口使用。
