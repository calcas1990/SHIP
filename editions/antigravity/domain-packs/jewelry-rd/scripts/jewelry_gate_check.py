#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic stage gate, gemstone/ergonomic/compliance,
craft evidence grounding & handoff checker.
Pure Python 3 standard library; zero external dependencies.
"""
import argparse
from datetime import date
import json
import re
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
MATERIALS_PATH = PACK_DIR / "references/jewelry-materials.json"
GATES_PATH = PACK_DIR / "references/engineering-gates.json"
CRAFT_MATRIX_PATH = PACK_DIR / "references/craft-standards-matrix.json"

BENCH_TEST_TAG = "[UNVERIFIED_NEEDS_BENCH_TEST]"
PREFIXED_REF_RE = re.compile(r"^(?:WEB|BENCH):[^\s,;\]）)]+$")
REF_TAG_RE = re.compile(r"\[REF:([^\]]+)\]")
EVIDENCE_LIST_RE = re.compile(r"evidence_refs\s*[:：]\s*\[([^\]]+)\]", re.IGNORECASE)
EXTREME_PAVE_RE = re.compile(
    r"(?:(?:0\.[4-7]\d?\s*mm)[^\n]{0,24}(?:微镶|厘石|melee|micro[-\s]?pav[eé])|"
    r"(?:微镶|厘石|melee|micro[-\s]?pav[eé])[^\n]{0,24}(?:0\.[4-7]\d?\s*mm))",
    re.IGNORECASE,
)
EXTREME_WALL_RE = re.compile(
    r"(?:(?:0\.[12]\d?\s*mm)[^\n]{0,24}(?:壁厚|电铸|空心|3D硬金|5D硬金)|"
    r"(?:壁厚|电铸|空心|3D硬金|5D硬金)[^\n]{0,24}(?:0\.[12]\d?\s*mm))",
    re.IGNORECASE,
)
CRAFT_CLAIM_RE = re.compile(
    r"(?:QB/T\s*5793|T/CGA\s*01[79]|T/SZS\s*4033|\b\d{2,3}\s*HV\b)",
    re.IGNORECASE,
)
BRIEF_UNFILLED_RE = re.compile(
    r"(?:(?:¥|>=|<=|\s)___+|___+(?:%|件|/g)|\b_{3,}\b|"
    r"\[(?:系列代号|系列名称|如：|面向谁|小红书/|列明|具名引用)[^\]]*\]|"
    r"\bYYYY-MM-DD\b)"
)
SAFE_RUNTIME_TAG_RE = re.compile(
    r"\[(?:UNKNOWN|NEED_UNLOCK:[^\]]*|UNVERIFIED_NEEDS_BENCH_TEST|ESTIMATE_NEEDS_FACTORY_QUOTE(?::[^\]]*)?|REF:[^\]]+)\]"
)
PRICE_DATE_RE = re.compile(
    r"(?:基准金价[^\n]*?\((\d{4}-\d{2}-\d{2})\)|(?:priceDate|基准金价日期)\s*[:：]\s*`?(\d{4}-\d{2}-\d{2})`?)",
    re.IGNORECASE,
)
FROZEN_STATUS_RE = re.compile(r"状态[：:]\s*`?LOCKED-S([2-6])`?", re.IGNORECASE)
STAGE_MAX_BRIEF_SECTION: dict[str, int] = {
    "01": 2,
    "02": 4,
    "03": 5,
    "04": 6,
    "05": 7,
    "06": 8,
}
CONFLICT_SIGNOFF_RE = re.compile(
    r"(?:签字|拍板人?|裁决人|审批人?|Signed(?:\s+by)?)[：:]\s*([^\n|]+)",
    re.IGNORECASE,
)
CONFLICT_SIGNOFF_PLACEHOLDER_RE = re.compile(
    r"(?:^$|___+|\bTBD\b|\bTODO\b|待签|待填|YYYY-MM-DD)",
    re.IGNORECASE,
)

STAGE_BRIEF_ANCHORS: dict[str, list[str]] = {
    "01": ["## 1.", "## 2.", "基准金价", "外观侵权避雷"],
    "02": ["## 3.", "## 4.", "毛利率", "SKU"],
    "03": ["## 5.", "母形", "壁厚"],
    "04": ["## 6.", "FACTORY_TECH_PACK", "审计"],
    "05": ["## 7.", "Pantone", "印记"],
    "06": ["## 8.", "广告法", "已验证"],
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_craft_index() -> tuple[set[str], set[str], set[str]]:
    if not CRAFT_MATRIX_PATH.is_file():
        return set(), set(), set()
    matrix = load_json(CRAFT_MATRIX_PATH)
    valid_ids: set[str] = set()
    bench_ids: set[str] = set()
    override_ids: set[str] = set()
    for section in (
        "standardsCatalog",
        "goldCategories",
        "surfaceFinishes",
        "microPaveTiers",
        "cadCastingTolerances",
    ):
        for item in matrix.get(section) or []:
            cid = str(item.get("id", "")).strip()
            if not cid:
                continue
            valid_ids.add(cid)
            if item.get("requires_bench_test"):
                bench_ids.add(cid)
            if item.get("overridesDefaultGate"):
                override_ids.add(cid)
    return valid_ids, bench_ids, override_ids


def is_valid_evidence_ref(ref: str, valid_ids: set[str]) -> bool:
    if ref in valid_ids:
        return True
    return bool(PREFIXED_REF_RE.match(ref))


def extract_markdown_refs(text: str) -> list[str]:
    refs: list[str] = []
    for match in REF_TAG_RE.finditer(text):
        tok = match.group(1).strip().strip("`\"'")
        if tok:
            refs.append(tok)
    for match in EVIDENCE_LIST_RE.finditer(text):
        inner = match.group(1).strip()
        if not inner or "具名引用" in inner:
            continue
        for raw_tok in re.split(r"[,，;\s]+", inner):
            tok = raw_tok.strip().strip("`\"'")
            if tok:
                refs.append(tok)
    # Preserve order while deduplicating
    return list(dict.fromkeys(refs))


def parse_first_float(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"\d+(?:\.\d+)?", value)
        if m:
            return float(m.group(0))
    return None


def check_markdown_evidence(
    text: str,
    label: str,
    require_refs: bool,
    valid_ids: set[str],
    bench_ids: set[str],
) -> tuple[list[str], list[str], dict]:
    errs: list[str] = []
    warns: list[str] = []
    refs = extract_markdown_refs(text)
    unknown = [r for r in refs if not is_valid_evidence_ref(r, valid_ids)]
    valid_found = [r for r in refs if is_valid_evidence_ref(r, valid_ids)]

    for u in unknown:
        errs.append(f"[EVIDENCE_REF_UNKNOWN] {label} 引用未知或伪造工艺证据 ID：{u}")

    extreme_pave = bool(EXTREME_PAVE_RE.search(text))
    extreme_wall = bool(EXTREME_WALL_RE.search(text))
    bench_ref_hits = [r for r in valid_found if r in bench_ids]
    has_bench_sign = any(r.startswith("BENCH:") for r in valid_found)
    # Ignore the template guidance hint line when checking whether the author explicitly tagged bench test
    non_template_lines = [ln for ln in text.splitlines() if "具名引用 `craft-standards-matrix.json`" not in ln]
    has_bench_tag = BENCH_TEST_TAG in "\n".join(non_template_lines)

    bench_required = extreme_pave or extreme_wall or bool(bench_ref_hits)
    if extreme_pave or extreme_wall:
        if not valid_found:
            errs.append(
                f"[EVIDENCE_REF_MISSING_FOR_EXTREME] {label} 含极限微镶/极薄壁声明，"
                "必须具名引用 craft-standards-matrix.json 对应 ID 或 BENCH: 试版记录"
            )
    if bench_required and not (has_bench_tag or has_bench_sign):
        errs.append(
            f"[BENCH_TEST_TAG_MISSING] {label} 涉及极限或待试版工艺，但缺少 "
            f"{BENCH_TEST_TAG} 标注或已完成试版的 BENCH:<单号> 引用"
        )

    if require_refs and not valid_found:
        errs.append(
            f"[EVIDENCE_REF_MISSING] {label} 开启严格溯源模式，但未提供任何有效 evidence_refs"
        )
    elif not valid_found and CRAFT_CLAIM_RE.search(text):
        warns.append(
            f"[EVIDENCE_REF_RECOMMENDED] {label} 提及工艺标准号或维氏硬度数值，建议补充 evidence_refs 溯源"
        )

    summary = {
        "foundRefs": valid_found,
        "unknownRefs": unknown,
        "benchTestRequired": bench_required,
        "benchTestTagged": has_bench_tag,
        "benchTestSigned": has_bench_sign,
    }
    return errs, warns, summary


def find_brief_placeholders(text: str, stage: str | None) -> list[tuple[int, str]]:
    """Detect unfilled template placeholders up to the frozen section for `stage`."""
    max_sec = STAGE_MAX_BRIEF_SECTION.get(stage or "", 8)
    current_sec = 0
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m_sec = re.match(r"^##\s+(\d+)\.", line.strip())
        if m_sec:
            current_sec = int(m_sec.group(1))
        if current_sec > max_sec:
            continue
        cleaned = SAFE_RUNTIME_TAG_RE.sub(" ", line)
        m_hit = BRIEF_UNFILLED_RE.search(cleaned)
        if m_hit:
            hits.append((lineno, m_hit.group(0).strip()))
    return hits


def check_conflict_decisions(conflict_path: Path) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    if not conflict_path.is_file():
        return [f"[CONFLICT_DOC_MISSING] 未找到原稿冲突裁决表：{conflict_path}"], warns

    text = conflict_path.read_text(encoding="utf-8")
    decision_rows = 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("|"):
            # Skip markdown separator and header rows
            if re.match(r"^\|[\s:\-|]+\|$", line):
                continue
            if "冲突编号" in line and "拍板裁决" in line:
                continue
            checked = len(re.findall(r"\[[xX]\]", line))
            unchecked = len(re.findall(r"\[\s\]", line))
            if checked == 0 and unchecked == 0:
                continue
            decision_rows += 1
            first_cell = line.split("|")[1].strip().strip("`") if len(line.split("|")) > 2 else f"L{lineno}"
            if checked == 0 and unchecked > 0:
                errs.append(
                    f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行冲突项 {first_cell} 尚未勾选拍板裁决"
                )
            elif checked >= 2 and ("/" in line or "二选一" in line):
                errs.append(
                    f"[CONFLICT_AMBIGUOUS] {conflict_path.name} 第 {lineno} 行冲突项 {first_cell} 同时勾选多个互斥选项"
                )
        elif re.match(r"^[-*]\s*\[\s\]", line):
            decision_rows += 1
            errs.append(
                f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行存在未勾选裁决项：{line[:40]}"
            )

    signoff_ok = False
    for m_sig in CONFLICT_SIGNOFF_RE.finditer(text):
        val = m_sig.group(1).strip().strip("`*_")
        if val and not CONFLICT_SIGNOFF_PLACEHOLDER_RE.search(val):
            signoff_ok = True
            break
    has_placeholder_date = bool(re.search(r"\bYYYY-MM-DD\b", text))
    if not signoff_ok or has_placeholder_date:
        errs.append(
            f"[CONFLICT_SIGNOFF_MISSING] {conflict_path.name} 缺少有效决策者签字确认或残留占位日期 YYYY-MM-DD"
        )
    if decision_rows == 0:
        warns.append(f"[CONFLICT_DOC_EMPTY_WARN] {conflict_path.name} 未检出复选框裁决条目")
    return errs, warns


def parse_brief_price_date(text: str) -> date | None:
    m = PRICE_DATE_RE.search(text or "")
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def check_price_freshness(
    text: str,
    stage: str | None,
    is_builtin_template: bool,
    as_of_date_str: str | None = None,
    max_price_age_days: int = 7,
    strict_price_date: bool = False,
    allow_frozen_price: bool = False,
) -> tuple[list[str], list[str], dict]:
    errs: list[str] = []
    warns: list[str] = []
    ref_day = date.fromisoformat(as_of_date_str) if as_of_date_str else date.today()
    price_day = parse_brief_price_date(text)
    frozen_match = FROZEN_STATUS_RE.search(text or "")
    frozen_exempt = bool(allow_frozen_price or (frozen_match and stage in ("03", "04", "05", "06")))

    age_days = (ref_day - price_day).days if price_day is not None else None
    summary = {
        "asOfDate": ref_day.isoformat(),
        "priceDate": price_day.isoformat() if price_day else None,
        "ageDays": age_days,
        "maxPriceAgeDays": int(max_price_age_days),
        "frozenExempt": frozen_exempt,
        "status": "OK",
    }

    if frozen_exempt:
        summary["status"] = "FROZEN_EXEMPT"
        return errs, warns, summary
    if is_builtin_template and not strict_price_date:
        summary["status"] = "TEMPLATE_EXEMPT"
        return errs, warns, summary

    # Only enforce freshness on opening stages (01/02) or unlocked drafts (no LOCKED-S2..S6)
    needs_fresh_check = (stage in ("01", "02", None)) or (not frozen_match)
    if not needs_fresh_check:
        summary["status"] = "FROZEN_EXEMPT"
        return errs, warns, summary

    stale_reason = None
    if price_day is None:
        stale_reason = "COLLECTION_BRIEF.md 缺少合法基准金价日期（YYYY-MM-DD），启动阶段 01/02 前须联网拉取当日原料大盘价"
    elif age_days is not None and age_days > int(max_price_age_days):
        stale_reason = (
            f"基准金价日期 {price_day.isoformat()} 距评估日 {ref_day.isoformat()} 已过 {age_days} 天"
            f"（超过上限 {max_price_age_days} 天），请重新联网锁价或传 --allow-frozen-price"
        )

    if stale_reason:
        if strict_price_date:
            summary["status"] = "PRICE_STALE"
            errs.append(f"[PRICE_STALE] {stale_reason}")
        else:
            summary["status"] = "PRICE_STALE_WARN"
            warns.append(f"[PRICE_STALE_WARN] {stale_reason}")
    return errs, warns, summary


def check_brief(
    brief_path: Path,
    stage: str | None,
    require_refs: bool,
    valid_ids: set[str],
    bench_ids: set[str],
    allow_template: bool = False,
    strict_placeholders: bool = False,
    as_of_date: str | None = None,
    max_price_age_days: int = 7,
    strict_price_date: bool = False,
    allow_frozen_price: bool = False,
) -> tuple[list[str], list[str], dict, dict | None]:
    errs: list[str] = []
    warns: list[str] = []
    empty_sum = {
        "foundRefs": [],
        "unknownRefs": [],
        "benchTestRequired": False,
        "benchTestTagged": False,
        "benchTestSigned": False,
    }
    if not brief_path.is_file():
        return [f"[BRIEF_MISSING] 未找到单一真相源文档：{brief_path}"], warns, empty_sum, None
    text = brief_path.read_text(encoding="utf-8")
    if len(text.strip()) < 120:
        errs.append("[BRIEF_TOO_SHORT] COLLECTION_BRIEF.md 内容过短，疑似未填写有效信息")
    if stage and stage in STAGE_BRIEF_ANCHORS:
        for anchor in STAGE_BRIEF_ANCHORS[stage]:
            if anchor not in text:
                errs.append(f"[BRIEF_STAGE_{stage}_ANCHOR_MISSING] 阶段 {stage} 缺少必填字段锚点：{anchor}")
    if stage == "05":
        gates = load_json(GATES_PATH)
        for req_field in gates.get("packagingGates", {}).get("requiredComplianceFields", []):
            if req_field not in text:
                errs.append(f"[COMPLIANCE_LABEL_MISSING] 阶段 5 缺少国标挂牌/印记必填要素：{req_field}")

    builtin_tpl = (PACK_DIR / "templates/COLLECTION_BRIEF.md").resolve()
    is_builtin_template = brief_path.resolve() == builtin_tpl

    # 1A progressive unfilled-template guard (exempts builtin template unless --strict-placeholders)
    placeholder_hits = find_brief_placeholders(text, stage)
    if placeholder_hits:
        sample_str = ", ".join(f"L{ln}:{tok}" for ln, tok in placeholder_hits[:4])
        if strict_placeholders or (not allow_template and not is_builtin_template):
            errs.append(
                f"[BRIEF_UNFILLED_PLACEHOLDER] {brief_path.name} 在当前/前置冻结段存在 {len(placeholder_hits)} 处未填写模板占位符（{sample_str}）"
            )
        else:
            warns.append(
                f"[BRIEF_TEMPLATE_UNFILLED_WARN] {brief_path.name} 含 {len(placeholder_hits)} 处模板占位符（{sample_str}），已按模板模式放行"
            )

    p_errs, p_warns, p_sum = check_price_freshness(
        text,
        stage=stage,
        is_builtin_template=is_builtin_template,
        as_of_date_str=as_of_date,
        max_price_age_days=max_price_age_days,
        strict_price_date=strict_price_date,
        allow_frozen_price=allow_frozen_price,
    )
    errs.extend(p_errs)
    warns.extend(p_warns)

    ev_errs, ev_warns, ev_sum = check_markdown_evidence(
        text, brief_path.name, require_refs, valid_ids, bench_ids
    )
    errs.extend(ev_errs)
    warns.extend(ev_warns)
    return errs, warns, ev_sum, p_sum


def check_tech_pack_engineering(
    tp_path: Path,
    require_refs: bool,
    valid_ids: set[str],
    bench_ids: set[str],
    override_ids: set[str],
) -> tuple[list[str], list[str], dict]:
    errs: list[str] = []
    warns: list[str] = []
    empty_sum = {
        "foundRefs": [],
        "unknownRefs": [],
        "benchTestRequired": False,
        "benchTestTagged": False,
        "benchTestSigned": False,
    }
    if not tp_path.is_file():
        return [f"[TECH_PACK_MISSING] 未找到起版参数单：{tp_path}"], warns, empty_sum
    raw_text = tp_path.read_text(encoding="utf-8")
    tp = json.loads(raw_text)
    materials = load_json(MATERIALS_PATH)
    gates = load_json(GATES_PATH)
    limits = gates["engineeringLimits"]

    raw_refs = tp.get("evidenceRefs")
    refs: list[str] = []
    if isinstance(raw_refs, list):
        refs = [str(r).strip() for r in raw_refs if str(r).strip()]
    elif raw_refs is not None:
        errs.append("[EVIDENCE_REF_UNKNOWN] FACTORY_TECH_PACK.json 的 evidenceRefs 必须为字符串数组")

    unknown = [r for r in refs if not is_valid_evidence_ref(r, valid_ids)]
    valid_found = [r for r in refs if is_valid_evidence_ref(r, valid_ids)]
    for u in unknown:
        errs.append(f"[EVIDENCE_REF_UNKNOWN] 起版单引用未知或伪造工艺证据 ID：{u}")

    has_bench_tag = BENCH_TEST_TAG in raw_text or str(tp.get("benchTestStatus", "")).strip() == "UNVERIFIED_NEEDS_BENCH_TEST"
    has_bench_sign = any(r.startswith("BENCH:") for r in valid_found) or bool(str(tp.get("benchTestSignoff", "")).strip())
    has_electroform_override = "GOLD-ELECTROFORM-3D5D" in valid_found and "GOLD-ELECTROFORM-3D5D" in override_ids

    dims = tp.get("dimensionsMm") or {}
    min_wall = dims.get("minWallThickness")
    extreme_wall = False
    if min_wall is None:
        errs.append(f"[MIN_WALL_VIOLATION] 最小壁厚缺失，低于硬门禁 {limits['minWallThicknessMm']}mm")
    else:
        min_wall_f = float(min_wall)
        if min_wall_f < float(limits["minWallThicknessMm"]):
            if has_electroform_override and min_wall_f >= 0.15:
                extreme_wall = True
            else:
                errs.append(
                    f"[MIN_WALL_VIOLATION] 最小壁厚 {min_wall}mm 低于硬门禁 {limits['minWallThicknessMm']}mm"
                )

    sku_code = str(tp.get("skuCode", "")).upper()
    is_ring = "RG" in sku_code or "RING" in sku_code or "戒" in str(tp.get("skuName", ""))
    if is_ring:
        sw = dims.get("shankWidthBottom")
        st = dims.get("shankThicknessBottom")
        if sw is not None and float(sw) < float(limits["minRingShankWidthBottomMm"]):
            errs.append(f"[RING_SHANK_WIDTH] 戒臂底宽 {sw}mm < {limits['minRingShankWidthBottomMm']}mm")
        if st is not None and float(st) < float(limits["minRingShankThicknessBottomMm"]):
            errs.append(f"[RING_SHANK_THICKNESS] 戒臂底厚 {st}mm < {limits['minRingShankThicknessBottomMm']}mm")

    gem_db = materials.get("gemstones", {})
    extreme_pave = False
    for idx, gem in enumerate(tp.get("gemstoneTable") or [], 1):
        gkey = gem.get("speciesKey")
        setting_type = str(gem.get("settingType", ""))
        setting_stage = str(gem.get("settingStage", ""))
        mohs = gem.get("mohsHardness")
        heat_sensitive = bool(gem.get("heatSensitive", False))

        size_val = parse_first_float(gem.get("sizeMm"))
        if size_val is not None and size_val < 0.80:
            extreme_pave = True

        if gkey and gkey in gem_db:
            ref = gem_db[gkey]
            mohs = ref["mohs"] if mohs is None else mohs
            heat_sensitive = heat_sensitive or bool(ref["heatSensitive"])
            if not ref.get("waxSettingAllowed", True) and ("蜡镶" in setting_stage or "高温" in setting_stage):
                errs.append(f"[GEM_HEAT_VIOLATION] 宝石#{idx}({ref['label']}) 严禁蜡镶或高温焊烧：{setting_stage}")
            if is_ring and not ref.get("exposedProngRingAllowed", True) and ("爪" in setting_type and "包" not in setting_type):
                errs.append(
                    f"[GEM_MOHS_SETTING_VIOLATION] 戒指品类宝石#{idx}({ref['label']}, 莫氏 {mohs}) "
                    f"严禁露边高爪镶（{setting_type}），须改包镶或护边"
                )
        else:
            if heat_sensitive and ("蜡镶" in setting_stage or "高温" in setting_stage):
                errs.append(f"[GEM_HEAT_VIOLATION] 热敏宝石#{idx} 严禁蜡镶或高温焊烧")
            if is_ring and mohs is not None and float(mohs) < 7.0 and ("爪" in setting_type and "包" not in setting_type):
                errs.append(f"[GEM_MOHS_SETTING_VIOLATION] 戒指品类软宝石#{idx}(莫氏 {mohs}<7.0) 严禁露边高爪镶")

    bench_ref_hits = [r for r in valid_found if r in bench_ids]
    bench_required = extreme_pave or extreme_wall or bool(bench_ref_hits)

    if extreme_pave and ("PAVE-TIER-L1-EXTREME" not in valid_found and not has_bench_sign):
        errs.append(
            "[EVIDENCE_REF_MISSING_FOR_EXTREME] 起版单含 <0.80mm 极限微镶厘石，必须在 evidenceRefs "
            "中具名引用 PAVE-TIER-L1-EXTREME 或已完成试版的 BENCH:<单号>"
        )
    if bench_required and not (has_bench_tag or has_bench_sign):
        errs.append(
            f"[BENCH_TEST_TAG_MISSING] 起版单涉及极限或待试版工艺，缺少 {BENCH_TEST_TAG} 标注或 BENCH:<单号> 签字"
        )
    if require_refs and not valid_found:
        errs.append("[EVIDENCE_REF_MISSING] 开启 --require-evidence-refs 时，起版单必须提供有效 evidenceRefs")

    summary = {
        "foundRefs": valid_found,
        "unknownRefs": unknown,
        "benchTestRequired": bench_required,
        "benchTestTagged": has_bench_tag,
        "benchTestSigned": has_bench_sign,
    }
    return errs, warns, summary


def check_marketing_copy(copy_path: Path) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    if not copy_path.is_file():
        return [f"[COPY_FILE_MISSING] 未找到待检文案文件：{copy_path}"], warns

    gates = load_json(GATES_PATH)
    text = copy_path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), 1):
        for term in gates.get("advertisingForbiddenTerms", []):
            if term in line:
                errs.append(f"[AD_LAW_FORBIDDEN_TERM] 第 {lineno} 行命中中国广告法/珠宝合规违禁词：{term}")
        for rule in gates.get("advertisingForbiddenPatterns", []):
            if isinstance(rule, dict):
                pat_str = str(rule.get("pattern", ""))
                cat = str(rule.get("category", "pattern")).strip() or "pattern"
                label = str(rule.get("label", "广告法高危句式"))
            else:
                pat_str = str(rule)
                cat = "pattern"
                label = "广告法高危句式"
            if pat_str:
                m = re.search(pat_str, line)
                if m:
                    errs.append(
                        f"[AD_LAW_FORBIDDEN_TERM:{cat}] 第 {lineno} 行命中{label}：{m.group(0)}"
                    )
        for pat_str in gates.get("aiTellPatterns", []):
            if re.search(pat_str, line):
                warns.append(f"[AI_TELL_DETECTED] 第 {lineno} 行疑似命中 AI 模板句式（模式：{pat_str}）")
    return errs, warns


def check_handoff(handoff_path: Path) -> list[str]:
    errs: list[str] = []
    if not handoff_path.is_file():
        return [f"[HANDOFF_MISSING] 未找到交接卡：{handoff_path}"]
    raw = handoff_path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if len(lines) > 40:
        errs.append(f"[HANDOFF_LINES_EXCEEDED] HANDOFF.md 共 {len(lines)} 行，超过 40 行硬上限")
    if len(raw) > 1536:
        errs.append(f"[HANDOFF_BYTES_EXCEEDED] HANDOFF.md 共 {len(raw)} 字节，超过 1536 字节 SHIP 8 槽位预算")
    for idx in range(1, 9):
        if f"{idx}.【" not in text:
            errs.append(f"[HANDOFF_SLOT_MISSING] HANDOFF.md 缺少 SHIP 8 槽位之槽位 {idx}.【...】")
    return errs


def merge_evidence_summary(acc: dict, part: dict) -> None:
    for r in part.get("foundRefs", []):
        if r not in acc["foundRefs"]:
            acc["foundRefs"].append(r)
    for u in part.get("unknownRefs", []):
        if u not in acc["unknownRefs"]:
            acc["unknownRefs"].append(u)
    acc["benchTestRequired"] = acc["benchTestRequired"] or bool(part.get("benchTestRequired"))
    acc["benchTestTagged"] = acc["benchTestTagged"] or bool(part.get("benchTestTagged"))
    acc["benchTestSigned"] = acc["benchTestSigned"] or bool(part.get("benchTestSigned"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_gate_check.py",
        description="SHIP jewelry-rd L0 阶段门禁、宝石物理/工艺红线、循证 craft evidence_refs 溯源、广告法禁词与 8 槽位 HANDOFF 确定性校验器。",
    )
    parser.add_argument("--brief", type=Path, default=None, help="COLLECTION_BRIEF.md 路径")
    parser.add_argument("--stage", choices=["01", "02", "03", "04", "05", "06"], default=None, help="当前待检阶段编号")
    parser.add_argument("--allow-template", action="store_true", help="允许未填占位符的模板 BRIEF 降级为 WARN 放行")
    parser.add_argument("--strict-placeholders", action="store_true", help="严格模式：连包内建 templates/COLLECTION_BRIEF.md 原件占位符也硬阻断")
    parser.add_argument("--as-of-date", default=None, help="金价时效评估基准日 YYYY-MM-DD（默认本机当天，供离线确定性测试）")
    parser.add_argument("--max-price-age-days", type=int, default=7, help="基准金价最大允许账龄天数（默认 7 天）")
    parser.add_argument("--strict-price-date", action="store_true", help="严格金价时效门禁：超龄/缺失基准金价日期由 WARN 升格阻断 ERROR")
    parser.add_argument("--allow-frozen-price", action="store_true", help="已锁版项目显式豁免冻结基准金价日期")
    parser.add_argument("--conflict-doc", type=Path, default=None, help="显式校验 CONFLICT_DECISIONS.md（拦截未勾选、双勾与缺签字）")
    parser.add_argument("--no-auto-conflict", action="store_true", help="关闭 --brief 同目录及 00-reference-readonly/CONFLICT_DECISIONS.md 自动发现")
    parser.add_argument("--tech-pack", type=Path, default=None, help="FACTORY_TECH_PACK.json 路径（校验壁厚、宝石耐热/硬度与 evidenceRefs）")
    parser.add_argument("--evidence-doc", type=Path, default=None, help="独立阶段报告 Markdown 路径（校验工艺 evidence_refs 与极限试版标注）")
    parser.add_argument("--require-evidence-refs", action="store_true", help="严格模式：强制要求存在至少 1 条合法工艺 evidence_refs（推荐阶段 03/04 开启）")
    parser.add_argument("--copy", type=Path, default=None, help="阶段 6 推广文案路径（静态扫描广告法违禁词与 AI 腔）")
    parser.add_argument("--handoff", type=Path, default=None, help="HANDOFF.md 路径（校验 <=40 行、<=1536B 与 8 槽位）")
    parser.add_argument("--strict-ai-tells", action="store_true", help="将 AI 模板腔告警升级为阻断错误")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 校验报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not any([args.brief, args.conflict_doc, args.tech_pack, args.evidence_doc, args.copy, args.handoff]):
        print(
            "[ERROR] 至少需传入 --brief / --conflict-doc / --tech-pack / --evidence-doc / --copy / --handoff 之一（见 --help）",
            file=sys.stderr,
        )
        return 2

    valid_ids, bench_ids, override_ids = load_craft_index()
    errors: list[str] = []
    warnings: list[str] = []
    ev_summary = {
        "foundRefs": [],
        "unknownRefs": [],
        "benchTestRequired": False,
        "benchTestTagged": False,
        "benchTestSigned": False,
    }

    resolved_brief: Path | None = None
    price_freshness: dict | None = None
    if args.brief:
        if args.as_of_date:
            try:
                date.fromisoformat(args.as_of_date)
            except ValueError:
                print(f"[ERROR] --as-of-date 格式非法（须为 YYYY-MM-DD）：{args.as_of_date}", file=sys.stderr)
                return 2
        resolved_brief = args.brief.expanduser().resolve()
        b_errs, b_warns, b_sum, price_freshness = check_brief(
            resolved_brief,
            args.stage,
            args.require_evidence_refs,
            valid_ids,
            bench_ids,
            allow_template=args.allow_template,
            strict_placeholders=args.strict_placeholders,
            as_of_date=args.as_of_date,
            max_price_age_days=args.max_price_age_days,
            strict_price_date=args.strict_price_date,
            allow_frozen_price=args.allow_frozen_price,
        )
        errors.extend(b_errs)
        warnings.extend(b_warns)
        merge_evidence_summary(ev_summary, b_sum)

    if args.conflict_doc:
        cf_errs, cf_warns = check_conflict_decisions(args.conflict_doc.expanduser().resolve())
        errors.extend(cf_errs)
        warnings.extend(cf_warns)
    elif resolved_brief is not None and not args.no_auto_conflict:
        for cand in (
            resolved_brief.parent / "00-reference-readonly/CONFLICT_DECISIONS.md",
            resolved_brief.parent / "CONFLICT_DECISIONS.md",
        ):
            if cand.is_file():
                cf_errs, cf_warns = check_conflict_decisions(cand)
                errors.extend(cf_errs)
                warnings.extend(cf_warns)
                break

    if args.tech_pack:
        t_errs, t_warns, t_sum = check_tech_pack_engineering(
            args.tech_pack.expanduser().resolve(),
            args.require_evidence_refs,
            valid_ids,
            bench_ids,
            override_ids,
        )
        errors.extend(t_errs)
        warnings.extend(t_warns)
        merge_evidence_summary(ev_summary, t_sum)

    if args.evidence_doc:
        ev_path = args.evidence_doc.expanduser().resolve()
        if not ev_path.is_file():
            errors.append(f"[EVIDENCE_DOC_MISSING] 未找到待检工艺文档：{ev_path}")
        else:
            d_errs, d_warns, d_sum = check_markdown_evidence(
                ev_path.read_text(encoding="utf-8"),
                ev_path.name,
                args.require_evidence_refs,
                valid_ids,
                bench_ids,
            )
            errors.extend(d_errs)
            warnings.extend(d_warns)
            merge_evidence_summary(ev_summary, d_sum)

    if args.copy:
        c_errs, c_warns = check_marketing_copy(args.copy.expanduser().resolve())
        errors.extend(c_errs)
        if args.strict_ai_tells:
            errors.extend(c_warns)
        else:
            warnings.extend(c_warns)

    if args.handoff:
        errors.extend(check_handoff(args.handoff.expanduser().resolve()))

    passed = len(errors) == 0
    report = {
        "passed": passed,
        "stage": args.stage,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "evidenceSummary": ev_summary,
        "priceFreshness": price_freshness,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if passed else "[BLOCKED]"
        print(f"{tag} jewelry-rd 门禁校验：errors={len(errors)}, warnings={len(warnings)}")
        for w in warnings:
            print(f"  [WARN] {w}")
        for e in errors:
            print(f"  [FAIL] {e}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
