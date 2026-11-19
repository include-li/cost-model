# Cost Model 当前交接

## 2026-11-20 硬件机制重构状态

本轮已开始从算子池排序转向 gfx936/BW1000 硬件机制建模。当前代码目标是本地证据支持的 `gfx936 / Wave64 / 80 CU / 4 SIMD per CU / 40 waves per CU / 64 KiB LDS / 8 MiB L2`。商业 SKU 名称不作为模型事实；目标设备资料和 HCU compiler lowering 证据位于 `/home/li/dcu/flagos/HARDWARE.md` 与 `flagos/tle-dev/FlagTree/third_party/hcu/`。

已完成的代码变化：

- 新增 `src/cost_model_mix/core/hardware_contract.py`，集中描述 gfx936 资源作用域、SIMD issue、CU/device shared service、occupancy 和时钟域。现有 primitive 数据保持 `clock64_timer_tick`，未证明与 GPU cycle 等价，因此不做换算。
- `Price`、TTGIR `Plan` 和 replay `Work` 现在携带 issue/service scope 与 VMEM/LGKM counter 元数据。
- `Schedule` 新增独立 `barrier_finish` 和执行事件记录；`s_barrier` 不再隐式排空 VMEM，显式 VMEM/LGKM waitcnt 才会等待对应 counter。waitcnt 按 gfx936 6-bit 范围限制到 63。
- `LDS_MEMORY`、`LDS_ATOMIC_SHARED`、`MEMORY_*` 使用 CU/device shared completion 作用域，不再被统一当成四路 SIMD completion；LDS issue 仍通过 LGKM/primitive issue 语义表示。
- native、TTGIR source 和 calibration manifest 均接入硬件合同。occupancy 仍只使用已具备证据的 VGPR/LDS/wave 字段；SGPR 容量和部分 CTA 上限没有新增猜测。

本轮没有新增多指令远程微基准。多条指令的 overlap、RAW、barrier 和 waitcnt 行为由单指令 calibration、HCU lowering 事实和事件调度推导；如后续需要远程验证，只允许直接对应单条 opcode/primitive 的测量。

验证结果：本地 `unittest` 已通过 unit 211、native 112、reference-TTGIR 447；reconstruction 124 项中除 `test_initializer_trace` 因环境缺少 `torch` 无法导入外，其余通过。当前没有新的 55 算子精度结论，也没有远程 GPU 运行任务。

历史 r37-r40 归约池实验、55 算子冻结池和相关报告仍保存在仓库中，仅作为旧快照和回归资料，不作为本轮硬件建模目标或验收标准。
