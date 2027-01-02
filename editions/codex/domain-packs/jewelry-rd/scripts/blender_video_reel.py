#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 Blender 15-second 3D product video reel generator & ffmpeg assembler.
Strictly stdlib-only at module top level: NEVER imports `bpy` unconditionally so it runs cleanly
in offline CI / `run_evals.py` environments without Blender or ffmpeg installed.

Modes:
  1. `--check-env`: Read-only probe for local Blender, ffmpeg, and ffprobe binaries/versions.
  2. `--emit-blender-snippet`: Prints an original, compile()-clean Blender Python (`bpy`) script
     implementing 4 aspect ratios (9:16 / 16:9 / 3:4 / 1:1), 4 jewelry studio lighting setups
     (black flags hidden from camera via `visible_camera = False`), merged subject bounding box
     (COL_METAL_CAST + COL_FILIGREE_DECOR + COL_GEMS + visible COL_FINDINGS), 3 15-second camera
     motion scripts (exact `360.0 * (N - 1) / N` loop angle & macro peak keyframe), and isolated
     preview/final output directories.
  3. `--assemble-mp4`: Validates strict contiguous 1..N PNG sequence frames (blocks `kf_*.png`
     pollution, gaps, empty frames, and accidental overwrite unless `--overwrite`) before invoking
     local `ffmpeg` to mux standard H.264 yuv420p MP4; degrades gracefully with exit code 3 if
     `ffmpeg` is missing.
  4. `--run-live`: Executes real in-process `bpy` rendering when inside Blender and verifies output
     frames; degrades gracefully with exit code 3 if `bpy` is unavailable.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PRODUCT_COLLECTIONS=("COL_METAL_CAST","COL_HOLLOW_SKELETON","COL_FILIGREE_DECOR","COL_GEMS","COL_FINDINGS")

ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "16:9": (3840, 2160),
    "16:9-1080p": (1920, 1080),
    "9:16": (1080, 1920),
    "3:4": (1080, 1440),
    "1:1": (1080, 1080),
}

LIGHTING_PRESETS: dict[str, dict] = {
    "quiet-luxury-softbox": {
        "label": "黑卡静奢柔光",
        "bgRgb": (0.86, 0.84, 0.81),
        "keyEnergy": 220.0,
        "keyColor": (1.0, 0.98, 0.95),
        "rimEnergy": 110.0,
        "rimColor": (0.96, 0.98, 1.0),
        "useBlackFlags": True,
    },
    "noir-haute-spot": {
        "label": "暗调高珠聚光",
        "bgRgb": (0.02, 0.02, 0.025),
        "keyEnergy": 340.0,
        "keyColor": (1.0, 0.99, 0.97),
        "rimEnergy": 240.0,
        "rimColor": (0.92, 0.96, 1.0),
        "useBlackFlags": True,
    },
    "heritage-warm-diffuse": {
        "label": "古法暖宣纸漫反射",
        "bgRgb": (0.91, 0.87, 0.80),
        "keyEnergy": 190.0,
        "keyColor": (1.0, 0.91, 0.78),
        "rimEnergy": 95.0,
        "rimColor": (1.0, 0.94, 0.84),
        "useBlackFlags": False,
    },
    "commercial-high-contrast": {
        "label": "镜面高对比商业光",
        "bgRgb": (0.95, 0.96, 0.97),
        "keyEnergy": 290.0,
        "keyColor": (1.0, 1.0, 1.0),
        "rimEnergy": 180.0,
        "rimColor": (0.96, 0.98, 1.0),
        "useBlackFlags": True,
    },
}

CAMERA_SCRIPTS: dict[str, str] = {
    "minimal-multi-shot": "极简多景别单条展示片（全貌→斜侧→局部/微距→完整定格，无人物实景与复杂道具，仅纯音乐）",
    "orbit-360": "经典 360° 匀速环绕（兼容旧项目，新项目不再额外交单独转台片）",
    "hero-macro-push": "45° 英雄起幅 + 微距最近距离/最大焦距峰值推镜 + 缓拉收尾",
    "dual-beat-tilt": "双节拍俯仰展示（前 50% 15° 低仰环绕 + 后 50% 55° 俯视环绕）",
}

DEFAULT_MAC_BLENDER = Path("/Applications/Blender.app/Contents/MacOS/Blender")


