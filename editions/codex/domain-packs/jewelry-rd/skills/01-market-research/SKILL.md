---
name: jewelry-market-research
description: "SHIP jewelry-rd 阶段 1：珠宝市场调研、竞品材质/克重/价格带测绘、客群 JTBD 画像与中文社媒需求挖掘。仅用于珠宝首饰系列立项前调研；严禁用于软件/SaaS 开源竞品调研、代码选型、品牌 Logo 设计或直接撰写推广软文。"
---

# 01 · 珠宝市场调研（Market Research）

本技能归属 [jewelry-rd 领域包](../../README.md)，负责为系列研发冻结 [COLLECTION_BRIEF.md](../../templates/COLLECTION_BRIEF.md) 的 §1–§2。

## 触发边界与防误触发隔离
- **正向触发**：珠宝细分赛道分析、竞品首饰材质×克重×价带拆解、金价波动敏感度、黄金/K金/培育钻/彩宝目标人群画像与 TAM/SAM/SOM、小红书/抖音珠宝种草与避雷词挖掘。
- **负向排除**：软件/App/SaaS 市场竞品、开源代码仓与许可证比选（归口 SHIP 软件 `02-research`）、直接出设计稿、直接写种草文案。
- **决策前置**：动工查竞品前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §01 锁定赛道、对标层级与金价口径（已全给或授权直通则 Fast-Pass 回显）。
- **循证工艺核验**：拆解竞品黄金工艺（古法/5G/3D电铸/18K）与国标宣称须对照 [craft-standards-matrix.json](../../references/craft-standards-matrix.json) 与 [evidence-grounding.md](../../references/evidence-grounding.md) 标明 `evidence_refs`，严禁沿用营销噱头或编造标准号。
- **目录与存量接盘**：接手老项目先按 [project-layout.md](../../references/project-layout.md) 原件只读解包至 `00-reference-readonly/`、建 `selected_hero_refs/` 并签原稿冲突前置裁决表；本阶段产物落盘 `01-market-research/`。

## 六步调研骨架
1. **研发目标任务书与赛道定界**：先锁定**研发目标任务书（销量、利润、开发预算、上市周期）**，再明确细分品类（日常轻奢 18K / 婚庆培育钻 / 古法足金 / 银饰轻珠宝等）、主战场渠道（小红书/天猫/抖音/线下买手店）与发售季节节点。
2. 5个直接竞品含标杆及黑马，按表头绑定成色、克重、主石、价带、渠道、日期与授权实图，列差异、自有资源与能力分析和采样分母。启动01/02核 01-market-research/price-sources.json 三源签据。
3. **3–5 客群细分与 3 画像（JTBD）**：围绕自戴、礼赠、纪念日、婚庆场景输出 3 个主次客群画像，每画像给「核心待办任务、Top 3 购买顾虑、1 条反直觉行为洞察」。
4. **中文社媒意图词挖掘**：检索小红书（重点看赞藏比、搜索联想词与评论区询价）、抖音与电商追评，按「种草 / 避雷 / 踩雷 / 平替 / 智商税 / 怎么买」归类真实原声（注明采样日期与分母口径）。
5. **双路径市场规模（TAM/SAM/SOM）**：以 Top-Down（行业报告）与 Bottom-Up（客群数 × 客单价 × 年复购）交叉估算，所有关键假设标注置信度（高/中/低）。
6. 高维权母形列硬禁区，附库、分类、式号、日期、近似点、截图及人工复核，03再查。

## 珠宝硬门禁（一票否决项）
1. **禁只比表面零售价**：竞品未拆到「材质成色 + 克重区间 + 主石类型（天然/培育/彩宝）」即判不通过（`BLOCKED`）。
2. **开工实时锁价与金价时效门禁**：每次新项目启动阶段 01/02 前，必须先获取本机当前系统日期并强制联网检索当日（或最近交易日）三类行情，附来源链接写入 `COLLECTION_BRIEF.md`：① **大盘原料实时价**（上海黄金交易所 `Au9999` / `Pt9995` / `Ag9999` 与 `USD/CNY` 汇率，`Au750` 按 `Au9999 × 0.75` 换算，专供 BOM）；② **品牌零售挂牌价**（主流头部珠宝品牌当日足金零售挂牌价，专供竞品对标，**严禁混入 BOM 成本**）；③ **配石/玉石/水贝工费近期公开区间**（标 `[ESTIMATE_NEEDS_FACTORY_QUOTE]` 待工厂复核）。同时注明金价 ±15% 波动承受边界；**严禁凭模型记忆编造金价**，若处于离线无网环境必须停下请老板提供当日基准价后再算 BOM。
3. **证据溯源防编造**：销量、赞藏与增速必须带来源和采样日期；不可得数据显式标 `[UNKNOWN/需补采]`，严禁拍脑袋编造数字。
4. **外观禁区强制前置**：缺少竞品外观维权避雷清单不得进入阶段 2/3。
5. **人工拍板门禁**：输出 `01-market-research.md` 并回填 `COLLECTION_BRIEF.md` §1–§2，经决策者明确拍板定位后方可移交 [02-product-planning](../02-product-planning/SKILL.md)。

## 验证与交接
- 运行：`python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 01`
- 正式底稿落盘 `01-market-research/01-market-research.md`（须附固定 5 段汇报摘要：`## 汇报结论`/`## 关键数据`/`## 精选素材`/`## 待决策项`/`## 证据来源`），总控刷新 [HANDOFF.md](../../templates/HANDOFF.md)（`<= 40 行`），写明冻结定位、基准金价日期、外观禁区与阶段 2 输入契约。
- 可选出片：调用 [07-deck-composer](../07-deck-composer/SKILL.md) 生成「01-市场洞察与研发立项方案」（`--deck-type market-research`）。
