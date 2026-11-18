# 冻结 55 池：未达 3% 选优的算子分类与逐项证据

2026-11-19（北京时间）。只读复核已有工件；没有运行模型评分、编译或 GPU 测量。

## 范围与结论

**按每个算子最近一次可核对的完整池结果，34 项没有达到 3%：19 项误选，15 项未返回。** 这 34 项是待排查清单，不是 r26 的失败数。r26 只跑过机制/接口检查，尚无算子池结果；34 项中 **27 项最近的整池证据仍是 r7/v1**。唯一同版本全量验收仍是 r7 的 **16/55**，验收目标仍为 **至少 50/55**，未返回或显式回退不算成功。

- r7 有 39 项未达标；后续定向完整池中 5 项转为近优（`concat_and_cache_mla`、`indexer_k_quant_and_cache`、`reshape_and_cache`、`topk`、`combine_topk_swa_indices`）。另在已中止的 r10 队列中：`apply_rotary_pos_emb` **+8.01% → +2.79%**，不纳入主清单；`chunk_gdn2` **0% → +5.34%**，纳入主清单。两项均有逐算子结束记录和完整候选集合，不把 r10 当作全量评估。`combine_topk_swa_indices` 虽已 ISA 近优，188/188 项 TTGIR 报 `Expr + int`，仍应作为覆盖回归哨兵，不计入这 34 项。
- **19 项误选需要两种解法。** 12 项没有任何冻结近优候选进入有效 ISA 排名：10 项的严格最优被 TTGIR 前沿淘汰，2 项的严格最优因 16-wave barrier 缺价不可评分。另 7 项的有效 ISA 排名已经包含近优候选，却仍选错；其中 `cp_gather_indexer_k_quant_cache` 同时存在严格最优被裁剪的问题，但即便只在现有 ISA 可评分集合中也有 +0.07% 的候选，不能把 +24.75% 都归咎于前沿。
- **15 项未返回也不是一个问题。** 13 项的最近记录为控制分析停止（有些已有源码输入事实，且部分有限分支问题已在同族算子修过）；另 2 项是 `router_gemm` 的有效 ISA 集合为空、`megamoe` 的 native 循环证明/缺价。不能把 r7 的停止标签直接当成 r26 仍存在的缺陷。

| 类别 | 数量 | 误选 / 未返回 | 应先定位的机制 |
|---|---:|---:|---|
| A. 逐元素与门控 | 3 | 3 / 0 | 向量访存、有效 lane、点算子 lowering 与 CTA 开销 |
| B. Tile 内归约与通道混合 | 9 | 9 / 0 | ownership、shuffle/LDS 交换、访存宽度，及 TTGIR 前沿 |
| C. KV 写入与间接 Gather | 5 | 2 / 3 | slot 有效路径、页内/跨页地址、异宽载入与解包 |
| D. TopK 排序与选择 | 4 | 1 / 3 | 行范围与内容驱动分支分离，histogram/归约/原子同步 |
| E. 卷积、GEMM 与稀疏 GEMV | 3 | 2 / 1 | K tile 的访存/计算复用、native wait、实际驻留与价格覆盖 |
| F. 序列打分与递推流水 | 5 | 2 / 3 | 序列边界、跨迭代依赖、spill 和不同阶段的真实工作 |
| G. 分组/专家调度 | 5 | 0 / 5 | 计数/前缀和、跨调用读写、分组 tile 分配与嵌套控制 |

**读表规则。** 每个算子只设一个主类，按最值得独立验证的机制，不按名字或失败阶段归类。时间为冻结的 40 次 GPU-event 均值（µs），列为最优 / 模型所选 / B0；`—` 表示模型未返回。`近优 ISA/池` 表示有效 ISA 排名中、以及整个冻结候选池中，实测 ≤ 1.03× 最优的候选数；这是离线诊断，不是预测输入。`池有效/总数` 只计冻结计时有效性，不把缺 ISA 或原正确性失败当模型漏选。`w` 指 waves/CTA；DS、wait、barrier、MMAC 数若出现均是静态 ISA 计数，不是动态执行次数。已观察的事实与需要验证的解释分开；仅凭两份 ISA 不断言性能因果。

