#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 native editable .pptx composer (python-pptx primary engine).
Strictly stdlib-only at module top level: NEVER imports `pptx` unconditionally.
When `python-pptx` is unavailable, exits gracefully with code 3 and structured JSON diagnostics
plus a zero-pollution `uv run --python 3.12 --with python-pptx` invocation command.

Layout & image handling guarantees:
  - Dedicated native DrawingML geometric layouts for ALL jewelry slide types (`cover_asymmetric`,
    `cover_centered`, `executive_summary`, `kpi_metrics`, `two_column_cards`, `three_column_pillars`,
    `comparison_table`, `six_angle_grid`, `macro_gallery_pair`, `vi_palette_board`, `compliance_checklist`,
    `closing_signoff`, `section_divider`, `timeline_roadmap`) via a single pure-stdlib blueprint engine
    `compute_slide_layout_spec()` shared by both real `.pptx` rendering and `--dry-run-layouts`.
  - Missing image: gracefully renders a restrained whitespace composition frame using the locked
    preset `surface` + `hairline` border and clean Chinese label (strictly zero TBD/TODO/[待填]).
  - Present image: preserves exact natural aspect ratio via centered `contain` or lossless OOXML
    `cover` cropping (`crop_left/right/top/bottom`), guaranteeing zero stretching distortion.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import sys
from pathlib import Path

CANVAS_W_IN = 13.333
CANVAS_H_IN = 7.5
KPI_TOKEN_RE = re.compile(r"(?:[><=±]{0,2}\s*¥?\d[\d,.]*(?:\s*(?:%|g|mm3|mm|颗|款|倍|元|万))?)")

FRIENDLY_VIEW_LABELS = {
    "01_hero_3q": "主视 3/4 构图留白区",
    "02_front_ortho": "正视正交构图留白区",
    "03_side_profile": "侧视轮廓构图留白区",
    "04_top_down": "俯视比例构图留白区",
    "05_bottom_gallery": "仰视底托结构留白区",
    "06_macro_setting": "微距镶口工艺留白区",
}


def detect_runtime_env(plan_path: str = "deck-plan.json", out_path: str = "collection-deck.pptx") -> dict:
    forced_missing = os.environ.get("JEWELRY_FORCE_NO_PPTX") == "1"
    has_pptx = False if forced_missing else (importlib.util.find_spec("pptx") is not None)
    has_lxml = False if forced_missing else (importlib.util.find_spec("lxml") is not None)
    has_pil = False if forced_missing else (importlib.util.find_spec("PIL") is not None)
    uv_bin = shutil.which("uv")
    script_rel = "scripts/jewelry_pptx_build.py"
    rec_cmd = (
        f"uv run --python 3.12 --with python-pptx python3 -B {script_rel} --plan {plan_path} --out {out_path}"
        if uv_bin
        else f"python3 -m pip install python-pptx && python3 -B {script_rel} --plan {plan_path} --out {out_path}"
    )
    missing = [name for name, ok in (("python-pptx", has_pptx), ("lxml", has_lxml), ("Pillow", has_pil)) if not ok]
    return {
        "status": "READY" if has_pptx else "RUNTIME_MISSING",
        "pythonExecutable": sys.executable,
        "pythonVersion": sys.version.split()[0],
        "pythonPptxAvailable": has_pptx,
        "lxmlAvailable": has_lxml,
        "pillowAvailable": has_pil,
        "uvAvailable": uv_bin is not None,
        "missing": missing,
        "recommendedCommand": rec_cmd,
    }


def probe_image_wh(img_path: Path) -> tuple[int, int] | None:
    if not img_path.is_file():
        return None
    data = img_path.read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 4 < len(data):
            if data[idx] != 0xFF:
                break
            marker = data[idx + 1]
            idx += 2
            if marker in (0xC0, 0xC1, 0xC2):
                if idx + 7 < len(data):
                    h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                    return (w, h)
                break
            if marker in (0xD8, 0xD9):
                continue
            idx += struct.unpack(">H", data[idx : idx + 2])[0]
    return None


def friendly_whitespace_label(raw_path: str) -> str:
    stem = Path(raw_path).stem.lower() if raw_path else ""
    for key, label in FRIENDLY_VIEW_LABELS.items():
        if key in stem:
            return label
    return "系列主视觉留白构图区"


