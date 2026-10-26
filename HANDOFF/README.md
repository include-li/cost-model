# cost-model-mix 当前交接

## 0. 当前保存基线：native-ranking.v1，89.0243% / 100%（2026-10-26）

**最新用户指令：**“先保存新 Mix 的 macro 全池 3% 近优成功率为89.0243%，返回率100%这一版”。当前只保存和冻结此版本，不合入隔离候选、不启动下一轮模型改动。此前用户已恢复 Q18 实施并允许局部细化分支、循环、流水线；这些需求与限制仍作为模型背景，**保存不等于90%目标已经达成**。

### 已完成的完整质量与保存位置

- 完整运行：`predictions/hard81-native-ranking-v1/`；`run_manifest.json` 为 **finished**，**377/377组、全部组级退出码0、mutated_files=[]**。冻结池 `data/prepared/pools/hard81-restored-v2/manifest.json`，主评估364组，真值完整、旧对照完整。84个模型源码文件与运行快照逐一相同，model code hash：`871f8f6f26c4a89eeffbe1395f107f88be590489990002e9b461b2e2785618d0`。
- 保存标识：`native-ranking-v1-20261026-89p0243`。归档及完整校验清单位于 `predictions/checkpoints/native-ranking-v1-20261026-89p0243/`；小型索引位于 `validation/checkpoints/native-ranking-v1-20261026-89p0243.json`。归档是否完成及 SHA256 以该目录的 `manifest.json` 为准。禁止覆盖此存档、原冻结池或当前结果；后续实验使用新目录。本次没有 Git commit/tag/stash/分支操作。

| 同池多候选选优模式 | macro 全池3%近优成功率 | macro 返回率 |
|---|---:|---:|
| 新 independent-score/native Mix | **89.0243%** | **100%** |
| 新 independent-score/native ISA-only | 88.8725% | 100% |
| independent-score TTGIR-only | 61.2313% | 63.9916% |
| 旧 pairwise Mix 执行选择对照 | 88.2073% | 100% |
| 原 pairwise ISA-only 执行选择对照 | 87.8922% | 100% |

`required_baselines_complete=true`、`truth_complete_for_ready_scope=true`，新 Mix 相对旧 Mix / 原 ISA-only 均不退化；**absolute_target_met=false、quality_targets_met=false**。这些是选优指标，不能与下文旧 pairwise 的 accuracy/coverage 混用。工程完成、测试通过、原 ISA 等价、相对不退化和绝对90%达标必须分开报告。

### 本版模型和接口

- Q1–Q18 已确认。新主路径采用原 ISA 的 **native relative ranking score**，目标是同实例选优，不承诺准确或完整 elapsed time。原价格、依赖、资源、occupancy、流式机制及 `F=T+(L-1)*S` 保留；**不新增经验混合权重，不根据 hard81 胜负调价、调门控或添加算子特例**。较旧需求/设计中的严格完整耗时措辞不能覆盖 Q18 的新排序语义。
- 已交付 `native_ranking.py`、`ranking_scoring.py`、`ranking_api.py`，公开 `RankingPredictor` 和 `independent_score_policy=native-ranking|strict-complete`。直接入口：`PYTHONPATH=src python3 -m cost_model_mix.ranking_api --config configs/native-ranking-v1.json --request REQUEST --output NEW_OUTPUT --mode mix`。新质量 driver 的显式 factory 接入 native policy；原 `api.Predictor`、旧 CLI 与默认 pairwise 均保留兼容行为。旧 CLI 的 independent-score 仍是严格诊断策略，不能误称为本版 native 主路径。
- 对小 forward CFG，分路径维护物理寄存器、issue 和内存计数器；循环同一指令多次发出的请求保持独立。按整条路径的 F 取包络，不拼接互斥路径的最大 latency/service。128条 forward path / 200000 issue events 是可选精化预算，超限明确保留原 envelope，不冒充执行超时。
- 能证明的自循环/平坦多块循环沿用已有证明与展开；证明不了的 native 循环明确披露原 source/service 权重、循环和 forward CFG 近似。TTGIR 不因 Q18 静默取消自身语义/几何证据要求。缺价格、缺工件、未展开调用图及非有限成本仍拒绝；执行错误/超时与模型证据不足分开。
- TTGIR 并列最佳 W 与未判断 U 共同晋级 ISA；最佳代表全部 ISA 失败才逐层补晋级。每候选每层至多独立分析一次并缓存，不恢复全 pair；两层分数不混排，无法判断候选明确列出，合法实测真值仍留在全池评估分母。至少60候选能力已验证，旧两候选 API 不放宽。
- `isa_reference/` 原12文件快照与原语价格未改；实验 `models/isa/` 不参与生产 ISA 判断。源码/producer/hash/shape/本层工件身份、单 launch/caller scope 和真正不同的公共工作域保持原验证；不伪造 host graph，不读取 native/timing 补上层证据。预测请求不含 timing/winner/gap，算子测量只供独立评估。