def _probe_cmd_version(bin_path: str | None, args: list[str]) -> str | None:
    if not bin_path:
        return None
    try:
        res = subprocess.run(
            [bin_path, *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        out = (res.stdout or res.stderr or "").strip()
        return out.splitlines()[0].strip() if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def detect_media_env() -> dict:
    forced_no_ffmpeg = os.environ.get("JEWELRY_FORCE_NO_FFMPEG") == "1"
    blender_env = os.environ.get("BLENDER_BIN", "").strip()
    blender_bin: str | None = None
    if blender_env and Path(blender_env).is_file():
        blender_bin = blender_env
    elif DEFAULT_MAC_BLENDER.is_file():
        blender_bin = str(DEFAULT_MAC_BLENDER)
    else:
        blender_bin = shutil.which("blender")

    ffmpeg_env = os.environ.get("FFMPEG_BIN", "").strip()
    ffmpeg_bin: str | None = None
    if not forced_no_ffmpeg:
        if ffmpeg_env and Path(ffmpeg_env).is_file():
            ffmpeg_bin = ffmpeg_env
        else:
            ffmpeg_bin = shutil.which("ffmpeg")

    ffprobe_bin = None if forced_no_ffmpeg else shutil.which("ffprobe")

    return {
        "status": "READY" if (blender_bin and ffmpeg_bin) else "PARTIAL",
        "blenderAvailable": blender_bin is not None,
        "blenderPath": blender_bin,
        "blenderVersion": _probe_cmd_version(blender_bin, ["--version"]),
        "ffmpegAvailable": ffmpeg_bin is not None,
        "ffmpegPath": ffmpeg_bin,
        "ffmpegVersion": _probe_cmd_version(ffmpeg_bin, ["-version"]),
        "ffprobeAvailable": ffprobe_bin is not None,
        "ffprobePath": ffprobe_bin,
        "supportedAspects": list(ASPECT_PRESETS.keys()),
        "supportedLighting": list(LIGHTING_PRESETS.keys()),
        "supportedCameraScripts": list(CAMERA_SCRIPTS.keys()),
    }


def _tier_output_subdir(out_dir: Path, tier: str, keyframes_only: bool) -> Path:
    if tier == "preview" and keyframes_only:
        return out_dir / "preview" / "keyframes"
    return out_dir / tier


def default_isolated_video_frames_dir() -> str:
    """Return a per-project + per-session isolated /tmp path for Blender video frames."""
    import hashlib
    import os
    anchor = str(Path.cwd().resolve())
    pid_hash = hashlib.sha256(anchor.encode("utf-8")).hexdigest()[:12]
    sess = re.sub(r"[^A-Za-z0-9._-]+", "-", os.environ.get("SHIP_SESSION_ID") or f"pid-{os.getpid()}")[:40]
    base = Path(os.environ.get("SHIP_WORK_ROOT") or "/tmp/ship-work") / pid_hash / sess
    return str(base / "jewelry-video-frames")


def emit_blender_snippet(
    aspect: str = "16:9",
    lighting: str = "quiet-luxury-softbox",
    camera_script: str = "minimal-multi-shot",
    tier: str = "preview",
    duration_sec: float = 15.0,
    fps: int = 30,
    keyframes_only: bool = False,
    out_dir: str | None = None,
    target_collection: str = "COL_METAL_CAST",
    samples: int | None = None,
) -> str:
    """Return an original, compile()-clean Blender Python snippet for 15s product video rendering."""
    if not out_dir:
        out_dir = default_isolated_video_frames_dir()
    if target_collection not in PRODUCT_COLLECTIONS:
        raise ValueError("PRODUCT_ONLY")
    res_x, res_y = ASPECT_PRESETS[aspect]
    light_cfg = LIGHTING_PRESETS[lighting]
    total_frames = max(3, int(round(duration_sec * fps)))
    mid_frame = max(2, total_frames // 2)
    eff_samples = int(samples) if samples is not None else (32 if tier == "preview" else 160)
    res_pct = 50 if tier == "preview" else 100

    return f'''# Auto-generated by SHIP jewelry-rd blender_video_reel.py (100% original)
# Aspect={aspect} ({res_x}x{res_y}) | Lighting={lighting} | Script={camera_script} | Tier={tier}
import math
from pathlib import Path
import bpy
from mathutils import Vector

ASPECT = {aspect!r}
RES_X, RES_Y = {res_x}, {res_y}
RES_PERCENTAGE = {res_pct}
LIGHTING_ID = {lighting!r}
LIGHT_CFG = {light_cfg!r}
CAMERA_SCRIPT = {camera_script!r}
RENDER_TIER = {tier!r}
FPS = {int(fps)}
TOTAL_FRAMES = {total_frames}
MID_FRAME = {mid_frame}
KEYFRAMES_ONLY = {bool(keyframes_only)}
SAMPLES = {eff_samples}
OUT_DIR = Path({out_dir!r}).expanduser().resolve()
TIER_OUT_DIR = OUT_DIR / ("preview/keyframes" if (RENDER_TIER == "preview" and KEYFRAMES_ONLY) else RENDER_TIER)
TARGET_COL_NAME = {target_collection!r}
SUBJECT_COLLECTIONS = (TARGET_COL_NAME, "COL_METAL_CAST", "COL_HOLLOW_SKELETON", "COL_FILIGREE_DECOR", "COL_GEMS")
FINDINGS_COLLECTION = "COL_FINDINGS"

TIER_OUT_DIR.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
scene.unit_settings.length_unit = "MILLIMETERS"
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = TOTAL_FRAMES
scene.render.resolution_x = RES_X
scene.render.resolution_y = RES_Y
scene.render.resolution_percentage = RES_PERCENTAGE
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"

# Color management: AgX Medium High Contrast (fallback gracefully if absent)
try:
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
except Exception:
    pass

def configure_render_engine():
    engine_enum = [it.identifier for it in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    if RENDER_TIER == "preview":
        for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"):
            if cand in engine_enum:
                scene.render.engine = cand
                break
        if scene.render.engine == "CYCLES":
            scene.cycles.samples = SAMPLES
            scene.cycles.use_denoising = True
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.samples = SAMPLES
        scene.cycles.use_denoising = True
        scene.cycles.max_bounces = 12
        scene.cycles.glossy_bounces = 8
        scene.cycles.transmission_bounces = 12
        scene.cycles.transparent_max_bounces = 8
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL"
            prefs.get_devices()
            for dev in prefs.devices:
                dev.use = True
            scene.cycles.device = "GPU"
        except Exception:
            scene.cycles.device = "CPU"

def get_or_create_collection(name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        scene.collection.children.link(col)
    return col

def compute_subject_center_and_radius():
    objs = []
    seen = set()
    for cname in SUBJECT_COLLECTIONS:
        col = bpy.data.collections.get(cname)
        if col is None:
            continue
        for o in col.objects:
            if o.type == "MESH" and o.name not in seen:
                seen.add(o.name)
                objs.append(o)
    fcol = bpy.data.collections.get(FINDINGS_COLLECTION)
    if fcol is not None:
        for o in fcol.objects:
            if o.type == "MESH" and o.name not in seen and (not o.hide_render) and (not o.hide_viewport):
                seen.add(o.name)
                objs.append(o)
    if not objs or any(o.type in ("MESH","CURVE","FONT","VOLUME") and not o.hide_render
                       and o.name not in seen and not o.name.startswith("REEL_") for o in scene.objects):
        raise ValueError("PRODUCT_ONLY")
    bpy.context.view_layer.update()
    pts = []
    for o in objs:
        for corner in o.bound_box:
            pts.append(o.matrix_world @ Vector(corner))
    min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = (min_v + max_v) * 0.5
    radius = max((max_v - min_v).length * 0.5, 5.0)
    return center, radius

def setup_studio_lighting(studio_col, center, radius):
    world = scene.world or bpy.data.worlds.new("JewelryVideoWorld")
    scene.world = world
    world.use_nodes = True
    bg_node = world.node_tree.nodes.get("Background")
    if bg_node:
        r, g, b = LIGHT_CFG["bgRgb"]
        bg_node.inputs[0].default_value = (r, g, b, 1.0)
        bg_node.inputs[1].default_value = 0.35

    def _add_area_light(name, loc, target, energy, color, size):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        studio_col.objects.link(lobj)
        lobj.location = loc
        direction = (target - loc).normalized()
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    _add_area_light(
        "REEL_KEY_SOFTBOX",
        center + Vector((radius * 1.6, -radius * 2.1, radius * 2.6)),
        center,
        LIGHT_CFG["keyEnergy"],
        LIGHT_CFG["keyColor"],
        radius * 2.4,
    )
    _add_area_light(
        "REEL_RIM_LIGHT",
        center + Vector((-radius * 1.8, radius * 2.2, radius * 1.8)),
        center,
        LIGHT_CFG["rimEnergy"],
        LIGHT_CFG["rimColor"],
        radius * 1.6,
    )
    if LIGHT_CFG.get("useBlackFlags"):
        for side_tag, sign in (("L", -1.0), ("R", 1.0)):
            fname = f"REEL_BLACK_FLAG_{{side_tag}}"
            old = bpy.data.objects.get(fname)
            if old is not None:
                bpy.data.objects.remove(old, do_unlink=True)
            bpy.ops.mesh.primitive_plane_add(
                size=radius * 2.2,
                location=center + Vector((sign * radius * 2.6, -radius * 0.4, radius * 0.6)),
            )
            flag = bpy.context.active_object
            flag.name = fname
            flag.rotation_euler = (math.radians(90.0), 0.0, math.radians(sign * 78.0))
            flag.visible_camera = False
            try:
                flag.cycles_visibility.camera = False
            except Exception:
                pass
            for c in list(flag.users_collection):
                c.objects.unlink(flag)
            studio_col.objects.link(flag)
            mat = bpy.data.materials.get("MAT_REEL_BLACK_FLAG") or bpy.data.materials.new("MAT_REEL_BLACK_FLAG")
            mat.use_nodes = True
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (0.01, 0.01, 0.01, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.95
            flag.data.materials.clear()
            flag.data.materials.append(mat)

def setup_camera_rig(studio_col, center, radius):
    for obj_name in ("REEL_ORBIT_PIVOT", "REEL_CAMERA"):
        old = bpy.data.objects.get(obj_name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)

    pivot = bpy.data.objects.new("REEL_ORBIT_PIVOT", None)
    pivot.location = center
    studio_col.objects.link(pivot)

    cam_data = bpy.data.cameras.new("REEL_CAMERA")
    cam_data.lens = 65.0
    cam_obj = bpy.data.objects.new("REEL_CAMERA", cam_data)
    studio_col.objects.link(cam_obj)
    cam_obj.parent = pivot

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = pivot
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam_obj

    base_dist = radius * (4.2 if ASPECT in ("9:16", "3:4") else 3.4)
    pivot.rotation_mode = "XYZ"
    end_yaw_deg = 360.0 * (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)

    def _set_cam_pose(frame, yaw_deg, pitch_deg, dist_mult, lens_mm):
        rad_p = math.radians(pitch_deg)
        d = base_dist * dist_mult
        pivot.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        pivot.keyframe_insert(data_path="rotation_euler", frame=frame)
        cam_obj.location = Vector((0.0, -d * math.cos(rad_p), d * math.sin(rad_p)))
        cam_obj.keyframe_insert(data_path="location", frame=frame)
        cam_data.lens = lens_mm
        cam_data.keyframe_insert(data_path="lens", frame=frame)

    if CAMERA_SCRIPT == "minimal-multi-shot":
        f1 = max(2, int(round(TOTAL_FRAMES * 0.25)))
        f2 = max(f1 + 1, int(round(TOTAL_FRAMES * 0.50)))
        f3 = max(f2 + 1, int(round(TOTAL_FRAMES * 0.78)))
        _set_cam_pose(1, 0.0, 18.0, 1.05, 65.0)
        _set_cam_pose(f1, 38.0, 22.0, 0.96, 70.0)
        _set_cam_pose(f2, 52.0, 16.0, 0.55, 95.0)
        _set_cam_pose(f3, 15.0, 20.0, 0.88, 72.0)
        _set_cam_pose(TOTAL_FRAMES, 0.0, 20.0, 1.02, 65.0)
    elif CAMERA_SCRIPT == "orbit-360":
        _set_cam_pose(1, 0.0, 22.0, 1.0, 65.0)
        _set_cam_pose(TOTAL_FRAMES, end_yaw_deg, 22.0, 1.0, 65.0)
        if pivot.animation_data and pivot.animation_data.action:
            for fc in pivot.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
    elif CAMERA_SCRIPT == "hero-macro-push":
        f1 = max(2, int(round(TOTAL_FRAMES * 0.33)))
        f_macro_peak = max(f1 + 1, MID_FRAME)
        f2 = max(f_macro_peak + 1, int(round(TOTAL_FRAMES * 0.73)))
        _set_cam_pose(1, -35.0, 24.0, 1.05, 60.0)
        _set_cam_pose(f1, 12.0, 22.0, 0.95, 68.0)
        _set_cam_pose(f_macro_peak, 32.0, 18.0, 0.50, 95.0)
        _set_cam_pose(f2, 46.0, 18.0, 0.54, 92.0)
        _set_cam_pose(TOTAL_FRAMES, -20.0, 25.0, 1.02, 62.0)
    else:  # dual-beat-tilt
        _set_cam_pose(1, 0.0, 15.0, 1.0, 65.0)
        _set_cam_pose(MID_FRAME, 180.0, 15.0, 1.0, 65.0)
        _set_cam_pose(TOTAL_FRAMES, end_yaw_deg, 55.0, 1.04, 62.0)

    return pivot, cam_obj

configure_render_engine()
studio_col = get_or_create_collection("COL_STUDIO")
center, radius = compute_subject_center_and_radius()
setup_studio_lighting(studio_col, center, radius)
setup_camera_rig(studio_col, center, radius)

if KEYFRAMES_ONLY:
    keyframe_map = [(1, "kf_00s.png"), (MID_FRAME, "kf_07_5s.png"), (TOTAL_FRAMES, "kf_15s.png")]
    for fno, fname in keyframe_map:
        scene.frame_set(fno)
        scene.render.filepath = str(TIER_OUT_DIR / fname)
        bpy.ops.render.render(write_still=True)
else:
    scene.render.filepath = str(TIER_OUT_DIR / "frame_")
    bpy.ops.render.render(animation=True)
'''


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert printf-style frame pattern (e.g. `frame_%04d.png`) into an anchored regex."""
    m = re.search(r"%(?:0?(\d+))?d", pattern)
    if not m:
        raise ValueError(f"序列帧命名模式缺少整数占位符（如 frame_%04d.png）：{pattern}")
    width_str = m.group(1)
    prefix = re.escape(pattern[: m.start()])
    suffix = re.escape(pattern[m.end() :])
    digits_pat = rf"(\d{{{int(width_str)}}})" if width_str else r"(\d+)"
    return re.compile(rf"^{prefix}{digits_pat}{suffix}$")


def validate_sequence_frames(
    frames_dir: Path,
    pattern: str = "frame_%04d.png",
    expected_frames: int | None = None,
) -> tuple[list[str], list[Path]]:
    errors: list[str] = []
    if not frames_dir.is_dir():
        return [f"[FRAMES_DIR_MISSING] 序列帧目录不存在：{frames_dir}"], []

    kf_polluted = sorted(p.name for p in frames_dir.glob("kf_*.png") if p.is_file())
    if kf_polluted:
        errors.append(
            f"[FRAMES_KEYFRAME_MIXED] 序列帧目录混入关键帧预览图（严禁与序列帧混放，请隔离到 preview/keyframes/）：{', '.join(kf_polluted[:5])}"
        )

    try:
        pat_re = _pattern_to_regex(pattern)
    except ValueError as exc:
        return [f"[FRAMES_PATTERN_INVALID] {exc}"], []

    matched: list[tuple[int, Path]] = []
    empty_files: list[str] = []
    for p in sorted(frames_dir.iterdir()):
        if not p.is_file():
            continue
        m = pat_re.match(p.name)
        if not m:
            continue
        if p.stat().st_size <= 0:
            empty_files.append(p.name)
            continue
        matched.append((int(m.group(1)), p))

    if empty_files:
        errors.append(f"[FRAMES_EMPTY_FILE] 检出 0 字节损坏序列帧：{', '.join(empty_files[:5])}")

    if not matched:
        errors.append(f"[FRAMES_EMPTY] 序列帧目录未找到匹配 {pattern} 的有效非空 PNG：{frames_dir}")
        return errors, []

    matched.sort(key=lambda item: item[0])
    indices = [idx for idx, _ in matched]
    if len(set(indices)) != len(indices):
        errors.append("[FRAMES_DUPLICATE_INDEX] 序列帧存在重复帧号")
    if indices[0] != 1:
        errors.append(f"[FRAMES_START_NOT_ONE] 序列帧起始帧号必须为 1（当前起始帧号：{indices[0]}）")
    else:
        max_idx = indices[-1]
        idx_set = set(indices)
        missing = [i for i in range(1, max_idx + 1) if i not in idx_set]
        if missing:
            sample = ", ".join(str(x) for x in missing[:8])
            errors.append(f"[FRAMES_SEQUENCE_GAP] 序列帧存在 {len(missing)} 处缺帧（样例帧号：{sample}）")

    if expected_frames is not None and len(matched) != int(expected_frames):
        errors.append(
            f"[FRAMES_COUNT_MISMATCH] 序列帧数量 {len(matched)} 与预期 {int(expected_frames)} 帧不一致"
        )

    return errors, [p for _, p in matched]


def _is_safe_temp_cleanup_dir(target: Path, protected_paths: tuple[Path, ...] = ()) -> bool:
    """仅允许清理位于系统临时目录（/tmp 或 SHIP_WORK_ROOT）下的临时帧/缓存目录，严禁触碰正式成果与源文件。"""
    import tempfile
    resolved = target.resolve()
    forbidden_parts = ("00-原始资料", "最终结果", "02-三维模型", "05-产品展示视频", "99-系统管理")
    if any(part in resolved.parts for part in forbidden_parts):
        return False
    allowed_roots = [Path("/tmp").resolve(), Path(tempfile.gettempdir()).resolve()]
    work_root = os.environ.get("SHIP_WORK_ROOT")
    if work_root:
        allowed_roots.append(Path(work_root).expanduser().resolve())
    in_temp = any(resolved == ar or ar in resolved.parents for ar in allowed_roots)
    if not in_temp or resolved in allowed_roots:
        return False
    for p in protected_paths:
        pr = p.resolve()
        if pr == resolved or resolved in pr.parents:
            return False
    return True


def cleanup_temp_video_artifacts(
    frames_dir: Path,
    out_mp4: Path,
    keep_temp: bool = False,
) -> dict:
    """视频合成且验证通过后，自动清理本次临时目录中的序列帧、渲染缓存与临时预览；严禁触碰正式成果与 .blend/.stl。"""
    if keep_temp:
        return {"cleaned": False, "reason": "keep_temp_requested", "removedFiles": 0}
    target = Path(frames_dir).expanduser().resolve()
    out_resolved = Path(out_mp4).expanduser().resolve()
    if not target.is_dir():
        return {"cleaned": False, "reason": "frames_dir_absent", "removedFiles": 0}
    if not _is_safe_temp_cleanup_dir(target, protected_paths=(out_resolved, out_resolved.parent)):
        return {"cleaned": False, "reason": "protected_non_temp_path", "removedFiles": 0}

    removed = 0
    preserved: list[str] = []
    protected_exts = {".blend", ".stl", ".mp4", ".json", ".xlsx", ".pptx", ".pdf"}
    for item in sorted(target.rglob("*"), reverse=True):
        if item.is_file() or item.is_symlink():
            if item.suffix.lower() in protected_exts:
                preserved.append(str(item))
                continue
            try:
                item.unlink()
                removed += 1
            except OSError:
                continue
        elif item.is_dir():
            try:
                if not any(item.iterdir()):
                    item.rmdir()
            except OSError:
                continue
    # 若同级存在临时 preview/keyframes 缓存目录且位于安全临时区，一并清理空/PNG 预览
    parent_work = target.parent
    preview_dir = parent_work / "preview"
    if preview_dir.is_dir() and preview_dir != target and _is_safe_temp_cleanup_dir(preview_dir, protected_paths=(out_resolved,)):
        for item in sorted(preview_dir.rglob("*.png"), reverse=True):
            try:
                item.unlink()
                removed += 1
            except OSError:
                continue
        for d in sorted(preview_dir.rglob("*"), reverse=True):
            if d.is_dir():
                try:
                    if not any(d.iterdir()):
                        d.rmdir()
                except OSError:
                    continue
        try:
            if not any(preview_dir.iterdir()):
                preview_dir.rmdir()
        except OSError:
            pass
    try:
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
    except OSError:
        pass
    return {"cleaned": True, "removedFiles": removed, "preservedProtectedFiles": preserved}


def assemble_mp4(
    frames_dir: Path,
    out_mp4: Path,
    fps: int = 30,
    crf: int = 18,
    pattern: str = "frame_%04d.png",
    overwrite: bool = False,
    expected_frames: int | None = None,
    sound=None,
    intermediate=False,
    keep_temp: bool = False,
    commercial_30s: bool = False,
) -> tuple[int, dict]:
    env = detect_media_env()
    if not env["ffmpegAvailable"]:
        return 3, {
            "passed": False,
            "degraded": True,
            "status": "RUNTIME_MISSING",
            "missing": ["ffmpeg"],
            "recommendedInstall": "brew install ffmpeg",
            "message": "未检测到本机 ffmpeg，无法将 PNG 序列帧封装为 MP4；已保留原始序列帧目录。",
        }

    frame_errors, png_files = validate_sequence_frames(
        frames_dir, pattern=pattern, expected_frames=expected_frames
    )
    if out_mp4.exists() and not overwrite:
        frame_errors.append(
            f"[OUTPUT_EXISTS_NO_OVERWRITE] 目标视频已存在，默认拒绝覆盖（请传 --overwrite 显式允许）：{out_mp4}"
        )
    if frame_errors:
        return 1, {"passed": False, "errors": frame_errors}

    audio=[]
    if not intermediate:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from v2.common import read,parse,need
        from v2.motion import sound_order
        try:
            need(not out_mp4.with_suffix(".audio.json").exists(),"回执已存在，换版后再合片")
            need(sound and sound.parent.resolve()==out_mp4.parent.resolve(),"需要同目录声音工单 --sound")
            order=parse(read(sound))
            paths=sound_order(order,sound.parent)
            for path in paths.values():
                audio.extend(["-protocol_whitelist","file","-i",str(path)])
            pads="".join(f"[{i+1}:a:0]" for i in range(len(paths)))
            audio.extend(["-filter_complex",pads+f"amix=inputs={len(paths)}:normalize=0[mix]",
                          "-map","0:v:0","-map","[mix]","-c:a","aac","-b:a","256k","-ar","48000"])
        except (ValueError,KeyError,TypeError,OSError,AttributeError) as exc:
            return 1,dict(passed=False,errors=[str(exc)])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    input_spec = str(frames_dir / pattern)
    cmd = [
        str(env["ffmpegPath"]),
        "-y" if overwrite else "-n",
        "-framerate", str(int(fps)),
        "-i", input_spec,*audio,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", str(int(crf)),
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_mp4.is_file() or out_mp4.stat().st_size == 0:
        return 1, {
            "passed": False,
            "errors": [f"[FFMPEG_FAILED] ffmpeg 合片失败 (rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()[:400]}"],
        }

    if not intermediate:
        from v2.common import canonical,digest
        from jewelry_media_audit import audit_video
        order["master"]=digest(read(out_mp4))
        receipt=out_mp4.with_suffix(".audio.json")
        try:
            with receipt.open("xb") as f:
                f.write(canonical(order))
        except OSError as exc:
            return 1,dict(passed=False,errors=[str(exc)])
        rc,report=audit_video(out_mp4,len(png_files)/fps,.05,require_ffprobe=True)
        if rc:
            return rc,report
    cleanup_info = cleanup_temp_video_artifacts(frames_dir, out_mp4, keep_temp=keep_temp)
    return 0, {
        "passed": True,
        "deliveryReady": False,
        "status": "SILENT_INTERMEDIATE" if intermediate else "ASSEMBLED",
        "outputPath": str(out_mp4),
        "bytes": out_mp4.stat().st_size,
        "frameCount": len(png_files),
        "fps": int(fps),
        "codec": "h264",
        "pixelFormat": "yuv420p",
        "commercial30s": bool(commercial_30s),
        "tempCleanup": cleanup_info,
    }


def run_live_reel(args: argparse.Namespace) -> int:
    try:
        import bpy  # type: ignore  # noqa: F401
    except ImportError:
        msg = (
            "[DEGRADED:NO_BPY] 当前为无 bpy 的标准 Python 3 离线环境，已优雅降级跳过 live 渲染；"
            "请使用 --emit-blender-snippet 输出脚本并通过 Blender MCP execute_blender_code 或 "
            "`/Applications/Blender.app/Contents/MacOS/Blender --background <file.blend> --python <snippet.py>` 执行。"
        )
        if args.json:
            print(json.dumps({"passed": False, "degraded": True, "reason": msg}, ensure_ascii=False, indent=2))
        else:
            print(msg, file=sys.stderr)
        return 3

    eff_out_dir = args.out_dir or default_isolated_video_frames_dir()
    snippet = emit_blender_snippet(
        aspect=args.aspect,
        lighting=args.lighting,
        camera_script=args.camera_script,
        tier=args.tier,
        duration_sec=args.duration_sec,
        fps=args.fps,
        keyframes_only=args.keyframes_only,
        out_dir=eff_out_dir,
        target_collection=args.target_collection,
        samples=args.samples,
    )
    if args.tier == "final":
        receipt = json.loads(args.preview_receipt.read_text(encoding="utf-8"))
        if bpy.data.is_dirty or Path(bpy.data.filepath).resolve() != (args.preview_receipt.parent / receipt["scene"]["path"]).resolve():
            return 1
    exec(compile(snippet, "<blender-reel-live>", "exec"), {})
    tier_dir = _tier_output_subdir(Path(eff_out_dir).expanduser().resolve(), args.tier, args.keyframes_only)
    out_pngs = sorted(p for p in tier_dir.glob("*.png") if p.is_file() and p.stat().st_size > 0) if tier_dir.is_dir() else []
    if not out_pngs:
        rep = {"passed": False, "errors": [f"[LIVE_RENDER_NO_OUTPUT] live 渲染未产出任何非空 PNG：{tier_dir}"]}
        print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else rep["errors"][0], file=sys.stderr)
        return 1
    rep = {
        "passed": True,
        "status": "RENDERED",
        "outputDir": str(tier_dir),
        "renderedFrames": len(out_pngs),
        "tier": args.tier,
        "keyframesOnly": bool(args.keyframes_only),
    }
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] Blender live 渲染完成：{tier_dir}（{len(out_pngs)} 帧）")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="blender_video_reel.py",
        description=(
            "SHIP jewelry-rd L0 Blender 15 秒 3D 产品视频脚本生成器与 ffmpeg 序列帧合片器"
            "（纯标准库单文件独立，无 bpy / 无 ffmpeg 优雅返回 exit 3）。"
        ),
    )
    parser.add_argument("--check-env", action="store_true", help="只读探测本机 Blender / ffmpeg / ffprobe 环境")
    parser.add_argument("--emit-blender-snippet", action="store_true", help="输出可 compile() 的 Blender 15s 轨道/布光/渲染代码")
    parser.add_argument("--sound",type=Path,help="与输出同目录的分轨工单")
    parser.add_argument("--intermediate",action="store_true",help="仅制作无声中间件")
    parser.add_argument("--assemble-mp4", action="store_true", help="校验连续帧并调用本机 ffmpeg 将 PNG 序列帧封装为 H.264 yuv420p MP4")
    parser.add_argument("--run-live", action="store_true", help="仅在 Blender 内置 Python 环境中执行真实渲染（无 bpy 优雅 exit 3）")
    parser.add_argument("--aspect", choices=list(ASPECT_PRESETS.keys()), default="16:9", help="视频画幅（默认 16:9 4K）")
    parser.add_argument("--lighting", choices=list(LIGHTING_PRESETS.keys()), default="quiet-luxury-softbox", help="珠宝棚拍布光预设")
    parser.add_argument("--camera-script", choices=list(CAMERA_SCRIPTS.keys()), default="minimal-multi-shot", help="15-20s 极简多景别展示片运镜")
    parser.add_argument("--tier", choices=["preview", "final"], default="preview", help="渲染档位：preview(EEVEE快看) / final(Cycles精渲)")
    parser.add_argument("--keyframes-only", action="store_true", help="Phase 1 锁版模式：仅输出 0s / 7.5s / 15s 三张关键帧静图至 preview/keyframes/")
    parser.add_argument("--duration-sec", type=float, default=15.0, help="视频时长（秒，默认 15.0）")
    parser.add_argument("--fps", type=int, default=30, help="帧率（默认 30）")
    parser.add_argument("--samples", type=int, default=None, help="可选覆写渲染采样数")
    parser.add_argument("--target-collection", default="COL_METAL_CAST", help="主体金属集合名（默认 COL_METAL_CAST）")
    parser.add_argument("--out-dir", default=None, help="Blender 序列帧根目录（省略时自动按项目与会话隔离至 /tmp/ship-work/，并按 preview/final 分目录）")
    parser.add_argument("--frames-dir", type=Path, default=None, help="--assemble-mp4 输入 PNG 序列帧目录")
    parser.add_argument("--out", type=Path, default=None, help="--assemble-mp4 目标 .mp4 路径")
    parser.add_argument("--overwrite", action="store_true", help="允许 --assemble-mp4 覆盖已存在的目标 .mp4（默认拒绝覆盖）")
    parser.add_argument("--expected-frames", type=int, default=None, help="可选：校验序列帧总数精确匹配该值")
    parser.add_argument("--crf", type=int, default=18, help="H.264 CRF 质量（默认 18）")
    parser.add_argument("--pattern", default="frame_%04d.png", help="PNG 序列帧命名模式（默认 frame_%%04d.png）")
    parser.add_argument("--json", action="store_true", help="以结构化 JSON 输出")
    parser.add_argument("--keep-temp", action="store_true", help="调试用：合片校验通过后保留临时序列帧与预览缓存（默认自动清理）")
    parser.add_argument("--commercial-30s", action="store_true", help="仅在明确委托 30 秒商业广告片时启用（默认 15–20 秒产品展示片）")
    parser.add_argument("--preview-receipt", type=Path)
    return parser


def validate_preview(args):
    import hashlib
    receipt = json.loads(args.preview_receipt.read_text(encoding="utf-8"))
    from datetime import date
    if (date.fromisoformat(receipt["approvedDate"]) > date.today() or date.fromisoformat(receipt["expires"]) < date.today()
            or receipt["approvedBy"] == receipt["author"]):
        raise ValueError("PREVIEW_SIGNATURE")
    fields = ("aspect", "lighting", "camera_script", "duration_sec", "fps", "samples", "target_collection","keyframes_only")
    if not receipt["approvedBy"].strip() or receipt["parameters"] != {k: getattr(args, k) for k in fields}:
        raise ValueError("参数或签署不符")
    seen = set()
    for role in ("scene", "start", "middle", "end", "preview"):
        item = receipt[role]
        path = args.preview_receipt.parent / item["path"]
        if path.is_symlink() or path.resolve().parent != args.preview_receipt.parent.resolve() and args.preview_receipt.parent.resolve() not in path.resolve().parents:
            raise ValueError("PREVIEW_PATH")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if not path.stat().st_size or digest != item["sha256"] or digest in seen:
            raise ValueError(role)
        seen.add(digest)


def _validate_cli_duration(duration_sec: float, commercial_30s: bool) -> str | None:
    """三子命令共享的 3.0 视频时长与商业片开关校验。"""
    if commercial_30s:
        if abs(float(duration_sec) - 30.0) > 0.05:
            return "[ERROR] --commercial-30s 模式须配合 --duration-sec 30"
    elif not (15.0 <= float(duration_sec) <= 20.0):
        return "[ERROR] 新规范产品展示片默认时长须在 15–20 秒（30 秒商业片请显式传 --commercial-30s --duration-sec 30）"
    return None


def main() -> int:
    args = build_parser().parse_args()
    if args.target_collection not in PRODUCT_COLLECTIONS:
        print("[PRODUCT_ONLY] 仅限产品部件",file=sys.stderr)
        return 2

    if args.tier == "final" or args.assemble_mp4:
        try:
            validate_preview(args)
        except (KeyError, ValueError, OSError, TypeError, AttributeError) as exc:
            print(f"[VIDEO_PREVIEW_REQUIRED] {exc}", file=sys.stderr)
            return 1
    if args.check_env:
        info = detect_media_env()
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(
                f"[{info['status']}] blender={info['blenderAvailable']} ({info['blenderVersion'] or 'N/A'}) | "
                f"ffmpeg={info['ffmpegAvailable']} | ffprobe={info['ffprobeAvailable']}"
            )
        return 0

    if args.emit_blender_snippet or args.assemble_mp4 or args.run_live:
        eff_dur = (
            (float(args.expected_frames) / float(args.fps))
            if (args.assemble_mp4 and args.expected_frames and args.fps)
            else float(args.duration_sec)
        )
        dur_err = _validate_cli_duration(eff_dur, bool(args.commercial_30s))
        if dur_err:
            print(dur_err, file=sys.stderr)
            return 2

    if args.emit_blender_snippet:
        snippet = emit_blender_snippet(
            aspect=args.aspect,
            lighting=args.lighting,
            camera_script=args.camera_script,
            tier=args.tier,
            duration_sec=args.duration_sec,
            fps=args.fps,
            keyframes_only=args.keyframes_only,
            out_dir=args.out_dir,
            target_collection=args.target_collection,
            samples=args.samples,
        )
        if args.tier == "final":
            import hashlib
            receipt = args.preview_receipt.resolve()
            payload = json.loads(receipt.read_text(encoding="utf-8"))
            scene = (receipt.parent / payload["scene"]["path"]).resolve()
            prefix = snippet.split("TIER_OUT_DIR.mkdir",1)[0]
            settings = ("ASPECT","RES_X","RES_Y","RES_PERCENTAGE","LIGHTING_ID","LIGHT_CFG","CAMERA_SCRIPT","RENDER_TIER",
                        "FPS","TOTAL_FRAMES","MID_FRAME","KEYFRAMES_ONLY","SAMPLES","TARGET_COL_NAME")
            import ast
            values = {}
            for node in ast.parse(prefix).body:
                if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in settings:
                    values[node.targets[0].id] = ast.literal_eval(node.value)
            values["RES_X"],values["RES_Y"] = ASPECT_PRESETS[args.aspect]
            guard = f'if any(globals()[k]!=v for k,v in {values!r}.items()):\n    raise ValueError("PREVIEW_PARAMETERS")\n'
            snippet = snippet.replace("TIER_OUT_DIR.mkdir",guard+"TIER_OUT_DIR.mkdir",1)
            snippet = f"""import bpy, hashlib
from datetime import date
if date.today() > date.fromisoformat({payload["expires"]!r}):
    raise ValueError("PREVIEW_EXPIRED")
from pathlib import Path
if bpy.data.is_dirty or Path(bpy.data.filepath).resolve() != Path({str(scene)!r}):
    raise ValueError("SCENE_CHANGED")
if hashlib.sha256(Path({str(receipt)!r}).read_bytes()).hexdigest() != {hashlib.sha256(receipt.read_bytes()).hexdigest()!r}:
    raise ValueError("PREVIEW_CHANGED")
for asset in {list((str((receipt.parent / payload[r]["path"]).resolve()),payload[r]["sha256"]) for r in ("scene","start","middle","end","preview"))!r}:
    if hashlib.sha256(Path(asset[0]).read_bytes()).hexdigest() != asset[1]:
        raise ValueError("PREVIEW_DRIFT")
""" + snippet
        print(snippet)
        return 0

    if args.assemble_mp4:
        if not args.frames_dir or not args.out:
            print("[ERROR] --assemble-mp4 需同时传入 --frames-dir 与 --out", file=sys.stderr)
            return 2
        rc, rep = assemble_mp4(
            args.frames_dir.expanduser().resolve(),
            args.out.expanduser().resolve(),
            fps=args.fps,
            crf=args.crf,
            pattern=args.pattern,
            overwrite=args.overwrite,
            expected_frames=args.expected_frames,
            sound=args.sound.resolve() if args.sound else None,
            intermediate=args.intermediate,
            keep_temp=args.keep_temp,
            commercial_30s=args.commercial_30s,
        )
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            tag = "[OK]" if rep.get("passed") else ("[DEGRADED]" if rep.get("degraded") else "[BLOCKED]")
            print(f"{tag} {rep.get('outputPath') or rep.get('message') or '; '.join(rep.get('errors', []))}")
        return rc

    if args.run_live:
        return run_live_reel(args)

    print("[ERROR] 请选择 --check-env / --emit-blender-snippet / --assemble-mp4 / --run-live（见 --help）", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
