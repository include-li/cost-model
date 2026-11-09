# Cost Model 当前结构

更新：2026-11-09。当前实现 `ttgir-bw1000-bounded-selection-v53`。775 项机制检查通过；固定九池三轮已终态，最终8返回/1 timeout。性能误判未全部解决，不能以机制检查代替性能验收。当前结果见[交接](../HANDOFF/README.md)和[完整逐算子报告](../../reports/ttgir-bw1000-20261109/REPORT.md)。

唯一预测入口为 `api.Predictor`，独立 stage/plan 评分位于 `scoring.py`，分层选择位于 `selection.py`。输入为冻结编译工件、真实实例及独立硬件原语；运行时 tensor payload 和 GPU 性能标签不进入预测。mix、ttgir-only、isa-only 与 fast/evidence 接口保持。

## 共享分析与两层事实边界

| 模块 | 职责 |
|---|---|
| `iterations.py` | 请求协调层；在 TTGIR/ISA 各自 read guard 中核查同源循环，只在两层均未知且依赖不可见 runtime payload 时授予迭代估算权限 |
| `models/grid_domain.py` | 从 SSA 推导 affine/congruence launch 类及准确基数；无法证明时保留显式符号域上界，不展开所有 CTA 或用几个数值点代替整个域 |
| `models/predicate_support.py` | Boolean 可行性、同一性及反条件；未知事件不赋予 0.5 等概率 |
| `models/resources.py` | 两层共用目标资源与已验证 launch 上下文 |
| `models/memory_service.py` | 匹配 opcode/缓存条件及明确缺测的字节通道参考，与 issue、依赖完成、有限 drain 分开 |
| `models/selection_bounds.py` | 固定推断 SSA/原语条件下的有限 CTA 资源/依赖包络；不是真实 GPU 置信区间 |
| `models/stream_cost.py` | 有限驻留 CTA 阶段资源日历，包含依赖尾部、服务约束及驻留释放 |
| `models/memory_geometry.py` / `bank_conflicts.py` | 共用 wave/phase 几何、未知共同地址平移的可行相位、affine bank 旋转范围与测量 cohort |

两层分别保留自己的 SSA/ISA 地址、布局、指令及资源提取。TTGIR 评分不读取候选 ISA 成本/资源。协调层核查的循环知识与评分读取域分开；缺源、普通未知参数或分析预算耗尽不能代替“两层同源次数均未知”的条件。

`runtime_analysis` 仍使用四个布尔配置，见 [运行与输出](runtime-output-modes.md)。历史名称 `sample_loop_geometry` 现在控制可证明的 affine/congruence 类摘要，不表示首/中/末采样或容差拟合。已知迭代次数优先使用精确证明；无法证明的工作保留机制缺口或显式范围。

## 请求、程序与 frame 复用

`execution.RequestAnalysisSession` 持有 mechanism、memory、packet 有界缓存；`output_scope()` 改变输出策略，`execution_scope()` 激活分析会话。直接 predict 覆盖整个候选池，编译器 scorer 在同一请求中共享会话。不同请求不沿用旧 token 的状态；失败、超时和取消不发布可复用的部分结论。

| 对象 | 可复用内容 | 绑定边界 |
|---|---|---|
| `ProgramFacts` | 编译整数、静态分析、坐标常性、选择证明和 packet ownership key | 编译图及分析策略 |
| `FrameFacts` | interval、address form、predicate identity 和节点事实 | bindings/sizes 版本、epoch、pid/grid 和 symbolic 标记 |
| `ExpressionFacts` / `LogicalFacts` | 严格相同逻辑 SSA 下的纯值、整数和 demand 事实 | 不包含不同 ownership 的几何、调度或数值 payload |
| `StageScoreMemo` | 输入闭包及调用合同相同的完整 stage | 代码/配置/校准、实际文件哈希及本 stage 的迭代合同 |

