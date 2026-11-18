# Cost Model 系统重构：需求确认与设计讨论

> 本文保留初始讨论记录，不覆盖后续用户指令。2026-11-18 的当前需求和实现见 [requirements.md](requirements.md)、[design.md](design.md)；已按用户要求停止，目标尚未完成。

日期：2026-11-17。本文保留 Q1–Q14 的需求确认及源码核查依据，完整方案见[方案汇总](cost-model-reconstruction-plan.md)。历史访谈和旧 ADR 仅作为背景；与本次用户明确要求冲突的内容不沿用。

## 用户已明确的边界

- 参考 `/home/li/dcu/compiler/flagtree-layout/cost_model`，实现位于 `/home/li/dcu/compiler/flagtree-cost_model/cost_model`。旧评分核心需要独立重写；可靠的解析、映射、输入、存储、会话和独立硬件数据可以复用。
- 比较对象是同一逻辑算子、同一合法可比实例下的完整 Layout 执行方案，包括预处理、中间 kernel、后处理及实际调用次数。每个候选有唯一身份，独立评分，保留完整记录。
- 每个完成评分的 Layout 必须有明确确定的数值分数；不能分析的候选标注原因，不计入选优分数，不能用占位数值伪装有效分数。按用户 Q8 最新决定，直接用成本作为分数，在同一评分域内选最低分；本项替代最初“最高分获胜”的表述。目标是 Layout 选优质量，不是拟合 GPU 绝对耗时。
- TTGIR 优先。唯一最优且无未知时直接选择；否则 TTGIR 最优集合与未知候选全部进入 ISA 精化。不同层不混排、不经验加权；中间阶段不按身份丢弃并列候选；最终保留并列和选择依据。
- 事实提取、硬件参数、成本估计、排名决策四项职责分开。成本反映事务、向量化、LDS bank/通信、物理指令、依赖/并行、资源/occupancy、可证明复用、launch/grid/wave 和完整执行方案。
- 禁止算子/case/历史赢家特判、算子延迟拟合、谓词概率、随机 bank residue、拟合利用率及固定经验权重。未知不能按零成本、已证失败或确定劣势处理；模型包络不冒充真实 GPU 时间严格界。
- 分析有界，不展开全坐标、全 CTA、全执行路径。缓存绑定产物、输入、设备、模型与硬件参数身份。保持 Predictor、批量回调与结果协议兼容；fast/evidence 评分与决策相同。
- 新模型使用独立版本与缓存身份，旧模型与校准快照保留用于对照。先确认需求和方案，再逐步实施。
- 只关注 Graph Replay，完全不建模或验证普通 Host Launch。允许为落实新协议进行必要的编译器适配修改，保持公开接口兼容。
- 不允许补测硬件原语；只复用现有独立数据，记录并汇报需要补测的内容。质量验证只使用 55 算子完整候选池，不使用旧池，也不引入额外实例集。
- 不新增 estimated 等常规建模标签。物理指令数、缓存行为、Bank Conflict 等需要直接建模并参与分数计算，不能因其需要建模就一律拒绝评分。
- 数据依赖掩码或无规则 gather 仍应尽力推导，先保留 SSA/Layout/地址约束；仅对剩余未知部分按约束下最大可行事务数或冲突度计价，不将全部访问一律套成最坏模式。
- 如果 TTGIR 识别到确实必须读取运行时数据才能确定的执行路线或不确定循环次数，立即结束整个算子的模型判断，不进入 ISA，不从其余候选中制造赢家。普通候选缺价/失败与这种算子级停止不同。
- 保持结构简单，只保留评分、选择、原因及外部兼容必需的信息；不能将建模过程扩展成大量分级状态、重复检查或情景标识体系。

## 核查范围与基线

工作目录主仓库分支为 `cost_model`，当前提交 `cfc7a072b`；子模块最初为空，现通过本地参考仓库初始化到主仓库记录的 `576e3bd4a2f0b00dd160b1a4cf3eac3e6f7b5360`。GitHub SSH 源返回 `Repository not found`，因此复用了本地仓库对象，没有更新 gitlink、创建提交或带入参考目录的工作区内容。参考目录保持只读。

已读工作区交接、参考模型交接/约束/当前缺口、需求及设计文档、历史 ADR；已核查 Predictor、独立 stage/plan 评分、分层选择、输入/存储、请求会话与 stage 复用、完整 caller 绑定、TTGIR 解析和 ownership 接口、TTGIR lowering/资源/评分入口、ISA 提取/评分/精化、访存几何和独立原语查询，并读取相关选择和输出测试合同。大型分析器已按接口与关键实现定向阅读，后续进入具体设计分支时继续核查相关实现；不宣称逐字穷尽所有辅助模块或完成新性能验证。

