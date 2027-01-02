# 珠宝 2.0.0 生产接口

单系列新品研发、整店货盘与陈列、首店 VI-SI 共用 L0 和 A–G。沿用独交、排除项、同版补件与双治理。这里的 03–07 指专业规范，独立于旧步骤、七群卡号和汇报册号。按命中任务取一份数据。

用 `scripts/jewelry_v2.py route job.json` 预览范围，`run` 按 task 执行 input。单卡失败用 `card` 传 card 和 risk。以 tenantId、projectId、object、rev 标识同一工作对象。所有证据引用均按同版相对路径、摘要、权限和有效期回读。不得拿计算结果代替打样、第三方复核或客户授权。

| 任务 | 使用方 | L3 责任 |
|---|---|---|
| craft03 | B04、C02、D02、F04 | craft.json，工艺路线与 CRAFT-01 至 60 |
| cad04 | D02、D03、D08 | cad.json，几何 CAD-01 至 42，审计 A01–A17 与 H01–H08 |
| design05 | C02、C06 | design.json，文法与 DES-01 至 36 |
| gtm06 | G01、G05、G07、G10 | gtm.json，MKT-01 至 36 |
| layout07 | XDeck | tokens.json 与 layout.json，LAY-01 至 24，配图仍归 XDECK-01 |

findings 每项交 id、observation、proof。复核从实际凭据定位观察，按 reject 和 repair 返给责任卡。禁止跨域借用。连续两轮同错转总控。自动检查只回答已测量的项，未提供检查结果不能当成合格。

## 一、3.0 新项目默认规程（主流程）

### 1.1 领导汇报提案（单份七章高奢画册）
新项目（`layoutVersion 3.0`）完整系列默认仅输出一份面向领导汇报的可编辑 PPTX 及同源 PDF（`08-整体提案/最终结果/{系列名}整体研发提案.{pptx,pdf}`，固定七大章节，建议 8–12 页灵活调整；结论优先、大图为主、文字精简；第四章展示系列全貌、主推款、设计亮点及代表性结构图，每款完整三维结构平面图均须落盘逐款 `03-工程结构图/`；详细成本、商品规划、工程参数、调研与营销执行明细留在对应业务文件夹；禁止额外生成长版、短版、阶段册及重复报告）。PPT 默认纯白高奢画册 + 黑底右半锚定章节过渡页，实物包装与陈列道具色只作内容参考，禁止反向覆盖画布、文字和表头。

### 1.2 工艺（craft03）
- 查工艺用 `operation=lookup`、`codes` 如 Q09/T01/AS01，`sections` 可选 heat/holes/clasps/settings/tolerance。工厂私有参数走明确授权的 mount，不能混用实测与经验。
- 试算用 `recipe`（实算 netMm3 / areaMm2 & meanWallMm、wallMin/factoryMin、链扣通孔余量）；`batch` 按批录克重与良品数，损耗与佣金不重复计入。
- 国标共用 `standard`（`batchDate`/`saleDate`/`category`），严格对齐 `standards-registry.json`。改材、工艺、热序或价格先撤回 B04、D、成图与汇报。

### 1.3 分件（cad04）与设计/上市（design05 / gtm06）
- `cad04` 输入 engineeringMaturity（`ENG-M1–M7`）、route、profile 和 parts，按零件号核明细账（F/B/P/M/W），导出调用 `v2.cad.blender_export` 并回读，人工结论按 `cad.schema.json` 核八项责任人。
- `design05` 取 `design.json` 填 C-design-0.1，十维分别计分不抵销低项；三视图另附 sketchJob 与 previous_review 摘要。
- `gtm06` 保留 G 输入输出格式，按试验/对照前后期净单复算，直播核验与营销线索另看同意和删除期限；只输出复核状态，禁止代发。

### 1.4 独立复核（inspection）与证据回读
走独立复核时外层置 `inspection=true`，`--vault` 指向项目外复核区，`--pin` 传独立固定的 `production-review.json` 摘要，绑定同一身份、author/reviewer 分离与 job/work 规范摘要；缺证、换件、错域或非零触发均退回。

---

## 二、旧 2.x 项目只读兼容规程（`06-short.pptx` / `06-full.pptx` 双版）

以下双版规程**仅适用于存量 2.x 历史项目只读复验与兼容**，新 3.0 项目严禁套用：

1. 核对激活字体：`fontSet` 默认 D（Noto Sans CJK SC + JetBrains Mono），macOS 首版前可显式选 D-macOS（PingFang SC + Menlo）；换字族须重签两版并逐页回读字族、数值列右齐并重渲。
2. 冻结 `control/truth.json` 和 `visual-inventory.json`，在 `07-deck/editorial.json` 提交 `truthHash`、revision、projectId、tenantId、可选 skin（未填用 `tokens.json` 的 mono，可选 ivory/obsidian/gallery）、assets、figures、claims 与 short/full 页序；两版共用同一批已核图槽。
3. `claims` 以 basis 绑定页摘要与受众，数值从逐款同版事实反算；`layout07` 传 skuIds/audience，实际嵌入只用上游已签画幅，禁绕 XDECK-01。M03 用事先签过的 16:9 实件避让标题。
4. 原 06 以 `--edition short` 与 `--edition full` 分别产出 `06-short.pptx`、`06-full.pptx`，在 `review-short` / `review-full` 分放计划、预览锁、独立终签（含 `layoutReview`、`author != reviewer`）与 QA，执行强制 L2；对外用途须填 `external` 与 `externalAudience` 且父件权限含 `distribute`。任一版换图、真值更新或撤权须双版重建重签。
