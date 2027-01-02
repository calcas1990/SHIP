# 高保真推广视觉锁定、零 API 人工生图任务包与统一媒体审计规范

本规范服务阶段 `04`–`06`（[04-3d-prototyping](../skills/04-3d-prototyping/SKILL.md)、[05-collection-vi-packaging](../skills/05-collection-vi-packaging/SKILL.md)、[06-marketing-promotion](../skills/06-marketing-promotion/SKILL.md)）与纯标准库审计脚本 `scripts/jewelry_media_audit.py`，确保 AI 生成场景图、佩戴图、陈列图与短视频绝不篡改真实珠宝几何结构与物理比例。

## 1. 阶段 04 视觉锚点四项标准交接物（`04-3d-cad/<sku>/media_anchors/`）

阶段 04 通过几何与克重审计后，须同步冻结以下 4 项交接物供阶段 05/06 复用（仅静图项目按 `videoRequired=false` 豁免第 4 项）：

1. **`01_product_rgba.png`**：Blender Cycles 透明底（`film_transparent=True`）无变形产品实体 RGBA 图。
2. **`02_product_mask.png`**：严格同分辨率黑白二值掩码 PNG——**极性强制锁死：`#000000`（RGB ≤ 16）= 锁死珠宝实体（禁重绘/禁透明消失），`#FFFFFF`（RGB ≥ 239）= 可重绘背景与氛围光区**。
3. **`03_anatomy_scale_proxy.png`**：1:1 真实毫米人体素模佩戴占位图（标注参照部位与起版单 `overallLWH`），用于锚定佩戴图真实大小。
4. **`04_turntable_360.mp4`**：由 [3d-video-turntable-spec.md](3d-video-turntable-spec.md) 与 `blender_video_reel.py` 渲染的真 3D 15 秒 360° 轨道视频（唯一合法 360° 旋转源）。

## 2. 人体解剖与展台毫米比例基线表

用于佩戴/陈列图比例约束与 `jewelry_media_audit.py` 自动化误差复算（亚洲成年女性商业棚拍均值）：

| 参照部位键（`--anatomy-ref`） | 解剖 / 道具指标 | 常规区间（mm） | 审计基线（mm） | 适用首饰品类 |
|---|---|---:|---:|---|
| `earlobe` | 耳垂高度 / 耳垂宽度 | `15.0–18.0` / `12.0–15.0` | `16.5` | 耳钉 / 耳坠 / 耳骨夹 |
| `ring_finger` | 女性无名指正视指宽（HK-11~13） | `15.5–17.0` | `16.2` | 戒指 / 对戒 / 排戒 |
| `collarbone` | 锁骨窝跨度（左右锁骨头内缘） | `32.0–40.0` | `36.0` | 吊坠 / 锁骨链 / 项链 |
| `wrist` | 女性手腕正视横径 | `48.0–55.0` | `51.5` | 手链 / 手镯 |
| `display_pedestal` | 单体圆台口径 / 常规戒指盒面宽 | `60.0–80.0` / `65.0–75.0` | `70.0` | 静物棚拍 / 开箱 / 终端陈列 |

## 3. 能力契约路由（去商业模型硬绑定）与三套验收机制

| 视觉任务类型 | 能力契约要求（不绑定单一厂商/API） | 分类型验收硬门禁 |
|---|---|---|
| 固定机位场景图（`fixed_scene_hard_mask`） | **带 Hard Mask 的精确局部重绘引擎**（可选示例：Nano Banana 3 等） | 必入 `01_product_rgba.png` + `02_product_mask.png`；过流式 RGBA Alpha 防消失 + 局部网格块最大误差 + `driftedPixelRatio <= 5%` + `MAE <= 8.0 / PSNR >= 28.0 dB` |
| 真实比例佩戴图（`wearing_shot`） | **多图参考主体一致性生图引擎**（可选示例：Nano Banana 3 等） | 必带 `03_anatomy_scale_proxy.png` 1:1 素模占位图；过 `<= 25%` 投影比例门禁 + `ratio-spec.json` 对账 + 人工结构核对签字 |
| 终端陈列/开箱与海报（`display_unboxing`） | **高分辨率排版/精修生图引擎**（可选示例：GPT Image 2.5 / 2.6，试错可用 `flare` 快速草稿档） | 陈列/开箱图过展台/盒体毫米比例 `<= 25%` 门禁；海报文案同步过中国广告法 0 禁词审校 |
| 氛围微动短视频 | **首尾帧微动视频引擎**（可选示例：Veo 3.1 等） | 仅允许首尾帧 + `<=3` 参考图微动（柔光掠过、手腕微转 `<=15°`）；**一票否决硬禁任何 AI 视频模型执行 360° 翻转或全周旋转** |

