---
name: jewelry-deck-composer
description: "SHIP jewelry-rd 横向技能 07：基于 COLLECTION_BRIEF.md、6 阶段正式底稿与起版/渲染资产，按 ppt-deck-blueprints.json 蓝图执行两级自动风格路由、独立样张锁版 SHA-256 核验、原生可编辑 .pptx 生成与离线 L1/L2 质检。仅用于珠宝研发 6 类正式汇报 PPT（兼容旧 4 份）；严禁用于软件/SaaS/技术架构汇报或通用 PPT 美化。"
---

# 07 · 珠宝汇报 PPT 自动选版与原生出片（Deck Composer）

本技能归属 [jewelry-rd 领域包](../../README.md) 横向汇报能力。**新项目（layoutVersion 3.0）默认通过 `jewelry_v2.py v3-deck-plan/build/qa` 或 `jewelry_deck_plan.py --v3-proposal` 执行**：
- **完整项目（默认 `--scope full`）**：输出 **1 份**面向领导汇报的固定七章可编辑 PPTX（按新顺序 `01→07`：研发目标/市场研究/研发方向/产品设计与三维建模/产品规划/包装建议/营销建议；建议 8–12 页，结论优先、大图为主、文字精简）及同源 PDF，落盘 `08-整体提案/最终结果/<系列名>整体研发提案.{pptx,pdf}`，**禁止额外生成长版/短版/默认阶段册/重复报告**。
- **单独委托阶段方案（`--scope stage --stages 01..07`）**：自动读取 `ppt-deck-blueprints.json` 中 `stageDeckBlueprints`，按各阶段完整多页框架（01: 2–4 页、02: 6–8 页、03: 5–7 页、04: 12 步弹性分页、05: 7–9 页、06: 7–9 页、07: 7–9 页，仍支持 `slides_override` 增减）输出对应独立 PPTX，不强制七章/PDF、不反向触发其他阶段。
- 旧 2.x 项目的 6 份正式 `.pptx`（`01..06`）与 06 双版仅保持只读兼容（蓝图见 [ppt-deck-blueprints.json](../../references/ppt-deck-blueprints.json)，版式见 [ppt-layout-specs.md](../../references/ppt-layout-specs.md)，风格见 [ppt-style-presets.json](../../references/ppt-style-presets.json)）。

## 触发边界与防误触发隔离
- **正向触发**：上述 6 类珠宝研发正式汇报 PPT、两级自动选版与 §7 VI 资料核对、10 级素材真实性分级与 3 种出片状态（`内部评审版 / 正式提案版 / 最终批准版`）、珠宝 PPT 原生表格与防溢出/广告法 QA。
- **负向排除**：软件架构汇报、SaaS BP/融资路演、代码评审/迭代复盘、教学课件与非珠宝通用汇报；带复杂动效的网页演示文稿。
- **决策前置（与 Step 2 零重复衔接）**：运行 `jewelry_deck_plan.py` 前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §07 锁定汇报类型、模式（`--mode draft/final`）与风格路由（已全给或授权直通则 Fast-Pass 回显），Step 2 仅专注 `deck-outline.md` 与 `style-preview.html` 锁版。
- **本机技能分工**：`jewelry-vi-workflow` 管 VI 批量应用图与双语画册；`ppt-master` 管非珠宝通用 PPT 与 Beautify；`frontend-slides` 管网页演示；本技能严格交付原生可编辑 `.pptx`。

## 两级自动风格路由（防污染 + 冻结态硬校验）
1. **一级路由（§7 未冻结时）**：`jewelry_deck_plan.py` 剥离模板字段名与 §2 外观侵权避雷词后，对 `COLLECTION_BRIEF.md` §1–§5 加权打分命中 5 套预设（`oriental-heritage` / `quiet-luxury-lookbook` / `noir-haute-joaillerie` / `editorial-fashion-zine` / `executive-consulting`）。
2. **L2_VI_OVERRIDE** 仅 LOCKED-S5+ 且 §7 无占位、有 HEX 和中英字体时启用。保留 VI 原值和 VI_CONTRAST_WARN，仅演示层采用 Swiss 黑白排版。

