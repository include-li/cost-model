# Tile 内归约与通道混合：修改前假设

范围：`mean_pooling`、`rms_norm`、`rms_norm_w8a16_fp8`、`fused_add_rms_norm`、`fused_inv_rope_fp8_quant`、`hc_head_fused_kernel`、`mhc_bwd`、`mhc_post`、`mhc_pre`。只对这九个冻结池做算子级评分。标签只在独立评估阶段使用。

## 第一批：把覆盖与 native 依赖分开

1. **粗粒度 TTGIR 签名不是支配证明。** 签名是 waves/驻留、访存宽度集合、bank factor 集合和通信原语名称集合，能合并调用顺序、地址和 register/lane ownership 不同的布局。归约/跨布局重排的真实代价在 LLVM/native 的 vectorization、临时活跃值和同步之后才能对比。若任何可评分方案有这类结构，则整个池不再按 TTGIR 签名裁剪。假设：原来漏出的近优方案将收到 ISA 请求；无法定价仍必须保留实情，不能用 TTGIR 补排。比较同一池的晋级及可评分覆盖，不能只看最终 regret。
2. **native 循环传递遗漏 loop live-out。** 目前只传递 body `used & defined`；循环内首次定义、循环外首次使用的物理寄存器无就绪时钟。反例：循环中发出异步/长延迟操作，仅在退出后读取其值，摘要必须等价于精确展开；去掉不 live-in/不 live-out 的临时量还能降低传递维度。先用 CFG liveness 推导，而不是用算子名。
3. **wait issue 和等待的完成是两回事。** 独立标量 issue 量子仍适用，`s_waitcnt` 等待事件来自 VMEM/LGKM 队列；不能把该 opcode 的 issue 放在额外 CU-wide 独立端口。将其计在既有 scalar issue 端口。直线 native CFG 可在已到达的实际 barrier 切段并保留 counter/SSA 状态；不因为切段把未等待的 VMEM 队列清空，也不把分支 CFG 强行线性化。
4. **访存几何应逐 wave 使用，而非把多个 wave 的几何求均值再查询表。** 有限/尾部 active lanes、每 wave 的 phase32 事务分别做定价，再聚合共享端口总工作及逐 wave 关键上界。原来的 scope cap 不能与已证明的访存 mask 再独立相乘；对未知情形保留显式上界。用不同 wave 的不同传输几何做反例，确认同构 wave 结果不变。

不填 16-wave barrier 缺价；不引入性能标签、算子特判或第二套完整调度实现。`mhc_pre` 的 r21 ISA 已覆盖近优，仍差 17.60%；若第一批不能纠正，优先对账 ISA 中相同 opcode 总数却不同的数据依赖与逐 wave/逐事务证据。

## 第二批：按真实端口拆开发射与完成

r27 九池 3192 个候选完整请求两层，9/9 返回、5/9 近优。四个失败均含有效 ISA 近优；`hc_head_fused_kernel` 的最优与所选 HBM 均约 49354 ticks/CTA，ISA 只差 0.061%，真实耗时差 56.75%；`mean_pooling` 也在相同 HBM 服务下仅差 0.15% 的模型分；`mhc_bwd` 的 LDS 版本被计入 13253 ticks/CTA 的 LGKM，占该候选很大一部分；`mhc_pre` 的 ISA 发射与总 HBM 工作相近，仍选无 LDS 的方案。需逐事实区分排队、吞吐和数据依赖，而非在结果上加权重。

- `Price.service_interval` 对原语表的 native LDS 是后端完成服务，不是 `Price.interval`。旧适配把二者给到同一 LGKM 资源，后者覆盖前者；例如 `ds_read2st64_b32` 冲突度 2 的独立记录 4 ticks 发射、12.79 ticks 完成服务。将后端发射分端口后，显式 wait/RAW 仍保留完成；与下一条无依赖的指令可以并发。对 HBM 同理，带宽排队延后完成，而非阻止发射。反例用独立 ALU 与两个未完成 load 检查；循环携带端口状态仍由同一 max-plus 模型处理。
- backing memory 带宽表只有 `global_*` dword 家族。buffer/global 同宽同方向有相同数据通道，descriptor/operand 差别已由各自 VMEM issue/latency 表入价。当前未命中的所有 buffer 宽度都套最低带宽；保留相同宽与方向的通道实测条件作组合（不是该 buffer opcode 的端到端实测），缺低位/策略证据时仍标成保守未匹配。预期能恢复 `hc_head` 中少量宽请求对多条窄请求的区别；不可据此保证 3%。
- cache reuse 只为直线段内同一 exact-attributed、完整字节地址区域、无未知可达掩码及非循环访存增加证据。不同未知文本位置不择一，写入继续作保守失效。增加紧凑 attribution 账目以定位后续真正缺失的空间/动态事实，不把静态 DS/VMEM 指令计数当成实际延迟。

## 第三批：恢复实际 dtype 和同步/访存可观测性

