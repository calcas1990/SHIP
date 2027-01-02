# 真实 3D 产品展示片与纯音乐音轨规范

本规范服务 [04-3d-prototyping](../skills/04-3d-prototyping/SKILL.md) 与 `scripts/blender_video_reel.py`、`scripts/v2/motion.py`、`scripts/jewelry_media_audit.py`。真实三维模型仅负责产品与工程，每款交单条极简多景别产品展示片，不再额外交单独转台片。

## 1. 成片规格与工具链

- **默认工具链**：`/Applications/Blender.app/Contents/MacOS/Blender`（支持 `BLENDER_BIN`）与 `ffmpeg`/`ffprobe`（支持 `FFMPEG_BIN`），严禁硬编码个人路径。
- **单条展示片硬标准**：
  - 默认 `15s`（按结构可调至 `20s`）、`30fps`、`16:9`、`4K (3840×2160)` 单版，`H.264 (libx264)`、`yuv420p`、`+faststart`。
  - 落盘：`04-产品设计/最终结果/<序号-款号-产品名称>/05-产品展示视频/<款号>-产品展示.mp4`（由 `07-营销建议` 统筹发布与排期），与本款结构图、六面白底图同版模型。
  - 镜头组合：全貌、斜侧、局部、微距、功能动作、完整定格按产品选用（默认 `--camera-script minimal-multi-shot`），活动件按真实结构演示；无人物、无实景、无复杂道具、默认无字幕。
  - **30 秒广告片仅在单独委托时制作**，默认不生成。

## 2. 纯音乐音轨与禁止项

- **仅限纯音乐**：匹配产品风格的原创或已授权纯音乐（`style`：`minimal-instrumental` 或 `eastern-instrumental`），系列内授权允许时可复用音乐素材。
- **硬性禁令**：**严禁人声、吟唱、旁白、拟音（foley）与环境音，严禁交付静音正式片**。
- **质量与授权核验**：音画等长、`48 kHz`、响度 `−30` 至 `−12 LUFS`、真峰 `≤ −1 dBTP`；声音工单绑定 `bgm` 分轨及独立授权件，缺工具、无轨、明显中断、削波或含人声/拟音均退回。

```json
{"style":"minimal-instrumental","audioMode":"pure-instrumental","durationSec":15,"fps":30,"width":3840,"height":2160,"voice":false,"foley":false,"silent":false,"stems":{"bgm":{}}}
```

## 3. 两段式锁版纪律与旧项目兼容

1. **Phase 1（预览锁版）**：先出关键帧与低采预览锁构图、布光和动作，确认后再切 `--tier final` 精渲与 `--assemble-mp4` 合片，严禁混入 `kf_*.png`、缺帧或 `.blend1`。
2. **仅静图或单项委托**：不触发建模或视频。
3. **旧项目兼容**：历史 2.x 含 `foley` 九镜记录仅在显式 `legacyAudioCompat: true` 下只读复验，新项目一律执行纯音乐硬门禁。
