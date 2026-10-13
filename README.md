# cost-model-mix

独立 Python 混合 Layout 代价模型项目，结合 TTGIR 与必要时的 ISA 分析，输出多候选关系图、部分排名和最佳候选集合。

**当前状态：独立模型、候选池、五路径运行、ISA 快照等价审计和 377 组冻结评估均已实现；ISA 分支不退化，但 Mix accuracy 尚为 87.8956%，90%/90% 目标尚未达成。当前证据与剩余缺口见 `HANDOFF/README.md`。**

- 设计及阶段A范围：`docs/design.md`
- 已确认需求：`docs/requirements.md`
- 术语：`GLOSSARY.md`
- 重要取舍：`docs/adr/`
- 源码迁移映射：`docs/source-map.md`
- 当前交接：`HANDOFF/README.md`

预测子系统独立；候选池构建和独立评估组成基准子系统并调用预测。必要参考源码直接复制进本项目，不跨目录import或使用symlink。大型hard81/microbench数据通过显式路径配置，不复制整套实验仓库。


ISA-only 和 Mix 的 ISA 回退现共用仅做命名空间/资产路径迁移的原 ISA 快照，不再叠加新增区间终局门槛。默认不设置分析或 worker 截止时间；TTGIR 提前给方向仍需区间/因果证据。最新修正的抽样等价与回归测试不代表已完成新的全量质量验收。
