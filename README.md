# Graph Replay Layout Cost Model

当前默认核心：`graph-replay-cost.v2`，2026-11-18。对同一实例的完整 Layout 方案独立计价，成本越小越优。只针对 gfx936 / Wave64 的串行 Graph Replay；不预测 CPU launch 开销，不读取 tensor payload 或算子性能标签。

**已按用户要求停止，目标未完成，无后台评分队列。** 最新 r26 的 930 项机制/接口检查通过，尚未做算子池测试；此前定向完整池在各自快照上有 5 项近优，也有明显误选和分析异常。当前没有 v2 同一最新版本的全 55 结果，不能拼接不同版本或缩小分母。用户目标是全部 55 中至少 50 项进入最优 3% 内；r7/v1 的 16/55 只是旧完整基线。

[最新进展与停止报告](docs/reconstruction-progress-20261118.md) · [最新交接](HANDOFF/README.md) · [结构](docs/design.md) · [输出与运行](docs/runtime-output-modes.md)

## 使用

公开 Predictor、批量回调及结果协议保持兼容。配置文件名和 `native-ranking` 协议字段是兼容名称，实际版本由 `ranking_version`、模型代码和硬件数据身份标识。

```python
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

predictor = Predictor(prediction_config())
result = predictor.predict(request, mode='mix', output_mode='fast')
```

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST.json \
  --output OUTPUT.json --mode mix --output-mode fast
```

编译及项目测试在智源私有环境运行，本地用于编辑和数据整理。输入工件必须提前准备并经哈希绑定；预测不自动编译或运行 GPU。

## 选择合同

- TTGIR 前沿保留全局最低分、各物理实现 cohort 最低分、不可评分候选及请求明确绑定的 B0；只有前沿仅一个有效候选且无未知时才直接返回，否则进入 ISA。没有经验 top-k 或 B0 分数优惠。
- ISA 只比较有效 ISA 分数。部分失败不阻止选择有效子集；全部失败则无模型赢家，不恢复 TTGIR 代表或补晋级后继层。
- 精确相等才并列，最终按稳定 Layout 身份选择执行代表。两层不混排，身份不进入成本。
- 有限未知分支使用可达路径成本包络，不猜概率；未证明有限次数的数据依赖重复仍结束整个算子判断。数据依赖掩码/gather 按已推导约束计价。
- fast/evidence 共用评分和决策，fast 也保留全部候选的紧凑分数、状态和原因。未评分不填零。

可选 `input_facts` 工件可提供源码可证明的整数初始化事实；须经来源哈希、ABI 和完整图只读绑定，不接受直接塞入 instance 的常量 buffer。meta-only 构造不读取 tensor payload，实际 load 仍计入成本。

新核心在 `src/cost_model_mix/core/`；布局/地址解析、独立硬件表、输入读取保护和会话设施继续复用。默认路径没有调用旧最终评分器；旧机制代码仍供底层设施和历史机制回归使用，旧质量报告不代表当前模型结果。

## 本轮复现工具

`tools/reconstruction/` 提供独立流程：准备全部 55 池的无标签输入、部署冻结快照、串行运行机制/接口检查、逐算子评分、回收收据、在预测冻结后独立评估。

`run55.py` 算子间串行、池内 8 个 CPU worker，某项失败后继续下一项；`progress.json` 与 `complete.json` 保存终态。`--operators` 选择定向完整池，`--input-facts` 绑定初始化证明；定向评估使用 `evaluate55.py --subset`，不生成全域准确率。证据与未完成项见交接。当前已停止，不自动启动后续验证。不要把原有 hard81/score60 历史性能命令当成本轮授权范围。
