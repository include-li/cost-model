# TTGIR 图回放模型结构

[v34 独立校准与历史六池](bw1000-gpu3-integration-20261122.md) · [v33 证明边界](bw1000-ttgir-proof-boundaries-20261122.md)。

## 单一计算路径

`Predictor → selection.select → guarded candidate score → core.plan → TTGIR facts → algebra → complete graph cost`。

`Predictor` 显式调用 `core.plan`。`plan_inputs.py` 负责调用图绑定和可比性身份，`models/ttgir/program.py` 负责 TTGIR 程序和调用事实。`scoring.py`、`IRDependencyScheduler` 等是显式参考引擎，不按版本字符串自动切换；默认 `SourceModel` 不再继承旧评分器。

| 模块 | 实际职责 |
|---|---|
| `models/ttgir/ttgir_hardware.py`、`plan_reuse.py` | 缓存布局与指令 lowering，不缓存当前帧的绝对包地址或后续就绪证明 |
| `core/source.py`、`core/source_access.py` | TTGIR SSA、当前帧地址/谓词和缓存返回证明，输出依赖图 |
| `core/source_launch.py`、`core/source_grid.py` | launch 计价，选同一联合回放或注明原因的包络，独立调整有证据的费率 |
| `core/control.py`、`core/memory.py` | 可达 CFG/循环携带绑定；字节范围与必要内存依赖 |
| `core/hardware.py` | 独立条件价格、issue/completion、字节服务、容量与缓存证明 |
| `core/algebra.py`、`core/calendar.py` | 依赖/端口时钟、Flow/Loop 转移、有限驻留端口事件日历 |
| `core/dispatch.py` | 按已证 logical wave 分配 SIMD 发射；物理槽位是可复算的均衡场景 |
| `models/ttgir/ttgir_lowering.py`、`core/source_circuits.py` | 已定价的独立寄存器分量、依赖与发射分包 |
| `core/source_frontiers.py`、`core/source_view_frontier.py` | VMEM/LDS 寄存器包的就绪证明，纯寄存器视图的字段依赖 |
| `core/source_read_reuse.py`、`core/source_cache_replay.py` | 不可写读的 CTA / 迭代身份、完成后的字节距离和缓存端口记账 |
| `core/plan.py` | 每个真实 kernel 调用计费，按串行 Graph 合成完整方案 |
| `selection.py` | 名义时钟比较、调度窗口内的资源比较及稳定代表 |

核心仍为同一套事实、硬件、依赖与调用图合成，不为归约另建评分框架。复用底层设施仍有较多历史代码，行数和机制检查数量不代表维护风险或质量已经达标。

### TTGIR 的等价执行快路

单输入的零指令 view 可以一次绑定各 wave 的 SSA 时钟。原完整结果仍等待所有 wave。同一 raw-buffer 包内的零指令报告汇合可在包末批量执行，逐 wave 保留自己的前序报告和共同缓存行返回的依赖。该表示缩减循环预算中的节点数，保留原展开上限、端口工作量和物理发射事件。只有同一 wave 在包内没有后续 VMEM 发射时才合并这些报告。

先按原展开与事件预算选择图档位，再实例化选中的 wave/packet 图。非时钟输入闭包、纯循环配方、几何和端口拓扑可复用；CTA 队列、别名后的执行时钟及已完成缓存返回仍属于本次回放。回放状态只为真实汇合保留前驱计数；没有补位时，已证明端口隔离且顺序固定的局部预约可以变成依赖边，保留完整服务尾部和原事件编号。原始图仍决定 replicas、cohort 和预算，不能用缩减后的图重选调度场景。

对被多次回放的稠密时钟图，执行程序按前驱 ID 的固定区间提取重复的 `(前驱, 权重)` 集合。每组共享的最大值只在整组真实完成时发布，并以零延迟供原事件引用；这既保留各次浮点加法，也保留事件变为可见的时机。只消费一次的中间组内联，小图或边数降幅太小的图直接使用原关系。共享的纯时钟节点不占端口、不参与事件预算，也不改变已证明的访存返回时机或任何可发射事件的 ID。

在同一次拓扑顺序的合并过程中，共享前驱区间可以复用按相同掩码消除节点后得到的权重。缓存受前驱边数约束，换一张图就清空。保留原边的权重优先参与最大值合并，再按原顺序叠加替换边。

紧凑控制区域的物理预约计数由其非零服务决定。旧时钟图会为该区域先预约一次，再用符号依赖更新完成时间。逐 CU 回放在原预约预算和原类别权重下确定 CTA 数量，只为实际分得 CTA 的类别构造时钟图。只有一个 CTA 且需要比较所有类别上界时，每个类别仍参与回放。

当设备事件预算无法容纳持续补位的冷 HBM 场景，逐 CU 日历按活跃 CU 的份额预约 HBM，让发射后的服务等待继续传给依赖者。整卡 backing 工作仍提供独立下界。这个场景复用原有 CTA 和波形图，预约数量由原图决定。

紧凑 TTGIR 输出省去诊断阶段回放。当 v59 已规定联合设备时钟替换冷 CU 时钟，或整数上界足以证明冷 CU 项不会改变最大值时，按需跳过冷 CU；否则仍运行它。诊断输出仍产生完整冷时钟和阶段摘要。两路径共享评分原理与选优规则。

## 成本组合与事实边界