## A. 逐元素与门控（3）

先用访存向量宽度、实际活跃 lane 和 VGPR/驻留区分物理实现。`mul` 验证无必要通信的负例，`glu` 验证 source lowering 覆盖与 ISA 排序，单 CTA 的 SiLU backward 验证同步缺价；不要用同一个 occupancy 权重修三个。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`mul`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/mul.md) | r7 +5.58%；152/152 | 12.540 / 13.240 / 12.580 | 0/76 | BF16 1024×1024 单纯乘法。误选 w8 把片段经 LDS 重排，静态有 DS/barrier；最优 w4 无 LDS。同池 76 个近优都没进入有效 ISA 排名。先用实际访存向量化收益对照重排成本，再看前沿。 |
| [`glu`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/glu.md) | r7 +10.44%；196/196 | 12.836 / 14.176 / 13.464 | 21/21 | BF16 1024×1024 拆成 512 列后做 sigmoid 门控。TTGIR 196 项无有效分；最优的缺口含 `tt.extern_elementwise`。21 个近优全部已有 ISA 分，最优 w4、误选 w16，均无 LDS；应核对有效 waves、packing 与 exp 降阶，补 TTGIR 覆盖不会自动纠正此次 ISA 排名。 |
| [`silu_and_mul_with_clamp`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/silu_and_mul_with_clamp.md) | r7 +6.41%；196/196 | 10.912 / 11.612 / 11.612 | 0/25 | 冻结的是 `[2,19,7]` backward，仅 1 CTA，多梯度输出和 clamp 谓词。最优 w16、B0/所选 w4；最优因 16-wave barrier 缺价无有效分。先区分单 CTA 关键路径与吞吐，不能用多 CTA 带宽近似或拿 8-wave 当 16-wave。 |

## B. Tile 内归约与通道混合（9）

