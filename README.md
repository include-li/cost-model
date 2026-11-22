# Graph Replay Layout Cost Model

当前默认核心：`graph-replay-cost.v33`（2026-11-22）。gfx936 / Wave64 的 TTGIR 回放分开处理布局 lowering、当前地址与就绪证明、发射和设备端口服务；不读取 tensor payload 或候选 ISA/LLVM，也不预测 CPU launch 开销。

**原六个 LDS 失选池仅用 TTGIR：1,019/1,019 可评分，实际返回布局 6/6 在各池最快实测均值 3% 内。** 3 个严格最快，最差 +1.17%；1,057 项检查通过，无新 GPU 测试。[整改机制](docs/bw1000-ttgir-proof-boundaries-20261122.md) · [逐池结果](validation/cost-reconstruction-ttgir-v33-20261122/evaluation/operators.csv) · [验收审计](validation/cost-reconstruction-ttgir-v33-20261122/evaluation/acceptance-audit.json) · [结构](docs/design.md)。历史全 55 池结果不是 v33 的验收。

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

默认 `Predictor` 显式调用 `src/cost_model_mix/core/plan.py`；解析、launch 绑定、硬件价格与读取保护是共用设施。`scoring.py` 是显式参考引擎，不是生产评分回退。

## 本轮复现工具

`tools/reconstruction/` 提供独立流程：准备全部 55 池的无标签输入、部署冻结快照、串行运行机制/接口检查、逐算子评分、回收收据、在预测冻结后独立评估。

`run55.py` 算子间串行、池内按私有 CPU 配额设置并行 worker，某项失败后继续下一项；`progress.json` 与 `complete.json` 保存终态。`--mode ttgir-only` 可只评分 TTGIR；`--operators` 选择定向完整池，`--input-facts` 绑定初始化证明；定向评估使用 `evaluate55.py --subset`，不生成全域准确率。证据与未完成项见交接。当前无后台队列；不得把定向评估写作全域结果。不要把原有 hard81/score60 历史性能命令当成本轮授权范围。
