# r34 归约类选优失准：逐池评分对账与 9/9 验收路径

2026-11-19。**只读分析**：对账 r34 的已保存预测、冻结 40 样本计时、operator graph 和 `final.ttgir` / `kernel.llir` / `kernel.amdgcn`。不运行新评分、GPU 测量或编译，不改评分代码。结论只针对这 9 个冻结池和当前模型，不把模型中的 HBM、占用或时间解释为芯片计数器实测。

## 1. 覆盖已不再是这五项的瓶颈

目标仍是**每个池实际返回一个有效方案，且其冻结平均耗时 ≤ 同池最优均值 ×1.03**；一版内 9/9。TTGIR 独立表现单独量，不由 ISA 掩盖。以下“第 N”指预测文件将 score 档展开后的候选位置；“第 K 档”才是消除精确并列后的 rank；同档顺序不应解释为分数优劣。最后一列是 *该层分数中* 位置最前的近优候选比 ISA 首选高多少，不是时间误差或可信区间。

| 算子 | TTGIR / ISA 首选实测慢于最优 | 冻结近优数 | 近优有 ISA 分 | ISA 最先出现近优：位置 / 档；分数差 |
|---|---:|---:|---:|---|
| `fused_add_rms_norm` | 2.35% / 2.28% | 27 | 20 | 1 / 1；0（通过） |
| `fused_inv_rope_fp8_quant` | 15.63% / 15.63% | 7 | 7 | 2 / 2；+0.293% |
| `hc_head_fused_kernel` | 11.43% / 0.17% | 3 | 3 | 1 / 1；0（通过） |
| `mean_pooling` | 12.36% / 8.90% | 4 | 4 | 34 / 33；+2.810% |
| `mhc_bwd` | 27.48% / 10.61% | 1 | 1 | 43 / 43；+2.104% |
| `mhc_post` | 11.05% / 5.81% | 19 | 19 | 45 / 43；+16.344% |
| `mhc_pre` | 17.60% / 17.60% | 8 | 8 | 14 / 4；+0.156% |
| `rms_norm` | 0.78% / 0.43% | 173 | 128 | 1 / 1；0（通过） |
| `rms_norm_w8a16_fp8` | 0.29% / 0.29% | 33 | 33 | 1 / 1；0（通过） |

全部 3,192 候选已请求两层。**五个 ISA 失败池的全部冻结近优方案都已有有效 ISA 分**，这五池的 TTGIR 首选也都失败。即便事后知道每池应该选择哪一层的现有首选，最多仍是 **4/9**。缺少 16-wave barrier 价格仍是覆盖缺口，但不阻挡这五池达到 3%；扩大前沿、换 tie-break 或换两层路由都不能消除当前五项误排。两项 ISA 严格最优在同分档但代表稍慢，都已过 3%，不构成五项失败。

误排并非仅由计时离群触发：事后只改诊断口径为同池中位数，这五项仍分别慢 15.85%、9.16%、10.00%、5.97%、17.67%。`mean_pooling` 的最优/误选的样本标准差较大（13.53/10.74 µs），需区分稳定性与均值；另有三个按均值近优的方案约 74.37–74.48 µs，标准差 0.52–0.63 µs，不宜把该池简单归为“只被一个异常样本改变”。其他四个失败池的所选和对应近优方案的冻结样本最小–最大区间本身不相交。验收不改为中位数。

## 2. 已能定位的共性：服务估计和 phase 压缩把 layout 优势过滤掉

