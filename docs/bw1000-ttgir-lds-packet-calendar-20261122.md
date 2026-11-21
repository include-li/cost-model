# gfx936：完整整卡时钟、合格 LDS 双地址包与窄读寄存器

2026-11-22（北京时间）。当前默认模型 `graph-replay-cost.v22`，实现 `aacc636`。用户验收仍为**同一版本只用 TTGIR，六池实际所选全部在 3% 内**。当前 **3/6，未通过**；保住 v14 的三个达标项，平均超最优从 21.78% 降到 4.73%，最差从 +61.38% 降到 +9.34%。v20 是机制实验，不与默认取并集。

| 算子 | 实测最快 / v22 选中（µs） | v14 → v22 超最优 |
|---|---:|---:|
| `chunk_gdn2` | 758.780 / 819.023 | +57.72% → +7.94% |
| `flash_mla_sparse_fwd` | 38.200 / 38.200 | 0% → **0%** |
| `fp8_fp4_paged_mqa_logits` | 55.408 / 56.056 | +1.17% → **+1.17%** |
| `fused_experts_impl` | 23.092 / 25.248 | +9.34% → +9.34% |
| `mean_pooling` | 73.504 / 80.019 | +61.38% → +8.86% |
| `router_gemm` | 74.076 / 74.864 | +1.06% → **+1.06%** |

## 生效机制

1. **压缩无端口时钟，不丢物理事件。** 把只传递依赖时间的 DAG 节点代入后继，将到同一前驱的边取最大延迟；保留每一个会占端口或回收/发起 CTA 的实际节点，并防止以更稠密的边换节点。事件预算按各 launch class 真实分配 CTA 数计算，不用最复杂类乘整个 grid。`chunk_gdn2` 的关键布局都完成 4,096 CTA 回放；v21 两池原选 +8.45% → +7.94%，不是靠忽略大布局的资源开销而变动。GPU 的具体仲裁仍是建模情景。
2. **按已验证 bank route 计双地址包，不将相同 bank degree 当作等价。** HCU 共享 [LowerLdSt](../../lib/Conversion/TritonGPUToLLVM/Utility.cpp) 与 [actionAdditiveStrides](../../lib/Tools/LayoutUtils.cpp) 先把合格的 register 位变为同一地址基底的加法立即数。TTGIR 端只配同一可证明 additive group 内的相邻 b64 store，检查编码范围、真实 byte gap、所有 lane 地址互异、每个 Wave64 的实测 b64 phase 中 32 banks 全覆盖。同一指令的独立发射量与新同银行服务分开，不用历史 8 B 相邻双地址场景去近似 128 B；只使用 2/4-wave、最多 8 请求的稳定实测域。ST64 和不匹配 route 保留原单地址路径，不读候选 ISA 寻配对。
3. **寄存器压力按同一 TTGIR frame 生成的 VMEM 包再投影。** 之前 bf16 等短元素默认两个能放一个 VGPR；若前面从 TTGIR 推出的确是独立 ushort/byte load，就不能也把它当 b32/b64 一次装多个子字。保留同一资源 recipe、实际包宽和 SSA 消费时刻，用一个未提前重新打包的压力见证推导额外 private store/reload；在 narrowed load 和相应消费附近插入依赖，不变公式地给整个 kernel 乘系数。flash 的错误 4-wave 项在该见证中两处窄读、每 lane store/reload 各 74 字（旧为 10 字），预估 37,442 ticks；8-wave 真赢家未触发该压力节点，预测约 26,695 ticks，因此恢复严格命中。该机制不声称看到了真实 spill/RA 或提前 pack 决策。

## GPU0 独立探针与边界

在已存在的 GPU 锁、空闲双核对、PCI `0000:09:00.0` 后串行运行了两个小原语对照，与目标算子计时分离：

- [DS2 同银行 store 试验](../validation/cost-reconstruction-lds-dual-same-bank-20261122/summary.json)：仅普通 `ds_write2_b64` 的 128 B gap/full-bank case 全 504 条正确，保存源、已发出的立即数序列和校准哈希。W2/W4 慢 wave 经控制相减后的每附加一组 service 为 20/40 ticks，tail 40/36 ticks；W1 启动不规则，三个其他 case 有正确性失败，全部不接入定价。当前假定范围是测过的 same-bank 形状，不把双地址/单地址的 bank 编号或不同分组混用。Fused 近优候选第二段捕获 64 条动态 dual/CTA，整图预测分从约 15,170 降至 15,145 ticks；仍排第 4，未命中。判断不依赖算子名字。
- [VMEM feed 小对照](../validation/cost-reconstruction-vmem-tile-feed-20261122/summary.json)：32 MiB 独立 raw-buffer load；相同 8 KiB/CTA，W1/2/4、8/16 B、0/8 KiB 驻留压力，108 个有效数据点。相关 W2×16 B 与 W4×8 B 的 0-LDS 中位约 1,226 与 1,234 GB/s，差约 0.6%；不能解释 `mean_pooling` 目前 8.86% 的误选，也不能借其他配置的独立峰值来调它的分。**未接入定价**。没有重跑六个算子 GPU 测量。

## 仍未通过的三个问题

- `chunk_gdn2` 最快布局的第二段已约等于所选，第一段仍约落后 14k ticks。对第一段的轻量 TTGIR 预算审计，两个布局比较中的 HBM 预算差来自**一个先写、后读的 global 临时分配**，每 CTA 相差约 2.99 ticks × 4,096 个 CTA。两个关键 read 都找到本 CTA 前序写入的完整跨度覆盖，另一较小 read 不覆盖；因此不能再靠放宽整卡事件预算消除误差。是否能给这个先写后读用 L2 要以复用距离、容量和同步为准，不能因为同分配就宣称命中。
- `fused_experts_impl` 仍 +9.34%，预计差 0.96%。ST64 段没有合格同址工作负载价格；独立 LDS 包定价不能代替 VMEM→LDS→MMAC 跨 wave 的真实消费时刻。
- `mean_pooling` 仍 +8.86%，最早近优模型第 13，差 2.15%；已排除仅靠扩大事件预算或用独立 raw feed 的小幅速率差作为解释。当前整卡模型仍等完整 SSA 才开始 CTA 后续消费，不证明各 wave 的独立归约与部分载入可完全重叠。

## 验证

智源冻结六池的 **1,016 项检查通过，1,019 个候选全部仅 TTGIR 评分，0 个 ISA 评分**，没有打开候选 LLIR/HSACO/AMDGCN；核验 40,760 个冻结样本和 853 个部署文件、61 个结果文件。全任务终态，无后台工作；未推送。v21 只作两池、不是全六池结论。v22 源哈希 `61a13eb718af469959b10798c55fc907c7ffb7a6a387f36c9085e7323b62a82e`。[v22 汇总](../validation/cost-reconstruction-ttgir-lds-v22-20261122/evaluation/summary.json) · [逐池明细](../validation/cost-reconstruction-ttgir-lds-v22-20261122/evaluation/operators.csv) · [回收收据](../validation/cost-reconstruction-ttgir-lds-v22-20261122/evidence-receipt.json) · [v14 基线](bw1000-ttgir-lds-continuation-20261122.md)。