先用准确的 lane/register ownership 推导归约树、LDS 交换和 load/store 的真实向量宽度，再比较靠前 cohort 的 ISA 覆盖。`rms_norm` 与 `mean_pooling` 是干净的覆盖反例；`mhc_pre` 是排序反例。不要以 DS 次数或 VGPR 单独定价。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`fused_add_rms_norm`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_add_rms_norm.md) | r7 +15.34%；222/222 | 11.736 / 13.536 / 12.004 | 0/27 | 64×4096 BF16 残差加法、平方和及归一化，共同读写 in-place buffer。最优 w8/VGPR44，误选 w4/VGPR61；静态 buffer 指令 5 对 10。对比归约后输出复用、读写字节区间及不同 wave cohort 的前沿，不简单等同普通 RMS。 |
| [`rms_norm`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/rms_norm.md) | r7 +6.86%；284/284 | 11.248 / 12.020 / 11.328 | 0/173 | 64×4096 BF16 行归约；最优与误选同 w4/LDS16，最优的静态 DS 反而更多，B0 比误选接近最优。128 个近优 TTGIR 有分、0 个有效 ISA；需检查同 wave 内的布局转换和向量化是否被前沿折叠。 |
| [`rms_norm_w8a16_fp8`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/rms_norm_w8a16_fp8.md) | r7 +3.54%；290/290 | 13.796 / 14.284 / 14.156 | 0/33 | 128×4096，归约外还有分组 FP8 权重/scale 解包。最优与误选同 w4/LDS16/VGPR69，静态 buffer 访问 8 对 6；B0 用 8192B LDS 仍更快于误选。把 FP8/scale 几何和依赖链分开，而不是按 LDS 大小或指令数推赢家。 |
| [`mean_pooling`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/mean_pooling.md) | r7 +9.76%；216/216 | 73.504 / 80.675 / 78.847 | 0/4 | `[1,16384,16,128] → [1,256,16,128]` 的序列窗口均值。最优 w4/VGPR20/5 条静态 buffer 指令，误选 w1/VGPR61/17 条。四个近优全未进入 ISA；优先拆分序列轴和特征轴布局对读宽及归约的代价。 |
| [`fused_inv_rope_fp8_quant`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_inv_rope_fp8_quant.md) | r7 +16.04%；348/349 | 27.772 / 32.228 / 29.120 | 0/7 | 32 token × 128 head，带位置索引、反旋转、分组缩放归约与 FP8 store。最优 w1/VGPR53，误选 w4/VGPR17；r7 的 TTGIR 最优方案分数约为误选的 3.03×。旧 wave/CU 归一化确有反例；只能说应复测共性修正后的整池覆盖，不能用 r10 的少数候选诊断宣告修好。 |
| [`hc_head_fused_kernel`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/hc_head_fused_kernel.md) | r7 +41.98%；326/326 | 309.823 / 439.887 / 464.047 | 0/3 | `[4096,4,4096]` 四路残差，沿 hidden 维分段归约并加权合并。最优 w2/VGPR138，误选 w1/VGPR217；静态 buffer 45 对 200、wait 72 对 174。只有 3 个近优，均未进入有效 ISA 排名；应核对循环内的访存宽度与 live range，再看前沿。 |
| [`mhc_bwd`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/mhc_bwd.md) | r7 +11.34%；929/929 | 14.396 / 16.028 / 18.284 | 0/1 | 冻结项是批量 4×4 Sinkhorn backward。最优和误选均 w1；最优 8KiB LDS/5 个转换，误选 0 LDS/0 转换，最优仍快。孤立近优未晋级；可用作“不能单调惩罚 LDS/转换”的反例，逐段核对小矩阵轴的 shuffle、掩码和访存。 |
| [`mhc_post`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/mhc_post.md) | r7 +10.30%；231/231 | 88.600 / 97.724 / 88.600 | 0/19 | 沿 4 路残差作混合并写回 `[4096,4,1280]`。B0 就是最优；误选同 w4，却增加了 1KiB LDS 和一次布局转换。先比较相同 wave、不同 ownership 下的合并写和 LDS 交换；这是前沿漏掉实测最优的旧证据，不是改变 B0 合同的理由。 |
| [`mhc_pre`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/mhc_pre.md) | r21 +17.60%；345/345 | 101.484 / 119.348 / 179.752 | 4/8 | `[2048,4,2560]` 融合归约和 Sinkhorn。最优与误选均 w1、VGPR50/SGPR43；最优 2KiB LDS 及双 offset，误选无 LDS。r21 双 offset/相位证明已通过，且 4 个近优有 ISA 分，仍误选。先核对 global 宽度、`v_perm` 与 wait/重叠，不再把“缺 LDS bank 证明”当作主因。 |

## C. KV 写入与间接 Gather（5）

