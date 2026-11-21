# Graph Replay Layout Cost Model

当前默认核心：`graph-replay-cost.v5`，2026-11-21。模型以 gfx936 / Wave64 硬件合同、单指令 primitive 价格和分作用域事件回放为基础；不预测 CPU launch 开销，不读取 tensor payload 或算子性能标签。

**v4 全局访存三池复验命中 1/3**。conv2d、cp_gather_indexer_k_quant_cache、megamoe 分别超最优 1.19%、24.75%、26.43%。970 项检查通过。完整 55 池基线对应上一版本。详见[硬件依据、逐项判断与复验](docs/full55-returned-layout-misses-7c3ed97.md)。v5 接入独立实测并完成 [BW1000 覆盖与缺口审计](docs/bw1000-supplement-calibration-20261121.md)，尚无同版本全池质量结果。

[分层验收](docs/reduction-physical-replay-20261119.md) · [当前交接](HANDOFF/README.md) · [结构](docs/design.md) · [输出与运行](docs/runtime-output-modes.md)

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

- 对含 ownership-sensitive collective/layout conversion 的池完整 ISA 精化；其他池的 TTGIR 前沿保留全局最低、各物理实现 cohort 最低、不可评分候选及显式 B0。没有经验 top-k 或 B0 分数优惠。
- ISA 只比较有效 ISA 分数。部分失败不阻止选择有效子集；全部失败则无模型赢家。`layer_choices` 记录层独立的稳定代表；只有完整求分请求才能算该层独立的全池结果。
- 精确相等才并列，最终按稳定 Layout 身份选择执行代表。两层不混排，身份不进入成本。
- 有限未知分支使用可达路径成本包络，不猜概率；未证明有限次数的数据依赖重复仍结束整个算子判断。数据依赖掩码/gather 按已推导约束计价。
- fast/evidence 共用评分和决策，fast 也保留全部候选的紧凑分数、状态和原因。未评分不填零。

可选 `input_facts` 工件可提供源码可证明的整数初始化事实；须经来源哈希、ABI 和完整图只读绑定，不接受直接塞入 instance 的常量 buffer。meta-only 构造不读取 tensor payload，实际 load 仍计入成本。

新核心在 `src/cost_model_mix/core/`；布局/地址解析、独立硬件表、输入读取保护和会话设施继续复用。默认路径没有调用旧最终评分器；旧机制代码仍供底层设施和历史机制回归使用，旧质量报告不代表当前模型结果。

## 本轮复现工具

`tools/reconstruction/` 提供独立流程：准备全部 55 池的无标签输入、部署冻结快照、串行运行机制/接口检查、逐算子评分、回收收据、在预测冻结后独立评估。

`run55.py` 算子间串行、池内按私有 CPU 配额设置并行 worker，某项失败后继续下一项；`progress.json` 与 `complete.json` 保存终态。`--operators` 选择定向完整池，`--input-facts` 绑定初始化证明；定向评估使用 `evaluate55.py --subset`，不生成全域准确率。证据与未完成项见交接。当前无后台队列；不得把定向评估写作全域结果。不要把原有 hard81/score60 历史性能命令当成本轮授权范围。