发射间隔控制资源下次接收工作的时间，完成延迟控制依赖就绪。独立资源可重叠，真正的字节区域 RAW/WAR/WAW、wait、barrier 约束保留。不能把整个 storage 的所有访问强制串行化，也不能把地址未知当作互不别名。

软件转换和有证明的 DPP 归约保留分量间的独立性；各 wave 必须有相同且完整的分量工作量证明。算术包在现有 CTA 图中按时钟发射，原完整 SSA 结果仍等所有输出包，且保持同一原语价格和端口工作量。超预算时每包可包含多个同类分量。严格 FP32 除法保留聚合价格：固定版 LLVM `VOP3Instructions.td` 允许 `DIV_SCALE` 写显式谓词寄存器，但 `DIV_FMAS` 的匹配读取物理 VCC；`LowerFDIV32` 在非 IEEE denormal 模式下还插入状态修改。单独 TTGIR 未证明实际谓词交接、状态修改或发射重排。

地址区间放得进 L2 只提供容量信息。可能产生共享复用或返回重定时的联合设备回放保留实际 CTA 到达和端口竞争。其余场景使用原通道工作量和适用的本地回放。按原价发射后，只有实际完成的填充、保留距离和别名证明允许改算对应的请求。地址或谓词依赖 PID 时，填充只能在同一真实 CTA 内复用；依赖循环归纳量时，迭代也参与身份。未识别的 loop carry 不作为重复证明。CU 成组回放只保留可证明的跨 CTA 同址读。普通 global load 也可通过单一只读 ABI 根、纯 SSA 指针偏移和完整地址区间参与；`tt.addptr` 的结果继承指针类型而非末尾打印的偏移类型。整组或独立请求包均须证明各自的完整地址覆盖。以 ABI 分配基址、仿射步长和缓存行大小的公约数划分区间，只认可对所有基址相位都访问同一组缓存行的复用。回放若撤回了已知物理请求包，将以原 backing 工作回放，不能拿整组的最迟到达代替各包的缓存证明。请求到达由 VMEM 发射和依赖决定，HBM/L2 真正入队后才发生排队；一次等待 L2 的读不会截断同 CTA 独立的 HBM 请求。

长网格的设备回放受实际端口发射事件预算约束。按整数 launch class 划分完整驻留批组时，用实际不同批组的发射数检验预算；相同批组只求解一次，端口服务和完成时钟仍按重复次数累计。先找可容纳的较大批组以减少人为 drain；不构造不满初始驻留槽的批组来换取更多缓存命中。没有可行完整批组时仍走独立端口包络。

对覆盖所有物理 CTA、没有复制或批组 drain 的联合回放，若有相同图档位的已证冷回包重叠或热回包重定时，采用联合完成时钟，包含其真实退役/补位事件。旧本地冷路径只保留为诊断：它把孤立 RAW 放在传输之后，不是联合依赖的下界。如果没有证据减少后端传输，仍保留独立的整网格字节服务下界。

设备回放的等价 CU 成组是一种有预算的调度场景，而不是要求真实 CU 同步。常驻窗口内默认保留各 CU。整机事件超预算时，规则整数类别可按物理 CU 的均衡配额估计。规则大网格先找保持各整数类别和 CU 数都整除的最大副本数，同时至少保留两个独立的服务客户端。配额保留实际 CTA 数、发射工作与后端服务。只有整组都读取同一个不可写请求身份时，才把不同副本的相同行视为一份缓存容量，并以首个完整 HBM 响应作为共享填充的最早可见点。物理请求、后端时钟和本 CTA 的成组 SSA 就绪仍按全部副本计；不合并未完成的 miss，不改变 store-reload 的流量距离。依据独立实测的默认 `buffer_load_dword` 及有确切 GPU3 冷/热配对的窄读缩短 L2 RAW 时，保留 VMEM 发射、传输、同类 wave 回包顺序和后端工作量。完整逻辑 wave 组的最大回包也保持顺序，即使物理 SIMD 被时分复用；不以匿名波次代替组证明。当前 evaluator 必须证明有效 lane 的地址分歧。单个有 mask 的原始读可拆出编译器实际发射的 offset select，完整记账后才把 RAW 放到请求端；不删运行时已知为真的 mask 指令，也不借用其他宽度的测量。

有 CU 复制组时，额外容量凭据可把完整的已证明只读共享行集一次性计入同一个 L2 上限。重复传输仍付端口和原延迟，但不产生新的容量占用。其余每笔请求必须有适用于所有副本及循环位置的行数上界（或不启用该凭据）；按副本全量计入独立距离时钟。原有填充完成、替换区间和 store/reload 物理流量距离不被这一容量证明替代。

有多个发射 CU 且没有 store/reload 账本时，HBM 采用同一并发首请求模型，不以缓存地址能否证明来切换端口仲裁。若同一已证明的不可变行集合具有默认 raw-buffer 返回报告，可等待在途填充；私有行还需要对所有 CTA 成立的仿射证明，并按实际 CTA 隔离。同一个填充完成并不代表后续请求必定命中：服务前重新检查容量，命中仍付 L2 服务；驱逐则按 HBM 重发。副本组的并发填充采用组完成上界，不猜提前可见的单副本回包或真实硬件请求合并方式。

