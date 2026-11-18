# 临时迭代分析记录（非最终报告）

> 2026-11-18 停止状态：用户要求停止并汇报、更新文档；没有本轮后台评分/检查进程。以下保留修改前假设与迭代过程，早先“已启动/队列/尚无结果”仅指当时状态，不能作为当前任务。最新结果见 [进展报告](../docs/reconstruction-progress-20261118.md)，恢复入口见 [HANDOFF](../HANDOFF/README.md)。

停止前最新核验：r24 conv2d 仍 Regret 93.88%；r25 combine 为 1.562% 近优，但全部 188 个 TTGIR 候选出现 Expr/int 加法异常，ISA 继续选优；r25 dequantize 为 263.37% 严重误选。r26 的嵌套自然循环机制使检查达到 930 项通过，但尚未启动其算子池。全部 55 的 50 项近优目标未完成，没有同一最新版本的全域准确率。recurrent/group_mm 的源码 initializer 分别是 `[0,64]` 和步长 8192 的 16 项前缀数组，后续控制绑定未完成，不能归为已经证明的真正数据未知。

## 当前目标与工作方式

用户在 2026-11-18 明确：验收分母为全部 55 项，至少 50 项选中距冻结实测最优不超过 3% 的方案。未返回不算成功，不能靠只统计可评分子集或默认 B0 冒充模型成功。保留 B0 对照，但不对它加分数优惠。

后续顺序：先记录原因及可证伪假设，集中修改共性机制，再测试受影响的完整候选池；长测试每 15 分钟检查一次。少量候选的机制诊断只用于核对物理事实，不能充当该算子选优成功。达到局部目标后仍需在完整 55 池上验收。

继续约束：不读取目标时间参与预测、不按算子特判、不用赢家拟合阈值/权重、不改候选或数学精度、不做新 GPU/原语测量。源码本地编辑，项目执行在智源私有容器；Git 只读，无子 Agent。

## 已有事实，不等于最终因果解释

- r7：返回 33/55，近 3% 为 16/55；B0 为 24/55。17 个返回误选中，13 个池的实测最佳在 TTGIR 被淘汰。
- 已用独立反例确认并在 v2 修复：循环公共 affine 平移丢失、整 storage 虚假串行、跨块 wait 丢状态、wave/CU 资源归一化错误、不可达分支误停、固定轮转与 ready-time 调度不等价。
- r10 的 18 条重点候选诊断没有执行失败；fused_inv_rope/hc_head 的目标方向已改善，RWKV 的 B0 可评分且优于原误选项。conv2d、flash MLA 的目标方向仍错误。不能由三个候选推断整个池的准确率。
- r10 全量评分已启动；它是旧工作方式下的冻结对照，不会中途改源码。r11 的自动全量队列已按新指令取消。
- r11 额外保留了 buffer 掩码 select 的合法地址分支；7 项独立地址机制检查通过，尚无完整算子池质量结论。

## 原因组 A：LLVM 掩码下降破坏地址信息

现象：conv2d 的源层分数约 8.75 万，而 ISA 约 97–111 万。ISA 的主要服务量是 MEMORY_HBM；不同版本的延迟差不能用“ISA 指令条数多”解释。

证据：冻结 LLVM 使用 `select(mask, regular_byte_offset, OOB_sentinel)` 后调用 raw buffer。旧 LaneAnalyzer 在 mask 未知时把每个 lane 的整个地址换成独立未知量。实际未知的是哪些 lane 请求，不是合法分支的全部地址关系。

编译器依据：`compiler/FlagTree/third_party/hcu/lib/TritonHCUGPUToLLVM/BufferOpsEmitter.{h,cpp}`。当前源码使用 -8，冻结工件使用 -2147483648，二者必须由 descriptor 的范围证明 OOB，不能按字面哨兵特判。未知 scalar offset、未知 descriptor range、两个合法地址分支都不能套用该证明。

改动：r11 已在 buffer consumer 恢复有证明的可行 affine 地址集合；未知 mask 仍未知，条件 load 的返回值仍包含条件性。通用 select 相同两臂保留原值。下一次完整池验证关注 conv2d，同时覆盖有相同下降模式的其它误选项；不只测这三个已知候选。

## 原因组 B：把数据依赖控制一概等同于“布局无法比较”

旧审计只证明 18 项存在可达/可能可达的 load→control，**没有证明这些项都无法建立有效的布局成本比较**。用户已要求重新分析全部 55 项，不能继续把旧停止合同当作完成目标的上限。

