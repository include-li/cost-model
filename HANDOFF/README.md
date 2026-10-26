# cost-model-mix 当前交接

## 0. 独立评分选优：Q18已确认，本轮按用户要求结束（2026-10-26）

**最新用户指令：**“Q18：同意，你记录了Q18我的回答之后请更新相关HANDOFF文档，然后结束工作不再修改代码”。该指令替代此前“继续工作直到完成优化并达到目标”的执行要求。**本轮只记录确认、更新交接后结束；不再修改代码，不实施Q18，不启动新测试或远程任务，也不等待后台任务完成后继续优化。** 尚未实现或未达标不意味着可以自行恢复工作；恢复实施需要用户新的继续指令。

用户已完成grill-with-docs **Q1–Q18确认**。Q1–Q17的既有需求和设计见`docs/requirements.md`、`docs/independent-scoring-design.md`及ADR-0008/0009；**Q18新增确认以本节为准，尚未同步为代码实现或新的实验结果。** 先前用户偏好为集中修改代码后成组验证；当前停止指令优先。

### Q18：已同意的评分语义，尚未实施

- 独立评分主路径允许转向**原ISA模型的原生相对排序分（native ranking score）**，继承原模型已有的循环/CFG近似和数值机制，不再把“每个分数都是完整、已实例化的预测耗时”作为主路径的必要条件。目标是保持选优质量，而非准确预测绝对耗时。
- 最大程度沿用原ISA判断中的数值与核心机制，包括既有单侧形式`F = T + (L - 1) * S`及原价格、依赖、资源、occupancy和流式机制；**坚决不新增经验混合权重**，不通过hard81实测胜负调价、调门控或增加算子特例。
- 必须明确披露沿用的循环/CFG近似和适用性假设，不能把相对排序分宣称为准确或完整的耗时。缺价格、缺工件、执行失败、原模型真正不能评分的layout仍须明确列出；执行超时/错误不能伪装成模型证据不足。
- 既有严格完整成本评分可以保留为诊断选项；Q18不等于把未证明的单次迭代成本包装成完整成本，也不授权静默删掉原模型本身的适用性限制。
- 选优质量验收目标不变：同冻结池、同真值和同评估协议下，macro全池实测最优3%以内成功率**≥90%**，且不低于旧Mix和原ISA-only执行选择；无选择计失败，未判断候选的真值不得删除。
- **实现边界：当前代码和下列v4、真实60候选CPU对照仍使用Q18之前的严格完整评分策略。Q18仅获确认，未实现、未验证，不能把已有结果归到native-ranking方案。**

### 已交付实现与当前代码边界

- Predictor/CLI/suite/候选准备已有显式开关`--selection-strategy pairwise|independent-score`，旧默认仍为`pairwise`。新路径按实际k独立评分，支持至少60个候选；旧两候选API不因规模验证而放宽。
- TTGIR阶段保留已确定候选的并列最佳集合W，与未判断集合U一起进入ISA；若代表候选在ISA全部失败，按TTGIR次序补入后继。从可评分、同域且证据充分的候选中选优，无法判断名单单列，不跨TTGIR/ISA层混排数值。
- `launch_projection.py`/`scoring.py`验证既有`source_launch_geometry.v1`的源码、producer、依赖、本层TTGIR身份、shape绑定和单launch范围；不读取native或timing来补上层证据，不伪造host graph。
- `native_recurrence.py`按真实CFG回边证明物理标量self-loop精确重复次数；`native_expansion.py`只展开不相交、单入口/单latch/无提前退出且物理递推次数精确的多块loop，仍调用原`schedule_paths`及逐条原price lookup。虚拟控制边不收费、不加入resource demand；动态、嵌套、重叠、缺价格或不完整lookup仍拒绝。这是当前严格策略，不是已实施Q18近似。
- `comparison_domain()`仅对已经原caller validator核验hash的`compiler_state_sources`/`native_registry_sources`作内容hash及集合顺序规范化；保留hash、多重性、声明字段、cache/serial/selected constants等其他证明语义和完整原始证据，不放宽真正不同的公共工作/launch数域。
- 非零launch缺native body、未展开callgraph或非有限work明确拒绝；不能把空工件当0分。预测请求不含实测timing/winner/gap，测时只用于独立评估。
- `src/cost_model_mix/models/isa_reference/`原ISA快照及原语价格未改。`tools/run_independent_parallel.py`使用最多2个持久CPU进程；组内模式共享缓存，不把并发/缓存耗时冒充模型算法加速。`tools/run_large_pool_comparison.py`保留旧API全pair图、原ISA循环复核及完整压缩pair证据。

