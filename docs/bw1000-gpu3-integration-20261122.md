# BW1000 GPU3 校准接入（v34）

2026-11-22，北京时间。`graph-replay-cost.v34` 把[物理 GPU3 的独立微基准](../../../../microbenchmarks/tmp/supplement-gpu3-default-smem-partial/REPORT.md)接入默认回放。输入为 `0000:77:00.0` 上的三批测量及追加对照：2,622 个计时条件、1,025,280 行样本、150 个独立 PMC 条件。导入仅用微基准，不使用算子性能、选择标签或候选编号。

| 测量 | 在模型中的用途 |
|---|---|
| 默认策略窄宽 Global/Buffer | 按 opcode、实际字节宽度、寻址、缓存条件选择 **8 个冲刷场景、6 个精确 L2 单请求场景**。issue 从合格的 N=4/8/16 斜率取值，否则只用单请求发起点。两条没有精确 L2 条件的 `ubyte` 路径保留 GPU3 冲刷完成；放大和依赖链不代替单请求。原 GPU0 `glc` 表继续独立。|
| SMEM | `dword/x4/x16` 的设备全局冷场景更新；`dword` 有独立的 L2 单次完成记录，须具备标量局部性证明才能选用。`x2/x8` 保留已有 GPU0 价格。ISA 只在单 wave、入口、未被改写的 AMDHSA kernarg SGPR 对及合法立即偏移可证时给第一条读取匹配的 `kernarg` 首触场景。没有把参数指针指向的普通地址也算成参数区。|
| 同地址 SMEM 并发 | 为三种宽度保留 4/8/16-wave 一次一请求的 9 个冷态 CTA 完成点。TTGIR 普通标量入口可证明所有 wave 同地址时，选匹配 wave 数，完成取单请求与 CTA 完成点的较大值；不把并发延迟叠加到单请求，也不据此虚设共享端口带宽。SMEM 的 issue 仍是标量资源，完成记 LGKM。|
| 16-wave 部分 wait/Barrier | 使用有/无 Barrier、匹配空队列且无 spill 的残余对照验证回放。纯 LDS 8 请求在 Barrier 后仍有可分辨 drain，因此 ISA `s_barrier` 不再被翻译成额外 `lgkmcnt(0)`。显式 `s_waitcnt` 仍使用其阈值；TTGIR 的 LDS 发布保留内存约束。无通用 wait/Barrier 附加费，空队列同步继续沿用原独立价格。|

TTGIR 不读取候选 ISA。默认 raw buffer 只有在存在可证的逐 lane 偏移差异时使用 `offen`；普通 Global 保留可能的 VGPR64、SGPR+VGPR 两种寻址取包络并标记为推导。显式策略不命中新默认表。L2 证据只缩短符合条件的完成时间，不能当作默认命中或额外设备带宽。混合队列的既有部分等待回放仍是发起顺序近似，GPU3 的组合时钟用来核查边界，没有据此假定硬件完成顺序。

原有 13,923 份 ISA 工件扫描的 127,592 条默认策略窄宽指令中，按 opcode 和寻址有 127,592 条能匹配冲刷表、117,588 条能匹配精确 L2 表。两者是静态条件覆盖量，不是运行时命中量。

## 复算与验证

[定价表](../data/microbench/gfx936-zhiyuan-20261026/supplement-gpu3-default-smem-partial/measurements.json)由主 calibration manifest 校验。[压缩证据](../data/validation/bw1000-gpu3-summary.tar.gz)保留完整的缩减覆盖、计时、拟合、PMC、ISA 审计及等待对照，供复算而不由预测器读取。完整逐样本仍位于原微基准归档。可以从原结果目录或解压证据包后执行：

```bash
python3 tools/import_bw1000_gpu3.py \
  ../../../microbenchmarks/tmp/supplement-gpu3-default-smem-partial/results --check
```

智源私有 CPU 上 **1,065 项检查通过**，部署 903 个文件、回收 61 个终态文件，核对后本地源码与部署快照无差异。[TTGIR 实际入口点验](../validation/cost-reconstruction-gpu3-v34-final-20261122/ttgir-condition-probe.jsonl)命中新的 `ushort offen` 和 4-wave 同地址 SMEM；显式 `.cg` 未进入默认表。

原六个完整冻结池只走 TTGIR：**1,019/1,019 可评分，6/6 在各池最快实测均值 3% 内**；3 池严格最快，最差 +1.17%，六个选择与 v33 一致。预测冻结后独立核对 40,760 个已有测量样本。[逐池](../validation/cost-reconstruction-gpu3-v34-final-20261122/evaluation/operators.csv) · [汇总](../validation/cost-reconstruction-gpu3-v34-final-20261122/evaluation/summary.json) · [回收收据](../validation/cost-reconstruction-gpu3-v34-final-20261122/evidence-receipt.json)。本轮未新增 GPU 测量，也没有运行新版全 55 池或证明绝对时延误差。