需要分别回答：

1. 调用图、形状、已绑定标量、源程序约束是否已经确定该分支/循环？
2. 外部输入是否有可验证的数值范围或初始化表达式？只能用独立、输入侧、可复核的合同；不得根据测得的赢家猜内容。
3. 各布局是否共享相同的动态控制量？动态乘数、空工作分支不一定妨碍比较；但不能直接假定不同分支的赢家相同。
4. 若仅能建立区间或条件成本，能否证明排序不变？不能把所有分支最坏值或中点伪装成精确运行时间。

初步分组（待逐项读完整数据流，不是算子专用评分规则）：

- slot 有效性/写 cache：concat_and_cache_mla、reshape_and_cache、reshape_and_cache_flash、indexer_k_quant_and_cache、两个 fused_deepseek_v4 插入算子。常见结构是 slot < 0 的空路径与正常写路径。优先检查有效 slot 的来源范围和共享控制。
- 序列长度/前缀边界：combine_topk_swa_indices、dequantize_and_gather_k_cache、fp8_fp4_paged_mqa_logits、lightning_indexer、fused_recurrent_gated_delta_rule_fwd、top_k_per_row_decode/prefill。必须区分真正未知次数和输入元数据已绑定的次数。
- 跨 kernel 派生控制：moe_align_block_size、fused_marlin_moe_w8a16_int8、group_mm、fused_experts_impl。前序计数/前缀和/分组可能提供守恒关系；不能把前序产生的每个 load 都视为任意外部 payload。
- 数据内容驱动算法：topk_selector 的 histogram/阈值迭代。需要单独证明，不能用上一类简化强行覆盖。

## 原因组 C：物理工作与价格/排序仍不充分

- flash MLA 的私有 spill 原先按任意 gather 处理；r10 已采用 private DWORD interleaving，但仍误排。需对真实 spill/reload 数、动态循环、驻留和流水依赖逐项分解，而不是继续调整 spill 惩罚。
- native SSA 的循环 phi/条件 select 还有相关性损失的可能。先复现具体地址/执行量差异，再做足够小的统一事实修复。
- 16-wave barrier 确有独立表缺价。不能把 8-wave 价格直接冒充 16-wave；重新核查能否从已有同步工作机制及独立测量组合，不能补目标算子测量或拟合赢家。
- 原前沿只保留 TTGIR 精确最小点分不合理。v2 已按物理实现分组保留代表与 B0；仍需检查完整候选池的前沿覆盖和 ISA 排名，不靠增大按赢家调出来的 top-k。

## 下一批修改前必须形成的证据

- 逐项静态控制审查：控制源、输入侧合同、前序 kernel 关系、能证明的范围/共享工作量，以及仍缺失的信息。
- 新的反例必须比较独立语义参考，不能只改测试预期。
- 一批相关修改完成并通过远端机制/接口回归后，仅运行相关完整候选池；保留代码身份、每层候选处置、所有无返回/失败和冻结时间的独立评估。
- 结果写回本临时记录后再确定下一组修改；最终报告和 HANDOFF 在完整交付时统一更新。

## 本批实施假设：有限条件控制

重新阅读输入构造发现：reshape_and_cache 与 concat_and_cache_mla 的常规输入从 `random.sample(range(blocks * block), tokens)` 构造 slot；负 slot 是另建的正确性检查输入。旧“有外部 load 依赖，所以无法判断”的论证过强。但这些生成器范围目前不在预测请求中，不能偷偷当作已绑定常量。

本批先实现更一般、无需知道 slot 值的机制：有穷无环分支用同一 Flow 调度器组合可行路径，保留依赖和每种资源的路径上界；不把互斥分支直接相加、不假定命中概率、不把 load 的值改成常量。未知动态循环仍须另行证明有限次数。输出明确标记为条件执行上界而非已知路径。该机制先覆盖空工作/有效工作一类，并验证分支中存在依赖、嵌套结构和不同资源时不会漏价。

这一改动是用户明确全 55 目标后对旧 blanket-stop 合同的有意修订；不能声称仅靠删除拒绝逻辑就提高了准确率。需要完整候选池的实际选优结果验证。

补充安全审查：LLVM AMDGPUUsage 的 Buffer OOB handling 明确区分全部越界、部分越界与跨边界向量访问。buffer 掩码恢复只能在整个哨兵跨度越界且没有 32-bit offset 回绕疑义时成立；不能用 `offset + width > bound` 证明整次访问无效。该边界修正保持保守，不用实际赢家决定是否保留请求。