初始化后的子模块 `HANDOFF/README.md` 引用 `ACTIVE_OPTIMIZATION.md`、`requirements.md`，但这两份文件不在该提交的 checkout 中；本轮读取的是参考目录中的对应现有文件。它们的历史任务/预算不能视为本轮新授权，用户本次要求优先。

## 已核实的数据流与差异

1. 主链为 `Predictor._predict → selection.select → _score_candidate → score_plan → score_stage`。编译器通过批量回调按层供给产物，最终由 `select_prediction` 接收结果。保留这些接口不等于必须保留旧核心计算。
2. 旧 `selection._tiers` 按 `score` 升序，取最小成本。用户 Q8 最新决定继续使用“最低成本分数最优”，不需要负号变换或另设方向字段。旧包络/witness 逻辑仍需按新协议重新审视。
3. 旧选择不仅依据名义点分，还使用后端 witness 和包络重叠形成未知/精化集合。本次需要明确不确定性何时影响评分资格及晋级，不默认照搬这组机制。
4. `scoring._ttgir_plan/score_plan` 将 launch 记为 `uncalibrated_serial_launch` 公共偏移；不同 launch 数通过 `comparability_key` 隔离，没有实际 launch 定价。因此不同 kernel 数方案的直接比较仍有缺口。
5. `execution.fast_prediction` 删除完整 `candidate_scores`，只保留 `selected_score`。用户本次逐候选输出要求需要紧凑分数表；详细证据仍可按需输出，不能增加另一条计算路径。
6. 两层 `cache_scene` 均以 allocation footprint 和独立容量曲线选择场景，并注明这不是实际命中证明。这不能直接当成已知缓存状态。新模型需明确执行上下文和复用证据条件。
7. `models.resources.context` 依据 VGPR、LDS、waves 和 block 上限算 residency；TTGIR VGPR 来自 typed liveness，ISA 使用产物资源。TTGIR 分析不能读取候选 ISA 资源；推导依据写入成本解释，不新增 estimated 状态。
8. `models.stream_cost.resident_stream` 对 blocks 逐个维护驻留及阶段队列；仅改成阶段 API 不会自动获得与 grid 大小无关的复杂度。新聚合需要真正的 grid/domain 摘要。
9. `primitive_tables` 的表加载、内容绑定与查询可复用，但同文件还包含缓存平台拟合、最近访存几何选行以及缺条件时 factor=1 的路径。复用数据设施不代表接受其全部定价假设。
10. Predictor/stage cache 已绑定多项内容身份；TTGIR program/resource 的内部 key 仍主要按文件路径。本次不能只核查最外层 cache 而忽略内层复用绑定。
11. 编译器接收器要求所选有效分数有限，并检查候选及选择层状态；用户决定直接用最低成本分数选优，可保持原数值方向。仍需审计协议适配，不能因此声称所有旧工具自动兼容。
12. 编译器 `model_adapter.baseline_preflight` 在 B0 TTGIR 超时且 ISA 有分时，会把后续 pool mode 改为 `isa-only`。`model_worker.completed_score` 会清除超时/失败记录中的分数。这两项均位于本次指定 Cost Model 目录之外，决定严格分层与失败输出的集成边界。

源码入口：

- `src/cost_model_mix/{api,scoring,selection,execution,inputs,storage,stage_scoring,compiler_graph}.py`
- `src/cost_model_mix/models/{resources,stream_cost,memory_geometry,memory_service,primitive_tables,calibration_lookup}.py`
- `src/cost_model_mix/models/ttgir/{ttgir_ir,linear_layout,coordinate_maps,ttgir_hardware,ttgir_model}.py`
- `src/cost_model_mix/models/native/{extract,model,calibration,scheduling}.py` 与 `src/cost_model_mix/native_ranking.py`
- 父仓库 `third_party/hcu/backend/layout_search/{model_adapter,model_worker,selection,score_evidence,resources}.py`

## 第一轮已确认：Q1–Q5

用户已逐项答复，以下为有效决定，替代第一轮建议中的不同内容。

- **Q1**：同意。不能分析的 Layout 标注原因，不计入选优分数。常规硬件建模与运行时控制导致的算子级停止，已在 Q6 进一步明确。
- **Q2**：允许必要的编译器适配修改，不限于第一轮列出的一处分支。此授权服务于本次 Cost Model 重构及协议落实，不扩展为改写候选生成或算子。
- **Q3**：只关注 Graph Replay，完全不管 Host Launch。第一轮建议的双执行模式与普通 Launch 验证不采用。
- **Q4**：不允许补测原语；需要记录并汇报补测缺口。不能因当前数据缺失而自行启动微基准。
- **Q5**：仅使用 55 算子完整候选池，不管旧池。不采用第一轮建议的旧池性能回归或额外留出实例。现有机制单测可用于实现检查，但不是引入旧性能池作为质量验收集。

