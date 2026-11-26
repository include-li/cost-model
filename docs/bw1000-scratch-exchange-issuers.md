# BW1000：layout 转换的 LDS 暂存写不做全局写回式 owner 掩码

## lowering 证据

- [ConvertLayoutOpToLLVM.cpp](../../lib/Conversion/TritonGPUToLLVM/ConvertLayoutOpToLLVM.cpp) 的 `transferWithinBlockSwizzlingImpl` 先消除 **register** 广播，再用 `lowerLdStShared` 发出每个 repetition 的暂存写、同步和暂存读；不会用 global-store 的 canonical-lane/warp 谓词。
- [Utility.cpp](../../lib/Conversion/TritonGPUToLLVM/Utility.cpp) 的 `lowerLdStShared` 用实际 lane/warp 地址映射，`storeDShared` 和 `loadDShared` 的谓词都是真。HCU [TargetInfo.cpp](../../third_party/hcu/lib/TritonHCUGPUToLLVM/TargetInfo.cpp) 把这个谓词传给 `llStore` / `llLoad`。与之对照，HCU [LoadStoreOpToLLVM.cpp](../../third_party/hcu/lib/TritonHCUGPUToLLVM/LoadStoreOpToLLVM.cpp) 的 `BufferStoreOpConversion` 显式把 `emitRedundantThreadPredicate` 与源 mask 合并。
- 冻结 Silu 反向 `801e389e` 的 `warp` 最后一位是零基向量；两组 wave 可写相同坐标、相同值。LLVM 归档有无条件的共享写，汇编中的两条 `ds_write_b16` 没有 owner EXEC 筛选。旧模型在两个共享写阶段各删掉半数发出者。这里查归档只是交叉核对 lowering，不把归档带入 TTGIR 分数。

修正只将这些实际 lane/wave 送入现有 LDS phase/issue 模型。相同地址仍保持相同地址，**不会**增大 scratch 分配；不修改向量宽度、bank 校准、发布/复用 fence 或任何全局 buffer store 谓词。回归同时构造了 lane 和 warp 广播，验证 256 个请求覆盖 64 个实际地址，不应跟只保留 64 个 canonical owner 混用。这证明了请求的发出者，**不**证明现有校准能逐周期还原重复地址的竞争。

## 固定三池验证

智源 v111 `3ab84cfe9c4e`：1,282 项 CPU 检查通过，651/651 个有效 TTGIR 分数，0 次 ISA 评分；预测先冻结，再复核 26,040 个原样本。壁钟 374.50 秒（v110 374.89 秒）。三个最终选择未变，仍 **1/3**。`801e389e` 从 2952.724 增至 2993.189 ticks，纠正了工作量，但并没有解决 Silu 排名。`621a7a16` 和两个 Qwen 第一档的分数不变。

同一轮对已冻结预测之外的计时归档做了分组：按同 GPU、全部 call 的精确汇编与 ABI 哈希。Qwen 224 个候选有 223 组，只有第一档两项是混合达标组；另有 12 项各有不同的归档实现，冻结均值进入 3%。Silu 196 个候选的归档组都是单项，其中 25 项进入 3%；归档哈希不同不证明性能差异，亦不保证单项的重复测量。分析没有改变计时口径、队列次序或候选决胜规则。详见 [v111 验收](../validation/cost-reconstruction-fused-store-v111-20261126/evaluation/summary.json) 和 [归档分组审计](../validation/cost-reconstruction-fused-store-v111-20261126/executable-groups-v110.json)。

## v114：发布之后，各 wave 可分别取到自己的输出

`lowerLdStShared` 的目的侧调用使用实际 lane/warp 地址映射。写完成后的 CTA barrier 仍是跨 wave 发布的必要条件；通过该 barrier 后，加载指令返回的是执行该读的 wave 的 VGPR，而不是直接写其他 wave 的寄存器。因此，发布不是要求所有读者同时拿到结果。

只对具备原实测 LDS 服务/返回价格、一个 repetition、每 wave 一条同型读包的最终转换读，且图上实际出现匹配的 `lgkmcnt(0)` 发布边时，复用既有的 wave 返回模型。各 wave 的 SSA 消费者可等自己的返回；所有读仍占原 LGKM/LDS 请求预算，共同的完成点仍留给 full LGKM 和下次 scratch 复用。不改变真实 barrier，不猜测 partial LGKM，不过滤重复读者。多个 register 包或无法证明统一发出的阶段保留聚合计价。

v114 智源 `8e24ec2f849c`：1,287 项 CPU 检查，651/651 有效 TTGIR、0 ISA，三池 374.23 秒。Silu 8-wave `621a7a16` 2779.60→2740.91 ticks，16-wave `801e389e` 2999.92→2919.76，4-wave 首选仍为 1849.14。三个实际选择未变，仍 **1/3**。[v114 完整评价](../validation/cost-reconstruction-fused-store-v114-20261126/evaluation/summary.json)

## v122：已有逐 wave 输入，暂存写也可以分别发射

对于 HCU 发出的一次同型、全 wave 覆盖的转换暂存写，source VGPR 来自本 wave；不存在写入前先等待其他 wave 的 SSA 依赖。仅在源寄存器已有逐 wave 就绪证明、其后的真实 `lgkmcnt(0)` 发布确实消费整个写 phase 时，分别发射各 wave 写；保留实际发出者、完整 bank 服务、全写 completion 和原来的发布屏障。无需假定重复地址只有一个写者。缺少 wave-ready 证明或有 partial LGKM 等待时回退。

v122 智源 `d178fc8e2c03`：651/651 TTGIR、0 ISA、1,296 项 CPU 检查、377.18 秒；三个实选不变，仍 1/3。Silu 8-wave 近优 `621a7a16` 首个写 phase 使用新路径，2491.83→2474.73 ticks；4/16-wave 代表没变。[全池](../validation/cost-reconstruction-fused-store-v122-20261126/evaluation/summary.json) · [graph 证明观察](../validation/cost-reconstruction-fused-store-v122-20261126/silu-wave-provenance.jsonl)

## v123：发布点前可有独立寄存器准备，发布后不改 VGPR owner

v122 的逐 wave 写只认紧邻的发布。Silu 16-wave 的第一个写后存在已证明的 epilogue 地址准备，第二个写前是实际 scratch 复用屏障。搜索同一写 phase 的发布时，可跨不使用该 phase 的纯寄存器准备，遇到其它访存、控制或不匹配的发布仍回退。全 CTA 发布会改变后续控制时钟，并不是重新分配此前 SSA 寄存器。保留同 wave 的已就绪 token，消除不必要的全 CTA 数据汇合；每个消费者**同时**等其 wave 的值及真实发布，原 counter/fence 和内存服务不变。普通控制、循环／CFG 边界、部分计数等不继承该证明。

[Silu 实际 graph 对照](../validation/cost-reconstruction-fused-store-v123-20261126/silu-wave-provenance.jsonl)：8-wave 代表已分写 phase 由 1 到 4；16-wave 的两个写 phase 都能采用逐 wave 就绪。8-wave 分数 2474.73 ticks 不变，16-wave 2923.87→2923.00；其它受影响 Silu 候选下降最多 23.46 ticks。收益小，说明剩余差距不能主要归于等待其它 wave 的 LDS 入写。

v123 智源 `16cb78c2a7dd`：651/651 TTGIR、0 ISA、1,296 项 CPU 检查通过，382.81 秒（v121 378.60）；三个选择不变，仍 1/3。[完整池](../validation/cost-reconstruction-fused-store-v123-20261126/evaluation/summary.json)
