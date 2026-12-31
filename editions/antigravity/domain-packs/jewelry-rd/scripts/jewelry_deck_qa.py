#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 offline PPTX L1 geometry/table/OOXML/compliance QA & optional L2 visual render gate.
100% Python 3 standard library for L1 QA; optional LibreOffice (`soffice`) + `pdftoppm` for L2 rendering
with stale PNG cleanup, page-count reconciliation & unified degradation output contract.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
GATES_PATH = PACK_DIR / "references/engineering-gates.json"
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}

EMU_PER_PT = 12700.0
PLACEHOLDER_RE = re.compile(
    r"(?:\bTBD\b|\bTODO\b|\bXXXX+\b|Lorem\s+ipsum|\[待填\]|\[系列代号\]|\[系列名称\]|¥___|"
    r"\[UNKNOWN(?::[^\]]*)?\]|\[待解锁见备注\]|\[UNVERIFIED_NEEDS_BENCH_TEST\]|"
    r"\[ESTIMATE_NEEDS_FACTORY_QUOTE\]|\[未填(?:写)?\]|\[待确认\]|YYYY-MM-DD|___+)",
    re.IGNORECASE,
)
DRAFT_TOLERATED_MARKER_RE = re.compile(
    r"^(?:\[UNKNOWN(?::[^\]]*)?\]|\[待解锁见备注\]|\[UNVERIFIED_NEEDS_BENCH_TEST\]|\[ESTIMATE_NEEDS_FACTORY_QUOTE\])$",
    re.IGNORECASE,
)
UNFILLED_STATE_FULL_RE = re.compile(r"^(?:未填|未填写|待填|待确认|待补充|待定|暂无|缺失)$")
UNFILLED_STATE_KV_RE = re.compile(r"[:：]\s*(?:未填|未填写|待填|待确认|待补充|待定|暂无|缺失)(?:$|[，。；;\s|])")
NEED_UNLOCK_RE = re.compile(r"\[NEED_UNLOCK(?::[^\]]*)?\]", re.IGNORECASE)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
CJK_GAP_RE = re.compile(r"(?<=[\u4e00-\u9fff])[\s\t·•・]+(?=[\u4e00-\u9fff])")
CLAUSE_SPLIT_RE = re.compile(r"[，。；！？!?;\n]+")
RESEARCH_SLIDE_HINT_RE = re.compile(r"(?:市场调研|市场分析|竞品拆解|社媒词频|痛点统计|客群画像|TAM|SAM|SOM)")


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def _resolve_deck_type_for_qa(pptx_path: Path, plan: dict | None) -> str | None:
    aliases: dict[str, str] = {}
    fn_to_id: dict[str, str] = {}
    if BLUEPRINTS_PATH.is_file():
        try:
            bp = json.loads(BLUEPRINTS_PATH.read_text(encoding="utf-8"))
            aliases = dict(bp.get("legacyDeckAliases") or {})
            for d in bp.get("decks") or []:
                if isinstance(d, dict) and d.get("filename") and d.get("deckId"):
                    fn_to_id[str(d["filename"])] = str(d["deckId"])
            for lfn, mapped in (bp.get("legacyDeliverableSetMap") or {}).items():
                if isinstance(mapped, list) and len(mapped) == 1:
                    fn_to_id.setdefault(str(lfn), str(mapped[0]))
        except (OSError, ValueError):
            pass
    if isinstance(plan, dict):
        raw_dt = str(plan.get("deckType") or "").strip()
        if raw_dt:
            return aliases.get(raw_dt, raw_dt)
    return fn_to_id.get(pptx_path.name)


def probe_image_bytes_wh(data: bytes) -> tuple[int, int] | None:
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


def find_visual_tools() -> dict:
    if os.environ.get("JEWELRY_FORCE_NO_SOFFICE") == "1":
        soffice = None
        pdftoppm = None
    else:
        soffice = shutil.which("soffice") or (
            "/Applications/LibreOffice.app/Contents/MacOS/soffice"
            if Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").is_file()
            else None
        )
        pdftoppm = shutil.which("pdftoppm")
    return {
        "soffice": soffice,
        "pdftoppm": pdftoppm,
        "playwrightCli": shutil.which("playwright-cli"),
        "powerpointApp": Path("/Applications/Microsoft PowerPoint.app").exists(),
    }


