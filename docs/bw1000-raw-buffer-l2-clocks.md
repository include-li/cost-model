# BW1000：区分 L2 读请求供给、字节传输和返回

本次从 v60 r2 的已验证模型出发，不重新引入 v61 中导致错误选优的 wave/LDS 展开。`hc_head_fused_kernel` 的失败对中，冻结反汇编能区分相同总逻辑载荷的较多窄 VMEM 指令和较少宽指令。反汇编只用于发现问题，不是 TTGIR 打分输入。BW1000 的 Wave64、80 CU 和计时口径沿用[设备和 lowering 资料](bw1000-reduction-consumer-clocks.md)，不把其他架构的 cache 或时延数值搬进来。

## 两个独立证据

1. **供给速率。** 旧归档中 `provenance/bandwidth-launch-audit.json` 同时有旧的 320 CTA 原方法和新的 160 CTA 主批次。只用新主批次，每宽度三批、每批 15 样本，均为 160 CTA × 256 线程 × 4096 次读，字节数和 event 时间闭合。`buffer` L2 的 2/4/8/16 B 中位吞吐分别约为 348.02/703.04/1264.68/2591.88 GB/s；除以各自每 wave 请求载荷后，差距小得多。这里从同类流得到的是**请求供给场景**，不是宣称芯片里有一个已反向工程的端口。
2. **返回时延。** `validation/acc-wide-default-gpu3-20261125/` 中六个独立条件各 15 个样本，全部只运行物理 GPU3 `0000:77:00.0`，设备身份及指针链结果核验。复用已有的独立指针追逐程序，只增加设备与结果校验。实际 ELF 中默认策略的 `buffer_load_dwordx2/x4 … offen` 均无 `glc/slc`，有效计时窗口内各有一条请求、随后 `vmcnt(0)`。4 KiB、1 MiB、32 MiB 的计时样本区间不重叠。扣除匹配的控制算术后，8/16 B 的 L2 完成中位数分别为 257.36/244.26 timer ticks，冷组分别为 482.30/466.49 ticks；后两项与既有默认策略冷表一致，旧冷价均落在独立冷组范围内。资产保留[样本与来源](../data/prepared/reference/ttgir/calibration/vmem_wide_default_gpu3/)。

## 回放规则

- 只有默认 raw-buffer、完整执行的 Wave64、明确地址范围和已验证线/半波事务几何的读包才带供给工作量。供给按实际 wave 请求计，不按用于首次接触上界的字节份额反推请求数。未证明的包不借用宽度或活跃掩码。
- HBM 冷读保持原制。只有现有的缓存回放检查确认了已完成的填充，且在实际服务时仍驻留，才在 L2 预约请求供给。供给和 L2 字节传输同时开始；较晚的资源限制下一批的发射，不把两个耗时相加，不改真实计费字节，也不当成单条指令 RAW。
- 已验证的默认宽读 RAW 只替换有地址发散证明、完整的无 sampler 返回组、来源和冷价匹配的新热返回。返回顺序、`vmcnt` 条件、LDS 发布、CTA 回填和事件预算没有修改。不证明数值的 layout 不会因一个采样点凭空获得 L2 命中。
- 先看编译得到的请求是否具备完整 wave 返回组。不能有序报告的原子/残缺组不会做无效的逐 lane offset 走查，这个快路径不改变该组的旧报告结果。

## 尾块身份与未配价的旧返回

- 部分 mask 不等于未知 mask。若某个精确循环尾块在所有 CTA、该类每次迭代下都使能相同的物理 lane，且原下界给出完整实际区间，就按该区间平移，仍不把未启用元素算成已请求。证明只接受 ABI 整数、局部坐标、无 actor 变量的精确绑定与其纯整数计算，不能用代表 CTA 的 mask 推断其他 CTA。数据依赖 mask 或随 PID/迭代重复变化的集合保持无证明。
- 一个没有匹配计时的旧 VMEM 事件不能给自己拿热返回，但也不应让后来已经证明的权重/残差读取永远使用冷价。后续完整 raw-buffer 的命中返回与旧的完整回包和未匹配事件的整体完成时钟取最大值。不缩短旧事件、不省略时钟约束、不在发射前插入新的等待。在同一 CTA 内没有可能的合格热返回时不建额外时钟链。

## v124：有效地址相同，不代表 HCU 发出的 vaddr 相同

Silu 的常量半精度输入（`%in3`）有效 lane 都读同一 2 B 窗口，整条指令仅一个 64 B backing 行；只比较有效地址时，原模型误以为不能见证 `offen`。`BufferOpsEmitter::fillCommonArgs` 的实际操作数是 `select(pred, byte_offset, 0x80000000)`。一个真实 wave 中，已证开启的有界有效 byte offset 与已证关闭 lane 的哨兵同时出现，就确证该 operand 非 uniform。忽略不属 kernel shape 的 lane 与未知谓词，绝不把哨兵记成实际读行。这与归档中对应 load 的 `offen` 相符，但归档不参与打分。

v124 以同一 gfx936 narrow/offen 校准选择原价，保持逐 wave issued sets、地址选择和真实字节；若没有可匹配的本地 RAW，已证 OOB 波仍保留原冷 RAW 时钟，不猜快返回。Silu 8/16-wave 代表的 `%in3` 均兑现逐 wave（64 B；有匹配局部包络时为 256 ticks）。16-wave 总分反而 2923.00→2987.86，因为原来选错的 cold 地址模式偏低；8-wave 代表不变，4-wave 何时先到取决于同时修正的 raw 晚路径，1791.67→1894.49。8-wave 近优和首档模型差距缩小 102.82 ticks，并不代表实选翻转。

智源 `e3ca12e1763a`：651/651 TTGIR、0 ISA、1,298 CPU 检查，通过，379.20 秒（三个实选不变，仍 1/3）。[全池](../validation/cost-reconstruction-fused-store-v124-20261126/evaluation/summary.json) · [原 guard](../validation/cost-reconstruction-fused-store-v123-20261126/silu-in3-issue-proof.jsonl) · [重绑定 proof](../validation/cost-reconstruction-fused-store-v124-20261126/silu-in3-issue-proof.jsonl)。
