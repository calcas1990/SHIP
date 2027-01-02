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
import io
import json
import math
import os
import posixpath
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
sys.path.insert(0, str(PACK_DIR / "scripts"))
from v2 import backfill
from v2.visual import delivery_pixels,fusion
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"
BOM_SCRIPT = PACK_DIR / "scripts/jewelry_weight_bom.py"
AUDIT_SCRIPT = PACK_DIR / "scripts/blender_jewelry_audit.py"
GATE_SCRIPT = PACK_DIR / "scripts/jewelry_gate_check.py"
QA_SCRIPT = PACK_DIR / "scripts/jewelry_deck_qa.py"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _run_sibling_json(script_path: Path, cli_args: list[str]) -> tuple[int, dict | None, str]:
    """Run a sibling jewelry-rd script in read-only subprocess with `-B` (zero __pycache__)."""
    if not script_path.is_file():
        return 2, None, f"脚本不存在：{script_path}"
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(script_path), *cli_args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return 2, None, str(exc)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out:
        try:
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                return proc.returncode, parsed, err
        except ValueError:
            pass
    return proc.returncode, None, err or out or f"rc={proc.returncode}"

OOXML_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}

FORBIDDEN_SUFFIXES = (".blend1", ".blend2", ".blend@", ".tmp")
VALID_MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".tif", ".tiff", ".svg"}
VALID_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
REVIEW_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
VALID_COPY_EXTS = {".md", ".txt", ".docx", ".pdf", ".html"}

BOSS_REVIEW_STAGING_DIR = "00-待老板确认"
BOSS_REVIEW_HTML_NAME = "00-先看这里.html"
BOSS_REVIEW_MANIFEST_NAME = ".review-board-manifest.json"
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)

