# cost-model-mix

当前实现为 `ttgir-bw1000-bounded-selection-v53`（状态更新：2026-11-09）。修正 layout codomain、访存 opcode/条件、严格 FP32 divide 和阶段传递；使用固定 SSA/原语模型包络细化重叠前沿，保留条件推断义务。同源循环双层未知迭代例外保持。

最新固定九池三轮已全部到终态：**775 项机制检查通过，最终 8 返回/1 timeout，性能误判未全部解决**。严格 Top-1 3/9、3%/5%近优4/9、5/9，与原结果相同；判断累计881.624→3265.079秒。状态见 [HANDOFF](HANDOFF/README.md)，逐项原因和全部退化见[完整报告](../reports/ttgir-bw1000-20261109/REPORT.md)。没有恢复旧78池或进行新GPU测速。

## FlagTree 源码子模块

历史源码集成基准为 `2821c1fc2c9e52bdb26ed53c51fcd9ad5d9b832a`；当前实现与验证以 HANDOFF 为准。父编译器通过 Git submodule 使用同一份源码，不新增模型安装包或打包流程。

- 独立使用：在本目录运行原有 `PYTHONPATH=src python3 -m cost_model_mix ...`，支持 mix/ttgir-only/isa-only。
- 编译器和独立 API 从子模块源码使用同一 Predictor；适配层负责真实 compiler graph 输入、请求生命周期和进程边界。
- 校准及原始证明保留在 `data/`，默认配置用相对路径 `data/microbench/gfx936-zhiyuan-20261026`（旧 `gfx936` 保留）；无需原模型目录或原 microbench 目录。
- 修改后验证源码和内容身份；Git 提交及父仓库 gitlink 更新须用户明确授权。内容身份自动计算，不生成绑定文件；活动进程使用固定快照，修改后重启。
- 未授权不推送远端。保留原始来源与许可；冻结测试输入不是在线模型资源。

海光 gfx936 上的原生多 Layout 独立评分与分层选优。当前只有 **native-ranking.v1**：TTGIR 优先、必要时 ISA；不恢复旧双 Layout 比较器或 reference 模式。`runtime_analysis` 控制结构范围和同源双层未知迭代例外；普通未知数据没有概率参数，backend 歧义不会因此跳过 ISA。

## 输出模式与分析预算

`output_mode="fast" / "evidence"` 使用同一模型、定价和决策事实，输出策略与请求分析会话独立。自动编译器搜索默认 fast，独立 API/CLI 默认 evidence 兼容旧调用。TTGIR 默认180秒；可显式覆盖，超时/执行错误不做否定缓存。

使用、缓存/取消边界及无损 stage-DAG 证据读取见 [运行与输出模式](docs/runtime-output-modes.md)。下方 2026-10-30 的数字保留为带日期的历史结果，当前 v53 的验证状态以 [HANDOFF](HANDOFF/README.md) 为准。

## 历史交付：2026-10-30

2026-10-30 已完成首次选优提速：真实 26/32/60/108 候选池，同机单查询顺序 CPU，端到端观测 **4.47×–21.89×**，六池选择均不变。真实 60 候选由 **1631.537 s → 74.533 s**；108 候选 **186.685 s → 39.733 s**。这是常驻通用模型/校准面对新候选集的首次查询，不是热缓存重复查询或 GPU kernel 提速。

新完整 hard81 live Mix 为 **88.4115% macro 全池 3% 近优成功率 / 100% 返回率**，保存版为 89.0243% / 100%：下降 0.6127 个百分点、相对 0.6883%。P95 损失改善、最大损失不变，满足本轮合同但不是零退化，原 90% 目标仍未达到。补充大池旧/新均 3/6 近优，不能将 hard81 的小池指标当作大池准确率。

- 最新状态与有效约束：[HANDOFF/README.md](HANDOFF/README.md)。
- 完整速度、精度、关系审计及局限：[实现与验收报告](docs/selection-latency-optimization-20261030.md)。
- 机器汇总：`validation/selection-latency-20261030.json`。
- 560 项测试通过；377 组新 live 评分完成，主评估 364 组；hard81-new 的 GLU 12 实例单独比较（仅 3 个非重复双候选，不宣称全量 826）。

原保存版 `native-ranking-v1-20261026-89p0243` 与 checkpoint/原测量继续不可变；本轮源码有自己的 code hash，不冒用归档身份。

