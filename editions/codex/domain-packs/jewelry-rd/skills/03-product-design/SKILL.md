---
name: jewelry-product-design
description: "SHIP jewelry-rd 阶段 3：珠宝系列视觉哲学、母形 DNA 提炼、宝石物理属性与镶嵌工艺匹配、人体工学与工程三视图毫米标注。仅用于实体首饰结构设计；严禁用于软件 UI/UX 原型、Web/SwiftUI 界面组件或海报排版。"
---

# 03 · 珠宝产品设计（Product Design）

本技能归属 [jewelry-rd 领域包](../../README.md)。按 3.0 默认顺序（先 `04-产品设计` 后 `05-产品规划`），承接 `02-市场调研` 与 `03-研发方向` 冻结的定位与母题方向，确立系列基本型、产品家族与工程三视图规格，并提交总控冻结 [COLLECTION_BRIEF.md](../../templates/COLLECTION_BRIEF.md) 对应章节（旧 2.x 项目先规划后设计仅作只读兼容）。

## 触发边界与防误触发隔离
- **正向触发**：系列设计哲学宣言、几何/自然母形提炼与款式族谱、主副石切工与镶嵌工艺选型（爪/包/微钉/卡镶/轨道）、佩戴人体工学与毫米级三视图标注、金属表面工艺分区。
- **负向排除**：软件 UI/UX 交互原型、Figma/SwiftUI 组件、Liquid Glass 材质（归口 SHIP 软件 `06-ux`/`11-polish`）、软件 App 图标或纯广告海报设计。
- **决策前置**：定母形与 3A/3B 出图前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §03 强锁 4 项（老板有无现成标杆 `.blend`/实拍、正面收边形态、背面实心或镂空、实际配石颗数）及工艺稳妥度（已全给或授权直通则 Fast-Pass 回显）。
- **循证工艺与试版门禁**：表面工艺、3 层微镶极限与 CAD 公差先查 [craft-standards-matrix.json](../../references/craft-standards-matrix.json) 并写明 `evidence_refs`；突破商业门禁须配结构化 `benchTests[]`（设计评审态 `REVIEW_ONLY`/`BENCH_PENDING` 可过 03，量产发单须 `BENCH_APPROVED`，见 [evidence-grounding.md](../../references/evidence-grounding.md)）。

## 五步设计骨架（3A 美学母图先行 → 3B 工程叠标）
1. **立视觉哲学与母形 DNA（先道后器）**：先撰写简炼的系列形态哲学（空间留白、金属体量、棱线/弧面张力、光影节奏），提炼 1–2 个贯通全系列的母形截面或连接扣件，严守克制提纯，不做廉价元素堆砌。
2. **基础几何拆解**：将每款首饰拆解为 2–3 个清晰可控的几何部件（如戒臂 + 花头底托 + 镶爪），便于阶段 4 Blender 参数化建模与工厂精修。
3. **宝石物理属性与镶嵌结构匹配**：核查 [jewelry-materials.json](../../references/jewelry-materials.json) 中每种主副石的莫氏硬度、折射率与耐热性，逐一锁定镶嵌方式、镶口结构与安装工序（蜡镶 vs 铸后冷镶）。
4. 3A 先锁标杆有无、正面收边、背面虚实与石数，签系列固定特征与变化规则。优先获准标杆，逐款签高清正交母图，禁简笔画或线框替代。另列母题、比例量点、阵图及查重截图。
5. 3B 在同款签版3A叠正侧俯及关键剖视尺寸至0.05mm，列工艺分区、倒角、印记区和打样清单并签。克重或配石偏离目标上限时同步回传 `05-产品规划`（[02-product-planning](../02-product-planning/SKILL.md)）复算。

## 珠宝硬门禁（一票否决项，对照 [engineering-gates.json](../../references/engineering-gates.json)）
1. **莫氏硬度红线**：戒指、手链等高磕碰品类若采用莫氏硬度 `< 7.0` 宝石（珍珠、欧泊、绿松石、坦桑石、琥珀/珊瑚）或高脆性多裂隙祖母绿，**严禁露边高爪暴露镶**，必须改包镶/护边半包或转低磕碰品类（耳饰/吊坠）。
2. **耐热与工艺红线**：珍珠、欧泊、绿松石、琥珀/珊瑚及注油祖母绿**严禁蜡镶铸造与高温焊烧**，必须注明铸后冷镶/粘插针后装配结构。
3. **佩戴人体工学与防勾挂红线**：
   - 戒指：内壁须配弧面（Comfort Fit）；18K/Pt950 戒臂底宽 `>= 1.60mm`、底厚 `>= 1.20mm`、日常款冠高 `<= 7.50mm`；
   - 吊坠：过链孔内径须大于链尾扣/链粗 `+0.60mm` 且重心居中防前倾翻面；
   - 耳饰：日常款单只总重 `<= 4.50g`（超 `6g` 须配大飞碟耳堵或改耳夹），耳针 `Ø0.75–0.85mm`、有效长 `9.5–11.0mm`；
   - 全品类：所有贴肤与镂空尖角倒圆角 `>= 0.20mm`，零割肤勾衣锐边。
4. **外观维权复筛**：逐款对照阶段 1 外观禁区清单，与知名维权经典造型高度撞脸直接否决重绘。
5. **人工拍板门禁**：设计稿、商标/外观专利排雷与工程三视图规格经决策者确认后，移交 [04-3d-prototyping](../04-3d-prototyping/SKILL.md) 完成三维模型、工程结构图、六面白底图与理论克重，再进入 [02-product-planning](../02-product-planning/SKILL.md)（`05-产品规划`）。

## 验证与交接
- 运行：`python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 03 [--tech-pack FACTORY_TECH_PACK.json]`（起版单须填结构化 `productCategory`/`wearClass`/`settingMethod`/`settingStageCode`/`filletRadiusMm` 与爪径）；若改稿致预估克重或配石颗数偏离阶段 2 基线，立即运行 `python3 -B scripts/jewelry_weight_bom.py --delta-check ...` 复核（变动超 `±10%` 须重算毛利与建议零售价并重签）。
- 方向探索与母形规则落盘 `03-研发方向/{过程,最终结果}/`，逐款定稿设计图与打样清单落盘 `04-产品设计/最终结果/<序号-款号-产品名称>/01-设计图/` 与 `产品打样清单.xlsx`（先于 `05-产品规划` 完成，见 [project-layout.md](../../references/project-layout.md)；旧 2.x 项目只读兼容）。
- 交摘要由总控刷新 [HANDOFF.md](../../templates/HANDOFF.md)（`<= 40 行`），写明冻结尺寸、配石口径与工艺禁区；完整系列结论汇入 `08-整体提案` 单份七章提案，仅在明确委托单独阶段方案时用 `--scope stage --stages 03` 或 `04` 独立出片。
