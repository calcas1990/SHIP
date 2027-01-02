# 珠宝汇报 PPT 蓝图、版式配方与中文排版硬指标

本规范服务 [07-deck-composer](../skills/07-deck-composer/SKILL.md)，与机器可读蓝图 SSOT [ppt-deck-blueprints.json](ppt-deck-blueprints.json) 及 `scripts/v2/editorial.py` (`bw_minimal_theme()`) 共同构成出片与 QA 唯一基线（详细字段与去重表以 JSON 为准）。

## 1. 3.0 默认单份七章提案与独立阶段方案体系（新项目主流程）

- **完整系列默认交付（`--scope full`）**：仅输出一份面向领导汇报的可编辑 PPTX 与同源 PDF（`08-整体提案/最终结果/{系列名}整体研发提案.{pptx,pdf}`，建议 8–12 页灵活调整；结论优先、大图为主、文字精简，详细成本、商品规划、工程参数、调研与营销执行明细留在对应中文业务目录；禁止额外生成长版、短版、阶段册与重复报告）。
- **固定七章顺序（先 04 产品设计，后 05 产品规划）**：`01 研发目标` → `02 市场研究` → `03 研发方向` → `04 产品设计与三维建模`（仅展系列全貌、主推款、设计亮点与代表性结构图；每款完整三维结构平面图均须落盘逐款 `03-工程结构图/`） → `05 产品规划`（M1–M4 去重总表与三方合作摘要） → `06 包装建议` → `07 营销建议`（四阶段节奏时间轴）。
- **独立阶段方案与合作报价（`--scope stage` / `--scope cooperation`）**：仅在明确委托时按 `stageDeckBlueprints` 生成指定阶段 PPTX（支持 `--separate-stage-decks`）或按受众（`internal`/`factory`/`channel`/`executor`）白名单脱敏输出合作报价方案，不强制七章、不反向触发其他阶段。
- **纯白高奢画册与 12 类母版（字号以 `bw_minimal_theme()` 为唯一真源）**：
  - 画布 16:9（`13.3333×7.5 in`），内容页纯白 `#FFFFFF`、65%–75% 留白、顶部 4 点极细眉标、底部 3 栏微脚标；专门章节过渡页 `section_divider` 采用纯黑 `#0A0A0A`、90%+ 留白、右半锚定（`x>=6.67 in`）纯白 `#FFFFFF`/浅灰白 `#D0D0D0` 标题。
  - 核心字号（pt）：封面 `46`、内页主标 `40`、规格表主标 `38`、正文/短事实 `12.5`、巨数 KPI `68`（标签 `11.5`/副解 `10`）、大编号 `48`、表头 `8.8`（配 `1.25pt #111111` 粗黑底锚线）、表体 `9.0`（重点行 `#F4F4F4` 浅灰底）、眉脚 `8.5`、章节页 `27/25`。
  - 12 类母版：`text_cover`、`section_divider`、`toc`、`kpi_metrics`、`single_hero`、`dual_compare`、`series_selection`、`channel_economics`、`cooperation_proposal`、`timeline`、`process`、`decision_page`。实物包装与陈列道具色仅作内容参考，严禁覆盖画布、文字与表头。
- **硬质检门禁**：V3 QA 同步执行 L1 合规拦截（广告法违禁词、AI 模板腔、`[UNKNOWN]`/`[NEED_UNLOCK]`/`TBD` 占位符）、图片真实嵌入（扣除 `brand_logo`）与 `<=3%` 纵横比畸变校验、图文防撞、表头锚线与整列纯数值右对齐校验。

## 2. 固定汇报摘要段、10 级素材真实性与出片状态

- **正式底稿固定 5 段**：`## 汇报结论`、`## 关键数据`、`## 精选素材`、`## 待决策项`、`## 证据来源`；缺数据在 `draft` 标 `[UNKNOWN]`，`final` 直接阻断，严禁硬编码假数。
- **10 级素材真实性分级（`T01`–`T10`）**：`T01 市场参考图` / `T02 灵感参考图` / `T03 设计母图` / `T04 工程三视图` / `T05 3D 精渲` / `T06 AI 应用效果图` / `T07 包装陈列模拟图` / `T08 样品实拍` / `T09 正式商品实拍` / `T10 视频成片`。
- **MD 萃取三不搬**：过程日志不上页，结论 `<=18` 字，3–4 点各 `<=25` 字，保留金额、尺寸、否定与风险；`[NEED_UNLOCK]` / `[UNVERIFIED_NEEDS_BENCH_TEST]` 仅入获准备注，严禁流入正式正文。

## 3. 旧 2.x 六份正式汇报 PPT 体系（仅存量项目只读兼容）

- 存量 2.x 项目保留 6 份蓝图（`market-research`、`product-planning`、`product-design`、`3d-prototyping`、`vi-packaging-marketing`、`master-proposal` 及其 06 双版 `06-short.pptx`/`06-full.pptx`，共读 `07-deck/editorial.json`）与旧 4 份 `legacyDeliverableSetMap` 兼容映射，不原位迁移。
