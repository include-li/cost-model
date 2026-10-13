# 参考模型迁移映射

必要源码及原语运行闭包已实际复制。完整逐文件表在 `source-map.json`：每条包含 mix 路径、来源、原始 SHA256、当前迁移 SHA256 与修改说明；被进一步适配的文件保留 initial_migration_sha256。新增的 mix 独有辅助模块明确标为无参考来源。

- TTGIR 来源：`cost-model-ttgir/src/cost_model_op/` 当前 v28，按相对 import 闭包复制至 `src/cost_model_mix/models/ttgir/`。
- ISA 来源：`cost-model-isa/src/cost_model_op/` 当前 v15，复制至 `src/cost_model_mix/models/isa/`。`models/isa_reference/` 另保存完整 12 个源文件的原始 ISA 快照，只改命名空间和复制资产根；ISA-only/reference-isa/Mix ISA 回退均使用它。`models/isa/` 中的身份匹配、切片、phase cache 和区间传播仍为实验诊断实现，未回写参考项目。逐文件 hash 及允许迁移见 `isa-reference-manifest.json`；测试可逆两种迁移后必须恢复原始源文件 hash。
- 原语表、RAW/issue/completion 相关 CSV、原生汇编和生产者证明最小闭包位于 `data/prepared/reference/{ttgir,isa}/`，保留来源 hash。复制不等于证明所有测量契约可信，已知 LDS 计时纯净性问题不能忽略。
- 统计适配器与输入 freezer 来源单列，评估部分仅由 `benchmark` 调用。JSON 来源证明会投影掉性能字段，并保留投影前后 hash；模型运行只读取投影后的闭包。
- 回归测试的独立映射见 `reference-test-map.json`，明确记录未迁移的专有数据/工具依赖，不能声称完整上游回归。

运行不能 import 两个参考项目或使用 symlink；预测请求、必要编译工件和证明均在本项目的冻结池。大型 hard81 与 microbench 数据仍作为显式外部数据源由数据准备/独立评估或校准接口读取。


生产 ISA 的冻结/审计工具是 `tools/freeze_isa_reference.py` 与 `tools/audit_isa_equivalence.py`。它们属于准备/验证阶段，可以只读访问参考项目；预测 API 不导入这些工具，也不访问参考项目。等价审计比较同一安全请求的完整原始证据，仅归一化已审计校准资产的路径/hash 迁移；抽样等价不替代全量质量验收。
