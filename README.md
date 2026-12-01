# TTGIR Graph Replay Layout Cost Model

在 gfx936 / Wave64 上，根据 TTGIR、完整调用图和独立硬件微基准评估每个布局方案。模型不读取候选 AMDGCN、LLVM、HSACO、实测算子耗时或 tensor payload，也不编译、不运行 GPU。FlagTree 可以在选中布局之后正常生成可执行文件；这一步不参与评分。

## 使用

```python
from cost_model_ttgir.api import Predictor

with Predictor() as predictor:
    result = predictor.predict(request, output_mode="fast", jobs=8)
```

从源码目录运行（编辑安装时可用同名入口 `cost-model-ttgir`）：

```bash
PYTHONPATH=src python3 -m cost_model_ttgir predict \
  --request request.json --output prediction.json --output-mode fast -j8
```

默认加载 `configs/ttgir-ranking-v1.json`，也可显式传 `--config`。请求 `ttgir-request.v1` 给每个候选提供 `id`、`layout_identity` 和 `ttgir`（`kernels`、可选 `upper_ir`）。`read_contract` 是工件路径到 SHA-256 的直接映射。可选 `input_facts` 绑定可证的整数源码初始化；同一 storage 被写入后不再沿用该事实。

`ttgir-selection.v1` 的 `candidate_scores` 直接按候选 ID 索引，`ranking` 给出同一评分域内的分数档位。没有有效可比证据时，不造出赢家。只在分数精确相等时并列，再按稳定布局身份选一个执行代表。`fast` 保留分数、状态和结论，`evidence` 展开证据；两者使用同一个评分器。

不传 `jobs` 时串行。显式正整数 `jobs` 启用有界 CPU Worker，结果按候选顺序提交；必需候选执行失败或超时则返回 `execution_status: incomplete`，不从剩余候选选赢家。默认单候选预算 180 秒，也受显式分析上限和搜索时限约束。用 `with` 或 `close()` 回收 Worker。

[模型结构](docs/design.md) · [输出形式](docs/runtime-output-modes.md) · [术语](GLOSSARY.md)。保留只用于 TTGIR 测试与机制比较的参考评分器，生产入口不回退到它。`ranking_version` 标识计价模型，`code_hash`、`calibration_identity` 标识具体评分源码和硬件证据。

## 验证

`tools/run_tests.sh LOG_DIR` 在智源运行 CPU 测试，逐组记录退出状态。`tools/reconstruction/prepare55.py` 可从冻结编译产物导出无标签 TTGIR 请求；`run55.py` 独立评分，`evaluate55.py` 在评分结束后读取实测标签。B0 只在独立评估清单标注，不进入评分请求。`data/prepared/reference/primitive` 中的指令探针、原始汇编和摘要证明是硬件计价材料，不是候选机器码或第二个评分器。
