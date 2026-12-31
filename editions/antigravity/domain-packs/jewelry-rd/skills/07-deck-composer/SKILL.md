---
name: jewelry-deck-composer
description: "SHIP jewelry-rd 横向技能 07：基于 COLLECTION_BRIEF.md、6 阶段正式底稿与起版/渲染资产，按 ppt-deck-blueprints.json 蓝图执行两级自动风格路由、独立样张锁版 SHA-256 核验、原生可编辑 .pptx 生成与离线 L1/L2 质检。仅用于珠宝研发 6 类正式汇报 PPT（兼容旧 4 份）；严禁用于软件/SaaS/技术架构汇报或通用 PPT 美化。"
---

# 07 · 珠宝汇报 PPT 自动选版与原生出片（Deck Composer）

本技能归属 [jewelry-rd 领域包](../../README.md) 横向汇报能力，遵循 **「全量正式底稿（含固定 5 段汇报摘要）+ 分类素材 → 里程碑确定性萃取 → 锁版出片」** 流水线，交付 6 份正式 `.pptx`（机器可读蓝图见 [ppt-deck-blueprints.json](../../references/ppt-deck-blueprints.json)，版式指标见 [ppt-layout-specs.md](../../references/ppt-layout-specs.md)，风格与几何上限见 [ppt-style-presets.json](../../references/ppt-style-presets.json)）：
- `01-市场洞察与研发立项方案.pptx`（`market-research`）｜`02-系列商品规划与商业可行性方案.pptx`（`product-planning`）｜`03-系列创意与产品设计方案.pptx`（`product-design`，按真实产品家族展开）｜`04-产品工程与起版评审方案.pptx`（`3d-prototyping`，兼容 `design-3d-proposal`，支持 `V1` 起版前/`V2` 样品回版双态 + 7 级工程成熟度）｜`05-品牌体验与上市推广方案.pptx`（`vi-packaging-marketing`，兼容 `packaging-marketing`/`collection-vi`）｜`06-系列研发与商业上市总方案.pptx`（`master-proposal`，九章唯一归属去重 + 10 类过程噪音剔除）。

## 触发边界与防误触发隔离
- **正向触发**：上述 6 类珠宝研发正式汇报 PPT、两级自动选版与 §7 VI 覆盖、10 级素材真实性分级与 3 种出片状态（`内部评审版 / 正式提案版 / 最终批准版`）、珠宝 PPT 原生表格与防溢出/广告法 QA。
- **负向排除**：软件架构汇报、SaaS BP/融资路演、代码评审/迭代复盘、教学课件与非珠宝通用汇报；带复杂动效的网页演示文稿。
- **决策前置（与 Step 2 零重复衔接）**：运行 `jewelry_deck_plan.py` 前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §07 锁定汇报类型、模式（`--mode draft/final`）与风格路由（已全给或授权直通则 Fast-Pass 回显），Step 2 仅专注 `deck-outline.md` 与 `style-preview.html` 锁版。
- **本机技能分工**：`jewelry-vi-workflow` 管 VI 批量应用图与双语画册；`ppt-master` 管非珠宝通用 PPT 与 Beautify；`frontend-slides` 管网页演示；本技能严格交付原生可编辑 `.pptx`。

## 两级自动风格路由（防污染 + 冻结态硬校验）
1. **一级路由（§7 未冻结时）**：`jewelry_deck_plan.py` 剥离模板字段名与 §2 外观侵权避雷词后，对 `COLLECTION_BRIEF.md` §1–§5 加权打分命中 5 套预设（`oriental-heritage` / `quiet-luxury-lookbook` / `noir-haute-joaillerie` / `editorial-fashion-zine` / `executive-consulting`）。
2. **二级路由（`L2_VI_OVERRIDE`）**：**仅当 `COLLECTION_BRIEF.md` 状态达 `LOCKED-S5+` 且 §7 无未填占位、同时明示有效 HEX 色板与中英文字体角色时生效**；对比度低于 WCAG 门槛报 `VI_CONTRAST_WARN`，**严禁静默篡改品牌色**。

