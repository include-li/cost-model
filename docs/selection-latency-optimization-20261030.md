# 多 Layout 首次选优：实现与验收报告

日期：2026-10-30。工作目录：`/home/li/dcu/cost-model-mix`。

## 结论

本轮已完成面向同一算子、同一实例数十个新 Layout 的 CPU 选优提速；另验证了真实 108 候选与 API 137 候选能力。六组独立首次选优观测为 **4.47×–21.89×**，几何平均 **6.34×**。没有增加单次查询的 CPU 并行资源，没有修改独立硬件原语价格、资源/依赖/流式公式，也没有拟合算子标签或引入经验权重。

质量并非“所有来源完全不变”：六个大池选择完全一致；hard81 新完整 live 回归的 macro 3% 近优成功率从 **89.0243%** 到 **88.4115%**，下降 **0.6127 个百分点 / 相对 0.6883%**。返回率 100%，P95/最大误选损失均满足不退化约束。满足已确认的最终 Mix 相对 5% 底线，但没有达到严格零成功率损失，也尚未达到原 90% 目标。

这里的“提速”是可复核观测，不是已证明达到所有程序/硬件上的全局最优或延迟下界。

## 公平测速边界

- 同一台本地 CPU 机器，单查询顺序执行，`OMP_NUM_THREADS=1`；不并行给候选评分。
- 模型/通用校准初始化单列，主测已常驻模型面对新候选集合的首次查询。
- 每组新建 Predictor，清除跨组所有权/交换模板 LRU；没有 ISA-only 预热 Mix，没有预存候选分数。
- 计时包括请求读取及 SHA 校验、请求验证、候选闭包必要读取/hash、全部事实构建/分析、选优及最小 JSON 返回。
- 完整诊断仍在分析时构建，额外详细 JSON 序列化/写盘另报；不将其收益冒充核心分析加速。
- 工件生成不计入模型查询。无新的 GPU 性能计时；沿用原验收测量。
- 每池是一次独立观测，不能据此编造查询延迟 P95/置信区间；这不同于下面按全池统计的误选损失 P95。

| 算子 / 规模实例 | 候选数 | 原实现 | 优化实现 | 倍率 |
|---|---:|---:|---:|---:|
| gluon_rowwise_center / 1024×1024 | 60 | 1631.537 s | 74.533 s | 21.89× |
| combine_topk_swa_indices / bench_2 | 32 | 84.842 s | 15.236 s | 5.57× |
| combine_topk_swa_indices / test_a | 26 | 41.485 s | 9.291 s | 4.47× |
| reshape_and_cache / s0-float16 | 32 | 58.359 s | 12.050 s | 4.84× |
| reshape_and_cache / s1-float32 | 32 | 101.600 s | 19.331 s | 5.26× |
| reshape_and_cache / s0-float16 | 108 | 186.685 s | 39.733 s | 4.70× |

`reshape_and_cache/s0-float16` 的 32/108 是同一实例不同候选池，不冒称新增规模。六池所有共同可评分项的数值、可比域及后端见证一致，已有层内关系未出现方向反转。源码/校准初始化和详细输出耗时见各 `summary.json`，不是上表主指标。

## 实现：减少实际工作，而非只压缩输出

