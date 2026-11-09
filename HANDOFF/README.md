# Cost Model 当前交接

更新：2026-11-09。第四轮（`ttgir-bw1000-r4`）已完成：asm 级根因分析 → 8 项机制修复 → 775 机制检查 → 九池完整重判。**9/9 池返回、0 超时；严格 Top-1 6/9、3%/5% 近优 6/9（第三轮 3/9、4/9、5/9 且 1 超时）。rwkv 18.42%→0%、reshape 29.54%→0%、mhc_post 2.95%→0%；mean 13.87%（回退）、qwen 9.21%（超时恢复为返回）、head 5.30% 三池仍未达标。**

- [当前实现、结果和三个未达标池的精确缺口](ACTIVE_OPTIMIZATION.md)
- [当前有效要求](requirements.md)
- [第四轮完整报告](../../reports/ttgir-bw1000-r4-20261109/REPORT.md)
- [第三轮报告（历史）](../../reports/ttgir-bw1000-20261109/REPORT.md)
- [结构说明](../docs/design.md)

默认独立原语根仍为 `data/microbench/gfx936-zhiyuan-20261026`，测量和原始配置字节未修改。没有新 GPU 测速，没有候选/算子修改；Git 只读、无 LLVM 初始化、无子 Agent。远端本任务 driver 已终态（round4 completed）；被替代两次运行保留。旧 78 池任务没有恢复。
