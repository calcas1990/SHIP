#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic PPT style router, 6-deck blueprint planner & 1-page HTML preview generator.
100% Python 3 standard library; zero external dependencies.

Capabilities:
  1. Two-level style routing from COLLECTION_BRIEF.md:
     - Level 1 (Stages 01-04 / unfrozen §7): Weighted signal-word scoring across 5 curated jewelry presets
       with template field-label & IP-blacklist anti-pollution stripping.
     - Level 2 (Stage 05+ §7 formally frozen with explicit ZH + EN font roles): Overrides palette/fonts
       while preserving grid, typography scale, anti-slop discipline, and WCAG contrast verification
       (emits VI_CONTRAST_WARN without silently mutating brand colors).
  2. Builds structured `deck-plan.json` from SSOT `references/ppt-deck-blueprints.json` for 6 formal jewelry decks
     (`market-research`, `product-planning`, `product-design`, `3d-prototyping`, `vi-packaging-marketing`,
     `master-proposal`) plus explicit backward-compatible aliases (`design-3d-proposal`, `packaging-marketing`,
     `collection-vi`), with `--mode {draft,final}`, V1/V2 prototyping variants, 9-chapter master convergence,
     zero hardcoded fake data, fixed 5-heading stage summary parsing, financial reconciliation, and provenance.
  3. Renders zero-dependency, self-contained 16:9 `style-preview.html` with SHA-256 lock digests and
     `deck-outline.md` (strictly free of internal meta-text leakage and [NEED_UNLOCK] semantic inversion).
