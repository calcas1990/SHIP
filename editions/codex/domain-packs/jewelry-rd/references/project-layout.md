# 珠宝系列项目目录骨架与存量接盘规范

本规范适用于 [jewelry-rd 领域包](../README.md) 全阶段落盘：统一编号抽屉与正式底稿、隔离过程废稿、收敛四大终稿出口、硬禁 `.blend1` 残留，并规范存量接盘与冲突前置裁决。

## 1. 统一编号目录骨架与正式底稿路径

项目根目录仅留 `COLLECTION_BRIEF.md` 与 `HANDOFF.md`，其余按抽屉落盘，严禁根目录平铺草稿、散图或脚本：

```text
<collection-project-root>/
├── COLLECTION_BRIEF.md  # 单一真相源（01→06 逐段冻结）
├── HANDOFF.md  # 跨阶段/跨 AI 交接卡（<=40 行 / <=1536B / 8 槽位）
├── 00-待老板确认/  # 滚动审阅暂存区（发 Gate 卡前清空刷新，仅放本轮副本 + 00-先看这里.html，结项清空）
├── 00-reference-readonly/  # 存量接盘与参考原件只读仓（严禁改写）
│   ├── raw_archive/  # 原始文件包原样解包留底
│   ├── selected_hero_refs/  # 精选 3–6 张标杆图/实拍/标杆 .blend
│   └── CONFLICT_DECISIONS.md  # 原稿冲突前置裁决表（开工前签字生效）
├── 01-market-research/  # 阶段 1：01-market-research.md（含固定 5 段汇报摘要）
├── 02-product-planning/  # 阶段 2：02-product-planning.md + bom-budget.json
├── 03-design/  # 阶段 3：03-product-design.md + 按款号分抽屉 <sku>/
│   └── <sku>/{sketches/, concept_renders/, tech_drawings/}  # 草图 / 3A 正交母图 / 3B 0.05mm 三视图
├── 04-3d-cad/  # 阶段 4：04-prototyping-review.md + 按款号分抽屉 <sku>/（禁 .blend1）
│   └── <sku>/{blend/, stl/, studio_renders/, media_anchors/, videos/}  # v01..v04 / STL+起版单+audit / 6视角 / 锚点 / 视频
├── 05-vi-packaging/  # 阶段 5：05-vi-packaging.md + 分类资产
│   └── {vi_system/, packaging/packaging-spec.json, display/<job-id>/}  # VI / 包装与国标 / 陈列(误差<=25%)
├── 06-marketing/  # 阶段 6：06-marketing-promotion.md + 分类资产
│   └── {copy_and_pr/, wearing_shots/<job-id>/, scene_shots/<job-id>/, videos/}  # 文案公关 / 佩戴 / 场景 / 短视频
├── 07-deck/  # 阶段 7：6 份正式 .pptx、deck-plan.json、deck-outline.md、style-preview.html、style-preview.lock.json、qa-renders/
├── DELIVERABLES/  # 四大终稿一键打包出口（仅放经审定全绿终稿）
│   ├── 01-全套汇报PPT/  # 6 份正式 .pptx（01市场洞察..06系列总方案；兼容旧 4 份映射）
│   ├── 02-给工厂起版包/  # FACTORY_TECH_PACK.json、*_ref_mm.stl、3B 工程图、打样清单、6 视角精渲
│   ├── 03-给品牌与宣发包/  # VI 规范、packaging-spec.json、终端陈列图、合规文案与公关资料包
│   └── 04-视觉与视频资产包/  # 终稿效果图、佩戴图、场景图、6 视角棚拍与视频成片
└── _archive_and_scripts/  # 过程隔离区：一次性脚本、废稿迭代、打回重绘旧图与中间对比图
```

> 显式路径提示：`03-design/<sku>/` 下含 `sketches/`、`concept_renders/`、`tech_drawings/`；`04-3d-cad/<sku>/` 下含 `blend/`、`stl/`、`studio_renders/`、`media_anchors/`、`videos/`；`05-vi-packaging/` 下含 `vi_system/`、`packaging/`、`display/`；`06-marketing/` 下含 `copy_and_pr/`、`wearing_shots/`、`scene_shots/`、`videos/`。

## 2. 终稿交付窗口、过程隔离与 `.blend1` 硬禁令

1. **四大终稿出口（`DELIVERABLES/`）**：过程迭代留存 `01`–`07` 溯源；仅经人工拍板且门禁全绿终稿归集至 `DELIVERABLES/` 下四大目录（`--formal-deliverables` 真核验 6 份真 OOXML PPTX，兼容旧 4 份并告警）。
2. **过程产物隔离（`_archive_and_scripts/`）**：临时脚本、否决白模截图、比例误差超 `25%` 打回 AI 图与过期草稿统一移入 `_archive_and_scripts/`，禁混入阶段主目录或 `DELIVERABLES/`。
3. **自动备份硬禁令**：严禁工作目录保留 `*.blend1`/`*.blend2`/`*.blend@`、`*.tmp`、`.DS_Store`；`blend/` 仅留语义化里程碑（`v01_blockout..v04_render.blend`）。仅 `00-reference-readonly/raw_archive/` 历史备份按只读告警留痕。

## 3. 存量老项目接盘标准入口

1. **原件只读解包**：旧压缩包、旧稿与 `.blend` 原样解包至 `00-reference-readonly/raw_archive/` 只读留底；任何编辑须复制至对应阶段抽屉，严禁覆盖原件。
2. **精选参考夹（`selected_hero_refs/`）**：开工前精选 **`3–6` 张**标杆图/实拍放入 `00-reference-readonly/selected_hero_refs/`，按 `01_silhouette.*`、`02_finish.*`、`03_setting.*` 编号标注用途。
3. **冲突前置裁决表（`CONFLICT_DECISIONS.md`）**：存量项目须在 `COLLECTION_BRIEF.md` 标 `模式：takeover` 并配此表；冲突项单选拍板签字后方可进 03A/04，无冲突须显式签署 `无冲突 / NO_CONFLICT` + 签字人与日期：

| 冲突编号 | 冲突维度 | 原稿既有值（附文件名） | 新需求 / 门禁要求 | 克重与 BOM 代价 | 拍板裁决（二选一） |
|---|---|---|---|---|---|
| `C-01` | 尺寸 / 石数 / 材质 / 工艺 | 例：原稿 14 颗副石、实心背 | 例：预算限 10 颗、需镂空减重 | 净重差 ±0.6g / BOM 差 ¥380 | `[ ] 以原稿为准` / `[ ] 以新需求为准` |

## 4. 滚动审阅暂存区（`00-待老板确认/`）与一屏看板

1. **刷新副本**：停在 Gate 发决策卡前，运行 `python3 -B scripts/jewelry_media_audit.py --project-root <dir> --build-review-board <spec.json>` 清空刷新 `00-待老板确认/`，仅拷入本轮待审副本并改用中文编号名（如 `01-主推款白模4视角.png`、`02-市场调研与立项方案.pptx`），严禁改动 `01..07/` 原件。
2. **纯离线一屏看板（`00-先看这里.html`）**：由上述子命令确定性生成零外链、零 CDN 离线 HTML，一屏含四段：本轮大白话摘要、克重/成本/毛利与风险卡片、相对路径图片网格与非图文件卡片、选择题通俗利弊对照表。
3. **结项清空与门禁**：拍板进下一轮即覆盖刷新；终稿交付前运行 `--clear-review-staging` 清空，禁混入 `DELIVERABLES/`。常规 `--check-hygiene` 放行该目录（仍拦 `.blend1`/`.tmp`）；`--formal-deliverables` 默认硬阻断残留。