分成两步：证明受 slot 或长度影响的可行工作，再在相同工作域比较地址事务、向量宽度和 unpack。`reshape_and_cache`/`concat_and_cache_mla` 是同机制已恢复对照，不推定 flash 或融合写入已经恢复。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`cp_gather_indexer_k_quant_cache`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/cp_gather_indexer_k_quant_cache.md) | r20 +24.75%；218/218 | 11.912 / 14.860 / 13.288 | 13/54 | 8 路索引块拷贝，读 u8 K 数据与 fp32 scale，按 block table/前缀边界映射。所选 w1 9 个布局转换，最优 w2 3 个；13 个近优已有 ISA 分，严格最优未晋级。分别核对 w1/w2 的索引解析、数据/scale 事务及等待链。 |
| [`dequantize_and_gather_k_cache`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/dequantize_and_gather_k_cache.md) | r25 +263.37%；371/371 | 55.104 / 200.231 / 107.352 | 23/24 | 8×4096 序列、gather 1024；r25 绑定 gather_lens 后已证明每 worker 8 次，非无界循环。最优/误选均 w1/0 LDS，VGPR23/53，误选多 28 条静态 `v_perm`；TTGIR 对这一对顺序正确，ISA 把最优成本估为误选的 1.47×。查页表依赖、字节/scale 事务、转换和活跃掩码，不能再靠扩大前沿解决。 |
| [`fused_deepseek_v4_qnorm_rope_kv_rope_insert`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_deepseek_v4_qnorm_rope_kv_rope_insert.md) | r7 未返回；431/431 | 232.968 / — / 306.311 | 0/70 | 1024 token × 128 heads；Q 侧归一化/旋转和 KV 写回共用 persistent worklist。停在 slot 负值分支；外层 `while` 是按 program 数步进、与 slot 判定不同。需分别绑定 launch/总任务数和 KV 分支，不把全部 Q 工作乘上 KV 的有效率。 |
| [`fused_deepseek_v4_qnorm_rope_kv_rope_quant_insert`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_deepseek_v4_qnorm_rope_kv_rope_quant_insert.md) | r7 未返回；443/443 | 453.395 / — / 455.055 | 0/174 | 同样形状，但 KV 写出 FP8 数据、scale 及 BF16 RoPE 尾部（页内不同地址区间），且 Q/KV 分工不同；旧停止点同为 slot 分支。先用源/调用合同分离 Q、有效 KV、空写路径，再比较各写入区间几何；B0 近优不能代替模型返回。 |
| [`reshape_and_cache_flash`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/reshape_and_cache_flash.md) | r7 未返回；311/311 | 10.864 / — / 10.900 | 0/190 | 42 个 token 写分页 BF16 K/V，grid=42；是 `slot_mapping` 负值早退，不是任意长度循环。B0 已距最优 0.33%，适合在恢复有限分支覆盖时作小 case 对照；实际页号未知仍应保留地址约束或区间，不猜页分布。 |

## D. TopK 排序与选择（4）

显式分离行域（可能由输入构造证明）与分数内容驱动的桶/阈值（不能用行长度消去）。对后者用有界轮次和相关路径的证据；对前者强化读取绑定与对齐。已有近优的简单 `topk` 不是这些 histogram 变体的覆盖证明。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`grouped_topk`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/grouped_topk.md) | r7 +8.96%；669/669 | 46.824 / 51.020 / 94.000 | 0/49 | 1024×64、8 groups 的两阶段图。B0/最优/误选 call0 的 assignment 相同，差别在 call1 的 group filter/TopK/scan；w1 最优，w2 误选。49 个近优没有进有效 ISA；先核对 call1 的 LDS/scan/归约与前沿，而不是给整个图添加经验常量。 |
| [`top_k_per_row_decode`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/top_k_per_row_decode.md) | r7 未返回；137/326 | 62.716 / — / 65.648 | 0/3 | 冻结为 1×8192、K=64。`seq_len` 同时影响有效扫描范围和对齐/向量路径；之后仍有 histogram/原子与同步。r25 未匹配到构造入口；137/326 有有效计时，187 个候选缺 ISA。最优 w16；先补可证明的行域和合法 ISA 覆盖，再讨论排序。 |
| [`top_k_per_row_prefill`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/top_k_per_row_prefill.md) | r7 未返回；134/333 | 791.580 / — / 847.068 | 0/1 | 32×129280、K=1024。每行 begin/end 影响完整向量 tile 和尾段；有效池 134/333，197 个候选缺 ISA，近优只有一个。r25 导出无该项事实；应分别检查 row metadata、长行分桶/原子和 w16 同步，不套 decode 单 CTA 代价。 |
| [`topk_selector`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/topk_selector.md) | r7 未返回；315/317 | 129.740 / — / 134.560 | 0/2 | 1×16384、K=2048。旧停止涉及行起止，同时存在由 LDS 中 `final_bin_size`/`threshold_bin_idx` 决定的继续/最终选择。即使补齐 row bounds，仍要证明 histogram 路径/轮次，不能填固定概率；最优 w16，另有 2 个冻结计时无效项。 |

## E. 卷积、GEMM 与稀疏 GEMV（3）

