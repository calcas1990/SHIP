# 珠宝汇报 PPT 蓝图、版式配方与中文排版硬指标

本规范服务 [07-deck-composer](../skills/07-deck-composer/SKILL.md)，与机器可读蓝图 SSOT [ppt-deck-blueprints.json](ppt-deck-blueprints.json) 及 [ppt-style-presets.json](ppt-style-presets.json) 共同构成出片与 QA 唯一基线（详细字段与去重表以 JSON 为准）。

## 1. 六份正式汇报 PPT 体系（显式兼容旧 4 份别名）

内容生产（01–06 正式底稿与分类资产）与视觉排版严格解耦；按真实产品家族与 SKU 数量动态增减页数（超 7 行自动续表，不适用模块直接省略，**严禁凑页**），相邻页面禁重复版式（`maxConsecutiveSameLayout = 1`）。

| `--deck-type`（兼容别名） | 正式交付文件名与类型 | 触发阶段与核心约束 | 绑定正式底稿与结构化数据 |
|---|---|---|---|
| `market-research` | `01-市场洞察与研发立项方案.pptx`（S1 商业决策型） | `LOCKED-S1`；实采竞品、当日基准金价与外观禁区 | `BRIEF §1–§2` + `01-market-research/01-market-research.md` |
| `product-planning` | `02-系列商品规划与商业可行性方案.pptx`（S2 商业决策型） | `LOCKED-S2`；SKU 金字塔、上市波次与 BOM 对账 | `BRIEF §3–§4` + `02-product-planning/{02-product-planning.md,bom-budget.json}` |
| `product-design` | `03-系列创意与产品设计方案.pptx`（S3 品牌展示型） | `LOCKED-S3`；按真实产品家族展开「主视觉→全款矩阵→主推款→工艺细节→佩戴→套系」 | `BRIEF §5` + `03-design/03-product-design.md` + `03-design/<sku>/` |
| `3d-prototyping`（别名 `design-3d-proposal`） | `04-产品工程与起版评审方案.pptx`（S4 商业决策型） | `LOCKED-S4`；**V1 起版前评审 / V2 样品回版评审双态** + 7 级工程成熟度（`M1–M7`）+ 6 视角与微距审计 | `BRIEF §6` + `04-3d-cad/04-prototyping-review.md` + `FACTORY_TECH_PACK.json` + `audit.json` |
| `vi-packaging-marketing`（别名 `packaging-marketing` / `collection-vi`） | `05-品牌体验与上市推广方案.pptx`（S5+S6 品牌展示型） | `LOCKED-S5/S6`；§7 冻结且明示中英文字体后启用 `L2_VI_OVERRIDE` | `BRIEF §5,§7,§8` + `05-vi-packaging/{05-vi-packaging.md,packaging/packaging-spec.json}` + `06-marketing/06-marketing-promotion.md` |
| `master-proposal` | `06-系列研发与商业上市总方案.pptx`（九章全案收敛） | `LOCKED-S6`；严格按 `开篇摘要→01研发目标→02市场分析→03研发方向→04产品设计→05商品规划→06工艺验证→07VI包装终端→08上市推广→09实施计划与决策→封底` 编排，执行唯一归属去重与 10 类过程噪音剔除 | 全量冻结 `BRIEF §1–§8` + 6 阶段正式底稿 + `bom-budget.json` + `FACTORY_TECH_PACK.json` + `packaging-spec.json` |

> 旧 4 份交付名（`01-市场调研报告.pptx` / `02-设计与起版提案.pptx` / `03-包装与推广方案.pptx` / `04-系列研发总方案.pptx`）仅通过 `legacyDeliverableSetMap` 向后兼容映射保留。

## 2. 固定汇报摘要段、10 级素材真实性与 3 种出片状态

- **正式底稿固定 5 段**：全部 6 阶段正式 `.md` 底稿须包含 `## 汇报结论`、`## 关键数据`、`## 精选素材`、`## 待决策项`、`## 证据来源`，供 `jewelry_deck_plan.py` 确定性解析并写入每页 `provenance`；缺数据在 `draft` 标 `[UNKNOWN]`，`final` 直接阻断，严禁硬编码假数或假全绿。
- **10 级中文素材真实性分级（`T01`–`T10`）**：`T01 市场参考图` / `T02 灵感参考图` / `T03 设计母图` / `T04 工程三视图` / `T05 3D 精渲` / `T06 AI 应用效果图` / `T07 包装陈列模拟图` / `T08 样品实拍` / `T09 正式商品实拍` / `T10 视频成片`。
- **3 种出片状态**：`内部评审版`（`--mode draft`，允许 `[UNKNOWN]` 与留白框，`deliveryReady=false`）/ `正式提案版`（`--mode final`）/ `最终批准版`（`--mode final` + 全案冻结 + 独立 `style-preview.lock.json` SHA-256 核验通过，`deliveryReady=true`）。

## 3. 画布、中文字号阶梯、MD 萃取三不搬与防溢出硬指标

- **固定 16:9 画布与安全边距**（由 `ppt-style-presets.json` 统一下发至规划器/构建器/QA）：`13.333" × 7.5"`（`1920×1080`），安全边距 `上 0.65" / 下 0.55" / 左 0.75" / 右 0.75"`，所有页眉、页码与 6 视角网格均严守安全区；每个文本 Run 同时写入 `<a:ea>` 与 `<a:latin>` 双字体。
- **字号与密度**：封面 `32–42pt`；内页结论标题 `24pt`（`<=18` 汉字）；正文 `12.5–14pt`（禁整段加粗/居中，行距 `1.38×–1.48×`）；表格 `10.5–11pt`（单表 `<= 8 列 × 7 数据行`，数值右对齐）；注释 `>= 9.5pt`。
- **MD 萃取三不搬与语义保护**：① 过程审计日志/命令回显严禁上正文页；② 长段压缩为结论标题 `<=18` 字 + `3–4` 条短要点（每条 `<=25` 字），压缩严禁截断金额/尺寸/否定词/风险限定语；③ 含 `[NEED_UNLOCK]` 或 `[UNVERIFIED_NEEDS_BENCH_TEST]` 的未证宣称**严禁剥离标签上正文**，必须整句沉淀至 Speaker Notes 与 `deck-outline.md` 备注栏。
- **图版与反 AI 装饰铁律**：图片按源图宽高 `contain/cover` 等比置入（畸变 `>3%` 阻断），`final` 模式禁缺图静默画留白框；严禁标题下彩色横线、紫白渐变、重投影、促销贴纸与 Emoji 编号。