### 最新统一验证与完整质量：live-v4已结束，目标仍未达成

本次文档更新只读核对时间为**2026-10-26 10:55–10:58（Asia/Shanghai）**。`predictions/hard81-independent-score-v4/run_manifest.json`为`finished`，`statuses.json`为**377/377组完成、组级退出码全部0**，`mutated_files=[]`，评估`evaluation/metrics.json`已存在。冻结主池为`data/prepared/pools/hard81-restored-v2/manifest.json`；主评估364组，真值缺失0。这是同池/同校准/同旧基线的真实live重算，不是replay或导入旧分数；TTGIR预算60秒、ISA无预算、两个持久CPU进程。

| 模式 | macro选优成功率 | macro返回率 |
|---|---:|---:|
| independent-score Mix | **68.8690%** | **71.7402%** |
| independent-score ISA-only | 60.2614% | 63.2843% |
| independent-score TTGIR-only | 60.3980% | 63.2516% |
| 旧pairwise Mix选择对照 | 88.2073% | 100% |
| 原pairwise ISA-only选择对照 | 87.8922% | 100% |

`absolute_target_met=false`、`quality_targets_met=false`、`required_baselines_complete=true`。**不能宣称优化目标完成。** 这些是多候选选优口径，不是下文旧pairwise分类accuracy/coverage；完整单侧成本与公共域要求造成的可选性损失仍存在。v2/v3结果保留在各自冻结运行目录，但不再作为最新质量状态。

第三批4文件已部署，来源`/tmp/cmm-native-expansion-domain/`，收据`logs/independent-native-expansion-source-batch.json`；不得重复手工合入。`logs/independent-native-expansion-v1-tests/`统一套件：unit158、integration4、ISA snapshot102、reference ISA102、TTGIR372，合计**738项通过**；快照hash检查和11例完整oracle等价通过。CPU60结果`validation/independent-cpu60-native-expansion-v1/`与最初60个数值/比较契约逐项相同。测试通过不等于质量达标。

主控制链`bash tools/finalize_native_expansion.sh /tmp/cmm-native-expansion-domain`已结束，`logs/independent-native-expansion-batch.log`各stage均exit0，末尾`native_expansion_stage_exit_code=0`；完整质量日志为`logs/independent-native-expansion-live-quality.log`。退出0仅表示流水线完成，不表示90%达标。先前仅等待的旧控制进程已被替换，收据`logs/native-expansion-controller-superseded.json`，不是模型失败，也不是待执行的代码合入。

严格策略的诊断仍有效：`logs/independent-symbolic-eligibility-audit.log`和`/tmp/cmm-symbolic-eligibility.json`中，combine_topk因`iteration_memory_feedback_or_publication_not_certified:hcug.buffer_store`、moe_align因`unsupported_symbolic_memory_site:hcug.buffer_atomic_rmw`不满足原完整符号profile条件，且非program-id均匀计数。不能直接把原符号机制的一次迭代数值当成完整成本；Q18允许的是明确披露原模型近似的排序语义，并非声称这些完整性证明已经成立。

### 60候选证据、已完成GPU补测与现存后台CPU任务