队列状态：旧 r10 orchestrator 已停止继续追加任务；停止时 conv2d 已结束、flash_mla_sparse_fwd 已开始，因此保留该当前池自行完成。r10 将是未完成全 55 的中间证据，不能做完整验收。r11 未启动全量。r12 是本批有限控制改动的远端回归快照。

r12 机制/接口回归：原有模型及编译器套件通过；新 reconstruction 47 项中有 2 项出错，均定位为 CFG 空参数列表被 `split_top('')` 当成单个空项。已修正解析边界，并保留独立依赖时钟测试预期不变。没有在检查失败的快照上启动算子池评分。

r13 的空参数解析问题已消除，其余原有套件仍通过。剩余 1 项新测试的手算预期把无条件分支错误地当成了 ALU drain：该分支不消费 ALU 结果，只需等待先前指令发射，不必等待结果完成。已把这个事实单独变成新反例，并修复 source DAG 的 issued-work frontier：普通可重排节点也记录最晚发射时间，控制转移不得跨过尚未发射的工作。真正经 CFG 参数传递的值仍须等结果就绪，原 136-tick 依赖测试保持不变。

## 下一组原因假设：缓存工作集与重复事务

r10 中 conv2d 所选候选在 TTGIR 被计入 44,943,360 bytes HBM、0 bytes L2；其调用图四个输入/输出 tensor 的逻辑大小合计约 132.8 KiB（还须使用真实 stride/alias 范围核算，不能把逻辑 numel 当 storage 大小）。这个悬殊比例提示：除了未知 mask 膨胀事务，还需要检查相邻地址落在同一缓存行、循环内复用、跨 CTA 复用和 cold miss 的处理。它还不是已证明的真实命中率。

当前 CacheReuse 只识别已经完成的完全相同地址集合；不同地址落在相同 line/sector 不会被识别，且 reuse distance 按全 grid 流量放大。不能反过来简单地“数组小就全部 L2”。下一组机制应保留必需首次取数、同时驻留与其它缓冲区干扰，借助 LinearLayout/affine 地址集合证明局部行复用；无法证明的空间/时间关系必须明确标注。

先实现小而有证明的子集：将已完成请求的 affine 字节范围按已知 base alignment 与共同系数 gcd 扩张到必然在同一 cache line 内的子块；只有新请求所有字节均被覆盖、mask/执行 frame 可比且容量证明未失效时才使用 L2。这里不把 16-byte alignment 冒充 64-byte line alignment，不对部分覆盖设置命中概率。写入还需使可能同 cache line 的旧证明失效。ISA 的多 CTA 平均几何不能直接用 union 当作逐 CTA 复用证明，本批不走该捷径。

ISA 采用另一条精确且很小的证明：地址寄存器版本、EXEC 版本与地址模式/修饰符完全相同，只改变立即数字节 offset/访问宽度时，每个 CTA 内的地址关系都相同。已完成的 16-byte load 可覆盖随后同地址表达式的 4-byte 子区间，不需要假定地址对齐或采样 PID。SL C/DL C 特殊缓存修饰形式不套用该复用证明。写/atomic 继续清除 native 证明；不同 CFG 分支独立建立缓存证据，不能让一个互斥分支预热另一个分支。

已完成的 r10 前缀还显示：apply_rotary_pos_emb 从原 8.01% Regret 降到 2.79%；conv2d 仍为 88.93%；cp_gather_indexer_k_quant_cache 为 24.75%；flash MLA 为 40.82%。这些只是该冻结中间快照已完成池的诊断，不是全 55 统计。记录地址/控制机制的新批结果后再决定缓存组的实现细节，不根据这些数字调权重。

## 下一组原因假设：源代码常量缓冲区没有进入控制绑定

已找到独立于计时的输入侧证据：`hard81-new/validation/tools/phase2_workloads.py:make_dequant` 用 `torch.full` 构造 seq 与 gather 长度；`run_combine_topk_swa_indices.py:inputs` 从 case 中的长度列表计算前缀边界并构造整数 tensor。现有 source_slice 只保存 metadata，正当地没有观测 tensor payload，但同时丢弃了这些可由源码确定的初始化表达式。

可行修正应是通用的 source-constant-buffer 合同，而不是按算子名字填次数：只接受源码证明的 fill、常量列表或 affine 初始化，并核对 dtype/shape/ABI；存在别名写入、未知修改或不完整来源时放弃该事实。TTGIR 与 LLVM 地址分析使用同一只读事实，缓存身份必须包含事实内容。常量 load 仍是实际访存，不能把该指令成本删掉。

