# 高保真推广视觉锁定与统一媒体审计规范

本规范服务阶段 `04`–`06`（[04-3d-prototyping](../skills/04-3d-prototyping/SKILL.md)、[05-collection-vi-packaging](../skills/05-collection-vi-packaging/SKILL.md)、[06-marketing-promotion](../skills/06-marketing-promotion/SKILL.md)）与纯标准库审计脚本 `scripts/jewelry_media_audit.py`，确保 AI 生成场景图、佩戴图、海报与短视频绝不篡改真实珠宝几何结构与物理比例。

## 1. 阶段 04 视觉锚点四项标准交接物（`04-3d-cad/<sku>/media_anchors/`）

阶段 04 通过几何与克重审计后，须同步冻结并输出以下 4 项交接物供阶段 05/06 复用：

1. **`01_product_rgba.png`**：Blender Cycles 透明底（`film_transparent=True`）无变形产品实体 RGBA 图。
2. **`02_product_mask.png`**：与 `01_product_rgba.png` 严格同分辨率的黑白二值掩码 PNG——**极性强制锁死：`#000000`（纯黑，RGB ≤ 16）= 锁死珠宝实体（绝对禁重绘/禁变形），`#FFFFFF`（纯白，RGB ≥ 239）= 可重绘场景背景与氛围光区**。
3. **`03_anatomy_scale_proxy.png`**：1:1 真实毫米人体素模佩戴占位图（标注参照部位与起版单 `overallLWH`），用于锚定 AI 佩戴图真实大小。
4. **`04_turntable_360.mp4`**：由 [3d-video-turntable-spec.md](3d-video-turntable-spec.md) 与 `blender_video_reel.py` 渲染的真 3D 15 秒 360° 轨道视频（唯一合法 360° 旋转源）。

## 2. 人体解剖与展台毫米比例基线表

用于 AI 佩戴/陈列图比例约束与 `jewelry_media_audit.py` 自动化误差复算（亚洲成年女性商业棚拍均值）：

| 参照部位键（`--anatomy-ref`） | 解剖 / 道具指标 | 常规区间（mm） | 审计基线（mm） | 适用首饰品类 |
|---|---|---:|---:|---|
| `earlobe` | 耳垂高度 / 耳垂宽度 | `15.0–18.0` / `12.0–15.0` | `16.5` | 耳钉 / 耳坠 / 耳骨夹 |
| `ring_finger` | 女性无名指正视指宽（HK-11~13） | `15.5–17.0` | `16.2` | 戒指 / 对戒 / 排戒 |
| `collarbone` | 锁骨窝跨度（左右锁骨头内缘） | `32.0–40.0` | `36.0` | 吊坠 / 锁骨链 / 项链 |
| `wrist` | 女性手腕正视横径 | `48.0–55.0` | `51.5` | 手链 / 手镯 |
| `display_pedestal` | 单体圆台口径 / 常规戒指盒面宽 | `60.0–80.0` / `65.0–75.0` | `70.0` | 静物棚拍 / 开箱 / 终端陈列 |

## 3. AI 视觉模型路由规则与 360° 绝对禁令

| 视觉任务类型 | 指定模型路由 | 硬约束与质量门禁 |
|---|---|---|
| Hard Mask 零变形场景图 | **Nano Banana 3** | 强制输入 `01_product_rgba.png` + `02_product_mask.png`，产后必跑 `jewelry_media_audit.py` 黑区像素保真校验（默认 `MAE <= 8.0` 且 `PSNR >= 28.0 dB`） |
| 真实比例人体佩戴图 | **Nano Banana 3** | 多参考图（`<=3` 张）+ 必带 `03_anatomy_scale_proxy.png` 1:1 素模占位图，产后必复核 `<= 25%` 视觉比例门禁 |
| 品牌主视觉 / 详情海报 | **GPT Image 2.5 / 2.6** | 构图试错阶段先跑 **`flare` 快速草稿档** 确认版式，拍板后再切精修档出终稿；文案区同步过中国广告法零禁词审校 |
| 氛围微动短视频 | **Veo 3.1** | 仅允许**首尾帧 + 最多 3 张参考图**的微动氛围表达（柔光掠过、丝绸微拂、手腕微转 `<=15°`）；**一票否决硬禁任何 AI 视频模型执行 360° 翻转或全周旋转** |

- **为什么硬禁 AI 360° 翻转**：生成式视频在大幅旋转中极易导致镶爪融化、副石颗数漂移、母形不对称与刻字失真；凡需 360° 产品展示，一律使用本机 Blender `blender_video_reel.py` 渲染真 3D 轨道视频。

## 4. 实物视觉比例 `<= 25%` 门禁（统一承接阶段 05/06）

1. **计算口径**：读取阶段 4 `FACTORY_TECH_PACK.json` 实测 `dimensionsMm.overallLWH` 与第 2 节参照部位基线毫米值，得理论视觉占比 $R_{\text{exp}} = L_{\text{product}} / L_{\text{ref}}$；与成图实测占比 $R_{\text{meas}}$ 比较，误差 $\Delta = |R_{\text{meas}} - R_{\text{exp}}| / R_{\text{exp}} \times 100\%$。
2. **一票否决红线**：凡佩戴场景图、包装开箱图与终端陈列图实物视觉比例误差 **超过 `25%`**，由 `jewelry_media_audit.py` 返回 `PROPORTION_DRIFT_EXCEEDED`（`exit 1`）强制打回重生成，旧图移入 `_archive_and_scripts/`，严禁交付宣发或置入汇报 PPT。

## 5. 统一离线媒体审计命令（`scripts/jewelry_media_audit.py`）

- 交付前一键核验项目目录卫生（禁 `.blend1`/`.tmp`）、`DELIVERABLES/` 4 出口完整度与 3A/3B 产物存在性：`python3 -B scripts/jewelry_media_audit.py --project-root <dir> --json`
- 核验 15 秒视频、Hard Mask 像素保真与 `<=25%` 比例复算：`python3 -B scripts/jewelry_media_audit.py --help`
