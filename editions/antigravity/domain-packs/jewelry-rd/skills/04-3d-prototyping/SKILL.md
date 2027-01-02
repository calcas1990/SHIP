---
name: jewelry-3d-prototyping
description: "SHIP jewelry-rd 阶段 4：本机 Blender + MCP 珠宝概念白模与参数化建模、水密/壁厚/宝石干涉审计、体积×密度×损耗克重核算、分层渲染与工厂起版参数单交付。严禁用于游戏场景/家具/建筑建模、软件构建封装或冒充工厂量产精修 CAD。"
---

# 04 · 3D 建模与起版（3D Modeling & Prototyping）

本技能归属 [jewelry-rd 领域包](../../README.md)，以**本机 Blender + MCP**为主力闭环，执行前必读 [Blender MCP 纪律](../../references/blender-mcp-discipline.md) 与 [Blender 与工厂 CAD 责任边界](../../references/factory-cad-boundary.md)。

## 触发边界与防误触发隔离
- **正向触发**：首饰 Blender 参数化白模与结构建模、非流形/最小壁厚/宝石镶口干涉审计、按净体积核算金属克重与 BOM、分层视口检查与 Cycles 6 视角棚拍渲染、生成 `FACTORY_TECH_PACK.json`。
- **负向排除**：室内家具/建筑/游戏资产建模、软件构建封装（归口 SHIP 软件 `09-build`/`14-package`）、跳过工厂 CAD 缩水放尺直接宣称可开模量产。
- **决策前置**：调用 Blender MCP 或高采样渲染前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §04 确认交付深度、超重处置与布光风格（已全给或授权直通则 Fast-Pass 回显）。
- **循证公差与 PBR 参考**：金属表面 PBR 材质与铸造/微镶公差对照 [craft-standards-matrix.json](../../references/craft-standards-matrix.json)；起版单极限工艺须带 `evidenceRefs` 与 `[UNVERIFIED_NEEDS_BENCH_TEST]` 或工厂 `BENCH:` 签字（见 [evidence-grounding.md](../../references/evidence-grounding.md)）。

## 五步 3D 闭环流程
1. **建场与资产复用策略**：强制设定毫米尺度（`scale_length=0.001`, `MILLIMETERS`）与集合分层（`COL_METAL_CAST` 承力件 / 可选 `COL_FILIGREE_DECOR` 细金丝与微倒角装饰件 / `COL_GEMS` / `COL_FINDINGS` / `COL_STUDIO`）；**复杂有机花鸟/写实动植物/高浮雕严禁纯用代码基础几何体硬拼**，优先复用 `00-reference-readonly/` 标杆 `.blend` 或经授权专业雕刻资产。
2. **分层建模与里程碑存档**：先出白模主轮廓（`v01_blockout.blend`）→ 再补底托/镶爪/蜂窝掏底（`v02_structure.blend`），每次存盘立即清理 `.blend1` 自动备份；定向镶爪用 `bmesh` 显式向量或曲线扫掠；每次缩放后立即 `transform_apply(scale=True)`；**严禁调用 `orphans_purge()`**。
3. A档 WORKBENCH MatCap / EEVEE / CYCLES 32采样，用 get_screenshot_of_window_as_image 查四视角含低侧，签3A与白模正视叠图对比再进B。V1仅预审，V2实测、试版销项及工厂另签才量产。
4. **L0 几何与克重硬门禁审计**：通过 `blender_jewelry_audit.py --emit-blender-snippet` 生成分层审计代码在 Blender MCP 中跑出 JSON 报告，再用 `--verify-report` 与 `jewelry_weight_bom.py` 离线核验全部硬门禁，全部全绿存 `v03_audited.blend`。
5. **终稿 Gate 4 交付棚拍、15s 3D 视频与视觉锚点（B 档分层渲染）**：审计通过后切 `CYCLES`（`AgX`、`max_bounces=12`、`transmission_bounces=12`、`samples=256` + 降噪 + **黑卡控光**），输出完整 **6 视角精图（必含 `05_bottom_gallery` 仰视底托与 `06_macro_setting` 微距镶口）**、毫米级参考 STL、[FACTORY_TECH_PACK.json](../../templates/FACTORY_TECH_PACK.json)；并按 [3d-video-turntable-spec.md](../../references/3d-video-turntable-spec.md) 与 `blender_video_reel.py`（两段锁版：3 关键帧预览确认后再全量精渲合 MP4）按需输出 15 秒 3D 展示视频，同步冻结 `04-3d-cad/<sku>/media_anchors/` 四项交接物（`01_product_rgba.png`、`02_product_mask.png` 纯黑锁实体、`03_anatomy_scale_proxy.png`、`04_turntable_360.mp4`，见 [high-fidelity-media-lock.md](../../references/high-fidelity-media-lock.md)）。