1. **源程序适用性前置检查**（`models/ttgir/preflight.py`）：在 typed liveness/坐标枚举前检查现有调度器必然保留的未实例化循环/可达 CFG 环。复用与调度器相同的 CFG 发现逻辑，遵守已知假分支、零次循环、后续 SCF 绑定和原有 `1e-9` 未知工作分辨率。未知分支表示模型分析两侧，不宣称硬件两侧都执行。无法快速证明时退回完整分析；不吞执行超时。
2. **编译期事实复用**（`expression_reuse.py`、`ttgir_hardware.py`、`ttgir_ir.py`）：同程序资源分析、代表点与后端见证共享纯编译事实；同 UID/类型/SSA/属性/控制结构的候选可共享逻辑坐标表达式事实。寄存器所有权和布局相关 CSE 仍各自分析；MemDesc 绑定完整布局定义；携带值/循环近似不跨上下文复用。
3. **GF(2) 所有权编译**（`linear_layout.py`）：按输入轴分解 XOR 映射，小的完整硬件坐标域编译成有界精确表；大域保留原稀疏计算。逆解、free-bit 与所有权规则不变，不做抽样猜测。
4. **依赖配方与视图所有权证明**（`ttgir_packets.py`）：同所有权映射及已证明 GF(2) 仿射视图可消去重复 lane/warp 枚举；保存端点/别名拓扑，不缓存 ready/内存状态。当前外部 SSA、wave/issue 时钟、控制、内存 epoch 重新绑定，未证明的情况保留完整枚举。
5. **机制摘要与精确 VMEM 平移复用**（`geometry_reuse.py`）：分离不受实例影响的机制与依赖地址/掩码的机制；只有坐标仿射、全域掩码可证、64-byte 对齐平移等条件成立才复用 VMEM 几何，并重新绑定绝对 offset。LDS、原子、动态绑定/epoch 或证据不足不使用该平移路径。调度仍重跑。
6. **ISA 按需 SSA 解释**（`models/native/geometry.py`）：数据地址与保守控制语义分开做后向依赖；只有 LDS 数据结果确实影响地址时才追踪共享 payload。所有真实访存与 debug 执行作用域仍记录，所有 native 指令仍定价/调度，没有删除硬件工作。uniform 值压缩以证明相等为前提；多 LLVM 函数保守回退。
7. **原生 LDS 稀疏抽象状态**（`native_lds.py`）：没有可覆盖的 LDS 访问就不计算无用 CFG 地址不动点；unknown 写到 unknown 的稀疏状态不重新枚举每个 lane，不改变已知寄存器/EXEC 语义。
8. **固定校准查询与精确符号表示缓存**（`calibration_lookup.py`）：只索引已 hash 绑定的不可变原语表，保持行顺序与新列表语义；符号缓存保留旧名称、SHA 与精确 repr，不改变未知地址分组或 LDS bank 先验。
9. **精简可审计输出**（`evidence.py`）：新增 `diagnostics="minimal"` 与 CLI 选项，保留分数/状态/见证、晋级/淘汰、层内次序、工件与校准身份及近似披露。默认 `full` 向后兼容。没有另一个模型或策略开关。

未声称已经完成跨 TTGIR→ISA 的任意分析对象直接传递，也没有加入经验 top-k/有损候选淘汰或完整两两预测器。

## hard81 完整 live 质量

377 个 ready 组均实际完成 Mix，任务退出码全为 0；主评估仍是相同 364 组、34 个算子。

| 指标 | 保存版 | 本轮 |
|---|---:|---:|
| macro 全池 3% 近优成功率 | 89.0243% | 88.4115% |
| macro 返回率 | 100% | 100% |
| P95 选优相对损失 | 16.7561% | 16.5681% |
| 最大选优相对损失 | 36.9325% | 36.9325% |
| 平均选优相对损失 | 1.6689% | 1.6410% |

仅两组选择改变：`fused_q_kv_rmsnorm` 一组由正确变为 6.5892% 损失，该算子成功率 3/4→2/4；`add_rms_norm` 一组从 16.7561% 损失变为最优。前者是原先 TTGIR 超时、现在完整评分后进入 TTGIR 决策，不是标签拟合或价格变更。不能把“共同有效分数相同”误写成所有最终选择不变。

原控制器在评分后因旧评估器只接受完整校准字典而报错；已兼容精简身份。精简身份与原完整字典的规范 SHA 完全相同，重新评估原 377 份预测，未改预测、基线或工件。恢复凭据 `evaluation-recovery.json` 证明源码/资产及所有预测 hash 未变。这是真实完整 live 评分后的评估恢复，不是选择重放冒充新评分。

## 新来源与真实大池质量边界

