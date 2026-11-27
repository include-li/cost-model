# Graph Replay Layout Cost Model

生产入口 `Predictor → core.plan.score_plan`，协议版本见结果的 `ranking_version`。gfx936 / Wave64 的 TTGIR 回放分开处理布局 lowering、地址与就绪证明、SIMD 发射、CU 驻留与设备端口服务。TTGIR 不读取 tensor payload 或候选 ISA/LLVM，也不预测 CPU launch 开销。

当前实现和验收范围见 [交接](HANDOFF/README.md)。GPU3 独立校准继续用于原语价格；原六个 LDS 池的 6/6 是 [v34 的冻结结果](docs/bw1000-gpu3-integration-20261122.md)。各版本结果按对应快照报告。[模型结构](docs/design.md)

`code_hash` 标识评分源码，`calibration_identity` 标识读取的硬件数据。v133 等实验名标识冻结验收批次。参考评分器保留在 `scoring.py` 和 `models/ttgir/ttgir_model.py`。

每个 Predictor 由一个调用者串行使用。不传 `jobs` 时沿用串行入口：带超时的调用在进程主线程执行，候选结果最多缓存 64 项，每项最多 1 MiB。TTGIR 解析按有序工件路径和字节摘要复用，最多 64 个 Program，资源证明随 Program 淘汰。

## 使用

公开 Predictor、批量回调及结果协议保持兼容。配置文件名和 `native-ranking` 协议字段是兼容名称，实际版本由 `ranking_version`、模型代码和硬件数据身份标识。

```python
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

with Predictor(prediction_config()) as predictor:
    result = predictor.predict(request, mode='ttgir-only', output_mode='fast', jobs=8)
```

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST.json \
  --output OUTPUT.json --mode ttgir-only --output-mode fast -j8
```

`-j8`、`-j 8`、`--jobs 8` 等价，只接受正整数，且只用于 `ttgir-only`。每项任务评分一个候选的完整调用计划；实际并发不会超过候选数或 CPU／内存准入上限。Worker 可以乱序算完，选择器仍按原顺序取分。同分与缺证按原合同处理，不调用 ISA；若所需候选超时、工件损坏或 Worker 重试后仍失败，则返回 `execution_status: incomplete`，不从剩余候选中选赢家。常驻 Worker 由 Predictor 持有，退出 `with` 或调用 `close()` 会回收。

编译及项目测试在智源私有环境运行，本地用于编辑和数据整理。输入工件必须提前准备并经哈希绑定；预测不自动编译或运行 GPU。

## 选择合同

- 对含 ownership-sensitive collective/layout conversion 的池完整 ISA 精化；其他池的 TTGIR 前沿保留全局最低、各物理实现 cohort 最低、不可评分候选及显式 B0。没有经验 top-k 或 B0 分数优惠。
- ISA 只比较有效 ISA 分数。部分失败不阻止选择有效子集；全部失败则无模型赢家。`layer_choices` 记录层独立的稳定代表；只有完整求分请求才能算该层独立的全池结果。
- 精确相等才并列，最终按稳定 Layout 身份选择执行代表。两层不混排，身份不进入成本。
- 有限未知分支使用可达路径成本包络，不猜概率；未证明有限次数的数据依赖重复仍结束整个算子判断。数据依赖掩码/gather 按已推导约束计价。
- fast/evidence 共用评分和决策，fast 也保留全部候选的紧凑分数、状态和原因。未评分不填零。

可选 `input_facts` 工件可提供源码可证明的整数初始化事实；须经来源哈希、ABI 和完整图只读绑定，不接受直接塞入 instance 的常量 buffer。meta-only 构造不读取 tensor payload，实际 load 仍计入成本。

默认 `Predictor` 显式调用 `src/cost_model_mix/core/plan.py`；解析、launch 绑定、硬件价格与读取保护是共用设施。`scoring.py` 是显式参考引擎，不是生产评分回退。

## 本轮复现工具

`tools/reconstruction/` 提供独立流程：准备全部 55 池的无标签输入、部署冻结快照、串行运行机制/接口检查、逐算子评分、回收收据、在预测冻结后独立评估。

`run55.py` 算子间串行，某项失败后继续下一项；`progress.json` 与 `complete.json` 保存终态。`--mode ttgir-only --jobs N` 使用同一套 TTGIR 执行器，`--compact-ttgir` 仍控制紧凑评分。`--operators` 选择定向完整池，`--input-facts` 绑定初始化证明；定向评估用 `evaluate55.py --subset`，不生成全域准确率。
