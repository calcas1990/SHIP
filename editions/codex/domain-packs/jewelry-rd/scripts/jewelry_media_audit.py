#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 unified media & deliverable auditor (100% Python 3 stdlib, zero Pillow).
Supports 6 independent or combined audit modes returning a unified JSON contract:
  1. Directory hygiene scan (`--project-root` / `--check-hygiene`): blocks *.blend1/*.blend2/*.blend@/*.tmp.
  2. DELIVERABLES/ 4-exit completeness (`--project-root` / `--check-deliverables`).
  3. Stage 03A/03B artifact existence (`--project-root` / `--check-design-3ab`).
  4. 15s product video spec check (`--video` via local ffprobe; degrades to DEGRADED_NO_FFPROBE or exit 3).
  5. Hard Mask dimension, binary polarity & black locked-region pixel fidelity (`--source-image` + `--mask` +
     `--generated-image`) using a pure-stdlib struct+zlib PNG decoder (all 5 RFC 2083 scanline filters).
  6. Physical visual proportion drift <=25% verification (`--tech-pack` + `--measured-ratio` / `--ratio-spec`).
"""
import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

FORBIDDEN_SUFFIXES = (".blend1", ".blend2", ".blend@", ".tmp")
VALID_MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".tif", ".tiff", ".svg"}

DELIVERABLE_EXITS = (
    "01-全套汇报PPT",
    "02-给工厂起版包",
    "03-给品牌与宣发包",
    "04-视觉与视频资产包",
)

ANATOMY_BASELINE_MM: dict[str, float] = {
    "earlobe": 16.5,
    "ring_finger": 16.2,
    "collarbone": 36.0,
    "wrist": 51.5,
    "display_pedestal": 70.0,
}

SUPPORTED_VIDEO_ASPECTS: dict[str, float] = {
    "9:16": 9.0 / 16.0,
    "16:9": 16.0 / 9.0,
    "3:4": 3.0 / 4.0,
    "1:1": 1.0,
}


def audit_hygiene(project_root: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    bad_files: list[str] = []
    ds_store_files: list[str] = []
    for p in sorted(project_root.rglob("*")):
        if ".git" in p.parts or not p.is_file():
            continue
        rel = p.relative_to(project_root).as_posix()
        lname = p.name.lower()
        if any(lname.endswith(suf) for suf in FORBIDDEN_SUFFIXES):
            bad_files.append(rel)
            errors.append(f"[HYGIENE_FORBIDDEN_FILE] 禁止残留自动备份或临时文件：{rel}")
        elif p.name == ".DS_Store":
            ds_store_files.append(rel)
            warnings.append(f"[HYGIENE_DS_STORE_WARN] 建议清理系统元文件：{rel}")
    return {
        "passed": len(errors) == 0,
        "forbiddenFiles": bad_files,
        "dsStoreFiles": ds_store_files,
        "errors": errors,
        "warnings": warnings,
    }


def audit_deliverables(project_root: Path) -> dict:
    errors: list[str] = []
    deliv_root = project_root / "DELIVERABLES"
    exit_status: dict[str, int] = {}
    if not deliv_root.is_dir():
        errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 缺少顶层 DELIVERABLES/ 目录：{deliv_root}")
        return {"passed": False, "exits": exit_status, "errors": errors, "warnings": []}

    for exit_name in DELIVERABLE_EXITS:
        edir = deliv_root / exit_name
        if not edir.is_dir():
            exit_status[exit_name] = 0
            errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 缺少终稿出口目录：DELIVERABLES/{exit_name}/")
            continue
        valid_files = [
            f for f in edir.rglob("*")
            if f.is_file() and not f.name.startswith(".") and not any(f.name.lower().endswith(s) for s in FORBIDDEN_SUFFIXES)
        ]
        exit_status[exit_name] = len(valid_files)
        if not valid_files:
            errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 终稿出口目录为空：DELIVERABLES/{exit_name}/")

    return {"passed": len(errors) == 0, "exits": exit_status, "errors": errors, "warnings": []}


def audit_design_3ab(project_root: Path) -> dict:
    errors: list[str] = []
    design_root = project_root / "03-design"
    sku_summary: dict[str, dict] = {}
    if not design_root.is_dir():
        errors.append(f"[DESIGN_3AB_MISSING] 缺少阶段 03 目录：{design_root}")
        return {"passed": False, "skus": sku_summary, "errors": errors, "warnings": []}

    sku_dirs = sorted(d for d in design_root.iterdir() if d.is_dir() and not d.name.startswith("."))
    if not sku_dirs:
        errors.append("[DESIGN_3AB_MISSING] 03-design/ 下未发现任何 <sku> 款号目录")
        return {"passed": False, "skus": sku_summary, "errors": errors, "warnings": []}

    for sdir in sku_dirs:
        c_dir = sdir / "concept_renders"
        t_dir = sdir / "tech_drawings"
        c_files = [f for f in c_dir.rglob("*") if f.is_file() and f.suffix.lower() in VALID_MEDIA_EXTS and f.stat().st_size > 0] if c_dir.is_dir() else []
        t_files = [f for f in t_dir.rglob("*") if f.is_file() and f.suffix.lower() in VALID_MEDIA_EXTS and f.stat().st_size > 0] if t_dir.is_dir() else []
        sku_summary[sdir.name] = {"conceptRendersCount": len(c_files), "techDrawingsCount": len(t_files)}
        if not c_files:
            errors.append(f"[DESIGN_3AB_MISSING] 款号 {sdir.name} 缺少 3A 高清正交母图：03-design/{sdir.name}/concept_renders/")
        if not t_files:
            errors.append(f"[DESIGN_3AB_MISSING] 款号 {sdir.name} 缺少 3B 工程三视图：03-design/{sdir.name}/tech_drawings/")

    return {"passed": len(errors) == 0, "skus": sku_summary, "errors": errors, "warnings": []}


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return 0.0


def audit_video(
    video_path: Path,
    expected_duration: float = 15.0,
    duration_tol: float = 1.5,
    min_fps: float = 24.0,
    require_ffprobe: bool = False,
) -> tuple[int, dict]:
    errors: list[str] = []
    warnings: list[str] = []
    if not video_path.is_file():
        errors.append(f"[VIDEO_SPEC_VIOLATION] 视频文件不存在：{video_path}")
        return 1, {"passed": False, "degraded": False, "errors": errors, "warnings": warnings}
    size_b = video_path.stat().st_size
    if size_b <= 0:
        errors.append(f"[VIDEO_SPEC_VIOLATION] 视频文件为空（0 字节）：{video_path}")
        return 1, {"passed": False, "degraded": False, "bytes": 0, "errors": errors, "warnings": warnings}

    forced_no_probe = os.environ.get("JEWELRY_FORCE_NO_FFPROBE") == "1"
    ffprobe_bin = None if forced_no_probe else shutil.which("ffprobe")
    if not ffprobe_bin:
        msg = "未检测到本机 ffprobe，已降级仅完成非空检查（DEGRADED_NO_FFPROBE）"
        warnings.append(f"[DEGRADED_NO_FFPROBE] {msg}")
        payload = {
            "passed": not require_ffprobe,
            "degraded": True,
            "status": "DEGRADED_NO_FFPROBE",
            "bytes": size_b,
            "errors": [f"[DEGRADED_NO_FFPROBE] 缺少 ffprobe 且启用了 --require-ffprobe"] if require_ffprobe else [],
            "warnings": warnings,
        }
        return (3 if require_ffprobe else 0), payload

    cmd = [
        ffprobe_bin, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        errors.append(f"[VIDEO_SPEC_VIOLATION] ffprobe 解析视频失败：{(proc.stderr or proc.stdout).strip()[:300]}")
        return 1, {"passed": False, "degraded": False, "bytes": size_b, "errors": errors, "warnings": warnings}

    info = json.loads(proc.stdout)
    vstreams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not vstreams:
        errors.append("[VIDEO_SPEC_VIOLATION] 文件中未检测到有效视频流")
        return 1, {"passed": False, "degraded": False, "bytes": size_b, "errors": errors, "warnings": warnings}

    vs = vstreams[0]
    codec = str(vs.get("codec_name", "")).lower()
    pix_fmt = str(vs.get("pix_fmt", "")).lower()
    width = int(vs.get("width", 0))
    height = int(vs.get("height", 0))
    fps = _parse_fps(str(vs.get("avg_frame_rate") or vs.get("r_frame_rate") or "0"))
    raw_dur = vs.get("duration") or (info.get("format") or {}).get("duration") or "0"
    try:
        duration = round(float(raw_dur), 3)
    except ValueError:
        duration = 0.0

    if codec not in ("h264", "hevc"):
        errors.append(f"[VIDEO_SPEC_VIOLATION] 视频编码须为 h264/hevc，当前：{codec}")
    if pix_fmt and pix_fmt != "yuv420p":
        warnings.append(f"[VIDEO_PIXFMT_WARN] 像素格式为 {pix_fmt}，建议统一为 yuv420p 保跨端兼容")
    if width < 720 or height < 720:
        errors.append(f"[VIDEO_SPEC_VIOLATION] 分辨率过低：{width}x{height}（要求 >=720px）")
    else:
        ratio = width / float(height)
        if not any(abs(ratio - target) / target <= 0.025 for target in SUPPORTED_VIDEO_ASPECTS.values()):
            errors.append(f"[VIDEO_SPEC_VIOLATION] 画幅比 {width}x{height} 未匹配标准珠宝画幅（9:16/16:9/3:4/1:1）")
    if fps < min_fps:
        errors.append(f"[VIDEO_SPEC_VIOLATION] 帧率 {fps}fps 低于门禁 {min_fps}fps")
    if abs(duration - expected_duration) > duration_tol:
        errors.append(f"[VIDEO_SPEC_VIOLATION] 时长 {duration}s 偏离目标 {expected_duration}±{duration_tol}s")

    return (0 if not errors else 1), {
        "passed": len(errors) == 0,
        "degraded": False,
        "status": "VERIFIED" if not errors else "FAILED",
        "bytes": size_b,
        "codec": codec,
        "pixelFormat": pix_fmt,
        "width": width,
        "height": height,
        "fps": fps,
        "durationSec": duration,
        "errors": errors,
        "warnings": warnings,
    }


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_rgb(path: Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    """Pure Python stdlib 8-bit PNG decoder (supports Grayscale/RGB/RGBA & all 5 RFC 2083 filters)."""
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"非标准 PNG 文件：{path}")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_chunks: list[bytes] = []
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk_data[:13])
        elif ctype == b"IDAT":
            idat_chunks.append(chunk_data)
        elif ctype == b"IEND":
            break

    if width <= 0 or height <= 0:
        raise ValueError(f"PNG IHDR 尺寸非法：{path}")
    if bit_depth != 8 or interlace != 0:
        raise ValueError(f"仅支持 8-bit 非隔行 PNG（当前 bit_depth={bit_depth}, interlace={interlace}）：{path}")
    bpp_map = {0: 1, 2: 3, 6: 4}
    if color_type not in bpp_map:
        raise ValueError(f"仅支持灰度/RGB/RGBA PNG（当前 color_type={color_type}）：{path}")

    bpp = bpp_map[color_type]
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat_chunks))
    expected_len = height * (1 + stride)
    if len(raw) < expected_len:
        raise ValueError(f"PNG IDAT 解压字节不足：{path}")

    pixels: list[tuple[int, int, int]] = []
    prev_row = bytearray(stride)
    offset = 0
    for _ in range(height):
        ftype = raw[offset]
        offset += 1
        cur = bytearray(raw[offset : offset + stride])
        offset += stride
        if ftype == 0:
            pass
        elif ftype == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev_row[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev_row[i]
                ul = prev_row[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + _paeth_predictor(left, up, ul)) & 0xFF
        else:
            raise ValueError(f"不支持的 PNG 行滤波器类型 {ftype}：{path}")

        if bpp == 1:
            for i in range(0, stride, 1):
                v = cur[i]
                pixels.append((v, v, v))
        elif bpp == 3:
            for i in range(0, stride, 3):
                pixels.append((cur[i], cur[i + 1], cur[i + 2]))
        else:
            for i in range(0, stride, 4):
                pixels.append((cur[i], cur[i + 1], cur[i + 2]))
        prev_row = cur

    return width, height, pixels


def audit_hard_mask(
    source_path: Path,
    mask_path: Path,
    generated_path: Path,
    max_mae: float = 8.0,
    min_psnr: float = 28.0,
    max_gray_ratio: float = 0.05,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    for label, p in (("source", source_path), ("mask", mask_path), ("generated", generated_path)):
        if not p.is_file():
            errors.append(f"[IMAGE_MISSING] 缺少 {label} 图像：{p}")
    if errors:
        return {"passed": False, "errors": errors, "warnings": warnings}

    try:
        sw, sh, s_px = decode_png_rgb(source_path)
        mw, mh, m_px = decode_png_rgb(mask_path)
        gw, gh, g_px = decode_png_rgb(generated_path)
    except ValueError as exc:
        return {"passed": False, "errors": [f"[UNSUPPORTED_IMAGE_FORMAT] {exc}"], "warnings": warnings}

    if not (sw == mw == gw and sh == mh == gh):
        errors.append(
            f"[MASK_DIMENSION_MISMATCH] 三图分辨率须完全一致：source={sw}x{sh}, mask={mw}x{mh}, generated={gw}x{gh}"
        )
        return {"passed": False, "errors": errors, "warnings": warnings}

    total_px = sw * sh
    black_indices: list[int] = []
    white_count = 0
    gray_count = 0
    for idx, (r, g, b) in enumerate(m_px):
        if r <= 16 and g <= 16 and b <= 16:
            black_indices.append(idx)
        elif r >= 239 and g >= 239 and b >= 239:
            white_count += 1
        else:
            gray_count += 1

    gray_ratio = gray_count / float(total_px)
    if gray_ratio > max_gray_ratio:
        errors.append(
            f"[MASK_POLARITY_INVALID] Mask 中间灰噪点占比 {gray_ratio:.2%} > {max_gray_ratio:.0%}（须为纯黑锁死/纯白重绘二值图）"
        )
    if not black_indices or white_count == 0:
        errors.append(
            f"[MASK_AREA_DEGENERATE] Mask 区域退化：black_locked={len(black_indices)}, white_repaint={white_count}"
        )
    if errors:
        return {
            "passed": False,
            "dimensions": [sw, sh],
            "blackLockedPixels": len(black_indices),
            "whiteRepaintPixels": white_count,
            "grayRatio": round(gray_ratio, 4),
            "errors": errors,
            "warnings": warnings,
        }

    abs_sum = 0.0
    sq_sum = 0.0
    drifted_px = 0
    for idx in black_indices:
        sr, sg, sb = s_px[idx]
        gr, gg, gb = g_px[idx]
        dr, dg, db = abs(sr - gr), abs(sg - gg), abs(sb - gb)
        abs_sum += dr + dg + db
        sq_sum += dr * dr + dg * dg + db * db
        if max(dr, dg, db) > 15:
            drifted_px += 1

    n_channels = len(black_indices) * 3.0
    mae = abs_sum / n_channels
    mse = sq_sum / n_channels
    psnr = 99.99 if mse == 0.0 else (20.0 * math.log10(255.0 / math.sqrt(mse)))
    drifted_ratio = drifted_px / float(len(black_indices))

    if mae > max_mae or psnr < min_psnr:
        errors.append(
            f"[HARD_MASK_LOCK_BREACHED] 黑色锁定珠宝区像素失真：MAE={mae:.2f} (上限 {max_mae})，"
            f"PSNR={psnr:.2f}dB (下限 {min_psnr}dB)，异常像素占比={drifted_ratio:.2%}"
        )

    return {
        "passed": len(errors) == 0,
        "dimensions": [sw, sh],
        "blackLockedPixels": len(black_indices),
        "whiteRepaintPixels": white_count,
        "grayRatio": round(gray_ratio, 4),
        "lockedMae": round(mae, 4),
        "lockedPsnrDb": round(psnr, 2),
        "driftedPixelRatio": round(drifted_ratio, 4),
        "errors": errors,
        "warnings": warnings,
    }


def audit_proportion(
    tech_pack_path: Path,
    measured_ratio: float | None = None,
    ratio_spec_path: Path | None = None,
    anatomy_ref: str = "ring_finger",
    ref_mm: float | None = None,
    axis: str = "max",
    max_drift_pct: float = 25.0,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    if not tech_pack_path.is_file():
        return {"passed": False, "errors": [f"[TECH_PACK_MISSING] 起版单不存在：{tech_pack_path}"], "warnings": warnings}

    tp = json.loads(tech_pack_path.read_text(encoding="utf-8"))
    lwh = ((tp.get("dimensionsMm") or {}).get("overallLWH")) or []
    if not isinstance(lwh, list) or len(lwh) != 3:
        return {"passed": False, "errors": ["[TECH_PACK_LWH_MISSING] 起版单缺少 dimensionsMm.overallLWH 三维毫米值"], "warnings": warnings}

    dims = [float(x) for x in lwh]
    eff_anatomy = anatomy_ref
    eff_ref_mm = ref_mm
    eff_axis = axis
    eff_measured = measured_ratio

    if ratio_spec_path is not None:
        if not ratio_spec_path.is_file():
            return {"passed": False, "errors": [f"[RATIO_SPEC_MISSING] 比例标注文件不存在：{ratio_spec_path}"], "warnings": warnings}
        spec = json.loads(ratio_spec_path.read_text(encoding="utf-8"))
        eff_anatomy = str(spec.get("anatomyRef") or eff_anatomy)
        if spec.get("refMm") is not None:
            eff_ref_mm = float(spec["refMm"])
        if spec.get("axis"):
            eff_axis = str(spec["axis"])
        if spec.get("measuredRatio") is not None:
            eff_measured = float(spec["measuredRatio"])
        elif spec.get("measuredProductPx") and spec.get("measuredRefPx"):
            eff_measured = float(spec["measuredProductPx"]) / float(spec["measuredRefPx"])

    if eff_measured is None or eff_measured <= 0:
        return {"passed": False, "errors": ["[MEASURED_RATIO_INVALID] 须提供大于 0 的 --measured-ratio 或 --ratio-spec"], "warnings": warnings}

    if eff_ref_mm is None:
        if eff_anatomy not in ANATOMY_BASELINE_MM:
            return {"passed": False, "errors": [f"[ANATOMY_REF_UNKNOWN] 未知解剖基线：{eff_anatomy}"], "warnings": warnings}
        eff_ref_mm = ANATOMY_BASELINE_MM[eff_anatomy]

    axis_map = {"l": dims[0], "w": dims[1], "h": dims[2], "max": max(dims), "min": min(dims)}
    if eff_axis not in axis_map:
        return {"passed": False, "errors": [f"[AXIS_INVALID] 无效轴向：{eff_axis}（可选 l/w/h/max/min）"], "warnings": warnings}
    product_mm = axis_map[eff_axis]

    expected_ratio = product_mm / float(eff_ref_mm)
    drift_pct = abs(eff_measured - expected_ratio) / expected_ratio * 100.0
    if drift_pct > max_drift_pct:
        errors.append(
            f"[PROPORTION_DRIFT_EXCEEDED] 实物视觉比例误差 {drift_pct:.2f}% > {max_drift_pct:.1f}% 红线"
            f"（理论占比 {expected_ratio:.3f} [{product_mm}mm/{eff_ref_mm}mm]，实测 {eff_measured:.3f}），须打回重生成"
        )

    return {
        "passed": len(errors) == 0,
        "skuCode": tp.get("skuCode"),
        "anatomyRef": eff_anatomy,
        "productMm": round(product_mm, 3),
        "refMm": round(float(eff_ref_mm), 3),
        "expectedRatio": round(expected_ratio, 4),
        "measuredRatio": round(float(eff_measured), 4),
        "driftPct": round(drift_pct, 2),
        "maxDriftPct": round(float(max_drift_pct), 2),
        "errors": errors,
        "warnings": warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_media_audit.py",
        description=(
            "SHIP jewelry-rd L0 统一媒体与交付审计器（纯标准库单文件独立，零 Pillow 依赖）："
            "支持目录卫生、DELIVERABLES 4 出口、3A/3B 产物、ffprobe 15s 视频、Hard Mask 黑区保真与 <=25% 比例复算。"
        ),
    )
    parser.add_argument("--project-root", type=Path, default=None, help="项目根目录（启用目录卫生 + DELIVERABLES + 3A/3B 组合校验）")
    parser.add_argument("--check-hygiene", action="store_true", help="仅勾选目录卫生扫描（配合 --project-root）")
    parser.add_argument("--check-deliverables", action="store_true", help="仅勾选 DELIVERABLES/ 4 出口校验（配合 --project-root）")
    parser.add_argument("--check-design-3ab", action="store_true", help="仅勾选 03-design/<sku> 3A/3B 产物校验（配合 --project-root）")
    parser.add_argument("--video", type=Path, default=None, help="待核验 15 秒产品视频路径（.mp4）")
    parser.add_argument("--expected-duration", type=float, default=15.0, help="目标视频时长（秒，默认 15.0）")
    parser.add_argument("--duration-tol", type=float, default=1.5, help="视频时长允许误差（秒，默认 1.5）")
    parser.add_argument("--min-fps", type=float, default=24.0, help="视频最低帧率（默认 24.0）")
    parser.add_argument("--require-ffprobe", action="store_true", help="严格要求 ffprobe 存在（缺失时返回 exit 3）")
    parser.add_argument("--source-image", type=Path, default=None, help="Hard Mask 原始透明底产品 PNG")
    parser.add_argument("--mask", type=Path, default=None, help="Hard Mask 黑白二值掩码 PNG（纯黑=锁定珠宝，纯白=重绘背景）")
    parser.add_argument("--generated-image", type=Path, default=None, help="Hard Mask 生成后的场景图 PNG")
    parser.add_argument("--max-mae", type=float, default=8.0, help="黑色锁定区允许最大 MAE（0-255，默认 8.0）")
    parser.add_argument("--min-psnr", type=float, default=28.0, help="黑色锁定区最低 PSNR（dB，默认 28.0）")
    parser.add_argument("--tech-pack", type=Path, default=None, help="FACTORY_TECH_PACK.json 路径（启用比例误差复算）")
    parser.add_argument("--measured-ratio", type=float, default=None, help="成图实测产品/参照部位像素占比")
    parser.add_argument("--ratio-spec", type=Path, default=None, help="比例实测标注 JSON 路径")
    parser.add_argument("--anatomy-ref", default="ring_finger", choices=list(ANATOMY_BASELINE_MM.keys()), help="解剖/展台参照基线")
    parser.add_argument("--ref-mm", type=float, default=None, help="可选自定义参照物毫米长度")
    parser.add_argument("--axis", choices=["l", "w", "h", "max", "min"], default="max", help="overallLWH 取值轴向（默认 max）")
    parser.add_argument("--max-drift-pct", type=float, default=25.0, help="允许最大比例误差百分比（默认 25.0）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    checks: dict[str, dict] = {}
    modes: list[str] = []
    all_errors: list[str] = []
    all_warnings: list[str] = []
    degraded = False
    exit_code = 0

    if args.project_root:
        root = args.project_root.expanduser().resolve()
        if not root.is_dir():
            print(f"[ERROR] 项目目录不存在：{root}", file=sys.stderr)
            return 2
        explicit_sub = args.check_hygiene or args.check_deliverables or args.check_design_3ab
        if not explicit_sub or args.check_hygiene:
            modes.append("hygiene")
            res = audit_hygiene(root)
            checks["hygiene"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
        if not explicit_sub or args.check_deliverables:
            modes.append("deliverables")
            res = audit_deliverables(root)
            checks["deliverables"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
        if not explicit_sub or args.check_design_3ab:
            modes.append("design_3ab")
            res = audit_design_3ab(root)
            checks["design_3ab"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])

    if args.video:
        modes.append("video")
        v_rc, v_res = audit_video(
            args.video.expanduser().resolve(),
            expected_duration=args.expected_duration,
            duration_tol=args.duration_tol,
            min_fps=args.min_fps,
            require_ffprobe=args.require_ffprobe,
        )
        checks["video"] = v_res
        all_errors.extend(v_res.get("errors", []))
        all_warnings.extend(v_res.get("warnings", []))
        if v_res.get("degraded"):
            degraded = True
        if v_rc == 3:
            exit_code = 3

    if args.source_image or args.mask or args.generated_image:
        if not (args.source_image and args.mask and args.generated_image):
            print("[ERROR] Hard Mask 校验需同时传入 --source-image、--mask 与 --generated-image", file=sys.stderr)
            return 2
        modes.append("hard_mask")
        hm_res = audit_hard_mask(
            args.source_image.expanduser().resolve(),
            args.mask.expanduser().resolve(),
            args.generated_image.expanduser().resolve(),
            max_mae=args.max_mae,
            min_psnr=args.min_psnr,
        )
        checks["hard_mask"] = hm_res
        all_errors.extend(hm_res["errors"])
        all_warnings.extend(hm_res["warnings"])

    if args.tech_pack:
        modes.append("proportion")
        pr_res = audit_proportion(
            args.tech_pack.expanduser().resolve(),
            measured_ratio=args.measured_ratio,
            ratio_spec_path=args.ratio_spec.expanduser().resolve() if args.ratio_spec else None,
            anatomy_ref=args.anatomy_ref,
            ref_mm=args.ref_mm,
            axis=args.axis,
            max_drift_pct=args.max_drift_pct,
        )
        checks["proportion"] = pr_res
        all_errors.extend(pr_res["errors"])
        all_warnings.extend(pr_res["warnings"])

    if not modes:
        print("[ERROR] 请至少启用一种审计模式（--project-root / --video / --source-image+--mask+--generated-image / --tech-pack）", file=sys.stderr)
        return 2

    passed = len(all_errors) == 0 and exit_code == 0
    if exit_code == 0 and not passed:
        exit_code = 1

    report = {
        "passed": passed,
        "modes": modes,
        "degraded": degraded,
        "checks": checks,
        "errors": all_errors,
        "warnings": all_warnings,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if passed else ("[DEGRADED]" if exit_code == 3 else "[BLOCKED]")
        print(f"{tag} 珠宝统一媒体与交付审计完成（modes={','.join(modes)}, errors={len(all_errors)}, warnings={len(all_warnings)}）")
        for w in all_warnings:
            print(f"  [WARN] {w}")
        for e in all_errors:
            print(f"  - {e}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
