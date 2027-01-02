# Blender MCP 珠宝建模与分层渲染纪律

本规范用于 `04-3d-prototyping` 阶段控制本机 Blender + MCP 作业稳定性、几何精度与出图效率。

## 1. 官方 vs 社区 Blender MCP 工具映射与调用纪律

| 用途 | 官方 Blender MCP (`blender.org/lab`) | 社区版 (`ahujasid/blender-mcp`) |
|---|---|---|
| 查看场景对象 | `mcp__blender__get_objects_summary` | `get_scene_info` |
| 检查单对象详情 | `mcp__blender__get_object_detail_summary` | `get_object_info` |
| 视口快速截图 | `mcp__blender__get_screenshot_of_window_as_image` | `get_viewport_screenshot` |
| 渲染输出至文件 | `mcp__blender__render_viewport_to_path` | 代码调用 `bpy.ops.render.render` |
| 查 API / 手册 | `mcp__blender__search_api_docs` / `search_manual_docs` | 无（须先确认当前 Blender 版本） |
| 执行 `bpy` 代码 | `mcp__blender__execute_blender_code` | `execute_code` |

**五条强制执行纪律**：
1. **专用工具优先**：能用场景检查、截屏、渲染或查文档工具完成的任务，不滥用 `execute_blender_code`；写 `bpy` 节点（尤其 Blender 4.x/5.x `Principled BSDF` 端口名）前先查 `search_api_docs`。
2. **毫米真实尺度**：建场即设 `unit_settings.system='METRIC'`、`scale_length=0.001`、`length_unit='MILLIMETERS'`，所有几何按真实毫米建模。
3. **里程碑先存后改与禁 `.blend1`**：每次实质修改前另存 `.blend` 里程碑（`v01_blockout.blend` → `v02_structure.blend` → `v03_audited.blend` → `v04_render.blend`），并立即清理 `.blend1`/`.blend2` 自动备份；**严禁调用 `bpy.ops.outliner.orphans_purge()`** 防误删临时解绑材质。
4. **单变量迭代与上下文显式化**：每次只改 1 个参数；执行算子前显式设置 Mode、Active Object 与 Selection；每次缩放后立刻 `transform_apply(scale=True)`；读取世界矩阵或评估网格前先调用 `bpy.context.view_layer.update()`。
5. **集合分层命名**：`COL_METAL_CAST`（承力主体铸造金属件，默认壁厚 `>=0.80mm`）、`COL_FILIGREE_DECOR`（可选，细金丝/微倒角/炸珠等非承力装饰件，计入总克重体积但走 `>=0.15mm` 分层壁厚审计）、`COL_GEMS`（仅渲染与干涉校验）、`COL_FINDINGS`（标准配件单列重量）、`COL_STUDIO`（灯光相机背景）。

## 2. 分层渲染约定（严禁把迭代时间浪费在高采样精渲）

### A 档：迭代期快速视口检查（白模 / 结构修改期）
- **引擎**：`WORKBENCH`（MatCap 金属球查看曲面光顺与接缝）或 `EEVEE` / 低采样 `CYCLES`（`samples=32`, `max_bounces=4`）。
- **采样方式**：使用 `get_screenshot_of_window_as_image` 巡检 4 视角（前右 45°、低角度侧视、前左、正俯），**严禁跳过低角度侧视**（专门防冠高过凸、戒臂弧度失真）；Phase A 白模评审页**必须强制附带「3A 原图 vs 3D 正视正交叠图/并排对比」**，比例拍板后再进 B 档。
- **目的**：秒级验证比例、对称、镶爪方向与底托结构，确认无误再进 B 档。

### B 档：终稿 Gate 4 交付棚拍精渲（通过 `blender_jewelry_audit.py` 全绿后触发）
- **引擎与色彩**：`CYCLES`（Apple Silicon 启用 `METAL` GPU，无 GPU 自动退回 CPU），`samples=256` + OpenImageDenoise；色彩管理强制 `AgX`（Look: `Medium High Contrast`），严禁 `Standard` 过曝。
- **珠宝光学反弹上限**：`max_bounces=12`、`glossy_bounces=8`、`transmission_bounces=12`、`transparent_max_bounces=8`。
- **物理材质与黑卡控光**：贵金属 `Metallic=1.0`（镜面 `Roughness 0.04–0.08`，拉丝 `0.22–0.35` + `Anisotropic 0.65`）；钻石 `IOR=2.418`、`Transmission=1.0`；低强度中性 HDRI（`0.25–0.4`）+ 主柔光板 + 轮廓逆光 + **黑色吸光旗板（Black Flag）制造金属锐利明暗对比**。
- **3.0 强制六面纯白正交图交付清单**（落盘 `04-产品设计/最终结果/<序号-款号-产品名称>/04-六面白底图/`，严格对齐 `high-fidelity-media-lock.md`）：
  1. `01-正面.png`（正视正交）；2. `02-背面.png`（背视正交，严禁缺背面图）；3. `03-左侧面.png`（左侧正交）；
  4. `04-右侧面.png`（右侧正交）；5. `05-顶面.png`（正俯正交）；6. `06-底面.png`（仰视底托正交，核查掏底、印记位与防刮内壁）。严禁拿 45° 英雄图或微距图冒充六面图，严禁复制/镜像补图。
- **旧 2.x 项目只读兼容**：存量 2.x 项目沿用 `01_hero_3q.png`、`02_front_ortho.png`、`03_side_profile.png`、`04_top_down.png`、`05_bottom_gallery.png`、`06_macro_setting.png` 六视角校验，不原位迁移。