`plan_reuse.PlanReuse` 与 `PlanTemplate` 统一复用资格、查找、模板物化、地址平移及 allocation/位置重绑。`coordinate_maps.py` 编译 view 坐标映射；`predicate_estimates.py` 保留 literal 证明与可行 activity，独立参考解释器用于差分检查。代码中的历史 prior 命名不代表当前仍有概率先验。

地址平移仍需要 mask、范围、对齐、相位、地址空间及 allocation 证明。packet 模板复用后重新绑定 alias、RAW、seed、输入就绪和 issue/wave/memory/control 状态。每个真实 stage occurrence 按原调用顺序计费；不复制跨 layout 的完整调度结果。

## Layout 下降与物理调度

显式 LinearLayout 的 codomain 按最高置位求2次幂，保留 XOR basis 的完整覆盖。ushort load/byte store 使用真实 opcode 匹配同路径/宽度有限 burst。严格 FP32 divide 用源支持的 scale/refine/fixup DAG，与 arcp/fast 分开；不读取候选 ISA。

TTGIR 依据实际 ownership 和下降机制定价。pure-lane layout conversion 使用 shuffle；跨 wave、scratch、窄类型、DPP 及 scan/reduction 下降分别保留其语义。资源估计区分已证明 packing、物理 VGPR 寿命范围和软件转换临时值，不添加固定 reserve；未证明的 backend 选择通过 witnesses 保留。

Native CFG 使用 immediate-dominator 树和区间包含判断支配关系，避免为每个 block 保存完整祖先集合。循环证明按需物化前驱视图；仅查询 kernel 名称时读取 compiler metadata，避免解析整份 ISA。

Native 调度使用同一物理状态 transfer，跟踪 RAW、端口、服务日历及有序 counter queue，在 join 处以单调支配合并可行状态。分析预算耗尽与粗控制上界显式披露，不以 128 条路径截断代替完整控制分析。

effect 分段传递累计 demand 与完成时刻；CFG 保留共同阶段前缀，提前返回不抹掉唯一支配工作路径的阶段，互斥分支不串加。

有有限 launch 时，`stream_cost` 调度驻留 CTA 的阶段链；TTGIR 阶段资源工作量按 launch 类基数加权，依赖尾部保留上界。没有有限 grid_shape 的上下文分支仍保留 `tail+(L-1)*service`，不能将它描述为当前所有 launch 的统一公式。模型分数不承诺 GPU 绝对耗时。

## 决策事实与证据

`DecisionFacts` 独立聚合迭代估算、runtime 数据范围、循环摘要和 backend 不确定性，`analysis_semantics` 在 fast/evidence 中保留相同决策信息。未知谓词使用可行性，未知 bank/原子路由使用结构或实测条件范围，不作随机 residue、uniform16 分布或利用率拟合。

single-use 同类型/布局 FP32 mul→add 保留原成本，并记录源支持的可消除资源/依赖端点。TTGIR `score_bounds` 汇总 DPP、packing 与这些固定模型端点；范围重叠按需进入 ISA，分离仍可直接返回，不默认全池 ISA。最快实测带宽不是已证明的芯片理论上限，typed liveness 也不是真实 allocator，因此这些范围不是实际 GPU 时间的严格界。

`selection_proof_obligations` 在 fast/evidence 中保留 runtime 可行界和缺测 opcode 带宽义务；存在义务时 `full_pool_optimality_supported=false`，返回布局只表示条件执行代表。

两层分数不混排，未知与并列分开。backend 歧义仍参与分层精化，不能用 runtime estimate 开关屏蔽 ISA。读取受声明闭包与文件哈希保护，候选工件与校准变化后重启模型进程。

775 项机制检查通过只证明已执行的机制合同。最终九池严格 Top-1/近优计数未整体改善，普通 reshape 的真实最佳仍被 TTGIR 排除，Qwen 在 ISA 超时。没有新 GPU 计时或完整78/83入口验收；旧版本完整报告只保留各自历史意义。
