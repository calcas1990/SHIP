# SHIP 可选领域扩展包 · `jewelry-rd`（珠宝全链路研发）

本领域包与 [SHIP 通用内核](../../skills/ship/SKILL.md) 完全解耦：**仅当用户显式发起珠宝/首饰系列研发、克重 BOM 核算、宝石镶嵌结构设计、Blender 珠宝 3D 起版、系列 VI/包装或珠宝合规推广时按阶段按需挂载**。软件代码仓库、SaaS、App/Web 与硬件固件工程零挂载、零上下文税，且严禁改动 18 阶段软件内核。

## 1. jewelry-rd 2.0.0 与新项目默认行为（layoutVersion 3.0）

新任务从 [公共底盘](entry/L0.md) 按交付物选卡，入口为 `scripts/jewelry_v2.py`。新项目默认启用统一中文目录（`00-原始资料..08-整体提案` + `99-系统管理`、每阶段仅 `过程`/`最终结果` 两层、逐款 `01-设计图..09-工厂起版资料`）、**先 04 产品设计再 05 产品规划**、每阶段先搜索查证与带「★」确认卡、M1–M4 渠道 8 表《产品规划总表.xlsx》配货去重、六面纯白正交图、单条 15–20s 4K 16:9 纯音乐展示片（归 07 营销建议）、AI 商业视觉（归 06 包装建议）及**单份七章整体研发提案 PPTX + 同源 PDF**（并内置 01–07 各阶段完整多页 PPT 蓝图）。旧 2.x 英文目录项目只读兼容，不原位迁移。下表保留旧六阶段脚本映射供兼容调用：

| 阶段 | 技能卡入口 | 核心职责与硬门禁 | 配套 L0 脚本 |
|---|---|---|---|
| `01` | [市场调研](skills/01-market-research/SKILL.md) | 5 竞品材质×克重×价带拆解、基准金价、外观维权禁区、社媒词挖掘 | `jewelry_gate_check.py --stage 01` |
| `02` | [产品规划](skills/02-product-planning/SKILL.md) | 系列定位、SKU 金字塔、克重/BOM/毛利红线、MOQ 与 6 大规划反模式 | `jewelry_weight_bom.py` |
| `03` | [产品设计](skills/03-product-design/SKILL.md) | 视觉哲学与母形 DNA、莫氏硬度/耐热性镶嵌门禁、人体工学与三视图 | `jewelry_gate_check.py --stage 03` |
| `04` | [3D 建模与起版](skills/04-3d-prototyping/SKILL.md) | Blender MCP 建模、水密/壁厚/宝石干涉审计、六面纯白图、15–20s 纯音乐产品展示片（F06）与起版单 | `blender_jewelry_audit.py` + `blender_video_reel.py` + `jewelry_weight_bom.py` |
| `05` | [系列 VI 与包装](skills/05-collection-vi-packaging/SKILL.md) | 系列 VI 色板字体、包装公差与防氧化内衬、印后工艺、国标印记挂牌合规与按需 Excel 清单 | `jewelry_gate_check.py --stage 05` + `jewelry_media_audit.py` |
| `06` | [推广宣传](skills/06-marketing-promotion/SKILL.md) | 主叙事与详情页文案、AI 商业视觉（三类图像源，禁三维假人/场景）、去 AI 味、广告法零禁词 | `jewelry_gate_check.py --stage 06` + `jewelry_media_audit.py` |
| `07`（横向） | [汇报 PPT 出片](skills/07-deck-composer/SKILL.md) | 3.0 默认单份七章领导提案（8–12 页）+ 同源 PDF；单独委托支持 `--scope stage` 独立出片（旧 6 份只读兼容） | `jewelry_v2.py` + `jewelry_deck_plan.py` + `jewelry_pptx_build.py` + `jewelry_deck_qa.py` |

## 2. 单一真相源（SSOT）与交接契约