## 4. 实物视觉比例 `<= 25%` 门禁与 `ratio-spec.json` 对账

- 读取 `FACTORY_TECH_PACK.json` 实测 `overallLWH` 与第 2 节基线得 $R_{\text{exp}} = L_{\text{product}} / L_{\text{ref}}$；所有毫米/像素/比例参数须有限且严格 `> 0`。
- `ratio-spec.json` 支持绑定 `skuCode`、`imageSha256`、`projectionAxis`（`L/W/H/max/min`），同时含像素测量值与 `measuredRatio` 时强制重算对账；误差超 `25%` 返 `PROPORTION_DRIFT_EXCEEDED`（`exit 1`），旧图移入 `_archive_and_scripts/`。

## 5. 零 API 人工生图任务包与 `--scan-jobs` 批量审核清单

所有任务包落盘在现有阶段素材子目录内（严禁新增项目根目录）：`05-vi-packaging/display/<job-id>/`、`06-marketing/wearing_shots/<job-id>/`、`06-marketing/scene_shots/<job-id>/`：

- **固定目录内容**：`01-上传参考/`（参考图）、`02-网页提示词.md`、`03-人工回传/`（回传候选图）、`job.json`（元数据与人工审批）、`ratio-spec.json`（佩戴/陈列用）、`audit.json`（自动审计回执）。
- **六态状态机**：`WAITING_RETURN`（待回传）/ `RETURNED`（已回传待审）/ `AUDIT_FAILED`（自动门禁不通过）/ `REVIEW_REQUIRED`（机审过关待人工终签）/ `APPROVED`（机审+人工双通过）/ `SUPERSEDED`（已被新任务替代）。
- 核parentHash及用途授权：
  - 批量扫描任务包：`python3 -B scripts/jewelry_media_audit.py --scan-jobs <project_root> [--require-all-approved] --json`，正式强制全批追到批准链尾。
  - 正式四大交付出口真核验：`python3 -B scripts/jewelry_media_audit.py --project-root <dir> --formal-deliverables [--brief COLLECTION_BRIEF.md] --json`。

Blender 仅限工程建模、纯产品极简渐变棚图、透明或正交 1:1 尺寸与轮廓锚点、产品展示与结构拆解视频。人物佩戴、手部服饰、现实静物、VI 壁柜立柜平柜、包装盒和手提袋效果图须摄影级 AI 生成，与同款同版 3D 1:1 产品锚层融合。实拍参考、工程底图和内部诊断分开存放。

## 效果图验件

佩戴、手部服饰、现实静物与包装陈列填生成式合成。仅无道具的 A 类纯产品极简渐变可填 renderScope=product-gradient。人物用 wearing，静物用 scene，包装、手提袋、壁柜、立柜、平柜用 display。F02/F03/F05 工单在顶层放 fusion，联动 studio 或 storeVI 时在独立复核件逐幅放 fusion。旧 job.json 补 tenantId、projectId、version 及 fusion，object 对 skuCode。人审 humanReview.fusionHash 与签版交付项 fusionHash 同锁规范 JSON 摘要。XDeck 场景资产同填，清单写 tenantId。

真源 spec.fusion 的三份素材同时锁入 inputRefs。fusion 使用四项身份，method=photo-ai-3d、role、output 成图摘要，model 同版闭合毫米 STL（anchorHash 锁锚层摘要）、anchor 同画布透明 RGBA、plate 摄影级 AI 底片均为 read/adapt 授权件。widthMm 是横向量点跨度，pxPerMm 是同平面标尺。实心区不得改像素，光向先用同机位重布产品光，边缘与接触影留在融合层。终稿禁全黑、全透明、空白、纯通道或遮罩。

observations 分项记坐标和观察。contour 叠外廓，hiddenPassage 查暗穿口及链条遮挡，keyLight 记主光方向，contactShadow 查落点软硬，佩戴加 skin 毛孔与压痕、fabric 织纹遮挡，终端加 caseLight 柜灯色温与反射。无该结构须定位说明。机器核实件、身份、比例、锁区和底片，独立审片人复核生成来源、真实尺度、光影和材质。
