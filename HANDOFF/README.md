# cost_model 当前交接

更新：2026-11-01。用户要求的运行效率改进、快速/完整证据模式及TTGIR预算调整已完成，所有验证/控制器均已结束，无后续队列。父仓并行候选规则任务不属于本任务，不能混算其状态。

## 当前实现与用法

- 仍为FlagTree源码Git子模块、同一Predictor/native-ranking.v1；保留mix/ttgir-only/isa-only。不新增模型包/手工绑定流程，不改原语CSV/公式/已有近似或选优规则，不做候选GPU计时选优。
- `predict(..., output_mode='fast'|'evidence')`。独立API/CLI和显式adapter默认evidence兼容旧工具，自动编译器搜索默认fast。fast不写每候选评分证据；完整evidence可通过v1/v2兼容loader无损重建。
- TTGIR默认180s，可用CLI `--ttgir-timeout` 或adapter/`HCU_LAYOUT_TTGIR_TIMEOUT` 覆盖；预算/输出模式绑定prepared缓存及live operator生命周期，超时/执行错误不做否定缓存。代码/配置/校准变化后重启进程。
- 已实现精确frame与witness机制复用、范围证明cast/地址平移、affine carried状态压缩、ownership复用；仍逐迭代保留动态依赖/issue/memory时序。单witness不维护无用frame缓存，额外逐坐标cache默认关闭。
- Native CFG模板重绑定、LLVM静态事实/保守LDS reaching-payload切片、精确opaque interning/hash；严格区分整数/浮点/负零/Fraction旧表示。fast保留不可变Price计费事实，不复制无用解释。
- 请求级有界跨进程stage single-flight、完整caller/内容哈希验证、常驻CPU校准服务、请求隔离与整进程组取消。原调用次数、stage求和顺序、未知工作和来源证明均保留。资源仍scorer≤8，未改LLVM/C++或SDK。

## 最终验证

- CPU本任务范围841项通过（模型596+隔离候选规则基线上的集成245）。混合工作区有另一任务的导入隔离断言冲突，不声称整个并行工作区全绿，未修改其测试。
- 8固定case初次冷编译/GPU数值8/8通过，另一个修复后的conv冷case也通过；Marlin完整8-call。没有额外19组random-layout或全语料精度重测。
- 最终源码8个完整真实候选池fast/evidence16/16通过；1064条有效分数和witness逐值一致，选择/层内排名/部分序一致。模型最终code hash `1c5ff75182e9fad3b2b9748734238643a2f5034f31ef2262818aea4a1c06b1a4`。
- 首轮8例编译准备3324.511→2026.221s（-39.05%）。conv首轮回退经第二轮修复后单独冷测128.870s；不同轮次不能拼总数。MV全部84个TTGIR完成，timeout42→0、ISA43→0。
- fast JSON约2.1KB；Marlin完整证据约69.56MiB。group_mm仍受唯一ISA分析限制，不宣称所有算子数量级提速或全shape无退化。数值正确性与实测选优精度不是一回事。

## 来源与边界

- 最终独立智源snapshot `/work/layout-fast-evidence-20261101/runtime-final/src`；宿主在 `/root/lihaide/tle-dev/` 对应前缀。86份本任务源码/配置核对通过，native SHA256仍为 `2908d34eb67adda9f0df81fc18982a9edba17ad9121fbb90f3063fa18b4dc5d8`。不覆盖旧部署。
- 原 `/home/li/dcu/cost-model-mix` 与原版编译器只读；当前改动未Git提交/推送、不改分支/历史/索引，不手工刷新父gitlink。
- 详细运行/API/证据说明 `docs/runtime-output-modes.md`；完整父仓交接 `/home/li/dcu/compiler/flagtree-layout/HANDOFF/COST_MODEL_RUNTIME.md`。
- 本轮权威报告 `/home/li/dcu/compiler/validation/layout-fast-evidence-20261101/FINAL-REPORT.md`、`FINAL-SUMMARY.json`、`remote-evidence-final/`；366份回传文件校验通过。
- 前轮compile-speed-20261031报告是历史基线；不再作为当前模型性能结论，不恢复其旧任务队列。