- 总控独写 [COLLECTION_BRIEF.md](templates/COLLECTION_BRIEF.md) 冻结段及范围，角色交差异摘要，决策人签版。改金重、毛利、材质或禁区重开上游。
- 总控独写 [HANDOFF.md](templates/HANDOFF.md) 八槽 ≤40行且≤1536B，按需 /compact。部分范围单验，不冒全案。
- **工厂起版交接**：阶段 4 交付 [FACTORY_TECH_PACK.json](templates/FACTORY_TECH_PACK.json) 与 6 视角 Cycles 渲染图，严守 [Blender 与工厂 CAD 责任边界](references/factory-cad-boundary.md)。
- **决策前置与循证纪律**：各阶段动工/消耗算力前按 [决策前置协议](references/decision-checkpoints.md) 只问未决项（已给全答案或授权直通走 Fast-Pass 回显）；工艺标准与极限参数严守 [循证工艺规范](references/evidence-grounding.md) 与 [工艺标准矩阵](references/craft-standards-matrix.json)。
- **项目目录与存量兼容**：新项目按 [统一中文文件结构](references/project-layout.md) 落盘至 `00..08` 与 `99-系统管理/`，严禁保留 `.blend1` 与根目录散落技术文件；存量 2.x 项目只读兼容不写回。

## 3. 确定性 L0 工具链（`--help` 黑盒先行，离线与原生边界如实界定）

- **纯标准库离线能力（零外部依赖）**：全部 8 个脚本的 `--help`、环境探测、规则/BOM/流式 RGBA Hard Mask/正式交付机审、PPT 蓝图规划、`deck-outline.md`/`style-preview.html` 生成、`--dry-run-layouts` 几何自检与 L1 OOXML（含原生表格）静态 QA 均 100% 纯 Python 3 标准库离线运行。
- **可选本机原生工具（缺失时优雅降级 `exit 3` 或 `degraded: true` 且 `deliveryReady: false`）**：原生 `.pptx` 写出依赖 `python-pptx`（建议 `uv run --python 3.12 --with python-pptx`）；3D 实景审计与渲染依赖本机 `Blender`；视频探针/合片依赖 `ffprobe`/`ffmpeg`；PPT L2 视觉转图依赖 `LibreOffice (soffice)` + `poppler (pdftoppm)`。

```sh
python3 -B scripts/jewelry_gate_check.py --help
python3 -B scripts/jewelry_weight_bom.py --help
python3 -B scripts/blender_jewelry_audit.py --help
python3 -B scripts/blender_video_reel.py --check-env --json
python3 -B scripts/jewelry_media_audit.py --help
python3 -B scripts/jewelry_deck_plan.py --help
python3 -B scripts/jewelry_pptx_build.py --check-env --json
python3 -B scripts/jewelry_deck_qa.py --help
```

- **参考数据表**：[贵金属与宝石物理参数表](references/jewelry-materials.json)、[工程公差与合规规则表](references/engineering-gates.json)、[行业标准单一权威源](references/standards-registry.json)、[通用职责角色定义](references/v2/roles.json)、[循证工艺标准矩阵](references/craft-standards-matrix.json)、[循证工艺与参数溯源规范](references/evidence-grounding.md)、[全流程决策前置交互协议](references/decision-checkpoints.md)、[Blender 15 秒 3D 产品视频规范](references/3d-video-turntable-spec.md)、[高保真推广视觉锁定与统一媒体审计规范](references/high-fidelity-media-lock.md)、[PPT 蓝图总控表](references/ppt-deck-blueprints.json)、[PPT 风格预设与路由规则](references/ppt-style-presets.json)、[PPT 版式与中文排版规范](references/ppt-layout-specs.md)、[项目目录与存量接盘规范](references/project-layout.md)。
- **3D 执行规范**：[Blender MCP 建模与分层渲染纪律](references/blender-mcp-discipline.md)。

## 4. 防误触发与可选本机技能联动

- **负向硬隔离**：凡涉及代码仓库、API/数据库、SwiftUI/React 前端、DMG 封装或软件 `16-publish` 的任务，一律不激活本包。
- **可选下游联动**：本机若已安装 `personal-design-taste`、`jewelry-vi-workflow`（VI 批量出图与双语 PPT）或 `jewelry-tvc-storyboard`（15s/30s 九宫格视频分镜），可在阶段 5/6 获授权后按需联动；未安装时直接按本包内置规范独立闭环。

单系列、整店或首店按需查 references/v2/production.md。新项目完整系列默认仅输出一份面向领导汇报的七章（01→07：研发目标/市场研究/研发方向/产品设计与三维建模/产品规划/包装建议/营销建议）可编辑 PPTX + 同源 PDF（建议 8–12 页灵活调整，结论优先、大图为主、文字精简；每款独立三维结构平面图落盘 `04-产品设计/最终结果/<款>/03-工程结构图/`，PPT 第四章展示系列全貌、主推款、设计亮点与代表性结构图；详细数据留在对应业务文件夹）；旧项目 06 双版仅只读兼容。