循环基数还必须证明整个 launch 域相同，不能拿 pid=0 的次数代替其它 CTA。例：`for i=worker to 1024 step 128` 且 worker∈[0,127]，所有 worker 都是 8 次，可由上下界直接证明；其它情况下继续分域或保持缺口。

当前仅完成原因与方案审查，尚未把任何输入侧常量加入冻结请求。下一步先补最小事实接口和机制测试，再审计元数据导出链路；禁止通过读取冻结输入 tensor 或执行 RNG 重构其内容来补事实。

当前已完成最小事实接口、显式 input_facts 工件边界、ABI/只读存储检查、TTGIR/LLVM 值传播、整 launch 域统一循环次数证明与缓存身份隔离。用原冻结 worker 的 hard_calls 及原输入构造依赖切片，在 meta tensor 上复现构造；不执行 JIT body，不 materialize RNG 值，未知写入会清除事实。source initializer 的 load 仍然参与成本。

r24 机制回归全部通过，第一次 meta 导出从 7 项中取得 4 项的控制初始化事实：combine_topk_swa_indices、dequantize_and_gather_k_cache、fused_recurrent_gated_delta_rule_fwd、group_mm；各 1 个只读控制 buffer。其余 3 项尚未取得事实，不编造值。输出位于远端 `cost-initializer-prep-r1/facts-r24`，尚未作为准确率提升统计。新输入不修改候选或原始计时，将额外记录 input_facts SHA 及完整证明工件收据；不能与旧请求输入口径混淆。

## 已定位的更直接覆盖缺口：native 循环证明不认识等价编码

先处理已获得具体工件反例的通用缺口，再决定是否扩展输入事实协议：

- megamoe 的冻结 TTGIR 循环明确为 0..7168、step 32；native latch 使用 `s_cmpk_lt_u32 s16, 0x1be0`。现有 `_native_count` 只接受 `s_cmp_*`，因此连可由立即数证明的循环也拒绝。
- mhc_pre 的 native increment 是 `s_addk_i32 s28, 0x400`。它读取并写回同一 SGPR，而当前证明只认三操作数 add/sub；还须检查真实调度的隐式读取依赖。
- 同一个源行有多处相同次数的循环时，旧 debug 映射因 matches 数量大于 1 就拒绝。应区分“多个不同次数”与“多个相同事实”；但仍须验证单入口、单 latch、无提前退出，不因源码次数相同就忽略实际 CFG。

拟修正只规范化可证明等价的立即数编码，并对相同计数取一致事实，不改真实指令的定价或顺序。对符号立即数、未经确认的编码/回绕、不同次数映射继续拒绝。完成后单独测试 megamoe/mhc_pre/topk 等共性池。

已核对 LLVM 主仓库 `llvm/lib/Target/AMDGPU/SOPInstructions.td`：MOVK/ADDK 使用 s16imm，CMPK 的 signed/unsigned 形式分别用 s16imm/u16imm；ADDK 绑定 `$sdst = $src0` 且定义 SCC。核对文件 SHA256 为 `4e0e3df6e6ca732ab47265aff0da4bde113b0bdd14435066be229f1fe7728c2d`。实现按实际 16-bit 字段解码，不把 unsigned CMPK 的高位立即数误当负数。

同时将原最多模拟 4096 次的 scalar exit proof 改为整数闭式求首个退出点，并检查整个单调区间无回绕。旧显式展开器仍保持自己的展开预算，新代数路径不再因循环次数大而无根据拒绝。新增检查对照逐条迭代的独立参考，同时覆盖同源行不同计数不能合并、早退形状约束、隐式读取依赖和十亿次循环证明。

megamoe 的剩余 overlapping-scope 缺口定位到 call1，而非已分析的 call0：TTGIR 明确嵌套 `0..8 step 1` 与 `0..2048 step 32`，native 注释也保留 Depth=1/2。拒绝所有相交作用域把正常 laminar 嵌套也挡住了。下一批仅支持严格包含/不相交、单 header/latch、次数已证明的自然循环树；不可约交叠和多 latch 仍保持缺口。使用已有 Loop/Flow 的递归组合，不引入另一套展开/评分框架。

## 当前验证队列

