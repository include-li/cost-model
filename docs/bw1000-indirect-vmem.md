# gfx936 间接取数：请求量、数据身份和返回时间分开

## 硬件和 lowering 证据

- 智源实机枚举 [`flagos/HARDWARE.md`](../../../../flagos/HARDWARE.md)记录 gfx936、wave64、80 CU、8 MiB L2、每 CU 64 KiB LDS。资料没有公开芯片内部 HBM bank 映射、在途 miss 合并规则，也不凭机器名认定板卡商业 SKU。定量价格只用项目已存的同设备 [raw-buffer/L2 校准](bw1000-raw-buffer-l2-clocks.md)，不移植 AMD 数值。
- 父仓同工作树的 HCU [`BufferLoadOpConversion`](../../third_party/hcu/lib/TritonHCUGPUToLLVM/LoadStoreOpToLLVM.cpp#L715) 按 AxisInfo、mask 对齐和每线程寄存器组发出 raw buffer 请求。 [`BufferEmitter::fillCommonArgs`](../../third_party/hcu/lib/TritonHCUGPUToLLVM/BufferOpsEmitter.cpp#L246) 将元素偏移乘元素字节数，未经掩码允许的 lane 选 `0x80000000` OOB 偏移，`soffset` 为 0。因此，未知掩码不是已知 OOB，也不意味着所有 wave 拿到同一组有效地址；所依赖的索引和谓词仍必须先就绪。
- [LLVM AMDGPU](https://llvm.org/docs/AMDGPUUsage.html) 文档的 VMEM 等待语义用于核对指令发射与结果可用的区别，[海光光合开发者社区](https://developer.hpccube.com/) 入口未提供本轮所需的芯片队列或 bank 细节。HCU 延迟及 queue 服务仍取同机既有校准。静态诊断参考冻结的 TTGIR、ABI 和后端产物；选优路径不解析 ISA，不读取任何候选的计时或身份作为特征。

## 模型改动

此前逐 wave 的 raw-buffer 发射以同一个 affine 基址族的**确切地址区间**为前提。间接访问常有每个 lane/组各自的运行时索引；另一种常见情形是地址形状可算，EXEC 只知道可能活动。原模型已按这些 wave 分别收请求行费用，却只能整 CTA 释放地址/结果，索引链中不相关的 wave 会互相挡住。

模型现在将两种证明分开。确切地址仍走原有的 line-span 证明；没有确切区间时，可以用逐 wave 的**已计价请求数**作划分证据。后者限默认 gfx936 raw-buffer load、既有小 register/wave 图预算、可解析地址、所有 wave 有可计价请求、未知掩码确为运行时数据且模型已按可行流量收费。必须与原 HBM 字节账逐项守恒；不从 footprint union、混合端口、条件增量或缺失 lane 倒推配额。没有缓存/零返回证明时不生成命中、在途共享、同地址转发或零返回，保留完整的原冷 RAW 和保守 alias。单 wave 不增图；所有 wave 各沿真实 SSA/地址掩码准备就绪，整个 SSA 仍等所有结果完成。

独立地，若旧校准已为一条请求判定了 half-wave drain 增量，细图只在对应 wave 加该增量；粗图仍保留原最大值。冷/热基准价、所有 VMEM 和 HBM 服务不变。未能细化或缺少匹配时继续原包络。

## 两池验收与同机对照

2026-11-26，智源 v133 源码 `2caea56`（快照 `f2caecb2d258`）。按 `pools55-20261117-r2` 串行跑两个完整池，池内 8 个 CPU worker。1,307 项 CPU 回归、528/528 有效 TTGIR、0 次 ISA 评分、0 次超时。先冻结实际选择，再独立核对 21,080 个已封存 GPU 样本及两个传输清单；不重测 GPU。GPU 近优按冻结均值 `≤1.03×`，不是模型同分档覆盖率。

| 算子 | 池大小 | 实选 / 最快，µs | TTGIR 实选 | 池内墙钟（v131 → v133） |
|---|---:|---:|---|---:|
| `cp_gather_indexer_k_quant_cache` | 218 | 12.068 / 11.912 | +1.31%，近优 | 102.09 → 115.25 s（+12.89%） |
| `megamoe` | 310 | 2919.770 / 2919.770 | 严格第一 | 46.62 → 46.63 s |

完整活动墙钟 **153.48 → 166.63 s（+8.56%）**，不等于编译或 kernel 时间。v131 在相同冻结池、配置（除快照绝对路径）、校准、设备和 worker 设置下已选中相同 layout，故这次不是把 v131 的 3% 率从 0/2 提到 2/2。`cp_gather_indexer_k_quant_cache` 的 `cu_seqlen → block_table → K cache/scale` 路径所在池有 172 项分数位级变化（141 项绝对差大于 `10⁻⁶` ticks），排序改变但实选未变。`megamoe` 的 `topk_idx → 专家权重` 路径两个调用仍采用保守价格，310 项分数位级一致；不假定专家缓存热或改变最优项。机制改动的池内精度影响仅作上述陈述，不把测试扩写成全 55 池结论。

[逐池数据](../validation/cost-reconstruction-indirect-v133-20261126/evaluation/operators.csv) · [验收汇总](../validation/cost-reconstruction-indirect-v133-20261126/evaluation/summary.json) · [v131 配对复算](../validation/cost-reconstruction-indirect-v133-20261126/evaluation/paired-v131-audit.json) · [源码与归档校验](../validation/cost-reconstruction-indirect-v133-20261126/evidence-receipt.json)