def compute_image_placement(
    img_ref: dict | None,
    left: float,
    top: float,
    box_w: float,
    box_h: float,
    mode: str = "contain",
) -> dict:
    """Compute aspect-safe placement or restrained whitespace composition frame (zero external deps)."""
    raw_path = str((img_ref or {}).get("path", "")).strip()
    img_p = Path(raw_path) if raw_path else None
    if img_p is None or not img_p.is_file():
        return {
            "action": "whitespace_frame",
            "mode": mode,
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "label": friendly_whitespace_label(raw_path),
            "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
            "aspectDriftPct": 0.0,
        }

    wh = probe_image_wh(img_p)
    if not wh or wh[0] <= 0 or wh[1] <= 0:
        return {
            "action": "whitespace_frame",
            "mode": mode,
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "label": friendly_whitespace_label(raw_path),
            "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
            "aspectDriftPct": 0.0,
        }

    iw, ih = float(wh[0]), float(wh[1])
    nat_ratio = iw / ih
    box_ratio = box_w / box_h

    if mode == "cover":
        crop = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
        if nat_ratio > box_ratio:
            keep_frac = box_ratio / nat_ratio
            trim = (1.0 - keep_frac) / 2.0
            crop["left"] = round(trim, 6)
            crop["right"] = round(trim, 6)
        elif nat_ratio < box_ratio:
            keep_frac = nat_ratio / box_ratio
            trim = (1.0 - keep_frac) / 2.0
            crop["top"] = round(trim, 6)
            crop["bottom"] = round(trim, 6)
        eff_w = iw * (1.0 - crop["left"] - crop["right"])
        eff_h = ih * (1.0 - crop["top"] - crop["bottom"])
        eff_ratio = eff_w / eff_h if eff_h > 0 else box_ratio
        drift_pct = round(abs(box_ratio - eff_ratio) / eff_ratio * 100.0, 4)
        return {
            "action": "place_image",
            "mode": "cover",
            "path": str(img_p),
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "crop": crop,
            "aspectDriftPct": drift_pct,
        }

    scale = min(box_w / iw, box_h / ih)
    draw_w, draw_h = iw * scale, ih * scale
    dx = left + (box_w - draw_w) / 2.0
    dy = top + (box_h - draw_h) / 2.0
    placed_ratio = draw_w / draw_h if draw_h > 0 else nat_ratio
    drift_pct = round(abs(placed_ratio - nat_ratio) / nat_ratio * 100.0, 4)
    return {
        "action": "place_image",
        "mode": "contain",
        "path": str(img_p),
        "left": round(dx, 4),
        "top": round(dy, 4),
        "width": round(draw_w, 4),
        "height": round(draw_h, 4),
        "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
        "aspectDriftPct": drift_pct,
    }


def _extract_kpis_for_slide(sl: dict) -> list[dict]:
    explicit = sl.get("kpis")
    if isinstance(explicit, list) and explicit:
        return [
            {
                "value": str(item.get("value", "01"))[:14],
                "label": str(item.get("label", "核心指标"))[:18],
                "note": str(item.get("note", ""))[:26],
            }
            for item in explicit[:4]
        ]

    cards: list[dict] = []
    bullets = sl.get("bullets") or []
    for idx, b in enumerate(bullets[:3], 1):
        m = KPI_TOKEN_RE.search(b)
        val = m.group(0).strip() if (m and m.group(0).strip()) else f"0{idx}"
        parts = re.split(r"[：:|]", b, maxsplit=1)
        label = parts[0].strip()[:14] if parts else f"核心指标 {idx:02d}"
        note = (parts[1].strip() if len(parts) > 1 else b)[:24]
        cards.append({"value": val[:14], "label": label, "note": note})
    while len(cards) < 3:
        n = len(cards) + 1
        cards.append({"value": f"0{n}", "label": f"核验维 {n:02d}", "note": "详见真相源冻结项"})
    return cards[:4]


def _rect(role: str, left: float, top: float, width: float, height: float, fill_key: str, line_key: str | None = "hairline", line_pt: float = 0.5) -> dict:
    return {
        "kind": "rect",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "fillKey": fill_key,
        "lineKey": line_key,
        "linePt": line_pt,
    }


def _textbox(
    role: str,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    size_pt: float,
    color_key: str,
    bold: bool = False,
    align: str = "left",
    is_title: bool = False,
    line_spacing: float = 1.38,
) -> dict:
    return {
        "kind": "textbox",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "text": text,
        "sizePt": size_pt,
        "colorKey": color_key,
        "bold": bold,
        "align": align,
        "isTitle": is_title,
        "lineSpacing": line_spacing,
    }


def _bullets_box(role: str, left: float, top: float, width: float, height: float, bullets: list[str], size_pt: float = 13.5, color_key: str = "textSecondary") -> dict:
    return {
        "kind": "bullets",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "bullets": bullets,
        "sizePt": size_pt,
        "colorKey": color_key,
    }


def _image_slot(role: str, img_ref: dict | None, left: float, top: float, width: float, height: float, mode: str = "contain") -> dict:
    return {
        "kind": "image_slot",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "placement": compute_image_placement(img_ref, left, top, width, height, mode=mode),
    }