### 回归、真实60候选和执行边界

- `logs/native-ranking-v1-refined-tests/`：unit179、integration10、ISA snapshot102、reference ISA102、TTGIR372，共 **765项通过**。恢复/组间内存控制另有 `logs/native-ranking-memory-release-tests.log` **8项通过**。`validation/native-ranking-cache-release-parity.json` 的2个真实候选在释放缓存/重建模型前后完整评分证据逐项相同、零数值容差。
- `validation/native-ranking-v1-original-isa-equivalence.json`：**11/11 comparisons、11/11完整 evidence 匹配**，无数值容差；最后 `logs/native-ranking-recovery-snapshot.log` 的 ISA 快照 hash 检查通过。这不是完整上游私有 fixture 回归，不能扩大声明。
- 主质量曾因控制会话退出和内存压力中断，已同源码/工件身份按检查点完成，未覆盖已完成预测。历史保留在 `run_manifest.json.resume_attempts` 和 `logs/native-ranking-memory-pause.json` 等；完成后的旧根级 error 已迁入历史，原 manifest 备份保留，不改预测/指标。组间释放候选/模型缓存只属于执行控制，不能冒充模型算法加速。**组间释放目前在恢复 driver 内；旧 fresh driver 跨组无界缓存仍有内存风险，不能不加说明地直接重启旧全量入口。已 finished 的目录不得再 resume。**
- 真实60池 CPU 工程核验 `validation/score60-center-native-ranking-v1/` 已 **finished、mutated_files=[]**：60个不同且正确候选，ISA独立分析60次、0次pair；冷475.521秒，热6.600秒（热60次cache hit、无新分析），同选 c041。只在评估侧读取既有 GPU 样本。没有重做旧全 pair，`required_baselines_complete=false`，**该补充基准不证明相对质量目标达标，也不是新增GPU性能结果或独占加速数据**。
- GPU预算已经用尽：2个算子各60配置，共120次尝试，失败计预算。affine2d 60次编译失败；rowwise_center 固定FP32 `[1024,1024]`、grid `[256]`，60/60编译/正确性及30轮交错采样成功，共1800个事件。原始证据 `predictions/score60-center-zhiyuan-raw-v1/`，池 `data/prepared/pools/score60-center-zhiyuan-v1/manifest.json`。保留 profiler warning 与审计；不冒称独占。仅进程内非矩阵名称 guard，不猜 MFMA 语义、不改共享编译器/passes/LLVM。GPU锁已释放、任务容器已停止；**不得追加算子、配置或补填失败额度**。
- 较早 `predictions/score60-center-zhiyuan-model-v1/` 的旧全pair CPU对照未完成，原进程已不在，manifest 残留 running 不表示活跃。原独立预测和压缩pair证据保留，未主动终止/重启/覆盖该旧任务；81个原冻结源文件未变。不要与本版完成的 native CPU60 工程核验混淆。
- 旧严格策略完整质量 `predictions/hard81-independent-score-v4/` 仍保留：Mix 68.8690%成功率、71.7402%返回率，不能归到 Q18/native；旧严格循环/符号完整性拒绝属于诊断能力，不是已证完整耗时。既有候选池缺身份链路等完整性限制仍单列。

### 未合入的研究候选

`/tmp/cmm-native-ranking-source-loops/` 的 source-repetition 多块循环精化候选与10项测试不属于保存的生产模型，未合入 src。纯工件审计及105例真实 caller 复核未读测时；75例已有硬件证据反事实重调度没有改变F（资源service仍主导），不能称作 live 质量改善。它不进入本版模型代码 hash 或主质量声明；当前按用户要求先保存89.0243%/100%版本，不自动部署候选。

## 1. 既有pairwise目标与契约（继续保留）