[发射/完成](../src/cost_model_mix/core/algebra.py#L157) 已能区分到达某个 pipe、计数器等待和结果就绪；但 [`phases()` 与 `kernel_cost()`](../src/cost_model_mix/core/algebra.py#L304) 只把一个 phase 压成 `{tail, services}`，在所有相应端口都可用时才开始，然后在**同一时刻**为所有端口预约总工作量。它不保存 phase 内某条 load、算术或 shuffle 什么时候首次/最后使用该资源；这与精确执行单个 CTA 的依赖图不是一回事。

对一个 phase 的候选，在 `resident × q ≥ d` 时，当前日历退化为 `总分 = (B−1)×q + d`，其中 `B=blocks_per_completion_CU`、`q=max(各端口服务量)`、`d=max(tail,q)`。已用 r34 保存的四对残余候选核对该式（`mean_pooling` 严格最优有多个 phase，另看下文）。此时流水中绝大多数 CTA 只由同一个最大端口工作决定。若 q 恰好相同，排序只剩末尾单 CTA 的 d；如果 q 被错误外推，误差会乘以 B。

一个无需任何硬件价格的反例：两 CTA 同时可驻留，每个 CTA 的两种顺序分别为 `M4→C4` 与 `M2→C2→M2→C2`（M 和 C 是独立端口，后缀表示占用时间，箭头是真依赖）。每种的 `(M服务=4,C服务=4,单 CTA 完成=8)` 都一样，压成单 phase 都得 12；逐事件调度时前者最短 12，后者可按资源间隔交错在 10 完成。这证明压缩丢失了可排序的信息，不证明这些实际算子的误差都来自这一点。

五个失败池的首选中，仅 `B×MEMORY_HBM` 就占模型总分约 **90%、98%、79%、98%、93%**（按上表失败顺序），是*模型分数的组成*，不是实测 HBM 利用率。该预算来自按 wave 发出的请求线、保守地址回退以及独立流带宽场景。它不是“底层指令已经知道”就自然精确的片外流量。代码的 `physical_channel_lower_ticks` 字段也不能当严格的真实延迟下界：输入字节可能是保守请求上界，分母是场景中的有效带宽，不是独立证明的硬件服务上界。

## 3. 失败池逐项：哪一项具体把顺序排反

### `mhc_post`：16.34% 反向模型价差可以用同一批字节复算

ISA 首选 `60f4ae0b` 是 2-wave，排得最高的近优 `63e6b38f` 是 4-wave（与 B0 同分）。两者各有 5 条 buffer load、4 条 store；分别是 dwordx2 和 dword。冻结全/尾 CTA 类加权后，**两者都是约 4,266.7 B/CTA 读＋3,413.3 B/CTA 写**。用现表复算的 `MEMORY_HBM` 却是 **846.018 vs 989.674 ticks/CTA**：`Bandwidth.bound()` 把各自的 buffer 满包映射到独立测量表中的同宽 `global` stream rate（读 1159.81 vs 813.59 GB/s，写 1011.27 vs 1134.90 GB/s）。把这些有效吞吐当成当前 kernel 的 backing service，未经独立证实已剥离前端、并发、粒度和供给条件。

两者 B=154、单 phase，近优的尾时钟其实更短，2595.34 vs 2938.69。**153×143.66≈21,979 ticks 的通道倍率差压过 343 ticks 的尾部优势**，与保存的分数 154,015.51 vs 132,379.46 对齐。这是可定位的反向分数来源，不是“4 wave 一定更快”，也不是换同一全池权重就能解决。

另有已证实的分类问题：源 IR 20 个 rank-0 系数读在 TTGIR 估计为每 CTA 20/80 条 wave 级 `global_load_dword`；真实 ISA 有 `s_load_dwordx4`/`x16` 两条 payload 系数读取（另两条加载 kernarg），随后 `s_waitcnt lgkmcnt(0)`。当前 [`extract.classify`](../src/cost_model_mix/models/native/extract.py#L55) 将 `s_load` 归 SALU，`Work.request` 没有相应 SMEM 完成请求。这解释了源/native 计价口径不一致，但两种 layout 都有这些 SMEM，**单补 80B 不会解释或自动消除上面那 21,979 ticks**；要分别核对通道条件和系数 RAW/等待。未取得独立 SMEM 完成价格，不拿 VMEM 冒充。

### `mean_pooling`：同样 8 KiB load，源层还多出 phase 的锁步价差

ISA 首选 `19d6a608`：1 wave、8 条 dwordx4 load；近优 `0fa12070`：4 waves、4 条 dwordx2 load。两者的满包 load/CTA 都是 **8192 B**，store 都是 **128 B**。与 `mhc_post` 不同，ISA 在此过度信赖的宽度倍率不大：同宽通道推导给 **844.126 vs 863.525**，后者模型判慢 2.81%，实际更快。4-wave 近优模型的上限是 10 CTA/CU（40 waves），1-wave 首选是 16 CTA/CU（16 waves）；当前共享通道仍主要按静态宽度和字节收费，未证明真实供给/覆盖延迟以这些 stream rate 运行。40/16 **是资源允许的驻留上限，不是实测 occupancy**。

TTGIR 另有一个可复算的独立原因：最优 `0fa12070` 有两个源 phase，第一个 HBM 1450.92、VALU 255.58，第二个 HBM 24.61、VALU 284.74。两 phase 都同时占用 HBM/VALU，当前日历把它们的最大端口占用近似排成 `103×(1450.92+284.74)=178,773` ticks，给出的总分 179,583，而 `103×1475.53` 的 HBM 工作仅 151,980；差 **27,604 ticks**。源首选 `0fc035c5` 仅一个 phase，差额仅 **1,441 ticks**。因此 TTGIR 的 18.6% 反向价差并不主要来自 1.3% 的 HBM 总量差；phase 启动同时预约两个端口引入大部分额外差额。应修的是并发 CTA 的资源排程，不是删除真实 barrier 或硬推多 wave layout。

### `mhc_bwd`：把 12 KiB 数据足迹反复算成 192 KiB backing 工作

冻住的 graph 是 4096 个 `[4,4]` FP32 矩阵、两读一写，grid 64，一 CTA 对应 64 行。每 CTA 三个张量的有效载荷总共 **12 KiB**（不含 base 对齐的边界线）。两个对照 ISA 都有 32 个 dword load 和 16 个 dword store；一-wave 布局同一行的各字段经多条物理请求访问。保存的相容几何及模型账目对应每条 64 个 line：`32×64×64 = 128 KiB` 读请求，`16×64×64 = 64 KiB` 写请求。按默认通道两方向收费可精确复算 **22,177.8 ticks/CTA**，两者完全相同。这说明当前模型几乎没区分“请求 line”和“实际片外重复填充/写出”，不证明芯片实际 HBM 流量恰好就是 12 KiB；是否写合并、在途聚合或 L2 重用要各有证据。

对 `9615d057`（唯一近优，实测 14.396 µs）32 次读全是 `unattributed_geometry_bound`，而 `b57d5fec`（实测 15.924 µs）的 32 次读有明确源位置。现 `CacheReuse` 要求已证完成/容量和可靠区域；源位置不定且多个基址合并时不能证明这些访问的同一 line。这样 **模型给两者同样的 HBM 22,178**，然后把 8 KiB LDS 方案的额外 LDS/VALU 发射放在误选之后。源层已经校准了 dword，但 r34 给 4-wave TTGIR 首选和一-wave 最优的 HBM 工作分别 1,334 / 8,572，差 6.4 倍；只在“全 SSA 足迹”和“每请求全部片外”两种极端之间切换，仍不能解决该池。共同 HBM 项直接减掉也不构成反转证明；需要可归属的逐地址事件、复用及其真实关键路径。

### `fused_inv_rope_fp8_quant`：一个窄化后的 uniform 读误当 64 条线

`d4b3249a`（首选）与 `19670ac0`（模型第 2、实测近优）都存在同一错配：TTGIR 的 `positions_ptr` 是 rank-0 `i64` 读取；LLVM `%98` 为 `<2 x i32>` load（32:18），`%99` 只取第 0 分量（33:37）；ISA 在 **33:37** 发射 `global_load_dword ..., v17, s[0:1]`，`v17` 此时是 0，SGPR 基址对 wave 一致；起始地址按 8 字节对齐。实际在一 wave 内至多一条 line。当前匹配键要求同位置和宽度，在这条 layout 的这次 lowering 上函数返回 `unresolved_compiler_source_geometry`，下一层却走 `waves is None ⇒ lines=64`。本来至多 64 B，被记为 4096 B，按当前 80 CUs 和 dword rate 是 **603.80 / 893.40 ticks/CTA，约 68% 的 HBM 服务**。

**这是已证实的大误记，但两对照都被同样误记**。现相同 `q=893.40`，分数差只来自 tail 5864.62 vs 6015.23（151 ticks、+0.293%），而真实 32.112 vs 27.856 µs。先修 width+debug 位置变化或绑定 SGPR+零 VGPR 的位宽/地址证明；仍需检查修复后该读在不同指令顺序中的 exposed 依赖、LDS/permute/wait。减少公共 HBM 不等于会自动反转近优排序。

### `mhc_pre`：处置近优候选所需的差异被归因包络与单 phase 一起抹去

`076f2867`（119.348 µs）和 `cfb49f71`（101.592 µs）在 ISA 层 **40 个全局读写均使用 compiler-compatible geometry bound**，读写总服都是 `10056.22 ticks/CTA`，同为 1 wave、resident cap 16、26 CTA/完成 CU。两者无 LDS 读写，对照近优另有 8 个 bpermute，严格最快 `a11b6708` 则用 8 个 dual-offset LDS。当前分数 `25×10056.22 + tail`，仅因 tail 30,213.64 < 30,652.58 而让 **实际慢 17.6% 的方案**占优；最低分档的 9 个近似实现全部不达标。实际寄存器用量也不能直接解释：这对代表和严格最快均是 50 VGPR/43 SGPR。要建立逐 packet 来源、实际 wait 观察量和依赖窗口的对应；现有汇总不能确定是 HBM、L2、SMEM、shuffle 还是重叠差异，不能凭直觉给 bpermute “奖励”或给无 LDS layout 加惩罚。

### `hc_head_fused_kernel`：只在 TTGIR 失败，是分层改进的对照

TTGIR 最低 `81282283`（4-wave）比第 2 个 `0c550dd2`（2-wave）低 **0.072%** 的分，实测却慢 +11.43% vs +0.17%。ISA 将同一对比排反过来，且两者模型 HBM 又近乎相等（34,235.49 / 34,236.42）；不能靠调 HBM 总量解决。TTGIR 的第一 phase 尾是 37,498 vs 44,352 ticks，而实际 ISA 单 CTA 尾是 43,444 vs 42,480 ticks；两层的同步压缩不同，不直接混比绝对 tick。它适合作为 TTGIR lowering/依赖与 ISA 对账的正控制，同时保护已经过线的 4 个 mix 结果。

## 4. 怎样推进到 9/9，而不是继续调一个总分

1. **先补可证伪的地址与执行事实。** 用 `fused_inv_rope` 的 load narrowing 反例把 64 条线收回到 wave-uniform 的 ≤1 条线，以实发寄存器/位宽或可证明的 LLVM use-chain 作通用对照。对 `mhc_bwd` 和 `mhc_pre`，每个 VMEM 分开留 `opcode/width/active lanes/bytes/line identity/attribution`；把每个 CTA 的请求字节、已证重用和片外候选流量分开。无法证明在途合并或缓存驻留就保留限制，不能把 12 KiB 当已测 HBM。
2. **拆开有效流吞吐的外推与真实发射/服务，先用 `mhc_post` 把逆转定位清楚。** 同样的 7,680 B/CTA，单凭宽度别名造成约 22k ticks 的差价，必须说明在哪些 wave 供给、尾部和粒度条件下能外推，以及 VMEM 发射是否已在同一实验现象中计入。SMEM 的指令角色、返回依赖和 `lgkmcnt` 先单独建事实，再讨论缺失的价格；没有独立证据不发明周期。
3. **用实际 phase 输入和抽象反例检验并发语义。** `M4→C4` 与 `M2→C2→M2→C2` 必须能保留已知的发射窗口差异；`mean_pooling` 的 27.6k 额外账目是整池前可证伪的真案例。其次用 `mhc_pre`/`fused_inv` 检查公共 HBM 下的局部 critical path 是否真的被捕捉，而不是让仅有尾项成为万能解释。保留真实 barrier；不用经验权重、算子特判或整层回退来制造 9/9。
4. **验收仍是同一快照、九个完整冻结池。** 先检查证据错误真的减少或方向可解释，再集中复测；独立给出 `TTGIR`、完整 `ISA` 和 `mix` 三个结果及 5 个失败池的排名倒置证据，保护已过线 4 项。成功标准是上述实测均值条件 **9/9**，不是“样本代表变快”“近优进前 K”“某种理想路由含近优”，也不是机制检查数。若归因修好后排序仍不反转，应保留不可解释的段，不用冻结标签拟速率。

## 证据

- r34 的[逐算子结果](../validation/cost-reconstruction-r34/evaluation-verified/operators.json)、[汇总](../validation/cost-reconstruction-r34/evaluation-verified/summary.json)、`validation/cost-reconstruction-r34/evidence/campaign/<operator>/score-details.json.gz`，以及[上次分层验收](reduction-layer-ranking-20261119.md)。候选短 ID 对应各池 `operator` + `plan_id`。
- [冻结逐 layout CSV](../../../flagtree-layout/reports/layout-all-candidates-gpu123-20261117/results.csv) 和同根目录 `operators/<operator>/{operator-graph.json,layouts/<plan-id>/call0/{final.ttgir,kernel.llir,kernel.amdgcn}}`。示例只取同池同协议的时间，不在不同设备/算子之间比较绝对值。
- [片外带宽表](../data/microbench/gfx936-zhiyuan-20261026/global_cache_lds/current/global_bandwidth.csv)、[时基来源表](../data/microbench/gfx936-zhiyuan-20261026/buffer_global/multiwave_summary.csv)、[价格组合](../src/cost_model_mix/core/hardware.py#L131)、[ISA 几何匹配](../src/cost_model_mix/models/native/memory_alignment.py#L67)、[fallback 与等待](../src/cost_model_mix/core/machine.py#L167)。文中 1.49917 ticks/ns 是当前绑定的独立表时基，不是通过目标算子拟合。逐指令归因还可复核历史 [r29](../validation/reduction-r29-fact-ledger.jsonl) 和 [r30](../validation/reduction-r30-fact-ledger.jsonl) 的账目；它们不替代 r34 的测得排名。