def estimate_text_height_pt(text: str, box_w_pt: float, font_pt: float, line_spacing: float = 1.4) -> float:
    if not text.strip() or box_w_pt <= 1.0:
        return 0.0
    usable_w = max(font_pt, box_w_pt - 10.0)
    total_lines = 0
    for para in text.splitlines():
        if not para.strip():
            total_lines += 1
            continue
        cjk_n = len(re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", para))
        other_n = max(0, len(para) - cjk_n)
        est_w = cjk_n * font_pt * 1.02 + other_n * font_pt * 0.56
        total_lines += max(1, math.ceil(est_w / usable_w))
    return total_lines * font_pt * line_spacing


def boxes_overlap_pt(a: tuple[float, float, float, float], b: tuple[float, float, float, float], tol: float = 4.0) -> bool:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix = min(ax2, bx2) - max(ax1, bx1)
    iy = min(ay2, by2) - max(ay1, by1)
    return ix > tol and iy > tol


def _resolve_slide_copy_context(copy_context: str, plan: dict | None, slide_idx: int, slide_text: str) -> str:
    if copy_context != "auto":
        return copy_context
    if not plan:
        return "public_copy"
    raw_dt = str(plan.get("deckType") or "").strip()
    if raw_dt in ("market-research", "product-planning"):
        return "research"
    if raw_dt in ("product-design", "3d-prototyping", "design-3d-proposal"):
        return "internal_review"
    if raw_dt == "master-proposal":
        slides = plan.get("slides") or []
        plan_title = ""
        if 1 <= slide_idx <= len(slides) and isinstance(slides[slide_idx - 1], dict):
            plan_title = str(slides[slide_idx - 1].get("title") or "")
        if RESEARCH_SLIDE_HINT_RE.search(plan_title) or RESEARCH_SLIDE_HINT_RE.search(slide_text[:120]):
            return "research"
        return "public_copy"
    return "public_copy"


def _normalize_compliance_views(raw_text: str) -> tuple[str, str]:
    norm = ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", raw_text))
    compact = CJK_GAP_RE.sub("", norm)
    return norm, compact


def _is_meta_compliance_context(clause: str, start: int, end: int, exempt_cfg: dict) -> bool:
    before = clause[:start]
    after = clause[end:]
    pref_pat = exempt_cfg.get("metaCompliancePrefix", "")
    suff_pat = exempt_cfg.get("metaComplianceSuffix", "")
    if pref_pat and re.search(pref_pat, before):
        return True
    if suff_pat and re.search(suff_pat, after):
        return True
    return False


def _scan_placeholder_markers(
    raw_text: str,
    slide_no: int,
    is_draft_plan: bool,
    location_label: str = "",
) -> tuple[list[str], list[str]]:
    """P1-R04: NFKC-normalized placeholder, [UNKNOWN], unfilled state & formal forbidden marker scanner."""
    errs: list[str] = []
    warns: list[str] = []
    loc = f"（{location_label}）" if location_label else ""
    norm, _ = _normalize_compliance_views(raw_text)
    seen_hits: set[str] = set()

    for m in PLACEHOLDER_RE.finditer(norm):
        hit = m.group(0)
        hkey = hit.upper()
        if hkey in seen_hits:
            continue
        seen_hits.add(hkey)
        if is_draft_plan and DRAFT_TOLERATED_MARKER_RE.match(hit):
            warns.append(f"[DRAFT_UNKNOWN_MARKER_WARN] 第 {slide_no} 页{loc}草稿含未定标志：{hit}")
        else:
            errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未替换占位符/正式禁用标志：{hit}")

    stripped = norm.strip()
    if UNFILLED_STATE_FULL_RE.match(stripped):
        if is_draft_plan:
            warns.append(f"[DRAFT_UNFILLED_STATE_WARN] 第 {slide_no} 页{loc}草稿含未填状态：{stripped}")
        else:
            errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未填状态：{stripped}")
    else:
        m_kv = UNFILLED_STATE_KV_RE.search(norm)
        if m_kv:
            hit_kv = m_kv.group(0).strip()
            if is_draft_plan:
                warns.append(f"[DRAFT_UNFILLED_STATE_WARN] 第 {slide_no} 页{loc}草稿含未填键值：{hit_kv}")
            else:
                errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未填状态：{hit_kv}")
    return errs, warns


def _scan_slide_compliance(
    full_text: str,
    slide_no: int,
    gates: dict,
    slide_ctx: str,
    location_label: str = "",
) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    loc = f"（{location_label}）" if location_label else ""
    exempt_cfg = gates.get("advertisingExemptionPatterns") or {}
    promo_pat = exempt_cfg.get("legitimatePromo", "")
    norm_text, compact_text = _normalize_compliance_views(full_text)

    for m_nu in NEED_UNLOCK_RE.finditer(norm_text):
        if slide_ctx == "public_copy":
            errs.append(f"[PUBLIC_COPY_UNRESOLVED_CLAIM] 第 {slide_no} 页{loc}对外宣发内容残留未解锁标签：{m_nu.group(0)}")
        else:
            warns.append(f"[INTERNAL_COPY_UNRESOLVED_CLAIM_WARN] 第 {slide_no} 页{loc}内部/调研页含待解锁标签：{m_nu.group(0)}")

    # P0-R13: Separate meta-warning and violation dedup sets; judge context per-clause/per-span FIRST!
    emitted_err_keys: set[tuple[str, str]] = set()
    emitted_meta_warn_keys: set[tuple[str, str]] = set()
    terms_sorted = sorted(gates.get("advertisingForbiddenTerms", []), key=len, reverse=True)
    patterns = gates.get("advertisingForbiddenPatterns", [])

    for view_text in (norm_text, compact_text):
        for clause in CLAUSE_SPLIT_RE.split(view_text):
            if not clause.strip():
                continue
            matched_term_spans: list[tuple[int, int]] = []
            for term in terms_sorted:
                t_norm = ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", term))
                for m in re.finditer(re.escape(t_norm), clause):
                    s_i, e_i = m.start(), m.end()
                    if any(ps <= s_i and e_i <= pe for ps, pe in matched_term_spans):
                        continue
                    matched_term_spans.append((s_i, e_i))
                    key = ("term", t_norm)
                    if _is_meta_compliance_context(clause, s_i, e_i, exempt_cfg):
                        if slide_ctx == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] 第 {slide_no} 页{loc}含元合规拒绝表述（字面「{t_norm}」），"
                                "未误杀但建议对外宣发页删去字面违禁词"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM] 第 {slide_no} 页{loc}命中广告法/珠宝合规违禁词：{t_norm}")

            for rule in patterns:
                if isinstance(rule, dict):
                    pat_str = str(rule.get("pattern", ""))
                    cat = str(rule.get("category", "pattern")).strip() or "pattern"
                    label = str(rule.get("label", "广告法高危句式"))
                else:
                    pat_str = str(rule)
                    cat = "pattern"
                    label = "广告法高危句式"
                if not pat_str:
                    continue
                for m in re.finditer(pat_str, clause):
                    matched_txt = m.group(0)
                    key = (f"pat:{cat}", matched_txt)
                    if promo_pat and "秒杀" in matched_txt and re.search(promo_pat, clause) and not re.search(
                        r"秒杀[^，。；\n]{0,6}(?:竞品|大牌|同行|友商|专柜|一线|老牌|其他品牌|传统品牌)", clause
                    ):
                        continue
                    if _is_meta_compliance_context(clause, m.start(), m.end(), exempt_cfg):
                        if slide_ctx == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] 第 {slide_no} 页{loc}含元合规拒绝表述（字面「{matched_txt}」），"
                                "未误杀但建议对外宣发页规避字面风险"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM:{cat}] 第 {slide_no} 页{loc}命中{label}：{matched_txt}")

    for pat_str in gates.get("aiTellPatterns", []):
        if re.search(pat_str, norm_text):
            warns.append(f"[AI_TELL_DETECTED] 第 {slide_no} 页{loc}疑似命中 AI 模板句式（{pat_str}）")
    return errs, warns