- r14：有限控制/地址/issue frontier 批次，全部模型与编译器回归通过；只复测 concat_and_cache_mla、conv2d、indexer_k_quant_and_cache、reshape_and_cache 的完整池。
- r15：native loop 批次，先完整机制/接口回归；只有通过且 r14 结束后，才串行复测 megamoe、mhc_pre、topk 的完整池。两个候选池评分批次不会并行。
- 检查间隔为 15 分钟左右；发现错误后先定位修复，不继续用失败快照进行准确率测试。尚无这两个新批次的准确率结论。

r14 四池已完成并独立核验：890 个候选、889 个有可靠冻结时间、无任务执行错误；4/4 返回，近 3% 为 3/4。concat_and_cache_mla、indexer_k_quant_and_cache、reshape_and_cache 三个此前停止的算子均近优；conv2d 仍失败。核验了 890 条原始记录、35,560 个计时样本、5 个 transfer manifest。880 项机制/接口检查通过。结果在 `validation/cost-reconstruction-r14/evaluation-verified/`，显式标为 focused complete pools，`near3_all55=null`，不冒充全域验收。

r15 三池也已完成并核验：826 个候选、825 个有效时间、无任务执行错误；topk 从无返回恢复为实测严格最优，mhc_pre 恢复返回但 Regret 仍 17.60%，megamoe 仍无返回。其 native loop 不再是首个障碍，暴露出真实 global byte completion 条件缺口。887 项回归通过。结果位于 `validation/cost-reconstruction-r15/evaluation-verified/`；仍只是三池诊断。

r20 三池失败，不能归为准确率改善：641 候选、640 个有效时间，conv2d Regret 93.88%，cp_gather_indexer_k_quant_cache 24.75%，megamoe 无返回。后者的 global byte 缺价已消除，剩余是重叠/nested native loop scopes（97 个 ISA 条目）与 16-wave barrier。904 项检查通过并没有替代质量验收。

conv2d 的 freeze 修复确实缩小了事实差距，但暴露出下一层偏差：新选中 8-wave 方案 native MEMORY_HBM≈5277，接近源层；实测最佳的保留循环方案 native≈13308，仍显著高于源层≈4977。原最佳和 B0 的 ISA 仍有源循环 9 次，完全展开方案则没有该未知 phi。原 LLVM lane 分析用单个未知 loop frame 的最大掩码/事务数重复 9 次，源层却已经具备完整有限迭代分类。这不是给 unroll 加经验惩罚能解决的问题。

下一批计划：在实际 opcode width/kind/return semantics、源 debug location 及 source/native loop count 全部匹配时，使用 finalized TTGIR LinearLayout 加有限 iteration-class 的加权访存事实指导 native global accesses。生成的 LDS 和 native EXEC 控制继续保留对应 LLVM/native 分析，不要求它们必须是 TTGIR 显式 load/store。要求保留所有分类，不能拿首次/中点迭代代替循环，也不能把 TTGIR 成本分数混入 ISA。若绑定不完整、循环被部分展开/重构或出现未知控制，回退到原几何分析。

r22 已实现上述有界指导和剩余 LLVM slice，并通过全部回归（reconstruction 83 项）。只启动 conv2d 完整候选池复查。新增性质检查确认迭代掩码的真实 cardinality、部分 unroll/hoist 必须拒绝指导，以及生成的 LDS 不应阻止独立可匹配 global ownership。聚合事务数不被误标为覆盖全部绝对地址，因此相应 alias proof 保持保守。

r22 conv2d 仍选中同一误选项。返回点诊断证明：第一个 launch class 能接受 source guidance，但完整证明在一个合法的零请求 class 失败，原因是 HardwareInference._memory 遇到 issued=0 就丢掉 geometry；native 指令仍存在，匹配器因缺少该位置/宽度的记录而回退 LLVM。将保留 active=0/lines=0 的结构记录，仍不添加其访存费用；补全全关闭运行时掩码的对应关系检查。诊断在 `cost-v2-diagnostics-20261118/conv-best-guidance-{first,complete}-r22.json`，单类诊断明确不是预测。

r21 双 offset/依赖批次的 2 池已核验，仍为 0/2 近优；flash MLA Regret 40.82%、mhc_pre 17.60%，不可宣称质量提升。mhc_pre 较优方案的原生地址分析现在确实证明全部 8 条 dual LDS 地址，phase-envelope factor 都为 2，LGKM 服务从约 1651 降到 74，但名次未翻转。进一步 attribution 诊断显示所有 40 条 global 指令使用 source-compatible bounds，其中部分 4-byte 同源行混合了多个 base；该情况与“完全没有地址事实”不同，后续只在实际事实足以细分时改进，不给目标方案加偏好。

