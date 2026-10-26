# Native-ranking.v1 当前架构

当前活动模型仅为 `native-ranking-v1-20261026-89p0243`。本次是删除兼容实现与统一入口，不是模型优化；不合入隔离的循环候选，不重新拟合价格。原保存版数值机制由 `tools/audit_native_only.py` 对 hash 校验后的源码归档逐函数核对。

## 分层

1. **准备**：`benchmark/native_freezer.py`、`benchmark/ttgir_freezer.py` 将真实编译工件、源程序及自动生产者证明冻结为中性候选。历史数据的 baseline/candidate 格式只属于输入采集，不是预测器的双侧接口。
2. **预测**：`api.Predictor` 验证无性能标签请求，通过精确文件 firewall 读取候选工件闭包，缓存候选独立分数。缓存键绑定实例、候选、自身闭包、模型/校准身份和模型条件，不绑定对手或池组成。
3. **单候选成本**：`scoring.score_plan` 分别调用 TTGIR 或 ISA 阶段成本。caller 检查采用 `check_caller(spec, instance)`，不再伪造 baseline/candidate 相同的比较请求。
4. **选择**：`selection.select` 使用层内可比域及后端见证；输出执行代表、并列集合、未知候选、晋级过程与部分序。各层数值不直接混排。
5. **评估**：`benchmark/selection_evaluate.py` 独立读取冻结测量及历史基线，计算全池近优成功率、返回率、相对损失和可判断范围；不导入旧预测器。

## 数值与范围

保持原硬件原语定价、寄存器 RAW/issue/wait、资源服务、occupancy 和 `F=T+(L-1)*S`。小 forward CFG 使用完整路径的服务与延迟，不拼接互斥分支的局部极值；有限自循环与已证明平坦多块循环保持原证明及展开。128 条 forward path / 200000 issue events 是精化预算，超限保留原 envelope，不冒充执行超时。

无法证明的 native 循环继续披露保存版的 source/service 权重与调度近似；这不是严格完整耗时模型。TTGIR 的语义、几何和证据要求不因 native 排序语义而取消。缺价格、缺工件、未展开调用图、非法/非有限成本仍不评分。

未定价公共项通过公共工作域约束可比性，不当作零，不生成全局经验误差倍数。只比较证据支持相同公共偏移的候选。

## 接口与执行控制

只有 `Predictor.predict(request, mode=None)` 与 `score_candidate`；`RankingPredictor` 是别名。有效模式仅有 mix / isa-only / ttgir-only。旧策略、旧 reference 模式和区间配置报错；没有兼容恢复分支。

正常模式共享组内候选缓存；fresh 与 resume 驱动均在组结束后释放候选及模型缓存，避免跨组无界持有巨大几何证据。重建相同模型与内存回收只属于执行控制，不改变组内计算或被宣称为算法加速。

## 历史证据

冻结预测、校准资产、完整 checkpoint 和 `validation/*/code` / `predictions/*/code` 中的历史源码快照不可改写。它们是证据，不是活动模型或兼容入口；预测器不得从中导入旧比较器。旧的迁移 JSON 清单也仅为历史来源记录，当前源码核对以 native-only 审计为准。
