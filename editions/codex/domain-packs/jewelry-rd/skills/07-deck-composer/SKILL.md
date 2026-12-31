---
name: jewelry-deck-composer
description: "SHIP jewelry-rd 横向技能 07：基于 COLLECTION_BRIEF.md 与起版/渲染资产，执行两级自动风格路由、1 页可视化风格样张锁版、原生可编辑 .pptx 生成与离线 L1/L2 质检。仅用于珠宝研发 4 类汇报 PPT；严禁用于软件/SaaS/技术架构汇报或通用 PPT 美化。"
---

# 07 · 珠宝汇报 PPT 自动选版与原生出片（Deck Composer）

本技能归属 [jewelry-rd 领域包](../../README.md) 横向汇报能力，严格遵循 **「先全量 MD + 分类素材 → 里程碑萃取提炼 → 规范排 PPT」** 解耦流水线：各阶段专注写透详版 MD 与分类沉淀资产，本技能在 4 个收尾里程碑触发萃取并交付 4 份正式 `.pptx`——阶段 `01` 完 → `01-市场调研报告.pptx`（`market-research`）、阶段 `02+03+04` 完 → `02-设计与起版提案.pptx`（`design-3d-proposal`）、阶段 `05+06` 完 → `03-包装与推广方案.pptx`（`packaging-marketing`，兼容别名 `collection-vi`）、全案终结 → `04-系列研发总方案.pptx`（`master-proposal`）。执行前按需读取 [ppt-layout-specs.md](../../references/ppt-layout-specs.md) 与 [ppt-style-presets.json](../../references/ppt-style-presets.json)。

## 触发边界与防误触发隔离
- **正向触发**：珠宝市场调研报告 PPT、首饰设计与 3D 棚拍提案 PPT、珠宝系列 VI 规范方案 PPT、珠宝系列全案总方案 PPT、两级自动选版与 VI 色板继承、珠宝 PPT 防溢出与广告法合规 QA。
- **负向排除**：软件架构汇报、SaaS BP/融资路演、代码评审/迭代复盘、教学课件与非珠宝通用汇报；带复杂动效的网页演示文稿。
- **决策前置（与 Step 2 零重复衔接）**：运行 `jewelry_deck_plan.py` 前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §07 锁定汇报类型、风格路由与缺图兜底（已全给或授权直通则 Fast-Pass 回显），Step 2 仅专注大纲与 1 页 `style-preview.html` 样张锁版。
- **本机技能清晰分工**：
  - `jewelry-vi-workflow`：负责基于 LOGO/母形批量 AI 生图与精选图双语画册；若阶段 5 已产精选图，可作为素材目录输入本技能。
  - `ppt-master`：负责非珠宝通用 PPT、现有杂乱 `.pptx` 1:1 美化重排（Beautify）或配音视频导出。
  - `frontend-slides`：负责交付可交互单文件 HTML 网页演示文稿；本技能最终交付严格为原生可编辑 `.pptx`。

## 两级自动风格路由
1. **一级路由（阶段 01–04，VI 未定稿）**：由 `jewelry_deck_plan.py` 扫描 `COLLECTION_BRIEF.md` §1–§5 信号词，按确定性加权打分匹配 5 套珠宝高定预设：`oriental-heritage`（东方典藏）、`quiet-luxury-lookbook`（静奢画册）、`noir-haute-joaillerie`（暗调高珠）、`editorial-fashion-zine`（潮流杂志）、`executive-consulting`（咨询决策）。
2. **二级路由（阶段 05 VI 定稿后）**：检测到 `COLLECTION_BRIEF.md` §7 已冻结有效 HEX 色板与中英文字体时，自动以系列专属 VI 覆盖色板与字体（`L2_VI_OVERRIDE`），同时保留版式网格、字号阶梯、留白与防溢出门禁；若 VI 配色对比度低于 WCAG 门槛则输出 `VI_CONTRAST_WARN` 建议，**严禁静默篡改品牌色**。

## 四步防返工出片闭环
1. **Step 1 · 里程碑萃取与自动选版**：运行 `jewelry_deck_plan.py` 萃取真相源与精选素材，同步输出显式绑定每页结论标题、短要点、精选素材路径与 Notes 摘要的 `deck-outline.md`、结构化 `deck-plan.json` 与 1 页零外链 16:9 静态 `style-preview.html`。
2. **Step 2 · ⛔ 阻塞门禁：萃取大纲 + 1 页风格样张锁版**：向决策者展示 `deck-outline.md` 逐页萃取大纲与 `style-preview.html`（可用浏览器或本机 `playwright-cli` 截图确认；画面仅含真实系列内容，**严禁泄露**“样张/模板/Option A/preset”等内部元文本）。未经明确拍板不得批量扩页（除非当次指令显式要求跳过样张确认）。
3. **Step 3 · 原生可编辑 `.pptx` 合成**：运行 `jewelry_pptx_build.py`（主引擎 `python-pptx`，精确锁定 `<a:ea>`/`<a:latin>` 字体、等比置图，并将 `notesSummary` 透传写入 Speaker Notes）。若缺 `python-pptx`，脚本优雅返回 `exit 3` 诊断 JSON 与 `uv run --python 3.12 --with python-pptx` 一键命令，绝不抛 Traceback。
4. **Step 4 · L1 离线质检 + 可选 L2 视觉降级 QA**：运行 `jewelry_deck_qa.py`（纯标准库核验 OOXML 完整性、占位符清零、色板/东亚字体、文本框溢出与碰撞、图片纵横比与广告法违禁词）；若本机无 `soffice`/`pdftoppm`，L2 自动降级为 `DEGRADED_STATIC_ONLY`（默认 `exit 0`，`--require-visual-render` 返回 `exit 3`）。

## 珠宝 PPT 硬门禁（一票否决项）
1. **MD 萃取三不搬（核心减脂铁律）**：① 过程审计日志、脚本 stdout 与修改流水严禁搬上正文页（仅提炼结论入备注 Notes）；② 详版 MD 长段落严禁照搬，单页强制压缩为 **「结论型标题 `<=18` 字 + `3–4` 条短要点（每条 `<=25` 字）」或对比表/KPI 卡**；③ `[NEED_UNLOCK]` 等待解锁详情不占主画面，统一沉淀至 Speaker Notes 与 `deck-outline.md` 备注栏。
2. **数据零编造**：克重、价格带、毛利率、检测机构与公差必须 100% 与 `COLLECTION_BRIEF.md` 及 `FACTORY_TECH_PACK.json` 一致；缺失项标 `[UNKNOWN]` 或 `[NEED_UNLOCK]`。
3. **反 AI 廉价装饰清零**：严禁标题下彩色装饰横线、紫白渐变、重投影、正文居中/全加粗、拉伸变形产品图与促销贴纸。
4. **广告法零禁词与 6 视角完整**：`jewelry_deck_qa.py` 检出违禁词、未替换占位符、严重溢出/碰撞或图片失真即 `BLOCKED`。

## 验证与交接（`--help` 黑盒先行）
```sh
python3 -B scripts/jewelry_deck_plan.py --help
python3 -B scripts/jewelry_pptx_build.py --check-env --json
python3 -B scripts/jewelry_deck_qa.py --help
```
- 交付后在 [HANDOFF.md](../../templates/HANDOFF.md) 记录已确认风格档位、页数、`.pptx` 路径与 QA 报告状态；过程文件落盘 `07-deck/`，4 份审定终版 `.pptx` 归集至 `DELIVERABLES/01-全套汇报PPT/`（见 [project-layout.md](../../references/project-layout.md)）。