规则单类别网格越过首个硬件驻留窗口时，不必仅靠所有类别和 CU 数的最大公约数复制。对每 CU 承担 `q` 或 `q+1` 个 CTA 的均衡场景，分别用整数权重 `C-r` 和 `r` 表示同组 CU（`q,r = divmod(grid,C)`）。该场景保留物理 CTA、每 CU 驻留、SIMD 时钟及所有字节；HBM 并发首请求按实际 CU 数获得带宽份额，而不是两个组各一半。L2 复用仍要求各组自己的填充和容量见证，组尾收到后才推进同组依赖。它不声称硬件按固定 quota 派发，且不用于不规则多类别、单 CU 尾部或没有实际压缩的网格。超事件预算时分批也保留各组完整首驻留槽，不能靠少计一组获得证书。跨 CU 组的共享填充若含独立校准的 L2 发射节拍，字节之外还有有序的共享接收时钟。现有求解器不能把一个不等宽组的物理发射分成有相位的子队列并在中途对其他组公布填充，因此保留等宽副本。CTA 私有的有节拍请求不会发布其他组可见的行身份，不阻止分组。

local 补位回放可选用不改变分数的上界证书。把端口忙区间删除后，仍驻留的 CTA 只能沿自己的 RAW 就绪 DAG 等待；有待发射 CTA 时，每段空闲同时占用全部驻留槽，补位结束的尾段最多是一份 CTA 路径。以端口预约总忙时作上界，再加按整数类别加权的空闲路径界；固定点向上取整额外保留浮点加法与收缩余量。只有该界明确低于已定价的设备场景时才省 local 建图紧缩与回放；整段无法证明的可在真实 CTA 退役点重新检查，把已预约、尚未完成的端口尾时钟加回剩余预算。物理事件预算与原图逐项绑定且总量一致时，从剩余忙时扣除已经发射的预约，并保留它们尚未完成的尾部；绑定失败仍用全 CTA 上界。部分证明不是精确分数，不进入点值回放缓存；仍无法证明时用完整原日历。

时钟推进保持同一确定性事件顺序。完成 layout 与 SIMD 槽位绑定后，同一物理端口使用同一整数时钟槽；HBM 并发仲裁只在请求入队/退役时更新下一次完成时钟。local 回放的串行上界只是无影响证明：逐 launch class 按真实整数 CTA 数扣减余量，若超过下界比较所需范围，就停止查证并执行原回放。没有删除任何发射、改变波形、降低图档或替换评分上界。

同一 CTA 内的默认 raw-buffer 读可以共享物理缓存行。寄存器包仍按参与 wave 收取 VMEM 发射工作，后端按允许的基址相位计算行集合。窄读默认保留各寄存器包独立冷填充。对能证明运行时谓词等价的跨包访问，已知形状门先排除越界 lane，再用谓词可观察的逻辑坐标区分未知位。共享行只有在每个允许的基址相位上由同一未知位控制时，才可以等待先前包的首填并计作 L2 重读。几何始终覆盖所有可行 lane，实际稀疏率不进入评分。账单按原始 CTA 和寄存器包保全，超出证明或事件预算时选用已证明的较粗路径。[AMD L2 的 pending-line 机制](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/docs-7.14.0/conceptual/cdna/l2-cache.html) · [HCU 的 raw-buffer 掩码寻址](../../third_party/hcu/lib/TritonHCUGPUToLLVM/BufferOpsEmitter.cpp)

共同首填释放传输边，每个 wave 的地址准备、VMEM 发射和结果消费者有各自的就绪时钟。完整 SSA 结果与内存副作用仍等所有相关包完成。只有匹配的默认寻址、指令与宽度才使用已校准的回包价。冷路同时保留隔离 RAW 下界和传输后的返回边。能在所有基址相位证明由先前读取覆盖的包可以使用暖返回价，同时等待证明到的冷填充和 L2 服务。

低位整数地址不用虚拟加法计价：同 layout 的 i64→i32 只读子寄存器；i32→i64 若所有可见使用沿保低 32 位的运算/视图流向截断，扩展的高位不发射。保留原 producer 边，能观测高位的比较、地址或控制使用继续按原价。布局跨 wave 搬运不被视为这种寄存器内别名；上层只去掉有证明的 cast，不删除数据转移。

对随 CTA 或循环位置变化的只读 raw-buffer 请求，单个图几何代表的数值相等不能证明其它 CTA 也相等。有限循环必须在保留符号 CTA ID 的独立结构分析中证明相同的字面上下界和步长。逐包证明统一的仿射地址平移、全范围 mask 恒真且字节偏移不溢出；回放实例化实际迭代后才绑定 64B 缓存行。不同副本只复用各自的行（不共享第一包填充，不减副本占用）；直接调度的 CTA 也能用同一证明识别不同循环里的完整同址请求；不同宽度可用同一虚拟 CTA 内已经完成的窄包并集覆盖，任何一包未回或 L2 距离超限均不抵扣。未经证明的情况走旧路径。

对于 LDS 原子取号后写入的 `i32` 地址，只有同一单字计数器从零初始化、生命周期内仅 `+1` 且不回绕、并且写 mask 证明原子 lane 活跃及 ticket 落在同一 32 字 bank 行，才用无同字碰撞的计价。各 wave 可在自己的 SSA 输入就绪时发射，保留目的区整体别名、LGKM 及完成依赖。GPU3 的单 CTA 混合原语对照不支持把普通写和原子银行工作当成互不干扰；普通写银行服务保守等待已有原子银行工作，不增加假的指令屏障。

