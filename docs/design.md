# Cost Model 当前结构

更新：2026-11-07。当前 TTGIR 版本为 `ttgir-request-facts-and-reuse-v45`。本轮完成请求生命周期、复用编排、程序/frame 事实、逻辑坐标映射和决策事实的整理。最新验证与 21 个代表池选优见 [当前交接](../HANDOFF/README.md) 和 [结果报告](../../../validation/cost-model-structure-20261107/REPORT.md)。

唯一预测入口仍是 `api.Predictor`，独立评分位于 `scoring.py`，分层选择位于 `selection.py`。模型使用硬件原语校准和冻结的真实编译工件；输入 payload、算子标签和 GPU 赢家不进入预测。mix、ttgir-only、isa-only 及 fast/evidence 接口保持兼容。

```mermaid
flowchart LR
    A[冻结请求与输入哈希] --> B[ProgramFacts 与 SSA 证明]
    B --> C[FrameFacts 与当前绑定]
    C --> D[机制和几何 Plan]
    D --> E[当前 RAW、issue、wave、memory 调度]
    E --> F[独立评分与 DecisionFacts]
    F --> G[分层选择]
    G --> H[fast 或 evidence 输出]
    R[RequestAnalysisSession] -.事实和模板复用.-> D
```

请求级分析由 `execution.RequestAnalysisSession` 持有 mechanism、memory、packet 三个有界缓存。`output_scope()` 只改变输出策略；`execution_scope()` 负责激活分析会话，默认自行创建并在退出时清理。直接 `Predictor.predict()` 覆盖整个候选池；编译器 scorer 在同一请求的不同任务间激活同一对象。worker 的每次请求都有独立 token，同一路径的后续请求也会重新加载、清理并重建会话。分析失败或超时后清理共享事实；进程退出释放其所有状态。闲置 worker 只保留当前请求的有界状态，下一请求不能沿用。

程序与 frame 的边界在 `models/ttgir/analysis_context.py` 中显式维护：

| 对象 | 可持有的事实 | 不应放入的状态 |
|---|---|---|
| `ProgramFacts` | 编译整数引擎、按策略绑定的静态分析、坐标常性/选择证明、静态身份及 packet ownership key | 当前输入就绪、执行时钟、真实运行时 tensor 值 |
| `FrameFacts` | 当前绑定下的 interval、address form、predicate identity 和编译节点 | 其他 binding/epoch/pid/grid 的结果 |
| `ExpressionFacts` | 严格相同 SSA 图及上下文下的纯值事实 | 不同 ownership 的几何或调度结果 |
| `LogicalFacts` | 不依赖 layout 的整数证明和 demand | numerical payload、物理 owner 或内存效果 |

`FrameFacts` 的版本包含 bindings/sizes 版本、执行 epoch、pid、grid 和 symbolic 标记。改变绑定会使这组缓存一起失效。已解析程序的结构及模型配置在生命周期内保持不变。数值变化的 `coordinate_axes` 与证明变化的 `fact_axes` 是不同事实域，不能互相替代。

`HardwareInference` 负责硬件定价与 issue scope。`plan_reuse.PlanReuse` 按明确顺序尝试物理机制、局部机制、访存证书、未绑定程序上下文和精确 runtime frame。`Probe` 统一查找、容量及统计；`PlanTemplate` 统一复制可变容器、平移地址、重绑 allocation 与诊断位置。物理机制 key、memory prior key、候选上下文 key 和 frame key 各自保留原准入条件。相同价格模板只保存一次，不缓存已完成的执行时间。

`address_forms.AffineAddressForm` 与 `GeometryTranslation` 归拢地址形式及平移表示。完整 grid 的编译符号证明、当前 frame 的精确区间、以及不可见数据的 prior 签名保留不同域。地址平移还需 mask、对齐、相位、地址空间及 allocation 的证书。原子路由摘要必须实际构建成功才能写入相应缓存。

`coordinate_maps.py` 一次编译 broadcast、expand_dims、reshape、trans 等单输入 view 的逻辑坐标投影；地址和谓词节点绑定后直接调用专门函数。owner 映射、join/split 等不同职责仍由对应分析处理。`predicate_estimates.py` 维护 compiled literal、event probability 和 activity 路径；混合未知 boolean 的 activity 仍回到有事件身份的处理。`predicate_reference.py` 保留独立的慢解释器，用于差分检查和递归保守回退。

`models/memory_geometry.py` 是 TTGIR 与 Native 共用的精确整 wave/phase32 几何扫描。两种 IR 保留各自的符号类型、atomic 语义、debug location 和 LDS 附加信息；特殊 wave 大小及短 active 列表仍保留既有行为。

精确机制复用、纯编译图证明、整数事实坐标投影及 packet topology 复用不再借用循环采样或 runtime-data estimate 开关。是否允许共享由实际证明决定。运行时估计策略仍由 `analysis_policy.py` 和已有配置控制；本轮没有增加一组按算子或按优化点调节的开关，也没有改动原语 CSV。

`decision_facts.DecisionFacts` 在分析阶段捕获 DPP 资格、估计假设及机器语义，并随 Schedule/Region 独立聚合。`scoring.py` 导出 `analysis_semantics`，`selection.py` 通过该字段判断估计策略；对旧记录的 kind 映射集中在兼容边界。结构化地址抽象与旧命名均可识别。诊断裁剪不负责决定是否晋级 ISA；内部 source line 也不会再被缺失的外层位置覆盖。

以下特化必须保留其语义：global/LDS/atomic 和 returned-value 差异、实际 gfx936/DPP 下降、cumsum 三条下降路径、窄类型 LDS、canonical writer、编译期 mask 与 runtime prior、精确循环与采样摘要、single-witness 的低开销路径。循环的 2% 参数检查采样帧间的资源变化，不是整个循环或最终分数的误差上界。未知静态参数或不支持操作不能获得运行时数据先验。

packet 模板复用后仍重新绑定当前 alias、RAW、seed、输入就绪和 issue/wave/memory/control 状态。完整 stage 复用仍由 `StageScoreMemo` 在调用者和输入哈希验证后执行；每个真实调用 occurrence 按原顺序计费。强身份、超时/失败隔离和 read guard 保留。源码模块的合法 bytecode sidecar 探测允许在不存在缓存文件的部署中回退到源码，未知文件仍由防火墙拒绝。

本轮验证为 703 项模型检查、31 项编译器集成检查，以及 GDN/RWKV/decode 三组单 scorer fast/evidence 定向对照。21 个正式代表池只执行一次 fast，全部完整返回；未声称完成所有 shape、全部历史候选池或新的 GPU 精度/计时评估。冻结源码、逐候选评分与选中 TTGIR 均由新报告定位。