## 四步防返工出片闭环
1. **Step 1 · 蓝图萃取与双档门禁**：运行 `jewelry_deck_plan.py` 解析 `COLLECTION_BRIEF.md`、6 阶段正式底稿固定 5 段摘要（`## 汇报结论/关键数据/精选素材/待决策项/证据来源`）、`bom-budget.json`、`FACTORY_TECH_PACK.json`、`audit.json` 与 `packaging-spec.json`，同步生成 `deck-outline.md`、`deck-plan.json`（含每页 `provenance` 与 `inputHashes`）及零外链 16:9 `style-preview.html`。默认 `--mode draft`（零硬编码假数，缺项标 `[UNKNOWN]`，`deliveryReady=false`）；正式交付必开 `--mode final`（缺核心数据/必选图/前置未冻结/财务三方失配即 `exit 1`）。
2. **Step 2 · ⛔ 阻塞门禁：大纲审阅 + 独立锁版回执 `style-preview.lock.json`**：向决策者展示 `deck-outline.md` 与 `style-preview.html`（画面零元文本泄露）；拍板后签署 `style-preview.lock.json`（含 `approved: true`、`previewHtmlSha256`、`planInputsSha256`、`approvedBy`、`approvedDate`）。上游文件任一改动将自动触发 `PREVIEW_LOCK_UPSTREAM_DRIFT` 阻断盲出。
3. **Step 3 · 原生可编辑 `.pptx` 合成**：运行 `jewelry_pptx_build.py` 强制核验 `style-preview.lock.json`（草稿调试可显式传 `--skip-preview-lock` 但告警且 `deliveryReady=false`）；`final` 模式缺图硬阻断禁画静默留白框；缺失 `python-pptx` 优雅返 `exit 3` 与 `uv run --python 3.12 --with python-pptx` 命令。
4. **Step 4 · L1 全量质检（含原生表格）+ L2 视觉转图**：运行 `jewelry_deck_qa.py` 核验 OOXML 包/关系、文本形状与原生表格 `p:graphicFrame/a:tbl`（占位符/广告法/密度/溢出）、图片角色与纵横比；L2 转图前自动清理旧 `slide-*.png` 防污染，缺 `soffice`/`pdftoppm` 降级 `DEGRADED_STATIC_ONLY` 并置 `degraded=true` / `deliveryReady=false`。

## 珠宝 PPT 硬门禁（一票否决项）
1. **MD 萃取三不搬与语义保护**：① 过程审计日志/脚本回显严禁上正文；② 内页结论标题 `<=18` 字 + `3–4` 条短要点（每条 `<=25` 字），压缩禁截断金额/尺寸/否定词/风险限定语；③ `[NEED_UNLOCK]` 与 `[UNVERIFIED_NEEDS_BENCH_TEST]` **严禁剥离标签上正文**，完整原句统一沉淀至 Speaker Notes 与 `deck-outline.md` 备注栏。
2. **数据零编造与动态分页**：严禁硬编码假克重/假价格/假审计全绿；按真实产品家族与 SKU 动态增减页数，严禁凑页。
3. **反 AI 装饰与合规清零**：严禁标题下彩色横线、紫白渐变、重投影、拉伸变形图与广告法违禁词（含表格单元格）。

## 验证与交接（`--help` 黑盒先行）
```sh
python3 -B scripts/jewelry_deck_plan.py --help
python3 -B scripts/jewelry_pptx_build.py --check-env --json
python3 -B scripts/jewelry_deck_qa.py --help
```
- 过程文件落盘 `07-deck/`，审定终版 6 份 `.pptx` 归集至 `DELIVERABLES/01-全套汇报PPT/` 并经 `jewelry_media_audit.py --formal-deliverables` 核验；交接状态登记至 [HANDOFF.md](../../templates/HANDOFF.md)。