## conv2d 的新因果定位：LLVM freeze 丢弃已知尺寸

r14 完整 conv2d 池已经冻结：原误选、B0、实测最佳均进入 ISA，因此这个残余误选不是前沿未覆盖。三者 TTGIR 的 MEMORY_HBM 服务量均约 4977；ISA 分别约 33083 / 38881 / 36781，仍有约 6–8 倍的层间差距。不能在这个事实差距尚未解释时直接调缓存参数。

实际 LLVM 中 `%9`（已绑定 out_width）先经过 `freeze i32 %9`，随后作为 `sdiv` 的除数；另一尺寸以及中间索引也有 freeze。LaneAnalyzer 将 freeze 统一走 opaque fallback，即便输入是已知整数也会新造未知 symbol。这使本来完全可计算的 lane/PID div-rem 地址链变成不相关地址。

LLVM LangRef 的 freeze 语义：普通已定义值保持不变；undef/poison 才得到任意固定值。拟修复仅对数据及控制解释均已知的整数保留原值，其余情况保留既有未知路径，不把 undef/poison 变成常量。该改动不依赖算子、名称、实测时间或价格。必须用“插入/删除已定义 freeze 不改变访存几何”的独立性质检查，再复测该类完整池。

r17 的上述检查全部通过。进一步增加 data/control 独立性与切片等价检查后，r18/r19 暴露了原有 slice 闭包缺陷：live LDS load 的 may-reaching store 如果只写 literal，没有 SSA payload，`shared_required` 被误判为 false，常量写入被省略。已修复为任何实际进入 data slice 的 LDS load 都保留 shared-memory 值传播；控制分支仍维持独立的 payload 不确定性。测试预期未削弱，失败快照未进入新算子池评分。

## 窄访存价格条件的独立审查

独立表确实没有 global、1-byte 的 load completion，但有同 path 的 2-byte dependent-delta-chain；1-byte issue 和拓扑另有实测。LLVM `FLATInstructions.td` 将 global byte/short load 归入相同 `FLAT_Global_Load_Pseudo`/32-bit destination/WriteVMEM 类。可以建立显式的 scalar-subword completion 家族组合：同 path、policy、address_mode、cache state、同测量方法；缺 exact width 才使用该家族中已测成员的最大 completion。它不是精确 opcode 测量，必须在 Price 来源说明中保留这一点，不能跨 buffer/global 或混用 direct-pointer-chase。

另外，窄访存的 L2 表使用 glc，而实际 default 指令不能伪装为同条件测量。若已证明 L2 复用但缺相同 policy 的 L2 completion，可保留同 path/policy 的 HBM completion 上界，同时字节服务仍按已经证明的 L2 流量计入；这样不因获得更多地址事实而反变成不可评分，也不把 glc 当作 default。

这组组合规则只依赖硬件指令类别和独立测量，未使用目标算子时间。16-wave barrier 不在该组合规则覆盖范围，仍保留真实缺口。

## mhc_pre 的下一组物理事实缺口

r15 中实测最优已经进入 ISA；其 native LGKM 服务约 1651，而 TTGIR 约 54。实际较优方案有 4 条 `ds_write2st64_b32` 和 4 条 `ds_read2st64_b32`。native_lds 明确跳过所有 read2/write2，独立 phase 表也没有 dual opcode，因而走 factor=64 的 unavailable-bank 默认值。这里没有证据表明真正存在 64-way conflict；现有独立 extended LDS 表实际上含这些 opcode 的 1/2/4/8 冲突性能。

下一批：保留两个真实地址段，不改成连续 b64。offset0/offset1 单位为单个元素字节数；st64 再乘 64，这一规则已核对 LLVM `SIInstrInfo.cpp`（SHA `10d5a7eee49fdf1a2edf97404b746c92af71e50993177f62c16dc5060c6a07c9`）。按单段已测 phase 的保守 degree 组合，仍使用实际 dual opcode 的独立价格和一次指令计数；来源必须说明 dual phase 是分段机制组合，而非新增直接 phase 测量。

同批检查发现 native use/def 未保留 `v_mac_*` / `v_fmac_*` 的隐式旧 destination 读取；两个 mhc_pre 方案均有 178 条 v_fmac_f32，计数相同不代表依赖图相同。LLVM VOP2Instructions.td 的 VOP_MAC 明确把累加源绑定到 destination。修复须通过显式 FMA 与隐式 MAC 的等价依赖检查，不根据该算子时间改变 FMA 价格。
