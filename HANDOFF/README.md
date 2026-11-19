# Cost Model 当前交接

更新：2026-11-19（北京时间）。**归约/通道混合 9 项的 3% 目标未完成。** 最新 r31 的九个完整冻结池 9/9 返回、4/9 近优，100 项针对性机制检查通过。没有正在运行的评分或检查队列。当前工作区匹配 r31 的 812 个部署文件（见回收收据）；相对基线 `97bbc92` 的修改未提交。

主报告：[reduction-layout-optimization-20261119.md](../docs/reduction-layout-optimization-20261119.md)。[分类](../docs/layout-selection-failure-taxonomy-20261119.md)定义该类边界；[design.md](../docs/design.md)为结构；[r31 验证](../validation/cost-reconstruction-r31/evaluation-verified/summary.json)为质量依据。r26 停止时的向前独立状态见[历史报告](../docs/reconstruction-progress-20261118.md)，不能当成 r31 同版结果。

## 当前用户约束

- 只对 Tile 内归约与通道混合这 9 个算子的完整冻结候选池评分：`fused_add_rms_norm`、`fused_inv_rope_fp8_quant`、`hc_head_fused_kernel`、`mean_pooling`、`mhc_bwd`、`mhc_post`、`mhc_pre`、`rms_norm`、`rms_norm_w8a16_fp8`。3% 对同 pool 的冻结 40 样本均值最优；未返回或回退不计。基线作为有效方案被 ISA 模型选中不是回退。
- 先对已观测事实提出可证伪假设，然后集中修改一般机制；大量改动后再做一次定向整池验证，不做碎片化跑分。长任务约每 5 分钟检查；串行算子、每池 worker 并行，失败仍继续其他池。
- 架构单一、可维护。使用 LinearLayout 和真实 lowering/地址/依赖事实，不按算子特判、不从冻结时间拟合，也不把不同层分数混起来。本轮不扩到其他 46 池、不新增 GPU 或原语测量、不改候选/算子/精度。
- 用户准许在本 `cost_model` 仓库 Git 操作、避免过多提交；已做一次初始提交 `97bbc92`（未推送）。父项目未提交或切换引用，不初始化 LLVM。排除大型原始产物，保留经过独立核验的摘要和收据。

## 实际状态

- r31：`fused_add_rms_norm` +2.28%、`hc_head_fused_kernel` +0.17%、`rms_norm` +0.43%、`rms_norm_w8a16_fp8` +0.29% 达标。未达标的五项是 `fused_inv_rope_fp8_quant` +15.63%、`mean_pooling` +8.90%、`mhc_bwd` +10.61%、`mhc_post` +11.05%、`mhc_pre` +17.60%。四个池通过不是 9/9；五个失败都有近优候选进入有效 ISA 排名。旧 r27 5/9；不要将 r28 的 hc 成功与 r27 的两项成功拼成最新指标。
- 有归约/重排 lowering 的同池不再以 TTGIR 粗签名提前淘汰物理实现。native 补全 dtype/地址位运算、LDS dual offset、寄存器 live-out 与谓词/携带依赖，保留可证明同步 phase 和真实 wait-counter。前端/后端量测分计；逐 wave 几何和满包绑定约束 backing 通道。证实覆盖和成本事实修复不等于纠正排序。
- `mhc_bwd` 从 48 条 VMEM 地址宽度全部失配恢复归因。最优布局的 LDS 超大保守 bank 项已大幅降下，但排序仍不是最好；`mhc_pre` 的最优/误选内存几何包络相同而实测差 17.60%；`mean_pooling` 展露了真实 5 个 phase 仍未过线。`mhc_post`、`fused_inv_rope_fp8_quant` 要对照 r27 可评分近优候选诊断回退。详见报告和只读归因账目，不据此调赢家参数。
- 16-wave barrier 仍缺独立条件；不拿邻近波数冒充。近优覆盖已恢复的失败池不应再优化前沿掩盖成本偏差。跨池同版本 55 项的旧验收目标没有在本轮授权内复跑；唯一同版本全域指标仍是 r7/v1 的 16/55。其余较早失败与限制无本轮新证据。

## 工件和运行

- 冻结原始池只读 `/home/li/dcu/compiler/flagtree-layout/reports/layout-all-candidates-gpu123-20261117/`，无标签索引 `validation/pools55-20261117-r2/index.json`。r31 结果：`validation/cost-reconstruction-r31/evaluation-verified/`，`evidence-receipt.json` 证明快照/工件身份，没有 later_local_changes。
- 智源 `tle-dev-lihaide-20261023`；宿主 `/public-flash/lihaide/full-layout-e2e-20261113/`，容器 `/work/full-layout-e2e-20261113/`。部署 `tools/reconstruction/deploy.py`，机制检查后 `launch55.py <epoch> --jobs 16 --operators <名单>` 启动 CPU-only 定向队列；务必显式列出算子。`collect.py` 只回收已完结队列，`evaluate55.py --subset` 独立核对冻结标签。
- [假设及反例记录](../validation/reduction-iteration-notes-20261119.md)与 `validation/reduction-r{29,30}-fact-ledger.jsonl` 为复核入口。此前 initializer、combine Expr/int、megamoe 嵌套循环等不在当前定向范围；旧证据仍保留。