def compute_slide_layout_spec(sl: dict, pal: dict, layout_style: dict) -> dict:
    """Single source of truth for slide DrawingML geometry (pure stdlib, shared by dry-run & real build)."""
    lt = str(sl.get("layoutType", ""))
    hairline_pt = float(layout_style.get("hairlinePt", 0.5))
    prims: list[dict] = []
    bullets = list(sl.get("bullets") or [])

    if lt in ("cover_asymmetric", "cover_centered"):
        align = "center" if lt == "cover_centered" else "left"
        title_w = 11.0 if lt == "cover_centered" else 6.8
        left_x = 1.15 if lt == "cover_centered" else 0.75
        prims.append(_textbox("cover_kicker", left_x, 1.35, title_w, 0.40, sl.get("kicker", ""), 12, "accent", align=align, is_title=True, line_spacing=1.15))
        prims.append(_textbox("cover_title", left_x, 1.90, title_w, 1.75, sl["title"], 40, "textPrimary", bold=True, align=align, is_title=True, line_spacing=1.18))
        prims.append(_textbox("cover_subtitle", left_x, 3.85, title_w, 1.15, sl.get("subtitle", ""), 16, "textSecondary", align=align, line_spacing=1.42))
        if bullets:
            prims.append(_bullets_box("cover_meta", left_x, 5.25, title_w, 1.40, bullets[:2], size_pt=12.5))
        if lt == "cover_asymmetric":
            hero_ref = (sl.get("imageRefs") or [None])[0]
            prims.append(_image_slot("cover_hero", hero_ref, 7.95, 0.95, 4.65, 5.65, mode="cover"))
        branch = lt
    elif lt == "section_divider":
        part_num = re.search(r"(\d+)", sl.get("kicker", ""))
        num_txt = f"{int(part_num.group(1)):02d}" if part_num else f"{int(sl.get('slideNo', 1)):02d}"
        prims.append(_textbox("section_number", 0.95, 1.55, 2.80, 1.40, num_txt, 72, "accent", bold=True, is_title=True, line_spacing=1.0))
        prims.append(_textbox("section_kicker", 0.95, 3.15, 9.50, 0.38, sl.get("kicker", ""), 12, "textSecondary", is_title=True, line_spacing=1.15))
        prims.append(_textbox("section_title", 0.95, 3.65, 10.60, 1.10, sl["title"], 34, "textPrimary", bold=True, is_title=True, line_spacing=1.22))
        if sl.get("subtitle"):
            prims.append(_textbox("section_subtitle", 0.95, 4.95, 9.60, 0.90, sl["subtitle"], 15, "textSecondary", line_spacing=1.42))
        if sl.get("slideNo", 1) > 1:
            prims.append(_textbox("page_num", 11.75, 6.92, 0.85, 0.32, f"{sl['slideNo']:02d}", 10, "textSecondary", align="right", line_spacing=1.0))
        branch = "section_divider"
    else:
        # Standard header & footer (strictly zero accent bar under title!)
        prims.append(_textbox("header_kicker", 0.75, 0.55, 9.50, 0.32, sl.get("kicker", ""), 11, "accent", is_title=True, line_spacing=1.1))
        prims.append(_textbox("header_title", 0.75, 0.90, 11.83, 0.62, sl["title"], 25, "textPrimary", bold=True, is_title=True, line_spacing=1.18))
        if sl.get("slideNo", 1) > 1:
            prims.append(_textbox("page_num", 11.75, 6.92, 0.85, 0.32, f"{sl['slideNo']:02d}", 10, "textSecondary", align="right", line_spacing=1.0))

        if lt == "comparison_table" and sl.get("table"):
            branch = "comparison_table"
            tbl_data = sl["table"]
            n_rows = 1 + len(tbl_data.get("rows", []))
            prims.append({
                "kind": "table",
                "role": "data_table",
                "left": 0.75,
                "top": 1.78,
                "width": 11.83,
                "height": round(min(3.70, 0.54 * n_rows), 4),
                "table": tbl_data,
            })
            if bullets:
                prims.append(_bullets_box("table_notes", 0.75, 5.72, 11.83, 1.00, bullets[:2], size_pt=12.0))
        elif lt == "six_angle_grid":
            branch = "six_angle_grid"
            imgs = sl.get("imageRefs") or []
            prims.append(_image_slot("angle_hero", imgs[0] if imgs else None, 0.75, 1.75, 5.20, 4.35, mode="contain"))
            coords = [(6.20, 1.75), (8.45, 1.75), (10.70, 1.75), (6.20, 4.05), (8.45, 4.05)]
            for idx_c, (cx, cy) in enumerate(coords, 1):
                ref = imgs[idx_c] if idx_c < len(imgs) else None
                prims.append(_image_slot(f"angle_sub_{idx_c}", ref, cx, cy, 2.05, 2.05, mode="contain"))
            if bullets:
                prims.append(_bullets_box("angle_caption", 0.75, 6.24, 11.83, 0.55, bullets[:1], size_pt=12.0))
        elif lt == "macro_gallery_pair":
            branch = "macro_gallery_pair"
            imgs = sl.get("imageRefs") or []
            prims.append(_image_slot("macro_left", imgs[0] if len(imgs) >= 1 else None, 0.75, 1.75, 5.70, 3.65, mode="contain"))
            prims.append(_image_slot("macro_right", imgs[1] if len(imgs) >= 2 else None, 6.85, 1.75, 5.70, 3.65, mode="contain"))
            prims.append(_bullets_box("macro_notes", 0.75, 5.62, 11.83, 1.15, bullets[:2], size_pt=13.0))
        elif lt == "vi_palette_board":
            branch = "vi_palette_board"
            swatch_keys = [("BG 底色", "bg"), ("SURFACE 辅助面", "surface"), ("INK 主字", "textPrimary"), ("ACCENT 主强调", "accent"), ("ALT 次强调", "accentAlt")]
            for i, (label, k) in enumerate(swatch_keys):
                sx = 0.75 + i * 2.40
                prims.append(_rect(f"swatch_box_{i+1}", sx, 1.85, 2.15, 1.55, fill_key=k, line_key="hairline", line_pt=0.75))
                prims.append(_textbox(f"swatch_label_{i+1}", sx, 3.52, 2.15, 0.55, f"{label}\n{pal[k]}", 11, "textSecondary", line_spacing=1.25))
            prims.append(_bullets_box("vi_specs", 0.75, 4.35, 11.83, 2.35, bullets[:4], size_pt=13.5))
        elif lt == "executive_summary":
            branch = "executive_summary"
            lead = bullets[0] if bullets else sl["title"]
            rest = bullets[1:4] if len(bullets) > 1 else [sl["title"]]
            prims.append(_rect("summary_panel", 0.75, 1.80, 4.55, 4.72, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("summary_tag", 1.05, 2.10, 3.95, 0.34, "CORE CONCLUSION", 11, "accent", is_title=True, line_spacing=1.1))
            prims.append(_textbox("summary_lead", 1.05, 2.60, 3.95, 2.95, lead, 16.5, "textPrimary", bold=False, line_spacing=1.42))
            prims.append(_textbox("summary_source", 1.05, 5.95, 3.95, 0.38, f"依据：{sl.get('notesSource', 'COLLECTION_BRIEF.md')}", 10.5, "textSecondary", line_spacing=1.15))
            for idx_r, item in enumerate(rest[:3]):
                ry = 1.80 + idx_r * 1.64
                prims.append(_rect(f"insight_accent_bar_{idx_r+1}", 5.65, ry + 0.08, 0.045, 1.24, fill_key="accent", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"insight_num_{idx_r+1}", 5.85, ry + 0.04, 0.70, 0.45, f"{idx_r+1:02d}", 18, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_textbox(f"insight_body_{idx_r+1}", 6.65, ry + 0.06, 5.90, 1.30, item, 13.5, "textSecondary", line_spacing=1.40))
        elif lt == "kpi_metrics":
            branch = "kpi_metrics"
            kpis = _extract_kpis_for_slide(sl)
            n_k = len(kpis)
            gap = 0.30
            card_w = (11.83 - gap * (n_k - 1)) / n_k
            for idx_k, kpi in enumerate(kpis):
                kx = 0.75 + idx_k * (card_w + gap)
                prims.append(_rect(f"kpi_card_{idx_k+1}", kx, 1.85, card_w, 2.75, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"kpi_label_{idx_k+1}", kx + 0.25, 2.08, card_w - 0.50, 0.36, kpi["label"], 11.5, "textSecondary", line_spacing=1.15))
                prims.append(_textbox(f"kpi_value_{idx_k+1}", kx + 0.25, 2.60, card_w - 0.50, 1.05, kpi["value"], 36 if len(kpi["value"]) > 6 else 42, "accent", bold=True, is_title=True, line_spacing=1.05))
                prims.append(_textbox(f"kpi_note_{idx_k+1}", kx + 0.25, 3.88, card_w - 0.50, 0.52, kpi["note"], 10.5, "textSecondary", line_spacing=1.25))
            prims.append(_rect("kpi_divider", 0.75, 4.86, 11.83, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
            prims.append(_bullets_box("kpi_takeaway", 0.75, 5.05, 11.83, 1.55, bullets[:2], size_pt=13.0))
        elif lt == "two_column_cards":
            branch = "two_column_cards"
            mid = max(1, (len(bullets) + 1) // 2)
            col_groups = [bullets[:mid] or [sl["title"]], bullets[mid:] or bullets[:1]]
            col_titles = ["核心维度 A", "核心维度 B"]
            for idx_col, items in enumerate(col_groups):
                cx = 0.75 + idx_col * 6.11
                prims.append(_rect(f"col_card_{idx_col+1}", cx, 1.82, 5.72, 4.72, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"col_tag_{idx_col+1}", cx + 0.32, 2.08, 1.60, 0.32, f"0{idx_col+1}", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_textbox(f"col_title_{idx_col+1}", cx + 0.32, 2.48, 5.08, 0.45, col_titles[idx_col], 16.5, "textPrimary", bold=True, is_title=True, line_spacing=1.2))
                prims.append(_bullets_box(f"col_body_{idx_col+1}", cx + 0.32, 3.10, 5.08, 3.18, items[:3], size_pt=13.5))
        elif lt == "three_column_pillars":
            branch = "three_column_pillars"
            padded = list(bullets[:3])
            while len(padded) < 3:
                padded.append("按冻结规范与门禁要求执行落地")
            gap = 0.305
            col_w = 3.74
            for idx_p, item in enumerate(padded[:3]):
                px = 0.75 + idx_p * (col_w + gap)
                parts = re.split(r"[：:]", item, maxsplit=1)
                p_title = parts[0].strip()[:16] if len(parts) > 1 else f"核心支柱 {idx_p+1:02d}"
                p_body = parts[1].strip() if len(parts) > 1 else item
                prims.append(_rect(f"pillar_card_{idx_p+1}", px, 1.82, col_w, 4.72, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"pillar_num_{idx_p+1}", px + 0.28, 2.08, 1.20, 0.65, f"{idx_p+1:02d}", 28, "accent", bold=True, is_title=True, line_spacing=1.05))
                prims.append(_textbox(f"pillar_title_{idx_p+1}", px + 0.28, 2.86, col_w - 0.56, 0.55, p_title, 16, "textPrimary", bold=True, is_title=True, line_spacing=1.22))
                prims.append(_rect(f"pillar_rule_{idx_p+1}", px + 0.28, 3.55, col_w - 0.56, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"pillar_body_{idx_p+1}", px + 0.28, 3.78, col_w - 0.56, 2.45, p_body, 13.0, "textSecondary", line_spacing=1.42))
        elif lt == "compliance_checklist":
            branch = "compliance_checklist"
            prims.append(_rect("gate_sidebar", 0.75, 1.82, 3.20, 4.72, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("gate_sidebar_kicker", 1.02, 2.15, 2.66, 0.36, "HARD GATE", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
            prims.append(_textbox("gate_sidebar_title", 1.02, 2.68, 2.66, 1.15, "红线核验与合规闭环", 18, "textPrimary", bold=True, is_title=True, line_spacing=1.28))
            prims.append(_textbox("gate_sidebar_src", 1.02, 4.10, 2.66, 1.95, f"核验依据：\n{sl.get('notesSource', 'COLLECTION_BRIEF.md')}\n\n一票否决项全检通过后方可进入下一阶段。", 12.0, "textSecondary", line_spacing=1.42))
            items = bullets[:4] or ["全量合规与边界核验通过"]
            row_h = 1.04
            row_gap = 0.18
            for idx_c, item in enumerate(items):
                ry = 1.82 + idx_c * (row_h + row_gap)
                prims.append(_rect(f"check_row_bg_{idx_c+1}", 4.25, ry, 8.33, row_h, fill_key="bg", line_key="hairline", line_pt=hairline_pt))
                prims.append(_rect(f"check_box_{idx_c+1}", 4.48, ry + 0.38, 0.24, 0.24, fill_key="surface", line_key="accent", line_pt=1.0))
                prims.append(_textbox(f"check_text_{idx_c+1}", 4.92, ry + 0.16, 6.20, 0.72, item, 13.0, "textPrimary", line_spacing=1.32))
                prims.append(_textbox(f"check_status_{idx_c+1}", 11.25, ry + 0.34, 1.15, 0.36, "LOCK", 10.5, "accent", bold=True, align="right", is_title=True, line_spacing=1.1))
        elif lt == "closing_signoff":
            branch = "closing_signoff"
            prims.append(_rect("approval_panel", 0.75, 1.85, 11.83, 2.55, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("approval_label", 1.10, 2.08, 4.00, 0.34, "待拍板冻结事项", 12, "accent", bold=True, is_title=True, line_spacing=1.1))
            prims.append(_bullets_box("approval_items", 1.10, 2.55, 11.10, 1.65, bullets[:3], size_pt=13.5, color_key="textPrimary"))
            sign_roles = ["产品 / 研发负责人", "工艺 / 起版确认", "最终决策拍板"]
            gap = 0.305
            slot_w = 3.74
            for idx_s, role_title in enumerate(sign_roles):
                sx = 0.75 + idx_s * (slot_w + gap)
                prims.append(_rect(f"signoff_slot_{idx_s+1}", sx, 4.75, slot_w, 1.78, fill_key="bg", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"signoff_role_{idx_s+1}", sx + 0.24, 4.95, slot_w - 0.48, 0.34, role_title, 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_rect(f"signoff_line_{idx_s+1}", sx + 0.24, 5.95, slot_w - 0.48, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"signoff_date_{idx_s+1}", sx + 0.24, 6.06, slot_w - 0.48, 0.32, "签字与日期：年  月  日", 10.0, "textSecondary", line_spacing=1.1))
        elif lt == "timeline_roadmap":
            branch = "timeline_roadmap"
            steps = bullets[:4] or ["阶段节点推进"]
            n_st = max(3, len(steps))
            while len(steps) < n_st:
                steps.append("按里程碑门禁复核交付")
            gap = 0.28
            node_w = (11.83 - gap * (n_st - 1)) / n_st
            prims.append(_rect("timeline_axis", 0.75, 2.58, 11.83, 0.02, fill_key="hairline", line_key=None, line_pt=0.0))
            for idx_t, st_txt in enumerate(steps[:4]):
                nx = 0.75 + idx_t * (node_w + gap)
                prims.append(_rect(f"milestone_dot_{idx_t+1}", nx + 0.08, 2.48, 0.20, 0.20, fill_key="accent", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"milestone_step_{idx_t+1}", nx, 1.98, node_w, 0.36, f"PHASE {idx_t+1:02d}", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_rect(f"milestone_card_{idx_t+1}", nx, 2.95, node_w, 3.55, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"milestone_body_{idx_t+1}", nx + 0.22, 3.22, node_w - 0.44, 3.00, st_txt, 13.0, "textSecondary", line_spacing=1.40))
        else:
            branch = "fallback_generic_list"
            prims.append(_rect("generic_panel", 0.75, 1.80, 11.83, 4.75, fill_key="surface", line_key="hairline", line_pt=0.75))
            prims.append(_bullets_box("generic_bullets", 1.15, 2.15, 11.00, 4.10, bullets[:4], size_pt=14.0))

    sig_payload = json.dumps(
        {
            "branch": branch,
            "roles": [
                (p["kind"], p["role"], round(p["left"], 1), round(p["top"], 1), round(p["width"], 1), round(p["height"], 1))
                for p in prims
                if p.get("role") not in ("header_kicker", "header_title", "page_num")
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    fp = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:12]

    return {
        "slideNo": sl.get("slideNo", 1),
        "layoutType": lt,
        "rendererBranch": branch,
        "primitiveCount": len(prims),
        "layoutFingerprint": f"{branch}:{fp}",
        "primitives": prims,
    }


def validate_layout_primitives(slide_spec: dict) -> list[str]:
    """Pure-stdlib geometry guard: checks bounds, textbox overlap (>0.055in), and anti-slop title underline."""
    violations: list[str] = []
    sno = slide_spec["slideNo"]
    tboxes: list[tuple[str, tuple[float, float, float, float]]] = []

    for p in slide_spec["primitives"]:
        x, y, w, h = float(p["left"]), float(p["top"]), float(p["width"]), float(p["height"])
        role = p.get("role", p["kind"])
        if x < -1e-3 or y < -1e-3 or x + w > CANVAS_W_IN + 0.01 or y + h > CANVAS_H_IN + 0.01:
            violations.append(f"[OUT_OF_BOUNDS] S{sno} {role} 越出 16:9 画布: ({x},{y},{w},{h})")
        if p["kind"] == "rect" and h <= 0.08 and w >= 0.3 and 1.45 <= y <= 1.72 and p.get("fillKey") == "accent":
            violations.append(f"[ANTI_SLOP_TITLE_UNDERLINE] S{sno} {role} 疑似标题下彩色装饰横线")
        if p["kind"] in ("textbox", "bullets"):
            tboxes.append((role, (x, y, x + w, y + h)))

    tol = 0.055  # ~4pt
    for i in range(len(tboxes)):
        for j in range(i + 1, len(tboxes)):
            ax1, ay1, ax2, ay2 = tboxes[i][1]
            bx1, by1, bx2, by2 = tboxes[j][1]
            if (min(ax2, bx2) - max(ax1, bx1)) > tol and (min(ay2, by2) - max(ay1, by1)) > tol:
                violations.append(f"[TEXTBOX_OVERLAP] S{sno} {tboxes[i][0]} <-> {tboxes[j][0]} 发生重叠")
    return violations


def hex_to_rgb_tuple(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def build_native_pptx(plan: dict, out_path: Path) -> dict:
    from pptx import Presentation  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    pal = plan["style"]["palette"]
    typo = plan["style"]["typography"]
    layout_style = plan["style"].get("layoutStyle", {})
    zh_title = (typo.get("zhTitle") or ["PingFang SC"])[0]
    zh_body = (typo.get("zhBody") or ["PingFang SC"])[0]
    en_title = (typo.get("enTitle") or ["Georgia"])[0]
    en_body = (typo.get("enBody") or ["Calibri"])[0]

    prs = Presentation()
    prs.slide_width = Inches(CANVAS_W_IN)
    prs.slide_height = Inches(CANVAS_H_IN)
    blank_layout = prs.slide_layouts[6]

    align_map = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}

    def rgb(key: str) -> RGBColor:
        return RGBColor(*hex_to_rgb_tuple(pal[key]))

    def set_run_dual_font(run, ea_name: str, latin_name: str):
        run.font.name = latin_name
        rpr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:latin"):
            old = rpr.find(qn(tag))
            if old is not None:
                rpr.remove(old)
        ea = OxmlElement("a:ea")
        ea.set("typeface", ea_name)
        latin = OxmlElement("a:latin")
        latin.set("typeface", latin_name)
        rpr.append(latin)
        rpr.append(ea)

    def render_textbox(slide, spec: dict):
        tb = slide.shapes.add_textbox(Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"]))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align_map.get(spec.get("align", "left"), PP_ALIGN.LEFT)
        p.line_spacing = float(spec.get("lineSpacing", 1.38))
        run = p.add_run()
        run.text = str(spec.get("text", ""))
        run.font.size = Pt(float(spec["sizePt"]))
        run.font.bold = bool(spec.get("bold", False))
        run.font.color.rgb = rgb(spec["colorKey"])
        is_t = bool(spec.get("isTitle", False))
        set_run_dual_font(run, zh_title if is_t else zh_body, en_title if is_t else en_body)

    def render_bullets(slide, spec: dict):
        tb = slide.shapes.add_textbox(Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"]))
        tf = tb.text_frame
        tf.word_wrap = True
        for idx, item in enumerate(spec.get("bullets") or []):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.LEFT
            p.line_spacing = 1.40
            p.space_after = Pt(7)
            run = p.add_run()
            run.text = f"—  {item}"
            run.font.size = Pt(float(spec.get("sizePt", 13.5)))
            run.font.bold = False
            run.font.color.rgb = rgb(spec.get("colorKey", "textSecondary"))
            set_run_dual_font(run, zh_body, en_body)

    def render_rect(slide, spec: dict):
        rect = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"])
        )
        rect.fill.solid()
        rect.fill.fore_color.rgb = rgb(spec["fillKey"])
        if spec.get("lineKey") and float(spec.get("linePt", 0.0)) > 0:
            rect.line.color.rgb = rgb(spec["lineKey"])
            rect.line.width = Pt(float(spec["linePt"]))
        else:
            rect.line.fill.background()

    def render_image_slot(slide, spec: dict):
        pl = spec["placement"]
        if pl["action"] == "whitespace_frame":
            rect = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(pl["left"]), Inches(pl["top"]), Inches(pl["width"]), Inches(pl["height"])
            )
            rect.fill.solid()
            rect.fill.fore_color.rgb = rgb("surface")
            rect.line.color.rgb = rgb("hairline")
            rect.line.width = Pt(float(layout_style.get("hairlinePt", 0.5)))
            render_textbox(slide, {
                "left": pl["left"] + 0.15,
                "top": pl["top"] + pl["height"] / 2.0 - 0.22,
                "width": max(0.5, pl["width"] - 0.30),
                "height": 0.44,
                "text": pl["label"],
                "sizePt": 10.5,
                "colorKey": "textSecondary",
                "align": "center",
                "lineSpacing": 1.2,
            })
            return
        pic = slide.shapes.add_picture(
            pl["path"],
            Inches(pl["left"]),
            Inches(pl["top"]),
            width=Inches(pl["width"]),
            height=Inches(pl["height"]),
        )
        crop = pl["crop"]
        if any(crop.values()):
            pic.crop_left = crop["left"]
            pic.crop_right = crop["right"]
            pic.crop_top = crop["top"]
            pic.crop_bottom = crop["bottom"]
        if layout_style.get("imageBorderOnLight"):
            pic.line.color.rgb = rgb("hairline")
            pic.line.width = Pt(0.5)

    def render_table(slide, spec: dict):
        tbl_data = spec["table"]
        headers = tbl_data.get("headers", [])
        rows = tbl_data.get("rows", [])
        n_rows, n_cols = 1 + len(rows), max(1, len(headers))
        shape = slide.shapes.add_table(
            n_rows, n_cols, Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"])
        )
        tbl = shape.table
        for c_idx, h_txt in enumerate(headers):
            cell = tbl.cell(0, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb("surface")
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = str(h_txt)
            r.font.size = Pt(11.5)
            r.font.bold = True
            r.font.color.rgb = rgb("textPrimary")
            set_run_dual_font(r, zh_body, en_body)
        for r_idx, row in enumerate(rows, 1):
            for c_idx, val in enumerate(row[:n_cols]):
                cell = tbl.cell(r_idx, c_idx)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb("bg")
                p = cell.text_frame.paragraphs[0]
                val_s = str(val)
                if any(ch in val_s for ch in ("¥", "%", "mm", "g")):
                    p.alignment = PP_ALIGN.RIGHT
                r = p.add_run()
                r.text = val_s
                r.font.size = Pt(11)
                r.font.color.rgb = rgb("textSecondary")
                set_run_dual_font(r, zh_body, en_body)

    total = len(plan["slides"])
    for sl in plan["slides"]:
        slide = prs.slides.add_slide(blank_layout)
        bg_fill = slide.background.fill
        bg_fill.solid()
        bg_fill.fore_color.rgb = rgb("bg")

        spec = compute_slide_layout_spec(sl, pal, layout_style)
        for p in spec["primitives"]:
            k = p["kind"]
            if k == "rect":
                render_rect(slide, p)
            elif k == "textbox":
                render_textbox(slide, p)
            elif k == "bullets":
                render_bullets(slide, p)
            elif k == "image_slot":
                render_image_slot(slide, p)
            elif k == "table":
                render_table(slide, p)

        notes = slide.notes_slide.notes_text_frame
        base_note = f"Source: {sl.get('notesSource', 'COLLECTION_BRIEF.md')} | Layout: {sl['layoutType']} | Slide {sl['slideNo']}/{total}"
        extra_note = str(sl.get("notesSummary") or "").strip()
        notes.text = f"{base_note}\n{extra_note}" if extra_note else base_note

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return {
        "passed": True,
        "status": "BUILT",
        "outputPath": str(out_path),
        "slideCount": total,
        "bytes": out_path.stat().st_size,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_pptx_build.py",
        description=(
            "SHIP jewelry-rd L0 原生可编辑 .pptx 构建器（python-pptx 主引擎）。"
            "内置差异化原生 DrawingML 几何蓝图引擎（支持 --dry-run-layouts 离线零依赖自检）；"
            "缺图时自动渲染克制留白构图框，有图时严格等比 contain/cover 守护；"
            "缺失 python-pptx 时严禁抛 Traceback，优雅返回 exit 3 与结构化诊断 JSON 及 uv 一键执行命令。"
        ),
    )
    parser.add_argument("--plan", type=Path, default=None, help="deck-plan.json 路径（由 jewelry_deck_plan.py 生成）")
    parser.add_argument("--out", type=Path, default=None, help="目标输出 .pptx 路径")
    parser.add_argument("--check-env", action="store_true", help="只读探测 python-pptx/lxml/Pillow/uv 环境并输出诊断")
    parser.add_argument("--dry-run-placements", action="store_true", help="纯标准库预演全部图文落位（含缺图留白框与有图等比参数）")
    parser.add_argument("--dry-run-layouts", action="store_true", help="纯标准库预演全部页面差异化 DrawingML 版式蓝图、几何指纹与防重叠自检")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    plan_arg = str(args.plan) if args.plan else "deck-plan.json"
    out_arg = str(args.out) if args.out else "collection-deck.pptx"
    env_info = detect_runtime_env(plan_arg, out_arg)

    if args.check_env:
        if args.json:
            print(json.dumps(env_info, ensure_ascii=False, indent=2))
        else:
            print(f"[{env_info['status']}] python={env_info['pythonVersion']} | python-pptx={env_info['pythonPptxAvailable']} | uv={env_info['uvAvailable']}")
            if not env_info["pythonPptxAvailable"]:
                print(f"  [HINT] {env_info['recommendedCommand']}")
        return 0

    if args.dry_run_placements:
        if not args.plan:
            print("[ERROR] --dry-run-placements 需要传入 --plan", file=sys.stderr)
            return 2
        plan_path = args.plan.expanduser().resolve()
        if not plan_path.is_file():
            print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
            return 2
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        placements = []
        for sl in plan.get("slides", []):
            lt = sl.get("layoutType")
            imgs = sl.get("imageRefs") or []
            if lt == "cover_asymmetric":
                placements.append({"slideNo": sl["slideNo"], **compute_image_placement(imgs[0] if imgs else None, 7.95, 0.95, 4.65, 5.65, mode="cover")})
            elif lt == "six_angle_grid":
                placements.append({"slideNo": sl["slideNo"], **compute_image_placement(imgs[0] if imgs else None, 0.75, 1.75, 5.2, 4.35, mode="contain")})
                for idx_c in range(1, 6):
                    placements.append({"slideNo": sl["slideNo"], **compute_image_placement(imgs[idx_c] if idx_c < len(imgs) else None, 6.2, 1.75, 2.05, 2.05, mode="contain")})
            elif lt == "macro_gallery_pair":
                for idx_c in range(2):
                    placements.append({"slideNo": sl["slideNo"], **compute_image_placement(imgs[idx_c] if idx_c < len(imgs) else None, 0.75, 1.75, 5.7, 3.65, mode="contain")})
        rep = {"passed": True, "placementCount": len(placements), "placements": placements}
        print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else f"[OK] 预演图文落位 {len(placements)} 处")
        return 0

    if args.dry_run_layouts:
        if not args.plan:
            print("[ERROR] --dry-run-layouts 需要传入 --plan", file=sys.stderr)
            return 2
        plan_path = args.plan.expanduser().resolve()
        if not plan_path.is_file():
            print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
            return 2
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        pal = plan["style"]["palette"]
        layout_style = plan["style"].get("layoutStyle", {})
        slide_specs = []
        all_violations: list[str] = []
        fallback_cnt = 0
        for sl in plan.get("slides", []):
            spec = compute_slide_layout_spec(sl, pal, layout_style)
            if spec["rendererBranch"] == "fallback_generic_list":
                fallback_cnt += 1
            vios = validate_layout_primitives(spec)
            all_violations.extend(vios)
            slide_specs.append({
                "slideNo": spec["slideNo"],
                "layoutType": spec["layoutType"],
                "rendererBranch": spec["rendererBranch"],
                "primitiveCount": spec["primitiveCount"],
                "layoutFingerprint": spec["layoutFingerprint"],
                "violations": vios,
                "primitives": spec["primitives"],
            })
        unique_branches = sorted({s["rendererBranch"] for s in slide_specs})
        passed = (len(all_violations) == 0) and (fallback_cnt == 0)
        rep = {
            "passed": passed,
            "slideCount": len(slide_specs),
            "uniqueLayoutBranches": unique_branches,
            "fallbackGenericCount": fallback_cnt,
            "geometryViolationCount": len(all_violations),
            "geometryViolations": all_violations,
            "slides": slide_specs,
        }
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            tag = "[OK]" if passed else "[BLOCKED]"
            print(
                f"{tag} 版式几何预演完成：slides={len(slide_specs)}, branches={len(unique_branches)}, "
                f"fallback={fallback_cnt}, geometryViolations={len(all_violations)}"
            )
            for v in all_violations:
                print(f"  - {v}", file=sys.stderr)
        return 0 if passed else 1

    if not args.plan or not args.out:
        print("[ERROR] 构建模式需同时传入 --plan 与 --out（或使用 --check-env，见 --help）", file=sys.stderr)
        return 2

    plan_path = args.plan.expanduser().resolve()
    if not plan_path.is_file():
        print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
        return 2

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if not env_info["pythonPptxAvailable"]:
        fallback_artifacts = [v for v in (plan.get("artifacts") or {}).values() if v]
        diag = {
            "passed": False,
            "degraded": True,
            **env_info,
            "fallbackArtifacts": fallback_artifacts,
            "message": "当前 Python 环境未安装 python-pptx，已优雅降级并保留 deck-plan.json 与 style-preview.html；请使用 recommendedCommand 一键出片。",
        }
        if args.json:
            print(json.dumps(diag, ensure_ascii=False, indent=2))
        else:
            print(f"[DEGRADED:RUNTIME_MISSING] {diag['message']}", file=sys.stderr)
            print(f"  [CMD] {diag['recommendedCommand']}", file=sys.stderr)
        return 3

    out_path = args.out.expanduser().resolve()
    res = build_native_pptx(plan, out_path)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 原生可编辑 PPTX 生成完成：{res['outputPath']} ({res['slideCount']} slides, {res['bytes']} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
