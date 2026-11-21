# 当前源码入口

2026-11-21，默认核心 `graph-replay-cost.v4`。当前结果以 gfx936 硬件合同重构为准，结构见[design.md](design.md)。

路径相对于 `src/cost_model_mix/`：

| 文件/目录 | 用途 |
|---|---|
| `api.py` | Predictor、读取保护、内容身份、预算和候选缓存 |
| `scoring.py`、`compiler_graph.py` | caller/ABI 与完整方案适配；默认转入新核心 |
| `core/grid_memory.py`、`models/native/buffer_ranges.py` | 设备通道工作量、冷读驻留条件与 LLVM 字节窗口 |
| `core/hardware.py` | 硬件价格、服务、容量与缓存复用 |
| `core/source.py`、`core/machine.py` | 各层事实提取 |
| `core/control.py`、`core/memory.py` | 有限 CFG/循环携带绑定；地址区域依赖 |
| `core/algebra.py` | 新依赖、资源和重复执行成本 |
| `core/plan.py` | 新完整 Graph 成本 |
| `selection.py` | 点分、物理实现前沿与严格分层选择 |
| `execution.py`、`stage_scoring.py` | 输出、会话与 stage 复用 |
| `models/ttgir/`、`models/native/` | 复用解析、Layout/地址几何、原语和机制设施；包含历史机制回归依赖 |
| `models/static_memory.py` | 源码整数 initializer、只读来源和整 launch 域次数证明 |
| `inputs.py`、`storage.py` | 无标签输入与身份 |

新验证位于 `tests/reconstruction/`，可复现工具位于 `tools/reconstruction/`；其中 `prepare_initializer_jobs.py`、`source_initializer_trace.py`、`export_static_inputs.py` 分别准备无标签构造任务、meta-only 跟踪和导出来源工件。父仓库 `third_party/hcu/backend/layout_search/{model_adapter,search,selection}.py` 适配 baseline_id、B0 路由、控制停止及结果接收。

历史模型版本和速度报告不代表本轮实现。默认路径不运行旧最终评分器，保留的原有机制测试也不等于执行了旧性能池。
