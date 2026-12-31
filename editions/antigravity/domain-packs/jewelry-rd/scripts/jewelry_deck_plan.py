#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic PPT style router, deck outline planner & 1-page HTML preview generator.
100% Python 3 standard library; zero external dependencies.

Capabilities:
  1. Two-level style routing from COLLECTION_BRIEF.md:
     - Level 1 (Stages 01-04): Weighted signal-word scoring across 5 curated jewelry presets.
     - Level 2 (Stage 05+ VI locked): Detects frozen §7 HEX palette + font specs, overrides palette/fonts
       while preserving grid, typography scale, anti-slop discipline, and WCAG contrast verification
       (emits VI_CONTRAST_WARN without silently mutating brand colors).
  2. Builds structured `deck-plan.json` for 4 jewelry deck types (`market-research`, `design-3d-proposal`,
     `packaging-marketing` (compatible alias: `collection-vi`), `master-proposal`) with non-repeating
     consecutive layouts, content-driven dynamic slide expansion (3A), and provenance notes.
  3. Renders a zero-dependency, self-contained 16:9 fixed-stage `style-preview.html` for visual style lock
     before batch PPTX expansion (strictly free of internal meta-text leakage).
"""
import argparse
import html
import json
import re
import struct
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"

HEX_RE = re.compile(r"#([0-9A-Fa-f]{6})\b")
BRACKET_PLACEHOLDER_RE = re.compile(r"\[(?:如：|面向谁|列明|系列代号|系列名称|待填|小红书/|具名引用)[^\]]*\]")

DECK_TYPE_ALIASES = {
    "collection-vi": "packaging-marketing",
}

DECK_TITLES = {
    "market-research": ("01-市场调研报告", "MARKET RESEARCH REPORT"),
    "design-3d-proposal": ("02-设计与起版提案", "DESIGN & 3D PROTOTYPING PROPOSAL"),
    "packaging-marketing": ("03-包装与推广方案", "PACKAGING & MARKETING PROPOSAL"),
    "master-proposal": ("04-系列研发总方案", "COLLECTION MASTER PROPOSAL"),
}

DECK_MILESTONES = {
    "market-research": ("阶段 01 冻结完成", "01-市场调研报告.pptx"),
    "design-3d-proposal": ("阶段 02+03+04 冻结完成", "02-设计与起版提案.pptx"),
    "packaging-marketing": ("阶段 05+06 冻结完成", "03-包装与推广方案.pptx"),
    "master-proposal": ("全案 01–06 全绿终结", "04-系列研发总方案.pptx"),
}

PROCESS_LOG_LINE_RE = re.compile(
    r"(?:\[(?:OK|WARN|FAIL|BLOCKED|DEBUG|INFO|TRACE)\]|exit_code\s*=|returncode\s*=|"
    r"python3\s+-B|stdout\s*[:：]|stderr\s*[:：]|过程审计日志|审计流水|命令回显|\d{4}-\d{2}-\d{2}T\d{2}:\d{2})",
    re.IGNORECASE,
)
NEED_UNLOCK_RE = re.compile(r"\[(?:NEED_UNLOCK[^\]]*|UNVERIFIED_NEEDS_BENCH_TEST)\]")
MAX_ACTION_TITLE_CJK = 18
MAX_BULLET_CJK = 25
MAX_BULLETS_PER_SLIDE = 4


def normalize_deck_type(raw_deck_type: str) -> str:
    return DECK_TYPE_ALIASES.get(raw_deck_type, raw_deck_type)


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def split_brief_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {"header": ""}
    current_key = "header"
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^##\s+(\d+)\.\s*(.*)$", line.strip())
        if m:
            sections[current_key] = "\n".join(buf).strip()
            current_key = m.group(1)
            buf = [line]
        else:
            buf.append(line)
    sections[current_key] = "\n".join(buf).strip()
    return sections


def extract_collection_meta(text: str) -> dict[str, str]:
    title_line = ""
    for line in text.splitlines():
        if line.strip().startswith("# "):
            title_line = line.strip().lstrip("# ").strip()
            break
    cleaned_title = title_line.replace("COLLECTION_BRIEF ·", "").replace("COLLECTION_BRIEF", "").strip()
    if not cleaned_title or "[系列" in cleaned_title:
        cleaned_title = "珠宝新系列企划"

    gold_match = re.search(r"基准金价[：:]\s*`?([^`|\n]+)`?", text)
    gold_ref = gold_match.group(1).strip() if gold_match else "待锚定基准金价"

    def _field(label: str, fallback: str) -> str:
        pat = re.compile(rf"\*\*{re.escape(label)}\*\*[：:]\s*(.+)")
        m = pat.search(text)
        if not m:
            return fallback
        val = m.group(1).strip()
        if not val or val.startswith("[") or "___" in val:
            return fallback
        return val

    return {
        "collectionTitle": cleaned_title,
        "goldBenchmark": gold_ref,
        "category": _field("目标赛道与品类", "待明确细分品类"),
        "positioning": _field("品牌定位一句话", "待冻结系列核心定位"),
        "launchChannel": _field("首发渠道与上市节点", "待冻结首发渠道"),
        "philosophy": _field("视觉哲学与母形 DNA", "克制几何母形与材质光影表达"),
    }


def strip_template_hints(text: str) -> str:
    cleaned = BRACKET_PLACEHOLDER_RE.sub(" ", text)
    cleaned = re.sub(r"\[UNKNOWN[^\]]*\]", " ", cleaned)
    return cleaned


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    vals = []
    for c in (r, g, b):
        s = c / 255.0
        vals.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(hex1: str, hex2: str) -> float:
    l1 = relative_luminance(hex1)
    l2 = relative_luminance(hex2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def is_dark_hex(hex_color: str) -> bool:
    return relative_luminance(hex_color) < 0.35


def blend_hex(hex_color: str, target_hex: str, ratio: float) -> str:
    r1, g1, b1 = hex_to_rgb(hex_color)
    r2, g2, b2 = hex_to_rgb(target_hex)
    r = round(r1 + (r2 - r1) * ratio)
    g = round(g1 + (g2 - g1) * ratio)
    b = round(b1 + (b2 - b1) * ratio)
    return f"#{r:02X}{g:02X}{b:02X}"


def parse_vi_section_override(sec7: str, vi_policy: dict) -> dict | None:
    if not sec7:
        return None
    hex_tokens: list[str] = []
    for m in HEX_RE.finditer(sec7):
        val = "#" + m.group(1).upper()
        if val not in hex_tokens:
            hex_tokens.append(val)
    if len(hex_tokens) < int(vi_policy.get("minValidHexColors", 2)):
        return None

    zh_fonts: list[str] = []
    en_fonts: list[str] = []
    for line in sec7.splitlines():
        if "字体" not in line and "Font" not in line and "font" not in line:
            continue
        if "中英文字体与兜底字体" in line and "：" not in line.split("字体", 1)[-1]:
            continue
        for cand in ("思源宋体", "Songti SC", "STSong", "思源黑体", "PingFang SC", "Microsoft YaHei", "方正", "霞鹜文楷", "SimSun", "SimHei"):
            if cand.lower() in line.lower() and cand not in zh_fonts:
                zh_fonts.append(cand)
        for cand in ("Didot", "Bodoni 72", "Bodoni", "Cormorant", "Baskerville", "Georgia", "Optima", "Helvetica Neue", "Garamond", "Calibri", "Arial"):
            if cand.lower() in line.lower() and cand not in en_fonts:
                en_fonts.append(cand)

    if vi_policy.get("requireFontDeclaration", True) and not (zh_fonts or en_fonts):
        return None

    labeled: dict[str, str] = {}
    role_patterns = [
        ("bg", r"(?:背景色?|底色|主底)[^#\n]{0,12}(#[0-9A-Fa-f]{6})"),
        ("textPrimary", r"(?:主文字|正文色?|深字|文字色?)[^#\n]{0,12}(#[0-9A-Fa-f]{6})"),
        ("accent", r"(?:主色|品牌色|强调色|金属强调)[^#\n]{0,12}(#[0-9A-Fa-f]{6})"),
        ("surface", r"(?:辅色|卡片底|辅助底|中性色)[^#\n]{0,12}(#[0-9A-Fa-f]{6})"),
    ]
    for role, pat in role_patterns:
        m = re.search(pat, sec7)
        if m:
            labeled[role] = m.group(1).upper()

    bg = labeled.get("bg")
    text_primary = labeled.get("textPrimary")
    accent = labeled.get("accent")
    surface = labeled.get("surface")

    if not bg:
        bg = hex_tokens[0]
    remaining = [c for c in hex_tokens if c != bg]
    if not text_primary:
        text_primary = max(remaining, key=lambda c: contrast_ratio(c, bg)) if remaining else ("#F4EFE6" if is_dark_hex(bg) else "#1C1C1A")
    rem2 = [c for c in remaining if c != text_primary]
    if not accent:
        accent = rem2[0] if rem2 else (remaining[0] if remaining else "#9A7B4F")
    rem3 = [c for c in rem2 if c != accent]
    if not surface:
        surface = rem3[0] if rem3 else blend_hex(bg, "#FFFFFF" if is_dark_hex(bg) else "#000000", 0.06)

    text_secondary = blend_hex(text_primary, bg, 0.30)
    hairline = blend_hex(bg, text_primary, 0.16)
    accent_alt = blend_hex(accent, text_primary, 0.20)

    return {
        "detectedHexColors": hex_tokens,
        "palette": {
            "bg": bg,
            "surface": surface,
            "textPrimary": text_primary,
            "textSecondary": text_secondary,
            "accent": accent,
            "accentAlt": accent_alt,
            "hairline": hairline,
        },
        "typography": {
            "zhTitle": zh_fonts or ["Songti SC", "PingFang SC", "SimSun"],
            "zhBody": (zh_fonts[-1:] if len(zh_fonts) > 1 else zh_fonts) or ["PingFang SC", "Microsoft YaHei"],
            "enTitle": en_fonts or ["Didot", "Georgia", "Times New Roman"],
            "enBody": (en_fonts[-1:] if len(en_fonts) > 1 else en_fonts) or ["Helvetica Neue", "Calibri"],
        },
    }


def route_style(brief_text: str, deck_type: str, style_override: str | None = None) -> dict:
    canonical_deck = normalize_deck_type(deck_type)
    cfg = load_presets()
    policy = cfg["routingPolicy"]
    weights = policy["weights"]
    caps = policy["caps"]
    sections = split_brief_sections(brief_text)

    signal_corpus = strip_template_hints(
        "\n".join(sections.get(k, "") for k in ("header", "1", "2", "3", "4", "5"))
    ).lower()

    presets_by_id = {p["id"]: p for p in cfg["presets"]}
    score_board: list[dict] = []

    for preset in cfg["presets"]:
        strong_hits = [kw for kw in preset["signals"]["strong"] if kw.lower() in signal_corpus]
        tone_hits = [kw for kw in preset["signals"]["tone"] if kw.lower() in signal_corpus]
        neg_hits = [kw for kw in preset["signals"]["negative"] if kw.lower() in signal_corpus]

        s_pts = min(len(strong_hits) * weights["strongSignal"], caps["strongMax"])
        t_pts = min(len(tone_hits) * weights["toneSignal"], caps["toneMax"])
        priors = preset.get("deckTypePrior", [])
        d_pts = weights["deckTypePrior"] if (canonical_deck in priors or deck_type in priors) else 0
        n_pts = len(neg_hits) * weights["negativeSignal"]
        total = s_pts + t_pts + d_pts + n_pts
        score_board.append({
            "id": preset["id"],
            "label": preset["label"],
            "score": total,
            "strongHits": strong_hits,
            "toneHits": tone_hits,
            "negativeHits": neg_hits,
            "deckPriorBonus": d_pts,
            "tieBreakerPriority": preset["tieBreakerPriority"],
        })

    if style_override:
        if style_override not in presets_by_id:
            raise ValueError(f"未知的风格预设 ID：{style_override}（可选：{', '.join(presets_by_id)}）")
        base_preset = presets_by_id[style_override]
        routing_reason = f"用户显式指定基础预设 {style_override}"
    else:
        ranked = sorted(score_board, key=lambda x: (-x["score"], x["tieBreakerPriority"]))
        top = ranked[0]
        if top["score"] <= 0:
            fallback_id = policy["deckTypeDefaults"].get(
                canonical_deck,
                policy["deckTypeDefaults"].get(deck_type, "quiet-luxury-lookbook"),
            )
            base_preset = presets_by_id[fallback_id]
            routing_reason = f"源文档未命中有效品类信号词，按 {canonical_deck} 默认回退至 {fallback_id}"
        else:
            base_preset = presets_by_id[top["id"]]
            routing_reason = f"一级加权信号路由最高分命中 {top['id']}（score={top['score']}）"

    effective_palette = dict(base_preset["palette"])
    effective_typo = dict(base_preset["typography"])
    routing_level = "L1_SIGNAL_PRESET"
    warnings: list[str] = []
    vi_override_info = None

    vi_parsed = parse_vi_section_override(sections.get("7", ""), policy["viOverride"])
    if vi_parsed:
        routing_level = "L2_VI_OVERRIDE"
        effective_palette = vi_parsed["palette"]
        effective_typo = vi_parsed["typography"]
        vi_override_info = {
            "applied": True,
            "detectedHexColors": vi_parsed["detectedHexColors"],
            "preservedLayoutPreset": base_preset["id"],
        }
        routing_reason += "；检测到 §7 冻结系列 VI，启用二级专属色板与字体覆盖（保留网格与排版门禁）"

        body_cr = contrast_ratio(effective_palette["textPrimary"], effective_palette["bg"])
        accent_cr = contrast_ratio(effective_palette["accent"], effective_palette["bg"])
        min_body = float(policy["viOverride"]["minBodyContrast"])
        min_large = float(policy["viOverride"]["minLargeTextContrast"])
        if body_cr < min_body:
            suggested = "#F4EFE6" if is_dark_hex(effective_palette["bg"]) else "#1A1A18"
            warnings.append(
                f"[VI_CONTRAST_WARN] 二级 VI 正文对比度 {body_cr}:1 低于 WCAG {min_body}:1"
                f"（底色 {effective_palette['bg']} vs 主字 {effective_palette['textPrimary']}），"
                f"未静默篡改品牌色，建议人工确认加深/提亮主字至 {suggested}"
            )
        if accent_cr < min_large:
            warnings.append(
                f"[VI_CONTRAST_WARN] 二级 VI 强调色 {effective_palette['accent']} 与底色 {effective_palette['bg']} "
                f"对比度 {accent_cr}:1 低于大标题 {min_large}:1 门槛，建议仅作非文字细线装饰或人工微调明度"
            )

    return {
        "routingLevel": routing_level,
        "basePresetId": base_preset["id"],
        "basePresetLabel": base_preset["label"],
        "reason": routing_reason,
        "palette": effective_palette,
        "typography": effective_typo,
        "layoutStyle": base_preset["layoutStyle"],
        "antiSlopBlacklist": cfg["antiSlopBlacklist"],
        "viOverride": vi_override_info or {"applied": False},
        "scores": score_board,
        "warnings": warnings,
    }


def probe_image_size(img_path: Path) -> dict | None:
    """Pure Python stdlib PNG/JPEG dimension reader."""
    if not img_path.is_file():
        return None
    data = img_path.read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return {"width": w, "height": h, "aspect": round(w / h, 4) if h else 0.0, "format": "PNG"}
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
                    return {"width": w, "height": h, "aspect": round(w / h, 4) if h else 0.0, "format": "JPEG"}
                break
            if marker in (0xD8, 0xD9):
                continue
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            idx += seg_len
    return None


def count_cjk(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text or ""))


def _truncate_by_cjk(text: str, max_cjk: int) -> str:
    if count_cjk(text) <= max_cjk:
        return text
    out_chars: list[str] = []
    cjk_seen = 0
    for ch in text:
        is_cjk = "\u4e00" <= ch <= "\u9fff"
        if is_cjk:
            if cjk_seen >= max_cjk:
                break
            cjk_seen += 1
        out_chars.append(ch)
    trimmed = "".join(out_chars).rstrip(" ，、；：:,.·|/-（(")
    return trimmed or text[:max_cjk]


def strip_process_log_lines(section_text: str) -> tuple[list[str], list[str], list[str]]:
    """Separate business content lines from process/audit logs and [NEED_UNLOCK] items."""
    clean_lines: list[str] = []
    log_lines: list[str] = []
    unlock_items: list[str] = []
    for raw in (section_text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        unlock_hits = NEED_UNLOCK_RE.findall(s)
        if unlock_hits:
            for u in unlock_hits:
                if u not in unlock_items:
                    unlock_items.append(u)
            if "待解锁宣称" in s or s.startswith("- [NEED_UNLOCK") or s.startswith("[NEED_UNLOCK"):
                continue
        if PROCESS_LOG_LINE_RE.search(s):
            log_lines.append(s[:120])
            continue
        clean_lines.append(raw)
    return clean_lines, log_lines, unlock_items


def compress_action_title(title: str, max_cjk: int = MAX_ACTION_TITLE_CJK) -> str:
    """Compress inner slide Action Title to <= max_cjk Chinese characters while preserving key meaning."""
    s = re.sub(r"\s+", " ", (title or "").strip())
    if count_cjk(s) <= max_cjk:
        return s
    # Drop parenthetical elaborations first
    no_paren = re.sub(r"[（(][^）)]{2,}[）)]", "", s).strip()
    no_paren = re.sub(r"\s+", " ", no_paren).rstrip(" ·：:、，,")
    if no_paren and count_cjk(no_paren) <= max_cjk:
        return no_paren
    candidate = no_paren if no_paren else s
    return _truncate_by_cjk(candidate, max_cjk)


def compress_bullet_point(text: str, max_cjk: int = MAX_BULLET_CJK) -> str:
    """Compress slide bullet to <= max_cjk Chinese characters (zero process-log or [NEED_UNLOCK] clutter)."""
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", (text or "").strip())
    s = s.replace("`", "")
    s = NEED_UNLOCK_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" ；;，,。.")
    if not s:
        return "详见对应章节冻结结论"
    if count_cjk(s) <= max_cjk:
        return s
    for sep in ("；", "。", "，", " | "):
        if sep in s:
            head = s.split(sep, 1)[0].strip()
            if 6 <= count_cjk(head) <= max_cjk:
                return head
    return _truncate_by_cjk(s, max_cjk)


def extract_bullets(section_text: str, max_items: int = MAX_BULLETS_PER_SLIDE) -> list[str]:
    clean_lines, _, _ = strip_process_log_lines(section_text)
    out: list[str] = []
    for raw in clean_lines:
        s = raw.strip()
        if s.startswith("- ") or s.startswith("* "):
            body = s[2:].strip()
            if not body:
                continue
            item = compress_bullet_point(body, MAX_BULLET_CJK)
            if item:
                out.append(item)
        if len(out) >= max_items:
            break
    return out or ["依据 COLLECTION_BRIEF 冻结结论展开"]


def section_has_real_content(sec_text: str) -> bool:
    """Return True if a BRIEF section contains real filled content rather than draft template placeholders."""
    if not sec_text:
        return False
    body_lines = [ln.strip() for ln in sec_text.splitlines() if ln.strip() and not ln.strip().startswith("## ")]
    if not body_lines:
        return False
    joined = "\n".join(body_lines)
    if "___" in joined or BRACKET_PLACEHOLDER_RE.search(joined) or "YYYY-MM-DD" in joined:
        return False
    cleaned = re.sub(r"[#*`|_\-\s]", "", joined)
    return len(cleaned) >= 20


def build_slides_for_deck(
    deck_type: str,
    meta: dict[str, str],
    sections: dict[str, str],
    tech_pack: dict | None,
    renders_dir: Path | None,
    project_root: Path | None = None,
) -> list[dict]:
    canonical_deck = normalize_deck_type(deck_type)
    zh_deck_title, en_kicker = DECK_TITLES[canonical_deck]
    sku_code = (tech_pack or {}).get("skuCode", "SKU-CORE-01")
    renders_list = ((tech_pack or {}).get("attachments") or {}).get("renders") or [
        f"04-3d-cad/{sku_code}/studio_renders/01_hero_3q.png",
        f"04-3d-cad/{sku_code}/studio_renders/02_front_ortho.png",
        f"04-3d-cad/{sku_code}/studio_renders/03_side_profile.png",
        f"04-3d-cad/{sku_code}/studio_renders/04_top_down.png",
        f"04-3d-cad/{sku_code}/studio_renders/05_bottom_gallery.png",
        f"04-3d-cad/{sku_code}/studio_renders/06_macro_setting.png",
    ]

    def _resolve_render(rel_path: str) -> dict:
        candidates: list[Path] = []
        if renders_dir is not None:
            candidates.append(renders_dir / Path(rel_path).name)
            candidates.append(renders_dir / rel_path)
        else:
            if project_root is not None:
                candidates.append(project_root / rel_path)
                candidates.append(project_root / "04-3d-cad" / sku_code / "studio_renders" / Path(rel_path).name)
            candidates.append(Path(rel_path))
        for cand in candidates:
            if cand.is_file():
                return {
                    "path": str(cand),
                    "exists": True,
                    "dimensions": probe_image_size(cand),
                }
        return {
            "path": rel_path,
            "exists": False,
            "dimensions": None,
        }

    s1 = extract_bullets(sections.get("1", ""))
    s2 = extract_bullets(sections.get("2", ""))
    s3 = extract_bullets(sections.get("3", ""))
    s5 = extract_bullets(sections.get("5", ""))
    s6 = extract_bullets(sections.get("6", ""))
    s7 = extract_bullets(sections.get("7", ""))
    s8 = extract_bullets(sections.get("8", ""))

    rich_12 = section_has_real_content(sections.get("1", "")) and section_has_real_content(sections.get("2", ""))
    rich_35 = section_has_real_content(sections.get("3", "")) or section_has_real_content(sections.get("5", ""))
    rich_56 = section_has_real_content(sections.get("5", "")) and (section_has_real_content(sections.get("6", "")) or tech_pack is not None)
    rich_78 = section_has_real_content(sections.get("7", "")) and section_has_real_content(sections.get("8", ""))
    rich_master = rich_12 and rich_35 and (rich_56 or rich_78)

    if canonical_deck == "market-research":
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{meta['collectionTitle']} · {zh_deck_title}", "subtitle": meta["positioning"], "bullets": [meta["category"], meta["goldBenchmark"]], "notesSource": "COLLECTION_BRIEF §1"},
            {"layoutType": "executive_summary", "kicker": "01 / R&D CHARTER", "title": "研发目标任务书（销量 / 利润 / 预算 / 周期）", "bullets": s1[:2] + ["明确本系列销量目标、毛利底线、开发预算上限与上市周期节点"], "notesSource": "COLLECTION_BRIEF §1"},
        ]
        if rich_12:
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "02 / SCOPE & CHANNEL", "title": "目标赛道定界与首发渠道承接策略", "bullets": [meta["category"], meta["positioning"], meta["launchChannel"], "聚焦高转化核心场景与首发渠道排期节奏"], "notesSource": "COLLECTION_BRIEF §1"}
            )
        raw_slides.extend([
            {"layoutType": "kpi_metrics", "kicker": "03 / GOLD SENSITIVITY", "title": "基准金价锚定与 ±15% 波动承受边界", "kpis": [{"value": "±15%", "label": "金价压力测试带", "note": "双向敏感度复核"}, {"value": ">=60%", "label": "毛利率红线基准", "note": "定价弹性防线"}, {"value": "5 竞品", "label": "市场对标样本", "note": "材质×克重×价带"}], "bullets": [f"基准金价锚定：{meta['goldBenchmark']}", meta["launchChannel"], "金价 ±15% 波动情景下的零售价弹性与毛利防线复核"], "notesSource": "COLLECTION_BRIEF §1"},
            {"layoutType": "comparison_table", "kicker": "04 / COMPETITORS", "title": "5 竞品材质成色、克重区间与价格带拆解", "table": {"headers": ["竞品角色", "成色与克重", "主石配置", "零售价带", "核心差异空位"], "rows": [["头部标杆 A", "按实采数据回填", "按实采回填", "按实采回填", "设计克重比优化"], ["细分黑马 B", "按实采数据回填", "按实采回填", "按实采回填", "工艺与佩戴舒适度"], ["本系列卡位", meta["category"], "标准化配石", "按 §3 冻结", "母形识别度与毛利平衡"]]}, "bullets": s2[:2], "notesSource": "COLLECTION_BRIEF §2"},
            {"layoutType": "three_column_pillars", "kicker": "05 / SELF-CAPABILITY", "title": "自有资源与能力分析（供应链 / 工艺 / 渠道）", "bullets": ["供应链与工厂起版/镶嵌产能匹配度盘点", "自有核心工艺优势与外观/技术短板识别", "既有渠道客群资产与首推承接能力评估"], "notesSource": "01-market-research/"},
            {"layoutType": "two_column_cards", "kicker": "06 / AUDIENCE JTBD", "title": "核心客群 JTBD 画像与购买动因拆解", "bullets": s2[:2] + ["主客群自戴与礼赠决策痛点对比", "高客单转化顾虑与克重透明度诉求"], "notesSource": "01-market-research/"},
        ])
        if rich_12:
            raw_slides.append(
                {"layoutType": "kpi_metrics", "kicker": "07 / SOCIAL & MARKET SIZE", "title": "社媒意图词频与双路径 TAM / SAM / SOM 规模", "kpis": [{"value": "Top-Down", "label": "宏观品类盘子", "note": "行业口径测算"}, {"value": "Bottom-Up", "label": "渠道单店推演", "note": "交叉验真口径"}, {"value": "社媒词频", "label": "种草与避雷意图", "note": "附采样日期/分母"}], "bullets": ["小红书/抖音种草、避雷与询价原声归类（附采样日期与分母）", "Top-Down 与 Bottom-Up 双路径交叉校验可触达市场规模"], "notesSource": "01-market-research/"}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "08 / IP CLEARANCE", "title": "外观侵权高维权禁区清零清单", "bullets": ["核对经典高维权母形红线，严禁撞脸复刻", "所有竞品禁区写入阶段 3 设计否决依据", "外观差异化证据归档至 01-market-research/"], "notesSource": "COLLECTION_BRIEF §2"},
            {"layoutType": "closing_signoff", "kicker": "DECISION GATE", "title": "阶段 1 定位拍板与阶段 2 输入契约", "bullets": ["确认研发任务书、目标赛道、首发渠道与价格带方向", "确认基准金价日期与外观维权避雷清单"], "notesSource": "HANDOFF.md"},
        ])
    elif canonical_deck == "design-3d-proposal":
        dims = (tech_pack or {}).get("dimensionsMm") or {}
        wv = (tech_pack or {}).get("weightAndVolume") or {}
        bom = (tech_pack or {}).get("bomEconomics") or {}
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{meta['collectionTitle']} · {zh_deck_title}", "subtitle": meta["philosophy"], "imageRefs": [_resolve_render(renders_list[0])], "bullets": [f"核心代表款：{sku_code}", meta["category"]], "notesSource": "COLLECTION_BRIEF §5 + 01_hero_3q"},
            {"layoutType": "executive_summary", "kicker": "01 / DESIGN RULES", "title": "研发方向、系列固定特征与跨品类变化规则", "bullets": s5[:2] + ["锁定全系列固定视觉基因与跨品类延展变化规则（戒/链/耳/手通用）", "严控 3A 高清正交效果图先行，禁止简笔画替代母图"], "notesSource": "COLLECTION_BRIEF §5 + 03-design/"},
            {"layoutType": "timeline_roadmap", "kicker": "02 / PRODUCT PLAN", "title": "产品规划（主推 / 辅助 / 促销）与分批上市计划", "bullets": s3[:2] + ["主推款立声量与毛利、辅助款补场景连带、促销款承接拉新转化", "首批核心款试销验证 -> 二批延展款扩充品类矩阵"], "notesSource": "COLLECTION_BRIEF §3–§4 + 02-product-planning/"},
            {"layoutType": "comparison_table", "kicker": "03 / DESIGN & SAMPLES", "title": "产品设计效果图、打样清单与镶嵌工程门禁表", "table": {"headers": ["款号", "成色", "净重上限", "最小壁厚", "打样与门禁状态"], "rows": [[sku_code, ((tech_pack or {}).get("metalSpec") or {}).get("alloy", "Au750-YG"), f"{wv.get('targetWeightBudgetMaxG', 3.80)}g", f"{dims.get('minWallThickness', 0.90)}mm", "3A/3B 已冻结待首版打样"]]}, "bullets": ["莫氏硬度 < 7.0 宝石严禁戒指露边高爪；热敏石严禁蜡镶", "3A 高清正交母图签字后叠标 3B 0.05mm 工程尺寸并输出打样清单"], "notesSource": "COLLECTION_BRIEF §4–§5 + 03-design/"},
        ]
        if rich_56:
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "04 / 3B TECH DRAWING", "title": "毫米级工程三视图（0.05mm）与表面工艺分区", "bullets": [f"尺码与外廓：{dims.get('sizeStandard', '标准号')} | 戒臂底宽 {dims.get('shankWidthBottom', 1.80)}mm", f"冠高控制：{dims.get('crownHeight', 5.80)}mm（日常红线 <=7.50mm）", "主戒臂外壁高光镜面抛光与母形凹槽哑光拉丝双质感分区", "背面贴肤微弧 Comfort Fit 与内壁 6 点位国标印记预留"], "notesSource": "03-design/tech_drawings + FACTORY_TECH_PACK.json"}
            )
        raw_slides.extend([
            {"layoutType": "six_angle_grid", "kicker": "05 / 6-ANGLE STUDIO", "title": "Blender Cycles 6 视角棚拍总览（AgX 黑卡控光）", "imageRefs": [_resolve_render(r) for r in renders_list[:6]], "bullets": ["1 主视（01_hero_3q）+ 5 工程与微距视角等比呈现，严禁拉伸"], "notesSource": "04-3d-cad/studio_renders"},
            {"layoutType": "macro_gallery_pair", "kicker": "06 / MACRO STRUCTURE", "title": "仰视底托掏底与微距镶口工程审计", "imageRefs": [_resolve_render(renders_list[4]), _resolve_render(renders_list[5])], "bullets": [f"承力壁厚实测 {dims.get('minWallThickness', 0.90)}mm（>=0.80mm），细金丝装饰走分层审计", "主石爪径 >=0.80mm，亭部与底托间隙 >=0.25mm 零穿透"], "notesSource": "05_bottom_gallery + 06_macro_setting"},
        ])
        if rich_56:
            raw_slides.append(
                {"layoutType": "three_column_pillars", "kicker": "07 / GEOMETRY AUDIT", "title": "几何预检审计（水密流形 / 分层壁厚 / 空腔与间隙）", "bullets": ["水密实体与法线外向：0 非流形边、0 开放边界、缩放旋转归零", "分层壁厚门禁：承力主体 >=0.80mm，COL_FILIGREE_DECOR >=0.15mm", "真空腔与近距间隙：BFS 壳体 0 密闭空腔，亭部与宝石间距实测达标"], "notesSource": "blender_jewelry_audit.py"}
            )
        raw_slides.append(
            {"layoutType": "kpi_metrics", "kicker": "08 / WEIGHT & BOM", "title": "实测净体积克重与 BOM 毛利双门禁复核", "kpis": [{"value": f"{wv.get('estimatedNetWeightG', 3.56)}g", "label": "预估成品净重", "note": f"上限 <={wv.get('targetWeightBudgetMaxG', 3.80)}g"}, {"value": f"¥{int(float(bom.get('retailPrice', 7800))):,}", "label": "目标零售定价", "note": f"净体积 {wv.get('blenderNetVolumeMm3', 245.6)}mm3"}, {"value": f">={int(float(bom.get('minGrossMargin', 0.60)) * 100)}%", "label": "最低毛利红线", "note": "含抛光与铸造损耗"}], "bullets": [f"净体积 {wv.get('blenderNetVolumeMm3', 245.6)}mm3 -> 预估净重 {wv.get('estimatedNetWeightG', 3.56)}g", f"目标零售价 ¥{bom.get('retailPrice', 7800)} | 最低毛利门禁 >= {int(float(bom.get('minGrossMargin', 0.60)) * 100)}%"], "notesSource": "jewelry_weight_bom.py"}
        )
        if rich_56:
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "09 / ERGONOMICS", "title": "佩戴人体工学红线与工艺证据溯源", "bullets": [f"戒臂底宽/厚 {dims.get('shankWidthBottom', 1.80)}/{dims.get('shankThicknessBottom', 1.35)}mm 与内壁倒角 >=0.20mm", "单只耳饰控重 <=4.5g，日常戒冠高 <=7.5mm 防钩挂", "全部工程参数挂接 craft-standards-matrix.json 具名 evidence_refs", "极限工艺显式标注 [UNVERIFIED_NEEDS_BENCH_TEST] 待厂试版"], "notesSource": "COLLECTION_BRIEF §5 + evidence-grounding.md"}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "10 / FACTORY BOUNDARY", "title": "Blender 概念预检与工厂精修 CAD 责任边界", "bullets": s6[:2] + ["铸造缩水率放尺（1.5%–3.5%）与水口精修由工厂 Rhino/MatrixGold 承担", "移交 1:1 毫米 STL、FACTORY_TECH_PACK.json 与 6 视角棚拍精图"], "notesSource": "factory-cad-boundary.md"},
            {"layoutType": "closing_signoff", "kicker": "PROTOTYPE GATE", "title": "打样清单冻结与首版蜡模 / 银版验收签字", "bullets": ["确认 6 视角比例、佩戴倒角与克重预算", "冻结 FACTORY_TECH_PACK.json 归集至 DELIVERABLES/02-给工厂起版包/"], "notesSource": "HANDOFF.md"},
        ])
    elif canonical_deck == "packaging-marketing":
        raw_slides = [
            {"layoutType": "cover_centered", "kicker": en_kicker, "title": f"{meta['collectionTitle']} · {zh_deck_title}", "subtitle": meta["philosophy"], "bullets": [meta["category"], meta["launchChannel"]], "notesSource": "COLLECTION_BRIEF §7–§8"},
            {"layoutType": "executive_summary", "kicker": "01 / NAMING & PHILOSOPHY", "title": "系列视觉哲学、中英文名称及释义", "bullets": s5[:2] + ["确立中英文系列名称与文化美学释义，串联产品与终端叙事"], "notesSource": "COLLECTION_BRIEF §5, §7 + 05-vi-packaging/vi_system"},
            {"layoutType": "vi_palette_board", "kicker": "02 / VI SYSTEM", "title": "系列专属色板系统（HEX / 印刷专色）与字阶规范", "bullets": s7[:3], "notesSource": "COLLECTION_BRIEF §7 + 05-vi-packaging/vi_system"},
            {"layoutType": "comparison_table", "kicker": "03 / PACKAGING & COST", "title": "包装建议、防氧化公差与单套成本清单", "table": {"headers": ["组件", "结构公差 / 材质红线", "印后工艺门禁", "成本与状态"], "rows": [["外盒与内衬槽", "外廓 +2.0~5.0mm / 盒盖冠高 +4.0mm", "出血 3.0mm", "总占比 <=6%"], ["防氧化内衬", "无硫超纤绒 + 独立密封 PE 袋", "禁用含硫胶水", "硬门禁"], ["烫金/压凹与挂牌", "高定特种纸 >=300g + 国标合规挂牌", "字高 >=2.2mm / 线宽 >=0.25mm", "待打样复测"]]}, "bullets": ["单套全配包装成本回填 BOM 核算且不击穿毛利红线"], "notesSource": "05-vi-packaging/packaging"},
        ]
        if rich_78:
            raw_slides.append(
                {"layoutType": "compliance_checklist", "kicker": "04 / GB COMPLIANCE", "title": "国标印记与挂牌合规核验（GB 11887 / GB/T 16552）", "bullets": ["贵金属纯度印记与厂家代号符合 GB 11887 规定", "主石规范名称与质检证书（NGTC/GIA/IGI）符合 GB/T 16552", "挂牌齐全标注执行标准、检验合格标识与单件克重参数"], "notesSource": "COLLECTION_BRIEF §7"}
            )
        raw_slides.extend([
            {"layoutType": "three_column_pillars", "kicker": "05 / RETAIL DISPLAY", "title": "终端陈列方案（平柜摆位 / 立柜分层 / 橱窗效果）", "bullets": ["平柜摆位：主推/辅助/促销款分区动线与视觉焦点道具尺寸", "立柜分层：高/中/低视线层级陈列逻辑与主视觉灯箱配比", "橱窗效果图：主题装置叙事与比例核验（误差 <=25%）"], "notesSource": "05-vi-packaging/display"},
            {"layoutType": "two_column_cards", "kicker": "06 / STORY & AD-LAW", "title": "主叙事故事文案与广告法零禁词复核", "bullets": s8[:2] + ["核心卖点 100% 溯源至 COLLECTION_BRIEF 与起版实测参数", "全量文案经 jewelry_gate_check.py --copy 静态扫描 0 违禁 0 AI 腔"], "notesSource": "06-marketing/copy_and_pr"},
        ])
        if rich_78:
            raw_slides.append(
                {"layoutType": "timeline_roadmap", "kicker": "07 / NEW MEDIA PLAN", "title": "新媒体内容排期矩阵（小红书 / 抖音 / 视频号 / 公众号）", "bullets": ["预热期：母形工艺微距与 6 视角棚拍种草建立专业信任", "首发期：佩戴场景图、拆箱仪式感与克重参数透明披露", "延续期：用户真实佩戴返图、达人测评与礼赠节点承接"], "notesSource": "06-marketing/copy_and_pr"}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist" if not rich_78 else "two_column_cards", "kicker": "08 / PR & PRESS KIT", "title": "公关活动执行方案、媒体资料包与待解锁宣称闭环", "bullets": ["公关沙龙/快闪/媒体品鉴执行节点与邀请节奏", "媒体资料包（Press Kit：中英文故事、高清棚拍图与参数实证）", "所有缺证宣称以 [NEED_UNLOCK] 清单独立追踪严禁抢跑"], "notesSource": "COLLECTION_BRIEF §8 + 06-marketing/copy_and_pr"},
            {"layoutType": "closing_signoff", "kicker": "LAUNCH GATE", "title": "包材打样、终端陈列与宣发排期终审拍板", "bullets": ["确认包装成本清单、国标挂牌与终端陈列道具打样", "终稿归集至 DELIVERABLES/03-给品牌与宣发包/ 与 04-视觉与视频资产包/"], "notesSource": "HANDOFF.md"},
        ])
    else:  # master-proposal
        dims = (tech_pack or {}).get("dimensionsMm") or {}
        wv = (tech_pack or {}).get("weightAndVolume") or {}
        bom = (tech_pack or {}).get("bomEconomics") or {}
        if rich_master:
            raw_slides = [
                {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{meta['collectionTitle']} · {zh_deck_title}", "subtitle": meta["positioning"], "imageRefs": [_resolve_render(renders_list[0])], "bullets": [meta["category"], meta["launchChannel"]], "notesSource": "COLLECTION_BRIEF §1–§8"},
                {"layoutType": "executive_summary", "kicker": "01 / 1-7 ROADMAP", "title": "系列研发 1→7 标准模块全案总览", "bullets": ["模块 1–2：研发任务书、市场研究、自有能力与主推/辅助/促销规划", "模块 3–4：固定/变化设计基因、效果图打样清单、3D 6 视角棚拍与工厂边界", "模块 5–7：VI 包装成本清单、终端陈列、中英文命名故事、新媒体与公关资料包"], "notesSource": "COLLECTION_BRIEF §1–§8"},
                {"layoutType": "section_divider", "kicker": "PART 01 / MARKET & PLAN", "title": "市场研究、自有能力与商业规划", "subtitle": "锚定基准金价、竞品空位、客群动因与主推/辅助/促销矩阵", "bullets": [meta["category"]], "notesSource": "COLLECTION_BRIEF §1–§4"},
                {"layoutType": "comparison_table", "kicker": "02 / COMPETITORS", "title": "5 竞品成色克重价带拆解与本系列卡位", "table": {"headers": ["竞品角色", "成色与克重", "主石配置", "零售价带", "核心差异空位"], "rows": [["头部标杆 A", "实采区间", "标准配石", "高端价带", "克重性价比空位"], ["细分黑马 B", "实采区间", "轻奢彩宝", "核心价带", "工艺与舒适度空位"], ["本系列卡位", meta["category"], "复用石径", "按 §3 冻结", "母形识别与毛利平衡"]]}, "bullets": s2[:2], "notesSource": "COLLECTION_BRIEF §1–§2"},
                {"layoutType": "three_column_pillars", "kicker": "03 / CAPABILITY & IP", "title": "自有资源能力、客群动因与外观维权清零", "bullets": ["供应链起版与镶嵌产能评估，匹配首批打样与备货周期", "聚焦核心自戴/礼赠客群痛点，社媒意图词实证校验", "高维权经典母形红线全检清零，写入设计否决门禁"], "notesSource": "01-market-research/"},
                {"layoutType": "timeline_roadmap", "kicker": "04 / SKU & LAUNCH", "title": "主推 / 辅助 / 促销矩阵与分批上市节奏", "bullets": s3[:2] + ["首批主推与核心辅助款打样上市验证转化与克重反馈", "二批延展品类扩充系列连带，促销款承接节点拉新"], "notesSource": "COLLECTION_BRIEF §3–§4 + 02-product-planning/"},
                {"layoutType": "kpi_metrics", "kicker": "05 / BOM ECONOMICS", "title": "克重预算、BOM 毛利红线与定价体系", "kpis": [{"value": f"{wv.get('estimatedNetWeightG', 3.56)}g", "label": "代表款预估净重", "note": f"上限 <={wv.get('targetWeightBudgetMaxG', 3.80)}g"}, {"value": f"¥{int(float(bom.get('retailPrice', 7800))):,}", "label": "代表款零售定价", "note": "全渠道价格带锚点"}, {"value": f">={int(float(bom.get('minGrossMargin', 0.60)) * 100)}%", "label": "最低毛利门禁", "note": "包装成本 <=6%"}], "bullets": s3[:3], "notesSource": "jewelry_weight_bom.py"},
                {"layoutType": "two_column_cards", "kicker": "06 / DESIGN & SAMPLES", "title": "固定 / 变化设计基因、3A/3B 工程图与打样清单", "bullets": s5[:2] + ["3A 高清正交母图签字后叠标 3B 0.05mm 工程三视图", f"壁厚 {dims.get('minWallThickness', 0.90)}mm 与戒臂/冠高人体工学参数全项锁定"], "notesSource": "COLLECTION_BRIEF §5 + 03-design/"},
                {"layoutType": "six_angle_grid", "kicker": "07 / 6-ANGLE 3D", "title": "核心代表款 Blender Cycles 6 视角棚拍总览", "imageRefs": [_resolve_render(r) for r in renders_list[:6]], "bullets": [f"核心代表款 {sku_code} 6 视角 AgX 黑卡控光等比呈现"], "notesSource": "04-3d-cad/studio_renders"},
                {"layoutType": "macro_gallery_pair", "kicker": "08 / MACRO AUDIT", "title": "仰视底托、微距镶口与几何审计闭环", "imageRefs": [_resolve_render(renders_list[4]), _resolve_render(renders_list[5])], "bullets": s6[:2] + ["水密流形、分层壁厚、0 密闭空腔与宝石近距间隙全绿"], "notesSource": "05_bottom_gallery + 06_macro_setting"},
                {"layoutType": "compliance_checklist", "kicker": "09 / FACTORY HANDOFF", "title": "Blender 概念预检与工厂 CAD 交接边界", "bullets": ["1:1 毫米 STL 与 FACTORY_TECH_PACK.json 归集至工厂起版包", "失蜡缩水率放尺（1.5%–3.5%）与水口精修由工厂 CAD 承担", "首版蜡模/银版实测克重与佩戴舒适度签字后方可开胶模"], "notesSource": "factory-cad-boundary.md"},
                {"layoutType": "section_divider", "kicker": "PART 02 / VI & LAUNCH", "title": "系列 VI 包装、终端陈列与上市推广", "subtitle": "视觉识别、无硫防氧化包材、国标合规与全渠道宣发闭环", "bullets": [meta["launchChannel"]], "notesSource": "COLLECTION_BRIEF §7–§8"},
                {"layoutType": "vi_palette_board", "kicker": "10 / VI SYSTEM", "title": "系列专属 VI 色板系统与中英文字阶规范", "bullets": s7[:3], "notesSource": "COLLECTION_BRIEF §7 + 05-vi-packaging/vi_system"},
                {"layoutType": "comparison_table", "kicker": "11 / PACKAGING & GB", "title": "防氧化包装公差、成本清单与国标印记合规", "table": {"headers": ["交付项", "结构与合规门禁", "成本 / 质检要求", "闭环状态"], "rows": [["首饰盒与内衬", "外廓 +2~5mm / 盖高 +4mm / 无硫绒", "单套占比 <=6%", "已锁红线"], ["印后与挂牌", "烫金字高 >=2.2mm / 出血 3mm", "GB 11887 + GB/T 16552", "全要素齐全"], ["质检证书", "厂家代号 + 纯度印记 + 检验合格", "NGTC / GIA / IGI", "随货配置"]]}, "bullets": ["单套包材成本已回填 BOM 核算，未击穿毛利底线"], "notesSource": "05-vi-packaging/packaging"},
                {"layoutType": "three_column_pillars", "kicker": "12 / RETAIL DISPLAY", "title": "终端陈列方案（平柜摆位 / 立柜分层 / 橱窗效果）", "bullets": ["平柜摆位：主推/辅助/促销分区动线与焦点道具比例", "立柜分层：高/中/低视线层级陈列与主视觉灯箱配比", "橱窗效果图：主题叙事与实景比例核验（误差 <=25%）"], "notesSource": "05-vi-packaging/display"},
                {"layoutType": "timeline_roadmap", "kicker": "13 / MARKETING & PR", "title": "中英文命名故事、新媒体排期与公关媒体资料包", "bullets": s8[:2] + ["小红书/抖音/视频号/公众号首发矩阵 + 广告法 0 禁词 0 AI 腔", "公关品鉴执行方案、媒体资料包与 [NEED_UNLOCK] 清单追踪"], "notesSource": "COLLECTION_BRIEF §8 + 06-marketing/"},
                {"layoutType": "closing_signoff", "kicker": "FINAL APPROVAL", "title": "全案 4 大交付包归集与上市里程碑终审", "bullets": ["确认 4 份正式 PPT 与首版打样、包材、终端陈列及公关排期", "所有待解锁宣称以 [NEED_UNLOCK] 清单闭环追踪"], "notesSource": "HANDOFF.md"},
            ]
        else:
            raw_slides = [
                {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{meta['collectionTitle']} · {zh_deck_title}", "subtitle": meta["positioning"], "imageRefs": [_resolve_render(renders_list[0])], "bullets": [meta["category"], meta["launchChannel"]], "notesSource": "COLLECTION_BRIEF §1–§8"},
                {"layoutType": "executive_summary", "kicker": "01 / 1-7 ROADMAP", "title": "系列研发 1→7 标准模块全案总览", "bullets": ["模块 1–2：研发任务书、市场研究、自有能力与主推/辅助/促销规划", "模块 3–4：固定/变化设计基因、效果图打样清单、3D 6 视角棚拍与工厂边界", "模块 5–7：VI 包装成本清单、终端陈列、中英文命名故事、新媒体与公关资料包"], "notesSource": "COLLECTION_BRIEF §1–§8"},
                {"layoutType": "two_column_cards", "kicker": "02 / MARKET & CHARTER", "title": "研发目标任务书、5 竞品空位与自有资源能力", "bullets": s1[:2] + s2[:2], "notesSource": "COLLECTION_BRIEF §1–§2"},
                {"layoutType": "kpi_metrics", "kicker": "03 / PLAN & ECONOMICS", "title": "主推/辅助/促销规划、分批上市与 BOM 毛利底线", "bullets": s3[:4], "notesSource": "COLLECTION_BRIEF §3–§4"},
                {"layoutType": "six_angle_grid", "kicker": "04 / DESIGN & 3D", "title": "母形设计基因与核心代表款 6 视角 Cycles 棚拍", "imageRefs": [_resolve_render(r) for r in renders_list[:6]], "bullets": [f"核心代表款 {sku_code} 固定/变化规则冻结且分层壁厚/水密/克重审计全绿"], "notesSource": "COLLECTION_BRIEF §5–§6 + 04-3d-cad/"},
                {"layoutType": "macro_gallery_pair", "kicker": "05 / MACRO AUDIT", "title": "仰视底托、微距镶口与工厂 CAD 交接边界", "imageRefs": [_resolve_render(renders_list[4]), _resolve_render(renders_list[5])], "bullets": s6[:3], "notesSource": "05_bottom_gallery + 06_macro_setting"},
                {"layoutType": "vi_palette_board", "kicker": "06 / VI & PACKAGING", "title": "专属 VI、包装成本清单、国标合规与终端陈列", "bullets": s7[:3] + ["覆盖平柜摆位 / 立柜分层 / 橱窗效果图与单套包装 <=6% 红线"], "notesSource": "COLLECTION_BRIEF §7 + 05-vi-packaging/"},
                {"layoutType": "compliance_checklist", "kicker": "07 / MARKETING & PR", "title": "中英文命名故事、新媒体排期、公关资料包与合规复核", "bullets": s8[:4], "notesSource": "COLLECTION_BRIEF §8 + 06-marketing/"},
                {"layoutType": "closing_signoff", "kicker": "FINAL APPROVAL", "title": "全案 4 大交付包归集与上市里程碑终审", "bullets": ["确认 4 份正式 PPT 与首版打样、包材、终端陈列及公关排期", "所有待解锁宣称以 [NEED_UNLOCK] 清单闭环追踪"], "notesSource": "HANDOFF.md"},
            ]

    all_log_lines: list[str] = []
    all_unlock_items: list[str] = []
    for sec_val in sections.values():
        _, logs, unlocks = strip_process_log_lines(sec_val)
        all_log_lines.extend(logs)
        for u in unlocks:
            if u not in all_unlock_items:
                all_unlock_items.append(u)

    slides: list[dict] = []
    prev_layout = None
    for idx, sl in enumerate(raw_slides, 1):
        lt = sl["layoutType"]
        if lt == prev_layout:
            lt = "two_column_cards" if lt != "two_column_cards" else "three_column_pillars"
        prev_layout = lt

        raw_title = str(sl.get("title", "")).strip()
        final_title = raw_title if idx == 1 else compress_action_title(raw_title, MAX_ACTION_TITLE_CJK)

        raw_bullets = list(sl.get("bullets") or [])
        cleaned_bullets: list[str] = []
        slide_unlocks: list[str] = []
        for b in raw_bullets:
            if PROCESS_LOG_LINE_RE.search(str(b)):
                continue
            for u in NEED_UNLOCK_RE.findall(str(b)):
                if u not in slide_unlocks:
                    slide_unlocks.append(u)
            cb = compress_bullet_point(str(b), MAX_BULLET_CJK)
            if cb:
                cleaned_bullets.append(cb)
            if len(cleaned_bullets) >= MAX_BULLETS_PER_SLIDE:
                break

        note_parts = [f"依据：{sl.get('notesSource', 'COLLECTION_BRIEF.md')}"]
        if all_log_lines and idx in (2, len(raw_slides)):
            note_parts.append(f"过程审计摘要：已过滤 {len(all_log_lines)} 条过程日志（仅保留冻结结论上屏）")
        merged_unlocks = list(dict.fromkeys(slide_unlocks + (all_unlock_items if idx == len(raw_slides) else [])))
        if merged_unlocks:
            note_parts.append("待解锁项：" + "；".join(merged_unlocks[:6]))
        notes_summary = " | ".join(note_parts)

        selected_assets = [str(ref.get("path", "")) for ref in (sl.get("imageRefs") or []) if ref.get("path")]
        all_text = " ".join([final_title, sl.get("subtitle", ""), *cleaned_bullets])
        cjk_chars = count_cjk(all_text)
        slides.append({
            "slideNo": idx,
            **sl,
            "title": final_title,
            "bullets": cleaned_bullets,
            "layoutType": lt,
            "titleCjkCount": count_cjk(final_title),
            "bulletMaxCjkCount": max((count_cjk(b) for b in cleaned_bullets), default=0),
            "selectedAssets": selected_assets,
            "notesSummary": notes_summary,
            "cjkCharCount": cjk_chars,
        })
    return slides


def render_deck_outline_md(plan: dict) -> str:
    """Render an explicit Markdown outline (`deck-outline.md`) binding Action Titles, short bullets,
    selected assets, and Speaker Notes before visual lock (`style-preview.html`) and PPTX build.
    """
    st = plan["style"]
    pal = st["palette"]
    lines = [
        f"# {plan['reportTitle']} · 里程碑萃取大纲（`deck-outline.md`）",
        "",
        f"- **系列名称**：{plan['collectionMeta']['collectionTitle']}",
        f"- **触发里程碑**：{plan.get('milestoneTrigger', '')} → `{plan.get('milestoneTargetFile', '')}`",
        f"- **风格路由**：`{st['routingLevel']}`（基础预设：`{st['basePresetId']}` | 主底 `{pal['bg']}` / 主字 `{pal['textPrimary']}` / 强调 `{pal['accent']}`）",
        "- **MD 萃取三不搬**：过程审计日志不上正文页；内页结论标题 `<=18` 汉字；短要点 `3–4` 条且每条 `<=25` 汉字；`[NEED_UNLOCK]` 详情沉淀至 Notes。",
        "",
        "## 逐页萃取大纲表",
        "",
        "| 页码 | 版式类型 | 结论型标题（汉字数） | 短要点（每条 <=25 字） | 精选素材路径 | Speaker Notes 摘要 |",
        "|---:|---|---|---|---|---|",
    ]
    for sl in plan.get("slides", []):
        bullets_txt = "；".join(sl.get("bullets") or []) or "—"
        assets_txt = "，".join(f"`{a}`" for a in (sl.get("selectedAssets") or [])) or "—"
        notes_txt = str(sl.get("notesSummary") or sl.get("notesSource") or "").replace("|", "/")
        title_cell = f"{sl['title']}（{sl.get('titleCjkCount', count_cjk(sl['title']))}字）".replace("|", "/")
        lines.append(
            f"| P{sl['slideNo']:02d} | `{sl['layoutType']}` | {title_cell} | {bullets_txt.replace('|', '/')} | {assets_txt} | {notes_txt} |"
        )
    return "\n".join(lines) + "\n"


def render_style_preview_html(plan: dict) -> str:
    """Render a zero-dependency, fixed 16:9 (1920x1080) single-page visual style lock HTML.
    Strictly contains ONLY real collection content — zero internal meta-text leakage.
    """
    pal = plan["style"]["palette"]
    typo = plan["style"]["typography"]
    cover = plan["slides"][0]
    sample = plan["slides"][1] if len(plan["slides"]) > 1 else cover
    zh_title_css = ", ".join(f"'{f}'" for f in typo["zhTitle"]) + ", serif"
    zh_body_css = ", ".join(f"'{f}'" for f in typo["zhBody"]) + ", sans-serif"
    en_title_css = ", ".join(f"'{f}'" for f in typo["enTitle"]) + ", serif"

    e = html.escape
    meta_bullets = "".join(f"<li>{e(b)}</li>" for b in cover.get("bullets", [])[:2])
    sample_bullets = "".join(f"<li>{e(b)}</li>" for b in sample.get("bullets", [])[:3])
    swatches = "".join(
        f'<span class="swatch" style="background:{e(hex_val)}" title="{e(hex_val)}"></span>'
        for hex_val in (pal["bg"], pal["surface"], pal["textPrimary"], pal["accent"], pal["accentAlt"])
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{e(cover['title'])}</title>
<style>
  :root {{
    --bg: {e(pal['bg'])};
    --surface: {e(pal['surface'])};
    --ink: {e(pal['textPrimary'])};
    --muted: {e(pal['textSecondary'])};
    --accent: {e(pal['accent'])};
    --accent-alt: {e(pal['accentAlt'])};
    --line: {e(pal['hairline'])};
    --font-title: {en_title_css}, {zh_title_css};
    --font-body: {zh_body_css};
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%; height: 100%; overflow: hidden;
    background: #0d0d0d; display: flex; align-items: center; justify-content: center;
    font-family: var(--font-body);
  }}
  .stage {{
    width: 1920px; height: 1080px; background: var(--bg); color: var(--ink);
    position: relative; overflow: hidden; transform-origin: center center;
    display: grid; grid-template-columns: 1.15fr 0.85fr; padding: 108px 120px; gap: 84px;
    border: 1px solid var(--line);
  }}
  .left {{ display: flex; flex-direction: column; justify-content: space-between; }}
  .kicker {{
    font-family: {en_title_css}; font-size: 20px; letter-spacing: 0.22em;
    text-transform: uppercase; color: var(--accent);
  }}
  h1 {{
    font-family: var(--font-title); font-size: 68px; line-height: 1.18;
    font-weight: 500; margin-top: 28px; color: var(--ink);
  }}
  .subtitle {{
    margin-top: 32px; font-size: 26px; line-height: 1.5; color: var(--muted); max-width: 780px;
  }}
  .meta-list {{
    list-style: none; display: flex; flex-direction: column; gap: 12px;
    padding-top: 28px; border-top: 1px solid var(--line); font-size: 20px; color: var(--muted);
  }}
  .right {{
    background: var(--surface); border: 1px solid var(--line);
    padding: 56px 52px; display: flex; flex-direction: column; justify-content: space-between;
  }}
  .card-kicker {{
    font-family: {en_title_css}; font-size: 16px; letter-spacing: 0.18em; color: var(--accent);
  }}
  .card-title {{
    font-family: var(--font-title); font-size: 34px; line-height: 1.3; margin-top: 18px; color: var(--ink);
  }}
  .card-list {{
    list-style: none; margin-top: 32px; display: flex; flex-direction: column; gap: 22px;
    font-size: 22px; line-height: 1.48; color: var(--muted);
  }}
  .card-list li {{ padding-left: 20px; border-left: 2px solid var(--accent); }}
  .palette-bar {{
    display: flex; align-items: center; justify-content: space-between;
    padding-top: 28px; border-top: 1px solid var(--line); font-size: 16px; color: var(--muted);
  }}
  .swatches {{ display: flex; gap: 10px; }}
  .swatch {{ width: 26px; height: 26px; border: 1px solid var(--line); display: inline-block; }}
</style>
</head>
<body>
  <main class="stage" id="stage">
    <section class="left">
      <div>
        <div class="kicker">{e(cover.get('kicker', 'JEWELRY COLLECTION'))}</div>
        <h1>{e(cover['title'])}</h1>
        <p class="subtitle">{e(cover.get('subtitle', ''))}</p>
      </div>
      <ul class="meta-list">{meta_bullets}</ul>
    </section>
    <aside class="right">
      <div>
        <div class="card-kicker">{e(sample.get('kicker', '01'))}</div>
        <h2 class="card-title">{e(sample['title'])}</h2>
        <ul class="card-list">{sample_bullets}</ul>
      </div>
      <div class="palette-bar">
        <span>{e(plan['collectionMeta']['collectionTitle'])}</span>
        <div class="swatches">{swatches}</div>
      </div>
    </aside>
  </main>
<script>
  function fitStage() {{
    const s = document.getElementById('stage');
    const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    s.style.transform = 'scale(' + scale + ')';
  }}
  window.addEventListener('resize', fitStage);
  fitStage();
</script>
</body>
</html>
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_deck_plan.py",
        description=(
            "SHIP jewelry-rd L0 珠宝汇报 PPT 两级自动风格路由、大纲 JSON 规划与 1 页 16:9 HTML 视觉锁版生成器"
            "（100% Python 3 标准库，零外部依赖）。"
        ),
    )
    parser.add_argument("--brief", type=Path, required=True, help="COLLECTION_BRIEF.md 路径")
    parser.add_argument(
        "--deck-type",
        choices=["market-research", "design-3d-proposal", "packaging-marketing", "collection-vi", "master-proposal"],
        required=True,
        help="目标珠宝汇报 PPT 类型（collection-vi 为 packaging-marketing 兼容别名）",
    )
    parser.add_argument("--tech-pack", type=Path, default=None, help="可选：FACTORY_TECH_PACK.json 路径")
    parser.add_argument("--renders-dir", type=Path, default=None, help="可选：6 视角 Blender 渲染图目录")
    parser.add_argument("--style-override", default=None, help="可选：人工覆盖一级风格预设 ID")
    parser.add_argument("--out-dir", type=Path, default=None, help="输出目录（写入 deck-plan.json 与 style-preview.html）")
    parser.add_argument("--json", action="store_true", help="将结构化规划结果输出至 stdout")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    brief_path = args.brief.expanduser().resolve()
    if not brief_path.is_file():
        print(f"[ERROR] 未找到 COLLECTION_BRIEF.md：{brief_path}", file=sys.stderr)
        return 2

    brief_text = brief_path.read_text(encoding="utf-8")
    tech_pack = None
    if args.tech_pack:
        tp_path = args.tech_pack.expanduser().resolve()
        if not tp_path.is_file():
            print(f"[ERROR] 未找到 FACTORY_TECH_PACK.json：{tp_path}", file=sys.stderr)
            return 2
        tech_pack = json.loads(tp_path.read_text(encoding="utf-8"))

    renders_dir = args.renders_dir.expanduser().resolve() if args.renders_dir else None
    try:
        style_info = route_style(brief_text, args.deck_type, style_override=args.style_override)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    sections = split_brief_sections(brief_text)
    meta = extract_collection_meta(brief_text)
    canonical_deck = normalize_deck_type(args.deck_type)
    report_title = DECK_TITLES[canonical_deck][0]
    milestone_trigger, milestone_target_file = DECK_MILESTONES[canonical_deck]
    slides = build_slides_for_deck(
        canonical_deck,
        meta,
        sections,
        tech_pack,
        renders_dir,
        project_root=brief_path.parent,
    )

    plan = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-deck-plan",
        "deckType": canonical_deck,
        "requestedDeckType": args.deck_type,
        "reportTitle": report_title,
        "milestoneTrigger": milestone_trigger,
        "milestoneTargetFile": milestone_target_file,
        "extractionPolicy": {
            "maxActionTitleCjk": MAX_ACTION_TITLE_CJK,
            "maxBulletCjk": MAX_BULLET_CJK,
            "maxBulletsPerSlide": MAX_BULLETS_PER_SLIDE,
            "noProcessLogsOnSlide": True,
        },
        "sourceBrief": str(brief_path),
        "collectionMeta": meta,
        "canvas": load_presets()["canvas"],
        "style": style_info,
        "slideCount": len(slides),
        "slides": slides,
        "previewLockGate": {
            "required": True,
            "instruction": "须先审核 deck-outline.md 逐页萃取大纲与 1 页 style-preview.html 并获人类确认，再调用 jewelry_pptx_build.py 批量生成 .pptx",
        },
    }

    written_files: list[str] = []
    if args.out_dir:
        out_dir = args.out_dir.expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        plan_file = out_dir / "deck-plan.json"
        outline_file = out_dir / "deck-outline.md"
        preview_file = out_dir / "style-preview.html"
        plan["artifacts"] = {
            "planJson": str(plan_file),
            "outlineMd": str(outline_file),
            "previewHtml": str(preview_file),
        }
        plan_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        outline_file.write_text(render_deck_outline_md(plan), encoding="utf-8")
        preview_file.write_text(render_style_preview_html(plan), encoding="utf-8")
        written_files = [str(plan_file), str(outline_file), str(preview_file)]

    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print(
            f"[OK] 珠宝 PPT 路由与大纲规划完成：deckType={args.deck_type} | "
            f"level={style_info['routingLevel']} | base={style_info['basePresetId']} | slides={len(slides)}"
        )
        for w in style_info["warnings"]:
            print(f"  [WARN] {w}")
        for wf in written_files:
            print(f"  [OUT] {wf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
