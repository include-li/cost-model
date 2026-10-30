# 当前源码来源与审计边界

2026-10-30：原生数值排序机制延续，适用性/几何/查询索引/纯事实缓存已有本轮修改；最新源码身份、560 测试及完整 live 证据见 `../HANDOFF/README.md`。下文保存版逐函数迁移审计是历史来源证明，不是对本轮全部优化函数的新字节相同承诺。

- `models/native/` 保留保存版 ISA 的解析、校准、CFG、内存几何、LDS 与资源原语；来源为保存版 `models/isa_reference/` 的必要子集，删除比较、差分、切片与输出 API。旧实验 `models/isa/` 已删除。
- `models/ttgir/` 保留单候选 TTGIR 语义、布局与调度原语；差分比较、公共循环差分区间和旧 LLVM 比较分支已移除。工件 freezer 移入 `benchmark/ttgir_freezer.py`，数据记录校验移入 `benchmark/source_record.py`。
- 唯一评分位于 `scoring.py`，唯一预测器位于 `api.py`。`ranking_api.py` 仅保留保存版入口别名，不包含第二模型实现。
- `native_ranking.py`、`native_expansion.py`、`native_recurrence.py` 的数值内核保持保存版行为；当前逐函数及常量审计位于 `../validation/native-only-final-v3-native-only.json`。审计工具读取并校验不可变小型源码归档，不导入旧代码。
- 校准与工件资产仍位于 `data/prepared/reference/{ttgir,isa}/`，不随 Python 包重命名；参考项目不作为运行时 import 或 symlink 依赖。
- `source-map.json`、`isa-reference-manifest.json`、`reference-test-map.json` 是**历史迁移记录**，其中被删除的路径不再是当前源码/测试清单。它们仅用于来源溯源，不能用来恢复旧预测器或要求新的活动代码逐文件等同旧比较器。
- 当前回归为 unit / integration / native / reference_ttgir 四组。原重复 ISA 快照测试与比较专有测试已删除或改写；保留原语、调度、几何、调用证明、firewall、缓存、超时及新入口拒绝旧版本的测试。不能把这些测试称为完整上游私有 fixture 回归。