## 珠宝硬门禁（一票否决项）
1. **水密与变换归零**：`COL_METAL_CAST` 与 `COL_FILIGREE_DECOR` 金属件必须 `non_manifold_edges == 0`、`boundary_edges == 0`、`signed_volume > 0`，全场景 `rot=(0,0,0)` 且 `scale=(1,1,1)`。
2. **三层壁厚与空腔分级**：承力主体（`structural`）壁厚 `>= 0.80mm`、非承力镂空骨架（`hollow_skeleton`）`>= 0.65mm`、细金丝/微倒角装饰件（`filigree_decor`）`>= 0.15mm`（须由集合或 `jewelry_wall_tier` 显式声明，命名前缀仅告警不覆写）；主石爪径 `>= 0.80mm`、副石微钉 `>= 0.55mm`、戒臂底厚 `>= 1.20mm`；同铸造组禁 `SEALED_CAVITY` / `NESTED_SOLID` / `INTERSECTING_SHELLS` 且采样有效率须达标。
3. **宝石局部坐标分区间隙与零悬空**：按宝石局部坐标/顶点组分离腰棱咬合区（`girdle_seat`）与亭部（`pavilion_or_seat`），主副石亭部/尖底与底托强制硬门禁 `>= 0.25mm`（有宝石缺间隙报 `NOT_VERIFIED`）；金属铸件拼接搭接量 `>= 0.20mm`。
4. **装配布尔净重与三方对账**：同铸造组优先快速布尔并集算净体积（超面数/失败标 `UNVERIFIED_OVERLAP_RISK`），净重不超预算且毛利达标；量产终签须以 `BENCH_APPROVED` 闭环极限工艺（`--production-approval`）。
5. **责任边界显式声明**：起版单必须包含 `boundaryNotice`，明确缩水率（1.5%–3.5%）与水口由工厂 Rhino/MatrixGold/JewelCAD 精修承担。

## 验证与交接
- 运行：`python3 -B scripts/blender_jewelry_audit.py --verify-report audit.json`、`--verify-tech-pack FACTORY_TECH_PACK.json --audit-report audit.json --bom-report bom.json --project-root <dir>`、`jewelry_weight_bom.py --input FACTORY_TECH_PACK.json` 与 `blender_video_reel.py --check-env --json`；实测克重或石数变动超 `±10%` 即跑 `--delta-check` 反推新 BOM 与建议零售价并申请确认。
- 正式底稿落盘 `04-3d-cad/04-prototyping-review.md`（附固定 5 段汇报摘要），单款产物落盘 `04-3d-cad/<sku>/{blend,stl,studio_renders,media_anchors,videos}/`，终稿归集至 `DELIVERABLES/02-给工厂起版包/` 与 `DELIVERABLES/04-视觉与视频资产包/`（见 [project-layout.md](../../references/project-layout.md)），严禁留存 `.blend1`。
- 经决策者拍板 6 视角精图与起版单后，交摘要由总控刷新 [HANDOFF.md](../../templates/HANDOFF.md) 移交 [05-collection-vi-packaging](../05-collection-vi-packaging/SKILL.md)；可选调用 [07-deck-composer](../07-deck-composer/SKILL.md) 生成「04-产品工程与起版评审方案」（`--deck-type 3d-prototyping`，支持 `V1` 起版前/`V2` 样品回版双态，兼容别名 `design-3d-proposal`）。

Blender 仅限工程建模、纯产品极简渐变棚图、透明或正交 1:1 尺寸与轮廓锚点、产品展示与结构拆解视频。产品展示、转台、拆解与 30 秒广告成片必备克制极简纯音乐或东方器乐 BGM，加动作同步金属与阻尼 Foley。默认关闭旁白，开启另交干净稿和低沉温润语音轨。无声仅限中间件。