def _make_l1_result(
    errors: list[str],
    warnings: list[str],
    slide_count: int,
    copy_context: str,
    effective_contexts: dict[str, str],
    verified_checks: list[str],
    skipped_checks: list[str],
    pptx_sha256: str | None = None,
    deck_type: str | None = None,
    plan_path: Path | None = None,
    plan_sha256: str | None = None,
    plan_content_sha256: str | None = None,
) -> dict:
    return {
        "passed": len(errors) == 0,
        "pptxSha256": pptx_sha256,
        "deckType": deck_type,
        "planPath": str(plan_path) if plan_path else None,
        "planSha256": plan_sha256,
        "planContentSha256": plan_content_sha256,
        "slideCount": slide_count,
        "copyContextMode": copy_context,
        "slideCopyContexts": effective_contexts,
        "errorCount": len(errors),
        "warningCount": len(warnings),
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
        "errors": errors,
        "warnings": warnings,
    }


def _extract_txbody_text(tx_elem: ET.Element) -> str:
    return "\n".join(
        "".join(t.text or "" for t in p.findall(".//a:t", NS))
        for p in tx_elem.findall("a:p", NS)
    ).strip()


def audit_package_members(zf):
    seen = set()
    if len(zf.infolist()) > 10000 or sum(x.file_size for x in zf.infolist()) > 500000000:
        raise ValueError("PACKAGE_SIZE")
    for item in zf.infolist():
        name = item.filename
        if name in seen or name.startswith("/") or ".." in name.split("/") or chr(92) in name:
            raise ValueError("DUPLICATE_OR_UNSAFE_MEMBER")
        seen.add(name)
        if item.comment or zf.comment or name.startswith(("customXml/","ppt/comments/","ppt/tags/","ppt/oleObjects/")):
            raise ValueError("PRIVATE_METADATA")
        if item.flag_bits & 1 or item.file_size > 100000000 or name.startswith(("ppt/embeddings/","ppt/activeX/")):
            raise ValueError("NESTED_MEDIA")
        raw = zf.read(item)
        if raw.startswith((b"PK\x03\x04",b"%PDF",b"BLENDER")) or name.endswith((".bin",".xls",".xlsx")):
            raise ValueError("NESTED_MEDIA")
        if name.startswith("ppt/media/"):
            if not raw.startswith(b"\x89PNG\r\n\x1a\n") or not name.lower().endswith(".png"):
                raise ValueError("UNVERIFIED_MEDIA")
            idx = 8
            while idx < len(raw):
                if idx+12>len(raw) or raw[idx+4:idx+8] not in (b"IHDR",b"PLTE",b"IDAT",b"IEND",b"pHYs",b"sRGB",b"gAMA",b"cHRM",b"tRNS"):
                    raise ValueError("MEDIA_METADATA")
                idx += 12+int.from_bytes(raw[idx:idx+4],"big")
            if idx != len(raw) or raw[-8:-4]!=b"IEND":
                raise ValueError("MEDIA_TRAILER")
        elif not name.endswith((".xml",".rels","/")):
            raise ValueError("UNVERIFIED_PART")
        if name.endswith(".rels"):
            for rel in ET.fromstring(raw):
                if rel.get("TargetMode") == "External" or re.match(r"(?i)([a-z]+:|//)",rel.get("Target","")):
                    raise ValueError("EXTERNAL_RELATION")
        if name.endswith(".xml"):
            node = ET.fromstring(raw)
            if node.get("show","1").lower() in ("false","0","off") or any(
                    re.search(r"(?i)data:[^,]{0,100};base64,|[a-z0-9+/]{1024,}|00-reference-readonly|/Users/",v)
                    for e in node.iter() for v in [e.text or "",*e.attrib.values()]):
                raise ValueError("PRIVATE_PRESENTATION_DATA")
        if name.endswith(".xml") and (b' show="0"' in raw or b"/Users/" in raw or b"_archive_and_scripts/control/" in raw):
            raise ValueError("PRIVATE_PRESENTATION_DATA")


