# 归约/通道混合：两层独立优化假设

范围继续只有前一轮 9 个冻结池。分别核验 TTGIR、完整 ISA（确实请求了整个池时）、实际 mix；严格最优和 ≤3% 同报。r31 逐候选结果中 TTGIR 的最低分档在 9 个池都没有 ≤3% 方案，故不能简单关掉 ISA；r31 也只有 4/9 mix 近优。新验收的 tie representative 在读标签前以 selector 的同一规则冻结。</n
## r32：统一从 IR 预测事务包，而不读 ISA

- r31 `hc_head` 的 TTGIR 一个 2-wave 错选与 2-wave 近优的 HBM 成本一样（50321 ticks/CTA），ISA 真正宽包数据分别有较多 dwordx2 和 dwordx4；TTGIR 的 MemoryService 接口从未传递 same-width 满包匹配义务。只在所有 source packet 有完整满 wave、确证无额外装入 cache line 及真实合并足迹和包数一致时，才使用和 ISA 相同的 backing 条件。不能对半波、数据依赖掩码和重叠自身 lines 外推。
- TTGIR 目前先把多个 wave 的 active/phase 数平均再查表，只给 `plan.demand` 乘 topology，`issue_demand`/wave FIFO 仍用了未调整值。改为逐 wave 取独立 table 条件再聚合；对 mask 没有新概率，不把未知压成点。冲突物理仍由既有 LDS/bank 方案给出。
- 一个 operation 的多条 memory packet 旧 `issued_positions × interval` 把 disjoint wave 上的操作也累加到该 wave 尾；同时按一次实际运行时地址折叠重复请求可能减去了编译器实际发射的指令。参照本仓库 HCU `BufferLoadOpConversion`/`BufferStoreOpConversion`：vector packet 按寄存器成员展开。仅使用 SSA 同一逻辑坐标的结构性等价去重，区别 memory 事务与编译期可能的 CSE；每 wave FIFO 按自己的包相加。独立 VMEM burst 量测只在其真实连续、满幅包条件成立时使用。由 `HardwareInference` 生成事实，继续使用 core 的既有 Work/Flow/Loop，无第二个评分器。
- 未对编译器没有给出的选择强行保证，仍不因 TTGIR 当前低分而跳过 ISA。ISA 使用同一 packet 口径的已发射几何，不用 TTGIR 点分替代 ISA。

## r33：区分地址相邻、可向量化和具体 launch 类别

r32 TTGIR 0/9、完整 ISA 4/9、mix 4/9，均无实际执行代表的严格第一。对账 `mhc_bwd` 的 `0598329b`：预测 `buffer_load_dwordx4`，实际 32 条 `buffer_load_dword`。地址由 `tt.join → tt.reshape → arith.trunci` 合成。固定版 `lib/Analysis/AxisInfo.cpp` 没有 Join/Reshape 的 visitor；`AxisInfoExt.cpp` 新增的仅是 ExtractSlice，`getPessimisticValueState` 除非有 hint 否则 contiguity/constancy 均为 1。按 HCU `getContiguity(ptr, offset)` 把 LinearLayout 轴的 `contigPerThread` 以及这个已证实的 AxisInfo 宽度上限用于 buffer；mask 同理。不复制通用 C++ AxisInfo，未知其他 producer 仍走旧语义推导；显式 hint 不被错误压成 1。

ISA 的 `mhc_post` 宽指令看到某 wave 平均 42.67 active lanes，此值不是一种真实 wave。`merge_domain_geometry` 能由冻结 launch 的完整类计数得到满块、尾块的真实闭包；保留短小的物理 packet 类，先逐类查价格再加权共享服务，单 CTA 依赖使用已知类的上包络。只有归因相容的相同类才能跨 LLVM access 合并；不相容的仍使用原保守上界，不猜概率。以满 wave/半波混合反例核查。新增最低分档是否包含冻结最优的诊断，区分错排与精确同分处置。`mhc_post` 的 rank0 load 在实际 ISA 有 SMEM 路径，但没有独立 SMEM 完成价格，本批不把 VMEM completion 冒充成 SMEM 实测。

## r34：把 TTGIR 单个 SSA 访存的足迹与实际指令请求分开

r33 恢复了 `mhc_bwd` 见证的真实标量宽度，但 TTGIR 仍 0/9，ISA 4/9；`mhc_post` 从 +11.05% 降到 +5.81%，仍未达标。审计又定位到单位错误：源层 `Traffic.quantity` 对整个 SSA memory op 取 line union，多个物理 packet 即使请求同一 line 也只收费一次；ISA 按物理请求收费。`hc_head` 的宽 layout 一次访问多字段、另一个 layout 需要多次请求，旧 TTGIR 的每 CTA HBM 服务仍相同；`mhc_bwd` 的 TTGIR 与 ISA HBM 差距还达数量级。以 `Traffic` 的 unique lines 记录 compulsory footprint，不把它当实际独立请求的总服务；按已推导 VMEM 包的 line 数合计，再按匹配的包条件组合。只有现有已完成/容量可证明的 cache reuse 才切缓存场景，不猜 in-flight coalescing；区分请求量、量测和峰值。如果 source 请求增多但 HBM 扣费没有变化，取同一独立价表检验视为反例。