r28 四池中 `hc_head_fused_kernel` 进入 +0.17%，另三项仍为 `mean_pooling` +10.17%、`mhc_bwd` +10.61%、`mhc_pre` +17.60%。并非前沿问题。对 `mhc_bwd` 的最优/误选，两份 ISA 的 32 个 load 和 16 个 store 全被标 `unresolved_compiler_source_geometry`。其 LLIR 是 `llvm.amdgcn.raw.ptr.buffer.load.f32` / `store.f32`，而 `size_of()` 只认识标量 `float` 或 `i32`，误把 `f32` 当作 **1 字节**，导致所有 dword 指令匹配失败、现场退为 64 条线/wave。改成统一 mangled type 位宽解析，并将 LLVM 零行位置标作缺少位置，不把 0 行硬作源键。需验证 dword 地址匹配恢复，而后看真实 LDS/VMEM 权衡。

- `Access.geometry()` 已区分已发射 wave 和有实际内存事务的 wave（buffer 描述符 OOB 屏蔽仍耗费 issue，不能产生 HBM 字节）。用 issued wave 保留 VMEM 前端工作，以实际事务 wave 计算拓扑和后端服务。机制反例：同一 CTA 一 wave 有效、一 wave 全 OOB。
- r27/28 仅对线性 native CFG 暴露同步阶段。控制流若包含汇合，最优的 `mean_pooling`（4 个 barrier）仍被压成 1 phase；不可据编译 CFG 切块形式抹掉已经证明必经的同步点。让 top-level CFG 上支配所有出口的已发射 barrier 成为切点，保留两侧局部 Flow 和原 SSA/counter 状态。环内及非必经 barrier 仍保留原表示，避免假定分支控制或循环同步次数。
- r28 16 worker 是运行记录中的事实，历史 evaluator 将它硬编码成 8；从 prediction 回收 worker 数，并校验同批身份。该更正不改变排名。

## 第四批：保留 lowering 的位运算几何

r29 的 `mhc_bwd` 浮点 dword 宽度已匹配（从全数 unresolved 变为精确位置/兼容包络），但包络仍给出 64 条线/wave。核对 LLIR，构造地址常见 `(pid << 6) | lane`、`(tile << 4) | field`；符号加法已经支持，未证明的 OR/XOR 一律变成不同 lane 的 opaque symbol。如果常量位域全在 affine 项不变的低位，OR/XOR 只改常量余数，可保留共同平移项；否则仍不做替换。这是可用固定 PID/未知 PID 的相对地址独立反例。

独立只读证据对账见 `reduction-r29-fact-ledger.jsonl`：`mhc_bwd` 最优有 88 个 LDS 访存，只得到 44 个地址证明。实际未证明地址定义中出现 `v_bfrev_b32`、`v_xad_u32`；目前 integer slice 把它们变未知，若干 `ds_read2_b32` 被算为 8 个串行 bank cohort，单条 806.74 ticks。只补这两个实际编码的精确 32-bit transfer（LLVM AMDGPU VOP1 bitreverse、VOP3 xor-then-add lowering），保留 EXEC/CFG/未知输入合同。用独立指令语义、未知输入不转成具体地址、以及完整冻结池区分“地址证明改进”和“排名改进”。

`mean_pooling` 的必经 barrier 已显露为 5 phase，排序仍失败；`mhc_pre` 对比的 three plans 的 HBM 服务总量在模型内相同，`a11b6708`/`076f2867` 的逐 opcode VMEM 几何包络完全相同。尚不能用这些证据确认其余排序根因；不凭冻结实测差为 1-wave、LDS 或 shuffle 加经验权重。

## 第五批：校准带宽匹配条件与原生隐式依赖

r30 同一版本九池 4/9 近优。`mhc_bwd` 的最优 LDS 后端占用从 13253 降到 1095 ticks/CTA，ISA 分数从 40525 降到 27628，型号排序仍未超过 27035 的误选。不能把覆盖改善算作成功。`hc_head` 维持近优；`mhc_post` 和 `fused_inv_rope_fp8_quant` 相比 r27 出现回退。

- 读 r30 独立账目：`mhc_post` 的同宽 backing 推导把部分尾波（42.67 活跃 lane 的 launch 组平均）也当作全幅稳定带宽情形，宽度得到不该有的不同条件。`hc_head` 中两组均是满 wave、精确 dwordxN 通道包。组合 `buffer→global` 同宽服务只在已经证明全幅、对齐的事务包时适用；部分活跃/非满包仍回到无匹配路径的同方向保守通道。假设：保留 hc 的宽请求区分，同时不把对齐 bulk 微基准外推到尾块。
- 机器寄存器依赖应包含 `v_cndmask_b32` 隐式 VCC、`v_cmpx` EXEC、显式 VOP3 carry 的读写角色，不能把所有 `v_cmp` 都当作写 VCC；普通 SOP2 已定义的 SCC setter 必须覆盖该依赖。用独立构造区分 vcc/sgpr 两种 compare 输出及 3/4 operand cndmask，不加按算子的周期权重。目标是约束依赖图，不保证一定纠正已经观察到的回退。