- `hard81-new` 接入 accepted GLU 的 12 个实际实例，含源码/实际执行 driver 快照/编译工件/两轮各 50 样本身份链；其中 9 组两版实际语义及 native 指令/资源重复，单候选单列，另 3 组为真实双候选。两版同池近优成功率均为 100%，不冒称已覆盖全部 826 cases。
- 六个大池旧/新均 **3/6** 命中 3% 近优，macro 为 **38.8889%**。这维持原模型水平，不等于大池准确率为 89% 或每次都选中实测最优；最大补充池损失仍约 10.2054%。不同来源不混合以掩盖退化。
- `random-layout` 新补 236 份下降工件（原四池 128 + 扩展 108）。官方编译器指纹相同，TTGIR 仅归一化源位置文件名后匹配原验收 IR；真值来自原测量，不能称为本轮新 GPU 实测或原 ISA 逐字节重放。

## 关系质量独立审计

主关系集合是差距 >3% 且直接样本范围分离的关系；这是观测证据，不是制造 95% 置信区间。小差距/仅点估计另列。按层/可比域计算关系与离线传递闭包，不跨层混分，不恢复线上 O(k²) 预测。最佳/近优候选误淘汰/保留名单均保留在完整审计 JSON。

| 池 | 关系层 | 已判方向正确率 | 关系覆盖率 |
|---|---|---:|---:|
| gluon_rowwise_center / 1024×1024 / k=60 | ttgir | 90.11% → 92.78% | 12.62% → 19.21% |
| combine_topk_swa_indices / bench_2 / k=32 | isa | 87.68% → 87.68% | 100.00% → 100.00% |
| combine_topk_swa_indices / test_a / k=26 | isa | 63.01% → 63.01% | 100.00% → 100.00% |
| reshape_and_cache / s0-float16 / k=32 | ttgir | 75.36% → 75.36% | 99.76% → 99.76% |
| reshape_and_cache / s1-float32 / k=32 | ttgir | 80.67% → 80.67% | 100.00% → 100.00% |
| reshape_and_cache / s0-float16 / k=108 | ttgir | 72.77% → 72.77% | 99.57% → 99.57% |

中心化池原 ISA 覆盖很小的关系在新路由中不再请求，不混入 TTGIR 准确率。既有层内关系没有反向，新增可判范围单列；关系独立数值验收门槛没有暗自套用最终 Mix 的相对 5%。

## 使用与复现

```python
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json
predictor = Predictor(read_json("configs/native-ranking-v1.json")["prediction"])
result = predictor.predict(read_json(request_path), mode="mix", diagnostics="minimal")
```

```bash
PYTHONPATH=src python3 -m cost_model_mix predict \
  --config configs/native-ranking-v1.json --request REQUEST.json \
  --output NEW_OUTPUT.json --mode mix --diagnostics minimal
```

完整诊断用 `diagnostics="full"`。冷启动与重复热查询不冒充本轮首次查询加速。

- 最新机器汇总：`validation/selection-latency-20261030.json`。
- 560 项测试通过：unit 147 / integration 8 / native 92 / TTGIR 313；日志 `experiments/latency-20261030/tests-evaluator-fixed/`。
- 性能/关系：`experiments/latency-20261030/release-large-audit.json`。
- hard81：`predictions/latency-20261030-hard81-mix-final/evaluation/metrics.json` 与 `evaluation-recovery.json`。
- 新来源：`experiments/latency-20261030/release-hard81-new-audit.json`。
- live 数值源码快照：`experiments/latency-20261030/release-final/src/`，code hash `0425e1531af7b631b278bd3fd792a8efbc72146654518bac0cbfda9c6e43252a`。
- 当前源码仅评估器兼容修改与上述快照不同；所有预测实现文件相同。当前 package hash `850670501818249b1f8711ddf2270af2fac8eb7c606b42107c1cc85f0cd7fded`，不伪称同一个完整源码身份。
- 中途未完成的旧版本实验/被终止回归仅作调试工件，不能代替以上正式结果。

## 仍然存在的限制

原生排序分不是精确完整 elapsed time；原有循环/CFG、cache scene 和资源估计近似保持披露。若干大型旧编译工件仍可能需要分钟级 ISA 分析，完整语料回归可达小时级；并非每个算子都达到表中最大倍率。部分大型分析进程可达数 GiB，不能把有界条目缓存等同于严格字节内存上限。以上均不通过删除困难候选或真值来隐藏。