经对齐、分波和完整内存范围证明的标量 / 打包 LDS 读进入同一个 CU 银行就绪队列。一个 wave 的读不用等源码中排在前面的慢兄弟 wave 才能入队；真实写读别名、同 wave 发射、回包和 LGKM 发布依赖仍保持。独立 GPU3 同址原子取号对照未观察到写后读取计数器时还有未应用的增量；该对照不足以放宽普通写对原子服务的约束。**没有**用算子或布局实测拟合排队系数。

已定价的 VMEM 包和可证明的 LDS 读取前缀共享同一寄存器就绪接口。`tt.reshape`、`tt.split` 只有通过 `ViewOpToLLVM.cpp` 的寄存器顺序及逐 lane/wave 线性布局检查，才可按实际字段等待。完整读返回、缓存行占用、LGKM 和 LDS 同步不缩短；遇到不明映射或重写撤回仍使用完整 SSA。

同一 SIMD 上驻留多个 wave 时，能证明 wave 所有权不变的运算可用各自的 SSA 时钟。回放仍按同一物理端口的顺序发射；跨 wave 传输、严格除法、共享内存副作用和控制边界沿用完整时钟。经过地址证明的标量 LDS 读可以产生各 wave 的结果；银行服务总额、读的副作用和 `lgkmcnt(0)` 的最迟完成项仍保留。对 broadcast、expand_dims、transpose、join 和 bitcast 逐一验证硬件坐标后才传递这些时钟；部分 wait 不采用这一投影。

同 wave 的 scan 和带 DS shuffle 的 subgroup reduction 按 lowering 的 shuffle、组合等完整阶段发射，不把 `LGKM` 和 `VALU` 一次同时占住。即便 CTA 只有一个 wave，其他驻留 CTA 也能在它等待时使用空闲端口。整条 SSA 结果仍等最终输出；这一个 collective 在 `lgkmcnt(0)` 队列中的贡献截至最后的 DS 返回，不延至之后的算术写回。纯 SSA 转接、端口聚合出来的完成时钟不是发射，不能阻塞无关的控制转移。没有部分 wait 或具体 LLVM machine scheduling 的断言；超预算保留整操作。

依据 HCU [`ScanOpToLLVM.cpp`](../../third_party/hcu/triton/Conversion/TritonGPUToLLVM/ScanOpToLLVM.cpp)，跨 wave scan 将前缀计算、LDS store、CTA 发布、LDS load 和后缀计算分开，屏障不能拖住自己的前置发射。HCU [`isCvtWarpSync`](../../third_party/hcu/triton/Analysis/Utility.cpp) 对 LDS 布局转换还要求 warp 维不广播；只证明逻辑上 wave 内可达不够。该情形不能移除 CTA 屏障。地址零复用只在没有显式/长期共享区时证明，覆盖 lowering 已知的 conversion、scan 和 reduction scratch 生存期，并在下一操作前按 [`Membar.cpp`](../../third_party/hcu/triton/Analysis/Membar.cpp) 插入同步。没有新校准值、布局特例或实测反馈写入模型。

同一 LDS 字地址、CTA relaxed 且有返回值的 i32 原子加，在所有寄存器请求均覆盖各 wave、且原共享服务能匹配独立原语时，按 wave 发射。直接 `local_alloc` 的 memdesc 形状只是存储大小，不能把其中的维度误算成 lane 地址依赖；静态证明和不透明掩码下的确定同址请求均使用同一时钟规则。单请求 LGKM 发射价来自 W1 独立样本；所有 wave 仍竞争同一个 CU 原子服务端口，原 bank 工作量不变。允许同 wave 的寄存器使用者等它自己的返回，不允许别名读写或 `lgkmcnt(0)` 跳过其它未完成请求。仍保留完整 SSA 就绪、部分 wait 的整操作回退及实物理端口回放预算。它是可复算的到达/仲裁场景，不预测实际票号或哪个 wave 先返回。

HCU `TritonGPUToLLVM.cpp` 在 TLE 指针部分转换之前建 `ModuleAxisInfoAnalysis`，而 `LoadStoreOpToLLVM.cpp` 只有在改写后的指针仍能拿到合格 AxisInfo、且返回值未使用时才选择 wave 内原子合并。智源 CPU 的合成 `tle.local_pointers` 对照在有用和未用返回值时都产出直接的 `addrspace(3)` `atomicrmw`，无分组合并 intrinsic。两份归档编译器的相关源文件一致；合成样例不是候选的后端证据，模型不为这类请求假设合并、均匀数据分布或新硬件计价。

时钟用 max-plus 转移表达。TTGIR 在预算内展开已知迭代并绑定逐次携带、保留同一作用域内已证的发射包。初始驻留和补位走同一回放；必经 CFG 块可展开，未知分支和超预算循环使用紧凑转移。已证的 wave 在均衡 SIMD 槽位发射，单端口 FIFO 只唤醒下一项。完成的 CTA 释放槽位给下一项。大网格超预算时，同类整数 CTA 可按等价 CU 副本成组：CU 发射平行，设备服务按实际副本数收费，成组结果等待最后一个请求；否则可使用排空的 CTA 批次或独立通道包络。以完整操作图确定成组数及排空批次，再尝试使用更细的包图。细图超预算时，先撤回 wave 私有事件并保留其他已证明的包，再退回完整操作。已选的 CTA 数、设备工作量和批次边界不变。证据标记采用的近似。纯就绪时钟只有在所有前置项时间都已确定后在图内传递；只有真实端口事件和 CTA 完成参与全局队列。纯时钟的收缩工作由原图边数限制；保留的结点在图内传递，与物理发射无关，不再影响 CTA 分组。物理读覆盖在组图时映射成稳定 ID，执行时不重复解析地址。VMEM/LGKM pending counter 与 native live-out 保留。LDS 原子的最后发射、CU 共享服务和完成分别记账。phase 只用于解释，真实硬件 wave 调度次序不可从 TTGIR 唯一恢复。