用户要求继续自主迭代混合 Layout 代价模型，并明确：ISA 分支可以直接完整复制 `cost-model-isa`，因此 Mix 不能因为新增 TTGIR/区间逻辑而降低 ISA-only 的准确率或覆盖率。

以下为既有pairwise路径继续有效的契约：在相同输入、校准、完整执行和相同评估协议下：

- `ISA-only`、`reference-isa` 和 Mix 的 ISA fallback 必须逐例继承复制快照的原 ISA 判断；
- 新增区间/原语认证要求不能把原 ISA 已能判断的结果降为未决；
- ISA 原模型本身的缺价、缺工件、未实例化、原生不可判断仍需保留；
- 显式分析预算超时只能表示 `execution_status=timed_out`，不能冒充“原模型证据不足”；
- TTGIR 提前结论仍需独立因果、成本和适用性证据，不能用 hard81 实测胜负调价、调门控或添加算子特例。

工程完成、ISA 逐例等价、Mix 相对 ISA 不退化、绝对 90%/90% 达标必须分别报告。

## 2. 既有pairwise生产实现（独立评分见第0节）

### ISA

- `src/cost_model_mix/models/isa_reference/` 是原 `cost-model-isa` v15 的独立 12 文件快照。
- `docs/isa-reference-manifest.json` 记录 source/migrated hash；`tools/freeze_isa_reference.py --check` 通过，`algorithm_changes=[]`。
- `api.py` 的 `ISA-only`、`reference-isa`、Mix ISA fallback 和循环复核均使用 `isa_reference`，不使用实验 `models/isa`。
- ISA 生产分支不调用 `BoundRegistry` 的终局判定，不附加新区间门控，trace 标记 `verdict_policy=original-isa`、`bounds=null`、`reference_point_only=true`。
- `src/cost_model_mix/models/isa/` 保留实验区间/几何实现，当前不参与生产 ISA 判断。

### TTGIR 与路由

- 默认配置新增 `prediction.ttgir_verdict_policy=native`。TTGIR 原生模型返回明确的 `baseline_better`/`candidate_better` 时直接结束 Mix，不再调用 `BoundRegistry` 的二次区间终局门控；trace 标记 `verdict_policy=original-ttgir`、`bounds=null`、`reference_point_only=true`。
- TTGIR 原生返回 `indistinguishable`、`insufficient_evidence`、`requires_isa`，或发生 caller/实例拒绝、后端见证冲突、失败、显式超时时，Mix 进入原 ISA；多候选循环仍强制 ISA 复核。显式 `ttgir_verdict_policy=interval` 保留旧区间策略用于对照。
- 预测入口支持按层显式预算；质量运行使用 TTGIR 60 秒预算、ISA 无预算。预算限制属于执行状态，不属于模型证据。
- 已接入可追溯的独立原语 raw range 资产：139 个复制资产、25 个 CSV、876 个保留 metric/stream/wave/count 域。不同 count 不合并为噪声；范围不冒充整算子置信区间。
- native 策略的独立全量运行已完成，直接判断率恢复；区间缺口继续保留为 evidence 诊断，不再作为明确 TTGIR 原生方向的二次否决条件。

### 输入、缓存和评估隔离

- 预测请求不含 timing/winner/gap/observed-best；候选池构建和独立评估才读取性能数据。
- `inputs.py` 使用精确文件 firewall；冷启动会预加载复制模型模块，避免延迟标准库导入被误判为工件读取。
- `data/prepared/isa-evidence-cache/v1/` 是可选的、hash 绑定的完整原 ISA evidence cache。cache key 绑定比较输入、ISA 源代码、校准和 Python 版本；损坏、越界或 hash 不符时必须回退 live original ISA，不能把 cache 缺失当未决。
- `tools/prepare_isa_evidence_cache.py` 只接受完整、无错误、`verdict_policy=original-isa` 的 trace，保留完整 JSON evidence；只做 tuple→JSON array 和已审计资产路径/hash 归一化，不删字段、不使用数值容差。

## 3. 候选池与既有pairwise全量质量证据

最新候选池：

```text
data/prepared/pools/hard81-restored-v2/manifest.json
```

处理结果：

- 源总账 551 条；473 prepared、15 control/diagnostic、63 insufficient identity evidence；
- 377 个 ready candidate groups；旧输入契约允许2–5个，但实际为366个双候选组、11个三候选组，没有ready五候选组；
- 主 46 canonical roots 中 ready root 覆盖 36/46；
- 13 个 ready group 属于未映射扩展/非主根（`router_gemm`、`sparse_attn_triton`、`topk`），评估单独统计；
- 缺身份链路和缺候选记录未静默删除。

