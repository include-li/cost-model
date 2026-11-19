# Cost Model 当前交接

更新：2026-11-20（北京时间）。**归约/通道混合 9 项的 ≤3% 目标仍未达标。** 最终工作区代码采用 r37 的保守 completion 语义：`Work` 将 CTA aggregate backend service 与依赖 completion tail 分开；HBM completion 使用已有 per-instruction issue evidence，未给 LDS/SMEM 猜 completion price。r37 完整九池：TTGIR 3/9、完整 ISA 和实际 mix 4/9；三条路径严格最优均 0/9，实际 mix 平均误差 13.53%。r38-r40 的 packet-tail 实验改变了排序但退化到 2/9，已撤回，不作为当前实现。最终快照的 956 项远端机制/接口检查和 815 个部署文件哈希核对通过；无后台评分任务。

主报告：[r35/r36 完整复验](../docs/reduction-physical-replay-20261119.md) · [r37 九池复验](../validation/cost-reconstruction-r37/evaluation-verified/summary.json) · [r37 明细](../validation/cost-reconstruction-r37/evaluation-verified/operators.json) · [r34 根因审计](../docs/reduction-r34-ranking-root-cause-20261119.md) · [结构](../docs/design.md)。

## 当前任务与约束

- 固定九池：`fused_add_rms_norm`、`fused_inv_rope_fp8_quant`、`hc_head_fused_kernel`、`mean_pooling`、`mhc_bwd`、`mhc_post`、`mhc_pre`、`rms_norm`、`rms_norm_w8a16_fp8`。目标实际选出的 9/9 在各自完整冻结池最优均值 3% 内；优先改善 TTGIR 独立选优，需要 ISA 时也须达标。严格最快和 ≤3% 同报，不以回退作成功。
- 只用既有独立硬件数据及原冻结池。TTGIR 不读候选 ISA，ISA 不读 TTGIR 分数。部署、预测与标签评估分离。无算子/布局白名单、经验拟合参数、猜测 cache 命中率、扩大候选、改变精度或新增 GPU/原语测量。保持单一 Work/Flow/Loop 与 Graph 路径。成组修改后才试验，约每五分钟查看长任务，继续仅限九池。
- 用户准许本子仓库的必要 Git 操作，少量提交；不推送、不改父项目、不开启 LLVM 初始化。r34 基线 `87deea0`。不可将 r36/r37 当整体优于 r34 的生产替换。

## 最新实现、收益和限制

- `core/algebra.Work` 新增可选 `completion` 字段。backend aggregate service 继续用于端口占用；若调用方有明确 completion evidence，依赖消费者使用该 tail，否则保持原 aggregate completion 的保守语义。source/native 目前只提供 HBM completion evidence，LDS/SMEM 不猜独立完成价。
- r37 的九池预测独立提交 3,192 个候选、两层各 3,192 请求，返回 9/9；冻结标签独立核验 3,192 条记录、127,640 个原始样本。r37 未改善 r36 的 4/9 近优结果，说明该语义修复还不足以解决 ownership、communication critical path 和资源分配缺口。

- r36 在同样 3,192 候选和 3,191 有效冻结均值上完整请求两层，实际四个达标为 `fused_add_rms_norm` +2.28%、`mhc_post` +1.69%、`rms_norm` +0.43%、`rms_norm_w8a16_fp8` +0.29%。TTGIR 过线的是三个 RMS 类；`fused_inv_rope_fp8_quant` +4.00%、`mhc_post` +5.81%。
- 以 native SGPR base + per-lane byte offset 补缺失几何，`fused_inv_rope` 窄化读 64→至多 2 条线（不假设对齐）。已完成复用流量与 unresolved request lines 分栏；`mhc_bwd` 的近优大量 load 仍无归因，192 KiB 请求线不是 HBM 实测。TTGIR 从低位 SSA 用途推窄化，从入口未被写入且波统一的地址推 dword SMEM；ISA 显式保留 SMEM 的 RAW/LGKM。独立 SMEM 完成价仍缺，计划不猜源端 load merge。
- 取消 buffer→global 同宽流别名，以同方向/缓存独立字节率作参考，恢复 `mhc_post` 的近优 ISA。`hc_head` ISA +56.75% 回退，说明新的共同字节参考未解释宽度、供给和缓存吞吐；TTGIR +1204.14% 的新误选是明确 spill 见证（源估 272 VGPR words，native 256 VGPR、1,692 B private/thread）。需区分源码的 spill/重物化缺口，不因硬件资源变化事后惩罚某个赢家。
- 逐端口 CTA replay 保留发射窗口、wait 和 barrier。未知分支/循环保留显式保守预约；`mean_pooling` 锁步差明显减少但实测 +15.05%，`mhc_pre` 仍 +18.79%，`mhc_bwd` +10.61%，`fused_inv_rope` +15.90%。既有 16-wave barrier 价格缺口不解释这些全部误排。停止跨版本拼接或调整路由来掩盖排序问题。

## 工件与复验入口

- 冻结池 `/home/li/dcu/compiler/flagtree-layout/reports/layout-all-candidates-gpu123-20261117/`。无标签索引 `validation/pools55-20261117-r2/index.json`。本轮 `validation/cost-reconstruction-r37/{evaluation-verified,evidence-receipt.json}`；r38-r40 为已拒绝的定向实验，生成大包和逐候选原始日志留工作区不入 Git。无本轮全 55 精度指标。
- 智源 `tle-dev-lihaide-20261023`，宿主 `/public-flash/lihaide/full-layout-e2e-20261113/`，容器 `/work/full-layout-e2e-20261113/`。`tools/reconstruction/deploy.py` 冻结源码，定向机制检查通过后 `launch55.py <epoch> --jobs 16 --operators <九项名单>`，禁止漏掉 `--operators`；终态后 `collect.py` + `evaluate55.py --subset`。GPU 隐藏、算子串行/池内 CPU 并行、失败继续其余算子。
