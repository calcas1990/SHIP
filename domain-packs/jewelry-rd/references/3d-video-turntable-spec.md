# Blender 15 秒 3D 产品视频与棚拍轨道规范

本规范服务 [04-3d-prototyping](../skills/04-3d-prototyping/SKILL.md) 与配套脚本 `scripts/blender_video_reel.py`，定义本机 Blender + `ffmpeg` 生成 15 秒真实 3D 珠宝展示视频的画幅、棚拍布光、运镜剧本与两段式锁版纪律。

## 1. 本机工具链与成片标准

- **兼容默认工具链**：默认调用 `/Applications/Blender.app/Contents/MacOS/Blender`（支持环境变量 `BLENDER_BIN` 覆写）与 `ffmpeg`（支持 `FFMPEG_BIN` 覆写），严禁硬编码个人主目录路径。
- **成片编码硬规范**：默认 `15s @ 30fps`（共 `450` 帧），由 `ffmpeg` 将 PNG 序列帧封装为 `H.264 (libx264)`、`yuv420p`、`+faststart`、`CRF 18` 标准 `.mp4`，确保移动端微信/小红书/抖音与 PowerPoint 原生直播零黑屏。
- **资产落盘**：序列帧与成片落盘 `04-3d-cad/<sku>/videos/`；审定终版同步归集至 `DELIVERABLES/04-视觉与视频资产包/`（见 [project-layout.md](project-layout.md)），严禁残留 `.blend1` 与未审定散帧进入交付包。

## 2. 四种标准画幅规格（`--aspect`）

| 画幅代号 | 分辨率（px） | 适用渠道与场景 | 主体安全区约束 |
|---|---:|---|---|
| `9:16`（默认） | `1080×1920` | 抖音 / 视频号 / 小红书竖屏短视频 | 珠宝高度占画幅 40%–52%，避开底部 22% 字幕与右侧交互栏 |
| `16:9` | `1920×1080` | 横屏汇报 PPT 嵌入 / 官网 / 门店大屏 | 主体居中，左右保留 >=18% 呼吸留白 |
| `3:4` | `1080×1440` | 小红书竖版封面 / 静态主图转微动 | 上下留白 15%，突出吊坠/耳饰纵向比例 |
| `1:1` | `1080×1080` | 天猫 / 京东 / 电商主图视频 | 四边统一留白 14%，确保缩略图清晰识别母形 |

## 3. 四套珠宝棚拍布光预设（`--lighting`）

1. **`quiet-luxury-softbox`（黑卡静奢柔光，默认）**：浅暖灰背景 + 顶部大柔光箱 + 左右黑色吸光旗板（Black Flag），精准勾勒金属锐利明暗交界线。
2. **`noir-haute-spot`（暗调高珠聚光）**：低反射哑光黑底 + 窄角顶聚光 + 背后细轮廓逆光，最大化刻面火彩与高珠戏剧张力。
3. **`heritage-warm-diffuse`（古法暖宣纸漫反射）**：暖米宣纸底 + 3800K 环绕暖漫反射，忠实还原古法砂面、花丝与錾刻温润金泽。
4. **`commercial-high-contrast`（镜面高对比商业光）**：纯白/冷灰商业底 + 双条形硬边柔光板 + 补光反射卡，适合电商高清晰卖点呈现。

## 4. 三套 15 秒运镜剧本（`--camera-script`，450 帧 @ 30fps）

1. **`orbit-360`（经典 360° 匀速环绕，默认）**：帧 `1→450` 线性插值匀速环绕 `360°`（末帧收敛至 `359.2°` 实现首尾无缝循环），俯角锁定 `22°`。
2. **`hero-macro-push`（45° 英雄起幅 + 微距镶口推镜）**：`0–5s (F1–F150)` 45° 缓旋建立整体轮廓 → `5–11s (F151–F330)` 贝塞尔推轨切 `85mm` 微距锁定镶口与主石火彩 → `11–15s (F331–F450)` 缓拉回英雄 3/4 构图收尾。
3. **`dual-beat-tilt`（双节拍俯仰展示）**：`0–7.5s (F1–F225)` 低角度 `15°` 环绕半圈展示立体冠高与侧面戒臂 → `7.5–15s (F226–F450)` 平滑抬升至 `55°` 俯视完成剩余半圈展示正面母形对称。

## 5. 双渲染档位与强制两段式防返工纪律

| 档位（`--tier`） | 渲染引擎与参数 | 用途与算力代价 |
|---|---|---|
| `preview`（快看锁版） | `BLENDER_EEVEE_NEXT` / `BLENDER_EEVEE`（自动探测）或低采 `CYCLES`（32 samples, 50% 缩放） | 秒级出 3 张关键帧静图与低采动效，用于锁构图、布光与起止姿态 |
| `final`（精渲合片） | `CYCLES`（Metal GPU 优先 / `AgX Medium High Contrast` / `128–256 samples` + OIDN / `max_bounces=12` / `transmission_bounces=12`） | 全分辨率 450 帧 PNG 序列帧，经 `ffmpeg` 合成终版 `.mp4` |

**⛔ 强制两段式锁版流程（严禁直接盲跑 450 帧精渲）**：
1. **Phase 1 · 3 关键帧 + 低采预览锁版**：先运行 `blender_video_reel.py --emit-blender-snippet --tier preview --keyframes-only`，输出 `0.0s (F1)`、`7.5s (F225)`、`15.0s (F450)` 三张关键帧静图与低采预览，经决策者确认构图、曝光与运镜起止位。
2. **Phase 2 · 全量 PNG 序列帧 + `ffmpeg` 合片**：拍板后再切 `--tier final` 输出 `frame_%04d.png`，执行 `blender_video_reel.py --assemble-mp4` 合成 `.mp4`，并经 `jewelry_media_audit.py --video` 复核规格后归档。
3. **工程纪律延续**：遵循 [blender-mcp-discipline.md](blender-mcp-discipline.md)，严禁调用 `orphans_purge()`，严禁留存 `.blend1`。