### 完整五路径运行

旧的区间门控完整运行：

```text
predictions/hard81-restored-suite-v2/
validation/hard81-restored-suite-v2/metrics.json
```

该运行使用显式 TTGIR 预算、ISA 无预算和 ISA evidence cache。377/377 组完成，所有 worker exit code 为 0，无输入漂移、无进程级 timeout，运行 manifest 为 `finished`。它保留为旧策略基线，不代表当前默认策略。

在相同冻结主范围和评估协议下：

| 模式 | macro accuracy | macro coverage |
|---|---:|---:|
| ISA-only | 87.8956% | 98.9899% |
| reference-isa | 87.8956% | 98.9899% |
| Mix | 87.8956% | 98.9899% |
| reference-ttgir | 43.5065% | 41.3901% |
| ttgir-only | 0% | 0% |

Mix 相对 ISA-only 的 accuracy/coverage delta 都是 0；因此 ISA 分支没有退化，但 Mix 绝对 accuracy 尚未达到 90%，本项目不能宣称质量目标完成。Mix TTGIR direct rate 仍为 0，ISA trigger rate 为 100%。质量运行中的 TTGIR 显式预算导致 42 个 TTGIR trace 记录为超时；这些结果没有影响 ISA fallback 的完整判断。

best-set 补充指标（当前主范围，仍需按文档语义单独解释）：

- hit：91.3021%
- precision：90.7813%
- recall：81.8275%
- strict recall：72.3529%

这些补充指标不能替代主 accuracy/coverage，也不能掩盖 87.8956% 的 accuracy 未达 90%。

### TTGIR native 完整五路径运行

最新运行：

```text
predictions/hard81-native-ttgir-v1/
validation/hard81-native-ttgir-v1/metrics.json
validation/full-isa-branch-consistency-native-ttgir-v1.json
validation/native-ttgir-policy-v1.json
```

使用 `configs/quality-native-ttgir-v1.json`，377/377 组完成，所有 worker exit code 为 0，无输入漂移或进程级 timeout。主范围的 116 个 TTGIR 原生方向中 114 个正确，方向准确率 98.2759%。

| 模式 | macro accuracy | macro coverage | TTGIR direct rate | ISA trigger rate |
|---|---:|---:|---:|---:|
| ISA-only | 87.8956% | 98.9899% | 0% | 100% |
| Mix/native | 88.9779% | 98.9899% | 55.1546% | 44.8454% |
| reference-ttgir | 43.5065% | 41.3901% | 0% | 0% |
| ttgir-only | 43.5065% | 41.3901% | 0% | 0% |

Mix 相对 ISA-only 的 macro accuracy 提升 1.0823 个百分点，coverage 不变；`quality_targets_met=false`，因此 90%/90% 目标仍未达成。由于评估器排除了 11 个 truth-incomplete pair，metrics 中 Mix direct rate 为 214/388；全量审计覆盖 399 个 pair，其中 Mix 直接 TTGIR 219 个、ISA fallback 180 个。`full-isa-branch-consistency-native-ttgir-v1.json` 和 `native-ttgir-policy-v1.json` 均为 `passed`，无 timing 读取，证据为完整 canonical JSON 比较。

### 独立 replay

```text
predictions/hard81-raw-ranges-v3/
validation/hard81-raw-ranges-v3/metrics.json
```

该批次在不读取 hard81 timing 的前提下，仅重放新的 raw primitive bound policy；377/377 组完成，结果与上面主指标相同，未制造 TTGIR direct 结论。旧完整运行和这次 replay 均保留，不覆盖。

## 4. ISA 等价与测试证据

### 抽样 oracle 等价

```text
validation/verification-final-v3-isa-equivalence.json
```

- 11 个真实安全请求；
- 11/11 comparisons；
- 11/11 完整 evidence matches；
- zero numerical tolerance；
- oracle 只在审计工具中读取原参考源码，预测 API 不导入参考项目。

### 全量运行内 ISA 分支一致性

```text
validation/full-isa-branch-consistency-v3.json
```

- 377 groups；
- 399 comparisons；
- 399/399 completed original-ISA comparisons；
- 399/399 Mix ISA fallback evidence 与 `reference-isa` 一致；
- `status=passed`；
- 完整 canonical JSON evidence 比较，无数值容差。

