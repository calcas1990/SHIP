# SHIP V1.0 可选领域扩展包 · `jewelry-rd`（珠宝全链路研发）

本领域包与 [SHIP 通用内核](../../skills/ship/SKILL.md) 完全解耦：**仅当用户显式发起珠宝/首饰系列研发、克重 BOM 核算、宝石镶嵌结构设计、Blender 珠宝 3D 起版、系列 VI/包装或珠宝合规推广时按阶段按需挂载**。软件代码仓库、SaaS、App/Web 与硬件固件工程零挂载、零上下文税，且严禁改动 18 阶段软件内核。

## 1. 六阶段流水线与按需加载入口

| 阶段 | 技能卡入口 | 核心职责与硬门禁 | 配套 L0 脚本 |
|---|---|---|---|
| `01` | [市场调研](skills/01-market-research/SKILL.md) | 5 竞品材质×克重×价带拆解、基准金价、外观维权禁区、社媒词挖掘 | `jewelry_gate_check.py --stage 01` |
| `02` | [产品规划](skills/02-product-planning/SKILL.md) | 系列定位、SKU 金字塔、克重/BOM/毛利红线、MOQ 与 6 大规划反模式 | `jewelry_weight_bom.py` |
| `03` | [产品设计](skills/03-product-design/SKILL.md) | 视觉哲学与母形 DNA、莫氏硬度/耐热性镶嵌门禁、人体工学与三视图 | `jewelry_gate_check.py --stage 03` |
| `04` | [3D 建模与起版](skills/04-3d-prototyping/SKILL.md) | Blender MCP 建模、水密/壁厚/宝石干涉审计、克重核算、分层渲染、15s 视频与锚点 | `blender_jewelry_audit.py` + `blender_video_reel.py` + `jewelry_weight_bom.py` |
| `05` | [系列 VI 与包装](skills/05-collection-vi-packaging/SKILL.md) | 系列 VI 色板字体、包装公差与防氧化内衬、印后工艺、国标印记挂牌合规 | `jewelry_gate_check.py --stage 05` + `jewelry_media_audit.py` |
| `06` | [推广宣传](skills/06-marketing-promotion/SKILL.md) | 主叙事与详情页文案、高保真视觉锁版、去 AI 味、中文社媒矩阵、广告法零禁词 | `jewelry_gate_check.py --stage 06` + `jewelry_media_audit.py` |
| `07`（横向） | [汇报 PPT 出片](skills/07-deck-composer/SKILL.md) | 4 类珠宝汇报两级自动选版、1 页样张锁版、原生 `.pptx` 合成与 L1/L2 质检 | `jewelry_deck_plan.py` + `jewelry_pptx_build.py` + `jewelry_deck_qa.py` |

## 2. 单一真相源（SSOT）与交接契约

- **单一真相源**：每个系列项目维护唯一 [COLLECTION_BRIEF.md](templates/COLLECTION_BRIEF.md)，按 `01 → 06` 逐段冻结。下游只读上游冻结值；需突破克重、毛利、材质或外观禁区须人工签字并重开上游门禁。
- **跨阶段 / 跨 AI 交接**：遵循 [HANDOFF.md](templates/HANDOFF.md)（严格 `<= 40 行`、对齐 SHIP 8 槽位契约 `< 1.5KB`），阶段末刷新并按需 `/compact` 或新开会话。
- **工厂起版交接**：阶段 4 交付 [FACTORY_TECH_PACK.json](templates/FACTORY_TECH_PACK.json) 与 6 视角 Cycles 渲染图，严守 [Blender 与工厂 CAD 责任边界](references/factory-cad-boundary.md)。
- **决策前置与循证纪律**：各阶段动工/消耗算力前按 [决策前置协议](references/decision-checkpoints.md) 抛出 2–4 题结构化选择题（已给全答案或授权直通走 Fast-Pass 回显）；工艺标准与极限参数严守 [循证工艺规范](references/evidence-grounding.md) 与 [工艺标准矩阵](references/craft-standards-matrix.json)。
- **项目目录与存量接盘**：统一按 [项目目录与存量接盘规范](references/project-layout.md) 落盘至 `00..07`、`DELIVERABLES/` 与 `_archive_and_scripts/`，严禁保留 `.blend1`，老项目接盘先只读解包并签原稿冲突前置裁决表。

## 3. 确定性 L0 工具链（`--help` 黑盒先行，零外部依赖）

所有脚本基于 Python 3 标准库实现，无 `bpy` 环境下亦可离线运行：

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

- **参考数据表**：[贵金属与宝石物理参数表](references/jewelry-materials.json)、[工程公差与合规规则表](references/engineering-gates.json)、[循证工艺标准矩阵](references/craft-standards-matrix.json)、[循证工艺与参数溯源规范](references/evidence-grounding.md)、[全流程决策前置交互协议](references/decision-checkpoints.md)、[Blender 15 秒 3D 产品视频规范](references/3d-video-turntable-spec.md)、[高保真推广视觉锁定与统一媒体审计规范](references/high-fidelity-media-lock.md)、[PPT 风格预设与路由规则](references/ppt-style-presets.json)、[PPT 版式与中文排版规范](references/ppt-layout-specs.md)、[项目目录与存量接盘规范](references/project-layout.md)。
- **3D 执行规范**：[Blender MCP 建模与分层渲染纪律](references/blender-mcp-discipline.md)。

## 4. 防误触发与可选本机技能联动

- **负向硬隔离**：凡涉及代码仓库、API/数据库、SwiftUI/React 前端、DMG 封装或软件 `16-publish` 的任务，一律不激活本包。
- **可选下游联动**：本机若已安装 `personal-design-taste`、`jewelry-vi-workflow`（VI 批量出图与双语 PPT）或 `jewelry-tvc-storyboard`（15s/30s 九宫格视频分镜），可在阶段 5/6 获授权后按需联动；未安装时直接按本包内置规范独立闭环。
