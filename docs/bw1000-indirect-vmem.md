# gfx936 间接取数：请求量、数据身份和返回时间分开

## 硬件和 lowering 证据

- 智源实机枚举 [`flagos/HARDWARE.md`](../../../../flagos/HARDWARE.md)记录 gfx936、wave64、80 CU、8 MiB L2、每 CU 64 KiB LDS。资料没有公开芯片内部 HBM bank 映射、在途 miss 合并规则，也不凭机器名认定板卡商业 SKU。定量价格只用项目已存的同设备 [raw-buffer/L2 校准](bw1000-raw-buffer-l2-clocks.md)，不移植 AMD 数值。
- 父仓同工作树的 HCU `BufferLoadOpConversion` 按 AxisInfo、mask 对齐和每线程寄存器组发出 raw buffer 请求。`BufferEmitter::fillCommonArgs` 将元素偏移乘元素字节数，未经掩码允许的 lane 选 `0x80000000` OOB 偏移，`soffset` 为 0。因此，未知掩码不是已知 OOB，也不意味着所有 wave 拿到同一组有效地址；所依赖的索引和谓词仍必须先就绪。
- LLVM AMDGPU 的 VMEM 等待语义区分指令发射与结果可用；这只用来核对机制，具体 HCU 延迟及 queue 服务仍取同机既有表。静态诊断参考冻结的 TTGIR、ABI 和后端产物；选优路径不解析 ISA，不读取任何候选的计时或身份作为特征。

## 模型改动

此前逐 wave 的 raw-buffer 发射以同一个 affine 基址族的**确切地址区间**为前提。间接访问常有每个 lane/组各自的运行时索引；另一种常见情形是地址形状可算，EXEC 只知道可能活动。原模型已按这些 wave 分别收请求行费用，却只能整 CTA 释放地址/结果，索引链中不相关的 wave 会互相挡住。

模型现在将两种证明分开。确切地址仍走原有的 line-span 证明；没有确切区间时，可以用逐 wave 的**已计价请求数**作划分证据。后者限默认 gfx936 raw-buffer load、既有小 register/wave 图预算、可解析地址、所有 wave 有可计价请求、未知掩码确为运行时数据且模型已按可行流量收费。必须与原 HBM 字节账逐项守恒；不从 footprint union、混合端口、条件增量或缺失 lane 倒推配额。没有缓存/零返回证明时不生成命中、在途共享、同地址转发或零返回，保留完整的原冷 RAW 和保守 alias。单 wave 不增图；所有 wave 各沿真实 SSA/地址掩码准备就绪，整个 SSA 仍等所有结果完成。

独立地，若旧校准已为一条请求判定了 half-wave drain 增量，细图只在对应 wave 加该增量；粗图仍保留原最大值。冷/热基准价、所有 VMEM 和 HBM 服务不变。未能细化或缺少匹配时继续原包络。

## 固定验收口径

只在 `pools55-20261117-r2` 中的 `cp_gather_indexer_k_quant_cache`（218）和 `megamoe`（310）上验收。先完成并冻结 TTGIR-only 实际选择，再用原封存 GPU 均值和 `1.03×` 阈值复核；同分档中有快项不等于实际选中。