def run_l1_static_qa(pptx_path: Path, plan_path: Path | None, copy_context: str = "auto") -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    verified_layouts = None
    plan: dict | None = None
    plan_sha256: str | None = None
    plan_content_sha256: str | None = None
    if plan_path and plan_path.is_file():
        plan_bytes = plan_path.read_bytes()
        plan_sha256 = hashlib.sha256(plan_bytes).hexdigest()
        plan = json.loads(plan_bytes.decode("utf-8"))
        if isinstance(plan, dict):
            raw_pc = str(plan.get("planContentSha256") or "").strip().lower()
            plan_content_sha256 = raw_pc or None
    deck_type = _resolve_deck_type_for_qa(pptx_path, plan)

    if not pptx_path.is_file():
        return _make_l1_result(
            [f"[PPTX_MISSING] 文件不存在：{pptx_path}"],
            [],
            0,
            copy_context,
            {},
            [],
            ["l1_ooxml_static_qa"],
            pptx_sha256=None,
            deck_type=deck_type,
            plan_path=plan_path,
            plan_sha256=plan_sha256,
            plan_content_sha256=plan_content_sha256,
        )

    import io
    raw_pptx_bytes = pptx_path.read_bytes()
    pptx_sha256 = hashlib.sha256(raw_pptx_bytes).hexdigest()
    gates = json.loads(GATES_PATH.read_text(encoding="utf-8"))
    presets = load_presets()
    dlim = presets.get("densityLimits") or {}
    geom = presets.get("layoutGeometry") or {}
    max_tbl_cols = int(dlim.get("maxTableCols", 8))
    max_tbl_rows = int(dlim.get("maxTableRows", 7))
    slack = float(geom.get("textOverflowSlackRatio", 1.12))

    allowed_hex: set[str] | None = None
    if plan and isinstance(plan.get("style", {}).get("palette"), dict):
        palette = plan["style"]["palette"]
        if plan["style"].get("layoutStyle", {}).get("presentation") == "swiss":
            palette = presets["presets"][0]["palette"]
        allowed_hex = {v.lstrip("#").upper() for v in palette.values()} | {"FFFFFF", "000000"}

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_pptx_bytes), "r")
    except (zipfile.BadZipFile, OSError):
        return _make_l1_result(
            ["[PPTX_CORRUPT] 非合法 OOXML ZIP 文件"],
            [],
            0,
            copy_context,
            {},
            [],
            ["l1_ooxml_static_qa"],
            pptx_sha256=pptx_sha256,
            deck_type=deck_type,
            plan_path=plan_path,
            plan_sha256=plan_sha256,
            plan_content_sha256=plan_content_sha256,
        )

    effective_contexts: dict[str, str] = {}
    verified_checks = [
        "ooxml_zip_integrity",
        "ooxml_content_types_and_rels",
        "shape_text_compliance_and_overflow",
        "native_table_compliance_and_density",
        "image_rels_and_aspect_ratio",
    ]
    with zf:
        names = set(zf.namelist())
        try:
            audit_package_members(zf)
        except (ValueError,ET.ParseError,zipfile.BadZipFile,RuntimeError) as exc:
            errors.append(f"[PACKAGE_POLICY] {exc}")
            return _make_l1_result(errors,warnings,0,copy_context,{},[],["l1_ooxml_static_qa"],pptx_sha256=pptx_sha256,deck_type=deck_type,plan_path=plan_path,plan_sha256=plan_sha256,plan_content_sha256=plan_content_sha256)

        # 0. Package-level OOXML structure verification
        if "[Content_Types].xml" not in names:
            errors.append("[OOXML_CONTENT_TYPES_MISSING] 缺少 [Content_Types].xml")
        else:
            try:
                ET.fromstring(zf.read("[Content_Types].xml"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_CONTENT_TYPES_INVALID] [Content_Types].xml XML 解析失败：{exc}")

        if "_rels/.rels" not in names:
            errors.append("[OOXML_PACKAGE_RELS_MISSING] 缺少 _rels/.rels")
        else:
            try:
                ET.fromstring(zf.read("_rels/.rels"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_PACKAGE_RELS_INVALID] _rels/.rels XML 解析失败：{exc}")

        pres_root = None
        if "ppt/presentation.xml" not in names:
            errors.append("[OOXML_INVALID] 缺少 ppt/presentation.xml")
        else:
            try:
                pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_INVALID] ppt/presentation.xml 解析失败：{exc}")

        pres_rels_map: dict[str, str] = {}
        if "ppt/_rels/presentation.xml.rels" not in names:
            errors.append("[OOXML_PRES_RELS_MISSING] 缺少 ppt/_rels/presentation.xml.rels")
        else:
            try:
                pr_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
                for rel in pr_root.findall("rel:Relationship", NS):
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "")
                    if rid and tgt:
                        pres_rels_map[rid] = tgt
            except ET.ParseError as exc:
                errors.append(f"[OOXML_PRES_RELS_INVALID] ppt/_rels/presentation.xml.rels 解析失败：{exc}")

        if pres_root is not None and pres_rels_map:
            for sld_id in pres_root.findall(".//p:sldId", NS):
                rid = sld_id.attrib.get(f"{{{NS['r']}}}id", "")
                if not rid or rid not in pres_rels_map:
                    errors.append(f"[OOXML_SLIDE_REL_BROKEN] presentation.xml 中 p:sldId 引用 {rid or 'EMPTY'} 缺失关系映射")
                else:
                    tgt = pres_rels_map[rid].lstrip("/")
                    if not tgt.startswith("ppt/"):
                        tgt = f"ppt/{tgt}"
                    if tgt not in names:
                        errors.append(f"[OOXML_SLIDE_TARGET_MISSING] presentation.xml 指向不存在的幻灯片：{tgt}")

        slide_entries = sorted(
            [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.search(r"slide(\d+)\.xml$", s).group(1)),
        )
        if not slide_entries:
            errors.append("[SLIDES_EMPTY] PPTX 中未包含任何幻灯片 XML")
        if plan and int(plan.get("slideCount", 0)) != len(slide_entries):
            errors.append(
                f"[SLIDE_COUNT_MISMATCH] 实际页数 {len(slide_entries)} 与大纲预期 {plan.get('slideCount')} 不一致"
            )

        plan_slides = (plan.get("slides") or []) if isinstance(plan, dict) else []
        plan_is_final = bool(isinstance(plan, dict) and plan.get("mode") == "final")
        plan_is_draft = bool(isinstance(plan, dict) and plan.get("mode") == "draft")

        used_media = set()
        for s_idx, s_name in enumerate(slide_entries, 1):
            try:
                root = ET.fromstring(zf.read(s_name))
            except ET.ParseError as exc:
                errors.append(f"[SLIDE_XML_INVALID] 第 {s_idx} 页 XML 解析失败：{exc}")
                continue

            rels_name = f"ppt/slides/_rels/{Path(s_name).name}.rels"
            rel_map: dict[str, str] = {}
            image_ids = set()
            if rels_name in names:
                try:
                    rel_root = ET.fromstring(zf.read(rels_name))
                    for rel in rel_root.findall("rel:Relationship", NS):
                        rid = rel.attrib.get("Id", "")
                        tgt = rel.attrib.get("Target", "")
                        if rid and tgt:
                            if rid in rel_map:
                                errors.append(f"[IMAGE_REL_DUPLICATE] {rid}")
                            if rel.get("Type","").endswith("/image") and rel.get("TargetMode","Internal") == "Internal":
                                image_ids.add(rid)
                            rel_map[rid] = tgt
                except ET.ParseError as exc:
                    errors.append(f"[SLIDE_RELS_XML_INVALID] 第 {s_idx} 页关系 XML 解析失败：{exc}")

            # Collect full slide text (shapes + native tables) for context resolution
            slide_texts: list[str] = []
            for sp in root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                if tx is not None:
                    ft = _extract_txbody_text(tx)
                    if ft:
                        slide_texts.append(ft)
            for gf in root.findall(".//p:graphicFrame", NS):
                for tc in gf.findall(".//a:tbl//a:tc", NS):
                    tx = tc.find("a:txBody", NS)
                    if tx is not None:
                        ft = _extract_txbody_text(tx)
                        if ft:
                            slide_texts.append(ft)

            slide_ctx = _resolve_slide_copy_context(copy_context, plan, s_idx, "\n".join(slide_texts))
            effective_contexts[f"slide{s_idx}"] = slide_ctx

            # 1. Text shapes: placeholders, compliance, EA font, palette, overflow, collision
            text_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
            for sp in root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                if tx is None:
                    continue
                full_text = _extract_txbody_text(tx)
                if not full_text:
                    continue

                p_errs, p_warns = _scan_placeholder_markers(full_text, s_idx, is_draft_plan=plan_is_draft)
                errors.extend(p_errs)
                warnings.extend(p_warns)

                c_errs, c_warns = _scan_slide_compliance(full_text, s_idx, gates, slide_ctx)
                errors.extend(c_errs)
                warnings.extend(c_warns)

                has_cjk = bool(re.search(r"[\u4e00-\u9fff]", full_text))
                ea_found = False
                max_font_pt = 14.0
                for rpr in tx.findall(".//a:rPr", NS):
                    if rpr.find("a:ea", NS) is not None:
                        ea_found = True
                    sz = rpr.attrib.get("sz")
                    if sz and sz.isdigit():
                        max_font_pt = max(max_font_pt, int(sz) / 100.0)
                    if allowed_hex is not None:
                        for clr in rpr.findall(".//a:srgbClr", NS):
                            val = clr.attrib.get("val", "").upper()
                            if val and val not in allowed_hex:
                                warnings.append(f"[PALETTE_DRIFT_WARN] 第 {s_idx} 页文本色 #{val} 不在锁定色板内")
                if has_cjk and not ea_found:
                    warnings.append(f"[EA_FONT_MISSING_WARN] 第 {s_idx} 页中文文本未显式声明 <a:ea> 东亚字体")

                xfrm = sp.find("p:spPr/a:xfrm", NS)
                if xfrm is not None:
                    off = xfrm.find("a:off", NS)
                    ext = xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        x_pt = int(off.attrib.get("x", "0")) / EMU_PER_PT
                        y_pt = int(off.attrib.get("y", "0")) / EMU_PER_PT
                        w_pt = int(ext.attrib.get("cx", "0")) / EMU_PER_PT
                        h_pt = int(ext.attrib.get("cy", "0")) / EMU_PER_PT
                        if ((plan or {}).get("style",{}).get("layoutStyle",{}).get("presentation") == "swiss"
                                and (x_pt < .73*72 or y_pt < .63*72 or x_pt+w_pt > 12.603*72 or y_pt+h_pt > 6.97*72)):
                            errors.append(f"[SAFE_MARGIN_VIOLATION] 第 {s_idx} 页文字越界")
                        est_h = estimate_text_height_pt(full_text, w_pt, max_font_pt)
                        if h_pt > 0 and est_h > h_pt * slack:
                            errors.append(
                                f"[TEXT_OVERFLOW_RISK] 第 {s_idx} 页文本框估算高 {round(est_h, 1)}pt 超过框高 {round(h_pt, 1)}pt"
                            )
                        if w_pt * h_pt < 960.0 * 540.0 * 0.70 and w_pt > 1.0 and h_pt > 1.0:
                            text_boxes.append((full_text[:16], (x_pt, y_pt, x_pt + w_pt, y_pt + h_pt)))

            # 2. Native tables (p:graphicFrame / a:tbl): placeholders, ad-law, NEED_UNLOCK, EA font, density & cell overflow
            for gf in root.findall(".//p:graphicFrame", NS):
                tbl = gf.find(".//a:tbl", NS)
                if tbl is None:
                    continue
                grid_cols = tbl.findall("a:tblGrid/a:gridCol", NS)
                trs = tbl.findall("a:tr", NS)
                n_cols = len(grid_cols) if grid_cols else max((len(tr.findall("a:tc", NS)) for tr in trs), default=0)
                n_data_rows = max(0, len(trs) - 1)
                if n_cols > max_tbl_cols or n_data_rows > max_tbl_rows:
                    errors.append(
                        f"[TABLE_DENSITY_EXCEEDED] 第 {s_idx} 页原生表格 {n_cols}列×{n_data_rows}数据行 超上限 ({max_tbl_cols}×{max_tbl_rows})"
                    )

                gf_xfrm = gf.find("p:xfrm", NS)
                if gf_xfrm is not None:
                    off = gf_xfrm.find("a:off", NS)
                    ext = gf_xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        tx_pt = int(off.attrib.get("x", "0")) / EMU_PER_PT
                        ty_pt = int(off.attrib.get("y", "0")) / EMU_PER_PT
                        tw_pt = int(ext.attrib.get("cx", "0")) / EMU_PER_PT
                        th_pt = int(ext.attrib.get("cy", "0")) / EMU_PER_PT
                        if tw_pt > 1.0 and th_pt > 1.0:
                            text_boxes.append(("<table:a:tbl>", (tx_pt, ty_pt, tx_pt + tw_pt, ty_pt + th_pt)))

                col_widths_pt = [
                    int(gc.attrib.get("w", "0")) / EMU_PER_PT for gc in grid_cols
                ]
                for r_idx, tr in enumerate(trs, 1):
                    row_h_pt = int(tr.attrib.get("h", "0")) / EMU_PER_PT
                    for c_idx, tc in enumerate(tr.findall("a:tc", NS), 1):
                        tx = tc.find("a:txBody", NS)
                        if tx is None:
                            continue
                        cell_txt = _extract_txbody_text(tx)
                        if not cell_txt:
                            continue
                        loc_lbl = f"表格R{r_idx}C{c_idx}"
                        p_errs, p_warns = _scan_placeholder_markers(
                            cell_txt, s_idx, is_draft_plan=plan_is_draft, location_label=loc_lbl
                        )
                        errors.extend(p_errs)
                        warnings.extend(p_warns)

                        c_errs, c_warns = _scan_slide_compliance(cell_txt, s_idx, gates, slide_ctx, location_label=loc_lbl)
                        errors.extend(c_errs)
                        warnings.extend(c_warns)

                        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", cell_txt))
                        ea_found = False
                        cell_font_pt = 11.0
                        for rpr in tx.findall(".//a:rPr", NS):
                            if rpr.find("a:ea", NS) is not None:
                                ea_found = True
                            sz = rpr.attrib.get("sz")
                            if sz and sz.isdigit():
                                cell_font_pt = max(cell_font_pt, int(sz) / 100.0)
                            if allowed_hex is not None:
                                for clr in rpr.findall(".//a:srgbClr", NS):
                                    val = clr.attrib.get("val", "").upper()
                                    if val and val not in allowed_hex:
                                        warnings.append(f"[PALETTE_DRIFT_WARN] 第 {s_idx} 页（{loc_lbl}）文本色 #{val} 不在锁定色板内")
                        if has_cjk and not ea_found:
                            warnings.append(f"[EA_FONT_MISSING_WARN] 第 {s_idx} 页（{loc_lbl}）中文未声明 <a:ea> 东亚字体")

                        if row_h_pt > 0 and (c_idx - 1) < len(col_widths_pt) and col_widths_pt[c_idx - 1] > 10.0:
                            est_ch = estimate_text_height_pt(cell_txt, col_widths_pt[c_idx - 1], cell_font_pt, line_spacing=1.25)
                            if est_ch > row_h_pt * 1.35:
                                errors.append(
                                    f"[TABLE_CELL_OVERFLOW_RISK] 第 {s_idx} 页（{loc_lbl}）估算高 {round(est_ch, 1)}pt 超过行高 {round(row_h_pt, 1)}pt"
                                )

            for i in range(len(text_boxes)):
                for j in range(i + 1, len(text_boxes)):
                    if boxes_overlap_pt(text_boxes[i][1], text_boxes[j][1]):
                        errors.append(
                            f"[TEXT_BOX_COLLISION] 第 {s_idx} 页元素发生几何重叠：{text_boxes[i][0]!r} <-> {text_boxes[j][0]!r}"
                        )

            # 3. Pictures: reference integrity, aspect ratio & role-count reconciliation
            embedded_targets: list[str] = []
            for pic in root.findall(".//p:pic", NS):
                blip = pic.find(".//a:blip", NS)
                rid = blip.attrib.get(f"{{{NS['r']}}}embed", "") if blip is not None else ""
                if not rid or rid not in rel_map:
                    errors.append(f"[IMAGE_REL_MISSING] 第 {s_idx} 页图片引用 {rid or 'UNKNOWN'} 缺失关系映射")
                    continue
                target = rel_map[rid].replace("../", "ppt/")
                if not target.startswith("ppt/"):
                    target = f"ppt/slides/{target}"
                if target not in names:
                    errors.append(f"[IMAGE_MEDIA_MISSING] 第 {s_idx} 页引用图片不存在于归档：{target}")
                    continue
                img_bytes = zf.read(target)
                if not img_bytes:
                    errors.append(f"[IMAGE_MEDIA_EMPTY] 第 {s_idx} 页图片载荷为空：{target}")
                    continue
                embedded_targets.append(target)
                used_media.add(target)
                wh = probe_image_bytes_wh(img_bytes)
                ext = pic.find("p:spPr/a:xfrm/a:ext", NS)
                off = pic.find("p:spPr/a:xfrm/a:off", NS)
                expected = plan_slides[s_idx-1] if s_idx <= len(plan_slides) else {}
                if expected.get("layoutType") == "full_bleed_hero":
                    if off is None or ext is None or any(abs(int(node.get(key,"0"))/914400-val)>.00001
                            for node,key,val in ((off,"x",0),(off,"y",0),(ext,"cx",13.333),(ext,"cy",7.5))):
                        errors.append(f"[HERO_TRANSFORM] 第 {s_idx} 页非全幅")
                if off is not None and ext is not None:
                    x, y = (int(off.get(k, "0"))/914400 for k in ("x","y"))
                    w, h = (int(ext.get(k, "0"))/914400 for k in ("cx","cy"))
                    if x < .73 or y < .63 or x+w > 12.603 or y+h > 6.97:
                        valid = False
                        if (plan_path and s_idx <= len(plan_slides)
                                and plan_slides[s_idx-1].get("layoutType") == "full_bleed_hero"
                                and len(root.findall(".//p:pic", NS)) == 1
                                and rid in image_ids and re.fullmatch(r"ppt/media/[^/]+",target)
                                and not pic.find("p:spPr/a:xfrm",NS).attrib):
                            if verified_layouts is None:
                                check = subprocess.run([sys.executable, "-B", str(PACK_DIR/"scripts/jewelry_pptx_build.py"),
                                    "--plan", str(plan_path), "--dry-run-layouts", "--json"], capture_output=True, text=True)
                                verified_layouts = json.loads(check.stdout)["slides"] if check.returncode == 0 else []
                            if s_idx <= len(verified_layouts):
                                actual = verified_layouts[s_idx-1]["primitives"][0]["placement"]
                                crop = pic.find("p:blipFill/a:srcRect", NS)
                                crop_ok = all(abs(int(crop.get(k[0],"0") if crop is not None else 0)/100000-v)<.00002
                                              for k,v in actual["crop"].items())
                                valid = (crop_ok and all(abs(v-actual[k]) < .00001 for v,k in zip((x,y,w,h),("left","top","width","height")))
                                         and hashlib.sha256(img_bytes).hexdigest() == plan["assetHashes"].get(actual["path"]))
                        if not valid:
                            errors.append(f"[SAFE_MARGIN_VIOLATION] 第 {s_idx} 页越界图片未通过锁版复核")
                elif (plan or {}).get("style",{}).get("layoutStyle",{}).get("presentation") == "swiss":
                    errors.append(f"[IMAGE_TRANSFORM_MISSING] 第 {s_idx} 页缺图片坐标")
                if wh and wh[1] > 0 and ext is not None:
                    cx = int(ext.attrib.get("cx", "0"))
                    cy = int(ext.attrib.get("cy", "0"))
                    if cx > 0 and cy > 0:
                        eff_w, eff_h = float(wh[0]), float(wh[1])
                        src_rect = pic.find("p:blipFill/a:srcRect", NS)
                        if src_rect is not None:
                            cl = int(src_rect.attrib.get("l", "0")) / 100000.0
                            cr = int(src_rect.attrib.get("r", "0")) / 100000.0
                            ct = int(src_rect.attrib.get("t", "0")) / 100000.0
                            cb = int(src_rect.attrib.get("b", "0")) / 100000.0
                            eff_w = max(1.0, eff_w * max(0.01, 1.0 - cl - cr))
                            eff_h = max(1.0, eff_h * max(0.01, 1.0 - ct - cb))
                        nat_ratio = eff_w / eff_h
                        box_ratio = cx / cy
                        drift = abs(box_ratio - nat_ratio) / nat_ratio
                        if drift > 0.03:
                            errors.append(
                                f"[IMAGE_ASPECT_DISTORTED] 第 {s_idx} 页图片 {Path(target).name} 纵横比畸变 {round(drift * 100, 1)}%（上限 3%）"
                            )

            # Reconcile embedded image count / unique roles against plan
            if 1 <= s_idx <= len(plan_slides) and isinstance(plan_slides[s_idx - 1], dict):
                psl = plan_slides[s_idx - 1]
                lt = str(psl.get("layoutType") or "")
                expected_existing = sum(1 for ref in (psl.get("imageRefs") or []) if isinstance(ref, dict) and ref.get("exists"))
                if expected_existing > 0 and len(embedded_targets) < expected_existing:
                    errors.append(
                        f"[IMAGE_ROLE_COUNT_MISMATCH] 第 {s_idx} 页（{lt}）预期嵌图 {expected_existing} 张，实际仅嵌入 {len(embedded_targets)} 张"
                    )
                if plan_is_final:
                    refs = [r for r in psl.get("imageRefs",[]) if r.get("exists")]
                    expected = [plan.get("assetHashes",{}).get(r["path"]) for r in refs]
                    if expected != [hashlib.sha256(zf.read(name)).hexdigest() for name in embedded_targets]:
                        errors.append(f"[MEDIA_SLOT_DRIFT] 第{s_idx}页图序或内容不符")
                    unique_media = len(set(embedded_targets))
                    if lt == "six_angle_grid" and unique_media < 6:
                        errors.append(
                            f"[IMAGE_ROLE_COUNT_MISMATCH] final 模式第 {s_idx} 页六视角棚拍须嵌入 6 张不同视角实图，当前仅 {unique_media} 张"
                        )
                    elif lt in ("macro_gallery_pair","gallery_pair_continued") and unique_media < (1 if len(refs)==1 and (refs[0].get("sourceId") or refs[0].get("assetTier")=="T08") else 2):
                        errors.append(
                            f"[IMAGE_ROLE_COUNT_MISMATCH] final 模式第 {s_idx} 页底托/微距双拼须嵌入 2 张不同实图，当前仅 {unique_media} 张"
                        )

        if {n for n in names if n.startswith("ppt/media/") and not n.endswith("/")} != used_media:
            errors.append("[ORPHAN_MEDIA] 图片集合与页面引用不一致")
        if plan_is_final:
            notes = {n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide[0-9]+.xml",n)}
            if notes != {f"ppt/notesSlides/notesSlide{i}.xml" for i in range(1,len(plan_slides)+1)}:
                errors.append("[NOTES_SET] 备注页不完整")
            for i, slide in enumerate(plan_slides,1):
                member = f"ppt/notesSlides/notesSlide{i}.xml"
                if member not in notes:
                    continue
                text = "".join(e.text or "" for e in ET.fromstring(zf.read(member)).findall(".//a:t",NS))
                expected = f"Source: {slide.get('notesSource', 'COLLECTION_BRIEF.md')} | Layout: {slide.get('layoutType','')} | Slide {i}/{len(plan_slides)}"
                expected += str(slide.get("notesSummary") or "").strip()
                if text != expected.replace("\n",""):
                    errors.append(f"[NOTE_DRIFT] 第{i}页备注未锁定")
    return _make_l1_result(
        errors,
        warnings,
        len(slide_entries),
        copy_context,
        effective_contexts,
        verified_checks,
        [],
        pptx_sha256=pptx_sha256,
        deck_type=deck_type,
        plan_path=plan_path,
        plan_sha256=plan_sha256,
        plan_content_sha256=plan_content_sha256,
    )


def _verify_rendered_png(png_path: Path) -> tuple[bool, str]:
    """Verify rendered PNG is non-empty, has valid PNG signature, positive IHDR dimensions, and IEND chunk."""
    try:
        data = png_path.read_bytes()
    except OSError as exc:
        return False, f"{png_path.name}: 读取失败 ({exc})"
    if len(data) <= 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return False, f"{png_path.name}: 非合法 PNG 文件或为空 ({len(data)}B)"
    wh = probe_image_bytes_wh(data)
    if not wh or wh[0] <= 0 or wh[1] <= 0:
        return False, f"{png_path.name}: IHDR 尺寸非法"
    if b"IEND" not in data[-24:]:
        return False, f"{png_path.name}: 缺少 IEND 结束块（文件疑似截断）"
    return True, ""


def _slide_png_sort_key(p: Path) -> tuple[int, str]:
    m = re.search(r"slide-(\d+)\.png$", p.name)
    return (int(m.group(1)) if m else 10**9, p.name)


def run_l2_visual_render(pptx_path: Path, out_dir: Path, tools: dict, expected_slides: int = 0) -> dict:
    if not (tools["soffice"] and tools["pdftoppm"]):
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        return {
            "visualQaStatus": "DEGRADED_STATIC_ONLY",
            "renderedPages": [],
            "cleanedStalePngCount": 0,
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    # P1-R09: Strictly clean stale slide-*.png & previous PDF; NEVER ignore cleanup failure!
    cleaned_stale = 0
    cleanup_errors: list[str] = []
    for stale in list(out_dir.glob("slide-*.png")):
        try:
            stale.unlink()
            cleaned_stale += 1
        except OSError as exc:
            cleanup_errors.append(f"{stale.name}: {exc}")
    pdf_file = out_dir / f"{pptx_path.stem}.pdf"
    if pdf_file.is_file():
        try:
            pdf_file.unlink()
        except OSError as exc:
            cleanup_errors.append(f"{pdf_file.name}: {exc}")

    remaining_stale = [p.name for p in out_dir.glob("slide-*.png")]
    if pdf_file.exists():
        remaining_stale.append(pdf_file.name)
    if cleanup_errors or remaining_stale:
        return {
            "visualQaStatus": "STALE_CLEANUP_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "cleanupErrors": cleanup_errors or [f"残留旧产物未清除：{', '.join(remaining_stale[:6])}"],
            "detail": f"旧截图或旧 PDF 清理失败，禁止继续认定视觉转图结果有效：{'; '.join((cleanup_errors or remaining_stale)[:4])}",
        }

    # macOS headless fallback may emit missing CJK glyphs despite a successful PDF export.
    import tempfile
    with tempfile.TemporaryDirectory(dir=out_dir) as profile:
        env = os.environ.copy()
        if sys.platform == "darwin":
            env.update(SAL_USE_VCLPLUGIN="osx", LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8")
        p_pdf = subprocess.run(
            [tools["soffice"], "-env:UserInstallation="+Path(profile).resolve().as_uri(),
             "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
            capture_output=True, text=True, check=False, env=env,
        )
    if p_pdf.returncode != 0 or not pdf_file.is_file():
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "detail": (p_pdf.stderr or p_pdf.stdout).strip()[:240],
        }
    prefix = out_dir / "slide"
    p_png = subprocess.run(
        [tools["pdftoppm"], "-png", "-scale-to-x", "1920", "-scale-to-y", "1080", str(pdf_file), str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    png_paths = sorted(out_dir.glob("slide-*.png"), key=_slide_png_sort_key)
    pngs = [str(p) for p in png_paths]
    if p_png.returncode != 0 or not pngs:
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "detail": (p_png.stderr or p_png.stdout).strip()[:240],
        }

    corrupt_details: list[str] = []
    for pp in png_paths:
        ok_png, reason = _verify_rendered_png(pp)
        if not ok_png:
            corrupt_details.append(reason)
    if corrupt_details:
        return {
            "visualQaStatus": "RENDER_ARTIFACT_CORRUPT",
            "renderedPages": pngs,
            "cleanedStalePngCount": cleaned_stale,
            "corruptPages": corrupt_details,
            "detail": f"转出 PNG 完整性校验失败：{'; '.join(corrupt_details[:4])}",
        }

    if expected_slides > 0 and len(pngs) != expected_slides:
        return {
            "visualQaStatus": "RENDER_PAGE_COUNT_MISMATCH",
            "renderedPages": pngs,
            "cleanedStalePngCount": cleaned_stale,
            "detail": f"转图页数 {len(pngs)} 与 L1 幻灯片数 {expected_slides} 不一致",
        }
    return {
        "visualQaStatus": "RENDERED",
        "renderedPages": pngs,
        "renderedPageHashes": [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in pngs],
        "cleanedStalePngCount": cleaned_stale,
        "missingVisualTools": [],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_deck_qa.py",
        description=(
            "SHIP jewelry-rd L0 珠宝汇报 PPT 离线 L1 质检（OOXML 包/关系、文本形状与原生表格 a:tbl 占位符/广告法/密度/溢出、"
            "图片角色与比例对账）及可选 L2 转图视觉自检（转图前自动清理旧 PNG 防污染，统一降级输出字段）。"
        ),
    )
    parser.add_argument("--pptx", type=Path, required=True, help="待检 .pptx 文件路径")
    parser.add_argument("--plan", type=Path, default=None, help="可选：对应 deck-plan.json（核验页数、色板、图片角色数量与按 deckType 自动适配语境）")
    parser.add_argument(
        "--copy-context",
        choices=["auto", "public_copy", "internal_review", "research"],
        default="auto",
        help="合规审查语境（默认 auto：按 --plan deckType 适配，无 --plan 时默认 public_copy）",
    )
    parser.add_argument("--visual-render", action="store_true", help="启用可选 L2 转图（缺失工具优雅降级并清理旧 PNG）")
    parser.add_argument("--require-visual-render", action="store_true", help="强制要求 L2 转图工具在场（缺失返回 exit 3）")
    parser.add_argument("--out-dir", type=Path, default=None, help="L2 转图输出目录（默认同级 qa-renders/）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 质检报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    pptx_path = args.pptx.expanduser().resolve()
    plan_path = args.plan.expanduser().resolve() if args.plan else None

    l1 = run_l1_static_qa(pptx_path, plan_path, copy_context=args.copy_context)
    tools = find_visual_tools()
    if any("[PACKAGE_POLICY]" in e for e in l1["errors"]):
        l2 = {"visualQaStatus":"BLOCKED","renderedPages":[]}
    elif args.visual_render or args.require_visual_render:
        render_dir = args.out_dir.expanduser().resolve() if args.out_dir else (pptx_path.parent / "qa-renders")
        l2 = run_l2_visual_render(pptx_path, render_dir, tools, expected_slides=l1["slideCount"])
    else:
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        l2 = {
            "visualQaStatus": "DEGRADED_STATIC_ONLY" if missing else "READY_OPTIONAL",
            "renderedPages": [],
            "cleanedStalePngCount": 0,
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler" if missing else "",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    verified = list(l1["verifiedChecks"])
    skipped = list(l1["skippedChecks"])
    vstat = l2["visualQaStatus"]
    if vstat == "RENDERED":
        verified.append("l2_visual_render")
        degraded = False
    elif vstat == "DEGRADED_STATIC_ONLY":
        skipped.append("l2_visual_render")
        degraded = True
    elif vstat == "READY_OPTIONAL":
        skipped.append("l2_visual_render_optional")
        degraded = False
    else:
        skipped.append("l2_visual_render")
        degraded = True

    l2_ok = vstat in ("RENDERED", "DEGRADED_STATIC_ONLY", "READY_OPTIONAL")
    overall_passed = bool(l1["passed"] and l2_ok)
    if args.require_visual_render and vstat != "RENDERED":
        overall_passed = False
    delivery_ready = bool(overall_passed and vstat == "RENDERED" and plan_path and json.loads(plan_path.read_text()).get("buildState") == "FINAL_APPROVED")

    report = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-deck-qa-report",
        "pptx": str(pptx_path),
        **l1,
        **l2,
        "passed": overall_passed,
        "degraded": degraded,
        "deliveryReady": delivery_ready,
        "verifiedChecks": verified,
        "skippedChecks": skipped,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if overall_passed else "[BLOCKED]"
        print(
            f"{tag} jewelry-rd PPT L1 质检：slides={l1['slideCount']}, "
            f"errors={l1['errorCount']}, warnings={l1['warningCount']}, "
            f"visual={vstat}, degraded={degraded}, deliveryReady={delivery_ready}"
        )
        for w in l1["warnings"]:
            print(f"  [WARN] {w}")
        for e in l1["errors"]:
            print(f"  [FAIL] {e}", file=sys.stderr)
        if not l2_ok and l2.get("detail"):
            print(f"  [FAIL] [{vstat}] {l2['detail']}", file=sys.stderr)

    if args.require_visual_render and vstat == "DEGRADED_STATIC_ONLY":
        return 3
    if args.require_visual_render and vstat != "RENDERED":
        return 1
    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