若 TTGIR 不含显式或跨操作生存的共享 allocation，HCU `resolveScratchBufferLiveness` 将普通 scratch 限定在单个操作内，分配器可确证这些区域均从偏移 0 开始。按 `Membar` 在后续转换重写 scratch 前插入 LDS 发布；不在同一转换的写和读之间补造 CTA 屏障。显式 `lgkmcnt(0)` 出口可以收拢此前所有 LDS 别名时钟，VMEM 的别名、排队和完成仍独立保留。HCU TLE 的 `Membar` 过滤同区域 atomic/atomic 配对：对已解析为 CTA 内 relaxed 的共享 RMW，不补造 rendezvous，并允许在前一次返回前入队；发射顺序、共享原子服务、SSA 的 RAW 和后续普通读写的发布约束仍保留。

对于一维无 swizzle 的显式 LDS allocation，只有直接供普通标量 dword 读取使用的字面量地址才可折入 DS 的 16 位字节偏移。在同一控制作用域内，这些读取共享一次 base VGPR 物化；各次 LDS 请求、别名约束和等待保留。依据 `LocalPointersOpToLLVM.cpp` 和固定版 LLVM `SelectDS1Addr1Offset`。同一读作用域内，经过分配对齐和逐字覆盖证明的四个相邻 dword 可合成一个 DS b128；四个原结果一同就绪，其他共享副作用仍不跨越。独立 LLVM 合成样例确认了这一 lowering，未读取候选 ISA。对于生命周期内只接受布尔值的 0/1 整数链，保留 Wave64 掩码表示；一旦逃逸到实际整数用户则保留物化。对于谓词被证明 wave 内一致、两条数据臂均已是标量或字面量的整数选择，按 VCC/EXEC 到 SCC 后发射 `s_cselect_b32`，并保留向量边界的物化。普通 LDS 数据臂仍走向量选择。

TTGIR 使用类型/Layout lowering、地址关系和 typed liveness，不读取候选机器码或寄存器分配。汇编微基准只用于独立硬件校准。

独立价格来自冻结的硬件微基准。issue/completion 按路径、宽度、状态、策略等匹配，无就近几何查询。窄 scalar-subword 缺精确 completion 时仅在同路径/策略/方法家族内作保守组合，明确标注机制推导。16-wave 空队列 Barrier 与已匹配的窄宽 `glc` load 价格见 [GPU0 补测](bw1000-supplement-calibration-20261121.md)；默认策略窄宽、SMEM 以及无隐式 LGKM 排空的 ISA Barrier 见 [GPU3 校准](bw1000-gpu3-integration-20261122.md)。不能直接匹配的事务拓扑逐 wave 按已证明 cohort 组合；同方向/缓存条件的最快流量只作字节服务参考，不将同宽 global 流速别名为 buffer 通道。匹配的单宽 stream 保留为独立场景而不是总分；匹配的 SMEM 使用 32 MiB 冲刷场景的独立完成数据，保留标量 issue、RAW 和 LGKM。字节通道与发射端口是不同约束，completion 不作为额外带宽费用重复相加。SSA line union 只跟踪 compulsory footprint；对无已完成复用证明的物理包分别计通道工作。

