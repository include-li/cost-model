# 当前实现入口与来源边界

更新：2026-11-07。当前结构见 [design.md](design.md)，验证状态见 [HANDOFF](../HANDOFF/README.md)。源码内容身份与校准身份决定评分缓存有效性，历史迁移清单不作为当前优化等价性的证明。

| 位置 | 当前职责 |
|---|---|
| `api.py` / `scoring.py` / `selection.py` | 输入验证、独立 stage/plan 评分、分层选择 |
| `execution.py` | 请求分析会话与独立输出策略 |
| `decision_facts.py` | 选择所需机器语义、假设与旧记录兼容 |
| `stage_scoring.py` / `shared_stages.py` | 完整输入闭包下的 stage memo 和 single-flight |
| `models/ttgir/analysis_context.py` | 程序级证明与版本化 frame 事实 |
| `models/ttgir/plan_reuse.py` | 复用资格、查找、模板物化及发布 |
| `models/ttgir/address_forms.py` / `runtime_geometry.py` | 不同证明域的地址形式、访存签名及 prior 证书 |
| `models/ttgir/coordinate_maps.py` | 预编译逻辑 view 坐标映射 |
| `models/ttgir/predicate_estimates.py` / `predicate_reference.py` | compiled 谓词节点、activity 和独立参考解释器 |
| `models/memory_geometry.py` | Native/TTGIR 共用的整 wave 与 phase32 几何 |
| `models/ttgir/ttgir_hardware.py` / `ttgir_model.py` | 硬件机制价格、当前执行调度与 Region 聚合 |
| `models/native/` | Native CFG、实际资源/指令、LLVM 地址及 LDS 分析 |
| 编译器 `backend/layout_search/model_worker.py` | 请求 token、单 scorer 生命周期、阶段执行与证据运输 |

`ranking_api.py` 仍是入口兼容别名。TTGIR 和 Native 保留不同数值与物理事实域，共用明确相同的基础几何及缓存基础设施。工件准备和真实性能评估继续独立于预测，不恢复旧 pair comparator。

`source-map.json`、`isa-reference-manifest.json`、`reference-test-map.json` 和旧 native 迁移审计保留历史来源意义；部分旧路径已被删除。当前正确性依据为冻结源码、现行回归、原始评分及输入身份。原生价格和机制迁移的历史字节一致性不能替代本轮结构修改的验收。
