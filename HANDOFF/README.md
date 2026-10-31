# cost_model 当前交接

更新：2026-11-01。继续作为FlagTree源码Git子模块使用；本轮只做实现级编译提速，不改硬件原语价表、评分公式、既有近似或选优规则。

- 独立运行 `PYTHONPATH=src python3 -m cost_model_mix`；三模式与编译器共用同一Predictor。资源在data/，不回退原模型目录，不新增模型安装包/运行时清单或手工父绑定刷新流程。
- 原 `/home/li/dcu/cost-model-mix` 只读，上游基准2821c1fc2c9e52bdb26ed53c51fcd9ad5d9b832a；本轮已测模型代码4d6c9bc1497b22a0ac31cc8f3bf67d5b744e2ef9，父已测代码8463cac7a95b9f7fe3d83ae7d9adc48df68a3bd1。之后仅文档提交，当前HEAD/gitlink见本地Git；未推送GitHub。
- 新增请求级有界stage精确复用、源码适用性提前检查、单epoch访存/可达snapshot事实复用。仍验证每候选完整caller/哈希闭包；不删调用、不截候选、不降低超时、不把未知当零成本。
- 最新CPU回归：模型578项、编译器240项，总818项通过。八固定场景前后各一次冷编译，16次GPU数值检查全部通过；8个最终Layout相同，1055条共同有效数值/witness一致。
- 编译准备合计4161.057→3324.511s（-20.10%）；收益集中group_mm和Marlin。MV本次慢6.24%、upper本次慢6.00%，有限循环超时/ISA解释与证据输出仍重。只保留当前结论，不把单次观测当全形状/统计性零退化。
- 按用户要求未追加19组random-layout精度测试或新的GPU探针；没有新模型原理改动，也不宣称重做了全语料选优精度评估。
- 子模块修改后须重启模型/编译进程；模型身份自动覆盖代码/配置/实际校准。完整来源和原语证明保留，不改原始数据。

权威报告与原始证据：`/home/li/dcu/compiler/validation/compile-speed-20261031/FINAL-REPORT.md`、comparison.json、evidence/completed/。远端最新执行快照 `/work/compile-speed-20261031/optimized/src`；旧部署只读。所有本轮控制器已结束，无后续测试/优化队列，不恢复旧迁移任务。