"""
import argparse
import hashlib
import html
import json
import math
import re
import struct
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"

HEX_RE = re.compile(r"#([0-9A-Fa-f]{6})\b")
BRACKET_PLACEHOLDER_RE = re.compile(r"\[(?:如：|面向谁|列明|系列代号|系列名称|待填|小红书/|具名引用)[^\]]*\]")
UNFILLED_HINT_RE = re.compile(r"(?:___+|YYYY-MM-DD|\[(?:如：|待填|系列代号|系列名称|面向谁|列明)[^\]]*\]|\bTBD\b|\bTODO\b)", re.IGNORECASE)

PROCESS_LOG_LINE_RE = re.compile(
    r"(?:\[(?:OK|WARN|FAIL|BLOCKED|DEBUG|INFO|TRACE)\]|exit_code\s*=|returncode\s*=|"
    r"python3\s+-B|stdout\s*[:：]|stderr\s*[:：]|过程审计日志|审计流水|命令回显|\d{4}-\d{2}-\d{2}T\d{2}:\d{2})",
    re.IGNORECASE,
)
NEED_UNLOCK_RE = re.compile(r"\[(?:NEED_UNLOCK(?::[^\]]*)?|UNVERIFIED_NEEDS_BENCH_TEST)\]", re.IGNORECASE)

PROTECTED_SPAN_RE = re.compile(
    r"(?:¥\s*[\d,]+(?:\.\d+)?(?:\s*[-~–]\s*¥?\s*[\d,]+(?:\.\d+)?)?|"
    r"[><=±]{0,2}\s*\d+(?:\.\d+)?\s*(?:mm3|mm|cm|g|ct|%|元|万元|万|件|颗|天|周|款)|"
    r"严禁|禁止|不得|不可|绝不|非天然|不含|不低于|不超过|须冷镶|待试版|待复核|红线|上限|下限|仅限低磕碰)"
)

IP_BLACKLIST_LINE_RE = re.compile(
    r"(?:外观侵权避雷|外观禁区|维权避雷|负向排除|高维权经典造型|严禁(?:触碰|使用|仿制|撞脸|出现)[^。\n]*)"
)

STAGE_RANK = {
    "DRAFT": 0,
    "LOCKED-S1": 1,
    "LOCKED-S2": 2,
    "LOCKED-S3": 3,
    "LOCKED-S4": 4,
    "LOCKED-S5": 5,
    "LOCKED-S6": 6,
    "LOCKED-S7": 7,
    "FINAL": 7,
}

CANONICAL_ANGLE_ROLES = (
    ("01_hero_3q", ("01_", "hero", "3q"), "主视 3/4"),
    ("02_front_ortho", ("02_", "front"), "正视正交"),
    ("03_side_profile", ("03_", "side", "profile"), "侧视轮廓"),
    ("04_top_down", ("04_", "top"), "俯视比例"),
    ("05_bottom_gallery", ("05_", "bottom", "gallery"), "仰视底托"),
    ("06_macro_setting", ("06_", "macro", "setting"), "微距镶口"),
)

MAX_ACTION_TITLE_CJK = 18
MAX_BULLET_CJK = 25


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def load_blueprints() -> dict:
    return json.loads(BLUEPRINTS_PATH.read_text(encoding="utf-8"))


def normalize_deck_type(raw_deck_type: str, blueprints: dict | None = None) -> str:
    bp = blueprints or load_blueprints()
    aliases = bp.get("legacyDeckAliases") or {}
    return str(aliases.get(raw_deck_type, raw_deck_type))


def get_deck_blueprint(canonical_deck: str, blueprints: dict) -> dict:
    for d in blueprints.get("decks") or []:
        if d.get("deckId") == canonical_deck:
            return d
    raise ValueError(f"未知的汇报 PPT 蓝图 ID：{canonical_deck}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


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


def parse_brief_status(text: str) -> str:
    head = "\n".join(text.splitlines()[:12])
    m = re.search(r"状态[：:]\s*`?([^`|\n]+)`?", head)
    if not m:
        return "UNDECLARED"
    raw = m.group(1).strip().upper()
    if "/" in raw or ".." in raw:
        return "DRAFT"
    for key in ("FINAL", "LOCKED-S7", "LOCKED-S6", "LOCKED-S5", "LOCKED-S4", "LOCKED-S3", "LOCKED-S2", "LOCKED-S1", "DRAFT"):
        if re.search(rf"\b{re.escape(key)}\b", raw):
            return key
    return "DRAFT"


def _is_placeholder_value(val: str) -> bool:
    s = (val or "").strip()
    if not s:
        return True
    if s.startswith("[") and s.endswith("]"):
        return True
    return bool(UNFILLED_HINT_RE.search(s))


def extract_collection_meta(text: str) -> dict[str, str]:
    title_line = ""
    for line in text.splitlines():
        if line.strip().startswith("# "):
            title_line = line.strip().lstrip("# ").strip()
            break
    cleaned_title = title_line.replace("COLLECTION_BRIEF ·", "").replace("COLLECTION_BRIEF", "").strip()
    if _is_placeholder_value(cleaned_title) or "[系列" in cleaned_title:
        cleaned_title = "[UNKNOWN]"

    gold_match = re.search(r"基准金价[：:]\s*`?([^`|\n]+)`?", text)
    gold_ref = gold_match.group(1).strip() if gold_match else ""
    if _is_placeholder_value(gold_ref):
        gold_ref = "[UNKNOWN]"

    def _field(label: str) -> str:
        pat = re.compile(rf"\*\*{re.escape(label)}\*\*[：:]\s*(.+)")
        m = pat.search(text)
        if not m:
            return "[UNKNOWN]"
        val = m.group(1).strip()
        if _is_placeholder_value(val):
            return "[UNKNOWN]"
        return val

    return {
        "collectionTitle": cleaned_title,
        "briefStatus": parse_brief_status(text),
        "goldBenchmark": gold_ref,
        "category": _field("目标赛道与品类"),
        "positioning": _field("品牌定位一句话"),
        "launchChannel": _field("首发渠道与上市节点"),
        "philosophy": _field("视觉哲学与母形 DNA"),
    }


def strip_signal_noise(text: str) -> str:
    """Clean text before L1 preset scoring: remove template labels, table headers, IP blacklists, placeholders."""
    cleaned_lines: list[str] = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("|"):
            # Skip table header & separator rows
            if re.match(r"^\|[\s:\-|]+\|$", s):
                continue
            if any(h in s for h in ("SKU 编号", "BOM上限", "毛利率(%)", "品类与角色", "净重上限")):
                continue
        if IP_BLACKLIST_LINE_RE.search(s):
            continue
        # Remove markdown heading numbers and bold field labels like `- **财务红线**：`
        s = re.sub(r"^##\s+\d+\.\s*", "", s)
        s = re.sub(r"^[-*]\s*\*\*[^*]+\*\*[：:]\s*", "", s)
        s = BRACKET_PLACEHOLDER_RE.sub(" ", s)
        s = re.sub(r"\[UNKNOWN[^\]]*\]", " ", s)
        s = NEED_UNLOCK_RE.sub(" ", s)
        # Drop generic template prompt labels if still present
        s = re.sub(r"(?:价格带阶梯|财务红线|MOQ\s*与\s*BEP|5\s*竞品拆解基准|外观侵权避雷清单)", " ", s)
        if s.strip():
            cleaned_lines.append(s.strip())
    return "\n".join(cleaned_lines)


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


def parse_vi_section_override(
    sec7: str,
    brief_status: str,
    vi_policy: dict,
) -> tuple[dict | None, str | None, list[str]]:
    """Parse §7 VI palette & fonts ONLY when §7 is formally frozen (LOCKED-S5+) and declares BOTH ZH & EN fonts."""
    warns: list[str] = []
    if not sec7:
        return None, "SECTION_7_EMPTY", warns
    if STAGE_RANK.get(brief_status, 0) < 5:
        return None, "SECTION_7_NOT_FROZEN", warns
    if UNFILLED_HINT_RE.search(sec7):
        return None, "SECTION_7_UNFILLED", warns

    hex_tokens: list[str] = []
    for m in HEX_RE.finditer(sec7):
        val = "#" + m.group(1).upper()
        if val not in hex_tokens:
            hex_tokens.append(val)
    if len(hex_tokens) < int(vi_policy.get("minValidHexColors", 2)):
        return None, "HEX_COLORS_INSUFFICIENT", warns

    zh_fonts: list[str] = []
    en_fonts: list[str] = []
    explicit_zh_role = False
    explicit_en_role = False
    for line in sec7.splitlines():
        low = line.lower()
        if "字体" not in line and "font" not in low:
            continue
        if "中英文字体与兜底字体" in line and "：" not in line.split("字体", 1)[-1]:
            continue
        if any(tok in line for tok in ("中文字体", "中文标题", "中文正文", "zhTitle", "zhBody")):
            explicit_zh_role = True
        if any(tok in line for tok in ("英文字体", "英文标题", "英文正文", "西文字体", "enTitle", "enBody")):
            explicit_en_role = True
        for cand in ("思源宋体", "Songti SC", "STSong", "思源黑体", "PingFang SC", "Microsoft YaHei", "方正", "霞鹜文楷", "SimSun", "SimHei"):
            if cand.lower() in low and cand not in zh_fonts:
                zh_fonts.append(cand)
        for cand in ("Didot", "Bodoni 72", "Bodoni", "Cormorant", "Baskerville", "Georgia", "Optima", "Helvetica Neue", "Garamond", "Calibri", "Arial"):
            if cand.lower() in low and cand not in en_fonts:
                en_fonts.append(cand)

    if vi_policy.get("requireFontDeclaration", True):
        if not (zh_fonts and en_fonts and (explicit_zh_role or explicit_en_role or (len(zh_fonts) >= 1 and len(en_fonts) >= 1))):
            warns.append(
                "[VI_FONT_ROLE_INCOMPLETE_WARN] §7 已冻结但未同时明示中文字体与英文字体角色，已保留一级预设避免半覆盖"
            )
            return None, "FONT_ROLE_INCOMPLETE", warns
        if not (explicit_zh_role and explicit_en_role):
            # Require explicit ZH & EN font role markers (e.g., 中文字体 / 英文字体 / zhTitle / enTitle)
            warns.append(
                "[VI_FONT_ROLE_INCOMPLETE_WARN] §7 缺少显式中文字体与英文字体角色标识（需明示中文字体与英文字体），未启用二级覆盖"
            )
            return None, "FONT_ROLE_INCOMPLETE", warns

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

    bg = labeled.get("bg") or hex_tokens[0]
    remaining = [c for c in hex_tokens if c != bg]
    text_primary = labeled.get("textPrimary") or (
        max(remaining, key=lambda c: contrast_ratio(c, bg)) if remaining else ("#F4EFE6" if is_dark_hex(bg) else "#1C1C1A")
    )
    rem2 = [c for c in remaining if c != text_primary]
    accent = labeled.get("accent") or (rem2[0] if rem2 else (remaining[0] if remaining else "#9A7B4F"))
    rem3 = [c for c in rem2 if c != accent]
    surface = labeled.get("surface") or (rem3[0] if rem3 else blend_hex(bg, "#FFFFFF" if is_dark_hex(bg) else "#000000", 0.06))

    text_secondary = blend_hex(text_primary, bg, 0.30)
    hairline = blend_hex(bg, text_primary, 0.16)
    accent_alt = blend_hex(accent, text_primary, 0.20)

    return (
        {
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
                "zhTitle": zh_fonts,
                "zhBody": zh_fonts[-1:] if len(zh_fonts) > 1 else zh_fonts,
                "enTitle": en_fonts,
                "enBody": en_fonts[-1:] if len(en_fonts) > 1 else en_fonts,
            },
        },
        None,
        warns,
    )


def route_style(brief_text: str, deck_type: str, style_override: str | None = None, blueprints: dict | None = None) -> dict:
    bp = blueprints or load_blueprints()
    canonical_deck = normalize_deck_type(deck_type, bp)
    deck_bp = get_deck_blueprint(canonical_deck, bp)
    cfg = load_presets()
    policy = cfg["routingPolicy"]
    weights = policy["weights"]
    caps = policy["caps"]
    sections = split_brief_sections(brief_text)
    brief_status = parse_brief_status(brief_text)

    signal_corpus = strip_signal_noise(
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
                deck_bp.get("defaultPreset", "quiet-luxury-lookbook"),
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
    vi_override_info: dict = {"applied": False}

    vi_mode = str(deck_bp.get("viOverrideMode", "if_frozen"))
    if vi_mode == "never":
        vi_override_info["skippedReason"] = "DECK_POLICY_NO_VI_OVERRIDE"
    else:
        vi_parsed, skip_reason, vi_warns = parse_vi_section_override(sections.get("7", ""), brief_status, policy["viOverride"])
        warnings.extend(vi_warns)
        if skip_reason:
            vi_override_info["skippedReason"] = skip_reason
        if vi_parsed:
            routing_level = "L2_VI_OVERRIDE"
            effective_palette = vi_parsed["palette"]
            effective_typo = vi_parsed["typography"]
            vi_override_info = {
                "applied": True,
                "detectedHexColors": vi_parsed["detectedHexColors"],
                "preservedLayoutPreset": base_preset["id"],
            }
            routing_reason += "；检测到 §7 正式冻结系列 VI 与双语字体角色，启用二级专属色板与字体覆盖"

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
        "viOverride": vi_override_info,
        "scores": score_board,
        "warnings": warnings,
    }


def probe_image_size(img_path: Path) -> dict | None:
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


def _safe_truncate_by_cjk(text: str, max_cjk: int) -> str:
    """Truncate to <= max_cjk CJK chars without slicing inside protected numbers/units/negations/risk qualifiers."""
    if count_cjk(text) <= max_cjk:
        return text
    protected_spans = [(m.start(), m.end()) for m in PROTECTED_SPAN_RE.finditer(text)]
    cut_idx = len(text)
    cjk_seen = 0
    for idx, ch in enumerate(text):
        if "\u4e00" <= ch <= "\u9fff":
            if cjk_seen >= max_cjk:
                cut_idx = idx
                break
            cjk_seen += 1
    # Never cut in the middle of a protected span; extend to end of span if partially crossed
    for ps, pe in protected_spans:
        if ps < cut_idx < pe:
            cut_idx = pe
            break
    # If protected spans exist after cut_idx (e.g., risk qualifier or price at tail), try condensing filler words first
    if any(ps >= cut_idx for ps, _ in protected_spans):
        condensed = re.sub(r"[（(][^）)]{1,24}[）)]", "", text)
        condensed = re.sub(r"(?:当前|本系列|通过|实现|确保|以及|并且|相关|整体|全面)", "", condensed).strip()
        if condensed and count_cjk(condensed) <= max_cjk:
            return condensed
    trimmed = text[:cut_idx].rstrip(" ，、；：:,.·|/-（(")
    return trimmed or text[:max_cjk]


def strip_process_log_lines(section_text: str) -> tuple[list[str], list[str], list[str]]:
    """Separate verified content lines from process/audit logs and full [NEED_UNLOCK] statements."""
    clean_lines: list[str] = []
    log_lines: list[str] = []
    unlock_statements: list[str] = []
    for raw in (section_text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if NEED_UNLOCK_RE.search(s):
            full_stmt = re.sub(r"^[-*]\s*", "", s).strip()
            if full_stmt and full_stmt not in unlock_statements:
                unlock_statements.append(full_stmt)
            # NEVER pass unverified / [NEED_UNLOCK] sentences to main slide body!
            continue
        if PROCESS_LOG_LINE_RE.search(s):
            log_lines.append(s[:160])
            continue
        clean_lines.append(raw)
    return clean_lines, log_lines, unlock_statements


def compress_action_title(title: str, max_cjk: int = MAX_ACTION_TITLE_CJK) -> str:
    s = re.sub(r"\s+", " ", (title or "").strip())
    if count_cjk(s) <= max_cjk:
        return s
    no_paren = re.sub(r"[（(][^）)]{2,}[）)]", "", s).strip()
    no_paren = re.sub(r"\s+", " ", no_paren).rstrip(" ·：:、，,")
    if no_paren and count_cjk(no_paren) <= max_cjk:
        return no_paren
    return _safe_truncate_by_cjk(no_paren or s, max_cjk)


def compress_bullet_point(text: str, max_cjk: int = MAX_BULLET_CJK) -> tuple[str | None, str | None]:
    """Compress a bullet safely.
    Returns (slide_bullet, withheld_unlock_statement).
    If the text carries [NEED_UNLOCK...] or [UNVERIFIED_NEEDS_BENCH_TEST], returns (None, full_text)
    so tags are NEVER stripped onto slides!
    """
    raw = (text or "").strip()
    if not raw:
        return None, None
    if NEED_UNLOCK_RE.search(raw):
        return None, re.sub(r"^[-*]\s*", "", raw).strip()
    if PROCESS_LOG_LINE_RE.search(raw):
        return None, None

    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw)
    s = s.replace("`", "")
    s = re.sub(r"\s+", " ", s).strip(" ；;，,。.")
    if not s:
        return None, None
    if count_cjk(s) <= max_cjk:
        return s, None
    # Try clause split only if the head preserves all protected spans present in s
    all_protected = [m.group(0) for m in PROTECTED_SPAN_RE.finditer(s)]
    for sep in ("；", "。", "，", " | "):
        if sep in s:
            head = s.split(sep, 1)[0].strip()
            if 6 <= count_cjk(head) <= max_cjk and all(p in head for p in all_protected):
                return head, None
    return _safe_truncate_by_cjk(s, max_cjk), None


def extract_bullets(section_text: str, max_items: int = 4) -> tuple[list[str], list[str], list[str]]:
    clean_lines, log_lines, unlock_stmts = strip_process_log_lines(section_text)
    out: list[str] = []
    for raw in clean_lines:
        s = raw.strip()
        if s.startswith("- ") or s.startswith("* "):
            body = s[2:].strip()
            if not body or _is_placeholder_value(body):
                continue
            item, withheld = compress_bullet_point(body, MAX_BULLET_CJK)
            if withheld and withheld not in unlock_stmts:
                unlock_stmts.append(withheld)
            if item:
                out.append(item)
        if len(out) >= max_items:
            break
    return out, log_lines, unlock_stmts


def parse_stage_summary_doc(doc_path: Path | None, blueprints: dict) -> dict | None:
    """Deterministically parse the fixed 5-heading report summary section from a formal stage Markdown doc."""
    if doc_path is None or not doc_path.is_file():
        return None
    text = doc_path.read_text(encoding="utf-8")
    req_headings = blueprints.get("requiredSummaryHeadings") or [
        "## 汇报结论", "## 关键数据", "## 精选素材", "## 待决策项", "## 证据来源"
    ]
    buckets: dict[str, list[str]] = {h: [] for h in req_headings}
    current: str | None = None
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("## "):
            matched = next((h for h in req_headings if s.startswith(h)), None)
            current = matched
            continue
        if current is not None and s:
            buckets[current].append(s)

    def _clean_items(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
        items: list[str] = []
        logs: list[str] = []
        unlocks: list[str] = []
        for ln in lines:
            if NEED_UNLOCK_RE.search(ln):
                unlocks.append(re.sub(r"^[-*]\s*", "", ln).strip())
                continue
            if PROCESS_LOG_LINE_RE.search(ln):
                logs.append(ln[:160])
                continue
            body = re.sub(r"^[-*]\s*", "", ln).strip()
            if body and not _is_placeholder_value(body):
                items.append(body)
        return items, logs, unlocks

    conclusions, l1, u1 = _clean_items(buckets["## 汇报结论"])
    key_data_raw, l2, u2 = _clean_items(buckets["## 关键数据"])
    assets_raw, l3, u3 = _clean_items(buckets["## 精选素材"])
    decisions, l4, u4 = _clean_items(buckets["## 待决策项"])
    sources, l5, u5 = _clean_items(buckets["## 证据来源"])

    kv_data: list[dict] = []
    for item in key_data_raw:
        if item.startswith("|"):
            continue
        parts = re.split(r"[：:]", item, maxsplit=1)
        if len(parts) == 2:
            k = re.sub(r"\*", "", parts[0]).strip()
            v_all = parts[1].strip()
            v_parts = [p.strip() for p in v_all.split("|")]
            kv_data.append({"label": k, "value": v_parts[0], "note": v_parts[1] if len(v_parts) > 1 else ""})

    assets: list[dict] = []
    tier_lookup = {t["code"]: t["label"] for t in (blueprints.get("assetAuthenticityTiers") or [])}
    for item in assets_raw:
        if item.startswith("|") and re.match(r"^\|[\s:\-|]+\|$", item):
            continue
        cols = [c.strip().strip("`") for c in item.strip("|").split("|")]
        if len(cols) >= 2 and not any(h in cols[0] for h in ("角色", "素材角色", "编号")):
            tcode = cols[2] if len(cols) >= 3 and re.match(r"^T\d{2}$", cols[2]) else "T05"
            assets.append({
                "role": cols[0],
                "path": cols[1],
                "tierCode": tcode,
                "tierLabel": tier_lookup.get(tcode, tcode),
                "note": cols[3] if len(cols) >= 4 else "",
            })

    present_headings = [h for h in req_headings if buckets[h]]
    return {
        "path": str(doc_path),
        "presentHeadings": present_headings,
        "missingHeadings": [h for h in req_headings if h not in present_headings],
        "conclusions": conclusions,
        "keyData": kv_data,
        "assets": assets,
        "decisions": decisions,
        "sources": sources,
        "logs": l1 + l2 + l3 + l4 + l5,
        "unlocks": list(dict.fromkeys(u1 + u2 + u3 + u4 + u5)),
    }


def parse_brief_sku_table(sec4: str) -> list[dict]:
    skus: list[dict] = []
    for raw in (sec4 or "").splitlines():
        s = raw.strip()
        if s.startswith("|") and not re.match(r"^\|[\s:\-|]+\|$", s):
            cols = [c.strip().strip("`") for c in s.strip("|").split("|")]
            if not cols or "SKU" in cols[0] and "编号" in cols[0]:
                continue
            m = re.search(r"\b(SKU-[A-Za-z0-9_-]+)\b", cols[0])
            if not m:
                continue
            skus.append({
                "skuCode": m.group(1),
                "role": cols[1] if len(cols) > 1 else "[UNKNOWN]",
                "alloy": cols[2] if len(cols) > 2 else "[UNKNOWN]",
                "weightMaxG": cols[3] if len(cols) > 3 else "[UNKNOWN]",
                "gems": cols[4] if len(cols) > 4 else "[UNKNOWN]",
                "craft": cols[5] if len(cols) > 5 else "[UNKNOWN]",
                "bomMax": cols[6] if len(cols) > 6 else "[UNKNOWN]",
                "retailPrice": cols[7] if len(cols) > 7 else "[UNKNOWN]",
                "grossMargin": cols[8] if len(cols) > 8 else "[UNKNOWN]",
            })
        elif "SKU-" in s:
            m = re.search(r"\b(SKU-[A-Za-z0-9_-]+)\b", s)
            if m:
                w_m = re.search(r"净重上限\s*([\d.]+)\s*g", s)
                a_m = re.search(r"\b(Au750(?:-[A-Z]+)?|Au999|Pt950|Ag925|S925)\b", s)
                mg_m = re.search(r"毛利率\s*([\d.]+)\s*%", s)
                skus.append({
                    "skuCode": m.group(1),
                    "role": "核心款",
                    "alloy": a_m.group(1) if a_m else "[UNKNOWN]",
                    "weightMaxG": w_m.group(1) if w_m else "[UNKNOWN]",
                    "gems": "[UNKNOWN]",
                    "craft": "[UNKNOWN]",
                    "bomMax": "[UNKNOWN]",
                    "retailPrice": "[UNKNOWN]",
                    "grossMargin": f"{mg_m.group(1)}%" if mg_m else "[UNKNOWN]",
                })
    return skus


def parse_brief_families(sections: dict[str, str], brief_skus: list[dict]) -> list[str]:
    families: list[str] = []
    for k in ("3", "4", "5"):
        for m in re.finditer(r"产品家族[：:]\s*([^\n]+)", sections.get(k, "")):
            for tok in re.split(r"[、,/，|]+", m.group(1)):
                t = tok.strip()
                if t and not _is_placeholder_value(t) and t not in families:
                    families.append(t)
    if not families and brief_skus:
        families = ["核心系列家族"]
    return families


def _to_float(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    s = re.sub(r"[¥￥,%gGmm\s>=<=]", "", str(val))
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def reconcile_financials(
    sections: dict[str, str],
    brief_skus: list[dict],
    bom_budget: dict | None,
    tech_pack: dict | None,
) -> dict:
    """Reconcile retailPrice, weightBudgetMaxG and minGrossMargin across BRIEF, bom-budget.json & FACTORY_TECH_PACK.json."""
    mismatches: list[str] = []
    checked_pairs: list[str] = []

    bom_skus: dict[str, dict] = {}
    if isinstance(bom_budget, dict):
        if isinstance(bom_budget.get("skus"), list):
            for item in bom_budget["skus"]:
                if isinstance(item, dict) and item.get("skuCode"):
                    bom_skus[str(item["skuCode"])] = item
        elif bom_budget.get("skuCode"):
            bom_skus[str(bom_budget["skuCode"])] = bom_budget

    # Extract BRIEF §3 minGrossMargin
    brief_min_margin: float | None = None
    m_mg = re.search(r"最低毛利率\s*>=?\s*`?(\d+(?:\.\d+)?)\s*%`?", sections.get("3", ""))
    if m_mg:
        brief_min_margin = float(m_mg.group(1)) / 100.0

    # 1. Reconcile bom-budget.json <-> FACTORY_TECH_PACK.json
    if tech_pack and bom_skus:
        tp_sku = str(tech_pack.get("skuCode") or "").strip()
        if tp_sku and tp_sku in bom_skus:
            checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku})")
            b_item = bom_skus[tp_sku]
            b_rp = _to_float((b_item.get("bomEconomics") or {}).get("retailPrice"))
            t_rp = _to_float((tech_pack.get("bomEconomics") or {}).get("retailPrice"))
            if b_rp is not None and t_rp is not None and b_rp > 0 and abs(b_rp - t_rp) / b_rp > 0.005:
                mismatches.append(
                    f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 零售价在 bom-budget.json (¥{b_rp:g}) 与起版单 (¥{t_rp:g}) 不一致"
                )
            b_w = _to_float((b_item.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
            t_w = _to_float((tech_pack.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
            if b_w is not None and t_w is not None and abs(b_w - t_w) > 0.02:
                mismatches.append(
                    f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 净重上限在 bom-budget.json ({b_w}g) 与起版单 ({t_w}g) 不一致"
                )
            b_mg = _to_float((b_item.get("bomEconomics") or {}).get("minGrossMargin"))
            t_mg = _to_float((tech_pack.get("bomEconomics") or {}).get("minGrossMargin"))
            if b_mg is not None and t_mg is not None and abs(b_mg - t_mg) > 0.005:
                mismatches.append(
                    f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 最低毛利门禁在 bom-budget.json ({b_mg:.1%}) 与起版单 ({t_mg:.1%}) 不一致"
                )
        elif tp_sku:
            mismatches.append(
                f"[FINANCIAL_RECONCILIATION_MISMATCH] 起版单 SKU {tp_sku} 未在 bom-budget.json 中登记"
            )

    # 2. Reconcile BRIEF §3–§4 <-> bom-budget.json / FACTORY_TECH_PACK.json
    brief_by_sku = {s["skuCode"]: s for s in brief_skus}
    for src_label, src_map in (("bom-budget.json", bom_skus), ("FACTORY_TECH_PACK.json", {str(tech_pack.get("skuCode")): tech_pack} if tech_pack and tech_pack.get("skuCode") else {})):
        for sku, obj in src_map.items():
            o_mg = _to_float((obj.get("bomEconomics") or {}).get("minGrossMargin"))
            if brief_min_margin is not None and o_mg is not None and o_mg + 1e-6 < brief_min_margin:
                checked_pairs.append(f"BRIEF §3 <-> {src_label} ({sku} minGrossMargin)")
                mismatches.append(
                    f"[FINANCIAL_RECONCILIATION_MISMATCH] {src_label} SKU {sku} 最低毛利 {o_mg:.1%} 低于 BRIEF §3 红线 {brief_min_margin:.1%}"
                )
            if sku in brief_by_sku:
                checked_pairs.append(f"BRIEF §4 <-> {src_label} ({sku})")
                bs = brief_by_sku[sku]
                b_rp = _to_float(bs.get("retailPrice"))
                o_rp = _to_float((obj.get("bomEconomics") or {}).get("retailPrice"))
                if b_rp is not None and o_rp is not None and b_rp > 0 and abs(b_rp - o_rp) / b_rp > 0.005:
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] BRIEF §4 与 {src_label} 在 SKU {sku} 零售价不一致 (¥{b_rp:g} vs ¥{o_rp:g})"
                    )
                b_wm = _to_float(bs.get("weightMaxG"))
                o_wm = _to_float((obj.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
                if b_wm is not None and o_wm is not None and abs(b_wm - o_wm) > 0.02:
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] BRIEF §4 与 {src_label} 在 SKU {sku} 净重上限不一致 ({b_wm}g vs {o_wm}g)"
                    )

    return {
        "passed": len(mismatches) == 0,
        "checkedPairs": checked_pairs,
        "mismatches": mismatches,
    }


def _resolve_six_angles(
    tech_pack: dict | None,
    renders_dir: Path | None,
    project_root: Path | None,
    sku_code: str,
) -> list[dict]:
    """Role-safe 6-angle render resolver; NEVER raises IndexError when <6 renders exist."""
    raw_list = list(((tech_pack or {}).get("attachments") or {}).get("renders") or [])
    matched_by_role: dict[str, str] = {}
    for rel in raw_list:
        s = str(rel).strip()
        if not s:
            continue
        low = Path(s).name.lower()
        for role_id, tokens, _ in CANONICAL_ANGLE_ROLES:
            if role_id not in matched_by_role and any(tok in low for tok in tokens):
                matched_by_role[role_id] = s
                break

    def _resolve_one(role_id: str, rel_path: str) -> dict:
        candidates: list[Path] = []
        if renders_dir is not None:
            if rel_path:
                candidates.append(renders_dir / Path(rel_path).name)
                candidates.append(renders_dir / rel_path)
            candidates.append(renders_dir / f"{role_id}.png")
        else:
            if project_root is not None:
                if rel_path:
                    candidates.append(project_root / rel_path)
                if sku_code and sku_code != "[UNKNOWN]":
                    candidates.append(project_root / "04-3d-cad" / sku_code / "studio_renders" / f"{role_id}.png")
            if rel_path:
                candidates.append(Path(rel_path))
        for cand in candidates:
            if cand.is_file():
                return {
                    "role": role_id,
                    "path": str(cand),
                    "exists": True,
                    "dimensions": probe_image_size(cand),
                    "assetTier": "T05",
                    "assetTierLabel": "3D 精渲",
                }
        fallback_rel = rel_path or (
            f"04-3d-cad/{sku_code}/studio_renders/{role_id}.png" if (sku_code and sku_code != "[UNKNOWN]") else f"04-3d-cad/studio_renders/{role_id}.png"
        )
        return {
            "role": role_id,
            "path": fallback_rel,
            "exists": False,
            "dimensions": None,
            "assetTier": "T01",
            "assetTierLabel": "市场参考图",
        }

    return [_resolve_one(role_id, matched_by_role.get(role_id, "")) for role_id, _, _ in CANONICAL_ANGLE_ROLES]


def _chunk_table_slides(
    base_slide: dict,
    max_rows: int = 7,
) -> list[dict]:
    """Paginate tables exceeding max_rows into clean continuation slides (no shrinking/cramming)."""
    tbl = base_slide.get("table")
    if not tbl or len(tbl.get("rows") or []) <= max_rows:
        return [base_slide]
    rows = tbl["rows"]
    headers = tbl.get("headers") or []
    total_pages = math.ceil(len(rows) / max_rows)
    out: list[dict] = []
    for p_idx in range(total_pages):
        chunk = rows[p_idx * max_rows : (p_idx + 1) * max_rows]
        sl = dict(base_slide)
        sl["title"] = f"{base_slide['title']}（{p_idx + 1}/{total_pages}）"
        sl["table"] = {"headers": headers, "rows": chunk}
        if p_idx > 0:
            sl["layoutType"] = "comparison_table"
        out.append(sl)
    return out


def _fmt_val(val: object, suffix: str = "", prefix: str = "", missing_facts: list[str] | None = None, field_name: str = "") -> str:
    if val is None or str(val).strip() == "" or str(val).strip() == "[UNKNOWN]":
        if missing_facts is not None and field_name and field_name not in missing_facts:
            missing_facts.append(field_name)
        return "[UNKNOWN]"
    return f"{prefix}{val}{suffix}"


def section_has_real_content(sec_text: str) -> bool:
    if not sec_text:
        return False
    body_lines = [ln.strip() for ln in sec_text.splitlines() if ln.strip() and not ln.strip().startswith("## ")]
    if not body_lines:
        return False
    joined = "\n".join(body_lines)
    if UNFILLED_HINT_RE.search(joined):
        return False
    cleaned = re.sub(r"[#*`|_\-\s]", "", joined)
    return len(cleaned) >= 18


def build_slides_for_deck(
    canonical_deck: str,
    deck_bp: dict,
    meta: dict[str, str],
    sections: dict[str, str],
    stage_summaries: dict[str, dict],
    brief_skus: list[dict],
    bom_budget: dict | None,
    tech_pack: dict | None,
    audit_report: dict | None,
    packaging_spec: dict | None,
    renders_dir: Path | None,
    project_root: Path | None,
    presets_cfg: dict,
    prototype_variant: str = "v1_pre_mold",
    mode: str = "draft",
) -> tuple[list[dict], list[str], list[str]]:
    """Build slides strictly from verified sources with zero hardcoded fake numbers or fake green conclusions."""
    missing_facts: list[str] = []
    all_logs: list[str] = []
    all_unlocks: list[str] = []

    max_table_rows = int((presets_cfg.get("densityLimits") or {}).get("maxTableRows", 7))
    max_bullets = int((presets_cfg.get("densityLimits") or {}).get("maxBulletsPerSlide", 4))

    def _sec_bullets(sec_key: str, stage_key: str | None = None) -> list[str]:
        if stage_key and stage_key in stage_summaries:
            ss = stage_summaries[stage_key]
            all_logs.extend(ss.get("logs") or [])
            for u in ss.get("unlocks") or []:
                if u not in all_unlocks:
                    all_unlocks.append(u)
            if ss.get("conclusions"):
                res: list[str] = []
                for c in ss["conclusions"]:
                    cb, wh = compress_bullet_point(c, MAX_BULLET_CJK)
                    if wh and wh not in all_unlocks:
                        all_unlocks.append(wh)
                    if cb:
                        res.append(cb)
                if res:
                    return res[:max_bullets]
        b, logs, unlocks = extract_bullets(sections.get(sec_key, ""), max_items=max_bullets)
        all_logs.extend(logs)
        for u in unlocks:
            if u not in all_unlocks:
                all_unlocks.append(u)
        return b

    s1 = _sec_bullets("1", "01")
    s2 = _sec_bullets("2", "01")
    s3 = _sec_bullets("3", "02")
    s5 = _sec_bullets("5", "03")
    s6 = _sec_bullets("6", "04")
    s7 = _sec_bullets("7", "05")
    s8 = _sec_bullets("8", "06")

    def _or_unknown(lst: list[str], fact_key: str) -> list[str]:
        if lst:
            return lst
        if fact_key not in missing_facts:
            missing_facts.append(fact_key)
        return [f"待补充冻结结论（{fact_key}: [UNKNOWN]）"]

    zh_deck_title = deck_bp["zhTitle"]
    en_kicker = deck_bp["enKicker"]
    col_title = meta["collectionTitle"]
    if col_title == "[UNKNOWN]" and "collectionTitle" not in missing_facts:
        missing_facts.append("collectionTitle")

    # Resolve real SKU / tech_pack / BOM values (ZERO fake fallbacks!)
    sku_code = str((tech_pack or {}).get("skuCode") or (brief_skus[0]["skuCode"] if brief_skus else "[UNKNOWN]"))
    if sku_code == "[UNKNOWN]" and canonical_deck in ("3d-prototyping", "product-design", "master-proposal"):
        missing_facts.append("skuCode")

    angles = _resolve_six_angles(tech_pack, renders_dir, project_root, sku_code)
    hero_angle = angles[0]
    bottom_angle = angles[4]
    macro_angle = angles[5]

    dims = (tech_pack or {}).get("dimensionsMm") or {}
    wv = (tech_pack or {}).get("weightAndVolume") or {}
    bom = (tech_pack or {}).get("bomEconomics") or {}
    if not bom and isinstance(bom_budget, dict):
        if isinstance(bom_budget.get("skus"), list) and bom_budget["skus"]:
            bom = (bom_budget["skus"][0] or {}).get("bomEconomics") or {}
            if not wv:
                wv = (bom_budget["skus"][0] or {}).get("weightAndVolume") or {}
        else:
            bom = bom_budget.get("bomEconomics") or {}
            if not wv:
                wv = bom_budget.get("weightAndVolume") or {}

    alloy_val = _fmt_val(((tech_pack or {}).get("metalSpec") or {}).get("alloy") or (brief_skus[0]["alloy"] if brief_skus else None), missing_facts=missing_facts, field_name="metalSpec.alloy")
    net_wt_val = _fmt_val(wv.get("estimatedNetWeightG"), suffix="g", missing_facts=missing_facts, field_name="weightAndVolume.estimatedNetWeightG")
    max_wt_val = _fmt_val(wv.get("targetWeightBudgetMaxG") or (brief_skus[0]["weightMaxG"] if brief_skus else None), suffix="" if str(wv.get("targetWeightBudgetMaxG") or "").endswith("g") else "g", missing_facts=missing_facts, field_name="weightAndVolume.targetWeightBudgetMaxG")
    if max_wt_val == "[UNKNOWN]g":
        max_wt_val = "[UNKNOWN]"
    vol_val = _fmt_val(wv.get("blenderNetVolumeMm3"), suffix="mm3", missing_facts=missing_facts, field_name="weightAndVolume.blenderNetVolumeMm3")
    min_wall_val = _fmt_val(dims.get("minWallThickness"), suffix="mm", missing_facts=missing_facts, field_name="dimensionsMm.minWallThickness")
    shank_w_val = _fmt_val(dims.get("shankWidthBottom"), suffix="mm", missing_facts=missing_facts, field_name="dimensionsMm.shankWidthBottom")
    shank_t_val = _fmt_val(dims.get("shankThicknessBottom"), suffix="mm", missing_facts=missing_facts, field_name="dimensionsMm.shankThicknessBottom")
    crown_h_val = _fmt_val(dims.get("crownHeight"), suffix="mm", missing_facts=missing_facts, field_name="dimensionsMm.crownHeight")
    size_std_val = _fmt_val(dims.get("sizeStandard"), missing_facts=missing_facts, field_name="dimensionsMm.sizeStandard")

    rp_raw = _to_float(bom.get("retailPrice"))
    retail_price_val = f"¥{int(rp_raw):,}" if rp_raw is not None else _fmt_val(None, missing_facts=missing_facts, field_name="bomEconomics.retailPrice")
    mg_raw = _to_float(bom.get("minGrossMargin"))
    min_margin_val = f">={int(round(mg_raw * 100))}%" if mg_raw is not None else _fmt_val(None, missing_facts=missing_facts, field_name="bomEconomics.minGrossMargin")

    # Derive real audit summary (NEVER fabricate "全绿")
    def _real_audit_bullets() -> list[str]:
        if isinstance(audit_report, dict):
            parts = audit_report.get("parts") or []
            nm_total = sum(int(p.get("nonManifoldEdges", 0)) for p in parts if isinstance(p, dict))
            cav = int(audit_report.get("sealedHollowCavities", 0))
            gems_pen = len(audit_report.get("gemPavilionPenetrations") or [])
            return [
                f"实测部件 {len(parts)} 项：非流形边 {nm_total}，密闭空腔 {cav}",
                f"宝石亭部穿透记录 {gems_pen} 项，净体积 {audit_report.get('totalNetVolumeMm3', '[UNKNOWN]')}mm3",
                f"数据来源：audit.json（非脚本臆断）",
            ]
        checks = (tech_pack or {}).get("auditChecksPassed")
        if isinstance(checks, dict):
            passed_keys = [k for k, v in checks.items() if v is True]
            pending_keys = [k for k, v in checks.items() if v is not True]
            if not pending_keys:
                return [
                    f"起版单 6 项几何审计标志实测全通过（{len(passed_keys)}/6）",
                    f"最小壁厚 {min_wall_val}，净重 {net_wt_val}（上限 {max_wt_val}）",
                    "请随起版单附带 audit.json 原件留档复核",
                ]
            if "auditReport" not in missing_facts:
                missing_facts.append("auditReport")
            return [
                f"起版单尚有 {len(pending_keys)} 项审计未实测通过（待检：{', '.join(pending_keys[:3])}）",
                "待运行 blender_jewelry_audit.py --verify-report 回填实测结果",
                f"当前最小壁厚登记值 {min_wall_val}，严禁未经实测宣称全绿",
            ]
        if "auditReport" not in missing_facts:
            missing_facts.append("auditReport")
        return [
            "尚未接入 audit.json 或起版单实测审计记录（[UNKNOWN]）",
            "待执行 blender_jewelry_audit.py 核验水密/三层壁厚/空腔与间隙",
            "未完成 L0 几何实测前严禁进入正式发厂阶段",
        ]

    # Build real SKU table rows from brief_skus or bom_budget or tech_pack
    sku_table_rows: list[list[str]] = []
    if brief_skus:
        for s in brief_skus:
            sku_table_rows.append([s["skuCode"], s["role"], s["alloy"], s["weightMaxG"], s["retailPrice"], s["grossMargin"]])
    elif isinstance(bom_budget, dict) and isinstance(bom_budget.get("skus"), list) and bom_budget["skus"]:
        for item in bom_budget["skus"]:
            be = item.get("bomEconomics") or {}
            wvv = item.get("weightAndVolume") or {}
            rp = _to_float(be.get("retailPrice"))
            mg = _to_float(be.get("minGrossMargin"))
            sku_table_rows.append([
                str(item.get("skuCode", "[UNKNOWN]")),
                str(item.get("productCategory", "[UNKNOWN]")),
                str(((item.get("metalSpec") or {}).get("alloy")) or "[UNKNOWN]"),
                f"{wvv['targetWeightBudgetMaxG']}g" if wvv.get("targetWeightBudgetMaxG") is not None else "[UNKNOWN]",
                f"¥{int(rp):,}" if rp is not None else "[UNKNOWN]",
                f">={int(round(mg * 100))}%" if mg is not None else "[UNKNOWN]",
            ])
    elif tech_pack:
        sku_table_rows.append([sku_code, str(tech_pack.get("productCategory", "[UNKNOWN]")), alloy_val, max_wt_val, retail_price_val, min_margin_val])
    else:
        if "skuTable" not in missing_facts:
            missing_facts.append("skuTable")
        sku_table_rows.append(["[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]"])

    # Packaging real summary (no fake green)
    pkg_rows: list[list[str]] = []
    if isinstance(packaging_spec, dict):
        pkg_cost = packaging_spec.get("packagingCost")
        pkg_rp = packaging_spec.get("retailPrice")
        ratio_txt = f"{(float(pkg_cost) / float(pkg_rp)) * 100:.1f}%" if (pkg_cost and pkg_rp) else "[UNKNOWN]"
        pkg_rows = [
            ["首饰盒与内衬", f"槽位 {packaging_spec.get('insertSlotLWMm', '[UNKNOWN]')} / 盖净高 {packaging_spec.get('lidInnerHeadroomMm', '[UNKNOWN]')}mm", f"出血 {packaging_spec.get('printBleedMm', '[UNKNOWN]')}mm", f"占比 {ratio_txt}"],
            ["防氧化内衬", f"无硫内衬={'是' if packaging_spec.get('sulfurFreeLiner') else '否'}（材质 {packaging_spec.get('alloy', '[UNKNOWN]')}）", "禁含硫胶水", "实测数据"],
            ["印后工艺", f"烫金字高 {packaging_spec.get('foilTextHeightMm', '[UNKNOWN]')}mm", f"线宽 {packaging_spec.get('foilLineWidthMm', '[UNKNOWN]')}mm", f"单套 ¥{pkg_cost if pkg_cost is not None else '[UNKNOWN]'}"],
        ]
    else:
        if canonical_deck in ("vi-packaging-marketing", "master-proposal") and "packagingSpec" not in missing_facts:
            missing_facts.append("packagingSpec")
        pkg_rows = [
            ["外盒与内衬槽", "[UNKNOWN]（待读 packaging-spec.json）", "规范要求出血 3.0mm", "[UNKNOWN]"],
            ["防氧化内衬", "[UNKNOWN]（易氧化材质须无硫内衬）", "禁含硫胶水", "[UNKNOWN]"],
            ["印后与国标挂牌", "[UNKNOWN]（待核 GB 11887 / 16552）", "字高 >=2.2mm / 线宽 >=0.25mm", "[UNKNOWN]"],
        ]

    # Parse real competitors from BRIEF §2 or 01 stage summary (ZERO hardcoded 头部标杆 A)
    comp_rows: list[list[str]] = []
    for raw in (sections.get("2", "")).splitlines():
        if raw.strip().startswith("|") and not re.match(r"^\|[\s:\-|]+\|$", raw.strip()):
            cols = [c.strip() for c in raw.strip().strip("|").split("|")]
            if cols and not any(h in cols[0] for h in ("竞品", "品牌")) and len(cols) >= 4:
                comp_rows.append(cols[:5] + ["[UNKNOWN]"] * max(0, 5 - len(cols)))
    if not comp_rows:
        if canonical_deck in ("market-research", "master-proposal") and "competitorTable" not in missing_facts:
            missing_facts.append("competitorTable")
        comp_rows = [
            ["[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "待补 5 竞品实采表"],
            ["本系列卡位", meta["category"], "[UNKNOWN]", retail_price_val, meta["positioning"]],
        ]

    rich_12 = section_has_real_content(sections.get("1", "")) and section_has_real_content(sections.get("2", ""))
    rich_34 = section_has_real_content(sections.get("3", "")) or bool(brief_skus) or bool(bom_budget)
    rich_56 = section_has_real_content(sections.get("5", "")) and (section_has_real_content(sections.get("6", "")) or tech_pack is not None)
    rich_78 = section_has_real_content(sections.get("7", "")) and section_has_real_content(sections.get("8", ""))
    families = parse_brief_families(sections, brief_skus)

    def _prov(files: list[str], secs: list[str], bindings: list[str] | None = None, tiers: list[str] | None = None) -> dict:
        return {
            "sourceFiles": files,
            "sections": secs,
            "dataBindings": bindings or [],
            "assetTiers": tiers or [],
        }

    raw_slides: list[dict] = []

    if canonical_deck == "market-research":
        doc01 = stage_summaries.get("01")
        src01 = ["COLLECTION_BRIEF.md"] + ([doc01["path"]] if doc01 else [])
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "bullets": [meta["category"], f"基准金价：{meta['goldBenchmark']}"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["header", "§1"])},
            {"layoutType": "executive_summary", "kicker": "01 / R&D CHARTER", "title": "研发目标任务书与核心立项结论", "bullets": _or_unknown(s1, "stage01.conclusions"), "notesSource": "COLLECTION_BRIEF §1 + 01-market-research.md", "provenance": _prov(src01, ["§1", "## 汇报结论"])},
            {"layoutType": "two_column_cards", "kicker": "02 / SCOPE & CHANNEL", "title": "目标赛道定界与首发渠道策略", "columnTitles": ["赛道与定位", "首发渠道与节点"], "bullets": [f"赛道品类：{meta['category']}", f"定位声明：{meta['positioning']}", f"渠道节点：{meta['launchChannel']}", "依据阶段 01 实采口径定界"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["§1"])},
            {"layoutType": "kpi_metrics", "kicker": "03 / GOLD SENSITIVITY", "title": "当日基准金价与波动承受边界", "kpis": [{"value": meta["goldBenchmark"][:14], "label": "基准金价锚点", "note": "严禁混入品牌零售价"}, {"value": "±15%", "label": "金价压力测试", "note": "双向敏感度复核"}, {"value": min_margin_val, "label": "毛利门禁参考", "note": "以阶段 02 终审为准"}], "bullets": [f"基准金价：{meta['goldBenchmark']}", f"首发渠道：{meta['launchChannel']}"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["§1"], ["goldBenchmark"])},
        ]
        raw_slides.extend(_chunk_table_slides(
            {"layoutType": "comparison_table", "kicker": "04 / COMPETITORS", "title": "竞品材质成色、克重区间与价带拆解", "table": {"headers": ["竞品角色", "成色与克重", "主石配置", "零售价带", "核心差异空位"], "rows": comp_rows}, "bullets": _or_unknown(s2[:2], "stage01.competitors"), "notesSource": "COLLECTION_BRIEF §2", "provenance": _prov(src01, ["§2", "## 关键数据"])},
            max_rows=max_table_rows,
        ))
        raw_slides.extend([
            {"layoutType": "three_column_pillars", "kicker": "05 / CAPABILITY", "title": "自有资源与供应链承接能力盘点", "bullets": [f"供应链产能：{s1[0] if s1 else '[UNKNOWN]'}", f"核心工艺优势：{s2[0] if s2 else '[UNKNOWN]'}", f"渠道承接：{meta['launchChannel']}"], "notesSource": "01-market-research.md", "provenance": _prov(src01, ["§1", "§2"])},
            {"layoutType": "two_column_cards", "kicker": "06 / JTBD & SOCIAL", "title": "核心客群画像与社媒意图实证", "columnTitles": ["客群待办任务", "社媒意图与规模"], "bullets": _or_unknown(s2, "stage01.jtbd_social"), "notesSource": "01-market-research.md", "provenance": _prov(src01, ["§2"])},
            {"layoutType": "compliance_checklist", "kicker": "07 / IP CLEARANCE", "title": "外观侵权高维权禁区清零清单", "checkStatus": "PASS" if rich_12 else "DRAFT", "bullets": ["高维权经典母形禁区已写入阶段 03 设计否决依据", "所有竞品外观差异化证据归档至 01-market-research/", "未补采数据一律标 [UNKNOWN] 严禁拍脑袋编造"], "notesSource": "COLLECTION_BRIEF §2", "provenance": _prov(src01, ["§2"])},
            {"layoutType": "closing_signoff", "kicker": "DECISION GATE", "title": "阶段 01 立项拍板与下阶段契约", "bullets": (doc01.get("decisions")[:3] if (doc01 and doc01.get("decisions")) else ["确认研发目标任务书、赛道品类与首发渠道", "确认当日基准金价日期与外观侵权避雷清单"]), "notesSource": "HANDOFF.md", "provenance": _prov(src01, ["## 待决策项"])},
        ])

    elif canonical_deck == "product-planning":
        doc02 = stage_summaries.get("02")
        src02 = ["COLLECTION_BRIEF.md"] + ([doc02["path"]] if doc02 else []) + (["02-product-planning/bom-budget.json"] if bom_budget else [])
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "bullets": [meta["category"], f"SKU 数量：{len(brief_skus) or '[UNKNOWN]'}"], "notesSource": "COLLECTION_BRIEF §3–§4", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "executive_summary", "kicker": "01 / POSITIONING", "title": "系列定位宣言与商业企划结论", "bullets": _or_unknown(s3, "stage02.conclusions"), "notesSource": "02-product-planning.md", "provenance": _prov(src02, ["§3", "## 汇报结论"])},
            {"layoutType": "timeline_roadmap", "kicker": "02 / LAUNCH WAVES", "title": "主推、辅助、促销结构与分批上市波次", "bullets": _or_unknown(s3[:3], "stage02.launchWaves") + [f"首发渠道：{meta['launchChannel']}"], "notesSource": "COLLECTION_BRIEF §3–§4", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "kpi_metrics", "kicker": "03 / ECONOMICS", "title": "价格带锚定、克重上限与毛利红线", "kpis": [{"value": max_wt_val, "label": "代表款净重上限", "note": "严控金重防定价脱节"}, {"value": retail_price_val, "label": "代表款零售定价", "note": "全渠道价格带锚点"}, {"value": min_margin_val, "label": "最低毛利红线", "note": "含渠道扣点与包材"}], "bullets": _or_unknown(s3[:2], "stage02.financials"), "notesSource": "bom-budget.json", "provenance": _prov(src02, ["§3", "bom-budget.json"], ["retailPrice", "minGrossMargin"])},
        ]
        raw_slides.extend(_chunk_table_slides(
            {"layoutType": "comparison_table", "kicker": "04 / SKU MATRIX", "title": "SKU 金字塔矩阵与单款 BOM 预算表", "table": {"headers": ["SKU 编号", "角色", "材质成色", "净重上限", "零售价", "毛利率"], "rows": sku_table_rows}, "bullets": ["超 7 行自动续表分页，严禁缩字硬塞", "所有财务数据须与 bom-budget.json 对账一致"], "notesSource": "COLLECTION_BRIEF §4 + bom-budget.json", "provenance": _prov(src02, ["§4", "bom-budget.json"])},
            max_rows=max_table_rows,
        ))
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "05 / ANTI-PATTERNS", "title": "珠宝六大规划反模式清零核验", "checkStatus": "PASS" if rich_34 else "DRAFT", "bullets": ["先锁金重上限与 BOM 再出设计图，禁倒置流程", "配石规格与通用链扣复用，控开模与备石周期", "已计入渠道扣点、退货改圈与国检证书周期"], "notesSource": "02-product-planning.md", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "closing_signoff", "kicker": "PLANNING GATE", "title": "阶段 02 财务模型与 SKU 矩阵签字", "bullets": (doc02.get("decisions")[:3] if (doc02 and doc02.get("decisions")) else ["确认 SKU 矩阵、净重上限与最低毛利门禁", "冻结 bom-budget.json 移交阶段 03 产品设计"]), "notesSource": "HANDOFF.md", "provenance": _prov(src02, ["## 待决策项"])},
        ])

    elif canonical_deck == "product-design":
        doc03 = stage_summaries.get("03")
        src03 = ["COLLECTION_BRIEF.md"] + ([doc03["path"]] if doc03 else [])
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["philosophy"], "imageRefs": [hero_angle], "bullets": [meta["category"], f"产品家族数：{len(families) or '[UNKNOWN]'}"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src03, ["§5"], tiers=[hero_angle["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "01 / DESIGN DNA", "title": "视觉哲学、固定基因与跨品类变化规则", "bullets": _or_unknown(s5, "stage03.philosophy"), "notesSource": "03-product-design.md", "provenance": _prov(src03, ["§5", "## 汇报结论"])},
        ]
        # Expand strictly by real product families along locked sequence: 主视觉 -> 全款矩阵 -> 主推款 -> 工艺细节 -> 佩戴 -> 套系
        for f_idx, fam in enumerate(families or ["[UNKNOWN]"], 1):
            raw_slides.extend([
                {"layoutType": "section_divider", "kicker": f"FAMILY {f_idx:02d} / 主视觉", "title": f"{fam} · 主视觉与美学方向", "subtitle": meta["philosophy"], "bullets": [f"家族：{fam}"], "notesSource": "03-product-design.md", "provenance": _prov(src03, ["§5"])},
                {"layoutType": "comparison_table", "kicker": f"FAMILY {f_idx:02d} / 全款矩阵", "title": f"{fam} 全款矩阵与配石材质配置", "table": {"headers": ["SKU 编号", "角色", "材质成色", "净重上限", "零售价", "毛利率"], "rows": sku_table_rows[:max_table_rows]}, "bullets": ["按真实 SKU 清单展开，禁空款凑页"], "notesSource": "COLLECTION_BRIEF §4–§5", "provenance": _prov(src03, ["§4", "§5"])},
                {"layoutType": "two_column_cards", "kicker": f"FAMILY {f_idx:02d} / 主推款与工艺细节", "title": f"{fam} 主推款 3A 母图与 3B 工艺细节", "columnTitles": ["主推款母形与 3A", "工艺细节与 3B 标注"], "bullets": [f"代表款号：{sku_code}（材质 {alloy_val}）", f"尺码与冠高：{size_std_val} / 冠高 {crown_h_val}", f"最小壁厚 {min_wall_val}，戒臂底宽 {shank_w_val}", "严禁简笔画替代 3A 正交高清母图"], "notesSource": "03-design/tech_drawings", "provenance": _prov(src03, ["§5"], tiers=["T03", "T04"])},
                {"layoutType": "three_column_pillars", "kicker": f"FAMILY {f_idx:02d} / 佩戴与套系", "title": f"{fam} 佩戴人体工学与套系搭配", "bullets": [f"佩戴红线：戒臂底厚 {shank_t_val}，内壁倒角 >=0.20mm", "宝石安全：软石/热敏石严禁露边高爪与蜡镶", f"套系延展：{fam} 跨品类扣件与石径统一复用"], "notesSource": "03-product-design.md", "provenance": _prov(src03, ["§5"], tiers=["T06"])},
            ])
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "DESIGN GATE", "title": "镶嵌门禁、外观维权与打样清单核验", "checkStatus": "PASS" if section_has_real_content(sections.get("5", "")) else "DRAFT", "bullets": ["莫氏硬度 <7.0 宝石与热敏石镶嵌方式逐款核对", "外观维权禁区复筛清零，无撞脸风险", "工艺证据挂接 craft-standards-matrix.json 具名 ID"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src03, ["§5"])},
            {"layoutType": "closing_signoff", "kicker": "SAMPLE GATE", "title": "阶段 03 设计母图与打样清单签字", "bullets": (doc03.get("decisions")[:3] if (doc03 and doc03.get("decisions")) else ["确认 3A 高清正交母图与 3B 0.05mm 三视图", "冻结首轮打样清单移交阶段 04 3D 预检起版"]), "notesSource": "HANDOFF.md", "provenance": _prov(src03, ["## 待决策项"])},
        ])

    elif canonical_deck == "3d-prototyping":
        doc04 = stage_summaries.get("04")
        src04 = ["COLLECTION_BRIEF.md"] + ([doc04["path"]] if doc04 else []) + (["FACTORY_TECH_PACK.json"] if tech_pack else []) + (["audit.json"] if audit_report else [])
        variant_cfg = (deck_bp.get("prototypeVariants") or {}).get(prototype_variant) or {}
        variant_label = variant_cfg.get("label", "V1 起版前评审")
        mat_range = " → ".join(variant_cfg.get("maturityRange") or ["M1", "M2", "M3", "M4"])
        audit_bullets = _real_audit_bullets()
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": f"{en_kicker} · {variant_label}", "title": f"{col_title} · {zh_deck_title}", "subtitle": f"{variant_label}（工程成熟度 {mat_range}）", "imageRefs": [hero_angle], "bullets": [f"核心代表款：{sku_code} | 材质：{alloy_val}", f"评审形态：{variant_label}"], "notesSource": "COLLECTION_BRIEF §6 + 01_hero_3q", "provenance": _prov(src04, ["§6"], tiers=[hero_angle["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "01 / MATURITY & SCOPE", "title": f"{variant_label}与工程成熟度定位", "bullets": [f"当前评审态：{variant_label}（覆盖 {mat_range}）", f"代表款号：{sku_code}，净重上限 {max_wt_val}"] + _or_unknown(s6[:2], "stage04.conclusions"), "notesSource": "04-prototyping-review.md", "provenance": _prov(src04, ["§6", "## 汇报结论"])},
            {"layoutType": "timeline_roadmap", "kicker": "02 / MATURITY M1-M7", "title": "七级工程成熟度推进与本轮验收门禁", "bullets": ["M1–M2：3A 设计母图与 3B 工程三视图冻结", "M3–M4：Blender 白模叠图与 L0 几何克重预检", "M5–M6：工厂 CAD 缩水放尺与蜡模/银版实测", "M7：大货工艺卡定型、国检复测与量产放行"], "notesSource": "ppt-deck-blueprints.json", "provenance": _prov(src04, ["§6"])},
            {"layoutType": "comparison_table", "kicker": "03 / ENGINEERING SPEC", "title": "起版核心工程参数与打样清单核对", "table": {"headers": ["款号", "材质成色", "净重上限", "最小壁厚", "尺码与冠高"], "rows": [[sku_code, alloy_val, max_wt_val, min_wall_val, f"{size_std_val} / {crown_h_val}"]]}, "bullets": [f"戒臂底宽/厚：{shank_w_val} / {shank_t_val}", "所有尺寸精确至 0.05mm 并追溯至起版单"], "notesSource": "FACTORY_TECH_PACK.json", "provenance": _prov(src04, ["FACTORY_TECH_PACK.json"])},
            {"layoutType": "six_angle_grid", "kicker": "04 / 6-ANGLE STUDIO", "title": "Blender Cycles 六视角棚拍总览", "imageRefs": angles, "bullets": ["主视 3/4 + 五工程微距视角等比呈现，严禁拉伸"], "notesSource": "04-3d-cad/studio_renders", "provenance": _prov(src04, ["studio_renders"], tiers=[a["assetTier"] for a in angles])},
            {"layoutType": "macro_gallery_pair", "kicker": "05 / MACRO AUDIT", "title": "仰视底托掏底与微距镶口结构核查", "imageRefs": [bottom_angle, macro_angle], "bullets": [f"承力最小壁厚实测值：{min_wall_val}（门禁 >=0.80mm）", "主石爪径 >=0.80mm，亭部与底托间隙 >=0.25mm"], "notesSource": "05_bottom_gallery + 06_macro_setting", "provenance": _prov(src04, ["studio_renders"], tiers=[bottom_angle["assetTier"], macro_angle["assetTier"]])},
            {"layoutType": "three_column_pillars", "kicker": "06 / GEOMETRY AUDIT", "title": "几何预检实测结果与缺陷追踪", "bullets": audit_bullets, "notesSource": "blender_jewelry_audit.py", "provenance": _prov(src04, ["audit.json"])},
            {"layoutType": "kpi_metrics", "kicker": "07 / WEIGHT & BOM", "title": "净体积克重与 BOM 毛利三方对账", "kpis": [{"value": net_wt_val, "label": "预估/实测净重", "note": f"预算上限 {max_wt_val}"}, {"value": retail_price_val, "label": "目标零售定价", "note": f"净体积 {vol_val}"}, {"value": min_margin_val, "label": "最低毛利红线", "note": "含抛光与铸造损耗"}], "bullets": [f"净体积 {vol_val}，净重 {net_wt_val}（上限 {max_wt_val}）", f"零售定价 {retail_price_val}，最低毛利门禁 {min_margin_val}"], "notesSource": "jewelry_weight_bom.py", "provenance": _prov(src04, ["bom-budget.json", "FACTORY_TECH_PACK.json"], ["estimatedNetWeightG", "retailPrice"])},
        ]
        if prototype_variant == "v2_sample_return":
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "08 / V2 SAMPLE RETURN", "title": "样品回版实测偏差与试版闭环核验", "columnTitles": ["实物与理论偏差", "极限工艺试版签字"], "bullets": ["核验蜡模/银版实测克重与 3D 预估偏差（超 ±10% 跑 delta-check）", "核对实物佩戴舒适度、倒角手感与链扣装配顺畅度", "检查 benchTests[] 全部极限工艺项达成 BENCH_APPROVED", "整改项闭环后方可批准开胶模量产"], "notesSource": "04-prototyping-review.md", "provenance": _prov(src04, ["§6"], tiers=["T08"])}
            )
        elif rich_56:
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "08 / ERGONOMICS", "title": "佩戴人体工学红线与工艺证据溯源", "columnTitles": ["佩戴人体工学实测", "循证工艺引用"], "bullets": [f"戒臂底宽/厚 {shank_w_val} / {shank_t_val}，倒角 >=0.20mm", f"日常冠高 {crown_h_val}（红线 <=7.50mm）", "全部工程参数挂接 craft-standards-matrix.json 具名 ID", "极限工艺按试版三态审批追踪"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src04, ["§5", "§6"])}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "09 / FACTORY BOUNDARY", "title": "概念预检与工厂精修 CAD 责任边界", "checkStatus": "PASS" if tech_pack else "DRAFT", "bullets": ["失蜡缩水率放尺（1.5%–3.5%）与水口精修归属工厂 CAD", "移交 1:1 毫米 STL、FACTORY_TECH_PACK.json 与 6 视角精渲", "首版蜡模/银版实测签字后方可进入下一成熟度阶段"], "notesSource": "factory-cad-boundary.md", "provenance": _prov(src04, ["§6"])},
            {"layoutType": "closing_signoff", "kicker": "PROTOTYPE GATE", "title": f"{variant_label}终审与发厂放行签字", "bullets": (doc04.get("decisions")[:3] if (doc04 and doc04.get("decisions")) else [f"确认 {variant_label} 全部 6 视角、克重与几何实测数据", "冻结 FACTORY_TECH_PACK.json 归集至 DELIVERABLES/02-给工厂起版包/"]), "notesSource": "HANDOFF.md", "provenance": _prov(src04, ["## 待决策项"])},
        ])

    elif canonical_deck == "vi-packaging-marketing":
        doc05 = stage_summaries.get("05")
        doc06 = stage_summaries.get("06")
        src056 = ["COLLECTION_BRIEF.md"] + ([doc05["path"]] if doc05 else []) + ([doc06["path"]] if doc06 else []) + (["packaging-spec.json"] if packaging_spec else [])
        raw_slides = [
            {"layoutType": "cover_centered", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["philosophy"], "bullets": [meta["category"], meta["launchChannel"]], "notesSource": "COLLECTION_BRIEF §7–§8", "provenance": _prov(src056, ["§7", "§8"])},
            {"layoutType": "executive_summary", "kicker": "01 / NAMING & STORY", "title": "视觉哲学、中英文命名与系列释义", "bullets": _or_unknown(s5[:2] + s7[:2], "stage05.naming"), "notesSource": "05-vi-packaging.md", "provenance": _prov(src056, ["§5", "§7"])},
            {"layoutType": "vi_palette_board", "kicker": "02 / VI SYSTEM", "title": "系列专属色板系统与中英文字阶规范", "bullets": _or_unknown(s7[:3], "stage05.viSystem"), "notesSource": "COLLECTION_BRIEF §7", "provenance": _prov(src056, ["§7"])},
            {"layoutType": "comparison_table", "kicker": "03 / PACKAGING", "title": "包装公差、防氧化内衬与单套成本清单", "table": {"headers": ["组件", "结构公差与材质", "印后工艺门禁", "成本与实测状态"], "rows": pkg_rows}, "bullets": ["单套全配包装成本须回填 BOM 且占比 <=6%"], "notesSource": "packaging-spec.json", "provenance": _prov(src056, ["§7", "packaging-spec.json"])},
            {"layoutType": "compliance_checklist", "kicker": "04 / GB COMPLIANCE", "title": "国标印记与挂牌合规核验", "checkStatus": "PASS" if rich_78 else "DRAFT", "bullets": ["贵金属纯度印记与厂家代号符合 GB 11887", "主石规范名称与检测证书符合 GB/T 16552", "挂牌五要素实填清零待确认/TBD"], "notesSource": "COLLECTION_BRIEF §7", "provenance": _prov(src056, ["§7"])},
            {"layoutType": "three_column_pillars", "kicker": "05 / RETAIL DISPLAY", "title": "终端平柜、立柜分层与橱窗陈列方案", "bullets": ["平柜摆位：主推/辅助/促销分区动线与道具尺寸", "立柜分层：高/中/低视线层级与灯箱视觉配比", "橱窗模拟图：过 <=25% 比例门禁与人工终签"], "notesSource": "05-vi-packaging/display", "provenance": _prov(src056, ["§7"], tiers=["T07"])},
            {"layoutType": "two_column_cards", "kicker": "06 / STORY & AD-LAW", "title": "主叙事故事文案与广告法合规审校", "columnTitles": ["已验证主叙事", "广告法与去 AI 腔"], "bullets": _or_unknown(s8[:2], "stage06.copy") + ["核心卖点 100% 溯源至 BRIEF 与起版单实测值", "须经 jewelry_gate_check.py --copy-context public_copy 复核"], "notesSource": "06-marketing-promotion.md", "provenance": _prov(src056, ["§8"])},
            {"layoutType": "timeline_roadmap", "kicker": "07 / NEW MEDIA", "title": "新媒体内容排期矩阵与素材分发", "bullets": ["预热期：3D 微距与工艺实证种草建立专业信任", "首发期：过审佩戴图、开箱仪式感与克重透明披露", "延续期：真实返图、达人测评与礼赠节点承接"], "notesSource": "06-marketing-promotion.md", "provenance": _prov(src056, ["§8"], tiers=["T06", "T10"])},
            {"layoutType": "two_column_cards", "kicker": "08 / PR & UNLOCK", "title": "公关活动方案、媒体资料包与待解锁项", "columnTitles": ["公关与媒体资料包", "待解锁宣称隔离"], "bullets": ["公关品鉴与媒体资料包（中英文故事、棚拍与参数实证）", "所有缺证宣称转入备注待解锁清单严禁上正文"], "notesSource": "COLLECTION_BRIEF §8", "provenance": _prov(src056, ["§8"])},
            {"layoutType": "closing_signoff", "kicker": "LAUNCH GATE", "title": "包材打样、终端陈列与宣发排期终审", "bullets": (doc06.get("decisions")[:3] if (doc06 and doc06.get("decisions")) else ["确认包装成本清单、国标挂牌与终端陈列道具打样", "终稿归集至 DELIVERABLES/03-给品牌与宣发包/ 与 04-视觉与视频资产包/"]), "notesSource": "HANDOFF.md", "provenance": _prov(src056, ["## 待决策项"])},
        ]

    else:  # master-proposal: strict locked 9-chapter order + single-ownership dedup + 10 exclusions
        src_all = ["COLLECTION_BRIEF.md"] + [v["path"] for v in stage_summaries.values()]
        audit_bullets = _real_audit_bullets()
        raw_slides = [
            # 开篇封面 + 开篇摘要
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "imageRefs": [hero_angle], "bullets": [meta["category"], meta["launchChannel"]], "chapterCode": "OPENING", "notesSource": "COLLECTION_BRIEF §1–§8", "provenance": _prov(src_all, ["§1–§8"], tiers=[hero_angle["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "OPENING / 开篇摘要", "title": "开篇摘要与九章研发决策总览", "bullets": [f"系列定位：{meta['positioning']}", f"代表款与定价：{sku_code} / {retail_price_val}（毛利门禁 {min_margin_val}）", f"首发渠道与金价：{meta['launchChannel']} | {meta['goldBenchmark']}"], "chapterCode": "OPENING", "notesSource": "COLLECTION_BRIEF §1–§8", "provenance": _prov(src_all, ["§1–§8"])},
            # 01研发目标
            {"layoutType": "two_column_cards", "kicker": "CHAPTER 01 / 01研发目标", "title": "01研发目标：任务书、利润与周期边界", "columnTitles": ["研发任务目标", "资源与周期约束"], "bullets": _or_unknown(s1[:2], "ch01.rd_charter") + [f"基准金价：{meta['goldBenchmark']}", f"首发节点：{meta['launchChannel']}"], "chapterCode": "01", "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src_all, ["§1"])},
            # 02市场分析（唯一归属：竞品 + 外观维权禁区）
            {"layoutType": "comparison_table", "kicker": "CHAPTER 02 / 02市场分析", "title": "02市场分析：竞品拆解与外观禁区清零", "table": {"headers": ["竞品角色", "成色与克重", "主石配置", "零售价带", "核心差异空位"], "rows": comp_rows[:max_table_rows]}, "bullets": _or_unknown(s2[:2], "ch02.market"), "chapterCode": "02", "notesSource": "COLLECTION_BRIEF §2", "provenance": _prov(src_all, ["§2"])},
            # 03研发方向（唯一归属：定位哲学 + 固定/变化基因）
            {"layoutType": "three_column_pillars", "kicker": "CHAPTER 03 / 03研发方向", "title": "03研发方向：视觉哲学与母形基因规则", "bullets": [f"系列定位：{meta['positioning']}", f"视觉哲学：{meta['philosophy']}", f"家族延展：共 {len(families) or '[UNKNOWN]'} 个真实产品家族"], "chapterCode": "03", "notesSource": "COLLECTION_BRIEF §3, §5", "provenance": _prov(src_all, ["§3", "§5"])},
            # 04产品设计（唯一归属：设计母图/3B/镶嵌与人体工学）
            {"layoutType": "two_column_cards", "kicker": "CHAPTER 04 / 04产品设计", "title": "04产品设计：母图、三视图与人体工学", "columnTitles": ["设计母图与 3B 工程", "镶嵌与佩戴红线"], "bullets": _or_unknown(s5[:2], "ch04.design") + [f"最小壁厚 {min_wall_val}，戒臂底宽/厚 {shank_w_val}/{shank_t_val}", f"日常冠高 {crown_h_val}，软石/热敏石严守镶嵌红线"], "chapterCode": "04", "notesSource": "COLLECTION_BRIEF §5 + 03-product-design.md", "provenance": _prov(src_all, ["§5"], tiers=["T03", "T04"])},
            # 05商品规划（唯一归属：SKU 金字塔 + BOM 财务模型，不在其他章重复铺表）
            {"layoutType": "kpi_metrics", "kicker": "CHAPTER 05 / 05商品规划", "title": "05商品规划：SKU 矩阵与 BOM 毛利防线", "kpis": [{"value": net_wt_val, "label": "代表款净重", "note": f"预算上限 {max_wt_val}"}, {"value": retail_price_val, "label": "目标零售定价", "note": f"SKU 数 {len(sku_table_rows)}"}, {"value": min_margin_val, "label": "最低毛利红线", "note": "已含包材与渠道扣点"}], "bullets": _or_unknown(s3[:2], "ch05.planning"), "chapterCode": "05", "notesSource": "COLLECTION_BRIEF §3–§4 + bom-budget.json", "provenance": _prov(src_all, ["§3", "§4", "bom-budget.json"])},
            # 06工艺验证（唯一归属：6 视角 + 微距审计 + M1-M7 + 工厂 CAD 边界）
            {"layoutType": "section_divider", "kicker": "CHAPTER 06 / 06工艺验证", "title": "06工艺验证：3D 预检与工厂起版边界", "subtitle": "六视角棚拍、微距底托审计与七级工程成熟度核验", "bullets": [f"代表款：{sku_code}（{alloy_val}）"], "chapterCode": "06", "notesSource": "COLLECTION_BRIEF §6", "provenance": _prov(src_all, ["§6"])},
            {"layoutType": "six_angle_grid", "kicker": "CHAPTER 06 / 6-ANGLE 3D", "title": "06工艺验证：核心款六视角棚拍总览", "imageRefs": angles, "bullets": [f"核心款 {sku_code} 六视角等比呈现，严禁拉伸变形"], "chapterCode": "06", "notesSource": "04-3d-cad/studio_renders", "provenance": _prov(src_all, ["studio_renders"], tiers=[a["assetTier"] for a in angles])},
            {"layoutType": "macro_gallery_pair", "kicker": "CHAPTER 06 / MACRO AUDIT", "title": "06工艺验证：底托微距、审计与工厂边界", "imageRefs": [bottom_angle, macro_angle], "bullets": audit_bullets[:2], "chapterCode": "06", "notesSource": "05_bottom_gallery + 06_macro_setting + audit.json", "provenance": _prov(src_all, ["studio_renders", "audit.json"], tiers=[bottom_angle["assetTier"], macro_angle["assetTier"]])},
            # 07VI包装终端（唯一归属：VI 色板字体 + 包装公差 + 国标印记 + 终端陈列）
            {"layoutType": "vi_palette_board", "kicker": "CHAPTER 07 / 07VI包装终端", "title": "07VI包装终端：色板字阶与品牌识别", "bullets": _or_unknown(s7[:3], "ch07.vi"), "chapterCode": "07", "notesSource": "COLLECTION_BRIEF §7 + 05-vi-packaging.md", "provenance": _prov(src_all, ["§7"])},
            {"layoutType": "comparison_table", "kicker": "CHAPTER 07 / PACKAGING & GB", "title": "07VI包装终端：包装公差、国标与陈列", "table": {"headers": ["组件", "结构公差与材质", "印后与国标门禁", "实测状态"], "rows": pkg_rows}, "bullets": ["涵盖平柜摆位/立柜分层/橱窗模拟与 GB 11887/16552 挂牌"], "chapterCode": "07", "notesSource": "packaging-spec.json + 05-vi-packaging/display", "provenance": _prov(src_all, ["§7", "packaging-spec.json"], tiers=["T07"])},
            # 08上市推广（唯一归属：主叙事 + 广告法 0 禁词 + 新媒体排期 + PR 资料包）
            {"layoutType": "timeline_roadmap", "kicker": "CHAPTER 08 / 08上市推广", "title": "08上市推广：主叙事、社媒排期与公关", "bullets": _or_unknown(s8[:2], "ch08.marketing") + ["预热/首发/延续三段新媒体矩阵与公关资料包", "全量对外文案须过广告法 0 禁词与去 AI 腔审校"], "chapterCode": "08", "notesSource": "COLLECTION_BRIEF §8 + 06-marketing-promotion.md", "provenance": _prov(src_all, ["§8"], tiers=["T06", "T10"])},
            # 09实施计划与决策（唯一归属：风险台账 + 待解锁项唯一汇总 + 四大交付包）
            {"layoutType": "compliance_checklist", "kicker": "CHAPTER 09 / 09实施计划与决策", "title": "09实施计划与决策：风险台账与闭环项", "checkStatus": "PASS" if (rich_12 and rich_34 and rich_56 and rich_78) else "DRAFT", "bullets": ["已严格剔除 10 类过程噪音（日志/废稿/白模过程/失真图等）", "全部待解锁宣称与试版项仅在此章台账与备注统一追踪", "四大交付包齐备且经 jewelry_media_audit.py --formal-deliverables 核验"], "chapterCode": "09", "notesSource": "COLLECTION_BRIEF §1–§8 + HANDOFF.md", "provenance": _prov(src_all, ["§1–§8"])},
            # 封底
            {"layoutType": "closing_signoff", "kicker": "CLOSING / 封底", "title": "封底：全案终审拍板与上市放行签字", "bullets": ["确认九章总方案、单款财务毛利与首版打样/包材/宣发排期", "批准四大终稿交付包归集发布"], "chapterCode": "CLOSING", "notesSource": "HANDOFF.md", "provenance": _prov(src_all, ["HANDOFF.md"])},
        ]

    # Collect any remaining logs/unlocks from all BRIEF sections
    for sec_val in sections.values():
        _, logs, unlocks = strip_process_log_lines(sec_val)
        all_logs.extend(logs)
        for u in unlocks:
            if u not in all_unlocks:
                all_unlocks.append(u)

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
            cb, withheld = compress_bullet_point(str(b), MAX_BULLET_CJK)
            if withheld:
                if withheld not in slide_unlocks:
                    slide_unlocks.append(withheld)
                if withheld not in all_unlocks:
                    all_unlocks.append(withheld)
                continue
            if cb:
                cleaned_bullets.append(cb)
            if len(cleaned_bullets) >= max_bullets:
                break

        # Never strip [NEED_UNLOCK] in table cells either
        if isinstance(sl.get("table"), dict):
            safe_rows = []
            for row in sl["table"].get("rows") or []:
                safe_row = []
                for cell in row:
                    cs = str(cell)
                    if NEED_UNLOCK_RE.search(cs):
                        if cs not in slide_unlocks:
                            slide_unlocks.append(cs)
                        if cs not in all_unlocks:
                            all_unlocks.append(cs)
                        safe_row.append("[待解锁见备注]")
                    else:
                        safe_row.append(cs)
                safe_rows.append(safe_row)
            sl = {**sl, "table": {**sl["table"], "rows": safe_rows}}

        if not cleaned_bullets and slide_unlocks and mode == "draft":
            cleaned_bullets = ["相关待证宣称已完整转入备注待解锁清单"]

        note_parts = [f"依据：{sl.get('notesSource', 'COLLECTION_BRIEF.md')}"]
        prov = sl.get("provenance") or {}
        if prov.get("sourceFiles"):
            note_parts.append("溯源：" + ", ".join(Path(f).name for f in prov["sourceFiles"][:3]))
        if all_logs and idx in (2, len(raw_slides)):
            note_parts.append(f"过程日志已过滤 {len(all_logs)} 条（不上正文页）")
        merged_unlocks = list(dict.fromkeys(slide_unlocks + (all_unlocks if idx == len(raw_slides) else [])))
        if merged_unlocks:
            note_parts.append("待解锁项（完整声明）：" + "；".join(merged_unlocks[:8]))
        notes_summary = " | ".join(note_parts)

        selected_assets = [str(ref.get("path", "")) for ref in (sl.get("imageRefs") or []) if ref.get("path")]
        all_text = " ".join([final_title, sl.get("subtitle", ""), *cleaned_bullets])
        slides.append({
            "slideNo": idx,
            **sl,
            "title": final_title,
            "bullets": cleaned_bullets,
            "layoutType": lt,
            "titleCjkCount": count_cjk(final_title),
            "bulletMaxCjkCount": max((count_cjk(b) for b in cleaned_bullets), default=0),
            "selectedAssets": selected_assets,
            "unresolvedClaims": slide_unlocks,
            "notesSummary": notes_summary,
            "cjkCharCount": count_cjk(all_text),
        })

    return slides, missing_facts, all_unlocks


def render_deck_outline_md(plan: dict) -> str:
    st = plan["style"]
    pal = st["palette"]
    lines = [
        f"# {plan['reportTitle']} · 里程碑萃取大纲（`deck-outline.md`）",
        "",
        f"- **系列名称**：{plan['collectionMeta']['collectionTitle']} | **模式 / 出片状态**：`{plan['mode']}` / `{plan['buildStateLabel']}`",
        f"- **触发里程碑**：{plan.get('milestoneTrigger', '')} → `{plan.get('milestoneTargetFile', '')}`",
        f"- **风格路由**：`{st['routingLevel']}`（基础预设：`{st['basePresetId']}` | 主底 `{pal['bg']}` / 主字 `{pal['textPrimary']}` / 强调 `{pal['accent']}`）",
        "- **MD 萃取三不搬**：过程审计日志不上正文页；内页结论标题 `<=18` 汉字；短要点 `3–4` 条且每条 `<=25` 汉字；`[NEED_UNLOCK]` 完整原句沉淀至 Notes 严禁剥标签上屏。",
        "",
        "## 逐页萃取大纲表",
        "",
        "| 页码 | 版式类型 | 结论型标题（汉字数） | 短要点（每条 <=25 字） | 精选素材与等级 | Speaker Notes 与溯源摘要 |",
        "|---:|---|---|---|---|---|",
    ]
    for sl in plan.get("slides", []):
        bullets_txt = "；".join(sl.get("bullets") or []) or "—"
        asset_items = []
        for ref in sl.get("imageRefs") or []:
            if ref.get("path"):
                asset_items.append(f"`{ref['path']}` ({ref.get('assetTier', 'T05')})")
        assets_txt = "，".join(asset_items) or "—"
        notes_txt = str(sl.get("notesSummary") or sl.get("notesSource") or "").replace("|", "/")
        title_cell = f"{sl['title']}（{sl.get('titleCjkCount', count_cjk(sl['title']))}字）".replace("|", "/")
        lines.append(
            f"| P{sl['slideNo']:02d} | `{sl['layoutType']}` | {title_cell} | {bullets_txt.replace('|', '/')} | {assets_txt} | {notes_txt} |"
        )
    if plan.get("unresolvedClaims"):
        lines.extend(["", "## 待解锁宣称汇总（未上正文，仅备注追踪）"])
        for u in plan["unresolvedClaims"]:
            lines.append(f"- {u}")
    return "\n".join(lines) + "\n"


def render_style_preview_html(plan: dict) -> str:
    """Zero-dependency fixed 16:9 (1920x1080) single-page visual lock HTML (zero meta-text leakage)."""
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
            "SHIP jewelry-rd L0 珠宝汇报 PPT 两级自动风格路由、6 份正式蓝图大纲规划（兼容旧 4 份别名）与 1 页 16:9 视觉锁版生成器"
            "（100% Python 3 标准库，零外部依赖，零硬编码假数据；支持 --mode draft/final 与 V1/V2 起版评审双态）。"
        ),
    )
    parser.add_argument("--brief", type=Path, required=True, help="COLLECTION_BRIEF.md 路径")
    parser.add_argument(
        "--deck-type",
        choices=[
            "market-research",
            "product-planning",
            "product-design",
            "3d-prototyping",
            "vi-packaging-marketing",
            "master-proposal",
            "design-3d-proposal",
            "packaging-marketing",
            "collection-vi",
        ],
        required=True,
        help="目标珠宝汇报 PPT 类型（6 份正式代号；兼容旧别名 design-3d-proposal / packaging-marketing / collection-vi）",
    )
    parser.add_argument("--mode", choices=["draft", "final"], default="draft", help="出片严格档位（默认 draft 标 [UNKNOWN]；final 强制前置冻结、零缺失核心数据与财务对账）")
    parser.add_argument("--prototype-variant", choices=["v1_pre_mold", "v2_sample_return"], default="v1_pre_mold", help="04 产品工程与起版评审形态（V1 起版前评审 / V2 样品回版评审）")
    parser.add_argument("--build-state", choices=["INTERNAL_REVIEW", "FORMAL_PROPOSAL", "FINAL_APPROVED"], default=None, help="可选出片状态标签（内部评审版 / 正式提案版 / 最终批准版）")
    parser.add_argument("--tech-pack", type=Path, default=None, help="可选：FACTORY_TECH_PACK.json 路径")
    parser.add_argument("--bom-budget", type=Path, default=None, help="可选：bom-budget.json 路径（默认自动探测 02-product-planning/bom-budget.json）")
    parser.add_argument("--audit-report", type=Path, default=None, help="可选：Blender 几何审计 audit.json 路径")
    parser.add_argument("--packaging-spec", type=Path, default=None, help="可选：packaging-spec.json 路径（默认自动探测 05-vi-packaging/packaging/packaging-spec.json）")
    parser.add_argument("--renders-dir", type=Path, default=None, help="可选：6 视角 Blender 渲染图目录")
    parser.add_argument("--style-override", default=None, help="可选：人工覆盖一级风格预设 ID")
    parser.add_argument("--out-dir", type=Path, default=None, help="输出目录（写入 deck-plan.json、deck-outline.md 与 style-preview.html）")
    parser.add_argument("--json", action="store_true", help="将结构化规划结果输出至 stdout")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    brief_path = args.brief.expanduser().resolve()
    if not brief_path.is_file():
        print(f"[ERROR] 未找到 COLLECTION_BRIEF.md：{brief_path}", file=sys.stderr)
        return 2

    presets_cfg = load_presets()
    blueprints = load_blueprints()
    brief_text = brief_path.read_text(encoding="utf-8")
    project_root = brief_path.parent

    def _load_optional_json(explicit: Path | None, auto_rel: str | None) -> tuple[dict | None, Path | None]:
        p = explicit.expanduser().resolve() if explicit else ((project_root / auto_rel) if auto_rel else None)
        if explicit and (p is None or not p.is_file()):
            raise FileNotFoundError(f"未找到指定 JSON 文件：{p}")
        if p and p.is_file():
            return json.loads(p.read_text(encoding="utf-8")), p
        return None, None

    try:
        tech_pack, tp_path = _load_optional_json(args.tech_pack, None)
        bom_budget, bom_path = _load_optional_json(args.bom_budget, "02-product-planning/bom-budget.json")
        audit_report, audit_path = _load_optional_json(args.audit_report, None)
        packaging_spec, pkg_path = _load_optional_json(args.packaging_spec, "05-vi-packaging/packaging/packaging-spec.json")
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    renders_dir = args.renders_dir.expanduser().resolve() if args.renders_dir else None
    try:
        style_info = route_style(brief_text, args.deck_type, style_override=args.style_override, blueprints=blueprints)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    canonical_deck = normalize_deck_type(args.deck_type, blueprints)
    deck_bp = get_deck_blueprint(canonical_deck, blueprints)
    sections = split_brief_sections(brief_text)
    meta = extract_collection_meta(brief_text)
    brief_skus = parse_brief_sku_table(sections.get("4", ""))

    # Load any present formal stage MD docs
    stage_summaries: dict[str, dict] = {}
    stage_doc_paths: list[Path] = []
    for st_key in ("01", "02", "03", "04", "05", "06"):
        rel = (blueprints.get("formalStageDocs") or {}).get(st_key)
        if rel:
            cand = project_root / rel
            if cand.is_file():
                parsed = parse_stage_summary_doc(cand, blueprints)
                if parsed:
                    stage_summaries[st_key] = parsed
                    stage_doc_paths.append(cand)

    reconciliation = reconcile_financials(sections, brief_skus, bom_budget, tech_pack)
    slides, missing_facts, all_unlocks = build_slides_for_deck(
        canonical_deck=canonical_deck,
        deck_bp=deck_bp,
        meta=meta,
        sections=sections,
        stage_summaries=stage_summaries,
        brief_skus=brief_skus,
        bom_budget=bom_budget,
        tech_pack=tech_pack,
        audit_report=audit_report,
        packaging_spec=packaging_spec,
        renders_dir=renders_dir,
        project_root=project_root,
        presets_cfg=presets_cfg,
        prototype_variant=args.prototype_variant,
        mode=args.mode,
    )

    errors: list[str] = []
    warnings: list[str] = list(style_info.get("warnings") or [])
    verified_checks = ["style_routing", "blueprint_schema", "need_unlock_isolation", "anti_consecutive_layout"]
    skipped_checks: list[str] = []

    if not reconciliation["passed"]:
        if args.mode == "final":
            errors.extend(reconciliation["mismatches"])
        else:
            warnings.extend(reconciliation["mismatches"])
    else:
        verified_checks.append("financial_reconciliation")

    # Prerequisite freeze & final mode strict gates
    req_status = str(deck_bp.get("requiredBriefStatus", "LOCKED-S1"))
    got_status = meta.get("briefStatus", "UNDECLARED")
    prereq_ok = STAGE_RANK.get(got_status, 0) >= STAGE_RANK.get(req_status, 1)
    if not prereq_ok:
        msg = f"[PREREQ_STAGE_NOT_FROZEN] {canonical_deck} 要求 BRIEF 状态 >= {req_status}，当前为 {got_status}"
        if args.mode == "final":
            errors.append(msg)
        else:
            warnings.append(msg)
    else:
        verified_checks.append("prerequisite_stage_frozen")

    if args.mode == "final":
        if missing_facts:
            errors.append(f"[FINAL_CORE_DATA_MISSING] final 模式禁止核心数据缺失（[UNKNOWN]）：{', '.join(missing_facts)}")
        # Check required images for 3d-prototyping / master-proposal / product-design
        missing_imgs = []
        for sl in slides:
            if sl["layoutType"] in ("six_angle_grid", "macro_gallery_pair"):
                for ref in sl.get("imageRefs") or []:
                    if not ref.get("exists"):
                        missing_imgs.append(f"S{sl['slideNo']}:{ref.get('role', ref.get('path'))}")
        if missing_imgs:
            errors.append(f"[FINAL_REQUIRED_ASSET_MISSING] final 模式缺失必选渲染图：{', '.join(missing_imgs[:8])}")
        if canonical_deck == "vi-packaging-marketing" and style_info["routingLevel"] != "L2_VI_OVERRIDE":
            errors.append("[FINAL_VI_OVERRIDE_REQUIRED] 05 品牌体验与上市推广方案在 final 模式下须冻结 §7 VI 色板与双语字体")
    else:
        skipped_checks.append("final_strict_completeness_gate")

    # Resolve buildState & label
    build_state = args.build_state or (
        "INTERNAL_REVIEW"
        if args.mode == "draft"
        else ("FINAL_APPROVED" if (canonical_deck == "master-proposal" and got_status == "LOCKED-S6") else "FORMAL_PROPOSAL")
    )
    state_labels = {s["code"]: s["label"] for s in (blueprints.get("deckBuildStates") or [])}
    build_state_label = state_labels.get(build_state, "内部评审版")

    # Compute deterministic input hashes for upstream-drift detection in jewelry_pptx_build.py
    input_files: list[Path] = [brief_path, PRESETS_PATH, BLUEPRINTS_PATH, *stage_doc_paths]
    for opt_p in (tp_path, bom_path, audit_path, pkg_path):
        if opt_p is not None and opt_p.is_file():
            input_files.append(opt_p)
    input_hashes: dict[str, str] = {}
    for fp in sorted(set(input_files), key=lambda x: str(x)):
        input_hashes[str(fp)] = sha256_file(fp)
    plan_inputs_sha = sha256_bytes(json.dumps(input_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8"))

    passed = len(errors) == 0
    degraded = args.mode == "draft"
    delivery_ready = bool(passed and (args.mode == "final") and not missing_facts and reconciliation["passed"] and prereq_ok)

    plan = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-deck-plan",
        "passed": passed,
        "degraded": degraded,
        "deliveryReady": delivery_ready,
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
        "mode": args.mode,
        "buildState": build_state,
        "buildStateLabel": build_state_label,
        "prototypeVariant": args.prototype_variant if canonical_deck == "3d-prototyping" else None,
        "deckType": canonical_deck,
        "requestedDeckType": args.deck_type,
        "reportTitle": deck_bp["zhTitle"],
        "milestoneTrigger": deck_bp["milestoneTrigger"],
        "milestoneTargetFile": deck_bp["filename"],
        "extractionPolicy": {
            "maxActionTitleCjk": MAX_ACTION_TITLE_CJK,
            "maxBulletCjk": MAX_BULLET_CJK,
            "maxBulletsPerSlide": int((presets_cfg.get("densityLimits") or {}).get("maxBulletsPerSlide", 4)),
            "noProcessLogsOnSlide": True,
            "noNeedUnlockStripOnSlide": True,
        },
        "sourceBrief": str(brief_path),
        "inputHashes": input_hashes,
        "planInputsSha256": plan_inputs_sha,
        "collectionMeta": meta,
        "financialReconciliation": reconciliation,
        "missingFacts": missing_facts,
        "unresolvedClaims": all_unlocks,
        "canvas": presets_cfg["canvas"],
        "layoutGeometry": presets_cfg.get("layoutGeometry") or {},
        "densityLimits": presets_cfg.get("densityLimits") or {},
        "style": style_info,
        "slideCount": len(slides),
        "slides": slides,
        "errors": errors,
        "warnings": warnings,
    }

    preview_html = render_style_preview_html(plan)
    preview_sha = sha256_bytes(preview_html.encode("utf-8"))
    plan["previewLockGate"] = {
        "required": True,
        "lockFileName": "style-preview.lock.json",
        "previewHtmlSha256": preview_sha,
        "planInputsSha256": plan_inputs_sha,
        "instruction": "须审核 deck-outline.md 与 1 页 style-preview.html 并签署 style-preview.lock.json 后再调用 jewelry_pptx_build.py 合成 .pptx",
    }

    written_files: list[str] = []
    if args.out_dir and passed:
        out_dir = args.out_dir.expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        plan_file = out_dir / "deck-plan.json"
        outline_file = out_dir / "deck-outline.md"
        preview_file = out_dir / "style-preview.html"
        plan["artifacts"] = {
            "planJson": str(plan_file),
            "outlineMd": str(outline_file),
            "previewHtml": str(preview_file),
            "previewLockJson": str(out_dir / "style-preview.lock.json"),
        }
        plan_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        outline_file.write_text(render_deck_outline_md(plan), encoding="utf-8")
        preview_file.write_text(preview_html, encoding="utf-8")
        written_files = [str(plan_file), str(outline_file), str(preview_file)]

    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if passed else "[BLOCKED]"
        print(
            f"{tag} 珠宝 PPT 路由与大纲规划完成：deckType={canonical_deck} (req={args.deck_type}) | "
            f"mode={args.mode} ({build_state_label}) | level={style_info['routingLevel']} | slides={len(slides)} | deliveryReady={delivery_ready}"
        )
        for w in warnings:
            print(f"  [WARN] {w}")
        for e in errors:
            print(f"  [FAIL] {e}", file=sys.stderr)
        for wf in written_files:
            print(f"  [OUT] {wf}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
