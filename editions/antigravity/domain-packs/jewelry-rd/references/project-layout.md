# 珠宝系列项目目录骨架与存量接盘规范

本规范适用于 [jewelry-rd 领域包](../README.md) 全阶段落盘：统一编号抽屉、隔离过程废稿、收敛四大终稿出口、硬禁 `.blend1` 残留，并规范存量接盘与冲突前置裁决。

## 1. 统一编号目录骨架与过程资产抽屉

项目根目录仅留 `COLLECTION_BRIEF.md` 与 `HANDOFF.md`，其余全部按抽屉落盘，严禁根目录平铺草稿、散图或脚本：

```text
<collection-project-root>/
├── COLLECTION_BRIEF.md  # 单一真相源（01→06 逐段冻结）
├── HANDOFF.md  # 跨阶段/跨 AI 交接卡（<=40 行 / <=1536B / 8 槽位）
├── 00-reference-readonly/  # 存量接盘与参考原件只读仓（严禁就地改写）
│   ├── raw_archive/  # 原始文件包原样解包留底
│   ├── selected_hero_refs/  # 精选 3–6 张标杆图/实拍/标杆 .blend（附编号用途）
│   └── CONFLICT_DECISIONS.md  # 原稿冲突前置裁决表（开工前签字生效）
├── 01-market-research/  # 阶段 1：研发目标任务书、市场研究、自有资源与能力分析
├── 02-product-planning/  # 阶段 2：主推/辅助/促销 SKU 矩阵、分批上市计划、bom-budget.json
├── 03-design/<sku>/  # 阶段 3（按款号分抽屉）：
│   ├── sketches/  # 构思草图与固定/变化规则推导底稿（不可替代 3A 母图）
│   ├── concept_renders/  # 3A 高清正交效果图母图（签字版）
│   └── tech_drawings/  # 3B 0.05mm 叠标工程三视图与打样清单
├── 04-3d-cad/<sku>/  # 阶段 4（按款号分抽屉，严禁留存 .blend1）：
│   ├── blend/  # 语义化里程碑（v01_blockout..v04_render.blend）
│   ├── stl/  # 1:1 毫米水密参考 STL、audit.json、FACTORY_TECH_PACK.json
│   ├── studio_renders/  # Phase A 叠图对比页与 B 档 6 视角 Cycles 精渲
│   ├── media_anchors/  # 供视频/海报复用的定帧锚点图
│   └── videos/  # 3D 展示视频资产（按需生成）
├── 05-vi-packaging/  # 阶段 5：
│   ├── vi_system/  # 系列中英文命名释义、色板字体与规范表
│   ├── packaging/  # 首饰盒结构公差、防氧化内衬、成本清单与国标挂牌
│   └── display/  # 终端平柜摆位 / 立柜分层 / 橱窗效果图（比例误差 <=25%）
├── 06-marketing/  # 阶段 6：
│   ├── copy_and_pr/  # 故事文案、新媒体排期、公关方案、媒体资料包与合规审校
│   ├── wearing_shots/  # 佩戴实拍 / 比例达标佩戴应用图
│   ├── scene_shots/  # 静物与氛围场景图
│   └── videos/  # 宣发短视频与分镜成片
├── 07-deck/  # 阶段 7：4 份正式 .pptx、deck-plan.json、style-preview.html、qa-renders/
├── DELIVERABLES/  # 四大终稿一键打包出口（仅放经审定全绿终稿）
│   ├── 01-全套汇报PPT/  # 4 份正式 .pptx（01市场调研/02设计起版/03包装推广/04系列总方案）
│   ├── 02-给工厂起版包/  # FACTORY_TECH_PACK.json、*_ref_mm.stl、3B 工程图、打样清单、6 视角精渲
│   ├── 03-给品牌与宣发包/  # VI 规范、包装成本清单、终端陈列图、合规文案与公关媒体资料包
│   └── 04-视觉与视频资产包/  # 终稿效果图、佩戴图、场景图、6 视角棚拍与视频成片
└── _archive_and_scripts/  # 过程隔离区：一次性脚本、废稿迭代、打回重绘旧图与中间对比图
```

## 2. 终稿交付窗口、过程隔离与 `.blend1` 硬禁令

1. **四大终稿出口（`DELIVERABLES/`）**：过程迭代留存在 `01`–`07` 抽屉溯源；仅经人工拍板且门禁全绿的终稿同步归集至 `DELIVERABLES/` 下四大交付目录，供高管、工厂、品牌宣发与剪辑一键打包取用。
2. **过程产物隔离（`_archive_and_scripts/`）**：临时脚本、否决的 Phase A 白模截图、比例误差超 `25%` 打回的 AI 图与过期草稿统一移入 `_archive_and_scripts/`，禁混在阶段主目录或 `DELIVERABLES/`。
3. **自动备份硬禁令**：严禁任何目录（尤其 `04-3d-cad/` 与 `DELIVERABLES/`）保留 `*.blend1`/`*.blend2`/`*.blend@`、`*.tmp`、`.DS_Store`；`blend/` 仅留语义化里程碑，每次存盘后立即清理 `.blend1`。

## 3. 存量老项目接盘标准入口

1. **原件只读解包**：将旧压缩包、旧稿与 `.blend` 原样解包至 `00-reference-readonly/raw_archive/` 作只读基准；任何编辑须复制至对应 `03-design/`、`04-3d-cad/` 或 `05-vi-packaging/`，严禁覆盖原件。
2. **精选参考夹（`selected_hero_refs/`）**：禁整包喂杂乱旧图；开工前精选 **`3–6` 张**最清晰标杆图/实拍放入 `00-reference-readonly/selected_hero_refs/`，按 `01_silhouette.*`、`02_finish.*`、`03_setting.*` 编号标注用途。
3. **冲突前置裁决表（`CONFLICT_DECISIONS.md`）**：老稿尺寸、石数、材质、背面结构或工艺与新需求/门禁冲突时，禁 AI 擅自折中或覆盖；开工前填下表由总控单口发卡签字生效后方可进 03A/04：

| 冲突编号 | 冲突维度 | 原稿既有值（附文件名） | 新需求 / 门禁要求 | 克重与 BOM 代价 | 拍板裁决（二选一） |
|---|---|---|---|---|---|
| `C-01` | 尺寸 / 石数 / 材质 / 工艺 | 例：原稿 14 颗副石、实心背 | 例：预算限 10 颗、需镂空减重 | 净重差 ±0.6g / BOM 差 ¥380 | `[ ] 以原稿为准` / `[ ] 以新需求为准` |
