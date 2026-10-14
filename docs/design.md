# cost-model-mix 阶段A设计汇总

状态：Q1–Q36 的主要需求已确认；等待用户对本汇总和最佳集合补充验收口径作最终确认。现已实现并完成首轮测试，但未达质量目标；实时实现、证据与剩余缺口见 `../HANDOFF/README.md`。

## 1. 本次范围

先完成独立 Python 离线混合模型和评估框架，再使用 hard81 已有、合法、可比数据尽可能测试。主范围保留九组46个 canonical roots；逻辑名称去重后的44个算子用于macro聚合，重复批次仍保留身份。catalog的51个兼容性case单列扩展集。

每个已有合法实例（语义、shape、dtype、执行边界、编译目标和测量协议可比）选2–5个不同Layout候选，包含保持原始Layout的正确Gluon-equivalent及已测最优。原始已是最优时不能重复凑数。缺工件、缺第二种合法Layout、正确性失败和协议不兼容都进入清单，不静默删除。本次不把全量远程补齐或新Layout搜索作为前置条件。

## 2. 独立性和源码复用

必要TTGIR/ISA代码直接复制到本项目，在本项目修改；参考项目和hard81只读。不运行时跨目录import，不用symlink，也不依赖参考项目里的校准适配、caller/proof等必要运行资产——这些最小闭包也须复制或转换为本项目资产并记录来源/hash。hard81和microbench(-v2)可作为显式配置的外部数据源。

迁移保留source-map、文件hash、版本和修改说明。ISA 的原始算法以 `models/isa_reference/` 保存完整小型源码包，仅迁移命名空间和本地资产路径；ISA-only、reference-isa 与 Mix 的 ISA 回退共用该实现。`models/isa/` 中的区间/几何优化暂为实验与诊断实现，不替代原始 ISA 生产判断；接入前须核验等价或质量回归。TTGIR-only 和 Mix 在同一输入、校准和协议下对照 ISA-only。测试包括参考项目路径不可访问时仍能运行，不能仅证明import成功。

## 3. 两个子系统及数据防火墙

- **预测子系统**：公开Python API和CLI，只接收无性能标签的候选请求，分析TTGIR，必要时才读取ISA/合法后端资产，输出关系图、证据和排名。
- **基准评估子系统**：候选池构建与独立评估在这里；它调用预测子系统。构建时可用timing选出已测最优；预测结束并冻结产物后再读取timing评估。

评估manifest与预测请求分开保存。前者可有选择原因和性能来源；后者不得包含timing/winner/gap/observed-best标记，只保存模型允许的实例、产物和来源字段。候选使用中性ID。3%评估容差不传入预测策略。

## 4. 因果差分与 TTGIR 终局策略

排名对象是完整执行方案，但只详细计价Layout直接和间接影响到的因果范围。公共部分只有行为和相关执行上下文完全未受影响时才可消去；不按IR文本差异粗截，不用全局参考成本，也不先估两个整算子时间再相减。

局部相对差距为受影响区域较慢成本/较快成本−1；零、负或跨零区间使用显式异常分支。成本区间区分dependent latency、issue interval、completion等测量契约和原语适用条件。p5/p95不是硬件时间保证；缺少可用范围时不凭空制造区间或置信概率。

差分区间：
`[candidate_low − baseline_high, candidate_high − baseline_low]`。

TTGIR 原生模型先依据自身的因果范围、caller/实例化检查、依赖/资源分析和后端见证判断是否能给出方向。默认 `ttgir_verdict_policy=native`：原生模型返回 `baseline_better` 或 `candidate_better` 时直接采信并结束 Mix，不再要求 `BoundRegistry` 的二次区间认证；区间缺口只保留在原生 evidence 的诊断信息中。该策略不读取 hard81 timing、不调整原语价格，也不添加算子特例。

原生模型仍无法判断、返回 `indistinguishable`、发现后端见证冲突、caller/实例不合法、分析失败或显式超时时，Mix 按原路由进入 ISA；多候选关系图出现循环时仍强制 ISA 复核。显式 `ttgir_verdict_policy=interval` 保留旧的区间门控，作为对照和诊断策略，不是默认生产策略。`reference-ttgir` 仍表示不带生产终局门控的原生点判断。

TTGIR 原生方向不是经过统计置信区间认证的保证；评估侧必须单独报告直接判断子集的准确率、Mix 相对 ISA-only 的变化、TTGIR direct rate 和 ISA trigger rate。运行 tensor 值、非法 caller 关系或缺失的必要语义不能由该策略绕过，也不能由汇编凭空补齐。

