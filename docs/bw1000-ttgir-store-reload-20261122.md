# gfx936：只为有整行覆盖及驻留证据的写后读转移流量

2026-11-22（北京时间）。`graph-replay-cost.v23` 在同一组六池上与 v22 的 **1,019 个 TTGIR 候选分数和六个选择逐项相同**；验收仍为 **3/6，不通过**。全程 1,019 次 TTGIR 评分、0 次 ISA 评分。智源 CPU 1,024 项检查通过，回收时验证 862 个部署文件与 61 个证据文件；冻结实测核验 40,760 个样本。见[汇总](../validation/cost-reconstruction-ttgir-lds-v23-20261122/evaluation/summary.json)和[逐项表](../validation/cost-reconstruction-ttgir-lds-v23-20261122/evaluation/operators.csv)。

## 硬件与代码依据

- gfx936 智源卡资源枚举是 Wave64、80 CU、64 KiB LDS、8 MiB L2；资源枚举不是可用 cache window。独立 GPU0 [buffer reload](../validation/cost-reconstruction-vmem-store-reload-20261122/summary.json) 和 [global reload](../validation/cost-reconstruction-vmem-global-reload-20261122/summary.json) 各有 440 个校验正确的样本。控制冷读、读预热、部分行写和 64 B 整行写。global 的默认和 `glc` 读仅在 0/1/4 MiB 流量差上同时给出完整轮次分离，8 MiB 没有分离；例如 4 MiB 默认读整行写后中位 384 ticks，冷读 588，部分行写后 604。加载器由原始样本、源码及保存的汇编校验这一窗口，未把物理 8 MiB 写死为驻留阈值。
- [HCU BufferOpsEmitter 和内存操作 lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/LoadStoreOpToLLVM.cpp) 发出线性资源描述符；掩掉的 buffer lane 使用 OOB 偏移。`s_barrier` 不代替 VMEM 等待，见 [WaitCntHCUUtility](../../third_party/hcu/lib/TritonHCUGPUToLLVM/WaitCntHCUUtility.cpp)。L2 对照不拿其他架构的 L1/L2 flags 强行为 gfx936 定价。参考 LLVM AMDGPUUsage 及 ROCm CK Tile 的 LDS bank 说明只作机制对照，gfx936 时间来自本机探针。
- 模型只认默认 `buffer_store_dwordx4` 路径，在同一 CTA、已绑定的地址类、所有允许基址相位下找同一 writer wave 的完整行。掩码未知不等于执行；只有无条件写，或已证明同一读谓词为真时写入的 bytes，才计入覆盖。未识别的 intervening store 或不完整装置流量令证据失效。较宽默认 global 读用**同一行驻留**条件，仍各用自己的 VMEM issue/RAW 时间，并非外推 dword 的读延迟。
- 回放保留原有 VMEM packet 图与 RAW，窗口账包括整个设备上已经到达的 VMEM bytes 和 store 前的在途流量。L2 忙时不擅自给命中；混合读序列化两个被服务部分，物理 HBM/L2 账分别计一次，排序占用单独显示。这个窗口是保守的同类驻留见证，不是精确替换或命中率模型。

## 负结果与定位

232 个 `chunk_gdn2` 候选 stage 具有合格读写地址证据，整池实际转发 **0 字节**。关键两布局第一段均完整回放 4,096 CTA：实测最快方案最短中间流量 5,568,512 B，模型所选最短 4,962,304 B，均超过独立探针的 4,194,304 B。不会人为放大窗口。

TTGIR 进一步把差异定位到同一个读操作内部：W1 的 v4 global reload 四个寄存器包按 64 B 相对 phase 计 128 个请求行，但这些包的并集为 64 行；最宽允许的 16 B 基址 phase envelope 为 5 KiB，当前按包访问预算为 8 KiB。W4 对照单包的预算为 5 KiB。当前尚没有用这个几何事实替代 HBM 物理流量：需要独立同一 wave 近邻包和真正不同冷行的控制，不能拿先前的 store→reload 寿命窗口当 miss 合并证明。
