# Cost Model 当前交接

更新：2026-11-18 10:08（北京时间）。**用户要求停下并汇报、更新文档；已停止继续开发和启动测试。当前没有本轮后台评分/检查进程，不自动恢复。目标尚未完成。**

最新报告：[reconstruction-progress-20261118.md](../docs/reconstruction-progress-20261118.md)。实际结构：[design.md](../docs/design.md)。原因与修改前假设：[临时迭代记录](../validation/iteration-notes-20261118.md)。临时记录是过程材料，历史队列描述不代表当前状态，以本交接为准。

## 有效目标与约束

- 用户明确以**全部 55 项**验收：至少 50 项选择的方案，冻结实测均值不超过该完整候选池最优均值的 1.03 倍。未返回计失败；B0 回退不计模型成功，不能缩小分母。
- 若用户恢复任务：先写原因和可证伪假设，再集中修改共性机制，再复测受影响算子的完整候选池；长测试约 15 分钟查看一次。最终需同一最新冻结版本的全 55 验收。
- 架构简洁可维护；优先利用 LinearLayout、真实 compiler lowering、地址/依赖事实，不以算子名字特判、不用目标时间或赢家拟合价格/阈值。
- 仅既有独立硬件表与冻结 55 池；不新增 GPU/原语测量，不改候选、算子和数学精度。本地编辑/保存数据整理，编译和项目执行在智源私有容器。Git 只读，不初始化 LLVM，无子 Agent。

## 当前实现与验证边界

- 默认 `graph-replay-cost.v2`；本地模型/测试/工具源码与 **r26** 部署的 812 个清单文件一致。回收证明：`validation/cost-reconstruction-r26/check-evidence-receipt.json`。r26 **930 项机制/接口检查通过**，其中新核心 reconstruction 99 项，编译器 54 项；r26 尚未运行算子候选池。
- 单一核心仍为事实、硬件价格、依赖/资源代数、完整 Graph 合成；`selection.py` 单独选优。core 当前 8 文件共 1,561 行，selection 129 行；没有另建第二套评分框架。复杂性和维护成本仍需约束，不能用机制测试数量替代质量。
- 已修复 affine/循环携带地址相关性、按字节区域的 RAW/WAR/WAW、跨 CFG/loop 的 wait counter、wave/CTA/CU 资源归一化与 ready-time 调度；精确事务余数缓存避免重复构造集合。
- 有限未知分支以 `Flow` 路径包络计价，不再因 load-dependent predicate 一律停止；未证明有限次数的数据依赖重复仍保留明确停止原因，不猜概率/次数。
- LLVM buffer mask 合法地址臂、已定义整数 freeze、LDS literal store 切片得到保留；TTGIR LinearLayout 的完整有限迭代几何仅在源/native 映射证明成立时指导 global geometry；不混合两层分数。
- LDS dual read/write 保留真实两个 offset；v_mac/v_fmac 保留隐式累加器依赖；native SOPK 立即数及闭式次数证明补全。r26 新增严格嵌套/不相交自然循环树，复用 `Loop/Flow`，**尚未在 megamoe 完整池验证**。
- 选择前沿保留 TTGIR 全局最低、各物理实现 cohort 最低、不可评分者和显式 B0。没有赢家调参的 top-k/分数奖励。ISA 只比较有效 ISA 分数，全部失败无模型赢家。
- 新可选 `input_facts` 工件绑定源码可证明的整数 fill/affine/literal 初始化；meta-only 构造，不读取 tensor payload/RNG，不运行 kernel。ABI/只读别名/完整图写入检查和哈希闭包参与绑定与缓存。load 本身仍计费。

## 质量的当前事实

**没有 v2 最新全 55 结果。** 唯一完整全域对照仍为 r7/v1：33/55 返回、16/55 近 3%，不代表 r26 当前准确率。

定向完整池的最新已核验结果如下；它们来自不同快照，不能拼成当前模型总准确率：

