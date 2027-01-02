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

1. **`orbit-360`（经典 360° 匀速环绕，默认）**：帧 `1→N` 线性匀速环绕，末帧角度精确计算为 `360.0 * (N - 1) / N`（450 帧时为 `359.2°`），适配任意时长/帧率并消除首尾重复帧跳动，俯角锁定 `22°`。
2. **`hero-macro-push`（45° 英雄起幅 + 微距镶口推镜）**：`0–5s` 45° 缓旋建立轮廓 → `5–11s` 推至最近距离/最大焦距微距峰值帧（含 `50%` 中心峰值帧与保持段）锁定镶口火彩 → `11–15s` 缓拉回英雄 3/4 构图收尾。
3. **`dual-beat-tilt`（双节拍俯仰展示）**：前 `50%` 帧低角度 `15°` 环绕半圈展示冠高与侧面戒臂 → 后 `50%` 帧平滑抬升至 `55°` 俯视并收敛至 `360.0 * (N - 1) / N` 完成母形对称展示。

## 5. 双渲染档位与强制两段式防返工纪律

| 档位（`--tier`） | 渲染引擎与参数 | 用途与算力代价 |
|---|---|---|
| `preview`（快看锁版） | `BLENDER_EEVEE_NEXT` / `BLENDER_EEVEE`（自动探测）或低采 `CYCLES`（32 samples, 50% 缩放） | 秒级出 3 张关键帧静图与低采动效，用于锁构图、布光与起止姿态 |
| `final`（精渲合片） | `CYCLES`（Metal GPU 优先 / `AgX Medium High Contrast` / `128–256 samples` + OIDN / `max_bounces=12` / `transmission_bounces=12`） | 全分辨率 450 帧 PNG 序列帧，经 `ffmpeg` 合成终版 `.mp4` |

**禁直跑450帧，分两段签锁**
1. **Phase 1 · 3 关键帧 + 低采预览锁版**：先运行 `blender_video_reel.py --emit-blender-snippet --tier preview --keyframes-only`，输出自动隔离至 `<out_dir>/preview/keyframes/`（`0.0s`/`7.5s`/`15.0s` 三关键帧），且主构图包围盒合并 `COL_METAL_CAST + COL_FILIGREE_DECOR + COL_GEMS + 可见 COL_FINDINGS`，黑卡吸光旗板设 `visible_camera = False` 防环绕入镜穿帮。
2. 复核场景、参数、关键帧和低采签名后切 `--tier final` 输出至独立目录 `<out_dir>/final/frame_%04d.png`，执行 `blender_video_reel.py --assemble-mp4`（合片前硬禁混入 `kf_*.png`、强制帧号自 `1` 连续无缺帧且非空、默认拒绝覆盖既有 `.mp4` 须传 `--overwrite`），再经 `jewelry_media_audit.py --video` 复核规格后归档。
3. **工程纪律延续**：遵循 [blender-mcp-discipline.md](blender-mcp-discipline.md)，严禁调用 `orphans_purge()`，严禁留存 `.blend1`；仅静图项目设 `videoRequired=false` 可跳过 360° 视频。

## 成片声音工单

--intermediate 只输出无声中间件。正式合片另给 --sound 工单，置于输出目录，保留预览签版。每片独立交 48 kHz 同起点等长分轨，含淡入、淡出和增益，按原增益相加。禁止喧闹电音。工单含 tenantId、projectId、object、rev，另填以下字段。

```json
{"style":"minimal-instrumental","voice":false,"script":"","tone":"低沉温润","stems":{"bgm":{},"foley":{}},"cues":[{"frame":25,"action":"扣头接触","kind":"metal"},{"frame":50,"action":"闭合止动","kind":"damping"}]}
```

style 另可选 eastern-instrumental。voice 开启须补 stems.voice 与干净口播稿，禁混入导演提示。每轨为同版 read/sync/adapt/distribute 授权件，license 指向独立 read 证据，内含 holder、role、source 分轨摘要及 rights。九镜保留原权利链，sources.sound 对应工单，master、effects 对应 bgm、foley，旁白另绑定 voice。无乐预演显式 intermediate=true。

正式片长 durationSec 默认为 15，九镜填 30。真源 spec.sound 指向纳入 inputRefs 的声音单，分轨和授权件也须逐件入锁。回执 master 绑定 MP4 摘要。单片核验读同名 .audio.json，正式交付转存 control/audio/成片摘要.json，授权路径随单相对定位，签版项填 audioHash。零基动作帧逐点对齐 ±50 ms，实测整片 −30 至 −12 LUFS，真峰不高于 −1 dBTP，短留白可保留。报告回填实测响度、峰值、动作帧与旁白开关。缺工具、无轨、明显中断、削波、分轨与混音不符均退回。人工逐镜复听动作、配器、旁白与授权范围。
