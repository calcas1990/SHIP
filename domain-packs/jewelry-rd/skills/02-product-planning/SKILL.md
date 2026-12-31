---
name: jewelry-product-planning
description: "SHIP jewelry-rd 阶段 2：珠宝系列产品规划、SKU 金字塔矩阵、克重与 BOM 成本预算、毛利定价带测算与研发反模式排查。仅用于珠宝系列企划；严禁用于软件 PRD、User Story、Sprint 排期或 SaaS 订阅制 ARPU 测算。"
---

# 02 · 珠宝产品规划（Product Planning）

本技能归属 [jewelry-rd 领域包](../../README.md)，承接阶段 1 冻结的定位与竞品基准，负责冻结 [COLLECTION_BRIEF.md](../../templates/COLLECTION_BRIEF.md) 的 §3–§4 与 `bom-budget.json`。

## 触发边界与防误触发隔离
- **正向触发**：珠宝系列定位宣言、SKU 矩阵（引流/核心爆款/形象/定制配比）、克重与 BOM 预算上限、一口价毛利倍率/足金按克工费测算、MOQ 与开模摊销、大促倒推排期。
- **负向排除**：软件 PRD/架构评审（归口 SHIP 软件 `03-scope`/`08-plan`）、SaaS 订阅流失率建模、单款 3D 建模或细节修图。
- **决策前置**：拆 SKU 与算 BOM 前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §02 锁定首发规模、定价模式与配石复用度（已全给或授权直通则 Fast-Pass 回显）。

## 五步规划骨架
1. **系列定位宣言**：按「面向特定人群 + 解决具体佩戴/礼赠场景 + 相对真实竞品的差异化证明」写清系列核心价值，拒绝“面向所有爱美女性”等空泛表述。
2. **SKU 金字塔矩阵与分批上市计划（首发建议 6–12 款）**：明确划分**主推款（Hero/Core 爆款）、辅助款（场景连带）、促销款（Entry 引流）**与定制款（Halo），输出**分批上市计划**（首批核心款 → 二批延展款上市波次），并复用标准化主副石口径与通用链扣压缩开模与备石成本。
3. **价值定价三轴与价格带阶梯**：构建 Good-Better-Best 三档价格锚定；结合 Van Westendorp 心理价位区间与三情景财务敏感度（悲观/基准/乐观：覆盖金价 ±15% 与退货率波动）测算净利。
4. **单款 BOM 与 MOQ 盈亏平衡（BEP）**：逐款锁定贵金属净重上限、铸造损耗、主副石采购价、执模/镶嵌/电镀工费、检测证书费、包装费、渠道扣点（天猫/小红书/抖音佣金）及开模起版摊销。
5. **行内缺口标注**：所有未验证假设显式标注 `[ASSUMPTION]`，待供应链报价项标注 `[OPEN_QUESTION]`，不得模糊蒙混过关。

## 珠宝硬门禁（一票否决项）
1. **BOM 与毛利红线（脚本强校验）**：
   - 一口价 K 金/彩宝/培育钻系列（`pricingMode: "fixed_price"`）目标毛利率一般须 `>= 60%` 且必填全部财务成本键（素金/无电镀显式填 `0`，禁缺键虚算 100% 毛利）；足金按克/古法系列（`pricingMode: "gold_by_gram"`）须显式拆分原料克价、零售克价、精品工费与渠道扣点 `channelCommissionRate`（直营填 `0.0`）且单件净利达标；
   - **任一核心 SKU 跌破毛利底线或未设克重上限即 `BLOCKED`**，必须先调减克重/配石/工艺再放行。
2. **珠宝 6 大规划反模式清零检查（原创清单）**：
   - ① 先画图后算金重导致上市定价脱节；
   - ② 首发全品类铺开（戒/链/耳/手/胸针全做）导致开模费爆炸；
   - ③ 忽略渠道佣金、退货改圈与物流保价成本；
   - ④ 主副石规格散乱导致每款独立定制切石无法共用坯托；
   - ⑤ 排期未预留 2 轮起版修改、银版试戴与国检证书周期；
   - ⑥ 目标人群泛化无核心送礼/自戴触发场景。
3. **人工拍板门禁**：财务表、SKU 矩阵与排期经决策者签字冻结后，方可交接 [03-product-design](../03-product-design/SKILL.md)。

## 验证与交接
- 运行：`python3 -B scripts/jewelry_weight_bom.py --input bom-budget.json` 与 `python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 02`
- 正式底稿落盘 `02-product-planning/02-product-planning.md`（附固定 5 段汇报摘要）与 `02-product-planning/bom-budget.json`（见 [project-layout.md](../../references/project-layout.md)），过程草稿隔离至 `_archive_and_scripts/`。
- 刷新 [HANDOFF.md](../../templates/HANDOFF.md)（`<= 40 行`），锁定每款净重上限与毛利底线；可选调用 [07-deck-composer](../07-deck-composer/SKILL.md) 生成「02-系列商品规划与商业可行性方案」（`--deck-type product-planning`）。
