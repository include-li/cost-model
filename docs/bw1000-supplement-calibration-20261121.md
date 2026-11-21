# BW1000 补测接入与剩余实测缺口

2026-11-21，`graph-replay-cost.v5`。复核了智源物理 GPU0 的[原报告](../../../../microbenchmarks/tmp/supplement-16wave-smem-narrow/REPORT.md)、[验收](../../../../microbenchmarks/tmp/supplement-16wave-smem-narrow/results/acceptance.json)和 [HIP / ISA](../../../../microbenchmarks/bw1000/README.md)。三批各 5,140 个唯一条件均通过，汇总 184,362 行配对统计与分析清单一致；验收报告记录 11,562,480 行原始样本、145 项运行检查、56 项等待顺序与生产 wave 检查、536 个计时区间审计，以及 200 个复测条件。本次对照归档汇总，未重跑 GPU 采集。三个批次按批归约，不把 timer tick 当作核心周期。

| 实测 | 默认模型中如何使用 |
|---|---|
| 16-wave 空队列 `s_barrier` | 无前置 wait 的单次 Barrier event 斜率约 13.33 ns，按各批计时器校准后取中位数 19.992 ticks。源层和 ISA 用同一价格。连续序列拟合约 22.53 ticks/次，单次 `s_memtime` 差分有负值；保留两种测法的区别。|
| SMEM 五种宽度 | 对匹配的无附加缓存标志 `s_load_dword` 及其 x2/x4/x8/x16 变体 使用 32 MiB 冲刷的单请求场景：完成 `518/524/510/528/528` ticks，发起 `4` ticks，发射归标量端口，完成进入 LGKM。无标量局部性证明时用这个 backing 场景，不能称每条 SMEM 都实际访问 HBM。4 KiB 预热和 1 MiB 预热留在证据中；后者 PMC 未确认 L2 命中。|
| 窄宽 Global / Buffer | `sbyte/ubyte/ushort` 的 5 种寻址、L2/HBM 30 个 `glc` 场景按 opcode、宽度、寻址、策略、缓存匹配。批量/依赖链两种 PMC 对照均通过缓存场景阈值。24 个场景通过批量 issue 拟合门槛；6 个 `idxen offen` 场景保留单请求 issue，未把不稳定斜率当吞吐。|
| 16-wave 混合 wait / Barrier | 组合数据仅用来核查调度。无前置 wait 的 critical-wave 条件里，纯 VMEM（48/48）、纯 SMEM（24/24）、混合（288/288）在无 Barrier 对照能分辨残余队列；纯 LDS 八请求为 0/24，十六请求追加测量为 3/12。前置 wait、不同 wave 的到达与内存完成可重叠，差分不能作固定加价，也不足以单独推出 Barrier 是否排空某个 counter。|

[紧凑校准](../data/microbench/gfx936-zhiyuan-20261026/supplement-16wave-smem-narrow/measurements.json)带输入 SHA-256、三批统计和组合核查摘要，并由主 calibration manifest 校验。模型只读已声明的独立测量；重跑旧的基础表导入后需要再导入补测，日常核查可加 `--check`：

```bash
python3 tools/import_bw1000_supplement.py \
  ../../../microbenchmarks/tmp/supplement-16wave-smem-narrow \
  ../../../microbenchmarks/bw1000 --check
```

## 剩余实测缺口

1. **首先是默认缓存策略的窄宽加载。** 审计冻结池中 13,923 份内容寻址 ISA 工件，127,592 条静态窄宽加载全部没有 `glc`，所以这批窄宽价格在该工件集合里匹配 0 条。最常见的是 `buffer_load_ushort offen`（97,157 条）和 `global_load_ushort` 的 64 位 VGPR 地址（14,684 条）；还见 `global_load_ushort` 的 SGPR+VGPR（3,813 条）和 `buffer_load_sshort offen`（1,185 条）。旧表已有部分默认策略 L1/HBM 依赖链数据，例如 buffer `ubyte/ushort offen`、global `ushort` VGPR64；缺的是相同策略的 L2、匹配的单请求完成与足够的 issue 矩阵，以及无测量 opcode/寻址的对应场景。默认策略 L2 应独立用 PMC 验证，不能借用 `glc` 或把依赖链等同单请求完成。
2. **SMEM 的可选择热态和并发服务。** 56,545 条静态 `s_load_dword*` 匹配本次 opcode/策略，但工件本身不证明访问温度。仍缺能分辨标量热态、L2 和 backing 的测量，以及多 wave 冷热流、波间共用端口与 outstanding/backpressure 的独立验证。尤其需要把 kernel 参数读取和普通全局标量 load 的局部性证据分开。
3. **非空队列的部分等待和到达重叠。** 已有空队列和部分单资源 `waitcnt(n)` 历史数据，也有新 16-wave 组合归零矩阵；仍缺 16-wave 混合队列 `vmcnt(n)`/`lgkmcnt(n)` 非零阈值、可稳定看到残余的纯 LDS 对照、以及不同时序的 wave 到达与有效排空边界。它们用于核查资源和依赖关系。若要比较 launch 数不同的方案，还需要独立的串行 launch 开销校准；当前按 launch 数隔离可比性。

## 缺价但并非只缺测量

历史 v3 的 `s_barrier` 缺价记录为 ISA 1,833 条、TTGIR 1,626 条。此次对其中一个原本停止的 `add_rms_norm` 候选做 CPU 点验，两层均评分；没有把历史计数当作 v5 已恢复条数。`glu` 的旧例仍是 `tt.extern_elementwise` 未建模，需要先明确 lowering。三个 `topk` 样例仍无法绑定 LDS atomic 完成，签名末尾皆为 `None`（无已知唯一地址数）；独立 `ds_add_u32` cohort 已覆盖 1/2/4/8 waves 的若干路由条件。先证明地址/路由，再判断是否缺具体 cohort；未知路由不能直接用新的平均值填补。LDS bank phase 缺地址事实、数据依赖控制、编译分析异常和超时也不计为 microbenchmark 缺失。

智源 CPU 验证：五组 920 项通过；[收据](../validation/bw1000-supplement-20261121/receipt.json) · [ISA 静态覆盖](../validation/bw1000-supplement-20261121/isa-site-coverage.json) · [历史缺价点验](../validation/bw1000-supplement-20261121/candidate-checks.jsonl)。ISA 数量是静态站点，不代表执行频率。没有跑新版完整 55 池或新增 GPU 测量；不据此宣称选优提升。
