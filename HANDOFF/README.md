# cost_model 当前交接

当前仅按源码Git子模块接入FlagTree，不打包模型。上游基准2821c1fc2c9e52bdb26ed53c51fcd9ad5d9b832a；原目录只读，实际适配版本以本仓库HEAD及父gitlink为准，未推送远端。

- 独立运行：PYTHONPATH=src python3 -m cost_model_mix；三模式与编译器共用同一Predictor。
- 资源保留在data/，默认相对calibration_root；历史资源路径映射当前源码树，缺失不回退原目录。原始校准/证明字节保持，必需汇编证明已纳入Git。
- 无wheel/sdist新增配置、生成清单或父绑定刷新流程。修改、测试、提交子模块，再更新父gitlink；修改后重启编译/评分进程。
- 源码模型565项回归通过，冻结真实输入三模式与上游语义一致；不宣称重新完成377组质量评估或消除了上游已有精度差异。
- 当前完整端到端验证、资源边界和状态只见父仓库HANDOFF/MODEL_SUBMODULE.md；没有新模型调参任务。