把 K 迭代内的 matrix/向量访存、LDS 搬运、同步、驻留拆为不同事实。优先用“同一 stage、不同 layout”的反例检验 score 升降，而不是按 benchmark 类别给权重。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`conv2d`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/conv2d.md) | r24 +93.88%；113/113 | 25.160 / 48.780 / 25.460 | 2/2 | 分组 3×3 FP16 卷积，native 循环次数 9，r24 完整源/native 几何证明已接受。最优 w2/27 VGPR vs 误选 w8/68 VGPR；静态 DS 11/63、barrier 4/36、MMAC 1/9。最优已有 ISA 分，但成本是误选 2.31×。优先查动态有效 tile 数、重复服务与跨迭代 wait/驻留，而非再启用一次地址指导。 |
| [`router_gemm`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/router_gemm.md) | r7 未返回；64/64 | 74.076 / — / 74.728 | 0/3 | BF16 `[128,7168]×[7168,256]`，16 CTA 的长 K 流水。最佳和 B0 都是 w4、48KiB LDS；r7 最佳未获 ISA 请求，22 个被请求候选均因 16-wave barrier 无价而失败。当前显式 B0 进前沿的合同与 r7 不同，应先复核覆盖，不能把它直接写成 ISA 排序失败。 |
| [`rwkv_mm_sparsity`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/rwkv_mm_sparsity.md) | r7 +276.90%；218/218 | 20.608 / 77.672 / 25.660 | 0/3 | `[4096]×[4096,257]`，固定 8 个 K tile，矩阵 load 由 `k != 0` 和列尾掩码限制。r7 最优 w16 缺 barrier 价格；最佳乃至所有近优均无有效 ISA 排名。误选 w8/VGPR152/8KiB LDS（137 条静态 DS），最优 w16/VGPR21/32B LDS（2 条）。先修/隔离覆盖问题，再对共享 mask 的访存及转换计价，不能猜稀疏率。 |

## F. 序列打分与递推流水（5）

先把长度/稀疏边界的来源与依赖递推分离；取得可比较的执行量后，再验证每轮 load→dot/reduce→更新依赖、wait 和 spill。`chunk_gdn2` 用于完整图排名回归，recurrent 用于已知边界传播，flash 用于实际 native 资源事实。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`flash_mla_sparse_fwd`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/flash_mla_sparse_fwd.md) | r21 +40.82%；180/180 | 38.200 / 53.792 / 333.740 | 1/1 | 64 query、每 query 64 稀疏索引，gather→dot→归约。r21 全池 TTGIR 因资源推导拒绝，实际 ISA 仍有 136 项可评分。最优/误选均 VGPR256，但 private 固定字节为 160/336，静态 buffer 171/343；唯一近优已入 ISA 仍排第 25。重点核对真正 spill/reload、gather 与依赖完成，不能只看静态私有段大小。 |
| [`fp8_fp4_paged_mqa_logits`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fp8_fp4_paged_mqa_logits.md) | r7 未返回；107/107 | 55.408 / — / 105.640 | 0/5 | 16 行、上下文锚点 2048，分页低精度载入和 dot。旧控制来自 `ctx_len`，影响 CTA 是否工作及 tile 边界；page table 同时控制地址，二者不能混为一类未知。先查冻结构造是否可证明上下文长度及页数，再校对 paged dot 计价；B0 比最优慢 90.66%。 |
| [`lightning_indexer`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/lightning_indexer.md) | r7 未返回；93/93 | 353.060 / — / 487.151 | 0/3 | 1024 Q × 2048 K 的 indexer 打分，而非本池内执行 TopK；`cu_bg_seqlens/cu_ed_seqlens` 控制 K 循环和边界 dot。r25 导出无事实不等同证明边界不可知；先核对构造合同与 per-row 范围，之后再比较不同 MMAC/LDS 展开。 |
| [`chunk_gdn2`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/chunk_gdn2.md) | r10 +5.34%；352/352 | 758.780 / 799.335 / 797.303 | 1/1 | 4096 token 的两调用线性注意力，intra scan/dot → h/o 状态循环。r7 B0 以外的严格最优在 r10 仍被评分，但排第 5；最优和 B0 的 call0 assignment 相同，call1 不同。两方案 call1 都 w2/LDS17408；先用完整图中的同 call0 对照定位 call1 的多轮事务/依赖，不把它误归覆盖停止。 |
| [`fused_recurrent_gated_delta_rule_fwd`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_recurrent_gated_delta_rule_fwd.md) | r7 未返回；326/326 | 203.199 / — / 256.491 | 0/1 | 64 token 的逐步状态更新，计数来自相邻 `cu_seqlens` 差；源码初值 `[0,64]` 已绑定，r25 诊断里的循环上界仍是 load 表达式。要先证明整个 launch 各 program 的索引/值传播，再验证状态矩阵在循环之间的关键路径，不能假定所有输入运行都固定 64。 |

