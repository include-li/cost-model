# BW1000 TTGIR：归约结果就绪与 CTA 发射

这次改的是可由 TTGIR、调用绑定和目标定价表共同证明的依赖，不以算子名、候选 ID、候选 ISA 或 GPU 标签决定分数。对照组是[全量 55 池的 C 类](full55-returned-layout-misses-v60-ttgir.md)：首轮 5 个池都没选进 3%，其中一个是同分误选，不是全部近优都被排到后面。

## 证据和边界

- [海光光合开发者社区](https://developer.sourcefind.cn/)的 BW1000 产品资料与 [FlagGems 海光优化说明](https://flagos-ai.github.io/FlagGems/zh-cn/optimization/hygon/)用于核对目标和 wavefront 编程模型。实际模型的 `gfx936`、wave64、80 CU、64 KiB LDS 来自智源设备枚举。资料未提供足以替代本地测量的发射或返回 tick，不能把相似 AMD 架构的性能数字搬来使用。
- [AMD GCN cross-lane 指令说明](https://gpuopen.com/learn/amd-gcn-assembly-cross-lane-operations/)区分了走 LDS 硬件的 `ds_bpermute_b32`、DPP 和实际读写 LDS 地址。以本仓固定 HCU 的 `Utility.cpp::shuffleCommonImpl`、`TargetInfo.cpp::warpReduce` 和 `ReduceOpToLLVM.cpp::loadReductionAndPackResult` 确定实际 lowering；前两种交换和最后的 scratch 读取不是一个事件。最后的标量 scratch 读取是在发布屏障之后，每个 wave 有自己的读取完成。不能从 GPUOpen 的架构示例推导 gfx936 的时延。
- [GPU3 校准接入](bw1000-gpu3-integration-20261122.md)包含匹配的 wait/Barrier 对照。原子从独立的 `ttgir_atomic_burst_887246_v2.json` 获得 `last issue` 和 `done` 两条曲线。无返回路径的一波短序列在测得的 14 组地址条件中的 N=1/2/4 具有相同斜率；大批的 `last issue` 已含背压，不能再把它当作每条指令占用的时间。直方图的实际数据分布仍未知，不以其实测 layout 快慢反推冲突概率。
- [AMD 占用说明](https://gpuopen.com/learn/occupancy-explained/)只用来厘清概念：能同时驻留的 wave 多，并不保证在等依赖时总有可发射的 wave。保留当前 BW1000 的均衡 SIMD 放置和 CTA 回填场景，不用常量「高占用奖励」替代发射与完成时钟。

## 修改的时钟

1. **固定任务维，保留不固定的 token 维。** 如果统一仿射分析失败，只尝试最多八个由短 launch 维控制的精确切片。SSA `select`/`scf.if` 分支由固定坐标证明；整数截断需证明所有剩余坐标都不回绕。区域和 mask 都按分支重证。没有这个证明仍用原符号包络，不能抽一个 CTA 当全网格。某切片内固定指向只读权重的地址可以共享已完成缓存填充；同切片内随 token 变动的输入不能冒充固定地址。
2. **允许本 wave 消费已经发布的标量。** 仅在可证的一条 `ds_read_b32`、同一标量地址、每个 wave 都发射、无校准的整组折扣、无部分 LGKM 等待时拆分隐式 scratch 的最终读。每 wave 保留自己的端口工作和完成时钟；所有 wave 仍汇合为整个 SSA 的完成及 LGKM 队列事件。无充分的 scratch 生命周期证明、layout 变换无法匹配 ownership、或者超事件预算，继续使用原聚合图。
3. **每包完成后做局部计算。** 可验证的 VMEM/LDS 读包可经过 `bf16 → f32`、相同寄存器的平方，再沿真实按线程归约次序消费。整值、跨 wave 交换和屏障的边不删；循环仅在各自的源作用域内配对，不跨 latch 搬运包 token。上限是 64 条局部折叠边；无法证明价格守恒或包所有权时不拆。
4. **无返回 LDS 原子分别计 LGKM 发射和 bank 工作。** 发射端只保留实际可能发射的 wave/寄存器包；物理共享 bank 仍只有原本一笔服务。计数器的完成边和屏障不变，不对无返回指令造 SSA 值，也不在端口上重复收取大批 `last issue`。

### 单个发出 wave 对全 CTA 值的消费

固定 HCU `LoadStoreOpToLLVM.cpp::emitRedundantThreadPredicate` 在 raw-buffer store 上排除冗余 wave。零 warp 基的输出在物理上由 wave 0 发出；其它 wave 仍可能做自己的计算。因此只在完整区域、发出侧端口完全有归属且布局所有者一致时，让 store 使用 wave 0 **已有**的就绪 token，而不是等整个 SSA 的其它副本。不删其它 wave 的计算，不改变原 store 字节、别名、发射和完成。没有原有 wave 证明或遇到跨 wave 输入，仍用全值就绪。可在原 8-wave `topk` 定点复核到两个真实输出 store 绑定该证明；这只是小的时钟修正，不是该池已经通过。

### TTGIR 到整数谓词和局部交换

- 小张量上的 `zext(i1)` 若只有一个同 layout 的 equality 消费，并且另一数值的源码能证明只取 0/1，则不先把第一个谓词扩成整数。有现成谓词时直接合并 wave mask；另一臂还是数值时保留它的整数计算，先比较非零再合并。沿 `make_range(0,2)`、位运算和确定视图证明值域；不从数据取样。如果被其他整数运算使用，保持原物化。
- 对两个同 wave lane 的 XOR 归约，若完整用途链只有 expand/broadcast 后再与原输入 XOR，则这是 `x ^ (x ^ peer) = peer`。保留 `ReduceOpToLLVM::warpReduce` 原定价中的那条 DPP/DS shuffle，以及需要的 LGKM 就绪；移除两个代数上抵消的 combine。不改普通真正被消费的归约；有外部消费、跨 wave、LDS scratch 或 lane 复合基的情况退回原实现。
- 对单 wave 的零指令 FP32 reshape，若 HCU `isExpensiveView` 的每线程寄存器槽数及 free-variable mask 条件成立，`unpackLLElements → packLLElements` 按同一物理槽传递 load packet 到局部和。它不证明地址相等，不增加实际编译指令，也不支持放开多 wave LDS 的完成约束。

### 同址 b128 的校准组时钟

标量 LDS 打包器已经证明同一对齐 16 B 对象由每个 wave 发出。原冻结反汇编的两组 `topk` 对照都确实有 16 条 `ds_read_b128`；这仅用来定位需要验证的 lowering，不参与评分。物理 GPU3 对 `ds_read_b128` 的 1/4/8 wave × 同址/每 lane 相邻 × 0/1/4 条独立读，共 450 个有效 timed sample。每次检查 slowest-wave 的 `s_memtime` 区间、对应 `lgkmcnt(0)`、真实汇编读宽/偏移和所有返回数据。两种地址形态在这批条件下的中位结果相同；**不设广播加速因子**。相对空控制，1/4/8-wave 同址单条完成为 60/80/104 ticks，四条为 108/176/296，组服务取两点斜率，LGKM 建议发射间隔仍用旧表。一 wave 的 60 是可分组回放的 RAW 下界，组端点不等于每个 wave 的可见时间。[独立证据](../validation/acc-lds-uniform-b128-gpu3-20261125/) · [入模资产](../data/prepared/reference/ttgir/calibration/lds_uniform_b128_gpu3/)。未匹配读宽、scope 和 wave 数沿用原模型。

### 显式 LDS 与较大的转换临时区

固定 HCU `Analysis/Allocation.cpp` 的 scratch 生存区间是单个 op，分配按大小降序，color 0 保留初始槽。对普通未 padding 的显式 LDS，若能上界全部显式对象，单 tile 跨 wave 转换的临时区严格大于该上界，便先于相交的较小显式对象占用零偏移。相互不重叠的这类临时转换复用该槽：最后一次读取未等到发布时，下一次写入前补 HCU `Membar.cpp` 的 LDS 等待/CTA fence。**不预测任何显式对象偏移**；相同/较小大小、函数/调用/异步拥有的区间、warp-only 转换及 padding 退回原证据。不能因为存在一个小 histogram allocation 就关闭真正可证明的大临时区复用。

无返回的 relaxed workgroup 原子另可在每 wave 恰一条、完整 owner、已有 wave SSA 时按 wave 提交；原 bank/issue 工作量与发布依赖均保留。单 wave 的孤立时延以发射为起点，测得的组 drain tail 以 bank 服务为起点，两下界取最大，不把二者叠加。只允许确定支配循环且不重定义的外层 token，不跨动态 latch 推测值或导出各 wave 的原子返回。四段有效拆分的对照中，单独增加该粒度并没有改变分差；主要变化来自新证实的临时区等待。

### 存档实验：运行时回跳、部分归约 EXEC 与单 wave 临时区

`0ced2af`（v72）只做 TTGIR 推导。ABI 已绑定 trip count 不等于编译器删除 `scf.for` 回跳；运行时 scalar 分支排在旧指令**发出**之后，并不等所有 VMEM/LGKM 返回。对完整 wave 的标量 FP32 折叠，`ReduceOpToLLVM::accumulatePartialReductions` 与 `MaskedOpsToLLVM` 的掩码覆盖不同：首阶段每个 wave 写一个部分值，第二阶段只访问包含这些部分值的 wave；其它 wave 虽然不发 DS，仍走 EXEC 控制。纯加法归约不因为省掉部分 DS 就跳过后续 DPP。独立 CPU 检查分别验证了这些边，未新增 GPU 测试。

`ConvertLayoutOpToLLVM` 的单 wave barrier 在冻结反汇编中没有把写完和读的发射强制串成两段。实验以最后一批 LDS 写**发出**开启下一读，仍通过 LDS bank 服务顺序约束数据可见性；LGKM 计数器和等待继续用实际完成时钟。`LayoutUtils::largestVectorisation` 和 `LinearLayout::divideLeft` 还要求：向量化低位须由独占寄存器列提供，不能同时被 lane/warp 地址异或。`mhc_pre` 的一处 BF16 转换因此由不合法的两个 b128 读估计改为八个 b32 端点，并能逐包进行 BF16 展宽和归约。冻结 LLVM IR 有八个 b32 端点，机器把它们合并为四个 `ds_read2st64_b32`（写也成对）；现有标称 dual 价格没有证明匹配该偏移/地址形态，实验未把反汇编或其价格导入评分。

`fused_add_rms_norm` 的两路独立 BF16 读若真的有相同物理寄存器包划分，展宽与加法只等待对应包；不改变访存、指令工作量或整个 SSA 输出。样例的 4-wave 近优方案与原 8-wave 选中项相差由 57.62 减为 10.81 ticks，未翻转。`mhc_pre` 的最快项也没有翻转。`hc_head_fused_kernel` 的两条 2-wave 对照：仅到 v71（含 EXEC 规则）时原赢家仍领先约 10,371 ticks；v72 的变换与逐包规则加入后原赢家持平、另一条下降约 48,615 ticks，整池实际选中项从 +0.17% 退到 +6.17%。这不是 v71 整池验收，也不能把差异全部推给单条指令。

v72 完整验收 **2/5**，原 v69 **3/5**；因此 `6e51622` 恢复 v69 的模型源与测试。v72 1,216 项 CPU 检查全过，1,349 次 TTGIR、0 次 ISA，冻结后核验了 53,960 个计时样本；同 8 worker 五池评分合计 1,433.36 秒（v69 1,438.97 秒，−0.39%），不代表准确率通过。[完整验收](../validation/cost-reconstruction-acc-reduction-v72-20261125/evaluation/summary.json) · [逐池差](../validation/cost-reconstruction-acc-reduction-v72-20261125/evaluation/baseline-delta.json) · [定点](../validation/cost-reconstruction-acc-reduction-v72-20261125/mechanism/result.jsonl) · [HC 对照消融](../validation/cost-reconstruction-acc-reduction-v72-20261125/mechanism/ablate-hc-head-result.jsonl)。

## v76：保留真实发射，让已完成的包继续计算和写回

1. **空包不等于没有指令。** 固定 HCU `BufferLoadOpConversion` 按编译期向量宽生成 raw-buffer load；`BufferEmitter::fillCommonArgs` 选越界字节地址，未关闭 EXEC。gfx936 单 wave 的整个包若在绑定上下文中已知全假、编译期仍未知且返回默认零，保留偏移选择、VMEM 发射与同类回复次序，没有真实地址访问、HBM/L2 字节或缓存命中；OOB RAW 不冒充独立实测定价。空包仍提供对应的物理寄存器组，才能在尾部接续局部平方和归约。单 wave ABI 上界循环保留回跳，并且只用发出次序约束下一轮。`mhc_pre` 的结果不依赖增加 L2 容量、提高事件预算或引入 st64 配对校准。
2. **输入两路匹配时逐包展宽和相加。** 两路同 layout BF16 向量读的寄存器包必须覆盖完整且一一相配；分别证实的就绪时钟才可以代替整个输入。两值成对来自 dword 或更宽的读、无矩阵块时，使用 HCU LLVM `VectorCombine` 支持的 `v_pk_add_f32` 路径及现有独立 lane-local 定价，不用候选机器码。单包也同样有成对定价资格，未给多包拍脑袋优惠。
3. **归约后，先完成的输出包不必等其它包发出写回。** 权重按可证寄存器组展宽、相乘、RTNE 收窄，仍等待整份已缩放的 F32 输入。只对数据组与写包匹配且地址范围可证互不重叠的 raw-buffer store 释放分包发射；初始别名依赖与所有包退役后的整体写效果仍保留，不加减一个字节。交叉 wave 标量 FP32 部分归约的 stride 4/8 DPP 只补 `Utility.cpp` 两个互补 ROW 更新的旧目标寄存器与真实依赖，不恢复 v72 的全局向量宽改动或所有 scratch EXEC 扩张。

`bd50a97`（v76）在智源以同一源码快照和 8 worker 串行完成原五个冻结池：1,220 项 CPU 检查、1,349 次 TTGIR/0 次 ISA，按 53,960 个冻结样本复核。**实际选中 5/5 在 3% 内**：RMS +2.28%（v69 +8.28%），MHC +0.00%（v69 +18.81%），HC +0.17%、Q/KV +1.34%、TopK +1.11% 均保留原选中项。原有 TopK 三个原子缺价没有变化。五池评分合计 1,444.65 秒，较 v69 +0.39%、较 v59 +2.04%；单池较 v69 最大增幅 +1.14%。早期 Q/KV 增量仍在（50.25 s vs v59 21.75 s），不能说该单池相对 v59 无增量。没有新增 GPU 测量，也没有推广成其它 50 池的验证结论。[完整验收](../validation/cost-reconstruction-acc-reduction-v76-20261125/evaluation/summary.json) · [逐池时间与选中对比](../validation/cost-reconstruction-acc-reduction-v76-20261125/evaluation/baseline-delta.json)。

## 验证口径

固定五个完整池、1,349 个 layout。只跑 `ttgir-only --compact-ttgir`；评分结束后再由独立评估器打开原计时结果。真实选中的布局均值必须不大于同池最快均值的 1.03 倍，不能以同分集合含有近优代替。对照 2026-11-24 的相同八 worker 冻结活动，逐池及整体检查分析耗时；事件预算保持原值，不把程序上限提高来换精度。