## 5. 多候选输出

穷尽组内两两比较，缓存以输入/实例/校准/策略身份为键。事实层为pairwise graph，关系含better、indistinguishable、insufficient_evidence和conflict。派生输出含partial order、最佳候选集合、未决和冲突证据。

循环矛盾先强制ISA复核，仍矛盾则保留未决，不当成持平，不跨边累加差分成本形成全局分数。同一拓扑层不自动代表持平；完整顺序必须由证据支持。

## 6. 评估和停止条件

hard81整算子实测相对差距小于3%时允许模型不可判断；不是必须弃判。3%不是局部预测阈值，也不是TTGIR→ISA阈值。真值统计保留原测量批次、正确性和协议，不伪造候选间配对样本。

主目标：逻辑算子等权的成对方向正确率≥90%、明确方向覆盖率≥90%，并与同一冻结范围的ISA-only比较，不降低目标或隐藏难例。统计显著且实测差距超过评估容差的关系构成主方向统计；边界/小差距/缺真值/诊断/控制均单列。另报告完整数据准备覆盖率，不能把少量可用数据的高模型coverage说成46根全部可测。

排名指标：best-set hit rate、precision、recall、集合大小、partial-order agreement；小差距弃判/方向输出率；冲突/缺证据率；TTGIR直接采信率、ISA触发率、分析耗时。

**补充验收建议，待最终确认**：best-set hit rate与precision的macro目标均≥90%；recall与集合大小同时报告。召回率无法约束集合膨胀，故不再声称它能防止返回全部候选。其他未确认数值不擅自增加硬门槛。

每轮改进冻结代码/输入/配置/校准并回归。主指标无提升或单算子收益伴随其他算子回归时停止该轮改进。停止不等于达标；工程完成与质量目标达成分开报告，未达90%不得宣称达标。

## 7. 文件结构

```text
cost-model-mix/
├── README.md
├── pyproject.toml
├── GLOSSARY.md
├── HANDOFF/README.md
├── docs/                         # requirements、design、source-map、ADR
├── src/cost_model_mix/
│   ├── api.py                   # 独立预测API，不导入评估子系统
│   ├── __main__.py              # CLI入口
│   ├── domain/                  # 无性能标签的候选/证据/关系契约
│   ├── inputs/                  # schema、身份、来源与读取白名单
│   ├── calibration/             # 原语契约、价格、区间和本项目运行资产
│   ├── affected_region/         # 因果影响闭包与公共消去
│   ├── models/ttgir/            # 复制并适配的TTGIR代码
│   ├── models/isa_reference/    # 仅命名空间/资产路径迁移的原始ISA，生产回退与对照
│   ├── models/isa/              # ISA区间/几何优化的实验诊断实现
│   ├── routing/                 # 可解释局部门控
│   ├── ranking/                 # 两两关系图、冲突与部分序
│   └── benchmark/               # 候选池构建+独立评估，调用预测API
├── configs/                     # 路径、硬件和策略显式配置
├── tests/{unit,integration,fixtures}/
├── data/
│   ├── pools/                   # 评估manifest（含选择原因）
│   ├── requests/                # 无性能标签的预测请求
│   └── prepared/                # 小型运行资产和必要输入闭包
├── predictions/                 # 生成预测产物
├── validation/                  # 生成统计与总账
├── reports/                     # 完成测试后统一撰写结果
└── logs/                        # 完整日志、真实退出码和阶段状态
```

不预先创建空洞目录或巨大公共工具层；模块随实际复制/实现落位，实验产物不混入源码包。配置默认使用标准库可读取格式，外部路径和策略不硬编码。

## 8. 入口和运行纪律

提供build-candidate-pool、predict、evaluate和run-suite；评估驱动先生成安全预测请求，再调用预测API/独立进程，最后独立评估。预测入口不能打开带性能标签的评估manifest。

suite串行保存每阶段完整日志和真实退出码。单项失败继续收集其余项状态，缺前置产物明确失败/跳过，不伪造成功。默认配置不设置分析/组进程截止时间；显式执行预算属于运行限制，超时标记 `execution_status=timed_out`，不当成原模型已完成的证据不足判断。长任务保存可查询会话和最终状态，依工作区约束约每5分钟检查一次；全部运行结束后统一报告。
