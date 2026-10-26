# cost-model-mix 当前交接

## 0. 最新要求与完成状态（2026-10-26）

用户在保存新 Mix **macro 全池 3% 近优成功率 89.0243%、返回率 100%** 的版本后，最新要求：**完全删除代码中只能比较两个 Layout 的版本，仅保留 `native-ranking-v1-20261026-89p0243`。** 随后的“继续”属于这一删除任务，不是恢复模型优化或追加硬件测试的授权。

**本轮已完成活动代码清理。** 当前只有一个原生候选独立评分预测器；旧双侧比较器、旧 strict-complete 诊断模型、reference 模式、旧策略开关、恢复旧实现的工具及其专有测试/配置已删除。此前交接中的“保留旧默认/兼容两种策略/逐例复现旧比较 API”要求已被用户新指令取代，不应重新实现。

本轮只做删除与必要结构迁移，没有引入新的价格、权重、算子特例或隔离候选模型。已保存的 checkpoint、冻结池、原始测量、历史预测和历史源码快照保持不变；历史源码只能作为不可变证据存在，不是活动兼容入口。**本轮未重跑完整 live hard81；全池重放与抽样 live 验证不得冒称一次新完整质量运行。**

## 1. 唯一活动入口与代码结构

### 接口

```python
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json
predictor = Predictor(read_json("configs/native-ranking-v1.json")["prediction"])
result = predictor.predict(read_json(request_path), mode="mix")
```

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST \
  --output NEW_OUTPUT.json --mode mix