已只读确认主产物目录下恰有 55 个算子目录，并抽查单 kernel 与多 kernel 的 `operator-graph.json`，包含真实调用次序、grid、stream、参数及 storage 绑定。未读取逐候选性能标签来决定模型规则；已有交接中的有效计时/无计时数量仍待评估准备阶段核验。

## 第二轮已确认：Q6–Q10

**Q6：直接建模；真实运行时控制在 TTGIR 结束整个算子判断。** 用户不接受 estimated 等冗余标签，要求物理指令数、缓存命中、Bank Conflict 等硬件行为直接建模；Layout 可判断就直接给分。如果识别出确实必须读取运行时数据才能确定的执行路线（例如 HBM 数值决定走 A 或 B）或不确定循环次数，则在 TTGIR 结束整个算子的模型判断，不再将该问题送入 ISA。不能把这一决定扩大成“出现普通 tt.load 或缓存行为就停止”；掩码和无规则动态 gather 按 Q11 尽力推导评分。无法分析某候选的普通缺价/超时等仍按 Q1 处理，不等同于已证运行时控制。

**Q7：ISA 精化只选有效子集。** 用户同意：A/B 在 TTGIR 并列最优，ISA 只能给 B 有效分数时，选 B；A 保留 TTGIR 分数和 ISA 失败原因，不参与最终 ISA 排名，结论限于可评分子集。若晋级集合全部不能 ISA 评分，模型不返回赢家；执行层可按原合同明确回退 B0，但不是模型选优。不自动恢复 TTGIR 并列代表，也不补晋级已淘汰的 TTGIR 后继层。此决定替代旧的部分精化恢复 TTGIR 集合规则。

**Q8：直接选最小成本分数。** 用户拒绝负号变换，要求成本 120 比 150 小就选 120。直接使用成本作为分数，越小越好；无需额外归一化或方向标识。

**Q9：精确同分，最终才选稳定执行代表。** 用户同意：只有计算后的点分相等才并列，不设实测百分比或经验接近阈值；中间并列集合全部保留；仅最终并列时按稳定 Layout 身份选执行代表，保留完整并列集合。身份不进入分数。

**Q10：共同加性成本可有据省略，缺少差异价格则不能填零。** 用户同意：仅关注 GPU 侧 graph 节点执行、kernel 工作与依赖，不计 CPU 的 graph 构建/捕获/发射。缺价项只有在有证据支持为 Layout 不变的共同加性成本时才可省略，同时保留说明；不能只因节点数相同就认定共同开销。graph 节点、调用结构或依赖变化引入无法定价差异时，标为该域不可评分并记录所需 Graph Replay 原语和条件，不实际补测。

用户特别强调架构和输出要简单，不增加不必要的标识与符号。四项职责并不要求建立四套框架、插件注册器、复杂场景树或新的状态枚举。

## 第三轮已确认：Q11–Q13

**Q11：数据依赖访存也应尽力推导评分。** 用户明确：共同基址未知而连续性、事务或 Bank 规律可推导时正常建模；对于极端的数据依赖掩码、无规则 gather，也应尽力推导估计，不能直接放弃评分。本项否决了第三轮建议的“无法确定访存几何就直接结束整个算子”。Q6 的真实执行路线与循环次数不确定仍在 TTGIR 结束整个算子判断；普通访存不确定性不能直接套用该规则。剩余未知访存的确定取数规则已在 Q14 确认。

**Q12：同意单一的机制成本流程。** 从 SSA/类型/Layout/地址和依赖提取物理工作，使用现有独立硬件参数，结合指令发射、依赖完成、访存服务、同步、资源争用和驻留约束计算 kernel 完成成本，再组合真实 Graph 的完整方案成本。阶段、循环、Grid 使用摘要，不逐 CTA/全路径展开；不引入经验权重，不用全 kernel 单一 max 抹掉阶段/尾部差异。快速输出和详细解释共享同一数值及决策逻辑。

**Q13：同意 55 池验收口径。** 报告严格 Top-1、所选代表 regret、3% 近优比例、总体返回率和分析耗时；所有 55 算子保留在总表，明确停止、失败、无分数及无可靠计时等情况，不删分母提高全池成功率。可评分/有返回子集的质量单列。3% 仅用于结果统计。用户未另行指定硬性准确率或耗时上限，不继承旧 90% 等门槛。

## 最终确认：Q14

**Q14：同意约束下的保守访存成本。** 先充分利用 SSA、Layout、地址等价/平移、连续性、掩码、索引范围及复用约束；对于剩余未知部分，采用这些约束下最大可行事务数或冲突度计价。已证明的合并、广播和复用保留，不能将全部请求改成最坏访问；缓存缺少复用依据时不预设命中。不引入概率、随机地址、经验加价或额外状态标签，解释中说明取数依据即可。用户已接受这种处理可能高估部分候选的取舍。

文档维护：确认后的术语即时进入 `GLOSSARY.md`；有实质架构取舍时才新增 ADR。
