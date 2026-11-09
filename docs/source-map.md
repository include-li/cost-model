# 当前实现入口与来源边界

更新：2026-11-09，版本 `ttgir-structural-contracts-v50`。结构见 [design.md](design.md)，验证与停止状态见 [HANDOFF](../HANDOFF/README.md)。代码、配置、校准和工件身份共同决定缓存有效性；历史迁移清单不能代替本轮验收。

以下路径均相对于 `src/cost_model_mix/`：

| 位置 | 当前职责 |
|---|---|
| `api.py` / `scoring.py` / `selection.py` | 输入闭包保护、独立 stage/plan 评分与分层选择 |
| `iterations.py` | 同源双层循环知识、迭代估算权限和 stage 合同 |
| `execution.py` / `decision_facts.py` | 请求分析会话、输出策略及估算/范围/backend 机器语义 |
| `stage_scoring.py` / `shared_stages.py` | 完整输入闭包下的 stage memo 和 single-flight |
| `models/grid_domain.py` / `predicate_support.py` | Launch 类基数、符号域上界及 Boolean 可行性 |
| `models/resources.py` / `memory_service.py` / `stream_cost.py` | 共享资源、独立带宽服务量及有限驻留 CTA 阶段模型 |
| `models/memory_geometry.py` / `bank_conflicts.py` | wave/phase 几何、可行字节相位及 affine bank 范围 |
| `models/ttgir/analysis_context.py` / `plan_reuse.py` | ProgramFacts/FrameFacts 与机制模板复用 |
| `models/ttgir/address_forms.py` / `runtime_geometry.py` | 地址形式、结构签名与平移证书；历史 prior 名称不表示概率先验 |
| `models/ttgir/coordinate_maps.py` / `predicate_estimates.py` / `predicate_reference.py` | view 坐标、literal 证明、可行 activity 与参考解释 |
| `models/ttgir/loop_summary.py` / `ttgir_finite_loops.py` | 类基数驱动的循环摘要、精确 frame 传递及适用性证明 |
| `models/ttgir/ttgir_exchange.py` / `ttgir_hardware.py` / `ttgir_model.py` | Layout 下降、资源/临时值、硬件机制与调度 |
| `models/native/extract.py` / `cfg.py` / `scheduling.py` | Metadata/ISA 提取、immediate-dominator 树、物理状态传递与支配合并 |
| `models/native/geometry.py` / `memory_alignment.py` / `ttgir_guidance.py` | 符号 LLVM 地址、静态访问站点匹配及有证明的 TTGIR guidance |
| `native_recurrence.py` / `native_expansion.py` | 物理循环次数证明及有界精确控制展开 |

编译器的 `backend/layout_search/model_worker.py` 继续负责请求 token、scorer 生命周期、阶段执行和证据运输，本轮未修改该模块。`ranking_api.py` 是同一 Predictor 的兼容别名；工件准备和真实性能评估独立于预测。

最新冻结文件身份见 [run-05/source-sha256.json](../../../validation/cost-model-structural-20261108/run-05/source-sha256.json)。当前 756 项机制检查通过、2/78 池完成后停止；历史 source-map、迁移审计及旧结果只用于来源追溯。
