# Cost Model 当前交接

更新：2026-11-19（北京时间）。**归约/通道混合 9 项的两层选优仍未达标。** 最新同一快照 r34：TTGIR 独立 3/9、完整 ISA 和实际 mix 均 4/9 在 3% 内；三条路径所返回的代表均 0/9 严格最优。109 项定向检查通过，812 个部署文件全量核对。当前队列均结束；未在本轮对其他 46 个池评分。

主报告：[分层验收](../docs/reduction-layer-ranking-20261119.md) · [r34 验证](../validation/cost-reconstruction-r34/evaluation-verified/summary.json) · [结构](../docs/design.md)。前一轮的完整 r31 状态独立保存在[历史报告](../docs/reduction-layout-optimization-20261119.md)，不拼接不同版本。

## 当前用户约束

- 固定范围：[归约/通道混合](../docs/layout-selection-failure-taxonomy-20261119.md) 9 个完整冻结池：`fused_add_rms_norm`、`fused_inv_rope_fp8_quant`、`hc_head_fused_kernel`、`mean_pooling`、`mhc_bwd`、`mhc_post`、`mhc_pre`、`rms_norm`、`rms_norm_w8a16_fp8`。重点是 TTGIR 从 IR 推导 lowering 后能独立选准，必须使用 ISA 时也要选准。并列报告严格最优与冻结均值 3% 内；显式回退不计成功。
- TTGIR 不读候选 ISA，估计对应的物理指令和资源；ISA 用实际汇编与已验证的 IR 几何绑定，不用 TTGIR 分数。两层先各自冻结代表，后独立关联标签，不以合并或缩小分母掩盖误排。已请求全池时才称 ISA 独立完整池验收。
- 先基于已观察事实写可证伪假设，集中改动再完整验证，约每 5 分钟查看；充分而非频繁的小跑分。只用已有独立硬件数据和原冻结池，不新增 GPU/原语测量，不改候选/精度，不按算子或实测赢家特判，不拟合权重。保持单一事实/估价/依赖/Graph 路径。
- 用户准许在 `cost_model` 仓库做必要 Git 操作以保存进度。基线 `97bbc92`，前一轮工作区检查点 `0d0bccd`；当前验证版本和新报告留在本仓库。无推送、父项目变更或 LLVM 初始化。大型原始生成工件不入 Git。

## 当前实现和证据

- r34 九池 3192 候选、3191 个冻结计时。TTGIR 的达标是 `fused_add_rms_norm` +2.35%、`rms_norm` +0.78%、`rms_norm_w8a16_fp8` +0.29%；这三项同 ISA 返回的四个近优池有重叠，不相加。r32/r33 TTGIR 都是 0/9。ISA 的四项是 `fused_add_rms_norm` +2.28%、`hc_head_fused_kernel` +0.17%、`rms_norm` +0.43%、`rms_norm_w8a16_fp8` +0.29%，同 r33。ISA 与 TTGIR 的最低分档分别有 2/9、1/9 包含实测严格最优，不等于代表命中。
- TTGIR 区分编译器的 AxisInfo 上限与实例地址相邻。`join→reshape→trunc` 的 `mhc_bwd` 见证从误推 dwordx4 改为实际 dword 类型。逐 wave 查事务条件、按本 wave FIFO；已推得的独立包分开计算通道服务，line union 单独记为 compulsory footprint，避免旧模型把一个 SSA op 下的多个物理请求无证合并。ISA 在同一物理口径上按可证 launch 类分别计价，归因有冲突保留保守包络。层分数仍不混排，没有按算子添加早退白名单。
- ISA 未达标：`mhc_post` +5.81%、`mean_pooling` +8.90%、`mhc_bwd` +10.61%、`fused_inv_rope_fp8_quant` +15.63%、`mhc_pre` +17.60%。它们都有近优候选进入有效 ISA 排名，根因不再是覆盖。`mhc_bwd` TTGIR 的误差反而升到 +27.48%；TTGIR/native 的物理访存归因、可证明复用口径仍不一致。`mhc_post` 有 SMEM 合并但无独立完成价格。`mhc_pre` 的最优/误选仍有相同 global packet 包络但真实差别大。沿 lowering、队列和 cache 事实对账，不用当前赢家来改权重/并列规则。
- 16-wave barrier 依然无独立条件。没有本版全 55 指标；唯一同版全域结果 r7/v1 16/55，不用于此次九池验收。历史其他类别结果和各自边界见旧报告；无本轮新证据。

## 工件和运行

- 原始池 `/home/li/dcu/compiler/flagtree-layout/reports/layout-all-candidates-gpu123-20261117/`，无标签索引 `validation/pools55-20261117-r2/index.json`。r34 独立评估和回收 `validation/cost-reconstruction-r34/{evaluation-verified,evidence-receipt.json}`。假设与反例 `validation/reduction-layer-iteration-notes-20261119.md`。
- 智源 `tle-dev-lihaide-20261023`，宿主 `/public-flash/lihaide/full-layout-e2e-20261113/`、容器 `/work/full-layout-e2e-20261113/`。`tools/reconstruction/deploy.py` 冻结部署，检查后 `launch55.py <epoch> --jobs 16 --operators <上述名单>`，禁止遗漏 `--operators` 扩成全 55；完成后 `collect.py` + `evaluate55.py --subset` 独立评估。`layer_choices` 是预测时已冻结的两层代表；`layer_metrics` 只把整池 ISA 请求计入 ISA 的独立统计。