## G. 分组/专家调度（5）

先区分三种边界：源码可确定的 offsets、前序 kernel 派生的 count/prefix、可独立静态证明的嵌套循环。对 counter/prefix 使用守恒/单调关系，不把关联的各专家长度当作独立最坏情况。

| 算子（冻结工件） | 最近结果 / 池有效/总数 | µs 最优 / 所选 / B0 | 近优 ISA/池 | 已观察差异与优先核对项 |
|---|---|---:|---:|---|
| [`moe_align_block_size`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/moe_align_block_size.md) | r7 未返回；584/590 | 34.100 / — / 35.056 | 0/246 | 4104 token × top10、512 experts、block64；四阶段 count→prefix→padded prefix→scatter。旧停止是 call3 读取前序产生的 start/end，不是共享 scratch 任意值。核对每组 padded count 及总 dispatch 的守恒/上界，不能以 B0 的 +2.80% 当成功。 |
| [`fused_experts_impl`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_experts_impl.md) | r7 未返回；100/100 | 23.092 / — / 24.224 | 0/14 | 16 token、8 experts、top2，两次分组 GEMM 后求和。call0/1 从 `topk_ids` 判定 expert 组有效性；并非 Marlin 那样先运行四个对齐 kernel。用共享路由张量维持两段 GEMM 的 active expert 相关性；只证明有界分支还不代表所有布局排序稳定。 |
| [`fused_marlin_moe_w8a16_int8`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/fused_marlin_moe_w8a16_int8.md) | r7 未返回；69/69 | 42.368 / — / 43.116 | 0/4 | 8 调用：4 个 align、两段量化 GEMM、中间激活与最终 sum。最早停止在 call3 的 prefix 依赖循环；call4/6 又用 padded token count 控制退出，不能只修后两段 dot。以 `moe_align_block_size` 验证通用跨调用事实，再验完整图。 |
| [`group_mm`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/group_mm.md) | r7 未返回；88/88 | 9,114.147 / — / 22,758.120 | 0/1 | 16 组，N=512/K=2048，总 M=131072；持久 CTA 沿组边界分派 tiles。`offs=8192,16384,…,131072` 已绑定，r25 的内层 `loop_count` 仍未证明（外层 16、K 循环 32 已证明）。先修 load→算术→loop-carried 传播；唯一近优，B0 约 2.50× 最优，不适合只验证“有返回”。 |
| [`megamoe`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/megamoe.md) | r20 未返回；309/310 | 2,919.770 / — / 5,199.290 | 0/1 | FP8×FP4 两级专家核；r20 没有有效 ISA 分，call1 的静态 8×64 自然循环嵌套曾报 overlapping scopes，另有 16-wave 缺价。r26 已有循环树机制检查，没跑过整池。应先分离确认修复是否使 w1 近优方案（仅 1 个）可评分，再验证排名。 |

## 建议的优化切入顺序（没有启动验证）

