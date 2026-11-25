# BW1000：layout 转换的 LDS 暂存写不做全局写回式 owner 掩码

## lowering 证据

- [ConvertLayoutOpToLLVM.cpp](../../lib/Conversion/TritonGPUToLLVM/ConvertLayoutOpToLLVM.cpp) 的 `transferWithinBlockSwizzlingImpl` 先消除 **register** 广播，再用 `lowerLdStShared` 发出每个 repetition 的暂存写、同步和暂存读；不会用 global-store 的 canonical-lane/warp 谓词。
- [Utility.cpp](../../lib/Conversion/TritonGPUToLLVM/Utility.cpp) 的 `lowerLdStShared` 用实际 lane/warp 地址映射，`storeDShared` 和 `loadDShared` 的谓词都是真。HCU [TargetInfo.cpp](../../third_party/hcu/lib/TritonHCUGPUToLLVM/TargetInfo.cpp) 把这个谓词传给 `llStore` / `llLoad`。与之对照，HCU [LoadStoreOpToLLVM.cpp](../../third_party/hcu/lib/TritonHCUGPUToLLVM/LoadStoreOpToLLVM.cpp) 的 `BufferStoreOpConversion` 显式把 `emitRedundantThreadPredicate` 与源 mask 合并。
- 冻结 Silu 反向 `801e389e` 的 `warp` 最后一位是零基向量；两组 wave 可写相同坐标、相同值。LLVM 归档有无条件的共享写，汇编中的两条 `ds_write_b16` 没有 owner EXEC 筛选。旧模型在两个共享写阶段各删掉半数发出者。这里查归档只是交叉核对 lowering，不把归档带入 TTGIR 分数。

修正只将这些实际 lane/wave 送入现有 LDS phase/issue 模型。相同地址仍保持相同地址，**不会**增大 scratch 分配；不修改向量宽度、bank 校准、发布/复用 fence 或任何全局 buffer store 谓词。回归同时构造了 lane 和 warp 广播，验证 256 个请求覆盖 64 个实际地址，不应跟只保留 64 个 canonical owner 混用。这证明了请求的发出者，**不**证明现有校准能逐周期还原重复地址的竞争。

## 固定三池验证

智源 v111 `3ab84cfe9c4e`：1,282 项 CPU 检查通过，651/651 个有效 TTGIR 分数，0 次 ISA 评分；预测先冻结，再复核 26,040 个原样本。壁钟 374.50 秒（v110 374.89 秒）。三个最终选择未变，仍 **1/3**。`801e389e` 从 2952.724 增至 2993.189 ticks，纠正了工作量，但并没有解决 Silu 排名。`621a7a16` 和两个 Qwen 第一档的分数不变。

同一轮对已冻结预测之外的计时归档做了分组：按同 GPU、全部 call 的精确汇编与 ABI 哈希。Qwen 224 个候选有 223 组，只有第一档两项是混合达标组；另有 12 项各有不同的归档实现，冻结均值进入 3%。Silu 196 个候选的归档组都是单项，其中 25 项进入 3%；归档哈希不同不证明性能差异，亦不保证单项的重复测量。分析没有改变计时口径、队列次序或候选决胜规则。详见 [v111 验收](../validation/cost-reconstruction-fused-store-v111-20261126/evaluation/summary.json) 和 [归档分组审计](../validation/cost-reconstruction-fused-store-v111-20261126/executable-groups-v110.json)。
