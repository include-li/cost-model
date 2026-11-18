# 预测、输出与运行边界

2026-11-18，默认核心 `graph-replay-cost.v2`。已按用户要求停止，当前结果见[进展报告](reconstruction-progress-20261118.md)，无最新版本全 55 验收。

```python
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

predictor = Predictor(prediction_config())
result = predictor.predict(request, mode='mix', output_mode='fast')
```

`mix` 为 TTGIR 优先、必要时 ISA 精化；`ttgir-only`、`isa-only` 保留独立 API 模式。直接 API 默认 evidence，编译器自动搜索默认 fast。

`fast` 与 `evidence` 使用相同评分与选择逻辑。两种模式都发布 `candidate_scores`，按 TTGIR/ISA 分列；fast 只保留紧凑数值、状态、原因和必要身份，evidence 进一步保留阶段、资源、物理工作和价格来源。`selected_score` 是 fast 接收器的兼容入口，不代替完整候选记录。`calibration_identity`、代码和配置哈希保留。

只有精确相等的有效点分才并列。mix 的精化前沿保留全局最低、每个物理实现 cohort 最低、未知候选和显式 baseline_id；没有 B0 分数优惠。ISA 部分失败时保留失败原因，选择有效子集；全部失败无模型赢家。未证明有限次数的数据依赖重复通过 `operator_stop` 结束请求；有限未知分支用路径包络，不再一律停止。编译器回退 B0 明确作为回退，不能写成模型成功。

请求可选 `input_facts` 指向声明在读取闭包中的 source-initializer 工件；必须包含完整来源和 ABI 绑定，不能直接传 `instance.constant_arguments` / `source_constant_buffers`。该事实参与缓存身份，实际 load 仍计价；不读取 tensor payload 或算子时间。

配置文件继续名为 `configs/native-ranking-v1.json`。`numeric_resolution=0`，未知迭代回退关闭；历史 `native-ranking` 字段是接口兼容名称。新核心不使用旧 runtime-estimate/witness 标签决定晋级。

请求内会话共享纯机制事实；候选和 stage 缓存绑定完整文件闭包及实际内容、输入、模型和硬件身份。输出模式也在缓存条件中。超时和执行失败不缓存为确定负面结论。源文件或硬件数据变化后重新启动模型进程。

评分流程每池最多 8 个 CPU worker，各候选每层预算 180 秒，算子间串行，单项失败继续。`run55.py --operators …` 处理定向完整池，`--input-facts …` 可绑定初始化工件目录；定向评估须用 `evaluate55.py --subset`，全 55 指标保留 null。完整验收必须全部 55 终态。预测冻结后评估才读取原始结果，并校验样本及身份。本轮没有新 GPU 计时，当前没有运行队列。

证据为 `validation/cost-reconstruction-rN/evidence/campaign/<operator>/score-details.json.gz`，快速结果为同目录 `prediction.json`；各算子最新被测快照见进展报告。r26 仅有 `check-evidence/`，尚无 campaign。部分 fast 运行没有构建完整逐操作 geometry；此文件保留当次实际生成的阶段和资源信息，不能称为完整 evidence-mode 的替代品。停止后没有为报告重新评分候选。