## 使用

模型与校准宜常驻，工件需提前准备。支持一个或任意 k 个不同候选，没有 60/108 上限。

```python
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json

predictor = Predictor(read_json("configs/native-ranking-v1.json")["prediction"])
result = predictor.predict(read_json(request_path), mode="mix", output_mode="fast")
```

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST.json \
  --output NEW_OUTPUT.json --mode mix --output-mode fast
```

- 模式仅 `mix`、`isa-only`、`ttgir-only`。
- `diagnostics="minimal"` / `--diagnostics minimal` 保留分数/状态/见证、晋级/淘汰、部分序、工件/代码/校准身份及近似披露；默认 `full` 保持兼容。它是输出级别，不是第二模型。
- `ranking_api.RankingPredictor` 是同一个 Predictor 的别名；原模块命令仍可用。
- 不再有 `--selection-strategy`、`--policy`、`predict(..., strategy)`；旧配置明确拒绝，不恢复兼容分支。
- `selection_strategy=independent-score` / `independent_score_policy=native-ranking` 是固定身份字段，不是开关。

## 模型与提速边界

每候选独立计算同实例可比的原生排序分，依据独立原语价格、依赖、地址、布局和资源。已实例化 launch 使用共享的有限驻留 CTA 资源日历，区分依赖尾部、资源服务和驻留释放；`tail+(L-1)*service` 仅保留在没有有限 grid_shape 的上下文分支中。未知谓词、地址和 bank 相位保留显式范围，迭代估算受同源双层证明约束。模型不承诺准确绝对 elapsed time，不加入算子特例或标签拟合。

实现保留源程序适用性前置检查、编译/逻辑事实复用、GF(2) 所有权编译、依赖配方与视图证明、条件受限的 VMEM 平移复用、ISA 按需数据/控制解释及校准查询索引。循环证明按需读取 CFG block，编译身份查询只读取 metadata；native CFG 使用 immediate-dominator 树和精确区间查询，避免物化全祖先集合。未证明的情形保留完整分析；时钟/内存 epoch 重新绑定，不复制跨 Layout 完整调度结果，不以上层资源估计替代后端事实。

两层分数不混排，未知不当持平，正常情况下不为全池补 ISA。缺工件/价格、非法成本、未展开调用图仍拒绝；超时/执行失败不伪装成模型证据。读取仅限声明且 hash 绑定的工件闭包，不读 timing/winner/gap。原始标签只由数据准备与独立评估读取。

## 代码与复现

| 路径 | 职责 |
|---|---|
| `api.py` / `scoring.py` | 唯一预测器、闭包保护、单候选成本 |
| `models/ttgir/{preflight,expression_reuse,geometry_reuse}.py` | 适用性证明与纯事实/机制复用 |
| `models/ttgir/{linear_layout,ttgir_packets}.py` | 精确所有权与可重绑定依赖 |
| `iterations.py` | 在两层独立读取保护下核查同源循环与迭代例外权限 |
| `models/{grid_domain,predicate_support,resources,memory_service,stream_cost}.py` | Launch 类、谓词可行性、资源、带宽与有限驻留阶段模型 |
| `models/native/{cfg,scheduling}.py` | 支配树、CFG 物理状态传递与分支支配合并 |
| `models/native/` | ISA/LLVM/原生 LDS 解析、几何、校准与资源机制 |
| `selection.py` | 层内选优、晋级、部分排名 |
| `evidence.py` | 精简可审计输出 |
| `benchmark/` | 中性工件准备、独立真值/选优/关系评估 |

```bash
# 串行执行各套测试，单项失败不阻断后项；完整日志/退出码。
bash tools/run_tests.sh NEW_LOG_DIRECTORY

# 独立首次查询测速；不要复用已有输出目录。
PYTHONPATH=src python3 tools/benchmark_first_selection.py \
  --pool data/prepared/pools/random-layout-cache108-latency-v1/manifest.json \
  --output NEW_BENCHMARK_DIRECTORY
```

当前冻结快照、已通过检查及停止状态见 [交接索引](HANDOFF/README.md)。本轮没有完成完整质量回归及最终审计，不自动执行上面的测试示例。历史迁移 JSON、旧报告和源码快照只作溯源。
