# Cost Model 当前交接

## 最新完整 55 项测评（2026-11-20）

- 已完成：模型提交 `7c3ed97777195e2e2022507941bb1b694f724b9a`，父仓库引用提交 `4b6444e5f`。55 项、14,778 候选全部达到终态，2026-11-20 19:54:45（北京时间）完成，耗时 6,909.56 秒。默认 mix、池内 16 个 CPU worker、无新增 GPU 执行、未绑定额外 source initializer 事实。
- 44/55 返回有效选择；严格最快 3/55（5.45%），冻结池实测最优均值 3% 内 25/55（45.45%）。44 个有选择算子的平均超最优 11.87%、中位数 1.59%；未返回仍计入 55 项分母。10 项因运行时数据决定控制流停止，另 1 项 `fused_deepseek_v4_qnorm_rope_kv_rope_insert` 未返回，存在 TTGIR 分析异常。
- 作业级失败为 0，不代表所有候选评分成功：TTGIR 有 538 条 execution_failure；ISA 有 6 条 execution_failure、9 条 execution_timeout，均在结果中保留。其他不可评分条件见 gaps。两层分数不混排；ISA 只在 44 个池完整请求，不能宣称 ISA 独立全 55 测评。
- 智源 962 项机制/集成/编译器接口检查通过；回收核对 817 个部署文件和 306 个证据文件，预测模型身份一致。独立核验全部 14,778 条记录、574,240 个冻结原始样本。
- 权威汇总：[summary.json](../validation/cost-reconstruction-7c3ed97-full55/evaluation-full55-verified/summary.json)；[逐算子结果](../validation/cost-reconstruction-7c3ed97-full55/evaluation-full55-verified/operators.csv)；[评分缺口](../validation/cost-reconstruction-7c3ed97-full55/evaluation-full55-verified/gaps.json)。原 `evaluation-verified` 汇总被工具局部变量覆盖误标为子集，现已修复并独立复算；仅 scope、top1_all55、near3_all55 三个汇总字段改变，逐算子结果逐字节一致。模型与预测证据未改。
- 测评前修复了 native replay 中未定义的 `hardware` 引用，以及诊断轨迹在 CFG join 复制共同前缀造成的内存耗尽；被替代的两次运行不纳入本次结果。当前无后台评分或 GPU 测试任务，回收与评估均已完成。

## 2026-11-20 硬件机制重构状态

本轮已开始从算子池排序转向 gfx936/BW1000 硬件机制建模。当前代码目标是本地证据支持的 `gfx936 / Wave64 / 80 CU / 4 SIMD per CU / 40 waves per CU / 64 KiB LDS / 8 MiB L2`。商业 SKU 名称不作为模型事实；目标设备资料和 HCU compiler lowering 证据位于 `/home/li/dcu/flagos/HARDWARE.md` 与 `flagos/tle-dev/FlagTree/third_party/hcu/`。

已完成的代码变化：

- 新增 `src/cost_model_mix/core/hardware_contract.py`，集中描述 gfx936 资源作用域、SIMD issue、CU/device shared service、occupancy 和时钟域。现有 primitive 数据保持 `clock64_timer_tick`，未证明与 GPU cycle 等价，因此不做换算。
- `Price`、TTGIR `Plan` 和 replay `Work` 现在携带 issue/service scope 与 VMEM/LGKM counter 元数据。
- `Schedule` 新增独立 `barrier_finish` 和执行事件记录；`s_barrier` 不再隐式排空 VMEM，显式 VMEM/LGKM waitcnt 才会等待对应 counter。gfx936 ISA major 9 使用 `vmcnt<=63`、`lgkmcnt<=15`；两者不再共用 63 上限。
- `LDS_MEMORY`、`LDS_ATOMIC_SHARED`、`MEMORY_*` 使用 CU/device shared completion 作用域，不再被统一当成四路 SIMD completion；LDS issue 仍通过 LGKM/primitive issue 语义表示。
- native、TTGIR source 和 calibration manifest 均接入硬件合同。occupancy 仍只使用已具备证据的 VGPR/LDS/wave 字段；SGPR 容量和部分 CTA 上限没有新增猜测。
- native barrier calibration 现在要求精确的 wave 数；没有 16-wave 独立 barrier 数据时不会把 8-wave 价格冒充 16-wave。native wait dependency 保留 partial `vmcnt(n)`/`lgkmcnt(n)` 的旧请求队列。

## 55 算子 ISA 静态审计结论

对冻结 55 算子工件中的 18,103 个 `kernel.amdgcn` 做了只读 opcode/resource 统计：所有算子都反复出现 `s_waitcnt`/`s_barrier`；`ds_read2`、`ds_write2st64`、`ds_bpermute`、`ds_permute`、`v_mmac`、packed VALU、buffer/global memory 和少量 buffer/LDS atomic 都是共性机制，而不是某个算子专属路径。当前模型已有对应 primitive 家族；本轮新增的 gfx9 counter 上限和 partial wait 处理直接针对这些共性指令。

静态资源审计还发现 417 个 native 工件有 VGPR spill、483 个有 SGPR spill，且 private segment 最大约 8.8 KiB。native 路径已有 `Folded Spill/Reload` 的 scratch traffic 解析；TTGIR 路径没有 backend allocation，继续把 SGPR/spill 预测保持为未知，不用算子结果反推。

HCU gfx9 lowering 还明确要求 direct-to-LDS global/buffer loads 使用 coalesced layout，并且设备 assembler 拒绝 `global_store ... lds` / `buffer_store ... lds` 伪路径；模型不能把这类文本 lowering 当作独立 DMA engine。

本轮没有新增多指令远程微基准。多条指令的 overlap、RAW、barrier 和 waitcnt 行为由单指令 calibration、HCU lowering 事实和事件调度推导；如后续需要远程验证，只允许直接对应单条 opcode/primitive 的测量。

验证以最新完整测评的远端 962 项检查为准，包含本地环境缺少 `torch` 时无法执行的 initializer 检查；报告范围修复另有 2 项本地数据处理回归检查通过。

历史 r37-r40 归约池实验、55 算子冻结池和相关报告仍保存在仓库中，仅作为旧快照和回归资料，不作为本轮硬件建模目标或验收标准。