```

- 有效模式仅 `mix`、`isa-only`、`ttgir-only`；请求支持一个、两个或任意 k 个不同候选，没有旧五候选上限。
- `cost_model_mix.ranking_api.RankingPredictor` 是同一个 `api.Predictor` 的别名，保存版模块命令仍保留；不存在第二套模型实现。
- 不再有 `--selection-strategy`、`--policy`、`predict(..., strategy)`、`reference-isa` 或 `reference-ttgir` 运行模式。旧配置直接报错，不隐式覆盖或回退。
- `prediction.selection_strategy=independent-score` 与 `independent_score_policy=native-ranking` 仅为固定身份字段；Python API 可省略，不能设置为其他版本。正式配置只保留 `configs/native-ranking-v1.json`。旧 `bound_contracts`、`candidate_limit`、`ttgir_verdict_policy`、`isa_evidence_cache` 等运行配置已移除/拒绝。

### 代码

- `api.py`：唯一预测器、候选独立缓存、输入闭包/firewall、预算与执行状态。
- `scoring.py`：唯一单候选评分；TTGIR 保留保存版单侧机制，ISA 使用 `native_ranking.py`，不包含旧 strict ISA 或差分评分分支。
- `models/native/`：从保存版 `models/isa_reference/` 保留必要的解析、校准、CFG、几何、LDS、依赖和资源机制，模型类为 `NativeModel`。删除 `compare` / `compare_kernels` / `stream_delta` / 公共前缀消去 / 变化阶段对齐等比较 API。
- `models/ttgir/`：单候选模型类为 `TTGIRModel`，基础上下文类为 `TTGIRBaseModel`；保留 SSA、布局、memory epoch、packet 与调度内核，删除双侧比较、公共循环差分区间、重复 LLVM 比较分支等。
- caller 验证改为 `check_caller(spec, instance)`，不再构造两侧相同的假比较请求；自身源程序、生产者、launch 覆盖、符号和省略工作证明仍检查。
- `benchmark/ttgir_freezer.py`、`benchmark/source_record.py` 只做历史原始记录的冻结/校验；`benchmark/truth.py` 和 `selection_evaluate.py` 做独立测量真值与选优评估。原始数据的 baseline/candidate 字段和冻结 pairwise JSON 的只读解析不是旧预测器，不能为了删除旧模型而破坏这些数据。
- 活动 `models/isa/`、`models/isa_reference/`、`bounds.py`、`evidence_cache.py`、`primitive_ranges.py`、`ranking.py`、`ranking_scoring.py`、旧比较评估器及旧恢复/复制工具已删除。
- 校准资产路径仍是 `data/prepared/reference/{ttgir,isa}/`，**不要随 Python 包改名**。

## 2. 模型语义与有效限制

- Q1–Q18 已确认。保存版使用 **native relative ranking score**，目标是同实例选优，不保证准确或完整 elapsed time。原语价格、依赖、资源、occupancy、流式公式 `F=T+(L-1)*S` 均保留。**坚决不新增经验混合权重，不根据 hard81 胜负调价、门控或添加算子特例。** 旧文档中的严格完整耗时要求不能覆盖 Q18 原生排序语义。
- 小 forward CFG 分路径维护物理寄存器、issue 与内存计数器；重复发出的请求独立，按整条路径 F 取包络，不拼接互斥路径的局部极值。128 条 forward path / 200000 issue events 是可选精化预算，超限明确保留原 envelope，不冒称执行超时。
- 已证明的自循环/平坦多块循环沿用原证明与展开；证明不了的 native 循环明确披露原 source/service 权重和 forward CFG 近似。TTGIR 不因此取消自身语义和几何证据要求。缺价、缺工件、未展开调用图、非法或非有限成本仍拒绝。
- TTGIR 并列最佳集合 W 与未判断集合 U 一起晋级 ISA；W 全部 ISA 失败才逐层补晋级。每候选每层最多一次独立分析；两层分数不混排，不恢复全 pair。未知候选明确列出，合法实测真值不因未晋级或无法评分而删除。
- 公共未定价工作以可比域约束处理，不能当零，也不能用 blanket scale factor 伪造整算子保证。完整执行方案边界包括必要预处理、中间阶段与后处理。
- 预测请求不含 timing/winner/gap/observed-best；文件 firewall 精确绑定候选自身闭包及 hash。源程序、生产者、shape、本层工件、caller scope 必须真实，不伪造 host graph，不读取底层 timing 补上层证据。
- 超时/执行错误与模型证据不足分别报告。保存配置为 TTGIR 显式 60 秒、ISA 无预算；取消预算不代表解决分析效率或质量问题。
- `/tmp/cmm-native-ranking-source-loops` 等未部署候选没有合入；后续不得误认为本版本的一部分。

## 3. 不可变保存版本与完整质量证据

保存标识：`native-ranking-v1-20261026-89p0243`。

- 完整原生运行：`predictions/hard81-native-ranking-v1/`，`run_manifest.json` 为 finished，377/377 组，组级退出码均 0，mutated_files=[]。
- 冻结池：`data/prepared/pools/hard81-restored-v2/manifest.json`；主评估 364 组，真值与旧基线完整。
- 原保存版 model code hash：`871f8f6f26c4a89eeffbe1395f107f88be590489990002e9b461b2e2785618d0`。
- 归档：`predictions/checkpoints/native-ranking-v1-20261026-89p0243/`；索引：`validation/checkpoints/native-ranking-v1-20261026-89p0243.json`。
- `bundle.tar.gz` 为完整结果与输入，8587 文件；SHA256：`795847f5578690e6279b08f70d3f5c25ab857988c08d8dff7aa03366b2901271`。
- 小型 `source.tar.gz` 为原源码/文档/配置快照，SHA256：`1da7e02c735ea01dff9dfaa4c31395a375974ad4cc54ed0f16c0528dc01c60f7`。
- 本轮重新核对了两份 archive SHA256、checkpoint manifest SHA256 及原主 metrics SHA256；报告 `validation/native-only-preservation-v1.json`。不能覆盖归档或借删除活动旧模型改写归档历史。

| 同池多候选选优口径 | macro 全池 3% 近优成功率 | macro 返回率 |
|---|---:|---:|
| 保存版 native Mix | **89.0243%** | **100%** |
| 保存版 native ISA-only | 88.8725% | 100% |
| 保存版 TTGIR-only | 61.2313% | 63.9916% |
| 冻结旧 Mix 执行选择对照 | 88.2073% | 100% |
| 冻结旧 ISA-only 执行选择对照 | 87.8922% | 100% |

`required_baselines_complete=true`、`truth_complete_for_ready_scope=true`，相对旧对照未退化，但 **absolute_target_met=false、quality_targets_met=false**。工程完成、数值保持、相对不退化和绝对 90% 达标必须分开报告。旧 pairwise accuracy/coverage 不能与这些选优成功率混用。

当前活动源码因删除接口/命名空间迁移而有新身份：`4561e4fe9816a070bdd4054f1a356a8a8ef9504643f79ddeea57ffb401a4fe1f`。这不是原归档源码 hash；本轮保持的是保存版数值机制和已核验决策，而不是伪称原始源码字节完全不变。

## 4. 清理后的验证结果

汇总：`validation/native-only-cleanup-verification-v1.json`。

### 当前回归

`logs/native-only-final-v3-tests/`：

| 测试组 | 通过数 |
|---|---:|
| unit | 137 |
| integration | 8 |
| native primitives / CFG / geometry / caller | 81 |
| TTGIR | 297 |
| **合计** | **523** |

控制日志：`logs/native-only-refactor/final-v3-controller.log`，退出码 0；回归与 native-only 审计阶段退出码均 0。比较专有测试和重复快照测试已删除/改写，不能为恢复旧 765 项计数而重新引入旧实现，也不能声称完整上游私有 fixture 回归。

### 数值内核审计与全池选择重放

- `validation/native-only-final-v3-native-only.json`：393 个函数、298 项常量与 SHA256 验证后的保存源码一致；只归一化包迁移、评分模块导入与拒绝旧模式的错误文字。TTGIR 阶段和 plan 由保存版单侧代码静态取 `layer=ttgir` 分支后精确 AST 比较。caller 适配和路由包装单列，不假称字节相同。测试另检查旧模块、比较 API、CLI 标志和配置均不可用。
- `validation/native-only-selection-replay-v1/audit.json`：377 组 × 3 模式 = **1131** 份冻结预测通过；所选候选、并列集合、层内排名、晋级、部分序、未知集合和调用数均无变化。每份原预测及原请求 hash 验证；无新评分或新实测。`decisions/` 只保存紧凑选择证据，不复制巨大工件详情。

### 新 live CPU 验证

- `validation/native-only-driver-smoke-v1/`：两组真实冻结 moe_sum 工件，三个模式全部成功；fresh/serial 驱动可用，每组完成后均释放 4 项候选层缓存并重建模型。`validation/native-only-driver-live-parity-v1.json`：六份预测、12 个候选层评分及**完整阶段证据**与原保存版精确匹配，无数值容差。两组 smoke 的局部质量不构成全池质量验收。
- `validation/score60-center-native-only-v1/`：已有真实 60 候选池重新执行 ISA CPU 分析，finished、mutated_files=[]，60 次 cold live 分析、60 次 hot cache 命中，选中 **c041**；cold 522.962 秒、hot 7.822 秒。`validation/native-only-real60-live-parity-v1.json`：全部 60 份评分及完整阶段证据与保存版精确匹配。机器并发/缓存影响耗时，不能宣称比旧版算法更快；该单模式池缺少完整旧比较基线，不能单独认证整体质量目标。
- `logs/native-only-refactor/` 保存各阶段完整日志与真实退出码。主数值、归档完整性、全池决策重放和新 live 精确核验均通过；没有追加 GPU 编译、性能采样或实测。

## 5. 数据完整性、GPU 与执行边界

- hard81 原总账 551 条：473 prepared、15 control/diagnostic、63 身份链路不足。377 个 ready groups，366 个双候选、11 个三候选只是当前冻结语料事实，不是 API 限制。
- 46 个 canonical roots 中 ready 覆盖 36；13 个 ready group 属于未映射扩展/非主根，评估单列。身份、真值或基线缺口不能静默删除。
- GPU 预算已全部耗尽：两个算子各 60 配置，共 120 次尝试，失败也计预算。affine2d 的 60 次编译失败；rowwise_center 固定 FP32 [1024,1024]、grid [256]，60/60 编译/正确性和 30 轮交错采样成功，共 1800 个事件。原始证据 `predictions/score60-center-zhiyuan-raw-v1/`，池 `data/prepared/pools/score60-center-zhiyuan-v1/manifest.json`。GPU 锁已释放、任务容器已停，不得追加算子、配置或补填失败额度。
- 不修改共享编译器/passes/LLVM，不猜 MFMA 语义，不冒称 profiler warning 已消失或机器独占。此前远程授权不构成新增额度；超算目录约束仍遵守 `/home/li/dcu/AGENTS.md`。
- 旧未完成 pairwise CPU 对照、旧严格模型结果和历史源码快照仅作历史记录，不恢复、不覆盖、不将残留 running 标签当活跃进程。旧的 11/11 ISA comparator 等价证据也仅是历史事实，不是本轮需要恢复的接口。

## 6. 运行纪律与文档优先级

- 遵守 `/home/li/dcu/AGENTS.md`：未获明确授权不做 Git commit/reset/stash/分支/tag 等修改操作；本轮没有执行这些操作。测试/长命令完整落盘并保留真实退出码，展示日志通常最多 4000 字节。
- 需要再次验证时给新前缀：`bash tools/run_verification.sh NEW_PREFIX`。需要新 CPU suite 时用 `tools/run_independent_parallel.py --config configs/native-ranking-v1.json --pool POOL --output NEW_DIRECTORY --workers 1|2`；serial 包装与 fresh/resume 使用同一唯一预测器。
- fresh 与 resume 都在组结束后释放候选/模型缓存，修复旧 fresh 跨组无界证据持有风险；不影响组内至多一次分析。恢复只允许同一 frozen 源码/工件身份，不能在本次改代码后续跑旧源码目录；已 finished 目录不得 resume，必须用新输出。
- `docs/requirements.md`、`docs/design.md`、`docs/independent-scoring-design.md`、ADR-0010 已同步为 native-only；访谈、旧 ADR 和旧迁移 JSON 清单明确为历史背景，不覆盖最新用户指令与本交接。
- 本轮删除任务已完成；90% 目标缺口是已知状态，不是自动启动下一轮模型优化或新硬件测试的授权。
