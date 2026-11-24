# BW1000 TTGIR：归约结果就绪与 CTA 发射

这次改的是可由 TTGIR、调用绑定和目标定价表共同证明的依赖，不以算子名、候选 ID、候选 ISA 或 GPU 标签决定分数。对照组是[全量 55 池的 C 类](full55-returned-layout-misses-v60-ttgir.md)：首轮 5 个池都没选进 3%，其中一个是同分误选，不是全部近优都被排到后面。

## 证据和边界

- [海光光合开发者社区](https://developer.sourcefind.cn/)的 BW1000 产品资料与 [FlagGems 海光优化说明](https://flagos-ai.github.io/FlagGems/zh-cn/optimization/hygon/)用于核对目标和 wavefront 编程模型。实际模型的 `gfx936`、wave64、80 CU、64 KiB LDS 来自智源设备枚举。资料未提供足以替代本地测量的发射或返回 tick，不能把相似 AMD 架构的性能数字搬来使用。
- [AMD GCN cross-lane 指令说明](https://gpuopen.com/learn/amd-gcn-assembly-cross-lane-operations/)区分了走 LDS 硬件的 `ds_bpermute_b32`、DPP 和实际读写 LDS 地址。以本仓固定 HCU 的 `Utility.cpp::shuffleCommonImpl`、`TargetInfo.cpp::warpReduce` 和 `ReduceOpToLLVM.cpp::loadReductionAndPackResult` 确定实际 lowering；前两种交换和最后的 scratch 读取不是一个事件。最后的标量 scratch 读取是在发布屏障之后，每个 wave 有自己的读取完成。不能从 GPUOpen 的架构示例推导 gfx936 的时延。
- [GPU3 校准接入](bw1000-gpu3-integration-20261122.md)包含匹配的 wait/Barrier 对照。原子从独立的 `ttgir_atomic_burst_887246_v2.json` 获得 `last issue` 和 `done` 两条曲线。无返回路径的一波短序列在测得的 14 组地址条件中的 N=1/2/4 具有相同斜率；大批的 `last issue` 已含背压，不能再把它当作每条指令占用的时间。直方图的实际数据分布仍未知，不以其实测 layout 快慢反推冲突概率。
- [AMD 占用说明](https://gpuopen.com/learn/occupancy-explained/)只用来厘清概念：能同时驻留的 wave 多，并不保证在等依赖时总有可发射的 wave。保留当前 BW1000 的均衡 SIMD 放置和 CTA 回填场景，不用常量「高占用奖励」替代发射与完成时钟。

## 修改的时钟

1. **固定任务维，保留不固定的 token 维。** 如果统一仿射分析失败，只尝试最多八个由短 launch 维控制的精确切片。SSA `select`/`scf.if` 分支由固定坐标证明；整数截断需证明所有剩余坐标都不回绕。区域和 mask 都按分支重证。没有这个证明仍用原符号包络，不能抽一个 CTA 当全网格。某切片内固定指向只读权重的地址可以共享已完成缓存填充；同切片内随 token 变动的输入不能冒充固定地址。
2. **每个 wave 先写自己的部分值，再各自读回已发布的标量。** 对一个可证的 32-bit 标量归约，可在 wave 私有算术完成后发该 wave 的部分写，不等所有 wave 的私有算术。发布仍等全部写入；最终的一条同地址 `ds_read_b32` 只让对应 wave 的消费者继续。一个同类 cohort 的 bank 总工作量保持原价，拆开端口占用也不降低单条指令的孤立 RAW 时延。整个 SSA、清空 LGKM 和 scratch 生命周期仍等完整汇合；未知地址、部分 LGKM 等待、非标量 scratch 或超预算仍退回聚合图。
3. **每包完成后做局部计算。** 可验证的 VMEM/LDS 读包可经过 `bf16 → f32`、相同寄存器的平方，再沿真实按线程归约次序消费。固定的 HCU `ViewOpToLLVM.cpp::ReshapeOpConversion` 对便宜 reshape 原样拆包再按原顺序打包；可证 free-variable masks 和每线程寄存器数相同时，即使逻辑 lane 标签改变，也不应丢掉物理寄存器槽位的就绪边。这个证据不用来证明两个布局的地址相同。整值、跨 wave 交换和屏障的边不删；循环仅在各自的源作用域内配对，不跨 latch 搬运包 token。上限是 64 条局部折叠边；无法证明价格守恒或包所有权时不拆。
4. **无返回 LDS 原子分别计 EXEC、LGKM 发射和 bank 工作。** 发射端只保留实际可能发射的 wave/寄存器包；带动态 tensor mask 的包还按 `AtomicRMWOpsEmitter::emitAtomicRMW` 计 EXEC 保存、跳过空 mask、恢复的标量发射占用。物理共享 bank、独立的完成端点和发布不变，不把标量发射价格当新的实测分支罚时，不对无返回指令造 SSA 值，也不在端口上重复收取大批 `last issue`。
5. **区分原始 buffer 报告类型和热数据返回定价。** 无 sampler 的普通 buffer load 事件类别由 lowering 决定，不因未证明 lane 间地址差异而失去这一身份。允许提前报告的条件不变：只有实际候选的匹配 HBM/L2 测量对和当前帧的 offset 证明都存在才可使用热返回。没有精确返回价格的宽度（如 x4）不再遍历 lane 重证明无用的 offset。

## 验证口径

固定五个完整池、1,349 个 layout。只跑 `ttgir-only --compact-ttgir`；评分结束后再由独立评估器打开原计时结果。真实选中的布局均值必须不大于同池最快均值的 1.03 倍，不能以同分集合含有近优代替。对照 2026-11-24 的相同八 worker 冻结活动，逐池及整体检查分析耗时；事件预算保持原值，不把程序上限提高来换精度。