| 算子 | 快照 | 相对最优慢多少 | 状态 |
|---|---|---:|---|
| concat_and_cache_mla | r14 | 0.37% | 近优 |
| indexer_k_quant_and_cache | r14 | 1.48% | 近优 |
| reshape_and_cache | r14 | 0.62% | 近优 |
| topk | r15 | 0% | 严格最优 |
| combine_topk_swa_indices | r25 | 1.56% | ISA 近优，但全部 188 项 TTGIR 分析异常 |
| mhc_pre | r21 | 17.60% | 不近优 |
| cp_gather_indexer_k_quant_cache | r20 | 24.75% | 不近优 |
| flash_mla_sparse_fwd | r21 | 40.82% | 不近优 |
| conv2d | r24 | 93.88% | 不近优 |
| dequantize_and_gather_k_cache | r25 | 263.37% | 严重误选 |
| megamoe | r20 | — | 未返回；r26 修改未做池测试 |

证据在 `validation/cost-reconstruction-r{14,15,20,21,24,25}/evaluation-verified/`。r24/r25 的 `campaign.exit=0` 只代表队列正常结束，**不意味着每个候选分析正常**。r25 的 combine TTGIR 188 项均报 `unsupported operand type(s) for +: 'Expr' and 'int'`，ISA 仍完成选优；按用户停止指令未继续修复。

## 未完成项：恢复原任务时的接续点（当前不执行）

1. r25 暴露的统一 TTGIR Expr/int 异常需先补独立机制反例并修复；dequantize 虽恢复返回，但选择为最优耗时的 3.6337 倍，需核对实际分解，不能把恢复覆盖当作成功。
2. conv2d 源/native 完整域 guidance 已被诊断接受，但仍选中 `df5b25e0…`（最优 `48e84b97…`），需分析剩余成本偏差。r24 池已收回/核验，无需重复收集。mhc_pre 双 LDS 几何已证明，排名未改善；不能凭假设添加寄存器/cache 权重。
3. r26 nested-loop 机制通过，megamoe 上次缺口涉及 call1 的静态 8×64 嵌套；尚待完整池验证。16-wave barrier 独立条件仍缺失，不冒充 8-wave 实测。
4. initializer 导出 7 项获得 4 项事实：combine、dequantize、recurrent、group_mm；三个零事实入口为 lightning_indexer、top_k_per_row_prefill、topk_selector。top_k_per_row_decode 尚需匹配原构造适配。
5. recurrent 的真实源码 initializer 为 `[0,64]`；group_mm 的 offs 为 `[8192,16384,…,131072]`。事实已绑定但后续值/循环携带传播仍丢失；不能据此归为真正不可确定输入。参考 `initializer-control-detail-r25.jsonl`，不要采 pid0 替代整个 launch 证明。
6. 修复共性问题后按用户原流程迭代，最终同一版本全 55 验收。当前用户已要求停止，不得自行启动后续队列。

## 环境、证据与工具

- 容器 `tle-dev-lihaide-20261023`。宿主私有根 `/public-flash/lihaide/full-layout-e2e-20261113/`，容器根 `/work/full-layout-e2e-20261113/`；快照子目录 `cost-reconstruction-r26`，无标签池 `cost-reconstruction-pools55`。
- initializer 当前事实目录 `cost-initializer-prep-r1/facts-r24`；r25 证据包含 input_facts 及完整来源收据。冻结构造源码在 `execution-full55-r22`；复用 harness 位于 `/work/layout-all-candidates-gpu123-20261117/`。
- 原始 55 池只读：`/home/li/dcu/compiler/flagtree-layout/reports/layout-all-candidates-gpu123-20261117/`。本地无标签索引：`validation/pools55-20261117-r2/index.json`。
- `deploy.py --run` 部署+检查；`launch55.py --operators … [--input-facts …]` 定向完整池，省略 operators 才是全 55；`collect.py --allow-local-changes` 校验不可变部署包并披露后续差异；`evaluate55.py --subset` 只评估已完整结束的定向池，`near3_all55=null`。
- 所有评分禁用可见 GPU。池内 8 CPU worker，算子串行，失败继续。r10 全量队列按旧指令取消，仅完成 10 池、exit=143；r11 后续全量队列已取消。r24/r25 已结束；r26 只检查、未启动池；进程核查无本轮评分/检查任务。
- 本轮无 Git 写操作、共享环境安装或破坏性清理。旧历史报告保留并标明快照，HANDOFF 仅保留当前状态。