### 原pairwise归档测试（当前765项统一回归及8项恢复控制测试见第0节）

```text
logs/verification-final-v3.log
logs/tests/
```

- unit：56
- integration：1
- reference_isa_snapshot：102
- reference_isa：102
- reference_ttgir：372
- 合计：633 项通过。

参考项目专有、需要外部工程私有 fixture 的测试仍按 `docs/reference-test-map.json` 标记为未迁移，不能把 633 项称为完整上游回归。

## 5. 已记录的失败/中断批次

```text
predictions/hard81-restored-suite-v1/
```

首个全量尝试在 26 组后由于 `group_mm`/`top_k` 等 TTGIR LLVM geometry 分析 CPU 开销过大而主动 SIGTERM；ISA 输出已完成的部分被保留，运行明确标为 `interrupted_for_execution_optimization`，不能当成完整质量结果。

后续 v2 使用 explicit TTGIR budget、无默认 ISA timeout 和 frozen ISA evidence cache 后成功完成 377/377。

## 6. 既有pairwise主要缺口（非本轮待执行任务）

1. 原 pairwise/native Mix 主 accuracy 为88.9779%，低于原90%目标；上文87.8956%是旧interval策略/ISA-only口径，不能代替最新native Mix。不能通过删难例、改真值、调价或算子特例补齐。
2. TTGIR native direct rate 已恢复到主范围 116/252、全评估 pair 214/388；剩余大量 caller 是 `source_launch_geometry.v1`，而生产 TTGIR 模型只接受已证明的 `symbolic_python_caller.v1`/`host_ast_ssa.v1`。不能把不兼容 dialect 手工改名冒充合法 caller graph。
3. 46 个主根仅覆盖 36 个；13 个 ready group 未映射主根，63 条身份链路不足；这些完整性缺口必须继续单列。
4. `group_mm`、`top_k_per_row_prefill` 等大 geometry 仍可能达到显式 TTGIR budget；取消默认预算不等于解决分析效率，显式超时仍必须分类记录。
5. raw primitive ranges 已经完成独立复制和域保持；多数 TTGIR evidence 仍含 `mechanism_derived`/`scenario_assumed`/未实例化缺口，这些现在不再否决 TTGIR 原生方向，但仍需在诊断中保留，不能用 blanket scale factor 把它们包装成整算子保证。
6. 原 ISA 全量历史基线在不同语料上的 89.5612%/97.8724% 不能直接替代本次冻结协议；当前 native Mix 已高于同批 ISA-only，但绝对 accuracy 仍未达 90%，且 direct 子集在扩展/未映射范围上准确率较低，必须继续单列。

## 7. 运行入口和纪律

以下保留原 pairwise 验证入口。当前 native-ranking 已完成并按用户要求保存，入口与恢复限制见第0节。以下是旧 pairwise 兼容入口，不是重跑已完成冻结目录的指令；**没有任何新增 GPU 测试额度**。

```bash
cd /home/li/dcu/cost-model-mix
bash tools/run_verification.sh verification-final-v3
bash tools/run_quality.sh hard81-native-ttgir-v1 data/prepared/pools/hard81-restored-v2/manifest.json configs/quality-native-ttgir-v1.json
PYTHONPATH=src python3 tools/replay_bound_policy.py --source predictions/hard81-restored-suite-v2 --config configs/quality-raw-ranges-v3.json --output predictions/hard81-raw-ranges-v3
PYTHONPATH=src python3 tools/audit_run_consistency.py --run predictions/hard81-raw-ranges-v3 --output validation/full-isa-branch-consistency-v3.json
```

每次重跑使用新目录；不得覆盖冻结池、预测或评估产物。预测器不读取 hard81 timing。既有远程补测曾获用户授权使用智源，但第0节 GPU 预算已全部耗尽，不能追加；超算仍仅允许 `/public/home/scnethpc2653/lhd/cost-model-mix/` 下工作。所有补测保留原始样本、机器码审计、真实作业状态和完整日志。

本交接明确：native TTGIR 路由已在 377 组冻结运行中恢复直接判断，ISA 分支一致性和 native TTGIR policy audit 均通过；Mix 相对 ISA-only 有提升但绝对 90%/90% 目标尚未完成，后续不能以“direct rate 恢复”或“ISA 等价”冒称质量目标达标。
