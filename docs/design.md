# 当前结构：graph-replay-cost.v5

更新于 2026-11-21。ISA 回放区分本地依赖与整卡后端服务，三个完整访存池命中 1/3。[机制与验证](full55-returned-layout-misses-7c3ed97.md)

## 单一计算路径

`Predictor → selection.select → guarded candidate score → core.plan → TTGIR/ISA facts → algebra → complete graph cost`。

`scoring.py` 保留 caller 适配与原有显式模型工厂兼容；默认 SourceModel/MachineModel 进入新核心，不调用旧 `IRDependencyScheduler`、`NativeModel._regions` 或 `stream_cost.cost`。回归明确禁止这些调用来核查边界。

| 模块 | 实际职责 |
|---|---|
| `core/source.py` | TTGIR SSA、物理 lowering、ownership/地址事实、有限控制包络 |
| `core/machine.py` | 发射的 ISA、寄存器/LDS 资源、地址/bank、wait 与自然循环树 |
| `core/control.py`、`core/memory.py` | 可达 CFG/循环携带绑定；字节范围与必要内存依赖 |
| `core/grid_memory.py`、`models/native/buffer_ranges.py` | 设备通道工作量、冷读驻留条件与 LLVM 字节窗口 |
| `core/hardware.py` | 独立条件价格、issue/completion、字节服务、容量与缓存证明 |
| `core/algebra.py`、`core/calendar.py` | 依赖/端口时钟、Flow/Loop 转移、有限驻留端口事件日历 |
| `core/plan.py` | 每个真实 kernel 调用计费，按串行 Graph 合成完整方案 |
| `selection.py` | 点分比较、物理实现精化前沿、失败/并列与稳定代表 |

核心仍为同一套事实、硬件、依赖与调用图合成，不为归约另建评分框架。复用底层设施仍有较多历史代码，行数和机制检查数量不代表维护风险或质量已经达标。

## 成本组合与事实边界

发射间隔控制资源下次接收工作的时间，完成延迟控制依赖就绪。独立资源可重叠，真正的字节区域 RAW/WAR/WAW、wait、barrier 约束保留。不能把整个 storage 的所有访问强制串行化，也不能把地址未知当作互不别名。

时钟用 max-plus 转移表达。已证明的循环通过紧凑转移合成，驻留 CTA 共享端口按依赖就绪事件重放，必经 CFG 块展开；分支包络和紧凑 loop 的服务仍用保守预约。超大网格使用同一事件图按排空的 CTA 批次重放，显式标记近似。VMEM/LGKM pending counter 与 native live-out 跨 CFG/循环边界保留。wave/CTA 发射与 CU 共享服务分别归一化；LDS/VMEM 后端排队延缓完成，但不阻塞独立前端发射。phase 统计仍保留必经同步点和未等待 counter，不再用整个 phase 同时占用多个端口来计价。仍不保证复现真实硬件 warp 调度。

TTGIR 使用类型/Layout lowering、地址关系和 typed liveness，不读取候选 ISA 或真实寄存器分配。ISA 使用自身产物与资源；只有位置、宽度、访问语义、循环次数/作用域及完整有限迭代分类全部匹配，才允许 finalized TTGIR LinearLayout 几何指导 native global access。LDS/EXEC 仍分析实际下降产物；两层成本不混排。TTGIR 在实例几何之外尊重固定版 lowering 的 AxisInfo 宽度约束；ISA 层先按已证明的 launch 类查询物理 packet 价格，再按类基数组合，不假定运行时概率。无法覆盖的控制/下降/原语保留明确原因。

独立价格来自冻结的硬件微基准。issue/completion 按路径、宽度、状态、策略等匹配，无就近几何查询。窄 scalar-subword 缺精确 completion 时仅在同路径/策略/方法家族内作保守组合，明确标注机制推导。16-wave 空队列 Barrier 与已匹配的窄宽 `glc` load 价格见 [BW1000 补测核查](bw1000-supplement-calibration-20261121.md)。不能直接匹配的事务拓扑逐 wave 按已证明 cohort 组合；同方向/缓存条件的最快流量只作字节服务参考，不将同宽 global 流速别名为 buffer 通道。匹配的单宽 stream 保留为独立场景而不是总分；匹配的 SMEM 使用 32 MiB 冲刷场景的独立完成数据，保留标量 issue、RAW 和 LGKM。字节通道与发射端口是不同约束，completion 不作为额外带宽费用重复相加。SSA line union 只跟踪 compulsory footprint；对无已完成复用证明的物理包分别计通道工作。

未知访存不使用概率或随机地址。保留连续性、广播、地址相等和掩码约束，剩余请求保守取数。完成后的空间覆盖或相同 native 地址寄存器版本的子区间，以及容量/别名/执行帧证明共同决定 L2 复用；写入和互斥路径隔离使相关证明失效。LDS dual 指令保留两个真实 offset，不把不支持直接写成 64-way 已证冲突。不从 allocation 大小直接推断缓存命中，不隐式建模跨 kernel/stream 缓存重叠。

## 控制、选择和输入

未知但有限的分支使用 Flow 的可达路径成本包络；未证明有限次数的数据依赖重复仍停止整个算子判断。严格嵌套/不相交的已知次数自然循环复用 Loop/Flow，多 latch 或不可约交叠仍保留缺口。有限分支包络不是分支概率，也不把未知循环猜成固定次数。

全部候选独立 TTGIR 评分。归约、scan 或布局重排场景不能用粗略签名证明被裁剪的余下布局不会赢，因此用完整池做 ISA 精化。没有该义务时，前沿保留全局最低、每个物理实现 cohort 最低、不可评分者和显式 baseline_id；只有唯一有效且无未知才直接返回，否则精化该前沿。ISA 只选有效子集，全部失败无赢家。没有按赢家调参的 top-k、B0 分数优惠、恢复 TTGIR 赢家或后继层补晋级。最终精确并列用稳定 Layout 身份选执行代表。

可选 input_facts 只接受源码证明的整数 fill/affine/literal 初始化。生产者在 meta tensor 上重放冻结构造，不运行 kernel 或观察 RNG/tensor payload；调用绑定检查 dtype/shape/stride/offset、全图写入和别名。两层读取相同只读事实，load 仍计成本；循环次数必须覆盖整个 launch 域，不采 pid0 替代证明。

fast/evidence 使用相同评分和选择；fast 保留逐候选紧凑记录，evidence 进一步保留阶段、资源、指令/几何及价格依据。缓存绑定工件实际内容、输入（含 initializer）、层、代码/配置和硬件身份；同路径内容变化重建事实，超时/失败不作否定缓存。事务 residue/line-count 使用精确有限缓存，不以采样替代几何。

## 当前限制

部分 TTGIR 控制/shape/循环携带值、extern lowering 和 typed liveness 仍有缺口；r25 的 combine 触发统一 Expr/int 执行异常，机制回归没有覆盖。recurrent/group_mm 已取得源码长度事实，后续绑定仍未完成。混合 wait/Barrier、SMEM 并发服务与缓存局部性仍有实测缺口，聚合依赖、硬件服务和保守缓存事实仍可能造成排序偏差。

v5 完成独立实测接入和历史缺价样例核查，尚无同版本完整 55 池结果。冻结的 v3 全池和 v4 三池仅作为比较基线。