BOSS_JARGON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("状态锁码", re.compile(r"(?<![A-Za-z0-9_])LOCKED-S\d+(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("哈希摘要", re.compile(r"(?<![A-Za-z0-9_])SHA-?256(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("脚本参数", re.compile(r"(?<![A-Za-z0-9_-])--[a-z][a-z0-9-]{2,}(?![A-Za-z0-9_-])")),
    ("交接卡字节计数", re.compile(r"HANDOFF(?:\.md)?[^\n。；;]{0,16}(?:字节|行|\d+\s*B(?![A-Za-z0-9_]))", re.IGNORECASE)),
    ("内部门禁术语", re.compile(r"(?:L0\s*门禁|0\s*错\s*0\s*警|exit[_\s]?code\s*=?\s*\d+)", re.IGNORECASE)),
    ("内部错误码", re.compile(r"(?<![A-Za-z0-9_])(?:HYGIENE|DELIVERABLE|HARD_MASK|REVIEW_STAGING|PREVIEW_LOCK|GEM_)[A-Z0-9_]+(?![A-Za-z0-9_])")),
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


def _resolve_zip_rel_target(base_part: str, target: str) -> str | None:
    if not target or "://" in target or target.startswith("#"):
        return None
    base_dir = posixpath.dirname(base_part)
    joined = target.lstrip("/") if target.startswith("/") else posixpath.join(base_dir, target)
    norm = posixpath.normpath(joined)
    if norm.startswith("..") or norm in (".", ""):
        return None
    return norm


def _validate_image_file_and_wh(path: Path) -> tuple[bool, tuple[int, int] | None, str]:
    """P0-N06: Pure-stdlib full-stream pixel-verified PNG validator.
    Formal evidence (audit_proportion, --scan-jobs, --formal-deliverables) strictly requires
    full-decoded PNG; header-only JPEG/WebP (including 21-byte fake JPEG) are rejected.
    """
    if path.is_symlink():
        return False, None, "图像路径为符号链接"
    if not path.is_file():
        return False, None, "图像文件不存在"
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, None, f"无法读取文件元信息：{exc}"
    if size < 12:
        return False, None, f"图像文件体积过小（{size} 字节），非合法可解码图像"
    ext = path.suffix.lower()
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        return False, None, f"无法读取图像字节：{exc}"
    if head[:8] == b"\x89PNG\r\n\x1a\n" or ext == ".png":
        try:
            stream = PngRgbaStream(path)
            stream.verify_full()
            if stream.width <= 0 or stream.height <= 0:
                return False, None, "PNG 宽高无效"
            return True, (stream.width, stream.height), ""
        except ValueError as exc:
            return False, None, f"PNG 解码校验失败：{exc}"
    if head[:2] == b"\xff\xd8" or ext in (".jpg", ".jpeg"):
        return False, None, "纯标准库环境无法完成 JPEG 像素级真解码，正式证据禁止凭 JPEG 文件头获取资格，请转无损 PNG 提交"
    if (head[:4] == b"RIFF" and head[8:12] == b"WEBP") or ext == ".webp":
        return False, None, "纯标准库环境无法完成 WebP 像素级真解码，正式证据禁止凭 WebP 文件头获取资格，请转无损 PNG 提交"
    return False, None, f"不支持或无法完成像素解码的图像格式（后缀={ext or '无'}），请转无损 PNG 提交"


def _is_valid_image_bytes(raw: bytes, ext_hint: str = "") -> bool:
    if not raw or len(raw) < 12:
        return False
    ext = ext_hint.lower()
    if raw[:8] == b"\x89PNG\r\n\x1a\n" or ext == ".png":
        try:
            PngRgbaStream(raw, label=f"<bytes:{ext or 'png'}>").verify_full()
            return True
        except ValueError:
            return False
    return False


def _inspect_ooxml_pptx(path: Path) -> tuple[bool, int, str]:
    """Validate real OOXML .pptx package: root tags, sldIdLst -> slide rel mapping,
    and substantive slide content (non-empty text/table cell, or p:pic bound to real verifiable media).
    """
    if not path.is_file() or path.stat().st_size < 64:
        return False, 0, "文件不存在或体积过小"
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
                return False, 0, "缺少 OOXML 核心部件"

            ct_root = ET.fromstring(zf.read("[Content_Types].xml"))
            if ct_root.tag != f"{{{OOXML_NS['ct']}}}Types":
                return False, 0, "[Content_Types].xml 根节点非法"

            pkg_rels = ET.fromstring(zf.read("_rels/.rels"))
            if pkg_rels.tag != f"{{{OOXML_NS['rel']}}}Relationships":
                return False, 0, "_rels/.rels 根节点非法"
            has_pres_rel = False
            for rel in pkg_rels.findall("rel:Relationship", OOXML_NS):
                rtype = str(rel.attrib.get("Type") or "")
                target = _resolve_zip_rel_target("", str(rel.attrib.get("Target") or ""))
                if rtype.endswith("/officeDocument") and target == "ppt/presentation.xml":
                    has_pres_rel = True
                    break
            if not has_pres_rel:
                return False, 0, "_rels/.rels 未映射至 ppt/presentation.xml"

            pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            if pres_root.tag != f"{{{OOXML_NS['p']}}}presentation":
                return False, 0, "ppt/presentation.xml 根节点非法"

            sld_id_lst = pres_root.find("p:sldIdLst", OOXML_NS)
            if sld_id_lst is None:
                return False, 0, "ppt/presentation.xml 缺少 p:sldIdLst"
            sld_ids = sld_id_lst.findall("p:sldId", OOXML_NS)
            if not sld_ids:
                return False, 0, "p:sldIdLst 为空"

            pres_rels = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
            if pres_rels.tag != f"{{{OOXML_NS['rel']}}}Relationships":
                return False, 0, "presentation.xml.rels 根节点非法"
            rid_to_slide: dict[str, str] = {}
            for rel in pres_rels.findall("rel:Relationship", OOXML_NS):
                rid = str(rel.attrib.get("Id") or "").strip()
                rtype = str(rel.attrib.get("Type") or "")
                target = _resolve_zip_rel_target("ppt/presentation.xml", str(rel.attrib.get("Target") or ""))
                if rid and target and rtype.endswith("/slide"):
                    rid_to_slide[rid] = target

            resolved_slides: list[str] = []
            r_id_attr = f"{{{OOXML_NS['r']}}}id"
            for sid in sld_ids:
                rid = str(sid.attrib.get(r_id_attr) or "").strip()
                slide_part = rid_to_slide.get(rid)
                if not slide_part or slide_part not in names:
                    return False, 0, f"sldId r:id={rid!r} 未映射到有效幻灯片 XML"
                resolved_slides.append(slide_part)

            r_embed_attr = f"{{{OOXML_NS['r']}}}embed"
            has_real_content = False
            for sn in resolved_slides:
                sroot = ET.fromstring(zf.read(sn))
                if sroot.tag != f"{{{OOXML_NS['p']}}}sld":
                    return False, 0, f"{sn} 根节点非 p:sld"

                # Non-empty text anywhere (including non-empty table cells; empty a:tbl has no non-empty a:t)
                has_txt = any((t.text or "").strip() for t in sroot.findall(".//a:t", OOXML_NS))

                # Substantive picture: p:pic MUST have a:blip r:embed pointing to a real verifiable image in zip
                has_valid_pic = False
                pics = sroot.findall(".//p:pic", OOXML_NS)
                if pics:
                    s_rels_part = posixpath.join(posixpath.dirname(sn), "_rels", f"{posixpath.basename(sn)}.rels")
                    if s_rels_part in names:
                        s_rels_root = ET.fromstring(zf.read(s_rels_part))
                        if s_rels_root.tag == f"{{{OOXML_NS['rel']}}}Relationships":
                            img_rels: dict[str, str] = {}
                            for rel in s_rels_root.findall("rel:Relationship", OOXML_NS):
                                rid = str(rel.attrib.get("Id") or "").strip()
                                rtype = str(rel.attrib.get("Type") or "")
                                tgt = _resolve_zip_rel_target(sn, str(rel.attrib.get("Target") or ""))
                                if rid and tgt and rtype.endswith("/image"):
                                    img_rels[rid] = tgt
                            for pic in pics:
                                blip = pic.find(".//a:blip", OOXML_NS)
                                if blip is None:
                                    continue
                                embed_id = str(blip.attrib.get(r_embed_attr) or "").strip()
                                media_part = img_rels.get(embed_id)
                                if not media_part or media_part not in names:
                                    continue
                                media_bytes = zf.read(media_part)
                                if _is_valid_image_bytes(media_bytes, posixpath.splitext(media_part)[1]):
                                    has_valid_pic = True
                                    break

                if has_txt or has_valid_pic:
                    has_real_content = True

            if not has_real_content:
                return False, len(resolved_slides), "全部幻灯片均无有效文字/非空表格或可验证图片媒体"
            return True, len(resolved_slides), ""
    except (zipfile.BadZipFile, ET.ParseError, OSError, KeyError) as exc:
        return False, 0, str(exc)


def _is_valid_ooxml_pptx(path: Path) -> bool:
    ok, _, _ = _inspect_ooxml_pptx(path)
    return ok


def _load_ppt_deck_sets() -> tuple[list[str], list[str], dict[str, list[str]], dict[str, str], dict[str, str]]:
    if BLUEPRINTS_PATH.is_file():
        bp = json.loads(BLUEPRINTS_PATH.read_text(encoding="utf-8"))
        decks = bp.get("decks") or []
        six = [str(d["filename"]) for d in decks if d.get("filename")]
        fn_to_id = {str(d["filename"]): str(d["deckId"]) for d in decks if d.get("filename") and d.get("deckId")}
        legacy_map = dict(bp.get("legacyDeliverableSetMap") or {})
        legacy = list(legacy_map.keys())
        aliases = dict(bp.get("legacyDeckAliases") or {})
        if six and legacy:
            return six, legacy, legacy_map, fn_to_id, aliases
    six_fallback = [
        "01-市场洞察与研发立项方案.pptx",
        "02-系列商品规划与商业可行性方案.pptx",
        "03-系列创意与产品设计方案.pptx",
        "04-产品工程与起版评审方案.pptx",
        "05-品牌体验与上市推广方案.pptx",
        "06-系列研发与商业上市总方案.pptx",
    ]
    fn_to_id_fb = {
        "01-市场洞察与研发立项方案.pptx": "market-research",
        "02-系列商品规划与商业可行性方案.pptx": "product-planning",
        "03-系列创意与产品设计方案.pptx": "product-design",
        "04-产品工程与起版评审方案.pptx": "3d-prototyping",
        "05-品牌体验与上市推广方案.pptx": "vi-packaging-marketing",
        "06-系列研发与商业上市总方案.pptx": "master-proposal",
    }
    legacy_map_fb = {
        "01-市场调研报告.pptx": ["market-research"],
        "02-设计与起版提案.pptx": ["product-planning", "product-design", "3d-prototyping"],
        "03-包装与推广方案.pptx": ["vi-packaging-marketing"],
        "04-系列研发总方案.pptx": ["master-proposal"],
    }
    aliases_fb = {
        "design-3d-proposal": "3d-prototyping",
        "packaging-marketing": "vi-packaging-marketing",
        "collection-vi": "vi-packaging-marketing",
    }
    return six_fallback, list(legacy_map_fb.keys()), legacy_map_fb, fn_to_id_fb, aliases_fb


def _triangle_area(
    ax: float, ay: float, az: float,
    bx: float, by: float, bz: float,
    cx: float, cy: float, cz: float,
) -> float:
    ux, uy, uz = bx - ax, by - ay, bz - az
    vx, vy, vz = cx - ax, cy - ay, cz - az
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)


def _is_valid_stl(path: Path) -> bool:
    """Validate binary or ASCII STL with finite coordinates, bounded geometric range & non-zero area."""
    if not path.is_file():
        return False
    size = path.stat().st_size
    if size < 15:
        return False
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    max_coord = 1e6

    # Check binary STL exact length + finite coordinates + non-zero area + non-degenerate bbox
    if size >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if tri_count > 0 and size == 84 + 50 * tri_count:
            total_area = 0.0
            min_x = min_y = min_z = math.inf
            max_x = max_y = max_z = -math.inf
            off = 84
            for _ in range(tri_count):
                vals = struct.unpack_from("<12f", raw, off)
                off += 50
                if not all(math.isfinite(v) and abs(v) <= max_coord for v in vals):
                    return False
                ax, ay, az, bx, by, bz, cx, cy, cz = vals[3:]
                total_area += _triangle_area(ax, ay, az, bx, by, bz, cx, cy, cz)
                for px, py, pz in ((ax, ay, az), (bx, by, bz), (cx, cy, cz)):
                    if px < min_x:
                        min_x = px
                    if px > max_x:
                        max_x = px
                    if py < min_y:
                        min_y = py
                    if py > max_y:
                        max_y = py
                    if pz < min_z:
                        min_z = pz
                    if pz > max_z:
                        max_z = pz
            span_ok = (max_x - min_x > 1e-6) or (max_y - min_y > 1e-6) or (max_z - min_z > 1e-6)
            return total_area > 1e-9 and span_ok

    # Check ASCII STL structure with real finite 3-vertex facets & non-zero area
    if raw[:5].lower() == b"solid":
        txt = raw.decode("utf-8", errors="ignore")
        low = txt.lower()
        if "facet normal" not in low or "endsolid" not in low:
            return False
        total_area = 0.0
        facet_count = 0
        min_x = min_y = min_z = math.inf
        max_x = max_y = max_z = -math.inf
        cur_verts: list[tuple[float, float, float]] = []
        in_facet = False
        for line in txt.splitlines():
            s = line.strip()
            sl = s.lower()
            if sl.startswith("facet normal"):
                parts = s.split()
                if len(parts) < 5:
                    return False
                try:
                    nvals = [float(x) for x in parts[2:5]]
                except ValueError:
                    return False
                if not all(math.isfinite(v) and abs(v) <= max_coord for v in nvals):
                    return False
                in_facet = True
                cur_verts = []
            elif in_facet and sl.startswith("vertex"):
                parts = s.split()
                if len(parts) < 4:
                    return False
                try:
                    vx, vy, vz = float(parts[1]), float(parts[2]), float(parts[3])
                except ValueError:
                    return False
                if not all(math.isfinite(v) and abs(v) <= max_coord for v in (vx, vy, vz)):
                    return False
                cur_verts.append((vx, vy, vz))
            elif in_facet and sl.startswith("endfacet"):
                if len(cur_verts) != 3:
                    return False
                (ax, ay, az), (bx, by, bz), (cx, cy, cz) = cur_verts
                total_area += _triangle_area(ax, ay, az, bx, by, bz, cx, cy, cz)
                for px, py, pz in cur_verts:
                    if px < min_x:
                        min_x = px
                    if px > max_x:
                        max_x = px
                    if py < min_y:
                        min_y = py
                    if py > max_y:
                        max_y = py
                    if pz < min_z:
                        min_z = pz
                    if pz > max_z:
                        max_z = pz
                facet_count += 1
                in_facet = False
                cur_verts = []
        span_ok = (max_x - min_x > 1e-6) or (max_y - min_y > 1e-6) or (max_z - min_z > 1e-6)
        return facet_count > 0 and total_area > 1e-9 and span_ok
    return False


def _is_valid_image_magic(path: Path) -> bool:
    ok, _, _ = _validate_image_file_and_wh(path)
    return ok


def _extract_bom_sku_item(report: dict | None, sku: str) -> dict | None:
    if not isinstance(report, dict):
        return None
    if isinstance(report.get("results"), list):
        for item in report["results"]:
            if isinstance(item, dict) and str(item.get("skuCode") or "").strip() == sku:
                return item
        return None
    if str(report.get("skuCode") or "").strip() == sku:
        return report
    return None


def _bom_money_diverges(a: float, b: float) -> bool:
    diff = abs(a - b)
    if diff <= 0.05:
        return False
    return (diff / max(abs(a), abs(b), 1e-9)) > 0.005


def _reconcile_live_bom_items(sku: str, tp_item: dict, src_item: dict, src_label: str) -> list[str]:
    errs: list[str] = []
    tp_rev = str(tp_item.get("revision") or "").strip()
    src_rev = str(src_item.get("revision") or "").strip()
    if tp_rev and src_rev and tp_rev != src_rev:
        errs.append(
            f"[DELIVERABLE_BOM_CROSS_SOURCE_MISMATCH] 款号 {sku} 修订号在起版单 ({tp_rev}) 与 {src_label} ({src_rev}) 不一致"
        )
    tp_bom = tp_item.get("bom") if isinstance(tp_item.get("bom"), dict) else {}
    src_bom = src_item.get("bom") if isinstance(src_item.get("bom"), dict) else {}
    tp_mode = str(tp_bom.get("pricingMode") or "fixed_price").strip()
    src_mode = str(src_bom.get("pricingMode") or "fixed_price").strip()
    if tp_mode != src_mode:
        errs.append(
            f"[DELIVERABLE_BOM_CROSS_SOURCE_MISMATCH] 款号 {sku} 计价模式在起版单 ({tp_mode}) 与 {src_label} ({src_mode}) 不一致"
        )
    for wfld, wlabel in (("estimatedNetWeightG", "预估净重"), ("targetWeightBudgetMaxG", "净重上限")):
        tv = tp_item.get(wfld)
        sv = src_item.get(wfld)
        if isinstance(tv, (int, float)) and isinstance(sv, (int, float)):
            if abs(float(tv) - float(sv)) > 0.02:
                errs.append(
                    f"[DELIVERABLE_BOM_CROSS_SOURCE_MISMATCH] 款号 {sku} 实时 {wlabel} 在起版单 ({tv}g) 与 {src_label} ({sv}g) 不一致"
                )
    for mfld, mlabel in (("bomTotal", "BOM总成本"), ("retailPrice", "零售价"), ("unitNetProfit", "单件净利")):
        tv = tp_bom.get(mfld)
        sv = src_bom.get(mfld)
        if isinstance(tv, (int, float)) and isinstance(sv, (int, float)):
            if _bom_money_diverges(float(tv), float(sv)):
                errs.append(
                    f"[DELIVERABLE_BOM_CROSS_SOURCE_MISMATCH] 款号 {sku} 实时 {mlabel} 在起版单 (¥{tv}) 与 {src_label} (¥{sv}) 不一致"
                )
    tp_gm = tp_bom.get("grossMargin")
    src_gm = src_bom.get("grossMargin")
    if isinstance(tp_gm, (int, float)) and isinstance(src_gm, (int, float)):
        if abs(float(tp_gm) - float(src_gm)) > 0.005:
            errs.append(
                f"[DELIVERABLE_BOM_CROSS_SOURCE_MISMATCH] 款号 {sku} 实时毛利率在起版单 ({tp_gm:.4f}) 与 {src_label} ({src_gm:.4f}) 不一致"
            )
    return errs


def _path_matches_sku(rel_path: Path, sku: str, all_skus: list[str]) -> bool:
    sku_low = sku.lower()
    for part in rel_path.parts[:-1]:
        if part.lower() == sku_low:
            return True
    stem_low = rel_path.stem.lower()
    if re.search(rf"(?<![a-z0-9]){re.escape(sku_low)}(?![a-z0-9])", stem_low):
        return True
    if len(all_skus) == 1:
        other_skus = re.findall(r"(?<![a-z0-9])sku-[a-z0-9_-]+(?![a-z0-9])", rel_path.as_posix().lower())
        if not other_skus or all(tok == sku_low for tok in other_skus):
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


def _scan_boss_review_staging(project_root: Path, include_hidden: bool = False) -> list[str]:
    staging_dir = project_root / BOSS_REVIEW_STAGING_DIR
    if not staging_dir.exists() and not staging_dir.is_symlink():
        return []
    if staging_dir.is_symlink():
        return [BOSS_REVIEW_STAGING_DIR]
    if not staging_dir.is_dir():
        return [BOSS_REVIEW_STAGING_DIR]
    entries: list[str] = []
    for cur_root, dirs, files in os.walk(staging_dir, topdown=True, followlinks=False):
        cur_p = Path(cur_root)
        dirs.sort()
        files.sort()
        for dname in list(dirs):
            dp = cur_p / dname
            if dp.is_symlink():
                entries.append(dp.relative_to(project_root).as_posix())
                dirs.remove(dname)
            elif include_hidden and dname.startswith("."):
                entries.append(dp.relative_to(project_root).as_posix())
        for fname in files:
            fp = cur_p / fname
            if not include_hidden and (fname.startswith(".") or fname == BOSS_REVIEW_MANIFEST_NAME):
                continue
            entries.append(fp.relative_to(project_root).as_posix())
    return sorted(entries)


def _evaluate_review_staging_residue(
    project_root: Path,
    allow_review_staging: bool = False,
) -> tuple[list[str], list[str], list[str], bool]:
    """Shared final-delivery check for uncleaned `00-待老板确认/` staging residue (including hidden files)."""
    staging_files = _scan_boss_review_staging(project_root, include_hidden=True)
    if not staging_files:
        return [], [], [], False
    preview = ", ".join(staging_files[:5]) + (" ..." if len(staging_files) > 5 else "")
    if allow_review_staging:
        return (
            staging_files,
            [],
            [
                f"[REVIEW_STAGING_NOT_CLEARED_WARN] 已启用 --allow-review-staging 应急放行（deliveryReady=false），"
                f"{BOSS_REVIEW_STAGING_DIR}/ 仍残留 {len(staging_files)} 个审阅副本或隐藏文件（{preview}），"
                f"正式交付前请执行 --clear-review-staging 清空"
            ],
            True,
        )
    return (
        staging_files,
        [
            f"[REVIEW_STAGING_NOT_CLEARED] 终稿交付核验拦截：{BOSS_REVIEW_STAGING_DIR}/ 尚未清空"
            f"（残留 {len(staging_files)} 个文件/隐藏项：{preview}）；请运行 --clear-review-staging 清空后再核验"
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
    boss_staging_hidden: list[str] = []
    symlinks_found: list[str] = []

    for cur_root, dirs, files in os.walk(project_root, topdown=True, followlinks=False):
        cur_p = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d != ".git")
        files.sort()

        for dname in list(dirs):
            dp = cur_p / dname
            if dp.is_symlink():
                rel = dp.relative_to(project_root).as_posix()
                symlinks_found.append(rel)
                errors.append(f"[HYGIENE_SYMLINK_FORBIDDEN] 禁止项目目录内存在异常符号链接：{rel}")
                dirs.remove(dname)

        for fname in files:
            p = cur_p / fname
            rel_path = p.relative_to(project_root)
            rel = rel_path.as_posix()
            rel_parts = rel_path.parts
            if p.is_symlink():
                symlinks_found.append(rel)
                errors.append(f"[HYGIENE_SYMLINK_FORBIDDEN] 禁止项目目录内存在异常符号链接：{rel}")
                continue
            if not p.is_file():
                continue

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
            elif is_boss_staging:
                if p.name == BOSS_REVIEW_MANIFEST_NAME:
                    continue
                if p.name.startswith("."):
                    boss_staging_hidden.append(rel)
                    if not formal_deliverables:
                        errors.append(f"[HYGIENE_STAGING_HIDDEN_RESIDUE] 审阅暂存区禁止残留未受管隐藏文件：{rel}")
                else:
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
        "symlinksFound": symlinks_found,
        "bossReviewStagingDir": BOSS_REVIEW_STAGING_DIR,
        "bossReviewStagingFiles": boss_staging_files,
        "bossReviewStagingHiddenFiles": boss_staging_hidden,
        "bossReviewStagingCount": len(boss_staging_files),
        "reviewStagingOverride": staging_override_used,
        "errors": errors,
        "warnings": warnings,
    }


def _collect_ppt_plans_and_qas(
    project_root: Path,
    aliases: dict[str, str],
) -> tuple[list[tuple[Path, dict]], list[tuple[Path, dict]]]:
    plans: list[tuple[Path, dict]] = []
    qas: list[tuple[Path, dict]] = []
    search_dirs = [project_root / "07-deck", project_root / "DELIVERABLES/01-全套汇报PPT"]
    if (project_root / "control/truth.json").is_file():
        search_dirs.extend(project_root / name for name in ("review-short", "review-full"))
    seen_files: set[Path] = set()
    for sdir in search_dirs:
        if not sdir.is_dir() or sdir.is_symlink():
            continue
        for jf in sorted(sdir.rglob("*.json")):
            if jf.is_symlink() or not jf.is_file() or jf.name.startswith("."):
                continue
            rjf = jf.resolve()
            if rjf in seen_files:
                continue
            seen_files.add(rjf)
            try:
                obj = json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("docType") == "jewelry-deck-plan":
                raw_dt = str(obj.get("deckType") or "").strip()
                norm_dt = aliases.get(raw_dt, raw_dt)
                obj_copy = dict(obj)
                obj_copy["_canonicalDeckType"] = norm_dt
                obj_copy["_planSha256"] = _sha256_file(jf)
                plans.append((jf, obj_copy))
            elif (
                obj.get("docType") == "jewelry-deck-qa-report"
                or ("pptx" in obj and ("visualQaStatus" in obj or ("slideCount" in obj and "errorCount" in obj)))
            ):
                qas.append((jf, obj))
    return plans, qas


def _collect_factory_evidence_jsons(project_root: Path, deliv_f2_root: Path) -> dict[str, list[tuple[Path, dict]]]:
    buckets: dict[str, list[tuple[Path, dict]]] = {
        "gate_reports": [],
        "audit_verifies": [],
        "raw_audits": [],
        "bom_reports": [],
    }
    search_dirs = [
        deliv_f2_root,
        project_root / "04-3d-cad",
        project_root / "02-product-planning",
    ]
    seen: set[Path] = set()
    for sdir in search_dirs:
        if not sdir.is_dir() or sdir.is_symlink():
            continue
        for jf in sorted(sdir.rglob("*.json")):
            if jf.is_symlink() or not jf.is_file() or jf.name.startswith("."):
                continue
            rjf = jf.resolve()
            if rjf in seen:
                continue
            seen.add(rjf)
            try:
                obj = json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(obj, dict):
                continue
            dt = str(obj.get("docType") or "").strip()
            if dt == "jewelry-gate-check-report":
                buckets["gate_reports"].append((jf, obj))
            elif dt in ("jewelry-blender-audit-verification", "jewelry-tech-pack-verification"):
                buckets["audit_verifies"].append((jf, obj))
            elif dt == "jewelry-bom-report":
                buckets["bom_reports"].append((jf, obj))
            elif dt == "jewelry-blender-audit-raw" or (
                dt not in ("jewelry-factory-tech-pack", "jewelry-deck-plan", "jewelry-deck-qa-report")
                and (
                    "minWallThicknessMm" in obj
                    or "metalPartCount" in obj
                    or "gemMetalClearances" in obj
                    or "manifoldWatertight" in obj
                )
            ):
                buckets["raw_audits"].append((jf, obj))
    return buckets


def _edition_inventory(project_root, files, blueprints, plans):
    """Match both signed projections of the same master, never by deck type alone."""
    from v2.editorial import ED, pair
    names = {"06-"+key+".pptx": key for key in ED}
    expected = [name for name, deck in blueprints.items() if deck != "master-proposal"] + list(names)
    if sorted(files) != sorted(expected):
        raise ValueError("六册应恰有七件，06 缺版、重复或混入旧稿")
    masters = [p for _,p in plans if p["_canonicalDeckType"] == "master-proposal" or p.get("filename") in names]
    pair(masters)
    for p in masters:
        if (p["_canonicalDeckType"] != "master-proposal" or names.get(p["filename"]) != p["edition"]["edition"]
                or Path(p["sourceBrief"]) != project_root / "COLLECTION_BRIEF.md"):
            raise ValueError("06 版别、蓝图或项目不符")
    return expected, names


def audit_deliverables(
    project_root: Path,
    formal: bool = False,
    brief_path: Path | None = None,
    switches: dict[str, bool] | None = None,
    allow_degraded_ffprobe: bool = False,
    ppt_set: str = "auto",
    require_approval: bool = False,
    check_review_staging: bool = True,
    allow_review_staging: bool = False,
    as_of_date: str | None = None,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    degraded_reasons: list[str] = []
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
            if not f.is_symlink() and f.is_file() and not f.name.startswith(".") and not any(f.name.lower().endswith(s) for s in FORBIDDEN_SUFFIXES)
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

    # 1. 01-全套汇报PPT: real OOXML .pptx suite check + blueprint/plan/QA strict linkage (Decision 1A)
    ppt_files = [f for f in exit_files.get("01-全套汇报PPT", []) if f.suffix.lower() == ".pptx"]
    valid_ppts_by_name: dict[str, tuple[Path, int]] = {}
    for pf in ppt_files:
        ok_ppt, s_cnt, _ = _inspect_ooxml_pptx(pf)
        if ok_ppt:
            valid_ppts_by_name[pf.name] = (pf, s_cnt)
    six_names, legacy_names, legacy_map, fn_to_deck_id, deck_aliases = _load_ppt_deck_sets()
    plans_all, qas_all = _collect_ppt_plans_and_qas(project_root, deck_aliases)
    editions = {}
    if ((project_root/"control/truth.json").exists() or (project_root/"07-deck/editorial.json").exists()
            or any(p.name in ("06-short.pptx","06-full.pptx") for p in ppt_files)
            or any("edition" in p for _,p in plans_all)):
        try:
            if ppt_set == "legacy-4decks":
                raise ValueError("06 双版不允许降为旧套件")
            six_names, editions = _edition_inventory(project_root, [p.name for p in ppt_files], fn_to_deck_id, plans_all)
            fn_to_deck_id.update(dict.fromkeys(editions, "master-proposal"))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            errors.append("[06_PAIR] "+str(exc))
        ppt_set = "six-decks"
    ppt_set_matched = "none"
    active_deck_filenames: list[str] = []
    if not valid_ppts_by_name:
        errors.append(
            "[DELIVERABLE_PPTX_INVALID] DELIVERABLES/01-全套汇报PPT/ 缺少真实有效 OOXML .pptx"
            "（须含合法根节点 [Content_Types].xml、_rels/.rels、presentation.xml、sldIdLst 映射与有效内容 slide*.xml）"
        )
    else:
        missing_six = [n for n in six_names if n not in valid_ppts_by_name]
        missing_legacy = [n for n in legacy_names if n not in valid_ppts_by_name]
        if ppt_set == "six-decks":
            if not missing_six:
                ppt_set_matched = "six-decks"
                active_deck_filenames = list(six_names)
            else:
                errors.append(
                    f"[DELIVERABLE_PPTX_SET_INCOMPLETE] 开启 --ppt-set six-decks：缺少 {len(missing_six)} 份新 6 份正式真 OOXML PPTX：{', '.join(missing_six)}"
                )
        elif ppt_set == "legacy-4decks":
            if not missing_legacy:
                ppt_set_matched = "legacy-4decks"
                active_deck_filenames = list(legacy_names)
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
                active_deck_filenames = list(six_names)
            elif not missing_legacy:
                ppt_set_matched = "legacy-4decks"
                active_deck_filenames = list(legacy_names)
                warnings.append(
                    "[LEGACY_DECK_SET_WARN] 检测到完整旧 4 份真 OOXML PPTX 套件，已按显式向后兼容映射放行，建议新项目升级为新 6 份正式套件"
                )
            else:
                errors.append(
                    f"[DELIVERABLE_PPTX_SET_INCOMPLETE] DELIVERABLES/01-全套汇报PPT/ 套件不完整（有效真 OOXML {len(valid_ppts_by_name)} 份），"
                    f"距新 6 份正式套件缺少：{', '.join(missing_six)}"
                )

    # Decision 1A & P0-N02: bind every formal PPT to its unique blueprint, final plan JSON & SHA-256-bound QA report JSON
    ppt_trace_summary: dict[str, dict] = {}
    if active_deck_filenames:
        for fname in active_deck_filenames:
            pf, actual_slides = valid_ppts_by_name[fname]
            actual_ppt_sha = _sha256_file(pf)
            expected_ids = (
                [fn_to_deck_id[fname]]
                if ppt_set_matched == "six-decks"
                else list(legacy_map.get(fname) or [])
            )
            if not expected_ids:
                errors.append(f"[DELIVERABLE_PPTX_BLUEPRINT_UNMAPPED] 正式 PPT {fname} 未映射到任何官方蓝图")
                continue

            # Collect ALL matching plans to detect duplicate/conflicting plan JSONs
            matched_plans: list[tuple[Path, dict]] = []
            for pp, pobj in plans_all:
                cdt = str(pobj.get("_canonicalDeckType") or "")
                out_fn = str(pobj.get("filename") or pobj.get("reportFilename") or "").strip()
                if fname in editions:
                    if out_fn == fname and cdt in expected_ids:
                        matched_plans.append((pp, pobj))
                elif cdt in expected_ids or (out_fn and Path(out_fn).name == fname):
                    matched_plans.append((pp, pobj))

            matched_plan: tuple[Path, dict] | None = None
            if not matched_plans:
                errors.append(
                    f"[DELIVERABLE_PPTX_PLAN_MISSING] 正式 PPT {fname}（蓝图 {'/'.join(expected_ids)}）缺少关联规划 JSON（docType=jewelry-deck-plan）"
                )
            else:
                if len(matched_plans) > 1:
                    plan_sigs = {
                        (
                            str(po.get("mode") or "").strip().lower(),
                            po.get("passed") is True,
                            po.get("slideCount"),
                            str(po.get("planContentSha256") or "").strip().lower(),
                            str(po.get("_planSha256") or ""),
                        )
                        for _, po in matched_plans
                    }
                    if len(plan_sigs) > 1:
                        p_names = ", ".join(p.relative_to(project_root).as_posix() for p, _ in matched_plans)
                        errors.append(
                            f"[DELIVERABLE_PPTX_PLAN_CONFLICT] 正式 PPT {fname} 命中 {len(matched_plans)} 份内容/状态冲突的规划 JSON：{p_names}"
                        )
                matched_plan = matched_plans[0]
                pp, pobj = matched_plan
                if require_approval or fname in editions:
                    if pobj.get("buildState") != "FINAL_APPROVED" or (pobj.get("finalApproval") or {}).get("verified") is not True:
                        errors.append("[FINAL_APPROVAL_REQUIRED] " + fname)
                    rc, lock, _ = _run_sibling_json(PACK_DIR/"scripts/jewelry_pptx_build.py",["--plan",str(pp),"--verify-lock-only","--json"])
                    if rc or not lock or not lock.get("passed"):
                        errors.append("[LIVE_LOCK_REQUIRED] " + fname)
                p_passed = pobj.get("passed") is True
                p_mode = str(pobj.get("mode") or "").strip().lower()
                p_slides_raw = pobj.get("slideCount")
                if p_slides_raw is None and isinstance(pobj.get("slides"), list):
                    p_slides_raw = len(pobj["slides"])
                try:
                    p_slides = int(p_slides_raw) if p_slides_raw is not None else -1
                except (TypeError, ValueError):
                    p_slides = -1
                if not p_passed:
                    errors.append(f"[DELIVERABLE_PPTX_PLAN_INVALID] 正式 PPT {fname} 关联规划 {pp.name} 未通过（passed != true）")
                if p_mode != "final":
                    errors.append(
                        f"[DELIVERABLE_PPTX_PLAN_INVALID] 正式 PPT {fname} 关联规划 {pp.name} 须为正式终稿模式 mode='final'（当前：{p_mode or '空'}）"
                    )
                if p_slides != actual_slides:
                    errors.append(
                        f"[DELIVERABLE_PPTX_PLAN_INVALID] 正式 PPT {fname} 实际页数 {actual_slides} 与规划 {pp.name} 页数 {p_slides} 不一致"
                    )

            # Collect ALL matching QA JSONs (never break on first match; detect conflicts & enforce pptxSha256)
            matched_qas: list[tuple[Path, dict]] = []
            for qp, qobj in qas_all:
                qa_pptx_name = Path(str(qobj.get("pptx") or "")).name
                if qa_pptx_name == fname:
                    matched_qas.append((qp, qobj))

            matched_qa: tuple[Path, dict] | None = None
            qa_sha_recorded: str | None = None
            if not matched_qas:
                errors.append(
                    f"[DELIVERABLE_PPTX_QA_MISSING] 正式 PPT {fname} 缺少对应 QA 质检报告 JSON（须由 jewelry_deck_qa.py 产出并匹配文件名）"
                )
            else:
                if len(matched_qas) > 1:
                    qa_sigs = {
                        (
                            str(qo.get("pptxSha256") or "").strip().lower(),
                            qo.get("passed") is True,
                            str(qo.get("errorCount")),
                            str(qo.get("slideCount")),
                            bool(qo.get("degraded")),
                            deck_aliases.get(str(qo.get("deckType") or "").strip(), str(qo.get("deckType") or "").strip()),
                            str(qo.get("planSha256") or "").strip().lower(),
                        )
                        for _, qo in matched_qas
                    }
                    if len(qa_sigs) > 1:
                        q_names = ", ".join(p.relative_to(project_root).as_posix() for p, _ in matched_qas)
                        errors.append(
                            f"[DELIVERABLE_PPTX_QA_CONFLICT] 正式 PPT {fname} 存在 {len(matched_qas)} 份冲突的 QA 报告：{q_names}"
                        )
                matched_qa = matched_qas[0]
                qp, qobj = matched_qa
                if fname in editions:
                    if (qobj.get("visualQaStatus") != "RENDERED" or qobj.get("editionReady") is not True
                            or qobj.get("deliveryReady") is not False or qobj.get("requiresPair") is not True
                            or qobj.get("degraded") is not False or not qobj.get("planSha256")):
                        errors.append("[06_PAIR_L2_REQUIRED] " + fname)
                elif require_approval and (qobj.get("visualQaStatus") != "RENDERED" or qobj.get("deliveryReady") is not True):
                    errors.append("[L2_REQUIRED] " + fname)
                q_passed = qobj.get("passed") is True
                try:
                    q_err_cnt = int(qobj.get("errorCount", 0))
                except (TypeError, ValueError):
                    q_err_cnt = 1
                try:
                    q_slides = int(qobj.get("slideCount", -1))
                except (TypeError, ValueError):
                    q_slides = -1
                q_errs_raw = qobj.get("errors")
                q_has_err_list = (q_errs_raw is not None) and (not isinstance(q_errs_raw, list) or len(q_errs_raw) > 0)
                if not q_passed or q_err_cnt != 0 or q_has_err_list:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_INVALID] 正式 PPT {fname} 关联 QA 报告 {qp.name} 未通过或残留错误列表"
                        f"（passed={q_passed}, errorCount={q_err_cnt}, errors={len(q_errs_raw) if isinstance(q_errs_raw, list) else 'invalid'}）"
                    )
                if q_slides != actual_slides:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_INVALID] 正式 PPT {fname} 实际页数 {actual_slides} 与 QA 报告 {qp.name} 页数 {q_slides} 不一致"
                    )
                q_sha = str(qobj.get("pptxSha256") or "").strip().lower()
                qa_sha_recorded = q_sha or None
                if not q_sha or not SHA256_HEX_RE.match(q_sha):
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_HASH_MISSING] 正式 PPT {fname} 关联 QA 报告 {qp.name} 缺少合法 64 位 pptxSha256（禁止同名同页数换稿沿用旧 QA）"
                    )
                elif q_sha != actual_ppt_sha:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_HASH_MISMATCH] 正式 PPT {fname} 磁盘文件 SHA-256（{actual_ppt_sha[:12]}...）与 QA 报告 {qp.name} 记录（{q_sha[:12]}...）不一致"
                    )
                q_dt_raw = str(qobj.get("deckType") or "").strip()
                q_dt_norm = deck_aliases.get(q_dt_raw, q_dt_raw) if q_dt_raw else ""
                if q_dt_raw:
                    if q_dt_norm not in expected_ids:
                        errors.append(
                            f"[DELIVERABLE_PPTX_QA_INVALID] 正式 PPT {fname} 关联 QA 报告 {qp.name} 的 deckType={q_dt_raw!r} 与蓝图 {'/'.join(expected_ids)} 不一致"
                        )
                q_plan_sha = str(qobj.get("planSha256") or "").strip().lower()
                if q_plan_sha and matched_plan is not None:
                    actual_plan_sha = str(matched_plan[1].get("_planSha256") or "").strip().lower()
                    if not SHA256_HEX_RE.match(q_plan_sha) or q_plan_sha != actual_plan_sha:
                        errors.append(
                            f"[DELIVERABLE_PPTX_QA_PLAN_MISMATCH] 正式 PPT {fname} 关联 QA 报告 {qp.name} 的 planSha256 与规划 {matched_plan[0].name} 不一致"
                        )
                if qobj.get("degraded") is True and q_passed and q_err_cnt == 0 and not q_has_err_list:
                    degraded_reasons.append(f"ppt_qa_degraded:{fname}")
                    warnings.append(
                        f"[DELIVERABLE_PPTX_QA_DEGRADED_WARN] 正式 PPT {fname} 的 QA 报告（{qp.name}）为离线降级态"
                        f"（visualQaStatus={qobj.get('visualQaStatus')}），已按 1A 放行但透传 degraded=true, deliveryReady=false"
                    )

            # P0-N02: Mandatory live L1 static QA re-execution via python3 -B jewelry_deck_qa.py (anti-forgery)
            qa_cmd = ["--pptx", str(pf), "--json"]
            if matched_plan is not None:
                qa_cmd.extend(["--plan", str(matched_plan[0])])
            live_qa_rc, live_qa, live_qa_err = _run_sibling_json(QA_SCRIPT, qa_cmd)
            live_qa_errs = (live_qa.get("errors") if isinstance(live_qa, dict) else None) or []
            try:
                live_qa_err_cnt = int(live_qa.get("errorCount", 1)) if isinstance(live_qa, dict) else 1
            except (TypeError, ValueError):
                live_qa_err_cnt = 1
            live_qa_ok = (
                live_qa_rc == 0
                and isinstance(live_qa, dict)
                and live_qa.get("passed") is True
                and live_qa_err_cnt == 0
                and len(live_qa_errs) == 0
            )
            if not live_qa_ok:
                detail = "; ".join(str(x) for x in live_qa_errs[:3]) or live_qa_err or f"rc={live_qa_rc}"
                errors.append(
                    f"[DELIVERABLE_PPTX_QA_LIVE_FAILED] 正式 PPT {fname} 实时 L1 静态 QA 复算未通过（禁止伪造通过报告或同步换哈希绕过）：{detail}"
                )
            elif matched_qa is not None and isinstance(live_qa, dict):
                qp, qobj = matched_qa
                live_sha = str(live_qa.get("pptxSha256") or "").strip().lower()
                if live_sha != actual_ppt_sha or (qa_sha_recorded and live_sha != qa_sha_recorded):
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_LIVE_MISMATCH] 正式 PPT {fname} 实时 L1 QA 的 pptxSha256 与存储报告 {qp.name} 不一致"
                    )
                try:
                    live_slides = int(live_qa.get("slideCount", -1))
                except (TypeError, ValueError):
                    live_slides = -1
                if live_slides != actual_slides:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_LIVE_MISMATCH] 正式 PPT {fname} 实时 L1 QA 页数 {live_slides} 与磁盘页数 {actual_slides} 不一致"
                    )
                live_dt_raw = str(live_qa.get("deckType") or "").strip()
                live_dt_norm = deck_aliases.get(live_dt_raw, live_dt_raw) if live_dt_raw else ""
                q_dt_raw_chk = str(qobj.get("deckType") or "").strip()
                q_dt_norm_chk = deck_aliases.get(q_dt_raw_chk, q_dt_raw_chk) if q_dt_raw_chk else ""
                if q_dt_norm_chk and live_dt_norm and q_dt_norm_chk != live_dt_norm:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_LIVE_MISMATCH] 正式 PPT {fname} 实时 L1 QA 的 deckType={live_dt_norm!r} 与存储报告 {qp.name} ({q_dt_norm_chk!r}) 不一致"
                    )
                live_plan_sha = str(live_qa.get("planSha256") or "").strip().lower()
                q_plan_sha_chk = str(qobj.get("planSha256") or "").strip().lower()
                if matched_plan is not None and q_plan_sha_chk and live_plan_sha and q_plan_sha_chk != live_plan_sha:
                    errors.append(
                        f"[DELIVERABLE_PPTX_QA_LIVE_MISMATCH] 正式 PPT {fname} 实时 L1 QA 的 planSha256 与存储报告 {qp.name} 不一致"
                    )

            ppt_trace_summary[fname] = {
                "blueprintIds": expected_ids,
                "slideCount": actual_slides,
                "pptxSha256": actual_ppt_sha,
                "qaPptxSha256": qa_sha_recorded,
                "planMatched": matched_plan[0].relative_to(project_root).as_posix() if matched_plan else None,
                "qaMatched": matched_qa[0].relative_to(project_root).as_posix() if matched_qa else None,
                "qaDegraded": bool(matched_qa[1].get("degraded")) if matched_qa else False,
                "liveL1QaPassed": live_qa_ok,
            }

    # 2. 02-给工厂起版包: per-SKU cryptographic evidence chain (P0-N08, Decision 1A) + valid .stl + 6 renders
    f2_root = deliv_root / "02-给工厂起版包"
    f2_files = exit_files.get("02-给工厂起版包", [])
    json_files = [f for f in f2_files if f.suffix.lower() == ".json"]
    stl_files = [f for f in f2_files if f.suffix.lower() == ".stl"]
    img_files = [f for f in f2_files if f.suffix.lower() in VALID_IMAGE_EXTS]

    all_tp_by_sku: dict[str, tuple[Path, dict, bool]] = {}
    for jf in json_files:
        try:
            tp = json.loads(jf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(tp, dict) or tp.get("docType") != "jewelry-factory-tech-pack":
            continue
        sku = str(tp.get("skuCode", "")).strip()
        if not sku:
            continue
        boundary = str(tp.get("boundaryNotice", ""))
        checks = tp.get("auditChecksPassed") or {}
        flags_ok = all(
            checks.get(k) is True
            for k in ("manifoldWatertight", "normalsOutward", "transformsClean", "minWallPass", "gemClearancePass", "weightBudgetPass")
        )
        basic_ok = ("工厂" in boundary and "缩水" in boundary and flags_ok)
        if sku not in all_tp_by_sku or basic_ok:
            all_tp_by_sku[sku] = (jf, tp, basic_ok)

    evidence_buckets = _collect_factory_evidence_jsons(project_root, f2_root)
    bom_budget_path = project_root / "02-product-planning/bom-budget.json"
    bom_budget_sha = _sha256_file(bom_budget_path) if (bom_budget_path.is_file() and not bom_budget_path.is_symlink()) else None
    factory_trace_summary: dict[str, dict] = {}

    for sku in skus:
        tp_entry = all_tp_by_sku.get(sku)
        sku_trace: dict[str, object] = {
            "techPackPath": None,
            "techPackSha256": None,
            "revision": None,
            "gateReport": None,
            "auditReport": None,
            "auditVerifyReport": None,
            "bomReport": None,
        }
        if tp_entry is None or not tp_entry[2]:
            errors.append(
                f"[DELIVERABLE_TECH_PACK_INVALID] DELIVERABLES/02-给工厂起版包/ 缺少款号 {sku} 的合规 FACTORY_TECH_PACK.json（须含 boundaryNotice 且 6 项 auditChecksPassed 全 true）"
            )
        if tp_entry is not None:
            tp_path, tp_obj, _ = tp_entry
            tp_sha = _sha256_file(tp_path)
            tp_rev = str(tp_obj.get("version") or tp_obj.get("revision") or "").strip()
            sku_trace["techPackPath"] = tp_path.relative_to(project_root).as_posix()
            sku_trace["techPackSha256"] = tp_sha
            sku_trace["revision"] = tp_rev or None

            # 2a. Production gate report (jewelry-gate-check-report)
            gate_cands = [
                (gp, go) for gp, go in evidence_buckets["gate_reports"]
                if str(go.get("skuCode") or "").strip() == sku
                or str(go.get("techPackSha256") or "").strip().lower() == tp_sha
                or _path_matches_sku(gp.relative_to(project_root), sku, skus)
            ]
            matched_gate: tuple[Path, dict] | None = None
            if not gate_cands:
                errors.append(
                    f"[DELIVERABLE_GATE_REPORT_MISSING] 款号 {sku} 缺少关联生产门禁报告（docType=jewelry-gate-check-report，须由 jewelry_gate_check.py --production-approval 产出）"
                )
            else:
                exact_gate = [
                    (gp, go) for gp, go in gate_cands
                    if str(go.get("techPackSha256") or "").strip().lower() == tp_sha
                ]
                if not exact_gate:
                    errors.append(
                        f"[DELIVERABLE_GATE_REPORT_STALE] 款号 {sku} 生产门禁报告的 techPackSha256 与当前 FACTORY_TECH_PACK.json（{tp_sha[:12]}...）不匹配或已过期"
                    )
                else:
                    matched_gate = exact_gate[0]
                    gp, go = matched_gate
                    sku_trace["gateReport"] = gp.relative_to(project_root).as_posix()
                    g_sku = str(go.get("skuCode") or "").strip()
                    g_rev = str(go.get("revision") or "").strip()
                    try:
                        g_err_cnt = int(go.get("error_count", len(go.get("errors") or [])))
                    except (TypeError, ValueError):
                        g_err_cnt = 1
                    if go.get("productionApproval") is not True:
                        errors.append(
                            f"[DELIVERABLE_GATE_REPORT_FAILED] 款号 {sku} 门禁报告 {gp.name} 未开启 --production-approval（productionApproval != true）"
                        )
                    if go.get("passed") is not True or g_err_cnt != 0:
                        errors.append(
                            f"[DELIVERABLE_GATE_REPORT_FAILED] 款号 {sku} 门禁报告 {gp.name} 未通过（passed={go.get('passed')}, error_count={g_err_cnt}）"
                        )
                    if g_sku != sku:
                        errors.append(
                            f"[DELIVERABLE_GATE_REPORT_FAILED] 款号 {sku} 门禁报告 {gp.name} 的 skuCode={g_sku!r} 不一致"
                        )
                    if tp_rev and g_rev != tp_rev:
                        errors.append(
                            f"[DELIVERABLE_GATE_REPORT_FAILED] 款号 {sku} 门禁报告 {gp.name} 的 revision={g_rev!r} 与起版单 {tp_rev!r} 不一致"
                        )

            # 2b. Raw audit.json + strict geometry verification report
            raw_audit_cands = [
                (ap, ao) for ap, ao in evidence_buckets["raw_audits"]
                if str(ao.get("skuCode") or "").strip() == sku
                or _path_matches_sku(ap.relative_to(project_root), sku, skus)
            ]
            raw_audit_path: Path | None = None
            raw_audit_sha: str | None = None
            if not raw_audit_cands:
                errors.append(
                    f"[DELIVERABLE_AUDIT_REPORT_MISSING] 款号 {sku} 缺少原始几何审计报告 audit.json（须由 blender_jewelry_audit.py 导出）"
                )
            else:
                exact_sku_audits = [x for x in raw_audit_cands if str(x[1].get("skuCode") or "").strip() == sku]
                raw_audit_path = (exact_sku_audits[0][0] if exact_sku_audits else raw_audit_cands[0][0])
                raw_audit_sha = _sha256_file(raw_audit_path)
                sku_trace["auditReport"] = raw_audit_path.relative_to(project_root).as_posix()

            av_cands = [
                (vp, vo) for vp, vo in evidence_buckets["audit_verifies"]
                if str(vo.get("skuCode") or "").strip() == sku
                or (raw_audit_sha and str(vo.get("auditReportSha256") or "").strip().lower() == raw_audit_sha)
                or str(vo.get("techPackSha256") or "").strip().lower() == tp_sha
                or _path_matches_sku(vp.relative_to(project_root), sku, skus)
            ]
            if not av_cands:
                errors.append(
                    f"[DELIVERABLE_AUDIT_REPORT_MISSING] 款号 {sku} 缺少严格几何验证报告（docType=jewelry-blender-audit-verification / jewelry-tech-pack-verification）"
                )
            elif raw_audit_sha is not None:
                exact_av = [
                    (vp, vo) for vp, vo in av_cands
                    if str(vo.get("auditReportSha256") or "").strip().lower() == raw_audit_sha
                    and (
                        vo.get("docType") != "jewelry-tech-pack-verification"
                        or str(vo.get("techPackSha256") or "").strip().lower() == tp_sha
                    )
                ]
                if not exact_av:
                    errors.append(
                        f"[DELIVERABLE_AUDIT_REPORT_STALE] 款号 {sku} 几何验证报告的 auditReportSha256/techPackSha256 与当前 audit.json/起版单不匹配或已过期"
                    )
                else:
                    vp, vo = exact_av[0]
                    sku_trace["auditVerifyReport"] = vp.relative_to(project_root).as_posix()
                    v_dt = str(vo.get("docType") or "")
                    v_sku = str(vo.get("skuCode") or "").strip()
                    v_rev = str(vo.get("revision") or "").strip()
                    v_strict = (
                        (vo.get("strictGemClearance") is True and vo.get("strictVolume") is True)
                        if v_dt == "jewelry-blender-audit-verification"
                        else (vo.get("strictMode") is True)
                    )
                    if vo.get("passed") is not True:
                        errors.append(f"[DELIVERABLE_AUDIT_REPORT_FAILED] 款号 {sku} 几何验证报告 {vp.name} 未通过（passed != true）")
                    if not v_strict:
                        errors.append(
                            f"[DELIVERABLE_AUDIT_REPORT_FAILED] 款号 {sku} 几何验证报告 {vp.name} 未开启严格校验标志（须 strictGemClearance+strictVolume 或 strictMode=true）"
                        )
                    if v_sku != sku:
                        errors.append(f"[DELIVERABLE_AUDIT_REPORT_FAILED] 款号 {sku} 几何验证报告 {vp.name} 的 skuCode={v_sku!r} 不一致")
                    if tp_rev and v_rev != tp_rev:
                        errors.append(
                            f"[DELIVERABLE_AUDIT_REPORT_FAILED] 款号 {sku} 几何验证报告 {vp.name} 的 revision={v_rev!r} 与起版单 {tp_rev!r} 不一致"
                        )

            # 2c. Official BOM report (jewelry-bom-report) with safe bomSourcePath resolution
            matched_bom_path: Path | None = None
            matched_bom_src_path: Path | None = None
            matched_bom_item: dict | None = None
            bom_item_cands: list[tuple[Path, dict, dict]] = []
            for bp, bo in evidence_buckets["bom_reports"]:
                if isinstance(bo.get("results"), list):
                    for item in bo["results"]:
                        if isinstance(item, dict) and str(item.get("skuCode") or "").strip() == sku:
                            bom_item_cands.append((bp, bo, item))
                            break
                elif str(bo.get("skuCode") or "").strip() == sku:
                    bom_item_cands.append((bp, bo, bo))
            if not bom_item_cands:
                errors.append(
                    f"[DELIVERABLE_BOM_REPORT_MISSING] 款号 {sku} 缺少正式 BOM 核算报告（docType=jewelry-bom-report，须由 jewelry_weight_bom.py 产出）"
                )
            else:
                proj_resolved = project_root.resolve()
                valid_source_shas = {tp_sha}
                if bom_budget_sha:
                    valid_source_shas.add(bom_budget_sha)
                fresh_bom: list[tuple[Path, dict, dict, Path]] = []
                for bp, bo, bitem in bom_item_cands:
                    b_sha = str(bo.get("bomSourceSha256") or "").strip().lower()
                    if not b_sha or not SHA256_HEX_RE.match(b_sha) or b_sha not in valid_source_shas:
                        continue
                    resolved_src: Path | None = None
                    src_p_raw = str(bo.get("bomSourcePath") or "").strip()
                    if src_p_raw:
                        src_p_cand = Path(src_p_raw)
                        if not src_p_cand.is_absolute():
                            src_p_cand = project_root / src_p_cand
                        if src_p_cand.is_symlink():
                            continue
                        try:
                            src_p_res = src_p_cand.resolve()
                        except OSError:
                            continue
                        in_proj = (src_p_res == proj_resolved or proj_resolved in src_p_res.parents)
                        if src_p_res.is_file():
                            if not in_proj or _sha256_file(src_p_res) != b_sha:
                                continue
                            resolved_src = src_p_res
                        else:
                            # Fallback only to exact SHA-matched canonical in-project source
                            if b_sha == tp_sha:
                                resolved_src = tp_path.resolve()
                            elif bom_budget_sha and b_sha == bom_budget_sha:
                                resolved_src = bom_budget_path.resolve()
                    else:
                        resolved_src = tp_path.resolve() if b_sha == tp_sha else (bom_budget_path.resolve() if (bom_budget_sha and b_sha == bom_budget_sha) else None)
                    if resolved_src is None or not resolved_src.is_file():
                        continue
                    fresh_bom.append((bp, bo, bitem, resolved_src))
                if not fresh_bom:
                    errors.append(
                        f"[DELIVERABLE_BOM_REPORT_STALE] 款号 {sku} 的 BOM 核算报告 bomSourceSha256/bomSourcePath 与当前起版单或 02-product-planning/bom-budget.json 不匹配、越界或已过期"
                    )
                else:
                    bp, bo, bitem, resolved_src = fresh_bom[0]
                    matched_bom_path = bp
                    matched_bom_src_path = resolved_src
                    matched_bom_item = bitem
                    sku_trace["bomReport"] = bp.relative_to(project_root).as_posix()
                    sku_trace["bomSourcePath"] = resolved_src.relative_to(proj_resolved).as_posix()
                    b_rev = str(bitem.get("revision") or bo.get("revision") or "").strip()
                    if bo.get("passed") is not True or bitem.get("passed") is not True or bool(bitem.get("violations")):
                        errors.append(
                            f"[DELIVERABLE_BOM_REPORT_FAILED] 款号 {sku} 的 BOM 核算报告 {bp.name} 未通过（overall={bo.get('passed')}, item={bitem.get('passed')}）"
                        )
                    if tp_rev and b_rev and b_rev != tp_rev:
                        errors.append(
                            f"[DELIVERABLE_BOM_REPORT_FAILED] 款号 {sku} 的 BOM 核算报告 {bp.name} 修订号 {b_rev!r} 与起版单 {tp_rev!r} 不一致"
                        )

            # 2d. Decision 1A + P0-N08 live read-only sibling CLI re-verification (anti-forgery & dual-source BOM reconciliation)
            gate_cmd = ["--tech-pack", str(tp_path), "--production-approval", "--json"]
            if raw_audit_path is not None:
                gate_cmd.extend(["--audit-report", str(raw_audit_path)])
            if as_of_date:
                gate_cmd.extend(["--as-of-date", as_of_date])
            g_rc, g_live, g_raw_err = _run_sibling_json(GATE_SCRIPT, gate_cmd)
            if g_rc != 0 or not isinstance(g_live, dict) or g_live.get("passed") is not True:
                g_detail = "; ".join(str(x) for x in ((g_live or {}).get("errors") or [])[:3]) or g_raw_err
                errors.append(
                    f"[DELIVERABLE_GATE_LIVE_FAILED] 款号 {sku} 起版单实时生产门禁复算未通过（严禁凭 6 裸 true 放行）：{g_detail}"
                )

            if raw_audit_path is not None:
                aud_cmd = [
                    "--verify-tech-pack", str(tp_path),
                    "--strict-audit-flags",
                    "--audit-report", str(raw_audit_path),
                    "--json",
                ]
                if matched_bom_path is not None:
                    aud_cmd.extend(["--bom-report", str(matched_bom_path)])
                a_rc, a_live, a_raw_err = _run_sibling_json(AUDIT_SCRIPT, aud_cmd)
                if a_rc != 0 or not isinstance(a_live, dict) or a_live.get("passed") is not True:
                    a_detail = "; ".join(str(x) for x in ((a_live or {}).get("errors") or [])[:3]) or a_raw_err
                    errors.append(
                        f"[DELIVERABLE_AUDIT_LIVE_FAILED] 款号 {sku} 起版单实时严格几何/审计复算未通过：{a_detail}"
                    )

            # Live Source 1: FACTORY_TECH_PACK.json independent BOM recalculation
            b_rc, b_live, b_raw_err = _run_sibling_json(BOM_SCRIPT, ["--input", str(tp_path), "--json"])
            tp_b_item = _extract_bom_sku_item(b_live, sku)
            tp_b_ok = (
                b_rc == 0
                and isinstance(b_live, dict)
                and b_live.get("passed") is True
                and isinstance(tp_b_item, dict)
                and tp_b_item.get("passed") is True
                and not bool(tp_b_item.get("violations"))
            )
            if not tp_b_ok:
                b_detail = "; ".join(str(x) for x in ((b_live or {}).get("violations") or [])[:3]) or b_raw_err
                errors.append(
                    f"[DELIVERABLE_BOM_LIVE_FAILED] 款号 {sku} 起版单实时 BOM 克重/毛利复算未通过：{b_detail}"
                )

            # Live Source 2: Report-bound bomSourcePath (and 02-product-planning/bom-budget.json if present with this SKU)
            tp_res = tp_path.resolve()
            checked_extra_sources: set[Path] = {tp_res}
            dual_reconciled = False

            def _verify_stored_bom_vs_live(stored_item: dict, live_item: dict, rep_name: str) -> None:
                sb = stored_item.get("bom") if isinstance(stored_item.get("bom"), dict) else {}
                lb = live_item.get("bom") if isinstance(live_item.get("bom"), dict) else {}
                if sb and lb:
                    for fld in ("bomTotal", "retailPrice", "unitNetProfit"):
                        sv = sb.get(fld)
                        lv = lb.get(fld)
                        if isinstance(sv, (int, float)) and isinstance(lv, (int, float)) and _bom_money_diverges(float(sv), float(lv)):
                            errors.append(
                                f"[DELIVERABLE_BOM_REPORT_STALE] 款号 {sku} 存储 BOM 报告 {rep_name} 字段 {fld} ({sv}) 与绑定源实时复算 ({lv}) 不一致"
                            )
                    sgm = sb.get("grossMargin")
                    lgm = lb.get("grossMargin")
                    if isinstance(sgm, (int, float)) and isinstance(lgm, (int, float)) and abs(float(sgm) - float(lgm)) > 0.005:
                        errors.append(
                            f"[DELIVERABLE_BOM_REPORT_STALE] 款号 {sku} 存储 BOM 报告 {rep_name} 毛利率 ({sgm}) 与绑定源实时复算 ({lgm}) 不一致"
                        )

            if matched_bom_src_path is not None:
                if matched_bom_src_path == tp_res:
                    if tp_b_ok and matched_bom_item is not None and matched_bom_path is not None:
                        _verify_stored_bom_vs_live(matched_bom_item, tp_b_item, matched_bom_path.name)
                else:
                    checked_extra_sources.add(matched_bom_src_path)
                    src_rc, src_live, src_err = _run_sibling_json(BOM_SCRIPT, ["--input", str(matched_bom_src_path), "--json"])
                    src_item = _extract_bom_sku_item(src_live, sku)
                    src_ok = (
                        src_rc == 0
                        and isinstance(src_live, dict)
                        and src_live.get("passed") is True
                        and isinstance(src_item, dict)
                        and src_item.get("passed") is True
                        and not bool(src_item.get("violations"))
                    )
                    if not src_ok:
                        src_viols = list((src_live or {}).get("violations") or [])
                        if isinstance(src_item, dict):
                            src_viols.extend(src_item.get("violations") or [])
                        src_detail = "; ".join(str(x) for x in src_viols[:3]) or src_err or f"rc={src_rc}"
                        errors.append(
                            f"[DELIVERABLE_BOM_SOURCE_LIVE_FAILED] 款号 {sku} BOM 报告绑定来源 {matched_bom_src_path.name} 实时复算未通过（阻断亏损预算绕过）：{src_detail}"
                        )
                    else:
                        if matched_bom_item is not None and matched_bom_path is not None:
                            _verify_stored_bom_vs_live(matched_bom_item, src_item, matched_bom_path.name)
                        if tp_b_ok and tp_b_item is not None:
                            dual_reconciled = True
                            errors.extend(_reconcile_live_bom_items(sku, tp_b_item, src_item, matched_bom_src_path.name))

            if bom_budget_path.is_file() and not bom_budget_path.is_symlink():
                bb_res = bom_budget_path.resolve()
                if bb_res not in checked_extra_sources:
                    bb_rc, bb_live, bb_err = _run_sibling_json(BOM_SCRIPT, ["--input", str(bb_res), "--json"])
                    bb_item = _extract_bom_sku_item(bb_live, sku)
                    if bb_item is not None:
                        if bb_rc != 0 or not isinstance(bb_live, dict) or bb_live.get("passed") is not True or bb_item.get("passed") is not True or bool(bb_item.get("violations")):
                            bb_viols = list((bb_live or {}).get("violations") or []) + list(bb_item.get("violations") or [])
                            bb_detail = "; ".join(str(x) for x in bb_viols[:3]) or bb_err or f"rc={bb_rc}"
                            errors.append(
                                f"[DELIVERABLE_BOM_SOURCE_LIVE_FAILED] 款号 {sku} 项目预算文件 bom-budget.json 实时复算未通过：{bb_detail}"
                            )
                        elif tp_b_ok and tp_b_item is not None:
                            dual_reconciled = True
                            errors.extend(_reconcile_live_bom_items(sku, tp_b_item, bb_item, "bom-budget.json"))
            sku_trace["bomDualSourceReconciled"] = dual_reconciled

        factory_trace_summary[sku] = sku_trace

        sku_stls = [s for s in stl_files if _path_matches_sku(s.relative_to(f2_root), sku, skus) and _is_valid_stl(s)]
        if not sku_stls:
            errors.append(
                f"[DELIVERABLE_STL_INVALID] DELIVERABLES/02-给工厂起版包/ 缺少款号 {sku} 的有效非空 .stl 模型（须含有限坐标与非零几何面积）"
            )
        sku_imgs = [im for im in img_files if _path_matches_sku(im.relative_to(f2_root), sku, skus) and _is_valid_image_magic(im)]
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
        errors.append("[DELIVERABLE_VISUALS_INVALID] DELIVERABLES/04-视觉与视频资产包/ 缺少有效图像资产（须为真实可解码 PNG/JPG/WEBP）")

    need_video = bool(eff_switches.get("videoRequired") or eff_switches.get("turntableRequired"))
    mp4s = [f for f in f4_files if f.suffix.lower() == ".mp4"]
    if need_video or mp4s:
        if not mp4s:
            errors.append(
                "[DELIVERABLE_VIDEO_MISSING] 项目已启用 videoRequired/turntableRequired，但 DELIVERABLES/04-视觉与视频资产包/ 缺少 .mp4 终稿视频"
            )
        for movie in mp4s:
            v_rc, v_res = audit_video(movie, expected_duration=None,
                                      require_ffprobe=True,sound_path=project_root/"control/audio"/(_sha256_file(movie)+".json"))
            if v_rc != 0:
                errors.extend(v_res.get("errors") or ["[DELIVERABLE_VIDEO_INVALID] 终稿视频未通过规格核验"])
            if v_res.get("degraded"):
                degraded_reasons.append("ffprobe_video_spec")
            warnings.extend(v_res.get("warnings") or [])

    if eff_switches.get("wearingRequired") and not valid_visuals:
        errors.append("[DELIVERABLE_WEARING_MISSING] 缺佩戴图")
    for image in f4_files:
        if image.suffix.lower() in VALID_IMAGE_EXTS:
            try:
                delivery_pixels(image.read_bytes(),image.name)
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                errors.append(f"[VISUAL_INVALID] {image.name} {exc}")

    # 5. Unconditional anti-contamination check: staging dir / board HTML / manifest MUST NEVER appear inside DELIVERABLES/
    contaminated_paths: list[str] = []
    for dp in sorted(deliv_root.rglob("*")):
        rel_dp = dp.relative_to(deliv_root)
        if BOSS_REVIEW_STAGING_DIR in rel_dp.parts or dp.name in (BOSS_REVIEW_HTML_NAME, BOSS_REVIEW_MANIFEST_NAME):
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
        staging_files = _scan_boss_review_staging(project_root, include_hidden=True)

    return {
        "passed": len(errors) == 0,
        "formal": True,
        "degraded": len(degraded_reasons) > 0,
        "degradedReasons": degraded_reasons,
        "pptSetMode": ppt_set,
        "pptSetMatched": ppt_set_matched,
        "pptTrace": ppt_trace_summary,
        "factoryTrace": factory_trace_summary,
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

    brief = project_root / "COLLECTION_BRIEF.md"
    if brief.exists() and set(extract_skus_from_brief(brief, project_root)) != {p.name for p in sku_dirs}:
        errors.append("[DESIGN_SKU_SET] 款号全集不符")
    for sdir in sku_dirs:
        c_dir = sdir / "concept_renders"
        t_dir = sdir / "tech_drawings"
        c_files = [f for f in c_dir.rglob("*") if f.is_file() and f.suffix.lower() in VALID_MEDIA_EXTS and f.stat().st_size > 0] if c_dir.is_dir() else []
        t_files = [f for f in t_dir.rglob("*") if f.is_file() and f.suffix.lower() in VALID_MEDIA_EXTS and f.stat().st_size > 0] if t_dir.is_dir() else []
        for image in c_files + t_files:
            if image.is_symlink() or not _validate_image_file_and_wh(image)[0]:
                errors.append(f"[DESIGN_IMAGE_INVALID] {image.name}")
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
    sound_path=None, sound_hash=None, sound_context=None,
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
        ffprobe_bin, "-v", "error", "-protocol_whitelist", "file", "-print_format", "json",
        "-show_format", "-show_streams", "-show_chapters", str(video_path),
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

    if len(info.get("streams",[]))!=2 or info.get("chapters") or vstreams[0].get("disposition",{}).get("attached_pic"):
        errors.append("[VIDEO_EXTRA_TRACK] 仅允许单一视频轨及完整混音")
    for entry in [info.get("format",{}), *info["streams"]]:
        if set(entry.get("tags",{})) - {"major_brand","minor_version","compatible_brands","encoder","language","handler_name","vendor_id","creation_time","timecode"}:
            errors.append("[VIDEO_METADATA] 未批准的媒体标签")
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

    mix=None
    try:
        from v2.common import parse,read,digest,need
        from v2.motion import check_mix
        sheet=sound_path or video_path.with_suffix(".audio.json")
        raw=read(sheet)
        need(sound_hash is None or digest(raw)==sound_hash,"声音工单漂移")
        order=parse(raw)
        if sound_context:
            need(all(order[k]==v for k,v in sound_context.items()),"声音工单错款或错版")
        if expected_duration is None:
            expected_duration=order.get("durationSec",15)
            need(type(expected_duration) is int and expected_duration in (15,30),"片长须按工单核定")
        mix=check_mix(video_path,info["streams"],duration,fps,order,sheet.parent)
    except (ValueError,KeyError,IndexError,OSError,AttributeError,TypeError,ArithmeticError,subprocess.SubprocessError) as exc:
        errors.append("[VIDEO_AUDIO] "+str(exc))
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
    if expected_duration is not None and abs(duration - expected_duration) > duration_tol:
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
        "mix": mix,
        "errors": errors,
        "warnings": warnings,
    }


_PNG_ALLOWED_BIT_DEPTHS: dict[int, tuple[int, ...]] = {
    0: (1, 2, 4, 8, 16),
    2: (8, 16),
    3: (1, 2, 4, 8),
    4: (8, 16),
    6: (8, 16),
}
_PNG_CHANNELS: dict[int, int] = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PNG_ADAM7_PASSES: tuple[tuple[int, int, int, int], ...] = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)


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


