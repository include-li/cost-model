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

## 验证口径

固定五个完整池、1,349 个 layout。只跑 `ttgir-only --compact-ttgir`；评分结束后再由独立评估器打开原计时结果。真实选中的布局均值必须不大于同池最快均值的 1.03 倍，不能以同分集合含有近优代替。对照 2026-11-24 的相同八 worker 冻结活动，逐池及整体检查分析耗时；事件预算保持原值，不把程序上限提高来换精度。