[海光光合平台](https://developer.sourcefind.cn/) 提供 BW1000 产品说明，未公开具体调度时钟；建模的 CU、Wave64、LDS 和缓存容量取自 [智源设备枚举与实测](../../../../flagos/HARDWARE.md)。[AMD 的发行说明](https://rocm.docs.amd.com/projects/HIP/en/latest/understand/hardware_implementation.html) 用于参考 wave 发射和驻留机制，具体时间仍取 gfx936 微基准。FlagTree HCU 的 [TargetUtils](../../third_party/hcu/lib/TritonHCUGPUToLLVM/TargetUtils.cpp)、[BlockPingpong](../../third_party/hcu/lib/TritonHCUGPUTransforms/BlockPingpong.cpp) 和 [MemoryOpToLLVM](../../third_party/hcu/lib/TritonHCUGPUToLLVM/MemoryOpToLLVM.cpp) 分别说明目标 lowering 选择、不同 wave 的发射重叠、显式等待与 CTA 同步的边界。编译器的 ISA 家族分类不等价于实卡吞吐参数。

TTGIR 驻留按各 SIMD 的整 wave 槽约束，与均衡槽位回放一致。设备枚举的 196,608 个向量寄存器字按四个 SIMD、每 wave 64 lane 折算为每 SIMD 768 个 wave 级向量寄存器；与 [HCU 编译器 gfx936 的 `support-768-vgprs`](../../third_party/hcu/backend/compiler_hcu.py) 一致。每个 SIMD 内按分配粒度上取整后才能放入完整的 wave，剩余碎片不跨 SIMD 合用。输入仍然是 TTGIR typed liveness，不是后台分配或 spill 的实测值。

HCU 默认 buffer 对掩掉的 lane 先选择 OOB 偏移。有地址和请求包证明时，把 `v_cndmask_b32` 作为本包的发射前置，允许下一包的偏移运算与上一包返回重叠。重写要守恒 CU 和 wave 发射工作、设备流量、内存副作用、完整 SSA 输出；未证的包继续作为整体预约。

未知访存保留连续性、广播、地址相等和掩码约束，剩余请求保守取数。缩短 TTGIR 的 L2 返回延迟仍需要整 launch 容量场景和前读的 SSA 完成依赖。对 ABI 和 TTGIR 证明只读、地址不随 CTA 变化的加载，根据已完成的同地址读和实测容量选 L2 队列，并保留原依赖尾延迟。L2 拥塞只推迟服务；等到服务时重新核对容量，过期的请求再去 HBM。写后读仍需 store 完成边及逐行覆盖。源码遍历顺序不等于读完成。LDS dual 指令保留两个真实 offset；不从 allocation 大小推断缓存命中，也不隐式建模跨 kernel/stream 缓存重叠。

## 控制、选择和输入

未知但有限的分支使用 Flow 的可达路径成本包络；未证明有限次数的数据依赖重复仍停止整个算子判断。严格嵌套/不相交的已知次数自然循环复用 Loop/Flow，多 latch 或不可约交叠仍保留缺口。有限分支包络不是分支概率，也不把未知循环猜成固定次数。

只有一个有工作路径的提前返回在本地回放中保留分支发射和完整活跃路径。整卡活跃 CTA 的分布仍由已绑定的控制事实决定。已知路径内的输入与写回准备按基本块处理，跨块的控制门和 SSA 边照常生效。

所有完整布局按 TTGIR 独立计分，并在同一比较域内选执行代表。缺证保留原因，点分相等时用稳定布局身份。单调用完整池若依赖本地近似时钟，每个有独立配对校准的候选可以报告一个冷读响应窗口。备选的名义差距须小于等于它自己的窗口，且其整网格 HBM 服务和前端发射工作须同时严格少于所有名义头名。取符合条件的最低名义分档。输出保留名义分，并在 `scheduling_comparison` 中记录为何选择了更少的硬件工作。窗口表示近似调度的比较分辨率。

可选 input_facts 只接受源码证明的整数 fill/affine/literal 初始化。生产者在 meta tensor 上重放冻结构造，不运行 kernel 或观察 RNG/tensor payload；调用绑定检查 dtype/shape/stride/offset、全图写入和别名。两层读取相同只读事实，load 仍计成本；循环次数必须覆盖整个 launch 域，不采 pid0 替代证明。

fast/evidence 使用相同评分和选择；fast 保留逐候选紧凑记录，evidence 进一步保留阶段、资源、指令/几何及价格依据。缓存绑定工件实际内容、输入（含 initializer）、层、代码/配置和硬件身份；同路径内容变化重建事实，超时/失败不作否定缓存。事务 residue/line-count 使用精确有限缓存，不以采样替代几何。

## gfx936 的发射与访存完成

HCU 的 MMAC lowering 按 batch、M、N 划分每个 wave 的独立累加器，每组沿 K 建立真正的结果依赖。给定独立累加器数 `A`、K 轮数 `K`、发射间隔 `I` 和单链返回时间 `D`，用 `(K - 1) × max(D, A × I) + (A - 1) × I + D` 计算末个结果的就绪时间。`A × K × I` 仍作为该 wave 的矩阵发射端口工作量。尾部小于整块时保留 HCU 会发射的复制 wave。校准取同设备的依赖 MMAC 链和饱和独立累加器链，F16 使用相同形状 BF16 的机制估计。 [HCU MMAC lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/DotOpToLLVM/MMAC.cpp) · [本机校准](../../../../microbenchmarks/bw1000/README.md#1-mmac)

矩阵输入的 LDS 前缀只有在布局证明完整覆盖指令操作数时才暴露就绪时钟。每个 wave 的所有权坐标差异须只落在 wave 选择位上，此时验证一个参考 wave 的完整寄存器和 lane 覆盖即可。另一个输入可继续使用完整 SSA 就绪点。LDS 原始发射、bank 服务及分配生命周期保持原有约束。

gfx936 行内 FP32 加法规约使用 HCU 的逐分量 XOR 降法。对保留 DPP 更新的路径，先拷贝旧目标，保留原累加值供加法读取。互补 ROW 更新之间要传递第一个更新的结果。依赖间隔取同设备的 ALU→DPP→ALU 组合测量，扣除三条指令本身的依赖延迟。wave 内的重复分量共用旧目标，下一分量在末次加法发射后可以写入该临时寄存器。末个结果按自己的返回时间完成。 [组合测量](../data/microbench/gfx936-zhiyuan-20261026/wave_cross_lane/wave_summary.csv) · [HCU XOR lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/Utility.cpp)

gfx936 普通 32 位掩码全局读在 lowering 的分支合流中为关闭的 lane 保留零值。对有 lane 依赖、编译期未常真的谓词，结果每个 dword 的预置进入同一发射计划，保留访存包和缓存行账目。对直接窄化为 MMAC F16 输入布局的分量，每两项需要一次寄存器打包。 [掩码读 lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/MaskedOpsToLLVM.cpp) · [MMAC lowering](../../third_party/hcu/lib/TritonHCUGPUToLLVM/DotOpToLLVM/MMAC.cpp)

对共同基址上随 lane 变化、编译期无范围的有符号 i32 全局地址索引，LLVM GEP 先扩展符号，再按元素字节数缩放，最后用带进位的两步加法形成指针。GLOBAL 的 SGPR 基址形式只接收零扩展的 VGPR 字节偏移。沿用 SSA 已证明的寄存器分组，将地址工作在 `tt.addptr` 计一次。捕获尺寸和访存掩码不作为选用窄地址形式的 lowering 证明。 [GEP lowering](../../lib/Conversion/TritonGPUToLLVM/ElementwiseOpToLLVM.cpp)

寄存器压力在可追踪的单块控制区域内计价。循环携带的数据与外围已物化且在本区域读取的数据都作为活跃输入。写回同一 storage root 时令旧 spill backing 失效。栈访问进入区域自己的 VMEM、通道和 SSA 时钟，循环按已证明的次数重复，分支按可行路径合成。该调度是在 256 个普通 VGPR 名称内的打包物化见证，实际机器分配和 private segment 大小仍由 HCU 后端决定。

循环内的 lane 或 warp 相关范围表按布局展开为入环时可复用的索引。循环外已经生成、在循环体中反复读取的 lane 相关整数表也参与分配，零指令视图共用同一个表。在单 CTA 的满载 SIMD 上，单 wave 寄存器预算取架构命名空间与该 SIMD 可分寄存器数的较小值。先给整段程序的打包数据峰值留出空间，再按源引用次数分配索引驻留槽位。索引表在使用它的控制区域占用寄存器或 backing，每次使用未驻留的字时计私有重载。

当固定输入的整数初始化证明使逐 CTA 的标量控制可枚举时，扫描记录各层循环上限、逐 CTA 的嵌套循环次数和各 TTGIR 操作的可达访问次数。各次访问仍用符号地址场景计价。无法做整卡事件回放时，用每个已绑定操作的最大单次端口工作乘其整卡访问次数。每 CU 至多一个 CTA 时，局部回放可以对预算内的不同控制路径取最大时钟。保留启动和收尾，证明相同的中段复用一次时钟转移，按重复次数合成并传递 SSA、端口和内存时钟。路径数超预算、分支选择不一致或循环体无法共用模板时继续采用各层循环上限。

对于同一次默认策略的 gfx936 store，所有包继续消耗各自的 VMEM 预约。有共同仿射基址相位且整次启动的该写回地址并集能放入已校准的 L2 窗口时，backing 端口按脏行并集计费，整次写回保留一个共同完成点。独立的 GPU4 对照在相同的 16 次窄写、相同的单次 lane 几何下改变跨指令的地址步长，packed 和 scattered 的中位数分别约为 96–97 µs 和 221–225 µs。该证据支持区分逐包请求与 backing 工作量，模型采用有界驻留场景。

默认全局读可以用同样的共同相位和容量证明为同一操作的填充行计费。各包仍保留原来的发射和响应成本。独立窄 LDS 读的返回值占一个完整 VGPR。对应的寄存器估算使用逐包指令类型，保留向量读和硬件打包读的原有表示。

对默认 `global_store_short` 的单 wave 对照，16 次请求从每包 2 行变为 64 行时，发射段中位数从 1,308 变为 1,320 ticks，发射后的 drain 从 416 变为 1,420 ticks。匹配相同指令和几何时，发射因子使用独立实测的 1,320 / 1,308，VMEM 发射、backing 和响应继续分别计价。 [原语证据](../data/prepared/reference/ttgir/calibration/vmem_enqueue_topology_gpu4.json)

对默认 `global_load_ushort`，16 条单 wave 冷请求在每包 2 行、8 行 8 个半波事务、8 行 16 个半波事务三个场景的发射段中位数为 804、812、824 ticks。对应 drain 为 600、752、968 ticks。相同几何取实测发射比，背后服务和返回仍走各自的时钟。 [窄读证据](../data/prepared/reference/ttgir/calibration/vmem_load_enqueue_topology.json)

Wave64 和每 CU 四个 SIMD 采用 gfx936 公开资源配置。模型把逻辑 wave 的发射和 CU 的共享标量工作分开，混合及访存请求在已有发射量子上计可证明的共同入队，纯向量持续发射继续沿用已有 SIMD 价格。标量组的消费时钟包含最后一个参与 wave 的返回。公开 GCN 资料用于核对发射与返回的关系，数值来自仓库已有的同设备独立原语校准。[FlagGems 海光后端指南](https://flagos-ai.github.io/FlagGems/zh-cn/optimization/hygon/) · [AMD GCN CU 资源说明](https://rocm.docs.amd.com/projects/HIP/en/docs-7.1.1/understand/hardware_implementation.html) · [Vega ISA 等待语义](https://docs.amd.com/api/khub/documents/7wRUzLpZ~JcaXrupC32ZVA/content#page=31)

共享布局交换的一个发布周期内，若所有 wave 有相同的一组 LDS 请求，单 wave 可以在该组的自身响应结束后交付寄存器。显式 LDS 读根据分配 tile、地址映射和逐相位 bank 形状证明同一性质。每个 wave 的数值转换和矩阵指令可以使用自己的寄存器就绪点。整次读取仍登记在同一 shared allocation 上，别名写和 LGKM 清空需要等所有 wave，部分计数等待沿用整组模型。复用 scratch 的屏障继续约束其生命周期。对全 CTA、逐相位无冲突的 `ds_read_b128` 短读组，采用已核对的 1 到 4 次请求窗口，要求相同 wave 数的 uniform 与 lane-dense 对照终点一致。匹配的包数和波数之间可插值。海光 GPU3 的 4-wave 读组中，1 和 4 次请求的实测终点为 80 和 176 ticks，因此四包的 bank 工作为 128 ticks、其后返回为 48 ticks，单波的原始响应下界为 108 ticks。 [LDS 原语样本](../data/prepared/reference/ttgir/calibration/lds_uniform_b128_gpu3/samples.csv)

对逐相位冲突度一致、覆盖全 CTA 的 `ds_read_b128`，有冲突的短组采用同冲突度的 1、2、4 包独立原语终点。包数和波数只在已测点之间插值，保留 LGKM 发射量。先由组内增量区分排队工作与最后返回，再把单 wave 和整组的完成点交给时钟回放。 [独立原语证据](../data/prepared/reference/primitive/calibration/lds_native_complete_evidence-885788.json)

发射场景区分 CU 仲裁的一轮与同一 wave 所在 SIMD 的再次轮转。后者保留跨指令类别的发射间隔，同时允许其他 wave 使用就绪端口。无显式流水化的定次张量递推在逻辑 wave 已发射的边界上跨步；回包、计数器和跨步 SSA 数据仍由自己的完成边约束。整次启动只有一个地址与控制类别、每个活跃 CU 一个 CTA 且长递推超出展开预算时，紧凑循环按活跃 CU 的持续 HBM 份额执行同一个 max-plus 状态转移。端口排队传给下一步的实际数据消费者，整网格未折算的流量下界同时保留。公开 GCN 资料支持轮转与依赖机制，同设备校准和资源枚举提供数值，份额是可复现的调度场景。[AMD 的发射仲裁说明](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/docs-6.2.2/conceptual/pipeline-descriptions.html) · [智源设备资源记录](../../../../flagos/HARDWARE.md)

默认 raw-buffer 访问按每条实际 wave 请求收取发射工作，并单独计行传输。已有匹配的方向、宽度和相位几何时，使用独立批次的 drain 增量。store 的隔离确认和 backing 服务各有完成时钟，别名发布等两者。cold load 的完成同时受隔离 RAW 和实际传输后返回约束。后段返回价只用命中同一 opcode、寻址及策略的独立校准；暖路还需要完成的填充和容量证明。规则大网格的成组回放缺少共享复用或可重定时返回时，用每 CU 的持续带宽份额执行本地 CTA 日历，整网格的物理字节仍照全量计算。缓存身份或有条件的流式校准可以保留联合设备回放。

连续且大小相同的两个 VMEM 寄存器区段可分别报告就绪。布局一致且每个寄存器执行同一条指令的宽化、浮点比较和乘法可以消费区段时钟。每个 wave 和完整 SSA 结果仍等待它们各自使用的所有区段。区段受原波发射、端口工作量和展开预算约束。单 CTA 场景中，若同包各 wave 的窄读具有相同缓存行身份并符合本地容量约束，跟随请求可采用相同 opcode 的独立 L1 返回校准，同时等待首填完成。动态谓词源于数据载入的标量 raw-buffer 包需要在 OOB 选择前形成各自的地址，保留其 i32 加法的完整寄存器分量数。 [LLVM VMEM 回包顺序](https://llvm.org/docs/doxygen/SIInsertWaitcnts_8cpp_source.html) · [HCU buffer 地址选择](../../third_party/hcu/lib/TritonHCUGPUToLLVM/BufferOpsEmitter.cpp)

在同一基本块中，完整物化的 BF16 到 FP32 宽化可供后续等值操作复用。带单例维度的视图需保持整个寄存器元组顺序。全 wave 单 FP32 加法规约的四次 DPP 行移位和 BCAST31 采用与加法合并的代价。BCAST15 的行掩码保留单独的路由和加法。 [HCU 规约下降](../../third_party/hcu/lib/TritonHCUGPUToLLVM/TargetInfo.cpp) · [LLVM DPP 合并](https://llvm.org/docs/doxygen/GCNDPPCombine_8cpp_source.html)

低精度转换采用 HCU 的逐元素软件路径。E4M3FN 舍入按固定版 LLVM 可发射的位提取与三操作数加法计费，并保留 NaN 与次正规数选择。单用途 FP32 min/max 的线程内折叠按合法三输入合并计费。wave-uniform 变长整数除法采用标量符号和校正加向量倒数的名义路径。64 位输入计入多字准备与位宽检查，宽值后备分支的实际代价仍受 lowering 证据限制。[HCU 元素下降](../../third_party/hcu/lib/TritonHCUGPUToLLVM/ElementwiseOpToLLVM.cpp) · [LLVM AMDGPU 选择规则](https://github.com/llvm/llvm-project/blob/f6ded0be897e2878612dd903f7e8bb85448269e5/llvm/lib/Target/AMDGPU/SIISelLowering.cpp#L14928) · [LLVM 变长整数除法](https://github.com/llvm/llvm-project/blob/f6ded0be897e2878612dd903f7e8bb85448269e5/llvm/lib/Target/AMDGPU/AMDGPUCodeGenPrepare.cpp#L1122)

## 当前限制

有界但不能展开的控制保留可达路径包络。容量场景不提供实际命中计数。LDS 生存期给出分配干涉关系，不保证精确 allocator 偏移。混合 wait/Barrier、SMEM 并发服务和外部 lowering 仍有证据缺口。均衡槽位和成组 CU 是调度场景；其计价需要独立验证，不能拼接不同版本的选优成绩。
