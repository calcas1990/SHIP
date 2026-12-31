#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 native editable .pptx composer (python-pptx primary engine).
Strictly stdlib-only at module top level: NEVER imports `pptx` unconditionally.
Reads shared layout/canvas/density SSOT directly from `references/ppt-style-presets.json`
(zero shared .py helper modules).

Capabilities & Hard Gates:
  1. Real `python-pptx` + `lxml.etree` import probe in `--check-env` (never trusts find_spec alone);
     exits gracefully with code 3 and structured JSON diagnostics + `uv` command when unavailable.
  2. Mandatory `style-preview.lock.json` SHA-256 verification (checks `approved=true`, `previewHtmlSha256`,
     live upstream `planInputsSha256` drift detection, `approvedBy`, `approvedDate`); provides explicit
     `--skip-preview-lock` bypass (emits warning and forces `deliveryReady=false`).
  3. Dedicated native DrawingML layouts for all 14 jewelry slide types via `compute_slide_layout_spec()`
     with 8 overflow/safe-margin fixes and pure geometric topology hash `geometryTopologyHash` (zero
     branch/role names in hash input).
  4. `final` mode (or `--strict-images`) hard-blocks missing required images (`FINAL_IMAGE_MISSING_BLOCKED`);
     `draft` mode renders restrained whitespace composition frames (`deliveryReady=false`).