def _unfilter_png_scanline(raw_row: bytearray, prev_row: bytearray, filter_bpp: int, path: Path | str) -> bytearray:
    ftype = raw_row[0]
    cur = bytearray(raw_row[1:])
    stride = len(cur)
    if ftype == 0:
        return cur
    if ftype == 1:
        for i in range(filter_bpp, stride):
            cur[i] = (cur[i] + cur[i - filter_bpp]) & 0xFF
        return cur
    if ftype == 2:
        for i in range(stride):
            cur[i] = (cur[i] + prev_row[i]) & 0xFF
        return cur
    if ftype == 3:
        for i in range(stride):
            left = cur[i - filter_bpp] if i >= filter_bpp else 0
            cur[i] = (cur[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        return cur
    if ftype == 4:
        for i in range(stride):
            left = cur[i - filter_bpp] if i >= filter_bpp else 0
            up = prev_row[i]
            ul = prev_row[i - filter_bpp] if i >= filter_bpp else 0
            cur[i] = (cur[i] + _paeth_predictor(left, up, ul)) & 0xFF
        return cur
    raise ValueError(f"不支持的 PNG 行滤波器类型 {ftype}：{path}")


def _validate_png_palette_indices(row: bytearray, width: int, bit_depth: int, plte_entries: int, path: Path | str) -> None:
    if bit_depth == 8:
        for i in range(width):
            if row[i] >= plte_entries:
                raise ValueError(f"PNG 调色板像素索引越界（idx={row[i]} >= {plte_entries}）：{path}")
        return
    if bit_depth == 4:
        px = 0
        for b in row:
            if px < width:
                v = (b >> 4) & 0x0F
                if v >= plte_entries:
                    raise ValueError(f"PNG 调色板像素索引越界（idx={v} >= {plte_entries}）：{path}")
                px += 1
            if px < width:
                v = b & 0x0F
                if v >= plte_entries:
                    raise ValueError(f"PNG 调色板像素索引越界（idx={v} >= {plte_entries}）：{path}")
                px += 1
        return
    if bit_depth == 2:
        px = 0
        for b in row:
            for shift in (6, 4, 2, 0):
                if px >= width:
                    return
                v = (b >> shift) & 0x03
                if v >= plte_entries:
                    raise ValueError(f"PNG 调色板像素索引越界（idx={v} >= {plte_entries}）：{path}")
                px += 1
        return
    if bit_depth == 1:
        px = 0
        for b in row:
            for shift in (7, 6, 5, 4, 3, 2, 1, 0):
                if px >= width:
                    return
                v = (b >> shift) & 0x01
                if v >= plte_entries:
                    raise ValueError(f"PNG 调色板像素索引越界（idx={v} >= {plte_entries}）：{path}")
                px += 1
        return
    raise ValueError(f"不支持的调色板位深 {bit_depth}：{path}")


class PngRgbaStream:
    """Pure Python stdlib strict RFC 2083 PNG validator & streaming 8-bit RGBA row decoder.
    `verify_full()` validates every RFC 2083 legal (color_type, bit_depth), PLTE bounds, contiguous IDAT,
    zero-length IEND with no trailing bytes, bounded streaming zlib EOF, and full scanline unfiltering
    (interlace=0 and Adam7 interlace=1).
    `iter_rows_rgba()` preserves the 8-bit non-interlaced grayscale/RGB/RGBA constraint for `audit_hard_mask()`.
    Supports both Path and raw bytes input.
    """

    def __init__(self, source: Path | bytes, label: str | None = None):
        self._raw_bytes: bytes | None = source if isinstance(source, (bytes, bytearray)) else None
        self.path: Path | str = label if label is not None else (source if isinstance(source, Path) else "<png-bytes>")
        self.width = 0
        self.height = 0
        self.bit_depth = 0
        self.color_type = 0
        self.compression_method = 0
        self.filter_method = 0
        self.interlace = 0
        self.plte_entries = 0
        self.bits_per_pixel = 0
        self.filter_bpp = 0
        self.bpp = 0
        self.stride = 0
        self.has_alpha = False
        self._idat_spans: list[tuple[int, int]] = []
        self._parse_chunks()

    def _open_stream(self):
        if self._raw_bytes is not None:
            return io.BytesIO(self._raw_bytes)
        assert isinstance(self.path, Path)
        return self.path.open("rb")

    def _parse_chunks(self) -> None:
        if self._raw_bytes is not None:
            file_size = len(self._raw_bytes)
        else:
            assert isinstance(self.path, Path)
            file_size = self.path.stat().st_size
        if file_size < 33:
            raise ValueError(f"非标准 PNG 文件（长度过短）：{self.path}")
        saw_ihdr = False
        saw_iend = False
        saw_plte = False
        idat_state = 0  # 0=before IDAT, 1=in contiguous IDAT run, 2=after IDAT run
        end_pos = 0
        with self._open_stream() as fh:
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
                if length > 0x7FFFFFFF or length > MAX_PNG_CHUNK_BYTES:
                    raise ValueError(f"PNG chunk 尺寸超上限 ({length}B)：{self.path}")
                if not ctype.isalpha():
                    raise ValueError(f"PNG chunk 类型名非法（须为 4 字节纯 ASCII 字母，当前 {ctype!r}）：{self.path}")
                if not (ctype[0] & 0x20) and ctype not in (b"IHDR", b"PLTE", b"IDAT", b"IEND"):
                    raise ValueError(f"PNG 含未知关键块（critical chunk {ctype.decode('ascii')}）：{self.path}")
                data_pos = fh.tell()
                if data_pos + length + 4 > file_size:
                    raise ValueError(f"PNG chunk 长度越界截断 ({ctype!r}, len={length})：{self.path}")
                crc_calc = zlib.crc32(ctype)
                if not saw_ihdr:
                    if ctype != b"IHDR":
                        raise ValueError(f"PNG 首块必须为 IHDR：{self.path}")
                    if length != 13:
                        raise ValueError(f"PNG IHDR 长度必须严格为 13（当前 {length}）：{self.path}")
                    payload = fh.read(13)
                    crc_calc = zlib.crc32(payload, crc_calc)
                    (
                        self.width,
                        self.height,
                        self.bit_depth,
                        self.color_type,
                        self.compression_method,
                        self.filter_method,
                        self.interlace,
                    ) = struct.unpack(">IIBBBBB", payload)
                    saw_ihdr = True
                else:
                    if ctype == b"IHDR":
                        raise ValueError(f"PNG 含重复 IHDR：{self.path}")
                    if ctype == b"IDAT":
                        if idat_state == 2:
                            raise ValueError(f"PNG IDAT 块必须连续（禁止中间插入其他块）：{self.path}")
                        idat_state = 1
                        self._idat_spans.append((data_pos, length))
                    else:
                        if idat_state == 1:
                            idat_state = 2
                        if ctype == b"PLTE":
                            if saw_plte:
                                raise ValueError(f"PNG 含重复 PLTE：{self.path}")
                            if idat_state != 0:
                                raise ValueError(f"PNG PLTE 必须位于首个 IDAT 之前：{self.path}")
                            if self.color_type in (0, 4):
                                raise ValueError(f"PNG 灰度类型 color_type={self.color_type} 禁止包含 PLTE：{self.path}")
                            if length < 3 or length > 768 or (length % 3) != 0:
                                raise ValueError(f"PNG PLTE 长度非法（须为 3..768 且为 3 的倍数，当前 {length}）：{self.path}")
                            self.plte_entries = length // 3
                            saw_plte = True
                        elif ctype == b"IEND":
                            if length != 0:
                                raise ValueError(f"PNG IEND 长度必须为 0（当前 {length}）：{self.path}")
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
                end_pos = fh.tell()
                if ctype == b"IEND":
                    saw_iend = True
                    if end_pos != file_size:
                        raise ValueError(f"PNG IEND 后存在 {file_size - end_pos} 字节多余尾数据：{self.path}")
                    break

        if not saw_ihdr or not saw_iend or not self._idat_spans:
            raise ValueError(f"PNG 缺少必要块（IHDR/IDAT/IEND）：{self.path}")
        if end_pos != file_size:
            raise ValueError(f"PNG 文件尾存在未消费多余字节：{self.path}")
        if self.width <= 0 or self.height <= 0 or self.width > MAX_PNG_DIM or self.height > MAX_PNG_DIM:
            raise ValueError(f"PNG 尺寸非法或超上限 ({self.width}x{self.height})：{self.path}")
        if self.width * self.height > MAX_PNG_PIXELS:
            raise ValueError(f"PNG 总像素超上限 ({self.width}x{self.height})：{self.path}")
        if self.compression_method != 0:
            raise ValueError(f"PNG IHDR compression_method 非法（须为 0，当前 {self.compression_method}）：{self.path}")
        if self.filter_method != 0:
            raise ValueError(f"PNG IHDR filter_method 非法（须为 0，当前 {self.filter_method}）：{self.path}")
        if self.interlace not in (0, 1):
            raise ValueError(f"PNG IHDR interlace_method 非法（须为 0 或 1，当前 {self.interlace}）：{self.path}")
        if self.color_type not in _PNG_ALLOWED_BIT_DEPTHS or self.bit_depth not in _PNG_ALLOWED_BIT_DEPTHS[self.color_type]:
            raise ValueError(
                f"PNG IHDR (color_type={self.color_type}, bit_depth={self.bit_depth}) 不符合 RFC 2083 规范：{self.path}"
            )
        if self.color_type == 3:
            if not saw_plte:
                raise ValueError(f"PNG 索引色图像（color_type=3）缺少必需的 PLTE 调色板块：{self.path}")
            if self.plte_entries > (1 << self.bit_depth):
                raise ValueError(
                    f"PNG PLTE 条目数 {self.plte_entries} 超过位深 {self.bit_depth} 上限：{self.path}"
                )

        self.bits_per_pixel = _PNG_CHANNELS[self.color_type] * self.bit_depth
        self.filter_bpp = max(1, (self.bits_per_pixel + 7) // 8)
        self.has_alpha = self.color_type in (4, 6)
        if self.bit_depth == 8 and self.interlace == 0 and self.color_type in (0, 2, 4, 6):
            self.bpp = _PNG_CHANNELS[self.color_type]
            self.stride = self.width * self.bpp

    def verify_full(self) -> None:
        """Strictly decode every RFC 2083 scanline (interlace=0 or Adam7 interlace=1),
        unfilter every row, validate palette indices for color_type=3, and enforce zlib EOF integrity.
        """
        if self.interlace == 0:
            passes = [(self.width, self.height)]
        else:
            passes = []
            for x0, y0, dx, dy in _PNG_ADAM7_PASSES:
                pw = (self.width - x0 + dx - 1) // dx if self.width > x0 else 0
                ph = (self.height - y0 + dy - 1) // dy if self.height > y0 else 0
                if pw > 0 and ph > 0:
                    passes.append((pw, ph))

        pass_idx = 0
        row_in_pass = 0
        cur_pw, cur_ph = passes[0]
        cur_row_data_len = (cur_pw * self.bits_per_pixel + 7) // 8
        cur_scanline_len = 1 + cur_row_data_len
        prev_row = bytearray(cur_row_data_len)
        done_passes = False
        filter_bpp = self.filter_bpp

        def _consume_buf(buf: bytearray) -> None:
            nonlocal pass_idx, row_in_pass, cur_pw, cur_ph, cur_row_data_len, cur_scanline_len, prev_row, done_passes
            while not done_passes and len(buf) >= cur_scanline_len:
                raw_row = buf[:cur_scanline_len]
                del buf[:cur_scanline_len]
                unfiltered = _unfilter_png_scanline(raw_row, prev_row, filter_bpp, self.path)
                if self.color_type == 3:
                    _validate_png_palette_indices(unfiltered, cur_pw, self.bit_depth, self.plte_entries, self.path)
                prev_row = unfiltered
                row_in_pass += 1
                if row_in_pass == cur_ph:
                    pass_idx += 1
                    row_in_pass = 0
                    if pass_idx == len(passes):
                        done_passes = True
                        break
                    cur_pw, cur_ph = passes[pass_idx]
                    cur_row_data_len = (cur_pw * self.bits_per_pixel + 7) // 8
                    cur_scanline_len = 1 + cur_row_data_len
                    prev_row = bytearray(cur_row_data_len)
            if done_passes and len(buf) > 0:
                raise ValueError(f"PNG IDAT 解压字节超出预期（多出像素数据）：{self.path}")

        decomp = zlib.decompressobj()
        buf = bytearray()
        with self._open_stream() as fh:
            for span_idx, (offset, length) in enumerate(self._idat_spans):
                if decomp.eof and length > 0:
                    raise ValueError(f"PNG IDAT 在 zlib 结束标记后含多余压缩块：{self.path}")
                fh.seek(offset)
                rem = length
                while rem > 0 or decomp.unconsumed_tail:
                    if decomp.eof:
                        raise ValueError(f"PNG IDAT 在 zlib 结束标记后含多余压缩尾数据：{self.path}")
                    if decomp.unconsumed_tail:
                        chunk_in = decomp.unconsumed_tail
                    else:
                        chunk_in = fh.read(min(rem, 16384))
                        rem -= len(chunk_in)
                    need = 1 if done_passes else max(1, cur_scanline_len - len(buf))
                    try:
                        piece = decomp.decompress(chunk_in, need)
                    except zlib.error as exc:
                        raise ValueError(f"PNG IDAT zlib 解压失败：{exc} ({self.path})") from exc
                    if piece:
                        if done_passes:
                            raise ValueError(f"PNG IDAT 解压字节超出预期（多出像素行）：{self.path}")
                        buf.extend(piece)
                        _consume_buf(buf)
                    if decomp.eof:
                        if decomp.unused_data or decomp.unconsumed_tail or rem > 0:
                            raise ValueError(f"PNG IDAT zlib 流结束后存在多余尾数据：{self.path}")
                        for _, next_len in self._idat_spans[span_idx + 1 :]:
                            if next_len > 0:
                                raise ValueError(f"PNG IDAT zlib 流结束后存在多余 IDAT 尾块：{self.path}")
                        break
            try:
                while not decomp.eof:
                    need = 1 if done_passes else max(1, cur_scanline_len - len(buf))
                    tail = decomp.flush(need)
                    if not tail:
                        break
                    if done_passes:
                        raise ValueError(f"PNG IDAT 解压尾部超出预期：{self.path}")
                    buf.extend(tail)
                    _consume_buf(buf)
                extra_tail = decomp.flush(1)
                if extra_tail:
                    raise ValueError(f"PNG IDAT 解压尾部超出预期：{self.path}")
            except zlib.error as exc:
                raise ValueError(f"PNG IDAT zlib 尾部 flush 失败：{exc} ({self.path})") from exc

        if not done_passes or len(buf) != 0 or not decomp.eof or bool(decomp.unconsumed_tail) or bool(decomp.unused_data):
            raise ValueError(
                f"PNG IDAT 解压完整性校验失败（done_passes={done_passes}, 残留 {len(buf)}B, "
                f"eof={decomp.eof}, unused={len(decomp.unused_data)}B）：{self.path}"
            )

    def iter_rows_rgba(self):
        """Yield one decoded RGBA bytearray(width * 4) per scanline using bounded streaming zlib.
        Strictly enforces 8-bit non-interlaced grayscale/RGB/RGBA for `audit_hard_mask()` pixel comparison.
        """
        if self.bit_depth != 8 or self.interlace != 0 or self.color_type not in (0, 2, 4, 6):
            raise ValueError(
                f"仅支持 8-bit 非隔行灰度/灰+透明/RGB/RGBA PNG 进行逐像素 Hard Mask 对比"
                f"（当前 color_type={self.color_type}, bit_depth={self.bit_depth}, interlace={self.interlace}）：{self.path}"
            )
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
            cur = _unfilter_png_scanline(raw_row, prev_row, bpp, self.path)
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

        with self._open_stream() as fh:
            for span_idx, (offset, length) in enumerate(self._idat_spans):
                if decomp.eof and length > 0:
                    raise ValueError(f"PNG IDAT 在 zlib 结束标记后含多余压缩块：{self.path}")
                fh.seek(offset)
                rem = length
                while rem > 0 or decomp.unconsumed_tail:
                    if decomp.eof:
                        raise ValueError(f"PNG IDAT 在 zlib 结束标记后含多余压缩尾数据：{self.path}")
                    if decomp.unconsumed_tail:
                        chunk_in = decomp.unconsumed_tail
                    else:
                        chunk_in = fh.read(min(rem, 16384))
                        rem -= len(chunk_in)
                    need = 1 if rows_yielded >= self.height else max(1, row_bytes_need - len(buf))
                    try:
                        piece = decomp.decompress(chunk_in, need)
                    except zlib.error as exc:
                        raise ValueError(f"PNG IDAT zlib 解压失败：{exc} ({self.path})") from exc
                    if piece:
                        if rows_yielded >= self.height:
                            raise ValueError(f"PNG IDAT 解压字节超出预期（多出像素行）：{self.path}")
                        buf.extend(piece)
                    while len(buf) >= row_bytes_need:
                        if rows_yielded >= self.height:
                            raise ValueError(f"PNG IDAT 解压字节超出预期（多出像素行）：{self.path}")
                        raw_r = buf[:row_bytes_need]
                        del buf[:row_bytes_need]
                        rows_yielded += 1
                        yield _unfilter_and_to_rgba(raw_r)
                    if decomp.eof:
                        if decomp.unused_data or decomp.unconsumed_tail or rem > 0:
                            raise ValueError(f"PNG IDAT zlib 流结束后存在多余尾数据：{self.path}")
                        for _, next_len in self._idat_spans[span_idx + 1 :]:
                            if next_len > 0:
                                raise ValueError(f"PNG IDAT zlib 流结束后存在多余 IDAT 尾块：{self.path}")
                        break
            try:
                tail = decomp.flush(1 if rows_yielded >= self.height else row_bytes_need + 1)
            except zlib.error as exc:
                raise ValueError(f"PNG IDAT zlib 尾部 flush 失败：{exc} ({self.path})") from exc
            if tail:
                if rows_yielded >= self.height:
                    raise ValueError(f"PNG IDAT 解压尾部超出预期：{self.path}")
                buf.extend(tail)
                while len(buf) >= row_bytes_need:
                    if rows_yielded >= self.height:
                        raise ValueError(f"PNG IDAT 解压尾部超出预期：{self.path}")
                    raw_r = buf[:row_bytes_need]
                    del buf[:row_bytes_need]
                    rows_yielded += 1
                    yield _unfilter_and_to_rgba(raw_r)

        if rows_yielded != self.height or len(buf) != 0 or not decomp.eof or bool(decomp.unconsumed_tail) or bool(decomp.unused_data):
            raise ValueError(
                f"PNG IDAT 解压完整性校验失败（已读 {rows_yielded}/{self.height} 行, 残留 {len(buf)}B, "
                f"eof={decomp.eof}, unused={len(decomp.unused_data)}B）：{self.path}"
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

    # P0-R09: explicitly consume all 3 PNG streams to completion (forbid early zip() exit skipping tail EOF checks)
    s_it = s_stream.iter_rows_rgba()
    m_it = m_stream.iter_rows_rgba()
    g_it = g_stream.iter_rows_rgba()
    try:
        for y in range(sh):
            try:
                s_row = next(s_it)
            except StopIteration as exc:
                raise ValueError(f"source PNG 在第 {y}/{sh} 行提前结束：{source_path}") from exc
            try:
                m_row = next(m_it)
            except StopIteration as exc:
                raise ValueError(f"mask PNG 在第 {y}/{sh} 行提前结束：{mask_path}") from exc
            try:
                g_row = next(g_it)
            except StopIteration as exc:
                raise ValueError(f"generated PNG 在第 {y}/{sh} 行提前结束：{generated_path}") from exc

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

        # Force-drain all 3 generators so post-yield flush()/eof/unused_data checks run for every stream
        for lbl, it_obj, p_obj in (("source", s_it, source_path), ("mask", m_it, mask_path), ("generated", g_it, generated_path)):
            try:
                next(it_obj)
            except StopIteration:
                continue
            raise ValueError(f"{lbl} PNG 含超出声明高度 {sh} 的多余像素行：{p_obj}")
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
    strict_spec: bool = False,
    expected_sku: str | None = None,
    project_root: Path | None = None,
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
    if expected_sku and tp_sku and expected_sku.strip() != tp_sku:
        errors.append(f"[RATIO_SPEC_SKU_MISMATCH] 任务 skuCode={expected_sku.strip()} 与起版单 {tp_sku} 不一致")

    if ratio_spec_path is not None:
        if not ratio_spec_path.is_file():
            return {"passed": False, "errors": [f"[RATIO_SPEC_MISSING] 比例标注文件不存在：{ratio_spec_path}"], "warnings": warnings}
        spec = json.loads(ratio_spec_path.read_text(encoding="utf-8"))
        if not isinstance(spec, dict):
            return {"passed": False, "errors": ["[RATIO_SPEC_INVALID] ratio-spec 顶层必须为 JSON 对象"], "warnings": warnings}
        spec_sku = str(spec.get("skuCode") or "").strip()
        if strict_spec and not spec_sku:
            errors.append("[RATIO_SPEC_SKU_MISSING] 严格比例核验要求 ratio-spec.json 必须提供 skuCode")
        if spec_sku and tp_sku and spec_sku != tp_sku:
            errors.append(f"[RATIO_SPEC_SKU_MISMATCH] ratio-spec skuCode={spec_sku} 与起版单 {tp_sku} 不一致")
        if spec_sku and expected_sku and spec_sku != expected_sku.strip():
            errors.append(f"[RATIO_SPEC_SKU_MISMATCH] ratio-spec skuCode={spec_sku} 与任务 skuCode={expected_sku.strip()} 不一致")

        if spec.get("anatomyRef"):
            eff_anatomy = str(spec["anatomyRef"]).strip()
        if spec.get("refMm") is not None:
            eff_ref_mm = _require_pos_finite(spec["refMm"], "ratioSpec.refMm", errors)
        raw_axis = spec.get("projectionAxis") or spec.get("axis")
        if raw_axis:
            eff_axis = str(raw_axis).strip().lower()
        elif strict_spec:
            errors.append("[RATIO_SPEC_AXIS_MISSING] 严格比例核验要求 ratio-spec.json 必须声明 projectionAxis（L/W/H/max/min）")

        spec_ratio = None
        if spec.get("measuredRatio") is not None:
            spec_ratio = _require_pos_finite(spec["measuredRatio"], "ratioSpec.measuredRatio", errors, code="MEASURED_RATIO_INVALID")
        px_ratio = None
        p_px: float | None = None
        r_px: float | None = None
        has_prod_px = spec.get("measuredProductPx") is not None
        has_ref_px = spec.get("measuredRefPx") is not None
        if strict_spec and (not has_prod_px or not has_ref_px):
            errors.append("[RATIO_SPEC_PIXELS_MISSING] 严格比例核验要求 ratio-spec.json 必须同时提供 measuredProductPx 与 measuredRefPx 以便复算")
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
        elif px_ratio is not None:
            eff_measured = px_ratio
        elif spec_ratio is not None and not strict_spec:
            eff_measured = spec_ratio

        # P0-N06 & Decision 3A: unconditionally decode image BEFORE SHA-256 / pixel checks
        expected_sha = str(spec.get("imageSha256") or "").strip().lower()
        img_candidate = ratio_image_path
        if img_candidate is None and spec.get("imagePath"):
            if project_root is not None:
                img_candidate = _resolve_job_path(
                    project_root,
                    ratio_spec_path.parent,
                    spec["imagePath"],
                    errors=errors,
                    label="ratioSpec.imagePath",
                )
            else:
                p_raw = Path(str(spec["imagePath"]))
                img_candidate = p_raw if p_raw.is_absolute() else (ratio_spec_path.parent / p_raw)

        if strict_spec and (not expected_sha or not SHA256_HEX_RE.match(expected_sha)):
            errors.append("[RATIO_SPEC_IMAGE_HASH_MISSING] 严格比例核验要求 ratio-spec.json 必须提供合法 64 位十六进制 imageSha256")

        if img_candidate is None:
            if strict_spec or expected_sha:
                errors.append("[RATIO_SPEC_IMAGE_MISSING] 严格比例核验缺少关联成图以验证图像有效性与 imageSha256")
        else:
            if not img_candidate.is_file():
                errors.append(f"[RATIO_SPEC_IMAGE_MISSING] ratio-spec 关联图片不存在：{img_candidate}")
            else:
                ok_img, img_wh, img_reason = _validate_image_file_and_wh(img_candidate)
                if not ok_img or img_wh is None:
                    errors.append(
                        f"[RATIO_SPEC_IMAGE_INVALID] ratio-spec 关联图片非真实可解码图像（禁止 1 字节或损坏假图）：{img_reason}"
                    )
                elif strict_spec and p_px is not None and r_px is not None:
                    diag = math.hypot(img_wh[0], img_wh[1])
                    if p_px > diag + 1e-6 or r_px > diag + 1e-6:
                        errors.append(
                            f"[RATIO_SPEC_PIXEL_OUT_OF_BOUNDS] ratio-spec 像素量测（product={p_px:.1f}px, ref={r_px:.1f}px）"
                            f"超过成图真实对角线 {diag:.1f}px（{img_wh[0]}x{img_wh[1]}）"
                        )
                if expected_sha and SHA256_HEX_RE.match(expected_sha):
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


def _path_has_symlink_within(root_resolved: Path, target_unres: Path) -> bool:
    """Return True if target_unres or any ancestor inside root_resolved is a symlink."""
    cur = target_unres
    while True:
        if cur.is_symlink():
            return True
        if cur == root_resolved or cur.parent == cur:
            break
        try:
            if not cur.is_relative_to(root_resolved):
                break
        except ValueError:
            break
        cur = cur.parent
    return False


def _resolve_job_path(
    project_root: Path,
    job_dir: Path,
    raw_path: object,
    errors: list[str] | None = None,
    label: str = "jobPath",
) -> Path | None:
    """Resolve job-referenced paths with strict project-root boundary & symlink protection (P1-R07)."""
    if not raw_path:
        return None
    s_raw = str(raw_path).strip()
    if not s_raw or "\x00" in s_raw:
        if errors is not None:
            errors.append(f"[JOB_PATH_TRAVERSAL] {label} 路径非法：{raw_path!r}")
        return None
    root_resolved = project_root.resolve()
    p = Path(s_raw)
    candidates: list[Path]
    if p.is_absolute():
        candidates = [p]
    else:
        cand_job = job_dir / p
        cand_root = root_resolved / p
        candidates = [cand_job, cand_root] if (cand_job.exists() or cand_job.is_symlink()) else [cand_root, cand_job]

    for cand in candidates:
        if cand.is_symlink() or _path_has_symlink_within(root_resolved, cand):
            if errors is not None:
                errors.append(f"[JOB_SYMLINK_FORBIDDEN] {label} 禁止使用符号链接路径：{s_raw}")
            return None
        try:
            resolved = cand.resolve()
        except OSError as exc:
            if errors is not None:
                errors.append(f"[JOB_PATH_TRAVERSAL] {label} 路径解析失败（{s_raw}）：{exc}")
            return None
        if resolved == root_resolved or not resolved.is_relative_to(root_resolved):
            if errors is not None:
                errors.append(f"[JOB_PATH_TRAVERSAL] {label} 禁止越界访问项目根目录之外的文件：{s_raw}")
            return None
        if resolved.exists():
            return resolved

    # Return in-bound non-existent primary candidate so caller reports normal missing-file error
    primary = candidates[0]
    try:
        res0 = primary.resolve()
    except OSError:
        return None
    if res0 == root_resolved or not res0.is_relative_to(root_resolved):
        if errors is not None:
            errors.append(f"[JOB_PATH_TRAVERSAL] {label} 禁止越界访问项目根目录之外的文件：{s_raw}")
        return None
    return res0


def _find_returned_media(job_dir: Path, job: dict, project_root: Path, errors: list[str] | None = None) -> Path | None:
    root_resolved = project_root.resolve()
    explicit_raw = job.get("returnedImage") or job.get("returnedAsset")
    if explicit_raw:
        explicit = _resolve_job_path(project_root, job_dir, explicit_raw, errors=errors, label="returnedAsset")
        if explicit is not None and explicit.is_file() and explicit.stat().st_size > 0:
            return explicit
        return None
    ret_dir = job_dir / "03-人工回传"
    if ret_dir.is_symlink() or _path_has_symlink_within(root_resolved, ret_dir):
        if errors is not None:
            errors.append(f"[JOB_SYMLINK_FORBIDDEN] 03-人工回传 目录禁止为符号链接：{ret_dir}")
        return None
    if ret_dir.is_dir():
        cands: list[Path] = []
        for f in sorted(ret_dir.iterdir()):
            if f.name.startswith("."):
                continue
            if f.is_symlink():
                if errors is not None:
                    errors.append(f"[JOB_SYMLINK_FORBIDDEN] 03-人工回传 内禁止符号链接：{f.name}")
                return None
            if f.is_file() and f.stat().st_size > 0 and f.suffix.lower() in (VALID_IMAGE_EXTS | {".mp4"}):
                cands.append(f)
        if cands:
            return cands[0]
    return None


def _evaluate_human_review(
    job: dict,
    returned_asset: Path,
    ref_day: date,
) -> tuple[str, list[str], list[str]]:
    """Evaluate humanReview binding per Decision 3A:
    - Returns ('APPROVED', [], []) only when approved=true, valid reviewer, valid non-future reviewedDate,
      matching returnedAssetSha256 & matching job version.
    - Returns ('MISMATCH', errors, []) when supplied SHA-256 or version explicitly conflicts with current asset/job
      (immediate AUDIT_FAILED even in routine scan).
    - Returns ('INCOMPLETE', [], warnings) when approved=true is missing date/future-date/SHA-256/version
      (cannot enter APPROVED -> falls back to REVIEW_REQUIRED & sets deliveryReady=false).
    - Returns ('NOT_APPROVED', [], []) when humanReview is absent or approved != true.
    """
    hr = job.get("humanReview")
    if not isinstance(hr, dict) or hr.get("approved") is not True:
        return "NOT_APPROVED", [], []

    mismatch_errs: list[str] = []
    incomplete_reasons: list[str] = []

    reviewer = str(hr.get("reviewer") or "").strip()
    if not reviewer or reviewer.upper() in ("TBD", "TODO", "N/A", "待签", "待填"):
        incomplete_reasons.append("缺少有效签字人 reviewer")

    rdate = str(hr.get("reviewedDate") or "").strip()
    if not rdate or "YYYY-MM-DD" in rdate:
        incomplete_reasons.append("缺少合法签字日期 reviewedDate")
    else:
        try:
            rd = date.fromisoformat(rdate)
            if rd > ref_day:
                incomplete_reasons.append(f"签字日期 {rdate} 晚于评估日 {ref_day.isoformat()}（禁止未来日期）")
        except ValueError:
            incomplete_reasons.append(f"签字日期格式非法（{rdate}）")

    actual_sha = hashlib.sha256(returned_asset.read_bytes()).hexdigest().lower()
    raw_hr_sha = str(hr.get("returnedAssetSha256") or hr.get("assetSha256") or "").strip().lower()
    if not raw_hr_sha:
        incomplete_reasons.append("缺少回传文件绑定摘要 humanReview.returnedAssetSha256")
    elif not SHA256_HEX_RE.match(raw_hr_sha):
        mismatch_errs.append(f"[JOB_REVIEW_BINDING_MISMATCH] humanReview.returnedAssetSha256 格式非法：{raw_hr_sha!r}")
    elif raw_hr_sha != actual_sha:
        mismatch_errs.append(
            f"[JOB_REVIEW_BINDING_MISMATCH] 回传文件 SHA-256 与人审批准摘要冲突（批准 {raw_hr_sha[:12]}...，当前 {actual_sha[:12]}...，疑似批准后替换文件）"
        )

    job_ver = str(job.get("version") or job.get("revision") or job.get("jobVersion") or "").strip()
    hr_ver = str(hr.get("jobVersion") or hr.get("approvedVersion") or hr.get("revision") or hr.get("version") or "").strip()
    if not job_ver or not hr_ver:
        incomplete_reasons.append("缺少任务版本绑定（需同时声明 job.version 与 humanReview.jobVersion）")
    elif hr_ver != job_ver:
        mismatch_errs.append(
            f"[JOB_REVIEW_BINDING_MISMATCH] 人审批准版本 {hr_ver!r} 与当前任务版本 {job_ver!r} 冲突（任务升版后须重新人审）"
        )

    if mismatch_errs:
        return "MISMATCH", mismatch_errs, []
    if incomplete_reasons:
        return (
            "INCOMPLETE",
            [],
            [f"[JOB_REVIEW_BINDING_INCOMPLETE_WARN] 人审批准信息不完整，禁入 APPROVED（{'；'.join(incomplete_reasons)}）"],
        )
    return "APPROVED", [], []


def scan_manual_jobs(
    project_root: Path,
    require_all_approved: bool = False,
    no_run_audit: bool = False,
    write_job_audits: bool = True,
    as_of_date: str | None = None,
) -> dict:
    """Scan zero-API manual image-gen job packs under stage asset subdirs and evaluate strict 6-state machine."""
    ref_day = date.fromisoformat(as_of_date) if as_of_date else date.today()
    root_resolved = project_root.resolve()
    job_files: list[Path] = []
    unreconciled_entries: list[str] = []
    errors: list[str] = []
    warnings: list[str] = []

    for sub_rel in JOB_SCAN_SUBDIRS:
        sub_dir = root_resolved / sub_rel
        if sub_dir.is_symlink():
            errors.append(f"[JOB_SYMLINK_FORBIDDEN] 任务扫描子目录禁止为符号链接：{sub_rel}")
            continue
        if not sub_dir.is_dir():
            continue
        for entry in sorted(sub_dir.iterdir()):
            if entry.name.startswith("."):
                continue
            rel_entry = entry.relative_to(root_resolved).as_posix()
            if entry.is_symlink():
                errors.append(f"[JOB_SYMLINK_FORBIDDEN] 任务目录禁止符号链接：{rel_entry}")
                continue
            if entry.is_dir():
                jf = entry / "job.json"
                if jf.is_symlink():
                    errors.append(f"[JOB_SYMLINK_FORBIDDEN] job.json 禁止为符号链接：{rel_entry}/job.json")
                elif jf.is_file():
                    job_files.append(jf)
                else:
                    has_files = any(
                        not x.name.startswith(".") for x in entry.rglob("*") if x.is_file() or x.is_symlink()
                    )
                    if has_files:
                        unreconciled_entries.append(rel_entry)
            elif entry.is_file() and entry.suffix.lower() in (VALID_IMAGE_EXTS | {".mp4"}):
                unreconciled_entries.append(rel_entry)

    status_counts: dict[str, int] = {st: 0 for st in VALID_JOB_STATES}
    items: list[dict] = []
    items_by_id: dict[str, dict] = {}
    duplicate_ids: set[str] = set()
    any_degraded = False

    # Pass 1: evaluate each discovered job.json
    for jf in job_files:
        jdir = jf.parent
        rel_jdir = jdir.relative_to(root_resolved).as_posix()
        try:
            job = json.loads(jf.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            status_counts["AUDIT_FAILED"] += 1
            msg = f"[JOB_JSON_INVALID] {rel_jdir}/job.json 解析失败：{exc}"
            errors.append(msg)
            rec = {"jobId": jdir.name, "jobDir": rel_jdir, "status": "AUDIT_FAILED", "errors": [msg]}
            items.append(rec)
            continue
        if not isinstance(job, dict):
            status_counts["AUDIT_FAILED"] += 1
            msg = f"[JOB_JSON_INVALID] {rel_jdir}/job.json 顶层必须为 JSON 对象"
            errors.append(msg)
            items.append({"jobId": jdir.name, "jobDir": rel_jdir, "status": "AUDIT_FAILED", "errors": [msg]})
            continue

        job_id = str(job.get("jobId") or jdir.name).strip()
        sku_code = str(job.get("skuCode") or "").strip()
        job_type = str(job.get("jobType") or "").strip()
        raw_status = str(job.get("status") or "").strip().upper()
        superseded_by = str(job.get("supersededBy") or "").strip()

        if job_id in items_by_id:
            duplicate_ids.add(job_id)
            errors.append(f"[JOB_ID_DUPLICATE] 发现重复任务编号 jobId={job_id!r}（目录：{rel_jdir}）")

        if raw_status == "SUPERSEDED" or superseded_by:
            rec = {
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "status": "SUPERSEDED",
                "supersededBy": superseded_by or None,
                "errors": [],
                "warnings": [],
            }
            status_counts["SUPERSEDED"] += 1
            items.append(rec)
            items_by_id.setdefault(job_id, rec)
            continue

        path_errs: list[str] = []
        returned_asset = _find_returned_media(jdir, job, root_resolved, errors=path_errs)
        if path_errs:
            status_counts["AUDIT_FAILED"] += 1
            errors.extend(f"[{job_id}] {e}" for e in path_errs)
            rec = {
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "status": "AUDIT_FAILED",
                "passed": False,
                "errors": path_errs,
                "warnings": [],
            }
            items.append(rec)
            items_by_id.setdefault(job_id, rec)
            continue

        if returned_asset is None:
            status_counts["WAITING_RETURN"] += 1
            rec = {
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "status": "WAITING_RETURN",
                "errors": [],
                "warnings": [],
            }
            items.append(rec)
            items_by_id.setdefault(job_id, rec)
            continue

        if no_run_audit:
            status_counts["RETURNED"] += 1
            rec = {
                "jobId": job_id,
                "skuCode": sku_code,
                "jobType": job_type,
                "jobDir": rel_jdir,
                "returnedAsset": returned_asset.relative_to(root_resolved).as_posix(),
                "status": "RETURNED",
                "errors": [],
                "warnings": [],
            }
            items.append(rec)
            items_by_id.setdefault(job_id, rec)
            continue

        job_errs: list[str] = []
        job_warns: list[str] = []
        job_degraded = False
        audit_detail: dict = {}
        prompt_file = jdir / "02-网页提示词.md"
        if prompt_file.is_symlink():
            job_errs.append(f"[JOB_SYMLINK_FORBIDDEN] 任务 {job_id} 的 02-网页提示词.md 禁止为符号链接")
        elif not prompt_file.is_file() or prompt_file.stat().st_size == 0:
            job_errs.append(f"[JOB_PROMPT_MISSING] 任务 {job_id} 缺少非空 02-网页提示词.md")

        if job_type not in VALID_JOB_TYPES:
            job_errs.append(f"[JOB_TYPE_INVALID] 任务 {job_id} 的 jobType 非法：{job_type!r}")
        else:
            # P0-N06: unconditionally validate returned image decode BEFORE proportion/hard-mask/humanReview
            if job_type in ("fixed_scene_hard_mask", "wearing_shot", "display_unboxing"):
                ok_ret_img, _, ret_img_reason = _validate_image_file_and_wh(returned_asset)
                if not ok_ret_img:
                    job_errs.append(
                        f"[JOB_RETURNED_IMAGE_INVALID] 任务 {job_id} 回传成图非真实可解码图像（禁止 1 字节或损坏假图通过审核）：{ret_img_reason}"
                    )
            if job_type == "fixed_scene_hard_mask":
                ref_dir = jdir / "01-上传参考"
                src_img = (
                    _resolve_job_path(root_resolved, jdir, job.get("sourceImage"), errors=job_errs, label="sourceImage")
                    if job.get("sourceImage")
                    else _resolve_job_path(root_resolved, jdir, ref_dir / "01_product_rgba.png", errors=job_errs, label="sourceImage")
                )
                msk_img = (
                    _resolve_job_path(root_resolved, jdir, job.get("maskImage"), errors=job_errs, label="maskImage")
                    if job.get("maskImage")
                    else _resolve_job_path(root_resolved, jdir, ref_dir / "02_product_mask.png", errors=job_errs, label="maskImage")
                )
                if src_img is not None and msk_img is not None and not job_errs:
                    hm = audit_hard_mask(src_img, msk_img, returned_asset)
                    audit_detail = hm
                    job_errs.extend(hm.get("errors", []))
            elif job_type in ("wearing_shot", "display_unboxing"):
                ref_dir = jdir / "01-上传参考"
                if ref_dir.is_symlink():
                    job_errs.append(f"[JOB_SYMLINK_FORBIDDEN] 任务 {job_id} 的 01-上传参考 目录禁止为符号链接")
                elif job_type == "wearing_shot":
                    proxy_cands = [
                        f for f in (ref_dir.iterdir() if ref_dir.is_dir() else [])
                        if not f.is_symlink() and f.is_file() and f.stat().st_size > 0 and ("anatomy" in f.name.lower() or "proxy" in f.name.lower())
                    ]
                    if not proxy_cands:
                        job_errs.append(f"[JOB_ANATOMY_PROXY_MISSING] 佩戴任务 {job_id} 的 01-上传参考/ 缺少 1:1 素模占位图（03_anatomy_scale_proxy）")
                tp_path = _resolve_job_path(root_resolved, jdir, job.get("techPackPath"), errors=job_errs, label="techPackPath")
                rs_path = (
                    _resolve_job_path(root_resolved, jdir, job.get("ratioSpecPath"), errors=job_errs, label="ratioSpecPath")
                    if job.get("ratioSpecPath")
                    else _resolve_job_path(root_resolved, jdir, jdir / "ratio-spec.json", errors=job_errs, label="ratioSpecPath")
                )
                if not job_errs:
                    if tp_path is None or not tp_path.is_file():
                        job_errs.append(f"[JOB_TECH_PACK_MISSING] 任务 {job_id} 缺少有效 techPackPath")
                    elif rs_path is None or not rs_path.is_file():
                        job_errs.append(f"[JOB_RATIO_SPEC_MISSING] 任务 {job_id} 缺少 ratio-spec.json")
                    else:
                        def_anat = "display_pedestal" if job_type == "display_unboxing" else str(job.get("anatomyRef") or "ring_finger")
                        pr = audit_proportion(
                            tp_path,
                            ratio_spec_path=rs_path,
                            ratio_image_path=returned_asset,
                            anatomy_ref=def_anat,
                            strict_spec=True,
                            expected_sku=sku_code or None,
                            project_root=root_resolved,
                        )
                        audit_detail = pr
                        job_errs.extend(pr.get("errors", []))
            elif job_type == "micro_motion_video":
                _, v_res = audit_video(returned_asset, expected_duration=float(job.get("expectedDurationSec") or 5.0), duration_tol=3.0)
                audit_detail = v_res
                job_errs.extend(v_res.get("errors", []))
                if v_res.get("degraded"):
                    job_degraded = True
                    any_degraded = True
                    if require_all_approved:
                        job_errs.append(
                            f"[JOB_AUDIT_DEGRADED_BLOCKED] 任务 {job_id} 机审处于降级态（{v_res.get('status')}），严禁进入 APPROVED 或通过严格结项"
                        )
                    else:
                        job_warns.append(
                            f"[JOB_AUDIT_DEGRADED_WARN] 任务 {job_id} 机审处于降级态（{v_res.get('status')}），严禁进入 APPROVED，已留置 REVIEW_REQUIRED"
                        )

        # Decision 3A humanReview binding evaluation (runs after machine checks pass or independently detects tamper)
        if not job_errs:
            hr_state, hr_errs, hr_warns = _evaluate_human_review(job, returned_asset, ref_day)
            if hr_state == "MISMATCH":
                job_errs.extend(hr_errs)
            elif hr_state == "INCOMPLETE":
                job_warns.extend(hr_warns)
                final_state = "REVIEW_REQUIRED"
            elif hr_state == "APPROVED" and not job_degraded:
                final_state = "APPROVED"
            else:
                final_state = "REVIEW_REQUIRED"
        if not job_errs and job_type in ("fixed_scene_hard_mask","wearing_shot","display_unboxing"):
            try:
                role={"fixed_scene_hard_mask":"scene","wearing_shot":"wearing","display_unboxing":"display"}[job_type]
                ctx=dict(tenantId=job["tenantId"],projectId=job["projectId"],object=sku_code,rev=job["version"])
                audit_detail["fusion"]=fusion(jdir,ctx,job["fusion"],returned_asset.read_bytes(),role)
                if final_state=="APPROVED" and job["humanReview"].get("fusionHash")!=audit_detail["fusion"]["binding"]:
                    raise ValueError("人审未锁定融合证据")
            except (ValueError,KeyError,TypeError,AttributeError,OSError,IndexError,ArithmeticError,subprocess.SubprocessError) as exc:
                job_errs.append("[JOB_FUSION] "+str(exc))
        if job_errs:
            final_state = "AUDIT_FAILED"
            errors.extend(f"[{job_id}] {e}" for e in job_errs)
        warnings.extend(f"[{job_id}] {w}" for w in job_warns)

        status_counts[final_state] += 1
        rec = {
            "jobId": job_id,
            "skuCode": sku_code,
            "jobType": job_type,
            "jobDir": rel_jdir,
            "returnedAsset": returned_asset.relative_to(root_resolved).as_posix(),
            "status": final_state,
            "degraded": job_degraded,
            "passed": final_state in ("APPROVED", "REVIEW_REQUIRED"),
            "errors": job_errs,
            "warnings": job_warns,
            "audit": audit_detail,
            "projectId":job.get("projectId"),"revision":job.get("version"),
        }
        if write_job_audits:
            try:
                (jdir / "audit.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        items.append(rec)
        items_by_id.setdefault(job_id, rec)

    # Pass 2: validate supersededBy graph (must exist, non-self, acyclic, terminal successor valid)
    for rec in items:
        if rec.get("status") != "SUPERSEDED":
            continue
        jid = str(rec.get("jobId") or "")
        target_id = str(rec.get("supersededBy") or "").strip()
        sup_err: str | None = None
        if not target_id:
            sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 声明 SUPERSEDED 但缺少有效 supersededBy 后继任务编号"
        elif target_id == jid:
            sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 的 supersededBy 不得指向自身"
        elif target_id not in items_by_id:
            sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 的 supersededBy={target_id!r} 指向不存在的后继任务"
        else:
            visited = {jid}
            cur_id = target_id
            while True:
                if cur_id in visited:
                    sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 的 supersededBy 存在循环引用（命中 {cur_id}）"
                    break
                visited.add(cur_id)
                cur_rec = items_by_id.get(cur_id)
                if cur_rec is None:
                    sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 的替代链中断于不存在的任务 {cur_id}"
                    break
                if any(cur_rec.get(key)!=rec.get(key) for key in ("skuCode","jobType")):
                    sup_err = "[JOB_SUPERSEDED_INVALID] 跨款或跨任务替代"
                    break
                if cur_rec.get("status") == "SUPERSEDED":
                    nxt = str(cur_rec.get("supersededBy") or "").strip()
                    if not nxt:
                        sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 替代链中的 {cur_id} 缺少 supersededBy"
                        break
                    cur_id = nxt
                    continue
                if cur_rec.get("status") == "AUDIT_FAILED":
                    sup_err = f"[JOB_SUPERSEDED_INVALID] 任务 {jid} 的后继任务 {cur_id} 处于 AUDIT_FAILED 无效态"
                elif require_all_approved and cur_rec.get("status") != "APPROVED":
                    sup_err = (
                        f"[JOB_SUPERSEDED_INVALID] 严格结项模式下，任务 {jid} 的后继任务 {cur_id} "
                        f"尚未达成 APPROVED（当前：{cur_rec.get('status')}）"
                    )
                break
        if sup_err:
            rec.setdefault("errors", []).append(sup_err)
            errors.append(sup_err)

    if unreconciled_entries:
        preview_u = ", ".join(unreconciled_entries[:5]) + (" ..." if len(unreconciled_entries) > 5 else "")
        if require_all_approved:
            errors.append(
                f"[JOB_UNRECONCILED_ASSET] 严格结项拦截：发现 {len(unreconciled_entries)} 处未建卡/未对账目录或散落媒体（{preview_u}）"
            )
        else:
            warnings.append(
                f"[JOB_UNRECONCILED_ASSET_WARN] 发现 {len(unreconciled_entries)} 处未建卡/未对账目录或散落媒体（{preview_u}）"
            )

    if status_counts["WAITING_RETURN"] > 0:
        warnings.append(f"[JOBS_PENDING_RETURN_WARN] 尚有 {status_counts['WAITING_RETURN']} 个生图任务待人工回传（WAITING_RETURN）")
    if status_counts["RETURNED"] > 0:
        warnings.append(f"[JOBS_PENDING_AUDIT_WARN] 尚有 {status_counts['RETURNED']} 个已回传任务待执行机审（RETURNED）")
    if status_counts["REVIEW_REQUIRED"] > 0:
        warnings.append(f"[JOBS_PENDING_REVIEW_WARN] 尚有 {status_counts['REVIEW_REQUIRED']} 个机审过关或待补签任务待人工终签（REVIEW_REQUIRED）")

    pending_cnt = status_counts["WAITING_RETURN"] + status_counts["RETURNED"] + status_counts["REVIEW_REQUIRED"]
    if require_all_approved:
        if len(items) == 0 or status_counts["APPROVED"] == 0:
            errors.append(
                f"[JOBS_EMPTY_STRICT_BLOCKED] 开启 --require-all-approved 结项硬门禁：任务集为空或无任何已批准任务（totalJobs={len(items)}, APPROVED={status_counts['APPROVED']}）"
            )
        if pending_cnt > 0:
            errors.append(
                f"[JOBS_NOT_ALL_APPROVED] 开启 --require-all-approved 结项硬门禁：仍有 {pending_cnt} 个任务未达成 APPROVED"
                f"（WAITING_RETURN={status_counts['WAITING_RETURN']}, RETURNED={status_counts['RETURNED']}, REVIEW_REQUIRED={status_counts['REVIEW_REQUIRED']}）"
            )

    all_approved_ready = (
        len(errors) == 0
        and len(items) > 0
        and status_counts["APPROVED"] > 0
        and pending_cnt == 0
        and status_counts["AUDIT_FAILED"] == 0
        and len(unreconciled_entries) == 0
        and not any_degraded
    )

    return {
        "passed": len(errors) == 0,
        "degraded": any_degraded,
        "allApproved": all_approved_ready,
        "totalJobs": len(items),
        "statusCounts": status_counts,
        "unreconciledEntries": unreconciled_entries,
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
        """*{box-sizing:border-box}body{margin:0;padding:32px;background:white;color:#181818;
        font:16px/1.5 "Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif}
        .wrap{max-width:1440px;margin:auto;overflow-wrap:anywhere}
        .panel,.footer-note{margin-top:32px;padding-top:16px;border-top:1px solid #D9D9D9}
        .gallery-grid,.file-grid,.metrics-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:32px}
        figure{margin:0}.img-wrap img{width:100%;aspect-ratio:4/3;object-fit:contain}
        a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}
        .caption,.item-meta,.muted,.metric-note,.file-caption{color:#666}
        .metric-value,h1{font-size:32px}h2{font-weight:500}.sec-no,.file-badge,.risk-tag{margin-right:12px}
        .rec-pill,.risk-tag,.metric-warn{font-weight:bold}table{border-collapse:collapse;width:100%;table-layout:fixed}
        th,td{text-align:left;padding:8px 4px;border-bottom:1px solid #D9D9D9}
        @media(max-width:760px){body{padding:16px}.gallery-grid,.file-grid,.metrics-grid{grid-template-columns:1fr}}"""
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


def _inspect_review_staging_managed(root_resolved: Path) -> tuple[bool, list[Path], Path | None, list[str]]:
    """Inspect 00-待老板确认/ against its managed manifest before any deletion or refresh (P0-R12).
    Never calls shutil.rmtree(); blocks immediately on missing manifest, symlinks, unmanaged files/subdirs,
    or user-modified managed files so zero user data can ever be silently deleted.
    """
    staging_dir = root_resolved / BOSS_REVIEW_STAGING_DIR
    if staging_dir.is_symlink():
        return False, [], None, [f"[REVIEW_STAGING_SYMLINK_FORBIDDEN] 拒绝操作符号链接目录：{BOSS_REVIEW_STAGING_DIR}"]
    if not staging_dir.exists():
        return True, [], None, []
    if not staging_dir.is_dir():
        return False, [], None, [f"[REVIEW_STAGING_NOT_DIR] {BOSS_REVIEW_STAGING_DIR} 不是有效目录，拒绝删除"]
    if staging_dir.resolve().parent != root_resolved:
        return False, [], None, [f"[REVIEW_STAGING_PATH_INVALID] 目标目录越界：{staging_dir}"]

    errors: list[str] = []
    actual_files: dict[str, Path] = {}
    actual_subdirs: list[str] = []
    for cur_root, dirs, files in os.walk(staging_dir, topdown=True, followlinks=False):
        cur_p = Path(cur_root)
        dirs.sort()
        files.sort()
        for dname in list(dirs):
            dp = cur_p / dname
            rel_d = dp.relative_to(staging_dir).as_posix()
            if dp.is_symlink():
                errors.append(f"[REVIEW_STAGING_SYMLINK_FORBIDDEN] 审阅暂存区含符号链接目录，保护性阻断：{BOSS_REVIEW_STAGING_DIR}/{rel_d}")
                dirs.remove(dname)
            else:
                actual_subdirs.append(rel_d)
        for fname in files:
            fp = cur_p / fname
            rel_f = fp.relative_to(staging_dir).as_posix()
            if fp.is_symlink():
                errors.append(f"[REVIEW_STAGING_SYMLINK_FORBIDDEN] 审阅暂存区含符号链接文件，保护性阻断：{BOSS_REVIEW_STAGING_DIR}/{rel_f}")
            else:
                actual_files[rel_f] = fp

    if errors:
        return False, [], None, errors
    if not actual_files and not actual_subdirs:
        return True, [], None, []

    manifest_path = staging_dir / BOSS_REVIEW_MANIFEST_NAME
    if BOSS_REVIEW_MANIFEST_NAME not in actual_files:
        unmanaged_preview = ", ".join(sorted(list(actual_files.keys()) + actual_subdirs)[:5])
        return (
            False,
            [],
            None,
            [
                f"[REVIEW_STAGING_MANIFEST_MISSING] {BOSS_REVIEW_STAGING_DIR}/ 非空但缺少受管清单 "
                f"{BOSS_REVIEW_MANIFEST_NAME}（发现：{unmanaged_preview}），保护性阻断以防误删用户文件"
            ],
        )

    try:
        mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, [], None, [f"[REVIEW_STAGING_MANIFEST_INVALID] 受管清单解析失败，保护性阻断：{exc}"]
    if (
        not isinstance(mdata, dict)
        or mdata.get("docType") != "jewelry-review-board-manifest"
        or not isinstance(mdata.get("managedFiles"), list)
    ):
        return False, [], None, ["[REVIEW_STAGING_MANIFEST_INVALID] 受管清单格式非法，保护性阻断"]

    managed_expected: dict[str, str] = {}
    for entry in mdata["managedFiles"]:
        if not isinstance(entry, dict):
            return False, [], None, ["[REVIEW_STAGING_MANIFEST_INVALID] 受管清单条目非法，保护性阻断"]
        rel_p = str(entry.get("relPath") or "").strip()
        sha = str(entry.get("sha256") or "").strip().lower()
        if (
            not rel_p
            or "/" in rel_p
            or "\\" in rel_p
            or rel_p in (".", "..", BOSS_REVIEW_MANIFEST_NAME)
            or not SHA256_HEX_RE.match(sha)
        ):
            return False, [], None, [f"[REVIEW_STAGING_MANIFEST_INVALID] 受管清单条目路径或摘要非法：{rel_p!r}"]
        managed_expected[rel_p] = sha

    if actual_subdirs:
        errors.append(
            f"[REVIEW_STAGING_UNMANAGED_FILE] {BOSS_REVIEW_STAGING_DIR}/ 含未登记子目录（{', '.join(actual_subdirs[:5])}），保护性阻断拒绝删除"
        )

    to_delete: list[Path] = []
    for rel_f, fp in sorted(actual_files.items()):
        if rel_f == BOSS_REVIEW_MANIFEST_NAME:
            continue
        if rel_f not in managed_expected:
            errors.append(
                f"[REVIEW_STAGING_UNMANAGED_FILE] {BOSS_REVIEW_STAGING_DIR}/{rel_f} 不在受管清单中，保护性阻断拒绝删除"
            )
            continue
        try:
            cur_sha = hashlib.sha256(fp.read_bytes()).hexdigest().lower()
        except OSError as exc:
            errors.append(f"[REVIEW_STAGING_MODIFIED_FILE] 无法读取受管文件 {BOSS_REVIEW_STAGING_DIR}/{rel_f}：{exc}")
            continue
        if cur_sha != managed_expected[rel_f]:
            errors.append(
                f"[REVIEW_STAGING_MODIFIED_FILE] 受管文件 {BOSS_REVIEW_STAGING_DIR}/{rel_f} 已被用户修改（SHA-256 变动），保护性阻断拒绝覆盖或删除"
            )
            continue
        to_delete.append(fp)

    if errors:
        return False, [], None, errors
    return True, to_delete, manifest_path, []


def clear_review_staging(project_root: Path) -> dict:
    root_resolved = project_root.resolve()
    staging_dir = root_resolved / BOSS_REVIEW_STAGING_DIR
    ok, to_delete, manifest_path, errs = _inspect_review_staging_managed(root_resolved)
    if not ok:
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": False,
            "clearedFilesCount": 0,
            "clearedFiles": [],
            "errors": errs,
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

    cleared_files: list[str] = []
    for fp in to_delete:
        cleared_files.append(fp.relative_to(root_resolved).as_posix())
        fp.unlink()
    if manifest_path is not None and manifest_path.exists():
        manifest_path.unlink()

    # Remove directory ONLY if completely empty (never shutil.rmtree)
    remaining = list(staging_dir.iterdir())
    if remaining:
        return {
            "passed": False,
            "stagingDir": BOSS_REVIEW_STAGING_DIR,
            "alreadyEmpty": False,
            "clearedFilesCount": len(cleared_files),
            "clearedFiles": cleared_files,
            "errors": [f"[REVIEW_STAGING_UNMANAGED_FILE] 清理后目录仍非空，拒绝强制移除：{', '.join(p.name for p in remaining[:5])}"],
            "warnings": [],
        }
    staging_dir.rmdir()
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

    validated_items: list[tuple[Path, str, str, bytes, str]] = []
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
            or disp in (".", "..", BOSS_REVIEW_HTML_NAME, BOSS_REVIEW_MANIFEST_NAME)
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
        if cand.is_symlink() or _path_has_symlink_within(root_resolved, cand):
            errors.append(f"[REVIEW_ITEM_PATH_TRAVERSAL] 禁止使用符号链接作为审阅源文件：{raw_src}")
            continue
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
        try:
            control = root_resolved / "_archive_and_scripts/control/project-scope.json"
            if control.exists():
                rc, result, _ = _run_sibling_json(GATE_SCRIPT,["--scope-root",str(root_resolved),"--json"])
                allowed = {f["path"] for f in (result or {}).get("scope",{}).get("inputs",[])
                           if "review" in f.get("audiences",[]) and f.get("revoked") is False and f.get("privateOriginal") is False
                           and f.get("expires","") >= date.today().isoformat()}
                if rc or str(src_resolved.relative_to(root_resolved)) not in allowed:
                    errors.append("[REVIEW_PERMISSION_REQUIRED]")
                    continue
            if src_resolved.relative_to(root_resolved).parts[0] in ("00-reference-readonly", "_archive_and_scripts"):
                errors.append("[PRIVATE_REVIEW_SOURCE]")
                continue
            if src_resolved.suffix.lower()==".pptx":
                with zipfile.ZipFile(src_resolved) as z:
                    if any(n.startswith(("ppt/charts/","ppt/embeddings/")) for n in z.namelist()):
                        audit_charts(z,src_resolved.parent/"deck-plan.json",root_resolved,"review")
            src_bytes = src_resolved.read_bytes()
        except OSError as exc:
            errors.append(f"[REVIEW_ITEM_SOURCE_MISSING] 审阅项源文件读取失败 {raw_src!r}：{exc}")
            continue
        src_sha = hashlib.sha256(src_bytes).hexdigest().lower()
        validated_items.append((src_resolved, disp, caption, src_bytes, src_sha))

    # Validate existing staging board integrity BEFORE touching anything
    old_ok, old_to_delete, old_manifest, old_errs = _inspect_review_staging_managed(root_resolved)
    if not old_ok:
        errors.extend(old_errs)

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

    # P1-R08: scan ALL boss-facing text fields for engineering jargon
    jargon_texts: list[str] = [stage_label, headline, *summary_bullets]
    for m in norm_metrics:
        jargon_texts.extend([m.get("label", ""), m.get("value", ""), m.get("note", "")])
    for r in norm_risks:
        jargon_texts.extend([r.get("severity", ""), r.get("title", ""), r.get("detail", "")])
    for d in norm_decisions:
        jargon_texts.append(str(d.get("question") or ""))
        for o in d.get("options") or []:
            jargon_texts.extend([str(o.get("label") or ""), str(o.get("pros") or ""), str(o.get("cons") or "")])
    for _, disp, caption, _, _ in validated_items:
        jargon_texts.extend([disp, caption])

    jargon_warnings = _detect_boss_jargon(jargon_texts)
    warnings.extend(jargon_warnings)

    copied_items: list[dict] = []
    for src_resolved, disp, caption, src_bytes, src_sha in validated_items:
        copied_items.append({
            "sourceRel": src_resolved.relative_to(root_resolved).as_posix(),
            "displayName": disp,
            "destRel": f"{BOSS_REVIEW_STAGING_DIR}/{disp}",
            "bytes": len(src_bytes),
            "sha256": src_sha,
            "isImage": Path(disp).suffix.lower() in REVIEW_IMAGE_EXTS,
            "caption": caption,
        })

    # Pre-render HTML in memory before removing any old managed file
    board_html = _render_review_board_html(
        stage_label=stage_label,
        headline=headline,
        summary_bullets=summary_bullets,
        metrics=norm_metrics,
        risks=norm_risks,
        copied_items=copied_items,
        decisions=norm_decisions,
    )
    board_html_bytes = board_html.encode("utf-8")
    board_html_sha = hashlib.sha256(board_html_bytes).hexdigest().lower()

    # Remove ONLY verified managed files from previous board (never shutil.rmtree)
    for fp in old_to_delete:
        if fp.exists():
            fp.unlink()
    if old_manifest is not None and old_manifest.exists():
        old_manifest.unlink()

    staging_dir.mkdir(parents=True, exist_ok=True)
    managed_manifest_entries: list[dict] = []
    for src_resolved, disp, _, src_bytes, src_sha in validated_items:
        dst = staging_dir / disp
        dst.write_bytes(src_bytes)
        managed_manifest_entries.append({
            "relPath": disp,
            "sha256": src_sha,
            "bytes": len(src_bytes),
            "sourceRel": src_resolved.relative_to(root_resolved).as_posix(),
        })

    board_path = staging_dir / BOSS_REVIEW_HTML_NAME
    board_path.write_bytes(board_html_bytes)
    managed_manifest_entries.append({
        "relPath": BOSS_REVIEW_HTML_NAME,
        "sha256": board_html_sha,
        "bytes": len(board_html_bytes),
        "sourceRel": None,
    })

    manifest_payload = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-review-board-manifest",
        "stageLabel": stage_label,
        "managedFiles": managed_manifest_entries,
    }
    (staging_dir / BOSS_REVIEW_MANIFEST_NAME).write_text(
        json.dumps(manifest_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "passed": True,
        "stagingDir": BOSS_REVIEW_STAGING_DIR,
        "boardHtml": f"{BOSS_REVIEW_STAGING_DIR}/{BOSS_REVIEW_HTML_NAME}",
        "manifestFile": f"{BOSS_REVIEW_STAGING_DIR}/{BOSS_REVIEW_MANIFEST_NAME}",
        "stageLabel": stage_label,
        "copiedCount": len(copied_items),
        "copiedItems": copied_items,
        "jargonWarnings": jargon_warnings,
        "errors": [],
        "warnings": warnings,
    }


V3_SIX_VIEW_ROLE_NAMES: tuple[str, ...] = (
    "01-正面.png",
    "02-背面.png",
    "03-左侧面.png",
    "04-右侧面.png",
    "05-顶面.png",
    "06-底面.png",
)


def audit_v3_project(
    project_root: Path,
    series_name: str,
    skus: list[dict],
    scope: str = "full",
) -> dict:
    """新规范 3.0 项目统一核验：中文目录、逐款结构图、六面白底图、纯音乐视频、AI 佩戴图用途、单份七章 PPTX + 同源 PDF；旧 2.x 只读兼容。"""
    from v2.common import (
        LAYOUT_LEGACY,
        LAYOUT_V3,
        V3_PROPOSAL_CHAPTERS,
        V3_SIX_VIEW_FILES,
        V3_STAGE_DIRS,
        build_v3_delivery_plan,
        detect_project_layout,
        sku_folder_name,
    )
    from v2.motion import audit_pure_music_record
    from jewelry_gate_check import verify_v3_layout

    root = project_root.expanduser().resolve()
    layout = detect_project_layout(root)
    if layout == LAYOUT_LEGACY:
        return {
            "passed": True,
            "layoutVersion": LAYOUT_LEGACY,
            "readOnlyLegacy": True,
            "errors": [],
            "warnings": ["[LEGACY_READONLY] 检测到旧版 2.x 项目目录，保持只读兼容，不修改不迁移。"],
        }

    errors: list[str] = []
    warnings: list[str] = []
    layout_rep = verify_v3_layout(root)
    errors.extend(layout_rep.get("errors", []))
    warnings.extend(layout_rep.get("warnings", []))

    plan = build_v3_delivery_plan(series_name, skus, scope=scope)
    if scope != "full":
        return {
            "passed": len(errors) == 0,
            "layoutVersion": LAYOUT_V3,
            "readOnlyLegacy": False,
            "scope": scope,
            "plan": plan,
            "errors": errors,
            "warnings": warnings,
        }

    sku_reports: list[dict] = []
    drawing_hashes_all: dict[str, str] = {}
    for entry in plan["skuDeliverables"]:
        sku = entry["sku"]
        sku_dir = root / entry["folder"]
        six_hashes: dict[str, str] = {}

        # 1. 工程结构图（每款必须独立存在，不能用六面图代替）
        eng_dir = sku_dir / "03-工程结构图"
        eng_files = [
            f for f in sorted(eng_dir.iterdir())
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in VALID_MEDIA_EXTS
        ] if eng_dir.is_dir() else []
        if not eng_files:
            errors.append(f"[V3_ENGINEERING_DRAWING_MISSING] 款号 {sku} 缺少真实工程结构图（{entry['folder']}/03-工程结构图/ 为空或不存在）")
        else:
            for ef in eng_files:
                drawing_hashes_all[sku] = _sha256_file(ef)

        # 2. 六面纯白正交图（精确 6 张：正/背/左/右/顶/底；严禁缺背面图、严禁英雄/微距冒充、严禁镜像复用同图）
        six_dir = sku_dir / "04-六面白底图"
        missing_views: list[str] = []
        if not six_dir.is_dir():
            missing_views = list(V3_SIX_VIEW_FILES)
            errors.append(f"[V3_SIX_VIEW_MISSING] 款号 {sku} 缺少 04-六面白底图/ 目录（缺失：{', '.join(missing_views)}）")
        else:
            for vname in V3_SIX_VIEW_FILES:
                vp = six_dir / vname
                if not vp.is_file():
                    missing_views.append(vname)
                    continue
                ok_img, _, reason = _validate_image_file_and_wh(vp)
                if not ok_img:
                    errors.append(f"[V3_SIX_VIEW_INVALID] 款号 {sku} 六面图 {vname} 无法通过 PNG 像素校验：{reason}")
                    continue
                h = _sha256_file(vp)
                if h in six_hashes.values():
                    errors.append(f"[V3_SIX_VIEW_DUPLICATE] 款号 {sku} 六面图 {vname} 与其他视角文件内容完全相同（禁止复制或镜像补图）")
                six_hashes[vname] = h
            if missing_views:
                errors.append(f"[V3_SIX_VIEW_MISSING] 款号 {sku} 六面纯白图缺项：{', '.join(missing_views)}")
            # 拦截拿六面图冒充工程结构图
            if sku in drawing_hashes_all and drawing_hashes_all[sku] in six_hashes.values():
                errors.append(f"[V3_DRAWING_IS_RENDER] 款号 {sku} 工程结构图与六面图文件哈希一致（严禁用六面渲染代替工程结构图）")

        # 3. 单条 15-20s 4K 16:9 纯音乐展示片（无人声、无拟音、无静音）
        vid_path = root / entry["videoFile"]
        audio_rec_path = vid_path.with_suffix(".audio.json")
        if not vid_path.is_file() or vid_path.stat().st_size <= 0:
            errors.append(f"[V3_VIDEO_MISSING] 款号 {sku} 缺少产品展示视频：{entry['videoFile']}")
        if not audio_rec_path.is_file():
            errors.append(f"[V3_VIDEO_AUDIO_RECORD_MISSING] 款号 {sku} 缺少纯音乐视频规格与声音记录：{audio_rec_path.name}")
        else:
            try:
                rec = json.loads(audio_rec_path.read_text(encoding="utf-8"))
                audit_pure_music_record(rec)
            except (ValueError, OSError) as exc:
                errors.append(f"[V3_VIDEO_AUDIO_FORBIDDEN] 款号 {sku} 视频音频记录不合格：{exc}")

        # 4. 模特配搭图（佩戴图）按内容用途校验，拦截拿任意图片冒充佩戴图
        wear_dir = sku_dir / "07-模特配搭图"
        if wear_dir.is_dir():
            wear_imgs = [
                f for f in sorted(wear_dir.iterdir())
                if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in VALID_IMAGE_EXTS
            ]
            if wear_imgs:
                manifest_p = wear_dir / "wearing-manifest.json"
                if not manifest_p.is_file():
                    errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 07-模特配搭图/ 缺少用途核验清单 wearing-manifest.json（禁止拿任意图片冒充佩戴图）")
                else:
                    try:
                        wm = json.loads(manifest_p.read_text(encoding="utf-8"))
                        items = wm.get("items") if isinstance(wm, dict) else None
                        if not isinstance(items, list) or not items:
                            errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} wearing-manifest.json 缺少有效条目")
                        else:
                            by_file = {str(it.get("file") or ""): it for it in items if isinstance(it, dict)}
                            for wi in wear_imgs:
                                meta = by_file.get(wi.name)
                                if not meta:
                                    errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 佩戴图 {wi.name} 未在 wearing-manifest.json 中登记")
                                    continue
                                if meta.get("purpose") != "wearing" or meta.get("sourceType") not in ("ai_generated", "ai-generated"):
                                    errors.append(
                                        f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 图片 {wi.name} 用途或来源不合"
                                        f"（须 purpose='wearing' 且 sourceType='ai_generated'，当前：{meta.get('purpose')}/{meta.get('sourceType')}）"
                                    )
                                if meta.get("uses3dHuman") or meta.get("uses3dScene") or str(meta.get("renderMethod") or "").lower() in ("3d-human", "3d-mannequin", "3d-scene", "pure-3d", "blender-human", "blender-scene"):
                                    errors.append(f"[V3_3D_COMMERCIAL_FORBIDDEN] 款号 {sku} 佩戴图 {wi.name} 严禁使用三维假人或三维场景替代 AI 商业生成")
                                img_src_type = meta.get("imageSourceType")
                                if img_src_type is not None:
                                    if img_src_type not in ("concept", "model-render", "physical-photo"):
                                        errors.append(f"[V3_IMAGE_SOURCE_TYPE_INVALID] 款号 {sku} 佩戴图 {wi.name} 图像源类型非法：{img_src_type}")
                                    elif img_src_type == "concept" and (meta.get("claimsEngineeringModel") or meta.get("claimsPhysicalSample")):
                                        errors.append(f"[V3_CONCEPT_MISREPRESENTED] 款号 {sku} 佩戴图 {wi.name} 不得拿概念设计图冒充工程模型或实物摄影")
                                if meta.get("sku") != sku:
                                    errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 佩戴图 {wi.name} 错绑款号 {meta.get('sku')}")
                                actual_h = _sha256_file(wi)
                                if str(meta.get("sha256") or "").lower() != actual_h:
                                    errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 佩戴图 {wi.name} 摘要与清单不符")
                                if actual_h in six_hashes.values() or actual_h == drawing_hashes_all.get(sku):
                                    errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} 佩戴图 {wi.name} 复用六面图或工程图冒充佩戴图")
                    except (ValueError, OSError) as exc:
                        errors.append(f"[V3_WEARING_MISREPRESENTED] 款号 {sku} wearing-manifest.json 解析失败：{exc}")

        sku_reports.append({
            "sku": sku,
            "engineeringDrawings": len(eng_files),
            "sixViewsValid": len(six_hashes),
            "missingViews": missing_views,
        })

    # 5. 整体提案：单份七章可编辑 PPTX + 同源 PDF
    pptx_path = root / plan["proposalPptx"]
    pdf_path = root / plan["proposalPdf"]
    ok_pptx, slide_cnt, pptx_err = _inspect_ooxml_pptx(pptx_path) if pptx_path.is_file() else (False, 0, "文件不存在")
    if not ok_pptx:
        errors.append(f"[V3_PROPOSAL_PPTX_INVALID] 缺少有效七章整体研发提案 PPTX（{plan['proposalPptx']}）：{pptx_err}")
    if not pdf_path.is_file() or pdf_path.stat().st_size < 16 or not pdf_path.read_bytes().startswith(b"%PDF-"):
        errors.append(f"[V3_PROPOSAL_PDF_INVALID] 缺少同源整体研发提案 PDF（{plan['proposalPdf']}）")
    manifest_prop = (root / V3_STAGE_DIRS["08"] / "最终结果" / "proposal-manifest.json")
    if manifest_prop.is_file():
        try:
            pm = json.loads(manifest_prop.read_text(encoding="utf-8"))
            expected_codes = [c for c, _, _ in V3_PROPOSAL_CHAPTERS]
            actual_codes = [str(ch.get("code") or "") for ch in (pm.get("chapters") or [])]
            if actual_codes != expected_codes:
                errors.append(f"[V3_PROPOSAL_CHAPTERS_INVALID] 整体提案章节须固定七章 {expected_codes}，当前：{actual_codes}")
            ch5_skus = pm.get("chapter05RepresentativeDrawingSkus") or pm.get("chapter05DrawingSkus") or []
            expected_skus = [e["sku"] for e in plan["skuDeliverables"]]
            if not ch5_skus:
                errors.append("[V3_PROPOSAL_CH5_DRAWINGS_MISSING] 第五章须至少展示 1 款代表性三维结构平面图（每款完整结构图已核验落盘于逐款 03-工程结构图/）")
            elif not set(ch5_skus) <= set(expected_skus):
                errors.append(f"[V3_PROPOSAL_CH5_UNKNOWN_SKU] 第五章代表性结构图含未知款号：{sorted(set(ch5_skus) - set(expected_skus))}")
            if pm.get("extraEditions") or pm.get("stageDecks") or pm.get("duplicateReports"):
                errors.append("[V3_PROPOSAL_EXTRA_EDITION_FORBIDDEN] 领导汇报禁止额外生成长版、短版、阶段册及重复报告")
            if ok_pptx and pm.get("pptxSha256") and str(pm["pptxSha256"]).lower() != _sha256_file(pptx_path):
                errors.append("[V3_PROPOSAL_PDF_NOT_SAME_SOURCE] 同源清单 pptxSha256 与实际 PPTX 不一致")
        except (ValueError, OSError) as exc:
            errors.append(f"[V3_PROPOSAL_MANIFEST_INVALID] proposal-manifest.json 解析失败：{exc}")
    prop_dir = root / V3_STAGE_DIRS["08"] / "最终结果"
    if prop_dir.is_dir():
        extra_decks = [
            p.name for p in prop_dir.iterdir()
            if p.is_file() and p.suffix.lower() == ".pptx" and p.name != pptx_path.name
        ]
        if extra_decks:
            errors.append(f"[V3_PROPOSAL_EXTRA_PPTX_FORBIDDEN] 08-整体提案/最终结果 禁止额外生成长版/短版/阶段册：{', '.join(sorted(extra_decks))}")

    return {
        "passed": len(errors) == 0,
        "layoutVersion": LAYOUT_V3,
        "readOnlyLegacy": False,
        "seriesName": series_name,
        "plan": plan,
        "skuReports": sku_reports,
        "proposalSlides": slide_cnt,
        "errors": errors,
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
    parser.add_argument("--require-all-approved", action="store_true", help="配合 --scan-jobs：结项硬门禁，除有效 SUPERSEDED 外任意非 APPROVED 任务或空集/未对账均返 exit 1")
    parser.add_argument("--no-run-audit", action="store_true", help="配合 --scan-jobs：仅盘点状态（已回传标 RETURNED），不执行机审")
    parser.add_argument("--no-write-job-audits", action="store_true", help="配合 --scan-jobs：只读扫描，不向各任务目录写出 audit.json")
    parser.add_argument("--as-of-date", default=None, help="可选：评估基准日 YYYY-MM-DD（供 --scan-jobs 未来人审日期离线确定性校验）")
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
    parser.add_argument("--approval-list", type=Path)
    parser.add_argument("--inspect-inventory", action="store_true", help="历史结构核对，禁止交付")
    parser.add_argument("--scoped-acceptance", action="store_true")
    parser.add_argument("--audit-v3", type=Path, default=None, help="按新规范 3.0 核验项目交付（传入含 seriesName 与 skus 的 JSON）")
    return parser


# Only signed, field-limited extracts are eligible. Never infer numbers from prose.
def chart_allowed(item, deck, audience):
    from datetime import date
    return (item.get("permission") == "extract" and item.get("fields") == ["label","values"]
            and "chart" in item.get("allowedPurposes", []) and deck in item.get("decks", [])
            and audience in item.get("audiences", []) and item.get("privateOriginal") is False
            and item.get("revoked") is False and date.fromisoformat(item["expires"]) >= date.today())


def chart_data(data):
    from datetime import date, timedelta
    from decimal import Decimal
    topic,rows = data["topic"],data["rows"]
    units = {"price":["元"],"weight":["克"],"gold":["元/克"],"cost":["元"],"position":["元","%"]}
    if set(data)!={"topic","rows","units","basis","asOf"} or not data["basis"] or data["units"]!=units[topic]:
        return None
    if date.fromisoformat(data["asOf"])!=date.today():
        raise ValueError("CHART_STALE")
    low,high = {"gold":(3,12),"cost":(1,7),"position":(3,8)}.get(topic,(5,7))
    if not low<=len(rows)<=high:
        return None
    labels = [r["label"] for r in rows]
    if len(set(labels))!=len(rows) or len({r["key"] for r in rows})!=len(rows):
        raise ValueError("CHART_DUPLICATE")
    count = len(rows[0]["values"])
    if count not in {"gold":(1,), "cost":(2,), "position":(2,)}.get(topic,(1,2)):
        return None
    numbers = []
    for r in rows:
        if (set(r)!=({"key","label","values","total"} if topic=="cost" else {"key","label","values"})
                or not re.fullmatch(r"[一-鿿A-Za-z0-9][一-鿿A-Za-z0-9-]{0,9}",r["label"])
                or re.search(r"最[佳好高]|第一|绝对|顶级|唯一|国家级|UNKNOWN|TBD",r["label"],re.I)
                or not r["key"] or len(r["values"])!=count or not isinstance(r["values"],list)
                or any(not isinstance(v,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?",v)
                       for v in r["values"])):
            return None
        vals = list(map(Decimal,r["values"]))
        if topic=="cost":
            if sum(vals)!=Decimal(r["total"]):
                raise ValueError("CHART_COST")
            if min(vals)<=0 or min(vals)*10<sum(vals):
                return None
        elif vals[0]<=0 or (topic=="position" and vals[1]>100) or (topic!="position" and vals!=sorted(vals)):
            return None
        numbers.append(vals)
    if topic=="gold":
        days = list(map(date.fromisoformat,labels))
        if days[-1]!=date.today() or any(b-a!=timedelta(days=1) for a,b in zip(days,days[1:])):
            return None
    if topic=="position":
        if any(len(set(axis))<2 for axis in zip(*numbers)):
            return None
        for i,(x,y) in enumerate(numbers):
            if any(abs(x-u)*6<max(v[0] for v in numbers) and abs(y-vv)*8<max(v[1] for v in numbers)
                   for u,vv in numbers[:i]):
                return None
    kind = {"gold":"line","cost":"stack","position":"xy"}.get(topic,
            "column" if len(rows)<=5 and max(map(len,labels))<=6 else "bar")
    return dict(data,kind=kind,box=[.75,1.78,11.83,4.78],style="swiss",
                series={"gold":["金价"],"cost":["成本","毛利额"],"position":labels}.get(topic,
                        ["下限","上限"] if count==2 else ["实测"]))


def chart_json(path):
    def unique(items):
        if len(dict(items))!=len(items):
            raise ValueError("CHART_DUPLICATE")
        return dict(items)
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def chart_sources(root, scope, deck):
    if not any(x.get("purpose")=="chart" and deck in x.get("decks",[]) for x in scope["inputs"]):
        return []
    audience, = {x["audience"] for x in scope["deliverables"] if x.get("deck")==deck}
    found = {}
    for item in scope["inputs"]:
        if item.get("purpose")!="chart" or deck not in item.get("decks",[]) or item.get("permission")!="extract":
            continue
        if item.get("revision")!=scope["revision"] or not item.get("approvedBy") or not item.get("reviewer"):
            raise ValueError("CHART_REVISION")
        parent = item
        seen = set()
        while True:
            path = root/parent["path"]
            if (not chart_allowed(parent,deck,audience) or parent["sha256"] in seen
                    or path.resolve()!=path or root not in path.parents or path.stat().st_nlink!=1
                    or hashlib.sha256(path.read_bytes()).hexdigest()!=parent["sha256"]):
                raise ValueError("CHART_RIGHTS")
            seen.add(parent["sha256"])
            if not parent.get("derived"):
                break
            parent, = [x for x in scope["inputs"] if x["sha256"]==parent["parentHash"]]
        data = chart_json(root/item["path"])
        topic = data["topic"]
        stage = "02" if topic=="cost" else "01"
        if deck not in (stage,"06") or stage not in scope["modules"] or topic in found:
            raise ValueError("CHART_SCOPE")
        spec = chart_data(data)
        if spec:
            gates = [g for g in scope["gates"] if g["stage"]==stage]
            if not gates or any(g["status"]!="PASS" or g["revision"]!=scope["revision"]
                    or g["scopeHash"]!=scope["approval"]["scopeHash"] or g["author"]==g["reviewer"]
                    or item["sha256"] not in g.get("chartHashes",[]) for g in gates):
                raise ValueError("CHART_EVIDENCE")
            if topic=="cost" and [r["key"] for r in spec["rows"]]!=scope["skuIds"]:
                raise ValueError("CHART_SKU")
            if topic=="cost":
                import subprocess,sys
                from decimal import Decimal
                base=scope["scenarioSources"]["1"]
                budget=root/base["path"]
                if budget.resolve()!=budget or root not in budget.parents or hashlib.sha256(budget.read_bytes()).hexdigest()!=base["sha256"]:
                    raise ValueError("CHART_BOM_SOURCE")
                run=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_weight_bom.py"),
                                    "--input",str(budget),"--json"],capture_output=True)
                bom=json.loads(run.stdout,parse_float=Decimal)
                if run.returncode or not bom["passed"] or bom["bomSourceSha256"]!=base["sha256"]:
                    raise ValueError("CHART_BOM")
                for result,row in zip(bom["results"],spec["rows"],strict=True):
                    actual=result["bom"]
                    if (row["key"]!=result["skuCode"] or actual["pricingMode"]!="fixed_price"
                            or Decimal(row["total"])!=actual["retailPrice"]
                            or Decimal(row["values"][0])!=actual["bomTotal"]):
                        raise ValueError("CHART_COST_DRIFT")
            if topic=="gold" and any(g["quotes"]["raw"]["tradeDate"]!=spec["rows"][-1]["label"]
                    or g["quotes"]["raw"]["sampledOn"]!=data["asOf"]
                    or str(g["quotes"]["raw"]["value"])!=spec["rows"][-1]["values"][0] for g in gates):
                raise ValueError("CHART_QUOTE_DRIFT")
            if topic in ("price","weight"):
                for gate in gates:
                    by_id={c["id"]:c[topic] for c in gate["competitors"]}
                    if by_id!={r["key"]:r["values"] for r in spec["rows"]}:
                        raise ValueError("CHART_COMPETITOR")
            found[topic]=dict(spec,deck=deck,source=item["id"],digest=item["sha256"],audience=audience,
                              revision=scope["revision"])
    return [found[k] for k in ("price","weight","cost","gold","position") if k in found]


def chart_parts(spec):
    """Deterministic five-part workbook and explicit DrawingML. No workbook metadata."""
    import io, zipfile
    from xml.sax.saxutils import escape
    rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg="http://schemas.openxmlformats.org/package/2006/relationships"
    sheet="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    drawing="http://schemas.openxmlformats.org/drawingml/2006/"
    kind, rows = spec["kind"],spec["rows"]
    xy, stack, line = kind=="xy",kind=="stack",kind=="line"
    cells = {}
    def ref(col, start, values, numeric=False):
        letter=chr(65+col)
        formula=f"Sheet1!${letter}${start}"
        if len(values)>1:
            formula+=f":${letter}${start+len(values)-1}"
        t="num" if numeric else "str"
        cache="<c:formatCode>General</c:formatCode>" if numeric else ""
        cache+=f'<c:ptCount val="{len(values)}"/>'
        for i,value in enumerate(values):
            v=escape(value)
            address=f"{letter}{start+i}"
            cells[start+i,col]=(f'<c r="{address}" t="n"><v>{v}</v></c>' if numeric else
                                f'<c r="{address}" t="inlineStr"><is><t>{v}</t></is></c>')
            cache+=f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>'
        return f"<c:{t}Ref><c:f>{formula}</c:f><c:{t}Cache>{cache}</c:{t}Cache></c:{t}Ref>"

    def fill(color):
        return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    def font(size,color="181818"):
        return (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{size}">{fill(color)}'
                '<a:latin typeface="Helvetica Neue"/><a:ea typeface="PingFang SC"/></a:defRPr></a:pPr></a:p></c:txPr>')
    tag="scatterChart" if xy else "lineChart" if line else "barChart"
    setup=('<c:scatterStyle val="marker"/>' if xy else '<c:grouping val="standard"/>' if line else
           f'<c:barDir val="{"bar" if kind=="bar" else "col"}"/><c:grouping val="{"stacked" if stack else "clustered"}"/>')
    series=""
    for i,name in enumerate(spec["series"]):
        col=2*i+1 if xy else i+1
        color=("0C0C0C","666666")[i%2]
        series+=f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx>{ref(col,1,[name])}</c:tx>'
        if line or xy:
            stroke="<a:noFill/>" if xy else fill(color)
            series+=f'<c:spPr><a:ln w="19050">{stroke}</a:ln></c:spPr><c:marker><c:symbol val="circle"/><c:size val="5"/><c:spPr>{fill(color)}<a:ln>{fill(color)}</a:ln></c:spPr></c:marker>'
        else:
            body=fill("FFFFFF" if i and not stack else color)
            series+=f'<c:spPr>{body}<a:ln w="12700">{fill(color)}</a:ln></c:spPr>'
        if xy:
            x,y=rows[i]["values"]
            series+=f'<c:xVal>{ref(col-1,2,[x],True)}</c:xVal><c:yVal>{ref(col,2,[y],True)}</c:yVal>'
        else:
            series+=f'<c:cat>{ref(0,2,[r["label"] for r in rows])}</c:cat><c:val>{ref(col,2,[r["values"][i] for r in rows],True)}</c:val>'
        if line or xy:
            series+='<c:smooth val="0"/>'
        series+="</c:ser>"
    pos="ctr" if stack else "t" if line or xy else "outEnd"
    labels=(f'<c:dLbls>{font(1100,"FFFFFF" if stack else "181818")}<c:dLblPos val="{pos}"/>'
            f'<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="{int(xy)}"/></c:dLbls>')
    gap="" if line or xy else f'<c:gapWidth val="90"/><c:overlap val="{100 if stack else 0}"/>'
    axes=""
    for i in range(2):
        axis="valAx" if i or xy else "catAx"
        side=("lb" if kind=="bar" else "bl")[i]
        scale='<c:min val="0"/>' if axis=="valAx" else ""
        axes+=(f'<c:{axis}><c:axId val="{i+1}"/><c:scaling><c:orientation val="minMax"/>{scale}</c:scaling>'
               f'<c:delete val="0"/><c:axPos val="{side}"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
               f'<c:tickLblPos val="nextTo"/><c:spPr><a:ln w="6350">{fill("666666")}</a:ln></c:spPr>'
               f'{font(1050)}<c:crossAx val="{2-i}"/><c:crosses val="autoZero"/></c:{axis}>')
    legend="" if xy or len(spec["series"])==1 else f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>{font(1100)}</c:legend>'
    xml=(f'<c:chartSpace xmlns:c="{drawing}chart" xmlns:a="{drawing}main" xmlns:r="{rel}"><c:chart><c:autoTitleDeleted val="1"/>'
         f'<c:plotArea><c:layout/><c:{tag}>{setup}<c:varyColors val="0"/>{series}{labels}{gap}<c:axId val="1"/><c:axId val="2"/></c:{tag}>'
         f'{axes}</c:plotArea>{legend}<c:plotVisOnly val="1"/></c:chart><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
         '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>')
    body="".join(f'<row r="{i}">'+''.join(cells[k] for k in sorted(cells) if k[0]==i)+'</row>' for i in sorted({k[0] for k in cells}))
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as book:
        def put(path,text):
            book.writestr(zipfile.ZipInfo(path),text.encode())
        put("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        for path,role,target in (("_rels/.rels","officeDocument","xl/workbook.xml"),("xl/_rels/workbook.xml.rels","worksheet","worksheets/sheet1.xml")):
            put(path,f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/{role}" Target="{target}"/></Relationships>')
        put("xl/workbook.xml",f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        put("xl/worksheets/sheet1.xml",f'<worksheet xmlns="{sheet}"><sheetData>{body}</sheetData></worksheet>')
    return xml.encode(), stream.getvalue()


def check_chart_parts(spec,xml,book):
    # Positive byte allowlist includes references, caches, workbook headers and ZIP trailer.
    expected,workbook=chart_parts(spec)
    header=b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
    if xml not in (expected,header+expected) or book!=workbook or len(book)>262144:
        raise ValueError("CHART_PAYLOAD")


def audit_charts(z, plan_path, project=None, audience=None):
    from pathlib import PurePosixPath
    ns=dict(a="http://schemas.openxmlformats.org/drawingml/2006/main",
            p="http://schemas.openxmlformats.org/presentationml/2006/main",
            c="http://schemas.openxmlformats.org/drawingml/2006/chart",
            r="http://schemas.openxmlformats.org/officeDocument/2006/relationships")
    def require(ok):
        if not ok:
            raise ValueError("CHART_BINDING")
    def rid(node):
        return node.attrib["{"+ns["r"]+"}id"]
    def read(path):
        raw=z.read(path)
        require(b"<!" not in raw and b"\x00" not in raw)
        return ET.fromstring(raw)
    names=z.namelist()
    plan=chart_json(plan_path) if plan_path else {}
    pages=[(i,x) for i,x in enumerate(plan.get("slides",[]),1) if "chartSpec" in x]
    members={n for n in names if n.lower().startswith(("ppt/charts/","ppt/embeddings/"))}
    if not members and not pages:
        return set()
    require(pages and len(names)==len(set(n.casefold() for n in names)) and len(names)<=10000
            and sum(i.file_size for i in z.infolist())<=500000000)
    for info in z.infolist():
        require(info.file_size<=100000000 and not info.extra and not info.comment and not info.flag_bits&1
                and info.filename==str(PurePosixPath(info.filename)) and not re.search(r"[%\\:]|^/|\.\.",info.filename))
    root=plan_path.resolve().parents[1]
    require(project is None or project==root)
    control=root/"_archive_and_scripts/control/project-scope.json"
    require(control.resolve()==control and plan["inputHashes"][str(control)]==hashlib.sha256(control.read_bytes()).hexdigest())
    scope=chart_json(control)
    gate=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_gate_check.py"),
                         "--scope-root",str(root),"--json"],capture_output=True)
    require(gate.returncode==0 and json.loads(gate.stdout)["passed"])
    require(plan["previewLockGate"].get("lockFileName","style-preview.lock.json")=="style-preview.lock.json")
    lock=chart_json(plan_path.parent/"style-preview.lock.json")
    from datetime import date
    require(date.fromisoformat(lock["approvedDate"])<=date.today())
    if plan["mode"]=="final":
        require(not lock.get("synthetic") and not lock["approvedBy"].startswith("TEST-"))
    deck={"master-proposal":"06","market-research":"01","product-planning":"02"}[plan["deckType"]]
    specs=chart_sources(root,scope,deck)
    require(len(pages)==len(specs))
    for spec in specs:
        item,=[x for x in scope["inputs"] if x["id"]==spec["source"]]
        require(plan["inputHashes"][str(root/item["path"])]==spec["digest"]
                and (audience is None or spec["audience"]==audience))
    result=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_pptx_build.py"),
                           "--plan",str(plan_path),"--verify-lock-only","--json"],capture_output=True)
    require(result.returncode==0 and json.loads(result.stdout)["passed"])
    from jewelry_deck_qa import verify_editorial_charts
    try:
        editorial_charts=verify_editorial_charts(z,plan,root,pages,audience)
    except (ValueError,KeyError,IndexError,AttributeError,TypeError,ArithmeticError,OSError) as exc:
        raise ValueError("CHART_BINDING") from exc
    ct=read("[Content_Types].xml")
    types={x.get("PartName",x.get("Extension")):x.get("ContentType") for x in ct}
    require(len(types)==len(ct) and types["xlsx"]=="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    def rels(path):
        nodes=read(path)
        links={x.attrib["Id"]:(x.attrib["Type"],x.attrib["Target"]) for x in nodes}
        require(len(links)==len(nodes) and all(set(x.attrib)=={"Id","Type","Target"} for x in nodes))
        return links
    order=read("ppt/presentation.xml").findall("p:sldIdLst/p:sldId",ns)
    links=rels("ppt/_rels/presentation.xml.rels")
    require(len(order)==len(plan["slides"]) and all(links[rid(x)]==(ns["r"]+"/slide",f"slides/slide{i}.xml")
                                                 for i,x in enumerate(order,1)))
    allowed=set()
    used=set()
    edges=set()
    for n,(i,page) in enumerate(pages,1):
        spec=page["chartSpec"]
        require(page["title"]=={"price":"竞品价格（元）","weight":"竞品克重（克）","cost":"成本与毛利额（元）",
                                 "gold":"金价走势（元/克）","position":"单价（元）与客群渗透率（%）"}[spec["topic"]])
        require(spec in specs and spec["topic"] not in used and page["slideNo"]==i and page["layoutType"]=="native_chart")
        used.add(spec["topic"])
        slide=read(f"ppt/slides/slide{i}.xml")
        require(page["title"] in [x.text for x in slide.findall(".//a:t",ns)])
        require(not any(e.get("hidden") in ("1","true") or e.get("show")=="0" for e in slide.iter()))
        frame,=slide.findall(".//p:graphicFrame",ns)
        data=frame.find("a:graphic/a:graphicData",ns)
        require(len(data)==1 and data.get("uri")==ns["c"] and data[0].tag=="{"+ns["c"]+"}chart")
        xfrm=frame.find("p:xfrm",ns)
        require(not xfrm.attrib and [int(xfrm[k].attrib[v]) for k,v in ((0,"x"),(0,"y"),(1,"cx"),(1,"cy"))]
                ==[int(v*914400) for v in spec["box"]])
        require(not slide.findall(".//p:pic",ns) and not slide.findall(".//p:grpSp",ns))
        if not editorial_charts:
            require(len(slide.findall(".//p:sp",ns))==3)
        for shape in slide.findall(".//p:sp",ns):
            off=shape.find("p:spPr/a:xfrm/a:off",ns)
            ext=shape.find("p:spPr/a:xfrm/a:ext",ns)
            require(int(off.get("y"))>=6.56*914400 or int(off.get("y"))+int(ext.get("cy"))<=1.78*914400)
        chart=f"ppt/charts/chart{n}.xml"
        book=f"ppt/embeddings/Microsoft_Excel_Sheet{n}.xlsx"
        cr=f"ppt/charts/_rels/chart{n}.xml.rels"
        sr=f"ppt/slides/_rels/slide{i}.xml.rels"
        require(rels(sr)[rid(data[0])]==(ns["r"]+"/chart","../charts/chart%d.xml"%n))
        require(rels(cr)=={"rId1":(ns["r"]+"/package","../embeddings/Microsoft_Excel_Sheet%d.xlsx"%n)})
        require(types["/"+chart]=="application/vnd.openxmlformats-officedocument.drawingml.chart+xml" and "/"+book not in types)
        edges.update(((sr,rid(data[0])),(cr,"rId1")))
        check_chart_parts(spec,z.read(chart),z.read(book))
        allowed.update((chart,book,cr))
    require(allowed==members)
    # Reject trailing data and local-header gaps, including hidden extra records.
    import struct
    fp=z.fp
    fp.seek(-22,2)
    require(fp.read(4)==b"PK\x05\x06" and not z.comment)
    offset=0
    for info in sorted(z.infolist(),key=lambda x:x.header_offset):
        require(info.header_offset==offset and not info.flag_bits&8 and info.compress_type in (0,8))
        fp.seek(offset)
        head=fp.read(30)
        size,extra=struct.unpack_from("<HH",head,26)
        require(not extra and fp.read(size)==info.filename.encode() and head[:4]==b"PK\x03\x04"
                and struct.unpack_from("<III",head,14)==(info.CRC,info.compress_size,info.file_size))
        offset=fp.tell()+info.compress_size
    require(offset==z.start_dir)
    for name in names:
        if name.endswith(".rels"):
            for link in read(name):
                if re.search(r"charts/|embeddings/|\.xlsx",link.get("Target",""),re.I) or link.get("Type","").endswith(("/package","/chart")):
                    require((name,link.get("Id")) in edges)
        if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
            require(len(read(name).findall(".//c:chart",ns))==int(any(name==f"ppt/slides/slide{i}.xml" for i,_ in pages)))
    return {n for n in allowed if n.endswith(".xlsx")}


def verify_delivery_deck(root, path, item, partial, scope, revoked=None):
    def bound(key):
        rel = Path(item[key])
        f = root/rel
        if rel.is_absolute() or ".." in rel.parts or f.resolve()!=f or not f.is_file() or _sha256_file(f)!=item[key+"Sha256"]:
            raise ValueError("BOUND_"+key.upper())
        return f
    plan_path, qa_path = bound("plan"),bound("qa")
    plan = json.loads(plan_path.read_text())
    qa = json.loads(qa_path.read_text())
    if any("chartSpec" in sl for sl in plan["slides"]) and (revoked is None or any(x["sha256"] in revoked for x in scope["inputs"])):
        raise ValueError("CHART_REVOKED")
    if (qa["visualQaStatus"]!="RENDERED" or qa["passed"] is not True or qa["degraded"] is not False
            or qa["pptxSha256"]!=_sha256_file(path) or qa["planSha256"]!=item["planSha256"]
            or qa["slideCount"] != len(plan["slides"]) or len(qa["renderedPages"])!=qa["slideCount"]
            or qa["renderedPageHashes"]!=item["pageHashes"] or len(item["pageHashes"])!=qa["slideCount"]
            or plan["filename"] != path.name or plan["passed"] is not True or plan["mode"]!="final"):
        raise ValueError("L2_BINDING")
    for page,expected in zip(qa["renderedPages"],item["pageHashes"]):
        f = Path(page)
        if f.resolve()!=f or root not in f.parents or not f.is_file() or _sha256_file(f)!=expected:
            raise ValueError("L2_PAGE_DRIFT")
    with zipfile.ZipFile(path) as z:
        try:
            backfill.recheck(plan,z,root,revoked or (),item["audience"])
            if not scope.get("visualHash") and plan.get("backfill",{}).get("slots"):
                raise ValueError("图槽须绑定独立冻结件")
        except (KeyError,ValueError,OSError,TypeError,AttributeError,ArithmeticError,IndexError) as exc:
            raise ValueError("XDECK-01 "+str(exc)) from exc
        audit_charts(z,plan_path,root,item["audience"])
        for name in z.namelist():
            if name.startswith("ppt/media/") and not name.endswith("/"):
                PngRgbaStream(z.read(name)).verify_full()
    if partial:
        if plan.get("buildState")!="FORMAL_PROPOSAL" or qa.get("deliveryReady") is not False:
            raise ValueError("FALSE_FULL")
        cover = "部分交付 " + "、".join(scope["modules"]) + " · 排除 " + "、".join(scope["excluded"])
        with zipfile.ZipFile(path) as z:
            text = "".join(ET.fromstring(z.read("ppt/slides/slide1.xml")).itertext())
        if cover not in text or "全案" in text or "LOCKED-S6" in text:
            raise ValueError("PARTIAL_COVER")
    elif "edition" in plan:
        if (qa.get("editionReady") is not True or qa.get("deliveryReady") is not False
                or not qa.get("requiresPair") or plan.get("buildState")!="FINAL_APPROVED"):
            raise ValueError("FULL_EDITION_APPROVAL")
    elif qa.get("deliveryReady") is not True or plan.get("buildState")!="FINAL_APPROVED":
        raise ValueError("FULL_APPROVAL")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="jwl-live-") as render:
        rc,live,_=_run_sibling_json(QA_SCRIPT,["--plan",str(plan_path),"--pptx",str(path),
                       "--require-visual-render","--out-dir",render,"--json"])
        if (rc or not live or not live["passed"] or live.get("visualQaStatus")!="RENDERED"
                or ("edition" in plan and (live.get("editionReady") is not True or live.get("deliveryReady") is not False))
                or live.get("renderedPageHashes")!=item["pageHashes"]):
            raise ValueError("LIVE_L2_DRIFT")
    for script,argv in (("jewelry_pptx_build.py",["--verify-lock-only"]),):
        rc,report,_ = _run_sibling_json(PACK_DIR/"scripts"/script,["--plan",str(plan_path),*argv,"--json"])
        if rc or not report or not report["passed"]:
            raise ValueError("LIVE_"+script)


def main() -> int:
    args = build_parser().parse_args()
    if args.audit_v3 and args.project_root:
        spec = json.loads(args.audit_v3.read_text(encoding="utf-8"))
        rep = audit_v3_project(
            args.project_root,
            spec["seriesName"],
            spec.get("skus", []),
            scope=spec.get("scope", "full"),
        )
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] else 1
    release = args.formal_deliverables or args.scoped_acceptance
    if (release and args.inspect_inventory) or (args.formal_deliverables and args.scoped_acceptance) or ((release or args.inspect_inventory) and not args.project_root):
        return 2
    if args.inspect_inventory:
        args.formal_deliverables = True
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

    if args.as_of_date:
        try:
            date.fromisoformat(args.as_of_date)
        except ValueError:
            print(f"[ERROR] --as-of-date 格式非法（须为 YYYY-MM-DD）：{args.as_of_date}", file=sys.stderr)
            return 2

    if args.project_root:
        root = args.project_root.expanduser().resolve()
        if not root.is_dir():
            print(f"[ERROR] 项目目录不存在：{root}", file=sys.stderr)
            return 2
        if release:
            cmd = ["--scope-root", str(root), "--release", "--json"]
            if args.approval_list:
                cmd.extend(["--approval-list",str(args.approval_list)])
            rc, result, detail = _run_sibling_json(Path(__file__).with_name("jewelry_gate_check.py"),cmd)
            if rc or not result or not result.get("passed"):
                all_errors.extend((result or {}).get("errors") or ["[SCOPE_REQUIRED] " + detail])
            else:
                scope = result["scope"]
                revoked = chart_json(args.approval_list).get("revokedHashes")
                if (len(scope["modules"]) == 7) == args.scoped_acceptance:
                    all_errors.append("[RELEASE_SCOPE_MISMATCH]")
                for product in scope["deliverables"]:
                    for flag in ("videoRequired","turntableRequired","wearingRequired"):
                        if product[flag]:
                            cli_switches[flag] = True
                for product in scope["deliverables"]:
                    roles = {a["purpose"] for a in scope["verifiedFiles"].values() if product["id"] in a["deliverableIds"]}
                    for role in ("video","turntable","wearing","scene","display"):
                        if product[role+"Required"] and role not in roles:
                            all_errors.append("[OUTPUT_ROLE_MISSING] "+product["id"]+" "+role)
                dual_plans=[]
                for name,item in scope["verifiedFiles"].items():
                    path = root / name
                    ext = path.suffix.lower()
                    if ext in VALID_IMAGE_EXTS and item["purpose"] not in ("3B","drawing"):
                        try:
                            delivery_pixels(path.read_bytes(),path.name)
                            if item["purpose"] in ("vi","packaging","prop","visual","render") and (
                                item["purpose"] in ("vi","packaging","prop") or re.search(r"佩戴|手部|服饰|陈列|场景|包装|手提袋|柜|wear|scene|display|packag",path.stem,re.I)):
                                raise ValueError("场景须按 wearing/scene/display 逐图核对工单")
                        except (ValueError,OSError,subprocess.SubprocessError) as exc:
                            all_errors.append("[DELIVERY_PIXELS] "+name+" "+str(exc))
                    if ext in VALID_IMAGE_EXTS and not _is_valid_image_magic(path):
                        all_errors.append("[INVALID_OUTPUT_IMAGE] "+name)
                    if ext == ".stl" and not _is_valid_stl(path):
                        all_errors.append("[INVALID_OUTPUT_STL] "+name)
                    if item["purpose"] in ("video","turntable") and ext != ".mp4":
                        all_errors.append("[VIDEO_FORMAT] "+name)
                    if item["purpose"] in ("wearing","scene","display") and ext not in VALID_IMAGE_EXTS:
                        all_errors.append("[IMAGE_FORMAT] "+name)
                    if ext == ".mp4":
                        if not item.get("audioHash"):
                            all_errors.append("[VIDEO_AUDIO] 缺签版声音摘要")
                        rc, result = audit_video(path,expected_duration=None,
                            require_ffprobe=True,sound_path=root/"control/audio"/(item["sha256"]+".json"),sound_hash=item.get("audioHash"),
                            sound_context=dict(projectId=scope["projectId"],rev=item["revision"],object=item["skuIds"][0] if len(item["skuIds"])==1 else item.get("object")))
                        if rc or result["degraded"]:
                            all_errors.extend(result["errors"] or ["[VIDEO_DEGRADED] "+name])
                    if ext == ".pptx":
                        try:
                            verify_delivery_deck(root,path,item,args.scoped_acceptance,scope,revoked)
                            verified_plan=json.loads((root/item["plan"]).read_bytes())
                            if verified_plan["deckType"]=="master-proposal":
                                dual_plans.append(verified_plan)
                        except (KeyError,OSError,ValueError,TypeError,AttributeError,zipfile.BadZipFile,ET.ParseError,IndexError,ArithmeticError,RuntimeError) as exc:
                            all_errors.append("[DECK_BINDING] "+name+" "+str(exc))
                    elif ext not in {".png",".stl",".mp4",".json",".md",".txt",".csv"}:
                        all_errors.append("[UNVERIFIED_FORMAT] "+name)
                    elif ext in {".md",".txt",".csv",".json"}:
                        try:
                            text = path.read_text(encoding="utf-8")
                            if not text.strip() or re.search(r"(?i)\x00|data:[^,]*;base64|/Users/|00-reference-readonly|[A-Za-z0-9+/]{1024,}",text):
                                all_errors.append("[PRIVATE_TEXT] "+name)
                            if ext==".json":
                                json.loads(text)
                        except (OSError,ValueError):
                            all_errors.append("[OUTPUT_TEXT] "+name)
                    elif ext == ".png" and any(mark in path.read_bytes() for mark in (b"eXIf",b"tEXt",b"iTXt",b"zTXt")):
                        all_errors.append("[IMAGE_METADATA] "+name)
                if dual_plans and ((root/"control/truth.json").exists() or any("edition" in p for p in dual_plans)):
                    from v2.editorial import pair
                    try:
                        pair(dual_plans)
                    except (ValueError,KeyError,TypeError) as exc:
                        all_errors.append("[06_PAIR] "+str(exc))
                if cli_switches.get("wearingRequired") and not any(a["purpose"] == "wearing" for a in scope["verifiedFiles"].values()):
                    all_errors.append("[WEARING_TASK_REQUIRED]")
                if any(a["purpose"] in ("wearing","scene","display") for a in scope["verifiedFiles"].values()) or any(root.rglob("job.json")) or any(any(p[f] for f in ("wearingRequired","sceneRequired","displayRequired")) for p in scope["deliverables"]):
                    jobs = scan_manual_jobs(root, require_all_approved=True, write_job_audits=False)
                    approved_hashes = {(_sha256_file(root / job["returnedAsset"]),job["skuCode"],job["revision"],job["projectId"],job["jobType"],job["audit"].get("fusion",{}).get("binding")) for job in jobs["jobs"]
                                       if job.get("status")=="APPROVED" and job.get("returnedAsset")}
                    for item in scope["verifiedFiles"].values():
                        if item["purpose"] in ("wearing","scene","display") and (not item["skuIds"] or any(
                            (item["sha256"],sku,item["revision"],scope["projectId"],{"wearing":"wearing_shot","scene":"fixed_scene_hard_mask","display":"display_unboxing"}[item["purpose"]],item.get("fusionHash")) not in approved_hashes for sku in item["skuIds"])):
                            all_errors.append("[JOB_OUTPUT_DRIFT]")
                    if not jobs["allApproved"]:
                        all_errors.extend(jobs["errors"] or ["[JOB_APPROVAL_REQUIRED]"])
            if args.scoped_acceptance:
                modes.append("scoped_acceptance")
                args.check_hygiene = True
            else:
                args.ppt_set = "six-decks"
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
        # P0-R11: standalone --formal-deliverables ALWAYS runs full audit_hygiene() jointly
        if not explicit_sub or args.check_hygiene or args.formal_deliverables:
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
                require_approval=release,
                check_review_staging=("hygiene" not in checks),
                allow_review_staging=bool(args.allow_review_staging),
                as_of_date=args.as_of_date,
            )
            checks["deliverables"] = res
            all_errors.extend(res["errors"])
            all_warnings.extend(res["warnings"])
            if res.get("degraded"):
                degraded = True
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
            as_of_date=args.as_of_date,
        )
        checks["scan_jobs"] = jres
        all_errors.extend(jres["errors"])
        all_warnings.extend(jres["warnings"])
        if jres.get("degraded"):
            degraded = True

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

    if release and not all_errors:
        rc, current, detail = _run_sibling_json(GATE_SCRIPT,cmd)
        if rc or not current or current.get("scope")!=scope:
            all_errors.append("[REVIEW_DRIFT] 审阅期间上游或交付物已改变")
    if release and (degraded or args.allow_review_staging):
        all_errors.append("[FORMAL_DEGRADED]")
    passed = len(all_errors) == 0 and exit_code == 0
    if exit_code == 0 and not passed:
        exit_code = 1

    verified_checks = [m for m in modes if not (m == "video" and degraded)]
    skipped_checks: list[str] = []
    if (checks.get("video") or {}).get("degraded"):
        skipped_checks.append("ffprobe_video_spec")
    for dr in ((checks.get("deliverables") or {}).get("degradedReasons") or []):
        if dr not in skipped_checks:
            skipped_checks.append(dr)
    if (checks.get("scan_jobs") or {}).get("degraded"):
        skipped_checks.append("scan_jobs_degraded_audit")
    staging_override_used = bool(
        (checks.get("hygiene") or {}).get("reviewStagingOverride")
        or (checks.get("deliverables") or {}).get("reviewStagingOverride")
    )
    scan_jobs_unready = bool("scan_jobs" in checks and not (checks["scan_jobs"].get("allApproved") is True))
    delivery_ready = bool(args.formal_deliverables and not args.inspect_inventory and not args.scoped_acceptance and passed and not degraded and not staging_override_used and not scan_jobs_unready)

    report = {
        "passed": passed,
        "modes": modes,
        "scopedAccepted": bool(args.scoped_acceptance and passed),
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