- CPU工程基准`validation/independent-cpu60-v1/metrics.json`真实评分60个不同合成native工件：独立ISA60次、旧全pair1770次，同选候选0；冷/热2.946/1.151秒，旧比较62.262秒（不含初始化、非独占宿主）。当前源码60个分数/比较契约已核验不变，最新证据为`validation/independent-cpu60-native-expansion-v1/`；这不是GPU性能。
- hard81实际仍是366个双候选组和11个三候选组；取消候选截取不意味着存在真实60池。`hard81-independent-all-v1`准备结果551记录/377ready组；主质量仍用冻结`hard81-restored-v2`，不能混换基线。
- **新增GPU测试预算已全部用完：2个算子、每算子60配置，共120次尝试，失败计预算。不得增加第三个算子、补填失败额度或追加布局配置。** 第1算子affine2d全部60配置编译失败，证据`predictions/score60-zhiyuan-raw-v1/`，不是有效性能结果。固定FlagTree HCU扩展无条件索取缺失的`HCUMFMALayout/HCUWMMALayout`导致失败；native SHA仍为`d595ac09880229a3016fc415c0e6f9b813220e09242c20350b5b6ebfeb5c0114`。
- 第2且最后算子rowwise_center：固定FP32 `[1024,1024]`、grid `[256]`，**60/60编译、正确性和30轮旋转交错设备事件采样成功**，共1800个映射事件，准备后60个distinct/correct候选。原始证据`predictions/score60-center-zhiyuan-raw-v1/`，`collection.json`为finished、wrapper exit0、60 sampled；池为`data/prepared/pools/score60-center-zhiyuan-v1/manifest.json`，`real_sixty_candidates=true`。Profiler的duplicate-flow-start warning保留，脚本已核验正时长事件总数、顺序映射及无意外设备活动，不冒称独占。
- 仅使用进程内非矩阵名称guard：`experiments/score60/non_matrix_gluon_bridge.py`；实际矩阵layout构造立即拒绝，IR/ISA核验没有矩阵算子，不猜MFMA语义、不修改共享编译器文件或passes。CPU-only Blocked/Slice roundtrip日志`logs/score60-center-cpu-binding-probe.log`；准备日志`logs/score60-center-prepare.log`。测时与预测请求隔离。
- 智源最终任务目录`/root/lihaide/tle-dev/experiments/cost-model-mix/score60-20261026-center-gpu2`，自有容器`cmm-score60-lihaide-20261026-center-gpu2`，GPU2/renderD130、PCI`0000:55:00.0`、80CU；上游/work只读，仅任务目录可写。**GPU锁已释放、容器已停止，所有GPU工作已结束。** 未修改LLVM、编译器、驱动或他人环境；不操作`layout-current-*`等非本任务资源。
- **已有后台CPU对照仍在运行，不是本轮新启动：** 2026-10-26 10:55只读核对，`tools/finish_score60_center.sh`（PID87969）已经结束等待，正在执行`tools/run_large_pool_comparison.py`（PID94951）。输出`predictions/score60-center-zhiyuan-model-v1/`，`run_manifest.json`仍为`running`；包含三个独立模式、旧Mix/原ISA-only全pair选择、完整压缩证据和独立评估。日志`logs/score60-center-batch.log`已到configuration exit0，尚无完整最终质量结果。**不得将GPU采样完成或运行目录存在冒称模型达标。** 本轮不终止该既有CPU任务、不重复启动、不修改其代码/输入，也不为等待结果而延长本轮工作；之后读取时须重新核对状态。
- microbench线程`01a173a7-65bb-7da0-8f4b-47bc9ac69b15`已被告知本项目不再用GPU，独立使用GPU7并遵守同`gpu.lock`；compiler/layout线程`01a17412-b6dc-7810-8c40-6362e148fbfd`不修改本项目。这里仅记录边界，不授权本轮继续协调或启动任务。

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

### 原pairwise归档测试（当前最新738项见第0节）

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

以下仅保留已有入口便于后续查阅，**不是本轮继续执行的指令**；当前按第0节用户要求停止代码修改和新任务提交。

```bash
cd /home/li/dcu/cost-model-mix
bash tools/run_verification.sh verification-final-v3
bash tools/run_quality.sh hard81-native-ttgir-v1 data/prepared/pools/hard81-restored-v2/manifest.json configs/quality-native-ttgir-v1.json
PYTHONPATH=src python3 tools/replay_bound_policy.py --source predictions/hard81-restored-suite-v2 --config configs/quality-raw-ranges-v3.json --output predictions/hard81-raw-ranges-v3
PYTHONPATH=src python3 tools/audit_run_consistency.py --run predictions/hard81-raw-ranges-v3 --output validation/full-isa-branch-consistency-v3.json
```

每次重跑使用新目录；不得覆盖冻结池、预测或评估产物。预测器不读取 hard81 timing。远程补测已获用户授权可使用智源（资源协调与小预算见第0节）；超算仍仅允许 `/public/home/scnethpc2653/lhd/cost-model-mix/` 下工作。所有补测保留原始样本、机器码审计、真实作业状态和完整日志。

本交接明确：native TTGIR 路由已在 377 组冻结运行中恢复直接判断，ISA 分支一致性和 native TTGIR policy audit 均通过；Mix 相对 ISA-only 有提升但绝对 90%/90% 目标尚未完成，后续不能以“direct rate 恢复”或“ISA 等价”冒称质量目标达标。