## 四步防返工出片闭环
1. jewelry_deck_plan.py 按范围取五段底稿、预算、起版单、审计和包装规格。先列逐款必选槽，再排 deck-outline.md、deck-plan.json（provenance、inputHashes）及离线16:9 style-preview.html。draft 有名空框，final 缺图、缺冻结、核心缺值或三方失配 exit 1。
2. **Step 2 · 锁版**：逐页审 deck-outline.md 和 style-preview.html。暗图用 --hero-review 绑定页号、角色、SHA256、审阅人与文字避让，未确认白底。人工签 style-preview.lock.json（approved、previewHtmlSha256、planInputsSha256、planContentSha256、approvedBy、approvedDate），变更重签。
3. jewelry_pptx_build.py 核 style-preview.lock.json。chartSpec 先审后锁，原生可编辑图只嵌授权最小表，QA 与交付各验真源、关系、缓存及工作簿。--skip-preview-lock 仅草稿告警且 deliveryReady=false。final 缺图阻断，缺 python-pptx 返 exit 3 并提示 uv run --python 3.12 --with python-pptx。
4. **Step 4 · L1 全量质检（含原生表格）+ L2 视觉转图**：运行 `jewelry_deck_qa.py` 核验 OOXML 包/关系、文本形状与原生表格 `p:graphicFrame/a:tbl`（占位符/广告法/密度/溢出）、图片角色与纵横比；L2 转图前自动清理旧 `slide-*.png` 防污染，缺 `soffice`/`pdftoppm` 降级 `DEGRADED_STATIC_ONLY` 并置 `degraded=true` / `deliveryReady=false`。

## 珠宝 PPT 硬门禁（一票否决项）
1. **MD 萃取三不搬与语义保护**：① 过程审计日志/脚本回显严禁上正文；② 内页结论标题 `<=18` 字 + `3–4` 条短要点（每条 `<=25` 字），压缩禁截断金额/尺寸/否定词/风险限定语；③ `[NEED_UNLOCK]` 与 `[UNVERIFIED_NEEDS_BENCH_TEST]` **严禁剥离标签上正文**，完整原句统一沉淀至 Speaker Notes 与 `deck-outline.md` 备注栏。
2. **数据零编造与动态分页**：严禁硬编码假克重/假价格/假审计全绿；按真实产品家族与 SKU 动态增减页数，严禁凑页。
3. **反 AI 装饰与合规清零**：严禁标题下彩色横线、紫白渐变、重投影、拉伸变形图与广告法违禁词（含表格单元格）。

## 验证与交接（`--help` 黑盒先行）
```sh
python3 -B scripts/jewelry_deck_plan.py --v3-proposal <spec.json> --out-dir 08-整体提案/过程 --json
python3 -B scripts/jewelry_pptx_build.py --plan 08-整体提案/过程/v3-proposal-plan.json --out 08-整体提案/最终结果/<系列名>整体研发提案.pptx --json
python3 -B scripts/jewelry_deck_qa.py --v3-proposal --plan 08-整体提案/过程/v3-proposal-plan.json --pptx 08-整体提案/最终结果/<系列名>整体研发提案.pptx --json
```
- 过程文件落盘 `08-整体提案/过程/`，终版落盘 `08-整体提案/最终结果/<系列名>整体研发提案.{pptx,pdf}`（单独阶段方案落盘对应阶段 `最终结果/`；禁建 `DELIVERABLES/`，旧 2.x 项目仅只读兼容）；已通过质检按内容哈希复用（`--cache-file`），避免重复转图。

[XDECK-01 配图回填](../../references/v2/visual.md) 覆盖六册。骨架须留槽名与责任人，终稿从上游对象重算图槽。换版、撤权、少图、低清或图片未上页时退供稿，重签五锁并重跑构建、L1、L2 和交付复验。

## 新项目领导汇报与 8 份 PPT 框架规则（layoutVersion 3.0）
1. 完整系列默认输出**一份**可编辑 PPTX 及同源 PDF（`08-整体提案/最终结果/<系列名>整体研发提案.{pptx,pdf}`），**禁止额外生成长版、短版、默认阶段册及重复报告**（旧 6 份/06 双版仅作历史 2.x 项目只读兼容）。
2. 固定七大章节按新序（`01 研发目标` → `02 市场研究` → `03 研发方向` → `04 产品设计与三维建模` → `05 产品规划` → `06 包装建议` → `07 营销建议`），领导精华版建议 **8–12 页**灵活调整；单独委托阶段方案按 `stageDeckBlueprints` 完整多页框架出片（全部沿用黑白极简 7 类母版）。
3. 面向领导汇报：**结论优先、大图为主、文字精简**，内部汇报默认全量展示经营与合作数据（仅明确外发工厂/渠道时脱敏）；详表保留在对应业务文件夹。
4. 产品设计章节（第四章）重点展示**系列全貌、主推款、设计亮点及代表性结构图**；每款产品仍须输出独立三维结构平面图并落盘 `04-产品设计/最终结果/<款>/03-工程结构图/`，不要求全部塞进领导汇报 PPT。

PPT 默认黑白极简高奢画册，纯白或纯黑画布、高对比字、极细线、高留白。旧项目 06 双版共读 07-deck/editorial.json 的 skin，未填用 tokens.json 的 mono，显式可选 ivory、obsidian、gallery。实物包装与陈列道具色只作内容参考，禁止反向覆盖画布、文字和表头。
