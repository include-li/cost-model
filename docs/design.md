# 当前结构：graph-replay-cost.v2

更新：2026-11-18。最新 r26 机制/接口检查通过，尚无该版本算子池验证；按用户要求停止。全 55 近优目标未完成，详见[进展报告](reconstruction-progress-20261118.md)。本文件说明实际实现，不将机制检查通过写成质量验收通过。

## 单一计算路径

`Predictor → selection.select → guarded candidate score → core.plan → TTGIR/ISA facts → algebra → complete graph cost`。

`scoring.py` 保留 caller 适配与原有显式模型工厂兼容；默认 SourceModel/MachineModel 进入新核心，不调用旧 `IRDependencyScheduler`、`NativeModel._regions` 或 `stream_cost.cost`。回归明确禁止这些调用来核查边界。

| 模块 | 实际职责 |
|---|---|
| `core/source.py` | TTGIR SSA、物理 lowering、ownership/地址事实、有限控制包络 |
| `core/machine.py` | 发射的 ISA、寄存器/LDS 资源、地址/bank、wait 与自然循环树 |
| `core/control.py`、`core/memory.py` | 可达 CFG/循环携带绑定；字节范围与必要内存依赖 |
| `core/hardware.py` | 独立条件价格、issue/completion、字节服务、容量与缓存证明 |
| `core/algebra.py` | 依赖/端口时钟、Flow/Loop 转移、有限驻留 ready-time 日历 |
| `core/plan.py` | 每个真实 kernel 调用计费，按串行 Graph 合成完整方案 |
| `selection.py` | 点分比较、物理实现精化前沿、失败/并列与稳定代表 |

核心共 8 文件 1,561 行，selection 129 行；没有另建第二套评分框架。复用底层设施仍有较多历史代码，行数和机制检查数量不代表维护风险或质量已经达标。

## 成本组合与事实边界

发射间隔控制资源下次接收工作的时间，完成延迟控制依赖就绪。独立资源可重叠，真正的字节区域 RAW/WAR/WAW、wait、barrier 约束保留。不能把整个 storage 的所有访问强制串行化，也不能把地址未知当作互不别名。

时钟用 max-plus 转移表达。已证明的循环通过紧凑转移合成，驻留 CTA 使用 ready-time 事件日历，状态精确重复时加速，不再固定轮转阻塞已就绪工作。VMEM/LGKM pending counter 跨 CFG/循环边界保留；wave/CTA 发射与 CU 共享服务分别归一化。仍不保证复现真实硬件 warp 调度。

TTGIR 使用类型/Layout lowering、地址关系和 typed liveness，不读取候选 ISA 或真实寄存器分配。ISA 使用自身产物与资源；只有位置、宽度、访问语义、循环次数/作用域及完整有限迭代分类全部匹配，才允许 finalized TTGIR LinearLayout 几何指导 native global access。LDS/EXEC 仍分析实际下降产物；两层成本不混排。无法覆盖的控制/下降/原语保留明确原因。

独立价格来自原有冻结数据。issue/completion 按路径、宽度、状态、策略等匹配，无就近几何查询。窄 scalar-subword 缺精确 completion 时仅在同路径/策略/方法家族内作保守组合，明确标注机制推导；16-wave barrier 仍缺价。不能直接匹配的事务拓扑按已证明 cohort 组合。字节通道与发射端口是不同约束，completion 不作为额外带宽费用重复相加。

未知访存不使用概率或随机地址。保留连续性、广播、地址相等和掩码约束，剩余请求保守取数。完成后的空间覆盖或相同 native 地址寄存器版本的子区间，以及容量/别名/执行帧证明共同决定 L2 复用；写入和互斥路径隔离使相关证明失效。LDS dual 指令保留两个真实 offset，不把不支持直接写成 64-way 已证冲突。不从 allocation 大小直接推断缓存命中，不隐式建模跨 kernel/stream 缓存重叠。

## 控制、选择和输入

未知但有限的分支使用 Flow 的可达路径成本包络；未证明有限次数的数据依赖重复仍停止整个算子判断。严格嵌套/不相交的已知次数自然循环复用 Loop/Flow，多 latch 或不可约交叠仍保留缺口。有限分支包络不是分支概率，也不把未知循环猜成固定次数。

全部候选独立 TTGIR 评分；前沿包含全局最低、每个物理实现 cohort 最低、不可评分者和显式 baseline_id。仅当前沿只有一个有效候选且无未知时直接返回，否则精化该前沿。ISA 只选有效子集，全部失败无赢家。没有按赢家调参的 top-k、B0 分数优惠、恢复 TTGIR 赢家或后继层补晋级。最终精确并列用稳定 Layout 身份选执行代表。

可选 input_facts 只接受源码证明的整数 fill/affine/literal 初始化。生产者在 meta tensor 上重放冻结构造，不运行 kernel 或观察 RNG/tensor payload；调用绑定检查 dtype/shape/stride/offset、全图写入和别名。两层读取相同只读事实，load 仍计成本；循环次数必须覆盖整个 launch 域，不采 pid0 替代证明。

fast/evidence 使用相同评分和选择；fast 保留逐候选紧凑记录，evidence 进一步保留阶段、资源、指令/几何及价格依据。缓存绑定工件实际内容、输入（含 initializer）、层、代码/配置和硬件身份；同路径内容变化重建事实，超时/失败不作否定缓存。事务 residue/line-count 使用精确有限缓存，不以采样替代几何。

## 当前限制

部分 TTGIR 控制/shape/循环携带值、extern lowering 和 typed liveness 仍有缺口；r25 的 combine 触发统一 Expr/int 执行异常，机制回归没有覆盖。recurrent/group_mm 已取得源码长度事实，后续绑定仍未完成。16-wave barrier 缺独立条件；聚合依赖、硬件服务和保守缓存事实仍可能造成排序偏差。

目前没有最新 v2 全 55 指标；5 个定向算子在各自快照上近优，但 conv2d、dequantize 等仍明显误选。r26 的嵌套循环实现只有机制检查，没有池级验证。历史 r7 的 16/55 不代表当前准确率，不拼接不同版本、可评分子集或 B0 回退来宣称达到 50/55。