1. **先查覆盖，不对旧失败盲改代码。** 27 个 r7-only 池按上表选哨兵，先区分“未请求 / 请求后不可评分 / 有分但排错”。推荐 `mean_pooling`（前沿）、`router_gemm`（全 ISA 无分）、`rwkv_mm_sparsity`（最佳缺价）、`megamoe`（已改机制未验整池）。同一套分类用于定位，不作为模型特征或 selector 特判。
2. **把输入事实与真正动态控制分开。** `fused_recurrent_gated_delta_rule_fwd` / `group_mm` 是已知 initializer 传播的反例；`moe_align_block_size` / Marlin 是跨 kernel 的 prefix 关系；`topk_selector` 是确需处理内部数据驱动决策的反例。`combine_topk_swa_indices` 保护统一的 Expr 路径。以上不需要从实测时间推输入，也不需要读 tensor payload。
3. **直接诊断已入围但错排的高差距反例。** `dequantize_and_gather_k_cache`、`conv2d`、`flash_mla_sparse_fwd` 都不是增加 top-k 能修的。分别对照 `f2524574` vs `095bf9fd`、`48e84b97` vs `df5b25e0`、`f6ef090e` vs `dd7e0d7a`；先做同层动态工作量/服务/关键路径的可证伪对账，再用对应完整池检验。`mhc_pre` 用来防止把“已证明 LDS 几何”误当作“排名正确”。
4. **验收始终是同一冻结版本的完整 55 池。** 至少并列报告：返回率、有效 ISA 近优覆盖（只在预测完成后用标签核对）、覆盖后排序及全池 ≤3% 数量。B0 只作对照；冻结实测用于诊断和验收，不用于拟合价格、阈值或挑选预测候选。16-wave 缺价要显式保留；不能用 8-wave 条件冒充，也不能把既有缺 ISA/数值失败算到成本模型修复头上。

## 证据索引与复核方式

- [最新进展](reconstruction-progress-20261118.md)、[r7 全域报告](reconstruction-results-20261117.md)、[之前的共性机制诊断](reconstruction-improvement-analysis-20261118.md)、[迭代记录](../validation/iteration-notes-20261118.md)。本报告补全逐项归类，不覆盖最新交接或启动新队列。
- [冻结 `results.csv`](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/results.csv)、[全池索引](../validation/pools55-20261117-r2/index.json)。使用 `(operator, plan_id)` 对照终态预测；核对每个池的候选集合和计数、B0、已验证评估的所选 ID 与 Regret。r7 使用原始无标签请求，r10 以后使用 r2 索引校验请求身份；不跨设备比较绝对时间。
- [r7 55 池验证](../validation/cost-reconstruction-r7/evaluation-verified/operators.json)；[r10 已写入的逐算子结束记录](../validation/cost-reconstruction-r10/evidence/campaign/progress.json)；[r20](../validation/cost-reconstruction-r20/evaluation-verified/operators.json)、[r21](../validation/cost-reconstruction-r21/evaluation-verified/operators.json)、[r24](../validation/cost-reconstruction-r24/evaluation-verified/operators.json)、[r25](../validation/cost-reconstruction-r25/evaluation-verified/operators.json)。该目录下 `evidence/campaign/<op>/prediction.json` 的 `candidate_dispositions` 和 `layer_rankings` 分别提供缺口和有效排名；不把请求次数当可评分数。
- [旧控制源切片](../validation/reconstruction-analysis-20261117/stops-v2.json)、[r25 initializer 控制传播](../validation/cost-v2-diagnostics-20261118/initializer-control-detail-r25.jsonl)、[r24 卷积完整几何证明](../validation/cost-v2-diagnostics-20261118/conv-best-guidance-complete-r24.json)、[r21 mhc 双 offset 证明](../validation/cost-v2-diagnostics-20261118/mhc-best-attribution-r21.json)。逐项再对照冻结 `operator-graph.json`、`pool.json` 和最优/所选/B0 的 `call*/final.ttgir`、`kernel.amdgcn`、`compiler-metadata.json`。上述 ISA 差异只是选择诊断入口，不是对任意 shape 的性能结论。
