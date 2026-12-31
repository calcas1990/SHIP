#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 unified media, deliverable & zero-API manual image job auditor
(100% Python 3 stdlib, zero Pillow/OpenCV/NumPy, zero external API calls).
Supports 7 independent or combined audit modes returning a unified JSON contract:
  1. Directory hygiene scan (`--project-root` / `--check-hygiene`): blocks *.blend1/*.blend2/*.blend@/*.tmp
     (warns only on readonly `00-reference-readonly/raw_archive/` legacy backups).
  2. DELIVERABLES/ 4-exit completeness (`--project-root` / `--check-deliverables`), plus strict
     formal verification (`--formal-deliverables` [+ `--brief`]) validating OOXML .pptx, full-SKU
     FACTORY_TECH_PACK.json, valid ASCII/binary .stl, 6 unique-role renders, brand/PR copy & switches.
  3. Stage 03A/03B artifact existence (`--project-root` / `--check-design-3ab`).
  4. 15s product video spec check (`--video` via local ffprobe; respects project videoRequired switch).
  5. Streaming RGBA Hard Mask fidelity (`--source-image` + `--mask` + `--generated-image`) using a
     pure-stdlib CRC-32 + `zlib.decompressobj()` row-by-row PNG decoder (all 5 RFC 2083 filters),
     RGBA Alpha anti-vanish check, 4x4/8x8 local tile max-error check, and driftedPixelRatio gate.
  6. Physical visual proportion drift <=25% verification (`--tech-pack` + `--measured-ratio` /
     `--ratio-spec`) with strict positive-finite math guards & skuCode/imageSha256/pixel reconciliation.
  7. Zero-API manual image-gen job pack scanner (`--scan-jobs <project_root>`) implementing the
     6-state machine (WAITING_RETURN / RETURNED / AUDIT_FAILED / REVIEW_REQUIRED / APPROVED /
     SUPERSEDED) with dual exit-code mode (default vs `--require-all-approved`).
  8. Rolling boss-review staging board (`--build-review-board <spec.json>` / `--clear-review-staging`)
     managing `00-待老板确认/` copies + pure-offline `00-先看这里.html` with zero mutation of originals.
"""
import argparse
from datetime import date
import hashlib
import html
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
from urllib.parse import quote as url_quote
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"

OOXML_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}

FORBIDDEN_SUFFIXES = (".blend1", ".blend2", ".blend@", ".tmp")
VALID_MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".tif", ".tiff", ".svg"}
VALID_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
REVIEW_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
VALID_COPY_EXTS = {".md", ".txt", ".docx", ".pdf", ".html"}

BOSS_REVIEW_STAGING_DIR = "00-待老板确认"
BOSS_REVIEW_HTML_NAME = "00-先看这里.html"

BOSS_JARGON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("状态锁码", re.compile(r"\bLOCKED-S\d+\b", re.IGNORECASE)),
    ("哈希摘要", re.compile(r"\bSHA-?256\b", re.IGNORECASE)),
    ("脚本参数", re.compile(r"(?:^|\s)--[a-z][a-z0-9-]{2,}\b")),
    ("交接卡字节计数", re.compile(r"HANDOFF(?:\.md)?[^\n。；;]{0,16}(?:字节|行|\d+\s*B\b)", re.IGNORECASE)),
    ("内部门禁术语", re.compile(r"(?:L0\s*门禁|0\s*错\s*0\s*警|exit[_\s]?code\s*=?\s*\d+)", re.IGNORECASE)),
    ("内部错误码", re.compile(r"\b(?:HYGIENE|DELIVERABLE|HARD_MASK|REVIEW_STAGING|PREVIEW_LOCK|GEM_)[A-Z0-9_]+\b")),
)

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

MAX_PNG_DIM = 16384
MAX_PNG_PIXELS = 64_000_000
MAX_PNG_CHUNK_BYTES = 64 * 1024 * 1024

CANONICAL_RENDER_ROLES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hero", re.compile(r"(?:^|[/\\_-])(?:01[_-]|hero|3q)", re.IGNORECASE)),
    ("front", re.compile(r"(?:^|[/\\_-])(?:02[_-]|front)", re.IGNORECASE)),
    ("side", re.compile(r"(?:^|[/\\_-])(?:03[_-]|side|profile)", re.IGNORECASE)),
    ("top", re.compile(r"(?:^|[/\\_-])(?:04[_-]|top)", re.IGNORECASE)),
    ("bottom", re.compile(r"(?:^|[/\\_-])(?:05[_-]|bottom|gallery)", re.IGNORECASE)),
    ("macro", re.compile(r"(?:^|[/\\_-])(?:06[_-]|macro|setting)", re.IGNORECASE)),
)

JOB_SCAN_SUBDIRS = (
    "05-vi-packaging/display",
    "06-marketing/wearing_shots",
    "06-marketing/scene_shots",
    "06-marketing/videos",
)
VALID_JOB_TYPES = ("fixed_scene_hard_mask", "wearing_shot", "display_unboxing", "micro_motion_video")
VALID_JOB_STATES = ("WAITING_RETURN", "RETURNED", "AUDIT_FAILED", "REVIEW_REQUIRED", "APPROVED", "SUPERSEDED")


def parse_project_switches(brief_path: Path | None) -> dict[str, bool]:
    """Extract optional videoRequired / turntableRequired / wearingRequired switches from BRIEF."""
    switches = {"videoRequired": False, "turntableRequired": False, "wearingRequired": False}
    if brief_path is None or not brief_path.is_file():
        return switches
    text = brief_path.read_text(encoding="utf-8", errors="replace")
    for key in ("videoRequired", "turntableRequired", "wearingRequired"):
        m = re.search(rf"\b{key}\s*[:：=]\s*`?(true|false|yes|no|1|0)`?", text, re.IGNORECASE)
        if m:
            switches[key] = m.group(1).lower() in ("true", "yes", "1")
    return switches


def extract_skus_from_brief(brief_path: Path | None, project_root: Path) -> list[str]:
    skus: list[str] = []
    if brief_path is not None and brief_path.is_file():
        text = brief_path.read_text(encoding="utf-8", errors="replace")
        in_sec4 = False
        for line in text.splitlines():
            s = line.strip()
            if re.match(r"^##\s+4\.", s):
                in_sec4 = True
                continue
            if in_sec4 and re.match(r"^##\s+\d+\.", s):
                break
            if in_sec4:
                for m in re.finditer(r"\b(SKU-[A-Za-z0-9_-]+)\b", s):
                    code = m.group(1)
                    if code not in skus:
                        skus.append(code)
    if not skus:
        for parent_rel in ("03-design", "04-3d-cad"):
            pdir = project_root / parent_rel
            if pdir.is_dir():
                for child in sorted(pdir.iterdir()):
                    if child.is_dir() and not child.name.startswith(".") and child.name not in skus:
                        skus.append(child.name)
    return skus


def _is_valid_ooxml_pptx(path: Path) -> bool:
    """Validate real OOXML .pptx package: valid ZIP, [Content_Types].xml, _rels/.rels,
    presentation.xml, presentation.xml.rels, and >=1 valid slide XML with actual content (text/pic/table).
    Rejects empty 3-tag shells and fake ZIP magic files.
    """
    if not path.is_file() or path.stat().st_size < 64:
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            required_parts = (
                "[Content_Types].xml",
                "_rels/.rels",
                "ppt/presentation.xml",
                "ppt/_rels/presentation.xml.rels",
            )
            if not all(part in names for part in required_parts):
                return False
            for part in required_parts:
                ET.fromstring(zf.read(part))
            slide_names = [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)]
            if not slide_names:
                return False
            has_real_content = False
            for sn in slide_names:
                sroot = ET.fromstring(zf.read(sn))
                has_txt = any((t.text or "").strip() for t in sroot.findall(".//a:t", OOXML_NS))
                has_pic = sroot.find(".//p:pic", OOXML_NS) is not None
                has_tbl = sroot.find(".//a:tbl", OOXML_NS) is not None
                if has_txt or has_pic or has_tbl:
                    has_real_content = True
            return has_real_content
    except (zipfile.BadZipFile, ET.ParseError, OSError):
        return False


def _load_ppt_deck_sets() -> tuple[list[str], list[str], dict[str, list[str]]]:
    if BLUEPRINTS_PATH.is_file():
        bp = json.loads(BLUEPRINTS_PATH.read_text(encoding="utf-8"))
        six = [str(d["filename"]) for d in (bp.get("decks") or []) if d.get("filename")]
        legacy_map = dict(bp.get("legacyDeliverableSetMap") or {})
        legacy = list(legacy_map.keys())
        if six and legacy:
            return six, legacy, legacy_map
    six_fallback = [
        "01-市场洞察与研发立项方案.pptx",
        "02-系列商品规划与商业可行性方案.pptx",
        "03-系列创意与产品设计方案.pptx",
        "04-产品工程与起版评审方案.pptx",
        "05-品牌体验与上市推广方案.pptx",
        "06-系列研发与商业上市总方案.pptx",
    ]
    legacy_map_fb = {
        "01-市场调研报告.pptx": ["market-research"],
        "02-设计与起版提案.pptx": ["product-planning", "product-design", "3d-prototyping"],
        "03-包装与推广方案.pptx": ["vi-packaging-marketing"],
        "04-系列研发总方案.pptx": ["master-proposal"],
    }
    return six_fallback, list(legacy_map_fb.keys()), legacy_map_fb


def _is_valid_stl(path: Path) -> bool:
    if not path.is_file():
        return False
    size = path.stat().st_size
    if size < 15:
        return False
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    # Check binary STL exact length: 80-byte header + 4-byte tri count + 50 * tri_count
    if size >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if tri_count > 0 and size == 84 + 50 * tri_count:
            return True
    # Check ASCII STL structure
    if raw[:5].lower() == b"solid":
        txt = raw.decode("utf-8", errors="ignore").lower()
        if "facet normal" in txt and "endsolid" in txt:
            return True
    return False


def _is_valid_image_magic(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 12:
        return False
    try:
        head = path.read_bytes()[:12]
    except OSError:
        return False
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if head[:3] == b"\xff\xd8\xff":
        return True
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    return False


def _match_six_render_roles(files: list[Path]) -> set[str]:
    matched: set[str] = set()
    for fp in files:
        if fp.stat().st_size <= 0 or fp.suffix.lower() not in VALID_IMAGE_EXTS:
            continue
        for role, pat in CANONICAL_RENDER_ROLES:
            if role not in matched and pat.search(fp.name):
                matched.add(role)
                break
    return matched


def _scan_boss_review_staging(project_root: Path) -> list[str]:
    staging_dir = project_root / BOSS_REVIEW_STAGING_DIR
    if not staging_dir.is_dir() or staging_dir.is_symlink():
        return []
    files: list[str] = []
    for p in sorted(staging_dir.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        files.append(p.relative_to(project_root).as_posix())
    return files


def _evaluate_review_staging_residue(
    project_root: Path,
    allow_review_staging: bool = False,
) -> tuple[list[str], list[str], list[str], bool]:
    """Shared final-delivery check for uncleaned `00-待老板确认/` staging residue."""
    staging_files = _scan_boss_review_staging(project_root)
    if not staging_files:
        return [], [], [], False
    preview = ", ".join(staging_files[:5]) + (" ..." if len(staging_files) > 5 else "")
    if allow_review_staging:
        return (
            staging_files,
            [],
            [
                f"[REVIEW_STAGING_NOT_CLEARED_WARN] 已启用 --allow-review-staging 应急放行（deliveryReady=false），"
                f"{BOSS_REVIEW_STAGING_DIR}/ 仍残留 {len(staging_files)} 个审阅副本（{preview}），"
                f"正式交付前请执行 --clear-review-staging 清空"
            ],
            True,
        )
    return (
        staging_files,
        [
            f"[REVIEW_STAGING_NOT_CLEARED] 终稿交付核验拦截：{BOSS_REVIEW_STAGING_DIR}/ 尚未清空"
            f"（残留 {len(staging_files)} 个文件：{preview}）；请运行 --clear-review-staging 清空后再核验"
            f"（应急排障可加 --allow-review-staging 降级告警并置 deliveryReady=false）"
        ],
        [],
        False,
    )


def audit_hygiene(
    project_root: Path,
    formal_deliverables: bool = False,
    allow_review_staging: bool = False,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    bad_files: list[str] = []
    raw_archive_legacy: list[str] = []
    ds_store_files: list[str] = []
    boss_staging_files: list[str] = []
    for p in sorted(project_root.rglob("*")):
        if ".git" in p.parts or not p.is_file():
            continue
        rel_path = p.relative_to(project_root)
        rel = rel_path.as_posix()
        rel_parts = rel_path.parts
        is_raw_archive = (
            len(rel_parts) >= 2
            and rel_parts[0] == "00-reference-readonly"
            and rel_parts[1] == "raw_archive"
        )
        is_boss_staging = len(rel_parts) >= 2 and rel_parts[0] == BOSS_REVIEW_STAGING_DIR
        lname = p.name.lower()
        if any(lname.endswith(suf) for suf in FORBIDDEN_SUFFIXES):
            if is_raw_archive:
                raw_archive_legacy.append(rel)
                warnings.append(
                    f"[RAW_ARCHIVE_LEGACY_BACKUP_WARN] 原件只读仓 00-reference-readonly/raw_archive 含历史自动备份或临时文件"
                    f"（原件只读不要求删除，严禁复制到工作目录）：{rel}"
                )
            else:
                bad_files.append(rel)
                errors.append(f"[HYGIENE_FORBIDDEN_FILE] 禁止残留自动备份或临时文件：{rel}")
        elif p.name == ".DS_Store":
            ds_store_files.append(rel)
            warnings.append(f"[HYGIENE_DS_STORE_WARN] 建议清理系统元文件：{rel}")
        elif is_boss_staging and not p.name.startswith("."):
            boss_staging_files.append(rel)

    staging_override_used = False
    if formal_deliverables:
        _, st_errs, st_warns, staging_override_used = _evaluate_review_staging_residue(
            project_root,
            allow_review_staging=allow_review_staging,
        )
        errors.extend(st_errs)
        warnings.extend(st_warns)

    return {
        "passed": len(errors) == 0,
        "forbiddenFiles": bad_files,
        "rawArchiveLegacyBackups": raw_archive_legacy,
        "dsStoreFiles": ds_store_files,
        "bossReviewStagingDir": BOSS_REVIEW_STAGING_DIR,
        "bossReviewStagingFiles": boss_staging_files,
        "bossReviewStagingCount": len(boss_staging_files),
        "reviewStagingOverride": staging_override_used,
        "errors": errors,
        "warnings": warnings,
    }


def audit_deliverables(
    project_root: Path,
    formal: bool = False,
    brief_path: Path | None = None,
    switches: dict[str, bool] | None = None,
    allow_degraded_ffprobe: bool = False,
    ppt_set: str = "auto",
    check_review_staging: bool = True,
    allow_review_staging: bool = False,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    deliv_root = project_root / "DELIVERABLES"
    exit_status: dict[str, int] = {}
    if not deliv_root.is_dir():
        errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 缺少顶层 DELIVERABLES/ 目录：{deliv_root}")
        return {"passed": False, "formal": formal, "exits": exit_status, "errors": errors, "warnings": warnings}

    exit_files: dict[str, list[Path]] = {}
    for exit_name in DELIVERABLE_EXITS:
        edir = deliv_root / exit_name
        if not edir.is_dir():
            exit_status[exit_name] = 0
            exit_files[exit_name] = []
            errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 缺少终稿出口目录：DELIVERABLES/{exit_name}/")
            continue
        valid_files = [
            f for f in sorted(edir.rglob("*"))
            if f.is_file() and not f.name.startswith(".") and not any(f.name.lower().endswith(s) for s in FORBIDDEN_SUFFIXES)
        ]
        exit_status[exit_name] = len(valid_files)
        exit_files[exit_name] = valid_files
        if not valid_files:
            errors.append(f"[DELIVERABLE_EXIT_INCOMPLETE] 终稿出口目录为空：DELIVERABLES/{exit_name}/")

    if not formal:
        return {"passed": len(errors) == 0, "formal": False, "exits": exit_status, "errors": errors, "warnings": warnings}

    eff_brief = brief_path if (brief_path and brief_path.is_file()) else (project_root / "COLLECTION_BRIEF.md")
    if not eff_brief.is_file():
        eff_brief = None
    eff_switches = dict(parse_project_switches(eff_brief))
    if switches:
        eff_switches.update(switches)
    skus = extract_skus_from_brief(eff_brief, project_root)
    if not skus:
        errors.append("[DELIVERABLE_SKU_LIST_EMPTY] 正式交付核验未提取到任何 SKU（请提供含 §4 SKU 表的 --brief 或 03-design/04-3d-cad 款号目录）")

    # 1. 01-全套汇报PPT: real OOXML .pptx suite check (new 6-deck formal set + explicit legacy 4-deck compatibility)
    ppt_files = [f for f in exit_files.get("01-全套汇报PPT", []) if f.suffix.lower() == ".pptx"]
    valid_ppts_by_name = {f.name: f for f in ppt_files if _is_valid_ooxml_pptx(f)}
    six_names, legacy_names, legacy_map = _load_ppt_deck_sets()
    ppt_set_matched = "none"
    if not valid_ppts_by_name:
        errors.append(
            "[DELIVERABLE_PPTX_INVALID] DELIVERABLES/01-全套汇报PPT/ 缺少真实有效 OOXML .pptx"
            "（须含合法 [Content_Types].xml、_rels/.rels、presentation.xml、presentation.xml.rels 与非空内容 slide*.xml）"
        )
    else:
        missing_six = [n for n in six_names if n not in valid_ppts_by_name]
        missing_legacy = [n for n in legacy_names if n not in valid_ppts_by_name]
        if ppt_set == "six-decks":
            if not missing_six:
                ppt_set_matched = "six-decks"
            else:
                errors.append(
                    f"[DELIVERABLE_PPTX_SET_INCOMPLETE] 开启 --ppt-set six-decks：缺少 {len(missing_six)} 份新 6 份正式真 OOXML PPTX：{', '.join(missing_six)}"
                )
        elif ppt_set == "legacy-4decks":
            if not missing_legacy:
                ppt_set_matched = "legacy-4decks"
                warnings.append(
                    f"[LEGACY_DECK_SET_WARN] 已按显式向后兼容模式放行旧 4 份真 OOXML PPTX 套件（映射至新 6 份蓝图：{json.dumps(legacy_map, ensure_ascii=False)}）"
                )
            else:
                errors.append(
                    f"[DELIVERABLE_PPTX_SET_INCOMPLETE] 缺少 {len(missing_legacy)} 份旧 4 份真 OOXML PPTX：{', '.join(missing_legacy)}"
                )
        else:  # auto (Decision 3A)
            if not missing_six:
                ppt_set_matched = "six-decks"
            elif not missing_legacy:
                ppt_set_matched = "legacy-4decks"
                warnings.append(
                    f"[LEGACY_DECK_SET_WARN] 检测到完整旧 4 份真 OOXML PPTX 套件，已按显式向后兼容映射放行，建议新项目升级为新 6 份正式套件"
                )
            else:
                errors.append(
                    f"[DELIVERABLE_PPTX_SET_INCOMPLETE] DELIVERABLES/01-全套汇报PPT/ 套件不完整（有效真 OOXML {len(valid_ppts_by_name)} 份），"
                    f"距新 6 份正式套件缺少：{', '.join(missing_six)}"
                )

    # 2. 02-给工厂起版包: per-SKU valid FACTORY_TECH_PACK.json, valid .stl, 6 unique-role renders
    f2_files = exit_files.get("02-给工厂起版包", [])
    json_files = [f for f in f2_files if f.suffix.lower() == ".json"]
    stl_files = [f for f in f2_files if f.suffix.lower() == ".stl"]
    img_files = [f for f in f2_files if f.suffix.lower() in VALID_IMAGE_EXTS]

    valid_tp_by_sku: dict[str, Path] = {}
    for jf in json_files:
        try:
            tp = json.loads(jf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(tp, dict) or tp.get("docType") != "jewelry-factory-tech-pack":
            continue
        sku = str(tp.get("skuCode", "")).strip()
        boundary = str(tp.get("boundaryNotice", ""))
        checks = tp.get("auditChecksPassed") or {}
        flags_ok = all(
            checks.get(k) is True
            for k in ("manifoldWatertight", "normalsOutward", "transformsClean", "minWallPass", "gemClearancePass", "weightBudgetPass")
        )
        if sku and "工厂" in boundary and "缩水" in boundary and flags_ok:
            valid_tp_by_sku[sku] = jf

    for sku in skus:
        sku_low = sku.lower()
        if sku not in valid_tp_by_sku:
            errors.append(
                f"[DELIVERABLE_TECH_PACK_INVALID] DELIVERABLES/02-给工厂起版包/ 缺少款号 {sku} 的合规 FACTORY_TECH_PACK.json（须含 boundaryNotice 且 6 项 auditChecksPassed 全 true）"
            )
        sku_stls = [s for s in stl_files if (sku_low in s.as_posix().lower() or len(skus) == 1) and _is_valid_stl(s)]
        if not sku_stls:
            errors.append(
                f"[DELIVERABLE_STL_INVALID] DELIVERABLES/02-给工厂起版包/ 缺少款号 {sku} 的有效非空 .stl 模型（须符合二进制或 ASCII STL 结构）"
            )
        sku_imgs = [im for im in img_files if (sku_low in im.as_posix().lower() or len(skus) == 1) and _is_valid_image_magic(im)]
        roles = _match_six_render_roles(sku_imgs)
        if len(roles) < 6:
            missing_r = [r for r, _ in CANONICAL_RENDER_ROLES if r not in roles]
            errors.append(
                f"[DELIVERABLE_RENDERS_INCOMPLETE] DELIVERABLES/02-给工厂起版包/ 款号 {sku} 6 视角图不完整，缺少角色：{', '.join(missing_r)}"
            )

    # 3. 03-给品牌与宣发包: non-empty substantive copy & VI/packaging docs
    f3_files = exit_files.get("03-给品牌与宣发包", [])
    substantive_docs = [f for f in f3_files if f.suffix.lower() in VALID_COPY_EXTS and f.stat().st_size >= 40]
    if not substantive_docs:
        errors.append(
            "[DELIVERABLE_BRAND_PACK_INCOMPLETE] DELIVERABLES/03-给品牌与宣发包/ 缺少有效非空（>=40B）合规文案与 VI/包装交付文档"
        )

    # 4. 04-视觉与视频资产包: real images + switch-gated video & wearing assets
    f4_files = exit_files.get("04-视觉与视频资产包", [])
    valid_visuals = [f for f in f4_files if f.suffix.lower() in VALID_IMAGE_EXTS and _is_valid_image_magic(f)]
    if not valid_visuals:
        errors.append("[DELIVERABLE_VISUALS_INVALID] DELIVERABLES/04-视觉与视频资产包/ 缺少有效图像资产（须为真实 PNG/JPG/WEBP）")

    need_video = bool(eff_switches.get("videoRequired") or eff_switches.get("turntableRequired"))
    if need_video:
        mp4s = [f for f in f4_files if f.suffix.lower() == ".mp4" and f.stat().st_size > 0]
        if not mp4s:
            errors.append(
                "[DELIVERABLE_VIDEO_MISSING] 项目已启用 videoRequired/turntableRequired，但 DELIVERABLES/04-视觉与视频资产包/ 缺少 .mp4 终稿视频"
            )
        else:
            v_rc, v_res = audit_video(mp4s[0], require_ffprobe=not allow_degraded_ffprobe)
            if v_rc != 0:
                errors.extend(v_res.get("errors") or ["[DELIVERABLE_VIDEO_INVALID] 终稿视频未通过规格核验"])
            warnings.extend(v_res.get("warnings") or [])

    if eff_switches.get("wearingRequired"):
        wear_imgs = [
            f for f in valid_visuals
            if any(tok in f.as_posix().lower() for tok in ("wear", "佩戴", "model", "onbody"))
        ]
        if not wear_imgs:
            errors.append(
                "[DELIVERABLE_WEARING_MISSING] 项目已启用 wearingRequired，但 DELIVERABLES/04-视觉与视频资产包/ 缺少佩戴终稿图"
            )

    # 5. Unconditional anti-contamination check: staging dir / board HTML MUST NEVER appear inside DELIVERABLES/
    contaminated_paths: list[str] = []
    for dp in sorted(deliv_root.rglob("*")):
        rel_dp = dp.relative_to(deliv_root)
        if BOSS_REVIEW_STAGING_DIR in rel_dp.parts or dp.name == BOSS_REVIEW_HTML_NAME:
            rel_str = f"DELIVERABLES/{rel_dp.as_posix()}"
            contaminated_paths.append(rel_str)
            errors.append(
                f"[DELIVERABLE_STAGING_CONTAMINATED] DELIVERABLES/ 内严禁混入审阅暂存区或看板文件"
                f"（不可被 --allow-review-staging 绕过）：{rel_str}"
            )

    # 6. Shared project-root 00-待老板确认/ residue check (deduplicated when hygiene already checked it)
    staging_files: list[str] = []
    staging_override_used = False
    if check_review_staging:
        staging_files, st_errs, st_warns, staging_override_used = _evaluate_review_staging_residue(
            project_root,
            allow_review_staging=allow_review_staging,
        )
        errors.extend(st_errs)
        warnings.extend(st_warns)
    else:
        staging_files = _scan_boss_review_staging(project_root)

    return {
        "passed": len(errors) == 0,
        "formal": True,
        "pptSetMode": ppt_set,
        "pptSetMatched": ppt_set_matched,
        "skusChecked": skus,
        "switches": eff_switches,
        "exits": exit_status,
        "contaminatedStagingPaths": contaminated_paths,
        "bossReviewStagingFiles": staging_files,
        "bossReviewStagingCount": len(staging_files),
        "reviewStagingOverride": staging_override_used,
        "errors": errors,
        "warnings": warnings,
    }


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
            "errors": ["[DEGRADED_NO_FFPROBE] 缺少 ffprobe 且启用了 --require-ffprobe"] if require_ffprobe else [],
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


class PngRgbaStream:
    """Pure Python stdlib streaming 8-bit PNG row decoder with chunk CRC-32 validation,
    dimension caps, bounded `zlib.decompressobj()` anti-bomb decoding & full RGBA preservation.
    """

    def __init__(self, path: Path):
        self.path = path
        self.width = 0
        self.height = 0
        self.bit_depth = 0
        self.color_type = 0
        self.interlace = 0
        self.bpp = 0
        self.stride = 0
        self.has_alpha = False
        self._idat_spans: list[tuple[int, int]] = []
        self._parse_chunks()

    def _parse_chunks(self) -> None:
        file_size = self.path.stat().st_size
        if file_size < 33:
            raise ValueError(f"非标准 PNG 文件（长度过短）：{self.path}")
        saw_ihdr = False
        saw_iend = False
        with self.path.open("rb") as fh:
            sig = fh.read(8)
            if sig != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"非标准 PNG 文件头：{self.path}")
            while True:
                hdr = fh.read(8)
                if not hdr:
                    break
                if len(hdr) < 8:
                    raise ValueError(f"PNG chunk 头部截断：{self.path}")
                length, ctype = struct.unpack(">I4s", hdr)
                if length > MAX_PNG_CHUNK_BYTES:
                    raise ValueError(f"PNG chunk 尺寸超上限 ({length}B)：{self.path}")
                data_pos = fh.tell()
                if data_pos + length + 4 > file_size:
                    raise ValueError(f"PNG chunk 长度越界截断 ({ctype!r}, len={length})：{self.path}")
                crc_calc = zlib.crc32(ctype)
                if ctype == b"IHDR":
                    if saw_ihdr:
                        raise ValueError(f"PNG 含重复 IHDR：{self.path}")
                    payload = fh.read(length)
                    crc_calc = zlib.crc32(payload, crc_calc)
                    if length < 13:
                        raise ValueError(f"PNG IHDR 长度不足：{self.path}")
                    self.width, self.height, self.bit_depth, self.color_type, _, _, self.interlace = struct.unpack(
                        ">IIBBBBB", payload[:13]
                    )
                    saw_ihdr = True
                else:
                    if not saw_ihdr:
                        raise ValueError(f"PNG 首块必须为 IHDR：{self.path}")
                    if ctype == b"IDAT":
                        self._idat_spans.append((data_pos, length))
                    rem = length
                    while rem > 0:
                        blk = fh.read(min(rem, 65536))
                        if not blk:
                            raise ValueError(f"PNG chunk 读取提前结束：{self.path}")
                        crc_calc = zlib.crc32(blk, crc_calc)
                        rem -= len(blk)
                crc_raw = fh.read(4)
                expected_crc = struct.unpack(">I", crc_raw)[0]
                if (crc_calc & 0xFFFFFFFF) != expected_crc:
                    raise ValueError(f"PNG chunk {ctype.decode('ascii', errors='replace')} CRC-32 校验失败：{self.path}")
                if ctype == b"IEND":
                    saw_iend = True
                    break

        if not saw_ihdr or not saw_iend or not self._idat_spans:
            raise ValueError(f"PNG 缺少必要块（IHDR/IDAT/IEND）：{self.path}")
        if self.width <= 0 or self.height <= 0 or self.width > MAX_PNG_DIM or self.height > MAX_PNG_DIM:
            raise ValueError(f"PNG 尺寸非法或超上限 ({self.width}x{self.height})：{self.path}")
        if self.width * self.height > MAX_PNG_PIXELS:
            raise ValueError(f"PNG 总像素超上限 ({self.width}x{self.height})：{self.path}")
        if self.bit_depth != 8 or self.interlace != 0:
            raise ValueError(f"仅支持 8-bit 非隔行 PNG（当前 bit_depth={self.bit_depth}, interlace={self.interlace}）：{self.path}")
        bpp_map = {0: 1, 2: 3, 4: 2, 6: 4}
        if self.color_type not in bpp_map:
            raise ValueError(f"仅支持灰度/灰+透明/RGB/RGBA PNG（当前 color_type={self.color_type}）：{self.path}")
        self.bpp = bpp_map[self.color_type]
        self.stride = self.width * self.bpp
        self.has_alpha = self.color_type in (4, 6)

    def iter_rows_rgba(self):
        """Yield one decoded RGBA bytearray(width * 4) per scanline using bounded streaming zlib."""
        row_bytes_need = 1 + self.stride
        decomp = zlib.decompressobj()
        buf = bytearray()
        prev_row = bytearray(self.stride)
        rows_yielded = 0
        bpp = self.bpp
        stride = self.stride
        ctype = self.color_type

        def _unfilter_and_to_rgba(raw_row: bytearray) -> bytearray:
            nonlocal prev_row
            ftype = raw_row[0]
            cur = bytearray(raw_row[1:])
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
                raise ValueError(f"不支持的 PNG 行滤波器类型 {ftype}：{self.path}")
            prev_row = cur
            if ctype == 6:
                return cur
            out = bytearray(self.width * 4)
            if ctype == 2:
                j = 0
                for i in range(0, stride, 3):
                    out[j] = cur[i]
                    out[j + 1] = cur[i + 1]
                    out[j + 2] = cur[i + 2]
                    out[j + 3] = 255
                    j += 4
            elif ctype == 0:
                j = 0
                for i in range(stride):
                    v = cur[i]
                    out[j] = v
                    out[j + 1] = v
                    out[j + 2] = v
                    out[j + 3] = 255
                    j += 4
            else:  # ctype == 4 (Gray + Alpha)
                j = 0
                for i in range(0, stride, 2):
                    v = cur[i]
                    out[j] = v
                    out[j + 1] = v
                    out[j + 2] = v
                    out[j + 3] = cur[i + 1]
                    j += 4
            return out

        with self.path.open("rb") as fh:
            for offset, length in self._idat_spans:
                fh.seek(offset)
                rem = length
                while rem > 0:
                    compressed = fh.read(min(rem, 16384))
                    rem -= len(compressed)
                    pending = compressed
                    while pending or decomp.unconsumed_tail:
                        need = max(1, row_bytes_need - len(buf))
                        try:
                            chunk_in = pending if pending else decomp.unconsumed_tail
                            pending = b""
                            piece = decomp.decompress(chunk_in, need)
                        except zlib.error as exc:
                            raise ValueError(f"PNG IDAT zlib 解压失败：{exc} ({self.path})") from exc
                        if piece:
                            buf.extend(piece)
                        while len(buf) >= row_bytes_need:
                            if rows_yielded >= self.height:
                                raise ValueError(f"PNG IDAT 解压字节超出预期（多出像素行）：{self.path}")
                            raw_r = buf[:row_bytes_need]
                            del buf[:row_bytes_need]
                            rows_yielded += 1
                            yield _unfilter_and_to_rgba(raw_r)
                        if not decomp.unconsumed_tail:
                            break
            tail = decomp.flush(row_bytes_need + 1)
            if tail:
                buf.extend(tail)
                while len(buf) >= row_bytes_need:
                    if rows_yielded >= self.height:
                        raise ValueError(f"PNG IDAT 解压尾部超出预期：{self.path}")
                    raw_r = buf[:row_bytes_need]
                    del buf[:row_bytes_need]
                    rows_yielded += 1
                    yield _unfilter_and_to_rgba(raw_r)

        if rows_yielded != self.height or len(buf) != 0 or not decomp.eof:
            raise ValueError(
                f"PNG IDAT 解压字节长度不匹配（已读 {rows_yielded}/{self.height} 行, 残留 {len(buf)}B, eof={decomp.eof}）：{self.path}"
            )


def audit_hard_mask(
    source_path: Path,
    mask_path: Path,
    generated_path: Path,
    max_mae: float = 8.0,
    min_psnr: float = 28.0,
    max_gray_ratio: float = 0.05,
    max_drifted_ratio: float = 0.05,
    max_tile_mae: float | None = None,
    min_source_opaque_ratio: float = 0.50,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    for label, p in (("source", source_path), ("mask", mask_path), ("generated", generated_path)):
        if not p.is_file():
            errors.append(f"[IMAGE_MISSING] 缺少 {label} 图像：{p}")
    if errors:
        return {"passed": False, "errors": errors, "warnings": warnings}

    try:
        s_stream = PngRgbaStream(source_path)
        m_stream = PngRgbaStream(mask_path)
        g_stream = PngRgbaStream(generated_path)
    except ValueError as exc:
        return {"passed": False, "errors": [f"[UNSUPPORTED_IMAGE_FORMAT] {exc}"], "warnings": warnings}

    sw, sh = s_stream.width, s_stream.height
    mw, mh = m_stream.width, m_stream.height
    gw, gh = g_stream.width, g_stream.height
    if not (sw == mw == gw and sh == mh == gh):
        errors.append(
            f"[MASK_DIMENSION_MISMATCH] 三图分辨率须完全一致：source={sw}x{sh}, mask={mw}x{mh}, generated={gw}x{gh}"
        )
        return {"passed": False, "errors": errors, "warnings": warnings}

    eff_max_tile_mae = float(max_tile_mae) if max_tile_mae is not None else max(16.0, float(max_mae) * 2.0)
    grid = 4 if min(sw, sh) < 64 else 8
    tile_counts = [0] * (grid * grid)
    tile_abs_sums = [0.0] * (grid * grid)
    tile_drifted = [0] * (grid * grid)

    total_px = sw * sh
    black_count = 0
    white_count = 0
    gray_count = 0
    src_opaque_in_black = 0
    gen_opaque_on_src_opaque = 0
    alpha_abs_sum = 0.0
    abs_sum = 0.0
    sq_sum = 0.0
    drifted_px = 0

    try:
        for y, (s_row, m_row, g_row) in enumerate(
            zip(s_stream.iter_rows_rgba(), m_stream.iter_rows_rgba(), g_stream.iter_rows_rgba())
        ):
            ty = min(grid - 1, (y * grid) // sh)
            row_tile_base = ty * grid
            for x in range(sw):
                off = x * 4
                mr, mg, mb = m_row[off], m_row[off + 1], m_row[off + 2]
                if mr <= 16 and mg <= 16 and mb <= 16:
                    black_count += 1
                    sa = s_row[off + 3]
                    if sa >= 128:
                        src_opaque_in_black += 1
                        ga = g_row[off + 3]
                        if ga >= 128:
                            gen_opaque_on_src_opaque += 1
                        alpha_abs_sum += abs(sa - ga)
                        dr = abs(s_row[off] - g_row[off])
                        dg = abs(s_row[off + 1] - g_row[off + 1])
                        db = abs(s_row[off + 2] - g_row[off + 2])
                        abs_sum += dr + dg + db
                        sq_sum += dr * dr + dg * dg + db * db
                        is_drift = 1 if max(dr, dg, db) > 15 else 0
                        drifted_px += is_drift
                        tx = min(grid - 1, (x * grid) // sw)
                        tidx = row_tile_base + tx
                        tile_counts[tidx] += 1
                        tile_abs_sums[tidx] += dr + dg + db
                        tile_drifted[tidx] += is_drift
                elif mr >= 239 and mg >= 239 and mb >= 239:
                    white_count += 1
                else:
                    gray_count += 1
    except ValueError as exc:
        return {"passed": False, "errors": [f"[UNSUPPORTED_IMAGE_FORMAT] {exc}"], "warnings": warnings}

    gray_ratio = gray_count / float(total_px)
    black_ratio = black_count / float(total_px)
    if gray_ratio > max_gray_ratio:
        errors.append(
            f"[MASK_POLARITY_INVALID] Mask 中间灰噪点占比 {gray_ratio:.2%} > {max_gray_ratio:.0%}（须为纯黑锁死/纯白重绘二值图）"
        )
    if black_count == 0 or white_count == 0:
        errors.append(
            f"[MASK_AREA_DEGENERATE] Mask 区域退化：black_locked={black_count}, white_repaint={white_count}"
        )
    if errors:
        return {
            "passed": False,
            "dimensions": [sw, sh],
            "blackLockedPixels": black_count,
            "whiteRepaintPixels": white_count,
            "grayRatio": round(gray_ratio, 4),
            "errors": errors,
            "warnings": warnings,
        }

    if black_ratio < 0.002 or black_ratio > 0.98:
        warnings.append(f"[MASK_AREA_EXTREME_WARN] 黑色锁定区占比 {black_ratio:.2%} 极端偏小或偏大，请复核掩码极性")

    src_opaque_ratio = src_opaque_in_black / float(black_count)
    if src_opaque_ratio < min_source_opaque_ratio or src_opaque_in_black == 0:
        errors.append(
            f"[HARD_MASK_SOURCE_ALPHA_EMPTY] 源图黑色锁定区不透明覆盖率仅 {src_opaque_ratio:.2%} "
            f"(< {min_source_opaque_ratio:.0%})，掩码未对准不透明珠宝实体或源图透明消失"
        )
        return {
            "passed": False,
            "dimensions": [sw, sh],
            "blackLockedPixels": black_count,
            "whiteRepaintPixels": white_count,
            "grayRatio": round(gray_ratio, 4),
            "sourceLockedOpaqueRatio": round(src_opaque_ratio, 4),
            "errors": errors,
            "warnings": warnings,
        }

    gen_opaque_ratio = gen_opaque_on_src_opaque / float(src_opaque_in_black)
    locked_alpha_mae = alpha_abs_sum / float(src_opaque_in_black)
    if g_stream.has_alpha and (gen_opaque_ratio < 0.95 or locked_alpha_mae > max_mae):
        errors.append(
            f"[HARD_MASK_ALPHA_VANISHED] 生成图在黑色锁定珠宝区发生透明消失："
            f"不透明保留率={gen_opaque_ratio:.2%} (<95%)，Alpha MAE={locked_alpha_mae:.2f}"
        )

    n_channels = src_opaque_in_black * 3.0
    mae = abs_sum / n_channels
    mse = sq_sum / n_channels
    psnr = 99.99 if mse == 0.0 else (20.0 * math.log10(255.0 / math.sqrt(mse)))
    drifted_ratio = drifted_px / float(src_opaque_in_black)

    min_tile_px = max(4, src_opaque_in_black // (grid * grid * 4))
    max_tile_mae_val = 0.0
    evaluated_tiles = 0
    for tc, ta in zip(tile_counts, tile_abs_sums):
        if tc >= min_tile_px:
            evaluated_tiles += 1
            t_mae = ta / (tc * 3.0)
            if t_mae > max_tile_mae_val:
                max_tile_mae_val = t_mae
    if evaluated_tiles == 0:
        for tc, ta in zip(tile_counts, tile_abs_sums):
            if tc > 0:
                evaluated_tiles += 1
                t_mae = ta / (tc * 3.0)
                if t_mae > max_tile_mae_val:
                    max_tile_mae_val = t_mae

    if mae > max_mae or psnr < min_psnr:
        errors.append(
            f"[HARD_MASK_LOCK_BREACHED] 黑色锁定珠宝区像素失真：MAE={mae:.2f} (上限 {max_mae})，"
            f"PSNR={psnr:.2f}dB (下限 {min_psnr}dB)，异常像素占比={drifted_ratio:.2%}"
        )
    if drifted_ratio > max_drifted_ratio:
        errors.append(
            f"[HARD_MASK_DRIFT_RATIO_EXCEEDED] 黑色锁定区漂移像素占比 {drifted_ratio:.2%} > 上限 {max_drifted_ratio:.0%}"
        )
    if max_tile_mae_val > eff_max_tile_mae:
        errors.append(
            f"[HARD_MASK_LOCAL_DRIFT_BREACHED] 局部 {grid}x{grid} 网格块最大误差 MAE={max_tile_mae_val:.2f} "
            f"> 上限 {eff_max_tile_mae:.2f}（疑似镶爪/主石局部篡改）"
        )

    return {
        "passed": len(errors) == 0,
        "dimensions": [sw, sh],
        "blackLockedPixels": black_count,
        "whiteRepaintPixels": white_count,
        "grayRatio": round(gray_ratio, 4),
        "sourceLockedOpaqueRatio": round(src_opaque_ratio, 4),
        "generatedLockedOpaqueRatio": round(gen_opaque_ratio, 4),
        "lockedAlphaMae": round(locked_alpha_mae, 4),
        "lockedMae": round(mae, 4),
        "lockedPsnrDb": round(psnr, 2),
        "driftedPixelRatio": round(drifted_ratio, 4),
        "tileGrid": f"{grid}x{grid}",
        "maxTileMae": round(max_tile_mae_val, 4),
        "errors": errors,
        "warnings": warnings,
    }


def _require_pos_finite(val: object, label: str, errors: list[str], code: str = "PROPORTION_PARAM_INVALID") -> float | None:
    if isinstance(val, bool) or val is None:
        errors.append(f"[{code}] 参数 {label} 缺失或非合法数值：{val!r}")
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        errors.append(f"[{code}] 参数 {label} 无法解析为有限正数：{val!r}")
        return None
    if not math.isfinite(f) or f <= 0.0:
        errors.append(f"[{code}] 参数 {label} 必须为有限且严格大于 0 的数值：{val!r}")
        return None
    return f


def audit_proportion(
    tech_pack_path: Path,
    measured_ratio: float | None = None,
    ratio_spec_path: Path | None = None,
    ratio_image_path: Path | None = None,
    anatomy_ref: str = "ring_finger",
    ref_mm: float | None = None,
    axis: str = "max",
    max_drift_pct: float = 25.0,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    if not tech_pack_path.is_file():
        return {"passed": False, "errors": [f"[TECH_PACK_MISSING] 起版单不存在：{tech_pack_path}"], "warnings": warnings}

    max_drift_f = _require_pos_finite(max_drift_pct, "maxDriftPct", errors)
    tp = json.loads(tech_pack_path.read_text(encoding="utf-8"))
    lwh = ((tp.get("dimensionsMm") or {}).get("overallLWH")) or []
    if not isinstance(lwh, list) or len(lwh) != 3:
        return {"passed": False, "errors": ["[TECH_PACK_LWH_MISSING] 起版单缺少 dimensionsMm.overallLWH 三维毫米值"], "warnings": warnings}

    dims: list[float] = []
    for idx_d, raw_d in enumerate(lwh):
        df = _require_pos_finite(raw_d, f"dimensionsMm.overallLWH[{idx_d}]", errors)
        if df is not None:
            dims.append(df)

    eff_anatomy = anatomy_ref
    eff_ref_mm: float | None = None
    if ref_mm is not None:
        eff_ref_mm = _require_pos_finite(ref_mm, "refMm", errors)
    eff_axis = str(axis).strip().lower()
    eff_measured: float | None = None
    if measured_ratio is not None:
        eff_measured = _require_pos_finite(measured_ratio, "measuredRatio", errors, code="MEASURED_RATIO_INVALID")

    tp_sku = str(tp.get("skuCode") or "").strip()
    if ratio_spec_path is not None:
        if not ratio_spec_path.is_file():
            return {"passed": False, "errors": [f"[RATIO_SPEC_MISSING] 比例标注文件不存在：{ratio_spec_path}"], "warnings": warnings}
        spec = json.loads(ratio_spec_path.read_text(encoding="utf-8"))
        spec_sku = str(spec.get("skuCode") or "").strip()
        if spec_sku and tp_sku and spec_sku != tp_sku:
            errors.append(f"[RATIO_SPEC_SKU_MISMATCH] ratio-spec skuCode={spec_sku} 与起版单 {tp_sku} 不一致")
        if spec.get("anatomyRef"):
            eff_anatomy = str(spec["anatomyRef"]).strip()
        if spec.get("refMm") is not None:
            eff_ref_mm = _require_pos_finite(spec["refMm"], "ratioSpec.refMm", errors)
        raw_axis = spec.get("projectionAxis") or spec.get("axis")
        if raw_axis:
            eff_axis = str(raw_axis).strip().lower()

        spec_ratio = None
        if spec.get("measuredRatio") is not None:
            spec_ratio = _require_pos_finite(spec["measuredRatio"], "ratioSpec.measuredRatio", errors, code="MEASURED_RATIO_INVALID")
        px_ratio = None
        has_prod_px = spec.get("measuredProductPx") is not None
        has_ref_px = spec.get("measuredRefPx") is not None
        if has_prod_px or has_ref_px:
            p_px = _require_pos_finite(spec.get("measuredProductPx"), "ratioSpec.measuredProductPx", errors)
            r_px = _require_pos_finite(spec.get("measuredRefPx"), "ratioSpec.measuredRefPx", errors)
            if p_px is not None and r_px is not None:
                px_ratio = p_px / r_px

        if spec_ratio is not None and px_ratio is not None:
            if abs(spec_ratio - px_ratio) / px_ratio > 0.01:
                errors.append(
                    f"[RATIO_SPEC_INCONSISTENT] ratio-spec 中 measuredRatio={spec_ratio:.4f} 与像素重算值 "
                    f"{px_ratio:.4f} 偏差超过 1%"
                )
            eff_measured = px_ratio
        elif spec_ratio is not None:
            eff_measured = spec_ratio
        elif px_ratio is not None:
            eff_measured = px_ratio

        # Verify imageSha256 when provided
        expected_sha = str(spec.get("imageSha256") or "").strip().lower()
        if expected_sha:
            img_candidate = ratio_image_path
            if img_candidate is None and spec.get("imagePath"):
                p_raw = Path(str(spec["imagePath"]))
                img_candidate = p_raw if p_raw.is_absolute() else (ratio_spec_path.parent / p_raw)
            if img_candidate is not None:
                if not img_candidate.is_file():
                    errors.append(f"[RATIO_SPEC_IMAGE_MISSING] ratio-spec 关联图片不存在：{img_candidate}")
                else:
                    actual_sha = hashlib.sha256(img_candidate.read_bytes()).hexdigest().lower()
                    if actual_sha != expected_sha:
                        errors.append(
                            f"[RATIO_SPEC_IMAGE_HASH_MISMATCH] 图片 SHA-256 摘要不匹配"
                            f"（期望 {expected_sha[:12]}...，实际 {actual_sha[:12]}...）"
                        )

    if eff_measured is None:
        errors.append("[MEASURED_RATIO_INVALID] 须提供大于 0 的 --measured-ratio 或 --ratio-spec")

    if eff_ref_mm is None:
        if eff_anatomy not in ANATOMY_BASELINE_MM:
            errors.append(f"[ANATOMY_REF_UNKNOWN] 未知解剖基线：{eff_anatomy}")
        else:
            eff_ref_mm = ANATOMY_BASELINE_MM[eff_anatomy]

    if errors or len(dims) != 3 or eff_measured is None or eff_ref_mm is None or max_drift_f is None:
        return {"passed": False, "skuCode": tp.get("skuCode"), "errors": errors, "warnings": warnings}

    axis_map = {"l": dims[0], "w": dims[1], "h": dims[2], "max": max(dims), "min": min(dims)}
    if eff_axis not in axis_map:
        return {"passed": False, "errors": [f"[AXIS_INVALID] 无效轴向：{eff_axis}（可选 L/W/H/max/min）"], "warnings": warnings}
    product_mm = axis_map[eff_axis]

    expected_ratio = product_mm / float(eff_ref_mm)
    drift_pct = abs(eff_measured - expected_ratio) / expected_ratio * 100.0
    if drift_pct > max_drift_f:
        errors.append(
            f"[PROPORTION_DRIFT_EXCEEDED] 实物视觉比例误差 {drift_pct:.2f}% > {max_drift_f:.1f}% 红线"
            f"（理论占比 {expected_ratio:.3f} [{product_mm}mm/{eff_ref_mm}mm]，实测 {eff_measured:.3f}），须打回重生成"
        )

    return {
        "passed": len(errors) == 0,
        "skuCode": tp.get("skuCode"),
        "anatomyRef": eff_anatomy,
        "projectionAxis": eff_axis.upper() if eff_axis in ("l", "w", "h") else eff_axis,
        "productMm": round(product_mm, 3),
        "refMm": round(float(eff_ref_mm), 3),
        "expectedRatio": round(expected_ratio, 4),
        "measuredRatio": round(float(eff_measured), 4),
        "driftPct": round(drift_pct, 2),
        "maxDriftPct": round(float(max_drift_f), 2),
        "errors": errors,
        "warnings": warnings,
    }


def _resolve_job_path(project_root: Path, job_dir: Path, raw_path: object) -> Path | None:
    if not raw_path:
        return None
    p = Path(str(raw_path))
    if p.is_absolute():
        return p
    cand_job = job_dir / p
    if cand_job.exists():
        return cand_job
    return project_root / p


def _find_returned_media(job_dir: Path, job: dict, project_root: Path) -> Path | None:
    explicit = _resolve_job_path(project_root, job_dir, job.get("returnedImage") or job.get("returnedAsset"))
    if explicit is not None and explicit.is_file() and explicit.stat().st_size > 0:
        return explicit
    ret_dir = job_dir / "03-人工回传"
    if ret_dir.is_dir():
        cands = sorted(
            f for f in ret_dir.iterdir()
            if f.is_file() and not f.name.startswith(".") and f.stat().st_size > 0 and f.suffix.lower() in (VALID_IMAGE_EXTS | {".mp4"})
        )
        if cands:
            return cands[0]
    return None


def _is_human_review_approved(job: dict) -> bool:
    hr = job.get("humanReview")
    if not isinstance(hr, dict) or hr.get("approved") is not True:
        return False
    reviewer = str(hr.get("reviewer") or "").strip()
    rdate = str(hr.get("reviewedDate") or "").strip()
    if not reviewer or reviewer.upper() in ("TBD", "TODO", "N/A", "待签"):
        return False
    if rdate:
        try:
            date.fromisoformat(rdate)
        except ValueError:
            return False
    return True


def scan_manual_jobs(
    project_root: Path,
    require_all_approved: bool = False,
    no_run_audit: bool = False,
    write_job_audits: bool = True,
) -> dict:
    """Scan zero-API manual image-gen job packs under stage asset subdirs and evaluate 6-state machine."""
    job_files: list[Path] = []
    for sub_rel in JOB_SCAN_SUBDIRS:
        sub_dir = project_root / sub_rel
        if not sub_dir.is_dir():
            continue
        for jdir in sorted(d for d in sub_dir.iterdir() if d.is_dir() and not d.name.startswith(".")):
            jf = jdir / "job.json"
            if jf.is_file():
                job_files.append(jf)

    status_counts: dict[str, int] = {st: 0 for st in VALID_JOB_STATES}
    items: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    for jf in job_files:
        jdir = jf.parent
        rel_jdir = jdir.relative_to(project_root).as_posix()
        try:
            job = json.loads(jf.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            status_counts["AUDIT_FAILED"] += 1
            msg = f"[JOB_JSON_INVALID] {rel_jdir}/job.json 解析失败：{exc}"
            errors.append(msg)
            items.append({"jobDir": rel_jdir, "status": "AUDIT_FAILED", "errors": [msg]})
            continue

        job_id = str(job.get("jobId") or jdir.name)
        sku_code = str(job.get("skuCode") or "")
        job_type = str(job.get("jobType") or "").strip()
        raw_status = str(job.get("status") or "").strip().upper()
        superseded_by = str(job.get("supersededBy") or "").strip()

        if raw_status == "SUPERSEDED" or superseded_by:
            status_counts["SUPERSEDED"] += 1
            items.append({
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "status": "SUPERSEDED",
                "supersededBy": superseded_by or None,
                "errors": [],
            })
            continue

        returned_asset = _find_returned_media(jdir, job, project_root)
        if returned_asset is None:
            status_counts["WAITING_RETURN"] += 1
            items.append({
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "status": "WAITING_RETURN",
                "errors": [],
            })
            continue

        if no_run_audit:
            status_counts["RETURNED"] += 1
            items.append({
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "returnedAsset": returned_asset.relative_to(project_root).as_posix(),
                "status": "RETURNED",
                "errors": [],
            })
            continue

        job_errs: list[str] = []
        audit_detail: dict = {}
        prompt_file = jdir / "02-网页提示词.md"
        if not prompt_file.is_file() or prompt_file.stat().st_size == 0:
            job_errs.append(f"[JOB_PROMPT_MISSING] 任务 {job_id} 缺少非空 02-网页提示词.md")

        if job_type not in VALID_JOB_TYPES:
            job_errs.append(f"[JOB_TYPE_INVALID] 任务 {job_id} 的 jobType 非法：{job_type!r}")
        elif job_type == "fixed_scene_hard_mask":
            ref_dir = jdir / "01-上传参考"
            src_img = _resolve_job_path(project_root, jdir, job.get("sourceImage")) or (ref_dir / "01_product_rgba.png")
            msk_img = _resolve_job_path(project_root, jdir, job.get("maskImage")) or (ref_dir / "02_product_mask.png")
            hm = audit_hard_mask(src_img, msk_img, returned_asset)
            audit_detail = hm
            job_errs.extend(hm.get("errors", []))
        elif job_type in ("wearing_shot", "display_unboxing"):
            ref_dir = jdir / "01-上传参考"
            if job_type == "wearing_shot":
                proxy_cands = [
                    f for f in (ref_dir.iterdir() if ref_dir.is_dir() else [])
                    if f.is_file() and f.stat().st_size > 0 and ("anatomy" in f.name.lower() or "proxy" in f.name.lower())
                ]
                if not proxy_cands:
                    job_errs.append(f"[JOB_ANATOMY_PROXY_MISSING] 佩戴任务 {job_id} 的 01-上传参考/ 缺少 1:1 素模占位图（03_anatomy_scale_proxy）")
            tp_path = _resolve_job_path(project_root, jdir, job.get("techPackPath"))
            rs_path = _resolve_job_path(project_root, jdir, job.get("ratioSpecPath")) or (jdir / "ratio-spec.json")
            if tp_path is None or not tp_path.is_file():
                job_errs.append(f"[JOB_TECH_PACK_MISSING] 任务 {job_id} 缺少有效 techPackPath")
            elif not rs_path.is_file():
                job_errs.append(f"[JOB_RATIO_SPEC_MISSING] 任务 {job_id} 缺少 ratio-spec.json")
            else:
                def_anat = "display_pedestal" if job_type == "display_unboxing" else str(job.get("anatomyRef") or "ring_finger")
                pr = audit_proportion(tp_path, ratio_spec_path=rs_path, ratio_image_path=returned_asset, anatomy_ref=def_anat)
                audit_detail = pr
                job_errs.extend(pr.get("errors", []))
        elif job_type == "micro_motion_video":
            _, v_res = audit_video(returned_asset, expected_duration=float(job.get("expectedDurationSec") or 5.0), duration_tol=3.0)
            audit_detail = v_res
            job_errs.extend(v_res.get("errors", []))

        if job_errs:
            final_state = "AUDIT_FAILED"
            errors.extend(f"[{job_id}] {e}" for e in job_errs)
        elif _is_human_review_approved(job):
            final_state = "APPROVED"
        else:
            final_state = "REVIEW_REQUIRED"

        status_counts[final_state] += 1
        rec = {
            "jobId": job_id,
            "skuCode": sku_code,
            "jobType": job_type,
            "jobDir": rel_jdir,
            "returnedAsset": returned_asset.relative_to(project_root).as_posix(),
            "status": final_state,
            "passed": final_state in ("APPROVED", "REVIEW_REQUIRED"),
            "errors": job_errs,
            "audit": audit_detail,
        }
        if write_job_audits:
            try:
                (jdir / "audit.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        items.append(rec)

    if status_counts["WAITING_RETURN"] > 0:
        warnings.append(f"[JOBS_PENDING_RETURN_WARN] 尚有 {status_counts['WAITING_RETURN']} 个生图任务待人工回传（WAITING_RETURN）")
    if status_counts["RETURNED"] > 0:
        warnings.append(f"[JOBS_PENDING_AUDIT_WARN] 尚有 {status_counts['RETURNED']} 个已回传任务待执行机审（RETURNED）")
    if status_counts["REVIEW_REQUIRED"] > 0:
        warnings.append(f"[JOBS_PENDING_REVIEW_WARN] 尚有 {status_counts['REVIEW_REQUIRED']} 个机审过关任务待人工终签（REVIEW_REQUIRED）")

    if require_all_approved:
        pending_cnt = status_counts["WAITING_RETURN"] + status_counts["RETURNED"] + status_counts["REVIEW_REQUIRED"]
        if pending_cnt > 0:
            errors.append(
                f"[JOBS_NOT_ALL_APPROVED] 开启 --require-all-approved 结项硬门禁：仍有 {pending_cnt} 个任务未达成 APPROVED"
                f"（WAITING_RETURN={status_counts['WAITING_RETURN']}, RETURNED={status_counts['RETURNED']}, REVIEW_REQUIRED={status_counts['REVIEW_REQUIRED']}）"
            )

    return {
        "passed": len(errors) == 0,
        "totalJobs": len(items),
        "statusCounts": status_counts,
        "requireAllApproved": require_all_approved,
        "jobs": items,
        "errors": errors,
        "warnings": warnings,
    }


def _human_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} MB"


def _detect_boss_jargon(texts: list[str]) -> list[str]:
    warnings_out: list[str] = []
    seen: set[tuple[str, str]] = set()
    for text in texts:
        if not text:
            continue
        for kind, pat in BOSS_JARGON_PATTERNS:
            for m in pat.finditer(text):
                tok = m.group(0).strip()
                key = (kind, tok.lower())
                if key not in seen:
                    seen.add(key)
                    warnings_out.append(
                        f"[BOSS_REPORT_JARGON_WARN] 面向老板摘要混入工程黑话（{kind}：{tok}），"
                        f"建议改写为商业大白话，技术细节请仅写入 HANDOFF.md 与质检 JSON"
                    )
    return warnings_out


def _render_review_board_html(
    stage_label: str,
    headline: str,
    summary_bullets: list[str],
    metrics: list[dict[str, str]],
    risks: list[dict[str, str]],
    copied_items: list[dict],
    decisions: list[dict],
) -> str:
    esc = lambda s: html.escape(str(s), quote=True)
    summary_html = "".join(f"<li>{esc(b)}</li>" for b in summary_bullets) or "<li>本轮待审产物已整理在下方，请一屏浏览后拍板。</li>"

    metric_cards = []
    for m in metrics:
        status_cls = "metric-warn" if m.get("status") in ("warn", "risk", "alert") else "metric-ok"
        note_html = f'<div class="metric-note">{esc(m["note"])}</div>' if m.get("note") else ""
        metric_cards.append(
            f'<div class="metric-card {status_cls}">'
            f'<div class="metric-label">{esc(m["label"])}</div>'
            f'<div class="metric-value">{esc(m["value"])}</div>'
            f"{note_html}</div>"
        )
    metrics_block = (
        f'<div class="metrics-grid">{"".join(metric_cards)}</div>'
        if metric_cards
        else '<p class="muted">本轮无新增克重、成本或毛利数值变动。</p>'
    )

    risk_rows = []
    for r in risks:
        sev = r.get("severity") or "提示"
        title = r.get("title") or "工艺与商业提示"
        detail = r.get("detail") or ""
        if detail:
            risk_rows.append(
                f'<li><span class="risk-tag">{esc(sev)}</span><strong>{esc(title)}</strong>：{esc(detail)}</li>'
            )
        else:
            risk_rows.append(f'<li><span class="risk-tag">{esc(sev)}</span>{esc(title)}</li>')
    risks_block = (
        f'<div class="risk-box"><h3>工艺与商业风险提示</h3><ul>{"".join(risk_rows)}</ul></div>'
        if risk_rows
        else '<div class="risk-box risk-clear"><h3>工艺与商业风险提示</h3><p>本轮未发现新增工艺或商业红线风险。</p></div>'
    )

    image_cards: list[str] = []
    file_cards: list[str] = []
    for it in copied_items:
        disp = str(it["displayName"])
        href = url_quote(disp)
        cap = str(it.get("caption") or "")
        size_txt = _human_size(int(it.get("bytes") or 0))
        if it.get("isImage"):
            cap_html = f'<p class="caption">{esc(cap)}</p>' if cap else ""
            image_cards.append(
                f'<figure class="img-card">'
                f'<a class="img-wrap" href="{href}"><img src="{href}" alt="{esc(disp)}" loading="lazy"></a>'
                f'<figcaption><div class="item-name">{esc(disp)}</div>{cap_html}'
                f'<div class="item-meta">大小：{esc(size_txt)} · 点击图片可看原图</div></figcaption></figure>'
            )
        else:
            ext_badge = (Path(disp).suffix.lstrip(".") or "FILE").upper()
            cap_html = f'<div class="file-caption">{esc(cap)}</div>' if cap else ""
            file_cards.append(
                f'<a class="file-card" href="{href}">'
                f'<div class="file-badge">{esc(ext_badge)}</div>'
                f'<div class="file-body"><div class="item-name">{esc(disp)}</div>{cap_html}'
                f'<div class="item-meta">文件大小：{esc(size_txt)} · 点击或于文件夹双击打开</div></div></a>'
            )

    media_parts: list[str] = []
    if image_cards:
        media_parts.append(f'<div class="gallery-grid">{"".join(image_cards)}</div>')
    if file_cards:
        media_parts.append(f'<div class="file-grid">{"".join(file_cards)}</div>')
    media_block = "".join(media_parts) or '<p class="muted">本轮无待审附件副本。</p>'

    decision_blocks: list[str] = []
    for idx, dec in enumerate(decisions, 1):
        q_text = str(dec.get("question") or f"决策项 {idx}")
        opt_rows = []
        for opt in dec.get("options") or []:
            rec_pill = '<span class="rec-pill">推荐</span>' if opt.get("recommended") else ""
            row_cls = ' class="opt-rec"' if opt.get("recommended") else ""
            opt_rows.append(
                f"<tr{row_cls}>"
                f"<td><strong>{esc(opt.get('label') or '')}</strong> {rec_pill}</td>"
                f"<td>{esc(opt.get('pros') or '—')}</td>"
                f"<td>{esc(opt.get('cons') or '—')}</td>"
                f"</tr>"
            )
        table_html = (
            '<table class="decision-table"><thead><tr><th>选项</th><th>主要好处</th><th>代价与注意点</th></tr></thead>'
            f'<tbody>{"".join(opt_rows)}</tbody></table>'
            if opt_rows
            else '<p class="muted">暂无可选项明细。</p>'
        )
        decision_blocks.append(f'<div class="decision-card"><h3>Q{idx} · {esc(q_text)}</h3>{table_html}</div>')
    decisions_block = "".join(decision_blocks) or '<p class="muted">本轮无需额外选择题，确认上述图文无误即可回复通过进入下一阶段。</p>'

    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc(stage_label)} · 老板一屏审阅看板</title>\n"
        "<style>\n"
        ":root{--bg:#FAF8F4;--card:#FFFFFF;--ink:#1C1C1A;--muted:#66625A;--line:#E6DFD3;"
        "--gold:#8C6D3F;--gold-bg:#F5EFE4;--ok:#1F6B48;--ok-bg:#EAF5EF;--warn:#B43C2E;--warn-bg:#FDF1EF;}\n"
        "*{box-sizing:border-box;}body{margin:0;background:var(--bg);color:var(--ink);"
        'font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;'
        "line-height:1.65;padding:28px 20px 56px;}\n"
        ".wrap{max-width:1180px;margin:0 auto;display:flex;flex-direction:column;gap:22px;}\n"
        ".hero{background:var(--card);border:1px solid var(--line);border-top:4px solid var(--gold);"
        "border-radius:14px;padding:24px 28px;}\n"
        ".stage-pill{display:inline-block;background:var(--gold-bg);color:var(--gold);font-weight:600;"
        "font-size:13px;padding:4px 12px;border-radius:999px;letter-spacing:.03em;margin-bottom:10px;}\n"
        "h1{margin:0 0 12px;font-size:26px;line-height:1.3;}\n"
        "h2{margin:0 0 14px;font-size:19px;display:flex;align-items:center;gap:8px;}\n"
        "h2 .sec-no{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;"
        "border-radius:50%;background:var(--gold);color:#fff;font-size:13px;font-weight:700;}\n"
        "h3{margin:0 0 10px;font-size:16px;}\n"
        ".panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px 26px;}\n"
        ".summary-list{margin:0;padding-left:20px;}.summary-list li{margin:6px 0;font-size:15px;}\n"
        ".metrics-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-bottom:16px;}\n"
        ".metric-card{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#FCFBF8;}\n"
        ".metric-card.metric-warn{border-color:#EBC3BC;background:var(--warn-bg);}\n"
        ".metric-label{font-size:13px;color:var(--muted);}.metric-value{font-size:22px;font-weight:700;margin:4px 0;}\n"
        ".metric-note{font-size:13px;color:var(--muted);}\n"
        ".risk-box{border:1px solid #EBC3BC;background:var(--warn-bg);border-radius:12px;padding:14px 18px;}\n"
        ".risk-box.risk-clear{border-color:#CBE4D5;background:var(--ok-bg);}\n"
        ".risk-box ul{margin:0;padding-left:18px;}.risk-box li{margin:5px 0;font-size:14px;}\n"
        ".risk-tag{display:inline-block;background:var(--warn);color:#fff;font-size:12px;padding:1px 7px;"
        "border-radius:6px;margin-right:8px;}\n"
        ".gallery-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px;}\n"
        ".img-card{margin:0;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:#FCFBF8;}\n"
        ".img-wrap{display:block;background:#F1ECE2;aspect-ratio:4/3;overflow:hidden;}\n"
        ".img-wrap img{width:100%;height:100%;object-fit:contain;display:block;}\n"
        ".img-card figcaption{padding:12px 14px;}.item-name{font-weight:600;font-size:15px;word-break:break-word;}\n"
        ".caption,.file-caption{margin:5px 0 6px;font-size:14px;color:#3A3732;}\n"
        ".item-meta{font-size:12px;color:var(--muted);}\n"
        ".file-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin-top:16px;}\n"
        ".file-card{display:flex;align-items:center;gap:14px;text-decoration:none;color:inherit;"
        "border:1px solid var(--line);border-radius:12px;padding:16px;background:#FCFBF8;}\n"
        ".file-card:hover{border-color:var(--gold);background:var(--gold-bg);}\n"
        ".file-badge{flex:0 0 auto;min-width:56px;height:56px;border-radius:10px;background:var(--gold);color:#fff;"
        "display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;}\n"
        ".decision-card{border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px;background:#FCFBF8;}\n"
        ".decision-card:last-child{margin-bottom:0;}\n"
        ".decision-table{width:100%;border-collapse:collapse;font-size:14px;}\n"
        ".decision-table th,.decision-table td{border:1px solid var(--line);padding:10px 12px;text-align:left;vertical-align:top;}\n"
        ".decision-table th{background:#F3EDE2;font-weight:600;}\n"
        ".opt-rec td{background:var(--ok-bg);}\n"
        ".rec-pill{display:inline-block;background:var(--ok);color:#fff;font-size:12px;padding:1px 7px;"
        "border-radius:999px;margin-left:6px;font-weight:600;}\n"
        ".muted{color:var(--muted);font-size:14px;margin:0;}\n"
        ".footer-note{text-align:center;color:var(--muted);font-size:12px;}\n"
        "</style>\n</head>\n<body>\n<main class=\"wrap\">\n"
        '<section class="hero">\n'
        f'<div class="stage-pill">{esc(stage_label)}</div>\n'
        f"<h1>{esc(headline)}</h1>\n"
        f'<ul class="summary-list">{summary_html}</ul>\n'
        "</section>\n"
        '<section class="panel">\n'
        '<h2><span class="sec-no">2</span>关键克重 / 成本 / 毛利与风险提示</h2>\n'
        f"{metrics_block}\n{risks_block}\n"
        "</section>\n"
        '<section class="panel">\n'
        '<h2><span class="sec-no">3</span>本轮待审产物（副本直览，原件在业务目录不动）</h2>\n'
        f"{media_block}\n"
        "</section>\n"
        '<section class="panel">\n'
        '<h2><span class="sec-no">4</span>本轮拍板选择题（通俗利弊对照）</h2>\n'
        f"{decisions_block}\n"
        "</section>\n"
        '<div class="footer-note">本看板 100% 离线打开，仅包含本轮审阅副本；拍板进入下一阶段时自动刷新，结项交付前清空。</div>\n'
        "</main>\n</body>\n</html>\n"
    )


def clear_review_staging(project_root: Path) -> dict:
    root_resolved = project_root.resolve()
    staging_dir = root_resolved / BOSS_REVIEW_STAGING_DIR
    if staging_dir.is_symlink():
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": False,
            "clearedFilesCount": 0,
            "clearedFiles": [],
            "errors": [f"[REVIEW_STAGING_SYMLINK_FORBIDDEN] 拒绝操作符号链接目录：{BOSS_REVIEW_STAGING_DIR}"],
            "warnings": [],
        }
    if not staging_dir.exists():
        return {
            "passed": True,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": True,
            "clearedFilesCount": 0,
            "clearedFiles": [],
            "errors": [],
            "warnings": [],
        }
    if not staging_dir.is_dir():
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": False,
            "clearedFilesCount": 0,
            "clearedFiles": [],
            "errors": [f"[REVIEW_STAGING_NOT_DIR] {BOSS_REVIEW_STAGING_DIR} 不是有效目录，拒绝删除"],
            "warnings": [],
        }
    if staging_dir.resolve().parent != root_resolved:
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": False,
            "clearedFilesCount": 0,
            "clearedFiles": [],
            "errors": [f"[REVIEW_STAGING_PATH_INVALID] 目标目录越界：{staging_dir}"],
            "warnings": [],
        }
    cleared_files = [
        p.relative_to(root_resolved).as_posix()
        for p in sorted(staging_dir.rglob("*"))
        if p.is_file()
    ]
    shutil.rmtree(staging_dir)
    return {
        "passed": True,
        "stagingDir": BOSS_REVIEW_STAGING_DIR,
        "alreadyEmpty": len(cleared_files) == 0,
        "clearedFilesCount": len(cleared_files),
        "clearedFiles": cleared_files,
        "errors": [],
        "warnings": [],
    }


def build_review_board(project_root: Path, spec_path: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    root_resolved = project_root.resolve()
    staging_dir = root_resolved / BOSS_REVIEW_STAGING_DIR

    if staging_dir.is_symlink():
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "errors": [f"[REVIEW_STAGING_SYMLINK_FORBIDDEN] 拒绝写入符号链接目录：{BOSS_REVIEW_STAGING_DIR}"],
            "warnings": [],
        }
    if not spec_path.is_file():
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "errors": [f"[REVIEW_SPEC_MISSING] 审阅看板清单文件不存在：{spec_path}"],
            "warnings": [],
        }
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "errors": [f"[REVIEW_SPEC_INVALID] 审阅看板 JSON 解析失败：{exc}"],
            "warnings": [],
        }
    if not isinstance(spec, dict):
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "errors": ["[REVIEW_SPEC_INVALID] 审阅看板清单顶层必须为 JSON 对象"],
            "warnings": [],
        }

    stage_label = str(spec.get("stageLabel") or "本轮审阅").strip()
    headline = str(spec.get("headline") or "").strip()
    raw_bullets = spec.get("summaryBullets") or []
    if not isinstance(raw_bullets, list):
        errors.append("[REVIEW_SPEC_INVALID] summaryBullets 必须为数组")
        summary_bullets: list[str] = []
    else:
        summary_bullets = [str(x).strip() for x in raw_bullets if str(x).strip()]
    if not headline:
        errors.append("[REVIEW_SPEC_INVALID] 缺少非空 headline（本轮大白话主标题）")

    norm_metrics: list[dict[str, str]] = []
    for raw_m in (spec.get("metrics") or []):
        if isinstance(raw_m, dict):
            lbl = str(raw_m.get("label") or "").strip()
            val = str(raw_m.get("value") or "").strip()
            if lbl or val:
                norm_metrics.append({
                    "label": lbl or "指标",
                    "value": val or "—",
                    "note": str(raw_m.get("note") or "").strip(),
                    "status": str(raw_m.get("status") or "ok").strip().lower(),
                })
        elif str(raw_m).strip():
            norm_metrics.append({"label": "商业指标", "value": str(raw_m).strip(), "note": "", "status": "ok"})

    norm_risks: list[dict[str, str]] = []
    for raw_r in (spec.get("risks") or []):
        if isinstance(raw_r, dict):
            title = str(raw_r.get("title") or raw_r.get("detail") or "").strip()
            if title:
                norm_risks.append({
                    "title": title,
                    "detail": str(raw_r.get("detail") or "").strip() if raw_r.get("title") else "",
                    "severity": str(raw_r.get("severity") or "风险提示").strip(),
                })
        elif str(raw_r).strip():
            norm_risks.append({"title": str(raw_r).strip(), "detail": "", "severity": "风险提示"})

    norm_decisions: list[dict] = []
    for raw_d in (spec.get("decisions") or []):
        if not isinstance(raw_d, dict):
            continue
        q = str(raw_d.get("question") or "").strip()
        opts: list[dict] = []
        for raw_o in (raw_d.get("options") or []):
            if isinstance(raw_o, dict):
                opts.append({
                    "label": str(raw_o.get("label") or "").strip(),
                    "recommended": bool(raw_o.get("recommended", False)),
                    "pros": str(raw_o.get("pros") or "").strip(),
                    "cons": str(raw_o.get("cons") or "").strip(),
                })
        if q or opts:
            norm_decisions.append({"question": q or "待拍板项", "options": opts})

    raw_items = spec.get("items") or []
    if not isinstance(raw_items, list):
        errors.append("[REVIEW_SPEC_INVALID] items 必须为数组")
        raw_items = []

    validated_items: list[tuple[Path, str, str]] = []
    seen_display: set[str] = set()
    for idx, raw_it in enumerate(raw_items, 1):
        if not isinstance(raw_it, dict):
            errors.append(f"[REVIEW_SPEC_INVALID] items[{idx}] 必须为对象")
            continue
        raw_src = str(raw_it.get("source") or "").strip()
        disp = str(raw_it.get("displayName") or "").strip()
        caption = str(raw_it.get("caption") or "").strip()
        if not raw_src:
            errors.append(f"[REVIEW_ITEM_SOURCE_MISSING] items[{idx}] 缺少 source 路径")
            continue
        if (
            not disp
            or "/" in disp
            or "\\" in disp
            or "\x00" in disp
            or disp in (".", "..", BOSS_REVIEW_HTML_NAME)
            or disp.startswith(".")
            or any(disp.lower().endswith(suf) for suf in FORBIDDEN_SUFFIXES)
        ):
            errors.append(f"[REVIEW_ITEM_DISPLAY_NAME_INVALID] items[{idx}] 的 displayName 非法：{disp!r}")
            continue
        if disp in seen_display:
            errors.append(f"[REVIEW_ITEM_DISPLAY_NAME_INVALID] items[{idx}] 存在重复 displayName：{disp!r}")
            continue
        seen_display.add(disp)

        cand = Path(raw_src)
        if not cand.is_absolute():
            cand = root_resolved / cand
        try:
            src_resolved = cand.resolve()
        except OSError as exc:
            errors.append(f"[REVIEW_ITEM_SOURCE_MISSING] 无法解析源路径 {raw_src!r}：{exc}")
            continue
        if src_resolved == root_resolved or not src_resolved.is_relative_to(root_resolved):
            errors.append(f"[REVIEW_ITEM_PATH_TRAVERSAL] 禁止越界读取项目根目录之外的文件：{raw_src}")
            continue
        if src_resolved.is_relative_to(staging_dir):
            errors.append(f"[REVIEW_ITEM_SELF_STAGING] 源文件须来自 01..07/ 业务目录，禁止指向 {BOSS_REVIEW_STAGING_DIR}/ 自身：{raw_src}")
            continue
        if not src_resolved.is_file():
            errors.append(f"[REVIEW_ITEM_SOURCE_MISSING] 审阅项源文件不存在或不是文件：{raw_src}")
            continue
        validated_items.append((src_resolved, disp, caption))

    if errors:
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "copiedCount": 0,
            "copiedItems": [],
            "jargonWarnings": [],
            "errors": errors,
            "warnings": warnings,
        }

    jargon_warnings = _detect_boss_jargon([headline, *summary_bullets])
    warnings.extend(jargon_warnings)

    # Clear & refresh 00-待老板确认/ only after every validation check has passed
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    copied_items: list[dict] = []
    for src_resolved, disp, caption in validated_items:
        dst = staging_dir / disp
        shutil.copy2(src_resolved, dst)
        copied_items.append({
            "sourceRel": src_resolved.relative_to(root_resolved).as_posix(),
            "displayName": disp,
            "destRel": f"{BOSS_REVIEW_STAGING_DIR}/{disp}",
            "bytes": dst.stat().st_size,
            "isImage": dst.suffix.lower() in REVIEW_IMAGE_EXTS,
            "caption": caption,
        })

    board_html = _render_review_board_html(
        stage_label=stage_label,
        headline=headline,
        summary_bullets=summary_bullets,
        metrics=norm_metrics,
        risks=norm_risks,
        copied_items=copied_items,
        decisions=norm_decisions,
    )
    board_path = staging_dir / BOSS_REVIEW_HTML_NAME
    board_path.write_text(board_html, encoding="utf-8")

    return {
        "passed": True,
        "stagingDir": BOSS_REVIEW_STAGING_DIR,
        "boardHtml": f"{BOSS_REVIEW_STAGING_DIR}/{BOSS_REVIEW_HTML_NAME}",
        "stageLabel": stage_label,
        "copiedCount": len(copied_items),
        "copiedItems": copied_items,
        "jargonWarnings": jargon_warnings,
        "errors": [],
        "warnings": warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_media_audit.py",
        description=(
            "SHIP jewelry-rd L0 统一媒体、正式交付包与零 API 人工生图任务包审计器（纯标准库单文件独立，零 Pillow）："
            "支持目录卫生、DELIVERABLES 4 出口（草稿/正式）、3A/3B、ffprobe 视频、流式 RGBA Hard Mask、<=25% 比例复算与 --scan-jobs。"
        ),
    )
    parser.add_argument("--project-root", type=Path, default=None, help="项目根目录（启用目录卫生 + DELIVERABLES + 3A/3B 组合校验，或配合审阅看板子命令）")
    parser.add_argument("--check-hygiene", action="store_true", help="仅勾选目录卫生扫描（配合 --project-root）")
    parser.add_argument("--check-deliverables", action="store_true", help="仅勾选 DELIVERABLES/ 4 出口校验（配合 --project-root）")
    parser.add_argument("--formal-deliverables", action="store_true", help="启用四大交付出口真核验（新 6 份/兼容旧 4 份真 OOXML .pptx / 全SKU起版单+STL+6视角 / 文案VI / 开关视频 / 00-待老板确认清空核验）")
    parser.add_argument("--allow-review-staging", action="store_true", help="配合 --formal-deliverables：应急放行未清空的 00-待老板确认/（降级告警并置 deliveryReady=false；无法绕过 DELIVERABLES/ 混入拦截）")
    parser.add_argument("--build-review-board", type=Path, default=None, help="配合 --project-root：按审阅清单 JSON 清空刷新 00-待老板确认/、拷贝中文编号副本并生成纯离线 00-先看这里.html")
    parser.add_argument("--clear-review-staging", action="store_true", help="配合 --project-root：结项交付前一键安全清空 00-待老板确认/（不触碰业务原件）")
    parser.add_argument("--ppt-set", choices=["auto", "six-decks", "legacy-4decks"], default="auto", help="正式交付 PPT 套件校验模式（默认 auto：新 6 份静默放行，旧 4 份兼容放行并告警；six-decks 强制 6 份）")
    parser.add_argument("--brief", type=Path, default=None, help="COLLECTION_BRIEF.md 路径（供正式交付 SKU 对账与 videoRequired/wearingRequired 开关解析）")
    parser.add_argument("--video-required", action="store_true", help="显式声明项目要求视频终稿（覆盖 BRIEF 开关）")
    parser.add_argument("--turntable-required", action="store_true", help="显式声明项目要求 360° 轨道视频（覆盖 BRIEF 开关）")
    parser.add_argument("--wearing-required", action="store_true", help="显式声明项目要求佩戴终稿图（覆盖 BRIEF 开关）")
    parser.add_argument("--allow-degraded-ffprobe", action="store_true", help="正式交付视频核验无 ffprobe 时允许降级告警而非阻断")
    parser.add_argument("--check-design-3ab", action="store_true", help="仅勾选 03-design/<sku> 3A/3B 产物校验（配合 --project-root）")
    parser.add_argument("--scan-jobs", type=Path, default=None, help="批量扫描项目阶段子目录下所有零 API 人工生图任务包 job.json")
    parser.add_argument("--require-all-approved", action="store_true", help="配合 --scan-jobs：结项硬门禁，除 SUPERSEDED 外任意非 APPROVED 任务返 exit 1")
    parser.add_argument("--no-run-audit", action="store_true", help="配合 --scan-jobs：仅盘点状态（已回传标 RETURNED），不执行机审")
    parser.add_argument("--no-write-job-audits", action="store_true", help="配合 --scan-jobs：只读扫描，不向各任务目录写出 audit.json")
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
    parser.add_argument("--max-drifted-ratio", type=float, default=0.05, help="黑色锁定区允许最大漂移像素占比（默认 0.05）")
    parser.add_argument("--max-tile-mae", type=float, default=None, help="局部网格块允许最大 MAE（默认 max(16.0, 2*max_mae)）")
    parser.add_argument("--tech-pack", type=Path, default=None, help="FACTORY_TECH_PACK.json 路径（启用比例误差复算）")
    parser.add_argument("--measured-ratio", type=float, default=None, help="成图实测产品/参照部位像素占比")
    parser.add_argument("--ratio-spec", type=Path, default=None, help="比例实测标注 JSON 路径")
    parser.add_argument("--ratio-image", type=Path, default=None, help="可选：配合 --ratio-spec 核验 imageSha256 的成图路径")
    parser.add_argument("--anatomy-ref", default="ring_finger", choices=list(ANATOMY_BASELINE_MM.keys()), help="解剖/展台参照基线")
    parser.add_argument("--ref-mm", type=float, default=None, help="可选自定义参照物毫米长度")
    parser.add_argument("--axis", choices=["l", "w", "h", "max", "min", "L", "W", "H"], default="max", help="overallLWH 取值轴向（默认 max）")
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

    cli_switches: dict[str, bool] = {}
    if args.video_required:
        cli_switches["videoRequired"] = True
    if args.turntable_required:
        cli_switches["turntableRequired"] = True
    if args.wearing_required:
        cli_switches["wearingRequired"] = True

    if (args.build_review_board or args.clear_review_staging) and not args.project_root:
        print("[ERROR] --build-review-board 与 --clear-review-staging 须配合 --project-root 使用", file=sys.stderr)
        return 2
    if args.build_review_board and args.clear_review_staging:
        print("[ERROR] --build-review-board 与 --clear-review-staging 不能同时指定", file=sys.stderr)
        return 2

    if args.project_root:
        root = args.project_root.expanduser().resolve()
        if not root.is_dir():
            print(f"[ERROR] 项目目录不存在：{root}", file=sys.stderr)
            return 2
        if args.build_review_board:
            modes.append("build_review_board")
            res = build_review_board(root, args.build_review_board.expanduser().resolve())
            checks["build_review_board"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
        if args.clear_review_staging:
            modes.append("clear_review_staging")
            res = clear_review_staging(root)
            checks["clear_review_staging"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])

        explicit_sub = (
            args.check_hygiene
            or args.check_deliverables
            or args.check_design_3ab
            or args.formal_deliverables
            or args.build_review_board is not None
            or args.clear_review_staging
        )
        if not explicit_sub or args.check_hygiene:
            modes.append("hygiene")
            res = audit_hygiene(
                root,
                formal_deliverables=bool(args.formal_deliverables),
                allow_review_staging=bool(args.allow_review_staging),
            )
            checks["hygiene"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
        if not explicit_sub or args.check_deliverables or args.formal_deliverables:
            modes.append("deliverables")
            res = audit_deliverables(
                root,
                formal=bool(args.formal_deliverables),
                brief_path=args.brief.expanduser().resolve() if args.brief else None,
                switches=cli_switches,
                allow_degraded_ffprobe=args.allow_degraded_ffprobe,
                ppt_set=args.ppt_set,
                check_review_staging=("hygiene" not in checks),
                allow_review_staging=bool(args.allow_review_staging),
            )
            checks["deliverables"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
        if not explicit_sub or args.check_design_3ab:
            modes.append("design_3ab")
            res = audit_design_3ab(root)
            checks["design_3ab"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])

    if args.scan_jobs:
        jroot = args.scan_jobs.expanduser().resolve()
        if not jroot.is_dir():
            print(f"[ERROR] 任务扫描目录不存在：{jroot}", file=sys.stderr)
            return 2
        modes.append("scan_jobs")
        jres = scan_manual_jobs(
            jroot,
            require_all_approved=args.require_all_approved,
            no_run_audit=args.no_run_audit,
            write_job_audits=not args.no_write_job_audits,
        )
        checks["scan_jobs"] = jres
        all_errors.extend(jres["errors"])
        all_warnings.extend(jres["warnings"])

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
            max_drifted_ratio=args.max_drifted_ratio,
            max_tile_mae=args.max_tile_mae,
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
            ratio_image_path=args.ratio_image.expanduser().resolve() if args.ratio_image else None,
            anatomy_ref=args.anatomy_ref,
            ref_mm=args.ref_mm,
            axis=args.axis,
            max_drift_pct=args.max_drift_pct,
        )
        checks["proportion"] = pr_res
        all_errors.extend(pr_res["errors"])
        all_warnings.extend(pr_res["warnings"])

    if not modes:
        print(
            "[ERROR] 请至少启用一种审计模式（--project-root / --scan-jobs / --video / --source-image+--mask+--generated-image / --tech-pack）",
            file=sys.stderr,
        )
        return 2

    passed = len(all_errors) == 0 and exit_code == 0
    if exit_code == 0 and not passed:
        exit_code = 1

    verified_checks = [m for m in modes if not (m == "video" and degraded)]
    skipped_checks = ["ffprobe_video_spec"] if degraded else []
    staging_override_used = bool(
        (checks.get("hygiene") or {}).get("reviewStagingOverride")
        or (checks.get("deliverables") or {}).get("reviewStagingOverride")
    )
    delivery_ready = bool(passed and not degraded and not staging_override_used)

    report = {
        "passed": passed,
        "modes": modes,
        "degraded": degraded,
        "deliveryReady": delivery_ready,
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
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