"""
import argparse
from datetime import date
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"

KPI_TOKEN_RE = re.compile(r"(?:[><=±]{0,2}\s*¥?\d[\d,.]*(?:\s*(?:%|g|mm3|mm|颗|款|倍|元|万))?)")
SKU_CODE_RE = re.compile(r"\b(SKU-[A-Za-z0-9_-]+)\b")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

FRIENDLY_VIEW_LABELS = {
    "01_hero_3q": "主视 3/4 构图留白区",
    "02_front_ortho": "正视正交构图留白区",
    "03_side_profile": "侧视轮廓构图留白区",
    "04_top_down": "俯视比例构图留白区",
    "05_bottom_gallery": "仰视底托结构留白区",
    "06_macro_setting": "微距镶口工艺留白区",
}


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def detect_runtime_env(plan_path: str = "deck-plan.json", out_path: str = "collection-deck.pptx") -> dict:
    """Real import verification for python-pptx / lxml / Pillow (no blind find_spec trust)."""
    forced_missing = os.environ.get("JEWELRY_FORCE_NO_PPTX") == "1"
    import_errors: dict[str, str] = {}

    def _real_import(mod_name: str, check_attr: str | None = None) -> bool:
        if forced_missing:
            return False
        try:
            mod = __import__(mod_name, fromlist=[check_attr] if check_attr else [])
            if check_attr and not hasattr(mod, check_attr):
                import_errors[mod_name] = f"missing attribute {check_attr}"
                return False
            return True
        except Exception as exc:
            import_errors[mod_name] = f"{type(exc).__name__}: {exc}"
            return False

    has_pptx = _real_import("pptx", "Presentation")
    has_lxml = _real_import("lxml.etree", "Element")
    has_pil = _real_import("PIL.Image", "open")
    uv_bin = shutil.which("uv")
    script_rel = "scripts/jewelry_pptx_build.py"
    rec_cmd = (
        f"uv run --python 3.12 --with python-pptx python3 -B {script_rel} --plan {plan_path} --out {out_path}"
        if uv_bin
        else f"python3 -m pip install python-pptx && python3 -B {script_rel} --plan {plan_path} --out {out_path}"
    )
    missing = [name for name, ok in (("python-pptx", has_pptx), ("lxml", has_lxml), ("Pillow", has_pil)) if not ok]
    ready = bool(has_pptx and has_lxml)
    return {
        "passed": ready,
        "degraded": not ready,
        "deliveryReady": ready,
        "verifiedChecks": ["runtime_real_import_probe"] if ready else [],
        "skippedChecks": [] if ready else ["native_pptx_render"],
        "status": "READY" if ready else "RUNTIME_MISSING",
        "pythonExecutable": sys.executable,
        "pythonVersion": sys.version.split()[0],
        "pythonPptxAvailable": has_pptx,
        "lxmlAvailable": has_lxml,
        "pillowAvailable": has_pil,
        "importErrors": import_errors,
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


def compute_plan_content_sha256(plan: dict, asset_hashes: dict[str, str] | None = None) -> str:
    """Canonical SHA-256 digest over deck plan visible content, layout, status, style & referenced media digests."""
    ah = {
        str(k): str(v).lower()
        for k, v in (asset_hashes if asset_hashes is not None else (plan.get("assetHashes") or {})).items()
    }
    norm_slides = []
    for sl in plan.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        norm_imgs = []
        for ref in sl.get("imageRefs") or []:
            if not isinstance(ref, dict):
                continue
            rpath = str(ref.get("path") or "")
            norm_imgs.append({
                "role": str(ref.get("role") or ""),
                "path": rpath,
                "exists": bool(ref.get("exists")),
                "assetTier": str(ref.get("assetTier") or ""),
                "sha256": ah.get(rpath, ""),
            })
        norm_slides.append({
            "slideNo": sl.get("slideNo"),
            "layoutType": sl.get("layoutType"),
            "chapterCode": sl.get("chapterCode"),
            "kicker": sl.get("kicker"),
            "title": sl.get("title"),
            "subtitle": sl.get("subtitle"),
            "bullets": sl.get("bullets"),
            "columnTitles": sl.get("columnTitles"),
            "kpis": sl.get("kpis"),
            "table": sl.get("table"),
            "checkStatus": sl.get("checkStatus"),
            "notesSource": sl.get("notesSource"),
            "notesSummary": sl.get("notesSummary"),
            "imageRefs": norm_imgs,
        })
    style = plan.get("style") or {}
    payload = {
        "deckType": plan.get("deckType"),
        "mode": plan.get("mode"),
        "buildState": plan.get("buildState"),
        "prototypeVariant": plan.get("prototypeVariant"),
        "collectionTitle": (plan.get("collectionMeta") or {}).get("collectionTitle"),
        "sourceSkuOrder": plan.get("sourceSkuOrder") or [],
        "style": {
            "routingLevel": style.get("routingLevel"),
            "basePresetId": style.get("basePresetId"),
            "palette": style.get("palette"),
            "typography": style.get("typography"),
            "layoutStyle": style.get("layoutStyle"),
        },
        "slides": norm_slides,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_preview_lock(plan: dict, plan_path: Path, lock_path_arg: Path | None = None) -> dict:
    """Five-layer live recomputation preview lock verifier (P0-R05 / Decision 3A):
    Recomputes live style-preview.html SHA-256, live referenced media asset SHA-256s, live upstream inputHashes,
    and canonical live planContentSha256 (NEVER trusts historical self-reported digest fields inside deck-plan.json).
    """
    errors: list[str] = []
    warnings: list[str] = []
    gate = plan.get("previewLockGate") or {}
    lock_file = (
        lock_path_arg.expanduser().resolve()
        if lock_path_arg
        else (plan_path.parent / str(gate.get("lockFileName") or "style-preview.lock.json"))
    )

    if not lock_file.is_file():
        errors.append(f"[PREVIEW_LOCK_MISSING] 缺少风格样张锁版回执：{lock_file}（请先审核 style-preview.html 并签署回执，或草稿调试传 --skip-preview-lock）")
        return {"passed": False, "lockPath": str(lock_file), "errors": errors, "warnings": warnings}

    try:
        lock = json.loads(lock_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"[PREVIEW_LOCK_INVALID] 锁版回执 JSON 解析失败：{exc}")
        return {"passed": False, "lockPath": str(lock_file), "errors": errors, "warnings": warnings}

    if not isinstance(lock, dict) or lock.get("approved") is not True:
        errors.append("[PREVIEW_LOCK_NOT_APPROVED] style-preview.lock.json 中 approved 必须为 true")

    approver = str(lock.get("approvedBy") or "").strip()
    if not approver or approver.upper() in ("TBD", "TODO", "N/A", "待签"):
        errors.append("[PREVIEW_LOCK_APPROVER_MISSING] style-preview.lock.json 缺少真实 approvedBy 签字人")

    adate = str(lock.get("approvedDate") or "").strip()
    try:
        date.fromisoformat(adate)
    except ValueError:
        errors.append(f"[PREVIEW_LOCK_DATE_INVALID] style-preview.lock.json 缺少合法 ISO approvedDate：{adate!r}")

    # 1. Verify style-preview.html live SHA-256 against both plan and lock receipt
    expected_html_sha = str(gate.get("previewHtmlSha256") or "").strip().lower()
    lock_html_sha = str(lock.get("previewHtmlSha256") or "").strip().lower()
    preview_html_path = Path(str((plan.get("artifacts") or {}).get("previewHtml") or (plan_path.parent / "style-preview.html")))
    if not preview_html_path.is_file():
        errors.append(f"[PREVIEW_HTML_MISSING] 缺少 style-preview.html：{preview_html_path}")
    else:
        live_html_sha = sha256_file(preview_html_path).lower()
        if not SHA256_HEX_RE.match(lock_html_sha) or lock_html_sha != live_html_sha:
            errors.append(
                f"[PREVIEW_LOCK_HASH_MISMATCH] style-preview.html 实时 SHA-256 ({live_html_sha[:12]}) 与锁版回执 ({lock_html_sha[:12]}) 不一致"
            )
        if not SHA256_HEX_RE.match(expected_html_sha) or expected_html_sha != live_html_sha:
            errors.append(
                f"[PREVIEW_LOCK_HASH_MISMATCH] style-preview.html 与 deck-plan.json 登记哈希 ({expected_html_sha[:12]}) 缺失或不一致"
            )

    # 2. Require non-empty inputHashes manifest & valid lock digests (blocks empty-manifest bypass)
    recorded_hashes = plan.get("inputHashes")
    recorded_asset_hashes = plan.get("assetHashes") if isinstance(plan.get("assetHashes"), dict) else {}
    if not isinstance(recorded_hashes, dict) or not recorded_hashes:
        errors.append("[PREVIEW_LOCK_MANIFEST_MISSING] deck-plan.json 缺少非空 inputHashes 摘要清单，无法核验真锁版")
        recorded_hashes = {}

    lock_inputs_sha = str(lock.get("planInputsSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(lock_inputs_sha):
        errors.append("[PREVIEW_LOCK_UPSTREAM_DRIFT] style-preview.lock.json 缺少合法 64 位 planInputsSha256 摘要")

    lock_content_sha = str(lock.get("planContentSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(lock_content_sha):
        errors.append("[PREVIEW_LOCK_CONTENT_DIGEST_MISSING] style-preview.lock.json 缺少合法 64 位 planContentSha256 计划正文摘要")

    # 3. Live recompute ALL referenced media assets + detect untracked or swapped images (e.g., transparent PNG swap)
    live_asset_hashes: dict[str, str] = {}
    untracked_assets: list[str] = []
    drifted_assets: list[str] = []
    referenced_paths: set[str] = set()
    for sl in plan.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        for ref in sl.get("imageRefs") or []:
            if not isinstance(ref, dict):
                continue
            rpath = str(ref.get("path") or "").strip()
            if not rpath:
                continue
            fp = Path(rpath)
            if ref.get("exists") or fp.is_file():
                referenced_paths.add(rpath)
                if not fp.is_file():
                    drifted_assets.append(f"{fp.name}(缺失)")
                    continue
                cur_sha = sha256_file(fp).lower()
                live_asset_hashes[rpath] = cur_sha
                reg_sha = str(recorded_asset_hashes.get(rpath) or recorded_hashes.get(rpath) or "").strip().lower()
                if not reg_sha:
                    untracked_assets.append(fp.name)
                elif reg_sha != cur_sha:
                    drifted_assets.append(f"{fp.name}(已替换/篡改)")

    for rpath, reg_sha in recorded_asset_hashes.items():
        if rpath in referenced_paths:
            continue
        fp = Path(str(rpath))
        if not fp.is_file():
            drifted_assets.append(f"{fp.name}(登记资产缺失)")
        else:
            cur_sha = sha256_file(fp).lower()
            live_asset_hashes[str(rpath)] = cur_sha
            if cur_sha != str(reg_sha).strip().lower():
                drifted_assets.append(f"{fp.name}(登记资产已篡改)")

    if untracked_assets:
        errors.append(
            f"[PREVIEW_LOCK_UNTRACKED_ASSET] 计划中存在未纳入锁版摘要清单的媒体资产（疑似换图）：{', '.join(sorted(set(untracked_assets))[:6])}"
        )
    if drifted_assets:
        errors.append(
            f"[PREVIEW_LOCK_ASSET_DRIFT] 引用媒体资产自锁版后已被替换或缺失，旧锁版自动失效：{', '.join(drifted_assets[:6])}"
        )

    # 4. Live recompute ALL upstream inputHashes & verify live planInputsSha256 against lock receipt
    if recorded_hashes:
        live_input_hashes: dict[str, str] = {}
        drifted_inputs: list[str] = []
        for fstr, old_sha in recorded_hashes.items():
            fp = Path(str(fstr))
            if not fp.is_file():
                drifted_inputs.append(f"{fp.name}(缺失)")
                live_input_hashes[str(fstr)] = ""
            else:
                cur_sha = sha256_file(fp).lower()
                live_input_hashes[str(fstr)] = cur_sha
                if cur_sha != str(old_sha).strip().lower():
                    drifted_inputs.append(f"{fp.name}(已变更)")
        if drifted_inputs:
            errors.append(
                f"[PREVIEW_LOCK_UPSTREAM_DRIFT] 上游输入文件自大纲生成后已变更，旧锁版自动失效：{', '.join(drifted_inputs[:6])}"
            )
        live_inputs_sha = sha256_bytes(json.dumps(live_input_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8")).lower()
        if SHA256_HEX_RE.match(lock_inputs_sha) and live_inputs_sha != lock_inputs_sha:
            errors.append(
                f"[PREVIEW_LOCK_UPSTREAM_DRIFT] 实时重算 planInputsSha256 ({live_inputs_sha[:12]}) 与锁版回执 ({lock_inputs_sha[:12]}) 不一致，请重新锁版"
            )

    # 5. Live recompute canonical planContentSha256 (blocks title/body/table/layout/style tampering inside deck-plan.json)
    live_content_sha = compute_plan_content_sha256(plan, live_asset_hashes).lower()
    if SHA256_HEX_RE.match(lock_content_sha) and live_content_sha != lock_content_sha:
        errors.append(
            f"[PREVIEW_LOCK_CONTENT_DRIFT] 规范化计划正文实时摘要 ({live_content_sha[:12]}) 与锁版回执 ({lock_content_sha[:12]}) 不一致（疑似篡改标题/正文/表格/版式/素材）"
        )
    gate_content_sha = str(gate.get("planContentSha256") or "").strip().lower()
    if gate_content_sha and live_content_sha != gate_content_sha:
        errors.append(
            f"[PREVIEW_LOCK_CONTENT_DRIFT] deck-plan.json 实时正文摘要 ({live_content_sha[:12]}) 与内嵌 previewLockGate ({gate_content_sha[:12]}) 不一致"
        )

    return {
        "passed": len(errors) == 0,
        "lockPath": str(lock_file),
        "approvedBy": approver,
        "approvedDate": adate,
        "liveContentSha256": live_content_sha,
        "errors": errors,
        "warnings": warnings,
    }


def compute_image_placement(
    img_ref: dict | None,
    left: float,
    top: float,
    box_w: float,
    box_h: float,
    mode: str = "contain",
) -> dict:
    raw_path = str((img_ref or {}).get("path", "")).strip()
    img_p = Path(raw_path) if raw_path else None
    if img_p is None or not img_p.is_file():
        return {
            "action": "whitespace_frame",
            "mode": mode,
            "role": (img_ref or {}).get("role", ""),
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
            "role": (img_ref or {}).get("role", ""),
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
            trim = (1.0 - (box_ratio / nat_ratio)) / 2.0
            crop["left"] = round(trim, 6)
            crop["right"] = round(trim, 6)
        elif nat_ratio < box_ratio:
            trim = (1.0 - (nat_ratio / box_ratio)) / 2.0
            crop["top"] = round(trim, 6)
            crop["bottom"] = round(trim, 6)
        eff_w = iw * (1.0 - crop["left"] - crop["right"])
        eff_h = ih * (1.0 - crop["top"] - crop["bottom"])
        eff_ratio = eff_w / eff_h if eff_h > 0 else box_ratio
        drift_pct = round(abs(box_ratio - eff_ratio) / eff_ratio * 100.0, 4)
        return {
            "action": "place_image",
            "mode": "cover",
            "role": (img_ref or {}).get("role", ""),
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
        "role": (img_ref or {}).get("role", ""),
        "path": str(img_p),
        "left": round(dx, 4),
        "top": round(dy, 4),
        "width": round(draw_w, 4),
        "height": round(draw_h, 4),
        "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
        "aspectDriftPct": drift_pct,
    }


def estimate_text_height_pt(text: str, box_w_pt: float, font_pt: float, line_spacing: float = 1.4, space_after_pt: float = 0.0) -> float:
    if not text.strip() or box_w_pt <= 1.0:
        return 0.0
    usable_w = max(font_pt, box_w_pt - 10.0)
    paras = text.splitlines()
    total_h = 0.0
    for idx, para in enumerate(paras):
        if not para.strip():
            total_h += font_pt * line_spacing
            continue
        cjk_n = len(re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", para))
        other_n = max(0, len(para) - cjk_n)
        est_w = cjk_n * font_pt * 1.02 + other_n * font_pt * 0.56
        lines = max(1, math.ceil(est_w / usable_w))
        total_h += lines * font_pt * line_spacing
        if idx < len(paras) - 1:
            total_h += space_after_pt
    return total_h


def _extract_kpis_for_slide(sl: dict) -> list[dict]:
    explicit = sl.get("kpis")
    if isinstance(explicit, list) and explicit:
        return [
            {
                "value": str(item.get("value", "[UNKNOWN]"))[:14],
                "label": str(item.get("label", "核心指标"))[:18],
                "note": str(item.get("note", ""))[:24],
            }
            for item in explicit[:4]
        ]

    cards: list[dict] = []
    bullets = sl.get("bullets") or []
    for idx, b in enumerate(bullets[:3], 1):
        m = KPI_TOKEN_RE.search(b)
        val = m.group(0).strip() if (m and m.group(0).strip()) else "[UNKNOWN]"
        parts = re.split(r"[：:|]", b, maxsplit=1)
        label = parts[0].strip()[:14] if parts else f"指标 {idx:02d}"
        note = (parts[1].strip() if len(parts) > 1 else b)[:22]
        cards.append({"value": val[:14], "label": label, "note": note})
    while len(cards) < 3:
        n = len(cards) + 1
        cards.append({"value": "[UNKNOWN]", "label": f"指标 {n:02d}", "note": "待补实测数据"})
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


def _bullets_box(role: str, left: float, top: float, width: float, height: float, bullets: list[str], size_pt: float = 13.0, color_key: str = "textSecondary") -> dict:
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


def compute_pure_geometry_topology_hash(primitives: list[dict]) -> str:
    """Pure geometric topology hash: strictly EXCLUDES rendererBranch and role names!"""
    geom_tuples = sorted(
        (
            str(p["kind"]),
            round(float(p["left"]), 2),
            round(float(p["top"]), 2),
            round(float(p["width"]), 2),
            round(float(p["height"]), 2),
        )
        for p in primitives
        if p.get("role") not in ("header_kicker", "header_title", "page_num")
    )
    payload = json.dumps(geom_tuples, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def compute_slide_layout_spec(sl: dict, pal: dict, layout_style: dict, presets_cfg: dict | None = None) -> dict:
    """SSOT-driven DrawingML slide geometry builder with 8 overflow & safe-margin fixes."""
    cfg = presets_cfg or load_presets()
    canvas = cfg["canvas"]
    margin = canvas["safeMarginIn"]
    geom = cfg.get("layoutGeometry") or {}

    left_m = float(margin["left"])       # 0.75
    right_m = float(margin["right"])     # 0.75
    top_m = float(margin["top"])         # 0.65
    bottom_m = float(margin["bottom"])   # 0.55
    usable_w = round(float(canvas["widthIn"]) - left_m - right_m, 4)   # 11.833
    safe_bottom = round(float(canvas["heightIn"]) - bottom_m, 4)       # 6.95

    kicker_top = float(geom.get("headerKickerTopIn", top_m))
    kicker_h = float(geom.get("headerKickerHeightIn", 0.28))
    title_top = float(geom.get("headerTitleTopIn", 0.96))
    title_h = float(geom.get("headerTitleHeightIn", 0.64))
    content_top = float(geom.get("contentTopIn", 1.74))
    content_bottom = float(geom.get("contentBottomMaxIn", 6.64))
    page_num_top = float(geom.get("pageNumTopIn", 6.68))
    page_num_h = float(geom.get("pageNumHeightIn", 0.26))

    lt = str(sl.get("layoutType", ""))
    hairline_pt = float(layout_style.get("hairlinePt", 0.5))
    prims: list[dict] = []
    bullets = list(sl.get("bullets") or [])

    if lt in ("cover_asymmetric", "cover_centered"):
        align = "center" if lt == "cover_centered" else "left"
        title_w = 10.80 if lt == "cover_centered" else 6.80
        left_x = 1.26 if lt == "cover_centered" else left_m
        title_txt = str(sl.get("title", ""))
        title_pt = 40.0 if len(title_txt) <= 18 else (36.0 if len(title_txt) <= 28 else 32.0)
        prims.append(_textbox("cover_kicker", left_x, 1.18, title_w, 0.36, sl.get("kicker", ""), 12, "accent", align=align, is_title=True, line_spacing=1.15))
        prims.append(_textbox("cover_title", left_x, 1.72, title_w, 1.95, title_txt, title_pt, "textPrimary", bold=True, align=align, is_title=True, line_spacing=1.18))
        prims.append(_textbox("cover_subtitle", left_x, 3.88, title_w, 1.12, str(sl.get("subtitle", ""))[:80], 15, "textSecondary", align=align, line_spacing=1.38))
        if bullets:
            prims.append(_bullets_box("cover_meta", left_x, 5.18, title_w, 1.48, bullets[:2], size_pt=12.0))
        if lt == "cover_asymmetric":
            hero_ref = (sl.get("imageRefs") or [None])[0]
            prims.append(_image_slot("cover_hero", hero_ref, 7.93, 0.90, 4.65, 5.65, mode="cover"))
        branch = lt
    elif lt == "section_divider":
        part_num = re.search(r"(\d+)", sl.get("kicker", ""))
        num_txt = f"{int(part_num.group(1)):02d}" if part_num else f"{int(sl.get('slideNo', 1)):02d}"
        prims.append(_textbox("section_number", 0.95, 1.50, 2.80, 1.40, num_txt, 72, "accent", bold=True, is_title=True, line_spacing=1.0))
        prims.append(_textbox("section_kicker", 0.95, 3.10, 9.50, 0.38, sl.get("kicker", ""), 12, "textSecondary", is_title=True, line_spacing=1.15))
        prims.append(_textbox("section_title", 0.95, 3.60, 10.60, 1.15, sl["title"], 32, "textPrimary", bold=True, is_title=True, line_spacing=1.22))
        if sl.get("subtitle"):
            prims.append(_textbox("section_subtitle", 0.95, 4.92, 9.60, 0.96, sl["subtitle"], 14.5, "textSecondary", line_spacing=1.38))
        if sl.get("slideNo", 1) > 1:
            prims.append(_textbox("page_num", 11.73, page_num_top, 0.85, page_num_h, f"{sl['slideNo']:02d}", 10, "textSecondary", align="right", line_spacing=1.0))
        branch = "section_divider"
    else:
        # Standard safe-margin header & footer (zero accent underline under title)
        prims.append(_textbox("header_kicker", left_m, kicker_top, 9.50, kicker_h, sl.get("kicker", ""), 11, "accent", is_title=True, line_spacing=1.1))
        prims.append(_textbox("header_title", left_m, title_top, usable_w, title_h, sl["title"], 24, "textPrimary", bold=True, is_title=True, line_spacing=1.18))
        if sl.get("slideNo", 1) > 1:
            prims.append(_textbox("page_num", 11.73, page_num_top, 0.85, page_num_h, f"{sl['slideNo']:02d}", 10, "textSecondary", align="right", line_spacing=1.0))

        has_table_data = isinstance(sl.get("table"), dict) and bool(
            (sl["table"].get("headers") or []) or (sl["table"].get("rows") or [])
        )
        if has_table_data:
            # P0-R03: NEVER drop table rendering regardless of adjacent layoutType rewriting
            branch = "comparison_table"
            tbl_data = sl["table"]
            rows = tbl_data.get("rows") or []
            headers = tbl_data.get("headers") or []
            n_cols = max(1, len(headers))
            col_w_pt = (usable_w / n_cols) * 72.0
            min_row_h = float(geom.get("tableMinRowHeightIn", 0.46))
            max_tbl_h = float(geom.get("tableMaxHeightIn", 4.05))
            est_h = min_row_h
            for row in rows:
                max_cell_h = min_row_h
                for c in row[:n_cols]:
                    ch = (estimate_text_height_pt(str(c), col_w_pt, 10.5, 1.25) + 8.0) / 72.0
                    max_cell_h = max(max_cell_h, ch)
                est_h += max_cell_h
            tbl_h = round(min(max_tbl_h, max(min_row_h * 2, est_h)), 4)
            prims.append({
                "kind": "table",
                "role": "data_table",
                "left": left_m,
                "top": content_top,
                "width": usable_w,
                "height": tbl_h,
                "table": tbl_data,
            })
            if bullets:
                note_top = round(content_top + tbl_h + float(geom.get("tableNotesGapIn", 0.20)), 4)
                note_h = round(max(0.60, content_bottom - note_top), 4)
                if note_top + note_h <= safe_bottom:
                    prims.append(_bullets_box("table_notes", left_m, note_top, usable_w, note_h, bullets[:2], size_pt=11.5))
        elif lt == "six_angle_grid":
            branch = "six_angle_grid"
            imgs = sl.get("imageRefs") or []
            prims.append(_image_slot("angle_hero", imgs[0] if len(imgs) >= 1 else None, left_m, content_top, 5.10, 4.18, mode="contain"))
            coords = [(6.10, content_top), (8.29, content_top), (10.48, content_top), (6.10, content_top + 2.22), (8.29, content_top + 2.22)]
            for idx_c, (cx, cy) in enumerate(coords, 1):
                ref = imgs[idx_c] if idx_c < len(imgs) else None
                prims.append(_image_slot(f"angle_sub_{idx_c}", ref, cx, cy, 1.95, 1.96, mode="contain"))
            if bullets:
                prims.append(_bullets_box("angle_caption", left_m, 6.08, usable_w, 0.52, bullets[:1], size_pt=11.5))
        elif lt == "macro_gallery_pair":
            branch = "macro_gallery_pair"
            imgs = sl.get("imageRefs") or []
            prims.append(_image_slot("macro_left", imgs[0] if len(imgs) >= 1 else None, left_m, content_top, 5.70, 3.55, mode="contain"))
            prims.append(_image_slot("macro_right", imgs[1] if len(imgs) >= 2 else None, 6.85, content_top, 5.70, 3.55, mode="contain"))
            prims.append(_bullets_box("macro_notes", left_m, 5.48, usable_w, 1.12, bullets[:2], size_pt=12.5))
        elif lt == "vi_palette_board":
            branch = "vi_palette_board"
            swatch_keys = [("BG 底色", "bg"), ("SURFACE 辅面", "surface"), ("INK 主字", "textPrimary"), ("ACCENT 主强调", "accent"), ("ALT 次强调", "accentAlt")]
            for i, (label, k) in enumerate(swatch_keys):
                sx = left_m + i * 2.40
                prims.append(_rect(f"swatch_box_{i+1}", sx, 1.80, 2.15, 1.48, fill_key=k, line_key="hairline", line_pt=0.75))
                prims.append(_textbox(f"swatch_label_{i+1}", sx, 3.38, 2.15, 0.66, f"{label}\n{pal[k]}", 10.5, "textSecondary", line_spacing=1.22))
            prims.append(_bullets_box("vi_specs", left_m, 4.22, usable_w, 2.38, bullets[:4], size_pt=13.0))
        elif lt == "executive_summary":
            branch = "executive_summary"
            lead = bullets[0] if bullets else sl["title"]
            rest = bullets[1:4] if len(bullets) > 1 else [sl["title"]]
            prims.append(_rect("summary_panel", left_m, content_top, 4.55, 4.80, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("summary_tag", 1.05, 2.02, 3.95, 0.34, "CORE CONCLUSION", 11, "accent", is_title=True, line_spacing=1.1))
            prims.append(_textbox("summary_lead", 1.05, 2.48, 3.95, 3.15, lead, 16.0, "textPrimary", bold=False, line_spacing=1.40))
            prims.append(_textbox("summary_source", 1.05, 5.84, 3.95, 0.56, f"依据：{sl.get('notesSource', 'COLLECTION_BRIEF.md')}", 10.0, "textSecondary", line_spacing=1.18))
            for idx_r, item in enumerate(rest[:3]):
                ry = content_top + idx_r * 1.62
                prims.append(_rect(f"insight_accent_bar_{idx_r+1}", 5.65, ry + 0.08, 0.045, 1.26, fill_key="accent", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"insight_num_{idx_r+1}", 5.85, ry + 0.04, 0.70, 0.44, f"{idx_r+1:02d}", 18, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_textbox(f"insight_body_{idx_r+1}", 6.65, ry + 0.06, 5.90, 1.32, item, 13.0, "textSecondary", line_spacing=1.38))
        elif lt == "kpi_metrics":
            branch = "kpi_metrics"
            kpis = _extract_kpis_for_slide(sl)
            n_k = len(kpis)
            gap = 0.28
            card_w = (usable_w - gap * (n_k - 1)) / n_k
            for idx_k, kpi in enumerate(kpis):
                kx = left_m + idx_k * (card_w + gap)
                v_len = len(kpi["value"])
                v_pt = 28.0 if (n_k >= 4 or v_len > 9) else (34.0 if v_len > 6 else 40.0)
                prims.append(_rect(f"kpi_card_{idx_k+1}", kx, 1.78, card_w, 2.92, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"kpi_label_{idx_k+1}", kx + 0.24, 1.98, card_w - 0.48, 0.38, kpi["label"], 11.5, "textSecondary", line_spacing=1.15))
                prims.append(_textbox(f"kpi_value_{idx_k+1}", kx + 0.24, 2.48, card_w - 0.48, 1.15, kpi["value"], v_pt, "accent", bold=True, is_title=True, line_spacing=1.08))
                prims.append(_textbox(f"kpi_note_{idx_k+1}", kx + 0.24, 3.78, card_w - 0.48, 0.74, kpi["note"], 10.5, "textSecondary", line_spacing=1.25))
            prims.append(_rect("kpi_divider", left_m, 4.86, usable_w, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
            prims.append(_bullets_box("kpi_takeaway", left_m, 5.02, usable_w, 1.56, bullets[:2], size_pt=12.5))
        elif lt == "two_column_cards":
            branch = "two_column_cards"
            mid = max(1, (len(bullets) + 1) // 2)
            col_groups = [bullets[:mid] or [sl["title"]], bullets[mid:] or bullets[:1]]
            custom_titles = sl.get("columnTitles")
            col_titles = [
                str(custom_titles[0])[:16] if (isinstance(custom_titles, list) and len(custom_titles) >= 1) else "结构维度 01",
                str(custom_titles[1])[:16] if (isinstance(custom_titles, list) and len(custom_titles) >= 2) else "结构维度 02",
            ]
            for idx_col, items in enumerate(col_groups):
                cx = left_m + idx_col * 6.11
                prims.append(_rect(f"col_card_{idx_col+1}", cx, content_top, 5.72, 4.80, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"col_tag_{idx_col+1}", cx + 0.30, 1.98, 1.40, 0.32, f"0{idx_col+1}", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_textbox(f"col_title_{idx_col+1}", cx + 0.30, 2.38, 5.12, 0.58, col_titles[idx_col], 16.0, "textPrimary", bold=True, is_title=True, line_spacing=1.22))
                prims.append(_bullets_box(f"col_body_{idx_col+1}", cx + 0.30, 3.12, 5.12, 3.26, items[:3], size_pt=13.0))
        elif lt == "three_column_pillars":
            branch = "three_column_pillars"
            padded = list(bullets[:3])
            while len(padded) < 3:
                padded.append("详见阶段冻结底稿")
            gap = 0.305
            col_w = 3.74
            for idx_p, item in enumerate(padded[:3]):
                px = left_m + idx_p * (col_w + gap)
                parts = re.split(r"[：:]", item, maxsplit=1)
                p_title = parts[0].strip()[:14] if len(parts) > 1 else f"支柱 {idx_p+1:02d}"
                p_body = parts[1].strip() if len(parts) > 1 else item
                prims.append(_rect(f"pillar_card_{idx_p+1}", px, content_top, col_w, 4.80, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"pillar_num_{idx_p+1}", px + 0.26, 1.98, 1.20, 0.62, f"{idx_p+1:02d}", 28, "accent", bold=True, is_title=True, line_spacing=1.05))
                prims.append(_textbox(f"pillar_title_{idx_p+1}", px + 0.26, 2.74, col_w - 0.52, 0.64, p_title, 15.5, "textPrimary", bold=True, is_title=True, line_spacing=1.22))
                prims.append(_rect(f"pillar_rule_{idx_p+1}", px + 0.26, 3.54, col_w - 0.52, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"pillar_body_{idx_p+1}", px + 0.26, 3.72, col_w - 0.52, 2.66, p_body, 12.5, "textSecondary", line_spacing=1.38))
        elif lt == "compliance_checklist":
            branch = "compliance_checklist"
            status_tag = str(sl.get("checkStatus") or "OPEN")[:8]
            prims.append(_rect("gate_sidebar", left_m, content_top, 3.20, 4.80, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("gate_sidebar_kicker", 1.02, 2.04, 2.66, 0.36, "HARD GATE", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
            prims.append(_textbox("gate_sidebar_title", 1.02, 2.54, 2.66, 1.12, "红线核验与合规闭环", 17.5, "textPrimary", bold=True, is_title=True, line_spacing=1.25))
            prims.append(_textbox("gate_sidebar_src", 1.02, 3.92, 2.66, 2.20, f"核验依据：\n{sl.get('notesSource', 'COLLECTION_BRIEF.md')}\n\n一票否决项实测通过后方可进入下一阶段。", 11.5, "textSecondary", line_spacing=1.38))
            items = bullets[:4] or ["详见真相源核验记录"]
            n_it = max(1, len(items))
            row_gap = 0.16
            row_h = min(1.10, (4.80 - row_gap * (n_it - 1)) / n_it)
            for idx_c, item in enumerate(items):
                ry = content_top + idx_c * (row_h + row_gap)
                prims.append(_rect(f"check_row_bg_{idx_c+1}", 4.25, ry, 8.33, row_h, fill_key="bg", line_key="hairline", line_pt=hairline_pt))
                prims.append(_rect(f"check_box_{idx_c+1}", 4.48, ry + (row_h - 0.24) / 2.0, 0.24, 0.24, fill_key="surface", line_key="accent", line_pt=1.0))
                prims.append(_textbox(f"check_text_{idx_c+1}", 4.92, ry + 0.12, 6.20, max(0.68, row_h - 0.22), item, 12.5, "textPrimary", line_spacing=1.30))
                prims.append(_textbox(f"check_status_{idx_c+1}", 11.25, ry + (row_h - 0.34) / 2.0, 1.15, 0.34, status_tag, 10.5, "accent", bold=True, align="right", is_title=True, line_spacing=1.1))
        elif lt == "closing_signoff":
            branch = "closing_signoff"
            prims.append(_rect("approval_panel", left_m, content_top, usable_w, 2.74, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
            prims.append(_textbox("approval_label", 1.10, 1.96, 4.00, 0.34, "待拍板冻结事项", 12, "accent", bold=True, is_title=True, line_spacing=1.1))
            prims.append(_bullets_box("approval_items", 1.10, 2.40, 11.10, 1.96, bullets[:3], size_pt=13.0, color_key="textPrimary"))
            sign_roles = ["产品 / 研发负责人", "工艺 / 起版确认", "最终决策拍板"]
            gap = 0.305
            slot_w = 3.74
            for idx_s, role_title in enumerate(sign_roles):
                sx = left_m + idx_s * (slot_w + gap)
                prims.append(_rect(f"signoff_slot_{idx_s+1}", sx, 4.74, slot_w, 1.78, fill_key="bg", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"signoff_role_{idx_s+1}", sx + 0.24, 4.92, slot_w - 0.48, 0.34, role_title, 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_rect(f"signoff_line_{idx_s+1}", sx + 0.24, 5.92, slot_w - 0.48, 0.015, fill_key="hairline", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"signoff_date_{idx_s+1}", sx + 0.24, 6.04, slot_w - 0.48, 0.34, "签字与日期：年  月  日", 10.0, "textSecondary", line_spacing=1.1))
        elif lt == "timeline_roadmap":
            branch = "timeline_roadmap"
            steps = bullets[:4] or ["阶段节点推进"]
            n_st = max(3, len(steps))
            while len(steps) < n_st:
                steps.append("按里程碑门禁复核交付")
            gap = 0.26
            node_w = (usable_w - gap * (n_st - 1)) / n_st
            prims.append(_rect("timeline_axis", left_m, 2.52, usable_w, 0.02, fill_key="hairline", line_key=None, line_pt=0.0))
            for idx_t, st_txt in enumerate(steps[:4]):
                nx = left_m + idx_t * (node_w + gap)
                prims.append(_rect(f"milestone_dot_{idx_t+1}", nx + 0.08, 2.42, 0.20, 0.20, fill_key="accent", line_key=None, line_pt=0.0))
                prims.append(_textbox(f"milestone_step_{idx_t+1}", nx, 1.92, node_w, 0.36, f"PHASE {idx_t+1:02d}", 11.5, "accent", bold=True, is_title=True, line_spacing=1.1))
                prims.append(_rect(f"milestone_card_{idx_t+1}", nx, 2.88, node_w, 3.66, fill_key="surface", line_key="hairline", line_pt=hairline_pt))
                prims.append(_textbox(f"milestone_body_{idx_t+1}", nx + 0.20, 3.12, node_w - 0.40, 3.20, st_txt, 12.5, "textSecondary", line_spacing=1.38))
        else:
            branch = "fallback_generic_list"
            prims.append(_rect("generic_panel", left_m, content_top, usable_w, 4.80, fill_key="surface", line_key="hairline", line_pt=0.75))
            prims.append(_bullets_box("generic_bullets", 1.15, 2.08, 11.00, 4.20, bullets[:4], size_pt=13.5))

    topo_hash = compute_pure_geometry_topology_hash(prims)
    return {
        "slideNo": sl.get("slideNo", 1),
        "layoutType": lt,
        "rendererBranch": branch,
        "primitiveCount": len(prims),
        "geometryTopologyHash": topo_hash,
        "layoutFingerprint": topo_hash,
        "primitives": prims,
    }


def validate_layout_primitives(slide_spec: dict, presets_cfg: dict | None = None) -> list[str]:
    """Pure-stdlib geometry guard: checks safe margins, text overflow, table limits, overlap & anti-slop."""
    cfg = presets_cfg or load_presets()
    canvas = cfg["canvas"]
    margin = canvas["safeMarginIn"]
    geom = cfg.get("layoutGeometry") or {}
    dlim = cfg.get("densityLimits") or {}

    cw = float(canvas["widthIn"])
    ch = float(canvas["heightIn"])
    min_x = float(margin["left"]) - 0.02
    min_y = float(margin["top"]) - 0.02
    max_x = cw - float(margin["right"]) + 0.02
    max_y = ch - float(margin["bottom"]) + 0.02
    tol = float(geom.get("overlapToleranceIn", 0.055))
    slack = float(geom.get("textOverflowSlackRatio", 1.12))
    max_cols = int(dlim.get("maxTableCols", 8))
    max_rows = int(dlim.get("maxTableRows", 7))

    violations: list[str] = []
    sno = slide_spec["slideNo"]
    tboxes: list[tuple[str, tuple[float, float, float, float]]] = []

    for p in slide_spec["primitives"]:
        x, y, w, h = float(p["left"]), float(p["top"]), float(p["width"]), float(p["height"])
        role = p.get("role", p["kind"])
        if x < -1e-3 or y < -1e-3 or x + w > cw + 0.01 or y + h > ch + 0.01:
            violations.append(f"[OUT_OF_BOUNDS] S{sno} {role} 越出 16:9 画布: ({x},{y},{w},{h})")
        elif x < min_x or y < min_y or x + w > max_x or y + h > max_y:
            violations.append(f"[SAFE_MARGIN_VIOLATION] S{sno} {role} 越出安全边距: ({x},{y},{round(x+w,3)},{round(y+h,3)})")

        if p["kind"] == "rect" and h <= 0.08 and w >= 0.3 and 1.45 <= y <= 1.72 and p.get("fillKey") == "accent":
            violations.append(f"[ANTI_SLOP_TITLE_UNDERLINE] S{sno} {role} 疑似标题下彩色装饰横线")

        if p["kind"] == "textbox":
            tboxes.append((role, (x, y, x + w, y + h)))
            est_h = estimate_text_height_pt(str(p.get("text", "")), w * 72.0, float(p.get("sizePt", 13.0)), float(p.get("lineSpacing", 1.38)))
            if h > 0 and est_h > (h * 72.0) * slack:
                violations.append(f"[TEXT_OVERFLOW_RISK] S{sno} {role} 估算文本高 {round(est_h,1)}pt > 框高 {round(h*72.0,1)}pt")
        elif p["kind"] == "bullets":
            tboxes.append((role, (x, y, x + w, y + h)))
            joined = "\n".join(f"—  {b}" for b in (p.get("bullets") or []))
            est_h = estimate_text_height_pt(joined, w * 72.0, float(p.get("sizePt", 13.0)), 1.40, space_after_pt=6.0)
            if h > 0 and est_h > (h * 72.0) * slack:
                violations.append(f"[TEXT_OVERFLOW_RISK] S{sno} {role} 列表估算高 {round(est_h,1)}pt > 框高 {round(h*72.0,1)}pt")
        elif p["kind"] == "table":
            tboxes.append((role, (x, y, x + w, y + h)))
            tbl = p.get("table") or {}
            cols = len(tbl.get("headers") or [])
            rows = len(tbl.get("rows") or [])
            if cols > max_cols or rows > max_rows:
                violations.append(f"[TABLE_DENSITY_EXCEEDED] S{sno} {role} 表格 {cols}列×{rows}行 超上限 ({max_cols}×{max_rows})")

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


def collect_plan_image_gaps(plan: dict, presets_cfg: dict) -> list[str]:
    """Return list of missing required image slots (whitespace_frame) across all slides."""
    pal = plan["style"]["palette"]
    layout_style = plan["style"].get("layoutStyle", {})
    missing: list[str] = []
    for sl in plan.get("slides", []):
        spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
        for p in spec["primitives"]:
            if p["kind"] == "image_slot" and p["placement"]["action"] == "whitespace_frame":
                missing.append(f"S{sl['slideNo']}:{p['role']}")
    return missing


def verify_table_sku_integrity(plan: dict, slide_specs: list[dict]) -> list[str]:
    """P0-R03 hard guard: verify every slide carrying table data renders a table primitive with exact row/SKU parity
    (set, count, and order) against both source slide tables and top-level sourceSkuOrder.
    """
    violations: list[str] = []
    slides = list(plan.get("slides") or [])
    if len(slides) != len(slide_specs):
        violations.append(
            f"[TABLE_SKU_INTEGRITY_MISMATCH] 源幻灯片数 ({len(slides)}) 与布局渲染指令数 ({len(slide_specs)}) 不一致"
        )
        return violations

    src_table_skus: list[str] = []
    rendered_table_skus: list[str] = []

    for sl, spec in zip(slides, slide_specs):
        sno = sl.get("slideNo", spec.get("slideNo", 0))
        src_tbl = sl.get("table")
        has_src_tbl = isinstance(src_tbl, dict) and bool((src_tbl.get("headers") or []) or (src_tbl.get("rows") or []))
        tbl_prims = [p for p in (spec.get("primitives") or []) if p.get("kind") == "table"]

        if has_src_tbl:
            src_rows = list(src_tbl.get("rows") or [])
            for row in src_rows:
                if row:
                    m_s = SKU_CODE_RE.search(str(row[0]))
                    if m_s:
                        src_table_skus.append(m_s.group(1))
            if len(tbl_prims) != 1:
                violations.append(
                    f"[TABLE_SKU_INTEGRITY_MISMATCH] S{sno} 携带表格数据但实际绘制表格原语数为 {len(tbl_prims)}（发生续表丢表）"
                )
                continue
            ren_rows = list(((tbl_prims[0].get("table") or {}).get("rows")) or [])
            if len(ren_rows) != len(src_rows):
                violations.append(
                    f"[TABLE_SKU_INTEGRITY_MISMATCH] S{sno} 源表格行数 ({len(src_rows)}) 与绘制表格行数 ({len(ren_rows)}) 不一致"
                )
            for row in ren_rows:
                if row:
                    m_r = SKU_CODE_RE.search(str(row[0]))
                    if m_r:
                        rendered_table_skus.append(m_r.group(1))
        elif tbl_prims:
            for tp in tbl_prims:
                for row in list(((tp.get("table") or {}).get("rows")) or []):
                    if row:
                        m_r = SKU_CODE_RE.search(str(row[0]))
                        if m_r:
                            rendered_table_skus.append(m_r.group(1))

    if src_table_skus != rendered_table_skus:
        violations.append(
            f"[TABLE_SKU_INTEGRITY_MISMATCH] 源表格 SKU 序列 ({len(src_table_skus)} 条) 与实际绘制表格 SKU 序列 ({len(rendered_table_skus)} 条) 集合/数量/顺序失配"
        )

    expected_sku_order = plan.get("sourceSkuOrder")
    if isinstance(expected_sku_order, list) and expected_sku_order:
        exp_list = [str(x) for x in expected_sku_order]
        if rendered_table_skus != exp_list:
            missing_skus = [s for s in exp_list if s not in rendered_table_skus]
            extra_skus = [s for s in rendered_table_skus if s not in exp_list]
            violations.append(
                f"[TABLE_SKU_INTEGRITY_MISMATCH] 实际绘制表格 SKU ({len(rendered_table_skus)} 条) 与 sourceSkuOrder ({len(exp_list)} 条) 失配"
                f"（缺失={missing_skus[:6]}，多余={extra_skus[:6]}，顺序一致={rendered_table_skus == exp_list}）"
            )
    return violations


def build_native_pptx(plan: dict, out_path: Path, presets_cfg: dict) -> dict:
    from pptx import Presentation  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import PP_ALIGN  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    canvas = presets_cfg["canvas"]
    pal = plan["style"]["palette"]
    typo = plan["style"]["typography"]
    layout_style = plan["style"].get("layoutStyle", {})
    zh_title = (typo.get("zhTitle") or ["PingFang SC"])[0]
    zh_body = (typo.get("zhBody") or ["PingFang SC"])[0]
    en_title = (typo.get("enTitle") or ["Georgia"])[0]
    en_body = (typo.get("enBody") or ["Calibri"])[0]

    prs = Presentation()
    prs.slide_width = Inches(float(canvas["widthIn"]))
    prs.slide_height = Inches(float(canvas["heightIn"]))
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
            p.space_after = Pt(6)
            run = p.add_run()
            run.text = f"—  {item}"
            run.font.size = Pt(float(spec.get("sizePt", 13.0)))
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

    whitespace_frames = 0

    def render_image_slot(slide, spec: dict):
        nonlocal whitespace_frames
        pl = spec["placement"]
        if pl["action"] == "whitespace_frame":
            whitespace_frames += 1
            rect = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(pl["left"]), Inches(pl["top"]), Inches(pl["width"]), Inches(pl["height"])
            )
            rect.fill.solid()
            rect.fill.fore_color.rgb = rgb("surface")
            rect.line.color.rgb = rgb("hairline")
            rect.line.width = Pt(float(layout_style.get("hairlinePt", 0.5)))
            render_textbox(slide, {
                "left": pl["left"] + 0.12,
                "top": pl["top"] + pl["height"] / 2.0 - 0.22,
                "width": max(0.5, pl["width"] - 0.24),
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
            r.font.size = Pt(11.0)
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
                r.font.size = Pt(10.5)
                r.font.color.rgb = rgb("textSecondary")
                set_run_dual_font(r, zh_body, en_body)

    total = len(plan["slides"])
    for sl in plan["slides"]:
        slide = prs.slides.add_slide(blank_layout)
        bg_fill = slide.background.fill
        bg_fill.solid()
        bg_fill.fore_color.rgb = rgb("bg")

        spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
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
        "whitespaceFrameCount": whitespace_frames,
        "bytes": out_path.stat().st_size,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_pptx_build.py",
        description=(
            "SHIP jewelry-rd L0 原生可编辑 .pptx 构建器（python-pptx 主引擎，顶层纯标准库）。"
            "强制校验 style-preview.lock.json SHA-256 与上游输入新鲜度（支持 --skip-preview-lock 显式跳过但置 deliveryReady=false）；"
            "final 模式缺图硬阻断；内置纯几何拓扑哈希 geometryTopologyHash 与 8 类溢出防线；缺失 python-pptx 优雅返回 exit 3。"
        ),
    )
    parser.add_argument("--plan", type=Path, default=None, help="deck-plan.json 路径")
    parser.add_argument("--out", type=Path, default=None, help="目标输出 .pptx 路径")
    parser.add_argument("--preview-lock", type=Path, default=None, help="style-preview.lock.json 路径（默认同目录 style-preview.lock.json）")
    parser.add_argument("--skip-preview-lock", action="store_true", help="显式跳过样张锁版核验（输出告警并强制置 deliveryReady=false）")
    parser.add_argument("--strict-images", action="store_true", help="强制阻断缺失必选图片槽位（final 模式默认开启）")
    parser.add_argument("--check-env", action="store_true", help="只读真实导入探测 python-pptx/lxml/Pillow/uv 环境")
    parser.add_argument("--dry-run-placements", action="store_true", help="纯标准库预演全部图文落位")
    parser.add_argument("--dry-run-layouts", action="store_true", help="纯标准库预演全部页面差异化 DrawingML 版式、纯几何拓扑哈希与防溢出自检")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    presets_cfg = load_presets()
    plan_arg = str(args.plan) if args.plan else "deck-plan.json"
    out_arg = str(args.out) if args.out else "collection-deck.pptx"
    env_info = detect_runtime_env(plan_arg, out_arg)

    if args.check_env:
        if args.json:
            print(json.dumps(env_info, ensure_ascii=False, indent=2))
        else:
            print(f"[{env_info['status']}] python={env_info['pythonVersion']} | python-pptx={env_info['pythonPptxAvailable']} | lxml={env_info['lxmlAvailable']} | uv={env_info['uvAvailable']}")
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
        pal = plan["style"]["palette"]
        layout_style = plan["style"].get("layoutStyle", {})
        placements = []
        for sl in plan.get("slides", []):
            spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
            for p in spec["primitives"]:
                if p["kind"] == "image_slot":
                    placements.append({"slideNo": sl["slideNo"], "role": p["role"], **p["placement"]})
        missing_imgs = [p for p in placements if p["action"] == "whitespace_frame"]
        strict_img = bool(args.strict_images or plan.get("mode") == "final")
        errors = [f"[FINAL_IMAGE_MISSING_BLOCKED] final 模式禁止缺图静默留白框：{p['slideNo']}:{p['role']}" for p in missing_imgs] if strict_img else []
        passed = len(errors) == 0
        rep = {
            "passed": passed,
            "degraded": bool(missing_imgs) and not strict_img,
            "deliveryReady": bool(passed and not missing_imgs and plan.get("mode") == "final"),
            "verifiedChecks": ["image_placement_aspect_guard"],
            "skippedChecks": ["native_pptx_render"],
            "placementCount": len(placements),
            "whitespaceFrameCount": len(missing_imgs),
            "placements": placements,
            "errors": errors,
        }
        print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else f"[{'OK' if passed else 'BLOCKED'}] 预演图文落位 {len(placements)} 处（留白 {len(missing_imgs)}）")
        return 0 if passed else 1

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
            spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
            if spec["rendererBranch"] == "fallback_generic_list":
                fallback_cnt += 1
            vios = validate_layout_primitives(spec, presets_cfg=presets_cfg)
            all_violations.extend(vios)
            slide_specs.append({
                "slideNo": spec["slideNo"],
                "layoutType": spec["layoutType"],
                "rendererBranch": spec["rendererBranch"],
                "primitiveCount": spec["primitiveCount"],
                "geometryTopologyHash": spec["geometryTopologyHash"],
                "layoutFingerprint": spec["layoutFingerprint"],
                "violations": vios,
                "primitives": spec["primitives"],
            })
        sku_vios = verify_table_sku_integrity(plan, slide_specs)
        all_violations.extend(sku_vios)
        unique_branches = sorted({s["rendererBranch"] for s in slide_specs})
        passed = (len(all_violations) == 0) and (fallback_cnt == 0)
        rep = {
            "passed": passed,
            "degraded": False,
            "deliveryReady": False,
            "verifiedChecks": [
                "layout_geometry_bounds",
                "safe_margin_guard",
                "text_overflow_estimate",
                "textbox_overlap_guard",
                "pure_geometry_topology_hash",
                "table_sku_integrity",
            ],
            "skippedChecks": ["native_pptx_render"],
            "slideCount": len(slide_specs),
            "uniqueLayoutBranches": unique_branches,
            "fallbackGenericCount": fallback_cnt,
            "geometryViolationCount": len(all_violations),
            "geometryViolations": all_violations,
            "tableSkuIntegrityViolations": sku_vios,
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
    verified_checks: list[str] = []
    skipped_checks: list[str] = []
    warnings: list[str] = []
    errors: list[str] = []

    # Gate 1: style-preview.lock.json SHA-256 verification (Decision 2A)
    lock_verified = False
    if args.skip_preview_lock:
        skipped_checks.append("preview_lock_sha256")
        warnings.append("[PREVIEW_LOCK_SKIPPED_WARN] 已启用 --skip-preview-lock 显式跳过样张锁版校验，本次构建不可作为正式交付（deliveryReady=false）")
    else:
        lock_res = verify_preview_lock(plan, plan_path, lock_path_arg=args.preview_lock)
        warnings.extend(lock_res.get("warnings") or [])
        if not lock_res["passed"]:
            errors.extend(lock_res["errors"])
        else:
            lock_verified = True
            verified_checks.append("preview_lock_sha256")

    # Gate 2: final-mode strict missing-image blocker (zero silent whitespace frame in final mode)
    strict_img = bool(args.strict_images or plan.get("mode") == "final")
    img_gaps = collect_plan_image_gaps(plan, presets_cfg)
    if strict_img and img_gaps:
        errors.append(
            f"[FINAL_IMAGE_MISSING_BLOCKED] final 模式禁止缺图静默画留白框放行，缺失槽位：{', '.join(img_gaps[:8])}"
        )
    else:
        verified_checks.append("image_availability_gate")

    # Gate 3 (P0-R03): Hard table/SKU continuation integrity check before rendering
    pal = plan["style"]["palette"]
    layout_style = plan["style"].get("layoutStyle", {})
    pre_specs = [compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg) for sl in plan.get("slides", [])]
    sku_integrity_errs = verify_table_sku_integrity(plan, pre_specs)
    if sku_integrity_errs:
        errors.extend(sku_integrity_errs)
    else:
        verified_checks.append("table_sku_integrity")

    if errors:
        fail_rep = {
            "passed": False,
            "degraded": bool(args.skip_preview_lock),
            "deliveryReady": False,
            "verifiedChecks": verified_checks,
            "skippedChecks": skipped_checks + ["native_pptx_render"],
            "previewLockVerified": lock_verified,
            "errors": errors,
            "warnings": warnings,
        }
        if args.json:
            print(json.dumps(fail_rep, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED] 构建前置门禁拦截（errors={len(errors)}）", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
        return 1

    if not env_info["pythonPptxAvailable"]:
        fallback_artifacts = [v for v in (plan.get("artifacts") or {}).values() if v]
        diag = {
            "passed": False,
            "degraded": True,
            "deliveryReady": False,
            "verifiedChecks": verified_checks,
            "skippedChecks": skipped_checks + ["native_pptx_render"],
            "previewLockVerified": lock_verified,
            **{k: v for k, v in env_info.items() if k not in ("passed", "degraded", "deliveryReady", "verifiedChecks", "skippedChecks")},
            "fallbackArtifacts": fallback_artifacts,
            "warnings": warnings,
            "message": "当前 Python 环境未安装 python-pptx，已优雅降级并保留 deck-plan.json 与 style-preview.html；请使用 recommendedCommand 一键出片。",
        }
        if args.json:
            print(json.dumps(diag, ensure_ascii=False, indent=2))
        else:
            print(f"[DEGRADED:RUNTIME_MISSING] {diag['message']}", file=sys.stderr)
            print(f"  [CMD] {diag['recommendedCommand']}", file=sys.stderr)
        return 3

    out_path = args.out.expanduser().resolve()
    res = build_native_pptx(plan, out_path, presets_cfg)
    verified_checks.append("native_pptx_render")
    degraded = bool(args.skip_preview_lock or res.get("whitespaceFrameCount", 0) > 0 or plan.get("mode") == "draft")
    delivery_ready = bool(res["passed"] and not degraded and lock_verified and plan.get("mode") == "final")
    out_rep = {
        **res,
        "degraded": degraded,
        "deliveryReady": delivery_ready,
        "previewLockVerified": lock_verified,
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
        "warnings": warnings,
        "errors": [],
    }
    if args.json:
        print(json.dumps(out_rep, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 原生可编辑 PPTX 生成完成：{res['outputPath']} ({res['slideCount']} slides, {res['bytes']} bytes, deliveryReady={delivery_ready})")
        for w in warnings:
            print(f"  [WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
