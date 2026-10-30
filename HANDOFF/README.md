# cost-model-mix 当前交接：多 Layout 首次选优提速

更新：2026-10-30。当前用户任务已完成实现、真实大候选池测速和质量验收；不是只完成需求讨论。保留原生多候选独立评分机制，未恢复旧双 Layout 模型/策略。

## 阅读入口

1. `requirements.md`：当前有效任务边界、质量/证据约束及设备授权。
2. `../docs/selection-latency-optimization-20261030.md`：本轮完整实现/测量/精度报告及复现入口。
3. `adr/0011-staged-refinement-and-provenance-reuse.md`：已接受方向及当前实现边界。
4. `GLOSSARY.md`：领域术语。`layout-selection-latency-discussion.md` 只保留收敛结论入口，不再维护过时的待确认访谈过程。

## 当前结果

同机/单查询顺序 CPU，常驻通用模型/校准，对未预存评分的新候选池进行首次选优；必要读取/hash、验证、分析、选择和最小 JSON 返回计时，编译/初始化和详细序列化单列。

| 真实池 | k | 原实现 | 本轮 | 倍率 |
|---|---:|---:|---:|---:|
| rowwise_center 1024×1024 | 60 | 1631.537 s | 74.533 s | 21.89× |
| combine_topk_swa_indices / bench_2 | 32 | 84.842 s | 15.236 s | 5.57× |
| combine_topk_swa_indices / test_a | 26 | 41.485 s | 9.291 s | 4.47× |
| reshape_and_cache / s0-float16 | 32 | 58.359 s | 12.050 s | 4.84× |
| reshape_and_cache / s1-float32 | 32 | 101.600 s | 19.331 s | 5.26× |
| reshape_and_cache / s0-float16 扩展池 | 108 | 186.685 s | 39.733 s | 4.70× |

六池选择完全相同、共同可评分项的数值/见证一致、已有层内关系无反向；几何平均 6.34×。108 是真实完整工件/测量池，另有 137 候选接口测试；不是设置 108 或 60 上限。每池一次观测，不编造查询延迟 P95。

### 准确率与重要限制

- **hard81 新完整 live Mix：377/377 组实际完成，主评估 364 组/34 算子。** macro 全池 3% 近优成功率 **89.0243% → 88.4115%**，下降 **0.6127 个百分点 / 相对 0.6883%**；返回率 100%。满足约定相对 5% 底线，但不是零准确率损失，也未达到原 90% 目标。
- P95 选优损失 **16.7561% → 16.5681%**，最大损失 **36.9325% 不变**。仅两组选择改变：fused_q_kv_rmsnorm 一组退化，该算子成功率 3/4→2/4；add_rms_norm 一组改善。不能将“大池选择不变”泛化为全语料选择不变。
- **hard81-new 已接入 accepted GLU 12 实例**：9 组实际重复形成单候选、3 组为真正双候选；两版成功率均 100%。不冒称覆盖全部 826 cases。
- 六个补充大池旧/新均 3/6 达到 3% 近优；此项保留原模型水平，不等于大池本来就有 89% 或每次选到实测最优。独立关系精度/覆盖/误淘汰见报告与完整 JSON，不只验 top1。
- 原生分数不是完整绝对耗时；大型旧工件仍可能分钟级分析，进程可能数 GiB。没有全局最优延迟/严格字节上限承诺。

## 实现入口

- `api.Predictor`，`ranking_api.RankingPredictor` 仍为同一类别名；模式只有 mix / isa-only / ttgir-only。
- 配置仍为 `configs/native-ranking-v1.json`，硬件原语价格、依赖/资源/occupancy 与流式成本机制保持，不加经验权重/算子特例。
- 已实现：源程序适用性前置检查、纯编译/逻辑 SSA 事实复用、GF(2) 所有权编译、依赖配方与仿射视图证明、精确条件下的 VMEM 平移复用、ISA 数据/控制后向切片与 uniform/稀疏状态、固定原语表查询索引。
- `predict(request, mode=None, *, diagnostics="minimal")` 或 CLI `--diagnostics minimal` 返回精简可审计证据；默认 full 兼容原消费者。该参数不是另一种模型策略。
- 未声称完成任意 TTGIR→ISA 分析对象直接复用，也未加入经验 top-k 或全 pair 预测。

## 正式证据与代码身份

- 总汇：`validation/selection-latency-20261030.json`。
- 大池：`experiments/latency-20261030/release-large-audit.json`。
- hard81：`predictions/latency-20261030-hard81-mix-final/evaluation/metrics.json` 与 `evaluation-recovery.json`。
- hard81 质量门槛：`experiments/latency-20261030/release-hard81-quality-audit.json`，全部合同门槛通过；`strict_no_success_loss=false`。
- hard81-new：`experiments/latency-20261030/release-hard81-new-audit.json`。
- **560 测试通过**：unit 147 / integration 8 / native 92 / TTGIR 313；日志 `experiments/latency-20261030/tests-evaluator-fixed/`。
- live 预测使用快照 `experiments/latency-20261030/release-final/src/`，package code hash `0425e1531af7b631b278bd3fd792a8efbc72146654518bac0cbfda9c6e43252a`。
- 当前 package hash `850670501818249b1f8711ddf2270af2fac8eb7c606b42107c1cc85f0cd7fded`；仅评估器增加了对精简校准身份的兼容，所有预测实现文件与 live 快照相同。原流水线评分后评估格式报错，已修复后对原 377 预测复评；恢复凭据证明资产/预测 hash 未变。不将复评称为重新评分，不覆盖原预测或伪造源码身份。
- 中途被终止的 v7/v9 回归与其他阶段实验不是正式完整质量证据，不作为当前结果。

### 可用池

- `data/prepared/pools/hard81-restored-v2/manifest.json`：原冻结池，保持不变。
- `data/prepared/pools/score60-center-zhiyuan-v1/manifest.json`：原真实 60 池，保持不变。
- `data/prepared/pools/random-layout-latency-v1/manifest.json`：四组真实 26/32 候选池。
- `data/prepared/pools/random-layout-cache108-latency-v1/manifest.json`：真实 108 候选扩展池。
- `data/prepared/pools/hard81-new-glu-latency-v2/manifest.json`：带输入/源码/工件/原测量身份链的新来源验证池；v1 是准备阶段版本，不是当前入口。

保存版 `native-ranking-v1-20261026-89p0243`、原 checkpoint、原测量与校准资产继续不可变；不得把本轮代码覆盖进原保存版。

## 授权与执行约束

2026-10-30 用户已授权实施优化、补降工件，并自由使用智源 GPU0/1（包括清理其占用）；旧“GPU 预算已耗尽、本轮仅文档/CPU”不再约束本次新授权。实际仅使用 GPU0 补工件，没有新 GPU 性能测量，没有杀其他 GPU 进程，也未修改共享编译器/passes/LLVM。

未经明确授权不执行修改性 Git 操作；只读 Git 检查允许。本轮没有提交/切分支。预测隔离性能标签，读取闭包/hash 绑定，数据源只读，保留未知/超时/错误区分与层内可比域；多任务串行脚本失败继续，长命令完整落盘并保留真实退出码。不得自动追加用户未提出的后续任务。
