#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic stage gate, gemstone/ergonomic/compliance,
packaging spec, craft evidence grounding, ad-law context scan & handoff checker.
Pure Python 3 standard library; zero external dependencies.
"""
import argparse
from datetime import date
import hashlib
import json
import math
import re
import sys
import subprocess
import unicodedata
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
MATERIALS_PATH = PACK_DIR / "references/jewelry-materials.json"
GATES_PATH = PACK_DIR / "references/engineering-gates.json"
CRAFT_MATRIX_PATH = PACK_DIR / "references/craft-standards-matrix.json"

BENCH_TEST_TAG = "[UNVERIFIED_NEEDS_BENCH_TEST]"
PREFIXED_REF_RE = re.compile(r"^(?:WEB|BENCH):[^\s,;\]）)]+$")
BENCH_ID_RE = re.compile(r"^BENCH:[^\s,;\]）)]+$")
REF_TAG_RE = re.compile(r"\[REF:([^\]]+)\]")
EVIDENCE_LIST_RE = re.compile(r"evidence_refs\s*[:：]\s*\[([^\]]+)\]", re.IGNORECASE)
NUM_MM_RE = re.compile(
    r"(?P<op>>=|≥|>|不低于|至少|不少于|高于|大于)?\s*(?P<val>\d+(?:\.\d+)?)\s*(?:mm|毫米)",
    re.IGNORECASE,
)
EXTREME_WALL_KW_RE = re.compile(r"(?:壁厚|电铸|空心|3D硬金|5D硬金|壳体厚)", re.IGNORECASE)
HOLLOW_SKELETON_KW_RE = re.compile(r"(?:非承力镂空|镂空骨架|hollow_skeleton)", re.IGNORECASE)
EXTREME_PAVE_KW_RE = re.compile(r"(?:微镶|厘石|melee|micro[-\s]?pav[eé]|副石径)", re.IGNORECASE)
EXTREME_PRONG_KW_RE = re.compile(r"(?:微钉|副钉|珠钉|微镶爪|爪径|prong)", re.IGNORECASE)
MAIN_PRONG_KW_RE = re.compile(r"(?:主石爪|主爪)", re.IGNORECASE)
NEG_NUMERIC_PROHIBIT_RE = re.compile(r"(?:严禁|禁止|不得|不可|切勿)\s*(?:低于|小于|<)\s*$")
VALID_PRODUCT_CATEGORIES = ("ring", "earring", "pendant", "bracelet", "necklace", "brooch")
VALID_WEAR_CLASSES = ("high_impact", "daily", "low_impact")
VALID_SETTING_METHODS = ("prong", "bezel", "half_bezel", "pave", "channel", "flush", "post_glue")
VALID_SETTING_STAGE_CODES = ("post_cast_hand_set", "wax_set", "cold_glue_assemble")
VALID_BENCH_STATUSES = ("REVIEW_ONLY", "BENCH_PENDING", "BENCH_APPROVED")
NEG_WAX_SPAN_RE = re.compile(
    r"(?:严禁|禁止|不可|不得|禁用|非|不采用|无需|免|杜绝|不走|避免)[^，,；;。/、\n]{0,8}(?:蜡镶|高温焊?|热镶)",
    re.IGNORECASE,
)
POS_WAX_RE = re.compile(r"(?:蜡镶|高温焊|高温烧|高温|热镶)", re.IGNORECASE)
NEG_PROTECTIVE_SPAN_RE = re.compile(
    r"(?:非|不|无|未|禁止|严禁)(?:采用|用|做|带|含)?(?:全?包镶|半包|护边|闷镶|轨道|包边)",
    re.IGNORECASE,
)
POS_PROTECTIVE_RE = re.compile(r"(?:全?包镶|半包|护边|闷镶|轨道|包边|粘插|插针|冷粘)", re.IGNORECASE)
NEG_PRONG_SPAN_RE = re.compile(
    r"(?:非|不|无|未|禁止|严禁)(?:采用|用|做)?(?:露边|暴露)?(?:高?爪镶?|露爪|微钉)",
    re.IGNORECASE,
)
POS_PRONG_RE = re.compile(r"(?:爪|微钉)", re.IGNORECASE)
CRAFT_CLAIM_RE = re.compile(
    r"(?:QB/T\s*5793|T/CGA\s*01[79]|T/SZS\s*4033|\b\d{2,3}\s*HV\b)",
    re.IGNORECASE,
)
BRIEF_UNFILLED_RE = re.compile(
    r"(?:(?:¥|>=|<=|\s)___+|___+(?:%|件|/g)|\b_{3,}\b|"
    r"\[(?:系列代号|系列名称|如：|面向谁|小红书/|列明|具名引用|待填|待定|待确认|请填写|\.\.\.)[^\]]*\]|"
    r"\bYYYY-MM-DD\b|<sku>|PASS\s*/\s*BLOCKED|DRAFT\s*/\s*LOCKED-S1(?:\.\.S6)?|"
    r"\bnew\s*/\s*takeover\b|\b(?:TODO|TBD)\b)",
    re.IGNORECASE,
)
HANDOFF_UNFILLED_RE = re.compile(
    r"(?:\[系列代号\]|0[XY]-<[^>]+>|0[XY]-\.\.\.|sha256:x{6,}|\bYYYY-MM-DD\b|"
    r"X\.XXg|XX%|\[\.\.\.\]|<[sS][kK][uU]>|§\[N\]|\[待[^\]]*\]|___+|\b(?:TBD|TODO)\b)"
)
SAFE_RUNTIME_TAG_RE = re.compile(
    r"\[(?:UNKNOWN[^\]]*|NEED_UNLOCK:[^\]]*|UNVERIFIED_NEEDS_BENCH_TEST|"
    r"ESTIMATE_NEEDS_FACTORY_QUOTE(?::[^\]]*)?|REF:[^\]]+|ASSUMPTION|OPEN_QUESTION)\]"
)
NEED_UNLOCK_RE = re.compile(r"\[NEED_UNLOCK(?::[^\]]*)?\]", re.IGNORECASE)
PRICE_DATE_RE = re.compile(
    r"(?:基准金价[^\n]*?\((\d{4}-\d{2}-\d{2})\)|(?:priceDate|基准金价日期)\s*[:：]\s*`?(\d{4}-\d{2}-\d{2})`?)",
    re.IGNORECASE,
)
STATUS_LINE_RE = re.compile(r"状态[：:]\s*`?([^`|\n]+)`?")
LOCKED_EXACT_RE = re.compile(r"^LOCKED-S([1-6])$", re.IGNORECASE)
PROJECT_MODE_RE = re.compile(r"(?:模式|projectMode)\s*[：:]\s*`?(new|takeover)`?(?:\s|$|\||；|;)", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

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
    r"(?:^$|___+|\bTBD\b|\bTODO\b|\bN/A\b|待签|待填|待定|待确认|^无$|YYYY-MM-DD|\[[^\]]*\])",
    re.IGNORECASE,
)
CONFLICT_UNDECIDED_RE = re.compile(
    r"(?:待定|待确认|待拍板|未定|暂定|\bTBD\b|\bTODO\b)",
    re.IGNORECASE,
)
CONFLICT_NO_CONFLICT_RE = re.compile(
    r"(?:(?:裁决结论|核查结论|结论|状态)[：:]\s*`?(?:无冲突|无原稿冲突|NO_CONFLICT)`?|"
    r"\[[xX]\]\s*`?(?:无冲突|无原稿冲突|NO_CONFLICT)`?|\bNO_CONFLICT\b|经核查无(?:原稿)?冲突)",
    re.IGNORECASE,
)
BRIEF_EMPTY_VALUE_RE = re.compile(
    r"^(?:待填|待定|待确认|未确认|暂无|未定|无|N/A|NA|NONE|TBD|TODO|___+)$",
    re.IGNORECASE,
)
HALLMARK_INVALID_VAL_RE = re.compile(
    r"(?:待确认|未确认|待定|缺失|暂无|未定|待补|待填|___+|\[[^\]]*\]|\b(?:TBD|TODO|N/A|NA|NONE)\b|^无$)",
    re.IGNORECASE,
)
PLAIN_GOLD_MAIN_STONE_RE = re.compile(
    r"^(?:NOT_APPLICABLE|无主石|素金|素金无石|无主石[/（(]素金[）)]?|素金[/（(]无主石[）)]?)$",
    re.IGNORECASE,
)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
CJK_GAP_RE = re.compile(r"(?<=[\u4e00-\u9fff])[\s\t·•・]+(?=[\u4e00-\u9fff])")
CLAUSE_SPLIT_RE = re.compile(r"[，。；！？!?;\n]+")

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


def _sha256_file_if_exists(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    return list(dict.fromkeys(refs))


def parse_first_float(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"\d+(?:\.\d+)?", value)
        if m:
            return float(m.group(0))
    return None


def _brief_header_block(text: str) -> str:
    header_lines: list[str] = []
    for line in text.splitlines():
        if re.match(r"^##\s+1\.", line.strip()):
            break
        header_lines.append(line)
    return "\n".join(header_lines)


def parse_project_mode(text: str) -> str:
    """Extract projectMode (`new` | `takeover`) from BRIEF header; defaults to `new` for backward compatibility."""
    header = _brief_header_block(text or "")
    for line in header.splitlines():
        if re.search(r"\bnew\s*/\s*takeover\b", line, re.IGNORECASE):
            continue
        m = PROJECT_MODE_RE.search(line)
        if m:
            return m.group(1).lower()
    return "new"


def parse_brief_status(text: str) -> tuple[str | None, int | None]:
    """Parse exact standalone status from BRIEF header; only exact `LOCKED-S1..S6` counts as frozen."""
    header = _brief_header_block(text or "")
    m = STATUS_LINE_RE.search(header)
    if not m:
        return None, None
    raw_status = m.group(1).strip().strip("`*")
    m_lock = LOCKED_EXACT_RE.match(raw_status)
    if m_lock:
        return "LOCKED", int(m_lock.group(1))
    return raw_status or None, None


def scan_markdown_extreme_numerics(text: str, limits: dict | None = None) -> tuple[bool, bool, bool, list[dict]]:
    """Extract numeric mm values near craft keywords and compare against thresholds (replaces rigid regex)."""
    lim = limits or load_json(GATES_PATH).get("engineeringLimits", {})
    min_wall = float(lim.get("minWallThicknessMm", 0.80))
    min_hollow = float(lim.get("minFiligreeWallMm", 0.65))
    min_main_prong = float(lim.get("minMainProngDiameterMm", 0.80))
    min_pave_prong = float(lim.get("minPaveProngDiameterMm", 0.55))

    extreme_pave = False
    extreme_wall = False
    extreme_prong = False
    hits: list[dict] = []

    for lineno, line in enumerate(text.splitlines(), 1):
        if "具名引用 `craft-standards-matrix.json`" in line:
            continue
        for clause in re.split(r"[|｜，,。；;！？!?\n]+", line):
            if not clause.strip():
                continue
            for m in NUM_MM_RE.finditer(clause):
                op = m.group("op") or ""
                try:
                    val = float(m.group("val"))
                except ValueError:
                    continue
                if not math.isfinite(val) or val <= 0.0:
                    continue
                before = clause[max(0, m.start() - 24) : m.start()]
                after = clause[m.end() : min(len(clause), m.end() + 20)]
                if NEG_NUMERIC_PROHIBIT_RE.search(before):
                    continue
                window = before + " " + after
                # Skip positive lower-bound gate declarations like ">= 0.80mm" when threshold itself is safe
                is_lower_bound = bool(op)
                if EXTREME_PAVE_KW_RE.search(window) and val < 0.80 and not (is_lower_bound and val >= 0.80):
                    extreme_pave = True
                    hits.append({"line": lineno, "kind": "extreme_pave", "valueMm": val, "snippet": clause.strip()[:60]})
                elif EXTREME_PRONG_KW_RE.search(window):
                    is_main = bool(MAIN_PRONG_KW_RE.search(window))
                    thresh = min_main_prong if is_main else min_pave_prong
                    if val < thresh and not (is_lower_bound and val >= thresh):
                        extreme_prong = True
                        hits.append({"line": lineno, "kind": "extreme_prong", "valueMm": val, "snippet": clause.strip()[:60]})
                elif EXTREME_WALL_KW_RE.search(window):
                    is_hollow = bool(HOLLOW_SKELETON_KW_RE.search(clause))
                    thresh = min_hollow if is_hollow else min_wall
                    if val < thresh and not (is_lower_bound and val >= thresh):
                        extreme_wall = True
                        hits.append({"line": lineno, "kind": "extreme_wall", "valueMm": val, "snippet": clause.strip()[:60]})
    return extreme_pave, extreme_wall, extreme_prong, hits


def check_markdown_evidence(
    text: str,
    label: str,
    require_refs: bool,
    valid_ids: set[str],
    bench_ids: set[str],
    production_approval: bool = False,
) -> tuple[list[str], list[str], dict]:
    errs: list[str] = []
    warns: list[str] = []
    refs = extract_markdown_refs(text)
    unknown = [r for r in refs if not is_valid_evidence_ref(r, valid_ids)]
    valid_found = [r for r in refs if is_valid_evidence_ref(r, valid_ids)]

    for u in unknown:
        errs.append(f"[EVIDENCE_REF_UNKNOWN] {label} 引用未知或伪造工艺证据 ID：{u}")

    extreme_pave, extreme_wall, extreme_prong, num_hits = scan_markdown_extreme_numerics(text)
    bench_ref_hits = [r for r in valid_found if r in bench_ids]
    has_bench_sign = any(r.startswith("BENCH:") for r in valid_found)
    non_template_lines = [ln for ln in text.splitlines() if "具名引用 `craft-standards-matrix.json`" not in ln]
    has_bench_tag = BENCH_TEST_TAG in "\n".join(non_template_lines)

    has_extreme_numeric = extreme_pave or extreme_wall or extreme_prong
    bench_required = has_extreme_numeric or bool(bench_ref_hits)
    if has_extreme_numeric and not valid_found:
        errs.append(
            f"[EVIDENCE_REF_MISSING_FOR_EXTREME] {label} 含极限微镶/微钉/极薄壁声明，"
            "必须具名引用 craft-standards-matrix.json 对应 ID 或 BENCH: 试版记录"
        )
    if bench_required and not (has_bench_tag or has_bench_sign):
        errs.append(
            f"[BENCH_TEST_TAG_MISSING] {label} 涉及极限或待试版工艺，但缺少 "
            f"{BENCH_TEST_TAG} 标注或已完成试版的 BENCH:<单号> 引用"
        )
    elif bench_required and production_approval and not has_bench_sign:
        errs.append(
            f"[BENCH_APPROVAL_REQUIRED_FOR_PRODUCTION] {label} 处于量产批准/工厂发单模式，"
            "极限工艺仅有评审标注而缺少已完成试版的 BENCH:<单号> 批准凭据"
        )

    if require_refs and not valid_found:
        errs.append(
            f"[EVIDENCE_REF_MISSING] {label} 开启严格溯源模式，但未提供任何有效 evidence_refs"
        )
    elif not valid_found and CRAFT_CLAIM_RE.search(text):
        warns.append(
            f"[EVIDENCE_REF_RECOMMENDED] {label} 提及工艺标准号或维氏硬度数值，建议补充 evidence_refs 溯源"
        )

    bench_state = "NOT_REQUIRED"
    if bench_required:
        bench_state = "BENCH_APPROVED" if has_bench_sign else ("REVIEW_ONLY" if has_bench_tag else "MISSING")

    summary = {
        "foundRefs": valid_found,
        "unknownRefs": unknown,
        "benchTestRequired": bench_required,
        "benchTestTagged": has_bench_tag,
        "benchTestSigned": has_bench_sign,
        "benchApprovalState": bench_state,
        "extremeNumericHits": num_hits,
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


def find_brief_empty_required_fields(text: str, stage: str | None) -> list[tuple[int, str]]:
    """Detect empty or unfilled values on key bold bullet fields up to the frozen section."""
    max_sec = STAGE_MAX_BRIEF_SECTION.get(stage or "", 8)
    current_sec = 0
    hits: list[tuple[int, str]] = []
    kv_re = re.compile(r"^\s*[-*]\s*\*\*([^*]+)\*\*\s*[：:]\s*(.*)$")
    for lineno, line in enumerate(text.splitlines(), 1):
        m_sec = re.match(r"^##\s+(\d+)\.", line.strip())
        if m_sec:
            current_sec = int(m_sec.group(1))
        if current_sec > max_sec:
            continue
        m_kv = kv_re.match(line)
        if not m_kv:
            continue
        key = m_kv.group(1).strip()
        raw_val = m_kv.group(2).strip()
        if "待解锁宣称" in key:
            continue
        cleaned = SAFE_RUNTIME_TAG_RE.sub(" ", raw_val).strip().strip("`*_")
        if not cleaned or BRIEF_EMPTY_VALUE_RE.match(cleaned):
            hits.append((lineno, key))
    return hits


def check_brief_sku_table(text: str, stage: str | None) -> tuple[bool, str | None]:
    """Check section 4 SKU matrix has at least one real SKU row for stage 02+."""
    if stage not in ("02", "03", "04", "05", "06"):
        return True, None
    lines = text.splitlines()
    sec4_lines: list[str] = []
    in_sec4 = False
    for line in lines:
        s = line.strip()
        if re.match(r"^##\s+4\.", s):
            in_sec4 = True
            continue
        if in_sec4 and re.match(r"^##\s+\d+\.", s):
            break
        if in_sec4:
            sec4_lines.append(s)

    if not in_sec4:
        if stage == "02":
            return False, "阶段 02 缺少 ## 4. SKU 矩阵与配石材质体系章节"
        return True, None

    valid_rows = 0
    for s in sec4_lines:
        if not s:
            continue
        if s.startswith("|"):
            if re.match(r"^\|[\s:\-|]+\|$", s):
                continue
            if "SKU 编号" in s and "品类与角色" in s:
                continue
            cells = [c.strip().strip("`") for c in s.strip("|").split("|")]
            non_empty = [c for c in cells if c and not BRIEF_UNFILLED_RE.search(c) and not BRIEF_EMPTY_VALUE_RE.match(c)]
            if len(non_empty) >= 2:
                valid_rows += 1
        elif re.match(r"^[-*]\s+.+", s):
            body = re.sub(r"^[-*]\s+", "", s).strip()
            if body and not BRIEF_UNFILLED_RE.search(body) and not BRIEF_EMPTY_VALUE_RE.match(body):
                valid_rows += 1

    if valid_rows == 0:
        return False, f"阶段 {stage} 的 ## 4. SKU 矩阵表无任何有效 SKU 数据行（禁止空表冻结）"
    return True, None


def check_stage05_hallmark(
    text: str,
    gates: dict,
    is_template_mode: bool,
) -> tuple[list[str], list[str]]:
    """Verify stage 05 national compliance label 5 elements with value extraction (no naive substring pass)."""
    errs: list[str] = []
    warns: list[str] = []
    req_fields = gates.get("packagingGates", {}).get("requiredComplianceFields", [])

    for field in req_fields:
        if field not in text:
            errs.append(f"[COMPLIANCE_LABEL_MISSING] 阶段 5 缺少国标挂牌/印记必填要素：{field}")
            continue

        # Try extracting concrete value from markdown table row or KV syntax
        extracted_val: str | None = None
        tbl_re = re.compile(
            rf"^\|\s*\**`?{re.escape(field)}(?:标识|号)?(?:\([^)|]*\)|（[^）|]*）)?`?\**\s*\|\s*([^|]+)\|",
            re.MULTILINE,
        )
        m_tbl = tbl_re.search(text)
        if m_tbl:
            extracted_val = m_tbl.group(1).strip()
        else:
            kv_re = re.compile(
                rf"{re.escape(field)}(?:标识|号)?(?:\([^)\n]*\)|（[^）\n]*）)?\s*[：:]\s*([^\n|；;]+)"
            )
            m_kv = kv_re.search(text)
            if m_kv:
                extracted_val = m_kv.group(1).strip()

        if extracted_val is None:
            if is_template_mode:
                warns.append(f"[COMPLIANCE_LABEL_TEMPLATE_WARN] 模板模式：要素「{field}」尚未填入具体实测/挂牌值")
            else:
                errs.append(
                    f"[COMPLIANCE_LABEL_UNFILLED] 阶段 5 挂牌要素「{field}」仅出现标题词而未填写具体值（须使用「{field}：<实值>」或表格列明）"
                )
            continue

        val_clean = extracted_val.strip().strip("`*_")
        # Allow plain gold items to explicitly mark main stone as NOT_APPLICABLE / 无主石 / 素金
        if field == "主石规范名称" and PLAIN_GOLD_MAIN_STONE_RE.match(val_clean):
            continue
        if not val_clean or HALLMARK_INVALID_VAL_RE.search(val_clean):
            if is_template_mode:
                warns.append(f"[COMPLIANCE_LABEL_TEMPLATE_WARN] 模板模式：要素「{field}」当前为占位/未定值（{val_clean or '空'}）")
            else:
                errs.append(
                    f"[COMPLIANCE_LABEL_UNFILLED] 阶段 5 挂牌要素「{field}」为未填/否定态（{val_clean or '空'}），禁止带待确认/暂无/TBD 冻结"
                )
    reg_path = PACK_DIR / "references/standards-registry.json"
    if reg_path.is_file():
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            by_id = {s["id"]: s for s in reg.get("standards", [])}
            s28480 = by_id.get("STD-GB-28480-2026", {})
            s11887 = by_id.get("STD-GB-11887-2026", {})
            if s28480.get("effectiveDate") or s11887.get("effectiveDate"):
                warns.append(
                    f"[GB_SWITCH_ADVISORY] 强制国标换版预警：GB 28480-2026（{s28480.get('effectiveDate')} 实施，无明文实施后旧库存宽限期）、"
                    f"GB 11887-2026（{s11887.get('effectiveDate')} 实施，实施前合规库存可售至 {s11887.get('legacyStockSellUntil')}）；"
                    "实施前请勿提前替代 2012 现行版，并按项目上市日调用 standards 复核。"
                )
        except Exception:
            pass
    return errs, warns


def _as_finite_float(val: object, field: str, errs: list[str]) -> float | None:
    if isinstance(val, bool) or val is None:
        errs.append(f"[PACKAGING_SPEC_INVALID] packagingSpec 字段 {field} 缺失或非合法数值：{val!r}")
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        errs.append(f"[PACKAGING_SPEC_INVALID] packagingSpec 字段 {field} 无法解析为数值：{val!r}")
        return None
    if not math.isfinite(f) or f < 0.0:
        errs.append(f"[PACKAGING_SPEC_INVALID] packagingSpec 字段 {field} 须为有限非负数：{val!r}")
        return None
    return f


def check_packaging_spec(
    spec: dict,
    tech_pack: dict | None,
    gates: dict,
    materials: dict,
) -> tuple[list[str], list[str], dict]:
    """Validate structured packaging tolerances, printing minimums, anti-tarnish liner & cost ratio."""
    errs: list[str] = []
    warns: list[str] = []
    pg = gates.get("packagingGates", {})
    min_ins = float(pg.get("minInsertClearanceMm", 2.0))
    max_ins = float(pg.get("maxInsertClearanceMm", 5.0))
    min_headroom_add = float(pg.get("minLidCrownHeadroomMm", 4.0))
    min_foil_h = float(pg.get("minFoilTextHeightMm", 2.2))
    min_foil_w = float(pg.get("minFoilLineWidthMm", 0.25))
    min_bleed = float(pg.get("printBleedMm", 3.0))
    max_pkg_ratio = float(pg.get("maxPackagingCostRatio", 0.06))

    tp = tech_pack or {}
    tp_dims = tp.get("dimensionsMm") or {}
    tp_metal = tp.get("metalSpec") or {}
    tp_bom = tp.get("bomEconomics") or {}

    alloy = spec.get("alloy") or tp_metal.get("alloy") or tp.get("alloy")
    lwh = spec.get("productOverallLWHMm") or tp_dims.get("overallLWH")
    crown_h = spec.get("crownHeightMm") if spec.get("crownHeightMm") is not None else tp_dims.get("crownHeight")

    # 1. Insert clearance (+2.0mm..+5.0mm relative to overallLWH); reject empty array & cross-check when both provided
    has_cl = spec.get("insertClearanceMm") is not None
    has_slot = spec.get("insertSlotLWMm") is not None
    declared_cl_floats: list[float] = []
    computed_slot_diffs: list[float] = []

    if not has_cl and not has_slot:
        errs.append("[PACKAGING_INSERT_CLEARANCE_VIOLATION] packagingSpec 缺少 insertSlotLWMm 或 insertClearanceMm 字段")

    if has_cl:
        raw_cl = spec.get("insertClearanceMm")
        if isinstance(raw_cl, list):
            if len(raw_cl) == 0:
                errs.append("[PACKAGING_INSERT_CLEARANCE_VIOLATION] insertClearanceMm 不得为空数组 []")
            else:
                for idx, cv in enumerate(raw_cl, 1):
                    cf = _as_finite_float(cv, f"insertClearanceMm[{idx}]", errs)
                    if cf is not None:
                        declared_cl_floats.append(cf)
                        if not (min_ins <= cf <= max_ins):
                            errs.append(
                                f"[PACKAGING_INSERT_CLEARANCE_VIOLATION] 内衬外廓余量 #{idx} 为 {cf:.2f}mm，须在 [{min_ins:.1f}, {max_ins:.1f}]mm 区间"
                            )
        else:
            cf = _as_finite_float(raw_cl, "insertClearanceMm", errs)
            if cf is not None:
                declared_cl_floats.append(cf)
                if not (min_ins <= cf <= max_ins):
                    errs.append(
                        f"[PACKAGING_INSERT_CLEARANCE_VIOLATION] 内衬外廓余量 为 {cf:.2f}mm，须在 [{min_ins:.1f}, {max_ins:.1f}]mm 区间"
                    )

    if has_slot:
        slot_lw = spec.get("insertSlotLWMm")
        if not isinstance(slot_lw, list) or len(slot_lw) < 2 or not isinstance(lwh, list) or len(lwh) < 2:
            errs.append("[PACKAGING_INSERT_CLEARANCE_VIOLATION] 核验 insertSlotLWMm 需提供完整 2 维内衬槽尺寸与产品 overallLWH")
        else:
            for axis_lbl, s_val, p_val in (("L", slot_lw[0], lwh[0]), ("W", slot_lw[1], lwh[1])):
                sf = _as_finite_float(s_val, f"insertSlotLWMm.{axis_lbl}", errs)
                pf = _as_finite_float(p_val, f"overallLWH.{axis_lbl}", errs)
                if sf is not None and pf is not None:
                    diff = sf - pf
                    computed_slot_diffs.append(diff)
                    if not (min_ins <= diff <= max_ins):
                        errs.append(
                            f"[PACKAGING_INSERT_CLEARANCE_VIOLATION] 内衬 {axis_lbl} 轴余量 {diff:.2f}mm（槽 {sf:.2f} - 品 {pf:.2f}），"
                            f"越出 [{min_ins:.1f}, {max_ins:.1f}]mm 门禁"
                        )

    if declared_cl_floats and len(computed_slot_diffs) == 2:
        if len(declared_cl_floats) == 1:
            if any(abs(declared_cl_floats[0] - d) > 0.05 for d in computed_slot_diffs):
                errs.append(
                    f"[PACKAGING_INSERT_CLEARANCE_MISMATCH] 声明 insertClearanceMm={declared_cl_floats[0]:.2f}mm "
                    f"与 insertSlotLWMm 实算余量 [{computed_slot_diffs[0]:.2f}, {computed_slot_diffs[1]:.2f}]mm 不一致"
                )
        elif len(declared_cl_floats) == 2:
            if abs(declared_cl_floats[0] - computed_slot_diffs[0]) > 0.05 or abs(declared_cl_floats[1] - computed_slot_diffs[1]) > 0.05:
                errs.append(
                    f"[PACKAGING_INSERT_CLEARANCE_MISMATCH] 声明 insertClearanceMm={declared_cl_floats}mm "
                    f"与 insertSlotLWMm 实算余量 [{computed_slot_diffs[0]:.2f}, {computed_slot_diffs[1]:.2f}]mm 不一致"
                )
        else:
            errs.append(
                f"[PACKAGING_INSERT_CLEARANCE_MISMATCH] insertClearanceMm 维度 ({len(declared_cl_floats)}) 与 2 维内衬槽余量无法交叉对账"
            )

    # 2. Lid inner headroom (>= crownHeight + 4.0mm)
    lid_h = _as_finite_float(spec.get("lidInnerHeadroomMm"), "lidInnerHeadroomMm", errs)
    crown_f = _as_finite_float(crown_h, "crownHeightMm", errs) if crown_h is not None else None
    if crown_h is None:
        errs.append("[PACKAGING_LID_HEADROOM_VIOLATION] 缺少产品冠高 crownHeightMm（可由 --tech-pack 自动继承）")
    elif lid_h is not None and crown_f is not None:
        req_lid = crown_f + min_headroom_add
        if lid_h < req_lid:
            errs.append(
                f"[PACKAGING_LID_HEADROOM_VIOLATION] 盒盖内净高 {lid_h:.2f}mm 低于冠高+4.0mm 门禁（{crown_f:.2f}+{min_headroom_add:.1f}={req_lid:.2f}mm）"
            )

    # 3. Foil stamping minimum text height (>= 2.2mm)
    foil_h = _as_finite_float(spec.get("foilTextHeightMm"), "foilTextHeightMm", errs)
    if foil_h is not None and foil_h < min_foil_h:
        errs.append(f"[PACKAGING_FOIL_TEXT_TOO_SMALL] 烫金最小字高 {foil_h:.2f}mm 低于红线 {min_foil_h:.2f}mm")

    # 4. Foil stamping minimum line width (>= 0.25mm)
    foil_w = _as_finite_float(spec.get("foilLineWidthMm"), "foilLineWidthMm", errs)
    if foil_w is not None and foil_w < min_foil_w:
        errs.append(f"[PACKAGING_FOIL_LINE_TOO_THIN] 烫金最小线宽 {foil_w:.2f}mm 低于红线 {min_foil_w:.2f}mm")

    # 5. Print bleed (>= 3.0mm)
    bleed = _as_finite_float(spec.get("printBleedMm"), "printBleedMm", errs)
    if bleed is not None and bleed < min_bleed:
        errs.append(f"[PACKAGING_BLEED_INSUFFICIENT] 印刷出血 {bleed:.2f}mm 低于红线 {min_bleed:.2f}mm")

    # 6. Anti-tarnish sulfur-free liner for tarnish-sensitive alloys (Ag925 / Au750-RG / Au585)
    tarnish_sensitive = False
    metals = materials.get("metals", {})
    if alloy and alloy in metals:
        tarnish_sensitive = bool(metals[alloy].get("tarnishSensitive", False))
    elif alloy:
        warns.append(f"[PACKAGING_ALLOY_UNKNOWN_WARN] 未知成色 {alloy}，无法自动查表判断氧化敏感性")
    if tarnish_sensitive:
        if spec.get("sulfurFreeLiner") is not True:
            errs.append(
                f"[PACKAGING_SULFUR_FREE_LINER_REQUIRED] 易氧化材质 {alloy} 强制要求无硫防氧化内衬（sulfurFreeLiner 须为 true）"
            )
        if alloy == "Ag925" and spec.get("antiTarnishSealedBag") is not True:
            warns.append("[PACKAGING_SEALED_BAG_WARN] Ag925 银饰建议同步配置独立密封 PE 防氧化袋（antiTarnishSealedBag: true）")

    # 7. Packaging cost ratio (<= maxPackagingCostRatio, unrounded float comparison)
    pkg_cost_raw = spec.get("packagingCost") if spec.get("packagingCost") is not None else tp_bom.get("packagingCost")
    retail_raw = spec.get("retailPrice") if spec.get("retailPrice") is not None else tp_bom.get("retailPrice")
    pkg_ratio_out = None
    if pkg_cost_raw is not None and retail_raw is not None:
        pkg_c = _as_finite_float(pkg_cost_raw, "packagingCost", errs)
        ret_p = _as_finite_float(retail_raw, "retailPrice", errs)
        if pkg_c is not None and ret_p is not None:
            if ret_p <= 0.0:
                errs.append("[PACKAGING_COST_RATIO_EXCEEDED] retailPrice 必须大于 0 以核验包材占比")
            else:
                ratio = pkg_c / ret_p
                pkg_ratio_out = round(ratio, 4)
                if ratio > max_pkg_ratio:
                    errs.append(
                        f"[PACKAGING_COST_RATIO_EXCEEDED] 包材成本占比 {ratio * 100:.2f}% 超过上限 "
                        f"{max_pkg_ratio * 100:.2f}%（¥{pkg_c:.2f} / ¥{ret_p:.2f}）"
                    )
    else:
        errs.append("[PACKAGING_COST_RATIO_EXCEEDED] packagingSpec 缺少 packagingCost 或 retailPrice（可由 --tech-pack 自动继承）")

    summary = {
        "checked": True,
        "alloy": alloy,
        "tarnishSensitive": tarnish_sensitive,
        "sulfurFreeLiner": spec.get("sulfurFreeLiner"),
        "packagingCostRatio": pkg_ratio_out,
        "passed": len(errs) == 0,
    }
    return errs, warns, summary


CONFLICT_DATE_LINE_RE = re.compile(
    r"^\s*[-*]?\s*(?:签署|签字|确认|拍板)?(?:日期|Date)\s*[：:]\s*(.+)$",
    re.IGNORECASE,
)


def check_conflict_decisions(conflict_path: Path, as_of_date: str | None = None) -> tuple[list[str], list[str], dict]:
    errs: list[str] = []
    warns: list[str] = []
    if not conflict_path.is_file():
        return (
            [f"[CONFLICT_DOC_MISSING] 未找到原稿冲突裁决表：{conflict_path}"],
            warns,
            {"status": "MISSING", "decisionEntries": 0},
        )

    ref_day = date.fromisoformat(as_of_date) if as_of_date else date.today()
    text = conflict_path.read_text(encoding="utf-8")
    decision_rows = 0
    in_conflict_table = False
    no_conflict_declared = bool(CONFLICT_NO_CONFLICT_RE.search(text))

    # Block state for multi-line bullet conflict items
    cur_block_id: str | None = None
    cur_block_line: int = 0
    cur_block_checked: int = 0
    cur_block_unchecked: int = 0
    cur_block_undecided: bool = False

    def flush_block() -> None:
        nonlocal cur_block_id, cur_block_line, cur_block_checked, cur_block_unchecked, cur_block_undecided, decision_rows
        if cur_block_id is None:
            return
        if cur_block_checked > 0 or cur_block_unchecked > 0 or cur_block_undecided:
            decision_rows += 1
            if cur_block_checked >= 2:
                errs.append(
                    f"[CONFLICT_AMBIGUOUS] {conflict_path.name} 第 {cur_block_line} 行冲突块 {cur_block_id} 同时勾选多个互斥选项（checked={cur_block_checked}）"
                )
            elif cur_block_checked == 0 or cur_block_undecided:
                errs.append(
                    f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {cur_block_line} 行冲突块 {cur_block_id} 尚未唯一勾选拍板或处于未定态"
                )
        cur_block_id = None
        cur_block_line = 0
        cur_block_checked = 0
        cur_block_unchecked = 0
        cur_block_undecided = False

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue

        # Table rows
        if line.startswith("|"):
            flush_block()
            if re.match(r"^\|[\s:\-|]+\|$", line):
                continue
            if ("冲突编号" in line or "冲突维度" in line) and ("拍板" in line or "裁决" in line):
                in_conflict_table = True
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            first_cell = cells[0].strip("`*") if cells else f"L{lineno}"
            decision_cell = cells[-1] if cells else line
            checked = len(re.findall(r"\[[xX]\]", line))
            unchecked = len(re.findall(r"\[\s\]", line))
            is_no_conflict_row = bool(CONFLICT_NO_CONFLICT_RE.search(line)) and checked <= 1 and unchecked == 0
            if is_no_conflict_row:
                no_conflict_declared = True
                continue

            has_conflict_id = bool(re.match(r"^(?:C|CF)[-_]?\d+$|^#\d+$|^冲突\s*\d+$", first_cell, re.IGNORECASE))
            if checked == 0 and unchecked == 0 and not (in_conflict_table and (has_conflict_id or CONFLICT_UNDECIDED_RE.search(decision_cell))):
                continue

            decision_rows += 1
            if checked >= 2:
                errs.append(
                    f"[CONFLICT_AMBIGUOUS] {conflict_path.name} 第 {lineno} 行冲突项 {first_cell} 同时勾选多个互斥选项（checked={checked}）"
                )
            elif checked == 0:
                errs.append(
                    f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行冲突项 {first_cell} 尚未勾选拍板裁决"
                )
            elif CONFLICT_UNDECIDED_RE.search(decision_cell):
                errs.append(
                    f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行冲突项 {first_cell} 裁决列仍含未定态字样"
                )
            continue

        in_conflict_table = False

        # Heading or bullet defining a conflict block
        m_hdr = re.match(r"^#{2,4}\s*`?((?:C|CF)[-_]?\d+|冲突\s*\d+)`?(?:\b|[\s：:·\-]|$)", line, re.IGNORECASE)
        if m_hdr:
            flush_block()
            cur_block_id = m_hdr.group(1).strip()
            cur_block_line = lineno
            if CONFLICT_UNDECIDED_RE.search(line):
                cur_block_undecided = True
            continue

        m_blk_bullet = re.match(
            r"^[-*]\s*(?:\*\*)?`?((?:C|CF)[-_]?\d+|冲突\s*\d+)`?(?:\*\*)?(?:[\s：:·\-].*)?$",
            line,
            re.IGNORECASE,
        )
        if m_blk_bullet and not re.search(r"\[[ xX]\]", line):
            flush_block()
            cur_block_id = m_blk_bullet.group(1).strip()
            cur_block_line = lineno
            if CONFLICT_UNDECIDED_RE.search(line):
                cur_block_undecided = True
            continue

        # Signoff line closes any active bullet block
        if CONFLICT_SIGNOFF_RE.search(line):
            flush_block()
            continue

        # Bullet checkbox line
        if re.match(r"^[-*]\s*\[[ xX]\]", line):
            checked = len(re.findall(r"\[[xX]\]", line))
            unchecked = len(re.findall(r"\[\s\]", line))
            if checked == 1 and unchecked == 0 and CONFLICT_NO_CONFLICT_RE.search(line) and cur_block_id is None:
                no_conflict_declared = True
                continue
            if checked + unchecked >= 2:
                # Single-line multi-option bullet item
                flush_block()
                decision_rows += 1
                if checked >= 2:
                    errs.append(
                        f"[CONFLICT_AMBIGUOUS] {conflict_path.name} 第 {lineno} 行存在多个互斥选项同时勾选：{line[:48]}"
                    )
                elif checked == 0 or CONFLICT_UNDECIDED_RE.search(line):
                    errs.append(
                        f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行存在未勾选或未定裁决项：{line[:48]}"
                    )
            elif cur_block_id is not None:
                cur_block_checked += checked
                cur_block_unchecked += unchecked
                if checked > 0 and CONFLICT_UNDECIDED_RE.search(line):
                    cur_block_undecided = True
            else:
                decision_rows += 1
                if unchecked > 0 or CONFLICT_UNDECIDED_RE.search(line):
                    errs.append(
                        f"[CONFLICT_UNRESOLVED] {conflict_path.name} 第 {lineno} 行存在未勾选或未定裁决项：{line[:48]}"
                    )
            continue

        if cur_block_id is not None and re.match(r"^#{1,4}\s+", line):
            flush_block()

    flush_block()

    # Signoff person & real valid non-future ISO date MUST be co-located in the same signoff record
    lines_all = text.splitlines()
    signoff_person_ok = False
    signoff_record_complete = False
    signoff_placeholder_date = False
    signoff_invalid_dates: list[str] = []
    signoff_future_dates: list[str] = []

    for idx_l, raw_ln in enumerate(lines_all):
        m_sig = CONFLICT_SIGNOFF_RE.search(raw_ln)
        if not m_sig:
            continue
        raw_val = m_sig.group(1)
        person_part = re.split(r"(?:日期|Date)\s*[：:]|\b\d{4}-\d{2}-\d{2}\b", raw_val, maxsplit=1, flags=re.IGNORECASE)[0]
        val = person_part.strip().strip("`*_·|;；,，")
        person_valid = bool(val and not CONFLICT_SIGNOFF_PLACEHOLDER_RE.search(val))
        if person_valid:
            signoff_person_ok = True

        # Only accept date on the same signoff line or the immediate next non-empty explicit date line
        record_date_chunks = [raw_ln]
        for next_ln in lines_all[idx_l + 1 :]:
            stripped_next = next_ln.strip()
            if not stripped_next:
                continue
            if CONFLICT_DATE_LINE_RE.match(stripped_next):
                record_date_chunks.append(stripped_next)
            break

        rec_blob = "\n".join(record_date_chunks)
        if re.search(r"\bYYYY-MM-DD\b", rec_blob):
            signoff_placeholder_date = True
        rec_dates_raw = ISO_DATE_RE.findall(rec_blob)
        rec_valid_nonfuture = False
        rec_has_bad = False
        for ds in rec_dates_raw:
            try:
                parsed_d = date.fromisoformat(ds)
            except ValueError:
                signoff_invalid_dates.append(ds)
                rec_has_bad = True
                continue
            if parsed_d > ref_day:
                signoff_future_dates.append(ds)
                rec_has_bad = True
            else:
                rec_valid_nonfuture = True

        if person_valid and rec_valid_nonfuture and not rec_has_bad and not re.search(r"\bYYYY-MM-DD\b", rec_blob):
            signoff_record_complete = True

    # Also reject malformed calendar dates or YYYY-MM-DD placeholders anywhere in document
    has_placeholder_date = signoff_placeholder_date or bool(re.search(r"\bYYYY-MM-DD\b", text))
    doc_invalid_dates = list(signoff_invalid_dates)
    for ds in ISO_DATE_RE.findall(text):
        try:
            date.fromisoformat(ds)
        except ValueError:
            if ds not in doc_invalid_dates:
                doc_invalid_dates.append(ds)

    if not signoff_record_complete or has_placeholder_date or len(doc_invalid_dates) > 0 or len(signoff_future_dates) > 0:
        detail = []
        if not signoff_person_ok:
            detail.append("缺有效签字人")
        elif not signoff_record_complete and not signoff_future_dates and not doc_invalid_dates and not has_placeholder_date:
            detail.append("签字记录缺少同记录关联的签署日期（禁止借用正文其他日期）")
        if has_placeholder_date:
            detail.append("残留占位日期 YYYY-MM-DD")
        if doc_invalid_dates:
            detail.append(f"含非法日期 {','.join(doc_invalid_dates)}")
        if signoff_future_dates:
            detail.append(f"含未来签署日期 {','.join(signoff_future_dates)}（晚于评估日 {ref_day.isoformat()}）")
        errs.append(f"[CONFLICT_SIGNOFF_MISSING] {conflict_path.name} 签字确认无效（{'；'.join(detail)}）")

    status = "RESOLVED"
    if decision_rows == 0:
        if no_conflict_declared:
            status = "NO_CONFLICT_SIGNED" if len(errs) == 0 else "NO_CONFLICT_UNSIGNED"
        else:
            status = "EMPTY_UNRESOLVED"
            errs.append(
                f"[CONFLICT_UNRESOLVED] {conflict_path.name} 未检出任何有效冲突裁决条目，且未显式签署「无冲突 / NO_CONFLICT」"
            )
    elif len(errs) > 0:
        status = "BLOCKED"

    return errs, warns, {"status": status, "decisionEntries": decision_rows, "noConflictDeclared": no_conflict_declared}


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
    status_kind, frozen_stage_num = parse_brief_status(text)
    is_truly_frozen = status_kind == "LOCKED" and frozen_stage_num is not None
    auto_frozen_exempt = is_truly_frozen and frozen_stage_num >= 2 and stage in ("03", "04", "05", "06")

    age_days = (ref_day - price_day).days if price_day is not None else None
    summary = {
        "asOfDate": ref_day.isoformat(),
        "priceDate": price_day.isoformat() if price_day else None,
        "ageDays": age_days,
        "maxPriceAgeDays": int(max_price_age_days),
        "frozenStatus": f"LOCKED-S{frozen_stage_num}" if is_truly_frozen else status_kind,
        "frozenExempt": False,
        "status": "OK",
    }

    # 1. Hard-block any future price date regardless of --strict-price-date or --allow-frozen-price
    if age_days is not None and age_days < 0:
        summary["status"] = "PRICE_DATE_IN_FUTURE"
        errs.append(
            f"[PRICE_DATE_IN_FUTURE] 基准金价日期 {price_day.isoformat()} 晚于评估日 {ref_day.isoformat()}"
            f"（超前 {-age_days} 天），禁止填写未来金价日期"
        )
        return errs, warns, summary

    # 2. Explicit --allow-frozen-price requires standalone LOCKED-S1..S6 (blocks DRAFT or template text)
    if allow_frozen_price:
        if not is_truly_frozen:
            summary["status"] = "FROZEN_PRICE_EXEMPT_INVALID"
            errs.append(
                f"[FROZEN_PRICE_EXEMPT_INVALID] 当前 BRIEF 状态为 {status_kind or '未声明'}（非独立 LOCKED-S1..S6 冻结态），"
                "严禁对 DRAFT 或未冻结模板使用 --allow-frozen-price 豁免金价时效"
            )
            return errs, warns, summary
        summary["frozenExempt"] = True
        summary["status"] = "FROZEN_EXEMPT"
        return errs, warns, summary

    # 3. Auto-exempt downstream frozen stages (LOCKED-S2..S6 in stage 03..06)
    if auto_frozen_exempt:
        summary["frozenExempt"] = True
        summary["status"] = "FROZEN_EXEMPT"
        return errs, warns, summary

    if is_builtin_template and not strict_price_date:
        summary["status"] = "TEMPLATE_EXEMPT"
        return errs, warns, summary

    needs_fresh_check = (stage in ("01", "02", None)) or (not is_truly_frozen)
    if not needs_fresh_check:
        summary["frozenExempt"] = True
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
) -> tuple[list[str], list[str], dict, dict | None, str, bool]:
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
        return [f"[BRIEF_MISSING] 未找到单一真相源文档：{brief_path}"], warns, empty_sum, None, "new", False
    text = brief_path.read_text(encoding="utf-8")
    project_mode = parse_project_mode(text)
    if len(text.strip()) < 120:
        errs.append("[BRIEF_TOO_SHORT] COLLECTION_BRIEF.md 内容过短，疑似未填写有效信息")
    if stage and stage in STAGE_BRIEF_ANCHORS:
        for anchor in STAGE_BRIEF_ANCHORS[stage]:
            if anchor not in text:
                errs.append(f"[BRIEF_STAGE_{stage}_ANCHOR_MISSING] 阶段 {stage} 缺少必填字段锚点：{anchor}")

    builtin_tpl = (PACK_DIR / "templates/COLLECTION_BRIEF.md").resolve()
    is_builtin_template = brief_path.resolve() == builtin_tpl
    is_template_mode = (is_builtin_template or allow_template) and (not strict_placeholders)

    if stage == "05":
        gates = load_json(GATES_PATH)
        h_errs, h_warns = check_stage05_hallmark(text, gates, is_template_mode=is_template_mode)
        errs.extend(h_errs)
        warns.extend(h_warns)

    # 1A progressive unfilled-template guard (exempts builtin template unless --strict-placeholders)
    placeholder_hits = find_brief_placeholders(text, stage)
    if placeholder_hits:
        sample_str = ", ".join(f"L{ln}:{tok}" for ln, tok in placeholder_hits[:4])
        if not is_template_mode:
            errs.append(
                f"[BRIEF_UNFILLED_PLACEHOLDER] {brief_path.name} 在当前/前置冻结段存在 {len(placeholder_hits)} 处未填写模板占位符（{sample_str}）"
            )
        else:
            warns.append(
                f"[BRIEF_TEMPLATE_UNFILLED_WARN] {brief_path.name} 含 {len(placeholder_hits)} 处模板占位符（{sample_str}），已按模板模式放行"
            )

    empty_fields = find_brief_empty_required_fields(text, stage)
    if empty_fields:
        sample_f = ", ".join(f"L{ln}:{k}" for ln, k in empty_fields[:4])
        if not is_template_mode:
            errs.append(
                f"[BRIEF_REQUIRED_FIELD_EMPTY] {brief_path.name} 在当前/前置冻结段存在 {len(empty_fields)} 处核心必填缺项/空值（{sample_f}）"
            )
        else:
            warns.append(
                f"[BRIEF_TEMPLATE_UNFILLED_WARN] {brief_path.name} 含 {len(empty_fields)} 处未填核心字段（{sample_f}），已按模板模式放行"
            )

    sku_ok, sku_msg = check_brief_sku_table(text, stage)
    if not sku_ok and sku_msg:
        if not is_template_mode:
            errs.append(f"[BRIEF_SKU_TABLE_EMPTY] {sku_msg}")
        else:
            warns.append(f"[BRIEF_TEMPLATE_UNFILLED_WARN] 模板模式放行：{sku_msg}")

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
    return errs, warns, ev_sum, p_sum, project_mode, is_template_mode


def _infer_product_category(tp: dict, errs: list[str]) -> str:
    raw_cat = tp.get("productCategory")
    if raw_cat is not None and str(raw_cat).strip() != "":
        cat = str(raw_cat).strip().lower()
        if cat not in VALID_PRODUCT_CATEGORIES:
            errs.append(
                f"[PRODUCT_CATEGORY_INVALID] 非法 productCategory：{raw_cat!r}"
                f"（仅支持 {'/'.join(VALID_PRODUCT_CATEGORIES)}）"
            )
            return "ring"
        return cat
    sku_code = str(tp.get("skuCode", "")).upper()
    sku_name = str(tp.get("skuName", ""))
    if re.search(r"(?:^|[-_])(?:RG|RING)(?:$|[-_\d])", sku_code) or "戒" in sku_name:
        return "ring"
    if re.search(r"(?:^|[-_])(?:BR|BRACELET|BANGLE)(?:$|[-_\d])", sku_code) or any(k in sku_name for k in ("手链", "手镯")):
        return "bracelet"
    if re.search(r"(?:^|[-_])(?:ER|EAR)(?:$|[-_\d])", sku_code) or "耳" in sku_name:
        return "earring"
    if re.search(r"(?:^|[-_])(?:PD|PENDANT)(?:$|[-_\d])", sku_code) or "吊坠" in sku_name:
        return "pendant"
    if re.search(r"(?:^|[-_])(?:NK|NECKLACE)(?:$|[-_\d])", sku_code) or "项链" in sku_name:
        return "necklace"
    if re.search(r"(?:^|[-_])(?:BC|BROOCH)(?:$|[-_\d])", sku_code) or "胸针" in sku_name:
        return "brooch"
    return "unknown"


def _infer_wear_class(tp: dict, category: str, errs: list[str]) -> str:
    raw_wc = tp.get("wearClass")
    if raw_wc is not None and str(raw_wc).strip() != "":
        wc = str(raw_wc).strip().lower()
        if wc not in VALID_WEAR_CLASSES:
            errs.append(f"[WEAR_CLASS_INVALID] 非法 wearClass：{raw_wc!r}（仅支持 {'/'.join(VALID_WEAR_CLASSES)}）")
            return "high_impact" if category in ("ring", "bracelet") else "daily"
        return wc
    return "high_impact" if category in ("ring", "bracelet") else "low_impact"


def _parse_wax_setting_text(setting_stage: str) -> bool:
    for clause in re.split(r"[，,；;。/、\n]+", setting_stage or ""):
        cleaned = NEG_WAX_SPAN_RE.sub(" ", clause)
        if POS_WAX_RE.search(cleaned):
            return True
    return False


def _parse_exposed_prong_text(setting_type: str) -> bool:
    has_protective = False
    has_prong = False
    for clause in re.split(r"[，,；;。/、\n]+", setting_type or ""):
        c_prot = NEG_PROTECTIVE_SPAN_RE.sub(" ", clause)
        if POS_PROTECTIVE_RE.search(c_prot):
            has_protective = True
        c_prong = NEG_PRONG_SPAN_RE.sub(" ", clause)
        if POS_PRONG_RE.search(c_prong):
            has_prong = True
    return has_prong and not has_protective


def _positive_finite(val: object, field: str, errs: list[str], code: str = "TECH_PACK_NUMERIC_INVALID") -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        errs.append(f"[{code}] 字段 {field} 无法解析为有限数值：{val!r}")
        return None
    if not math.isfinite(f) or f <= 0.0:
        errs.append(f"[{code}] 字段 {field} 须为有限正数：{val!r}")
        return None
    return f


def _collect_known_part_names(
    tp: dict,
    audit_report_path: Path | None,
    errs: list[str],
) -> set[str]:
    known: set[str] = set()
    if audit_report_path is not None:
        if not audit_report_path.is_file():
            errs.append(f"[AUDIT_REPORT_MISSING] 关联 Blender 审计报告不存在：{audit_report_path}")
        else:
            try:
                adata = load_json(audit_report_path)
            except (OSError, ValueError) as exc:
                errs.append(f"[AUDIT_REPORT_INVALID] 关联 Blender 审计报告解析失败：{exc}")
                adata = {}
            for p_it in (adata.get("parts") or []):
                if isinstance(p_it, dict):
                    nm = str(p_it.get("name") or "").strip()
                    if nm:
                        known.add(nm)
    for key in ("cadParts", "metalParts", "parts"):
        raw_list = tp.get(key)
        if isinstance(raw_list, list):
            for it in raw_list:
                if isinstance(it, str) and it.strip():
                    known.add(it.strip())
                elif isinstance(it, dict):
                    nm = str(it.get("name") or it.get("partName") or it.get("part") or "").strip()
                    if nm:
                        known.add(nm)
    for f_it in (tp.get("findingsAndAssembly") or []):
        if isinstance(f_it, dict):
            p_nm = str(f_it.get("part") or "").strip()
            if p_nm and not re.match(r"^(?:无|N/A|NA|NONE|TBD|TODO)(?:$|[（(])", p_nm, re.IGNORECASE):
                known.add(p_nm)
    return known


def _validate_bench_tests(
    tp: dict,
    valid_ids: set[str],
    errs: list[str],
    as_of_date: str | None = None,
    known_parts: set[str] | None = None,
    production_approval: bool = False,
) -> tuple[bool, bool, str, set[tuple[str, str, str, str]], set[tuple[str, str, str, str]], set[str]]:
    """Validate structured benchTests[] bindings by 4-tuple (skuCode, revision, partName, processId),
    verify partName existence against known parts, and forbid any BENCH_PENDING/REVIEW_ONLY pass-through.
    """
    sku_code = str(tp.get("skuCode", "")).strip()
    revision = str(tp.get("version", "")).strip()
    ref_day = date.fromisoformat(as_of_date) if as_of_date else date.today()
    raw_bt = tp.get("benchTests")
    parts_set = known_parts or set()

    has_pending_or_review = False
    has_approved = False
    approved_tuples: set[tuple[str, str, str, str]] = set()
    pending_tuples: set[tuple[str, str, str, str]] = set()
    approved_processes: set[str] = set()
    seen_states: set[str] = set()

    if raw_bt is not None:
        if not isinstance(raw_bt, list):
            errs.append("[BENCH_RECORD_INVALID] FACTORY_TECH_PACK.json 的 benchTests 必须为数组")
        else:
            if production_approval and len(raw_bt) > 0 and not parts_set:
                errs.append(
                    "[BENCH_PART_LIST_MISSING] 生产终签核验 benchTests 时须在起版单声明 cadParts/parts/findingsAndAssembly "
                    "或传入 --audit-report 以验证 partName 真实存在"
                )
            for idx, rec in enumerate(raw_bt, 1):
                if not isinstance(rec, dict):
                    errs.append(f"[BENCH_RECORD_INVALID] benchTests[{idx}] 必须为对象")
                    continue
                status = str(rec.get("status", "")).strip().upper()
                if status not in VALID_BENCH_STATUSES:
                    errs.append(
                        f"[BENCH_RECORD_INVALID] benchTests[{idx}] 状态非法：{status!r}"
                        f"（仅支持 {'/'.join(VALID_BENCH_STATUSES)}）"
                    )
                    continue
                seen_states.add(status)
                rec_sku = str(rec.get("skuCode", "")).strip()
                rec_rev = str(rec.get("revision", "")).strip()
                rec_part = str(rec.get("partName", "")).strip()
                rec_proc = str(rec.get("processId", "")).strip()
                if sku_code and rec_sku and rec_sku != sku_code:
                    errs.append(
                        f"[BENCH_RECORD_INVALID] benchTests[{idx}] skuCode={rec_sku} 与起版单 {sku_code} 不一致"
                    )
                if revision and rec_rev and rec_rev != revision:
                    errs.append(
                        f"[BENCH_RECORD_INVALID] benchTests[{idx}] revision={rec_rev} 与起版单版本 {revision} 不一致"
                    )
                if rec_proc and not is_valid_evidence_ref(rec_proc, valid_ids):
                    errs.append(f"[BENCH_RECORD_INVALID] benchTests[{idx}] 引用未知工艺 processId={rec_proc}")
                if parts_set and rec_part and rec_part not in parts_set:
                    errs.append(
                        f"[BENCH_PART_NOT_FOUND] benchTests[{idx}] 部件 partName={rec_part!r} 不在真实部件清单中"
                        f"（已知部件：{', '.join(sorted(parts_set)[:8])}）"
                    )

                quad = (rec_sku, rec_rev, rec_part, rec_proc)
                if status in ("REVIEW_ONLY", "BENCH_PENDING"):
                    has_pending_or_review = True
                    pending_tuples.add(quad)
                elif status == "BENCH_APPROVED":
                    bench_id = str(rec.get("benchId", "")).strip()
                    signed_by = str(rec.get("signedBy", "")).strip()
                    signed_date_raw = str(rec.get("signedDate", "")).strip()
                    bad_parts: list[str] = []
                    if not BENCH_ID_RE.match(bench_id):
                        bad_parts.append(f"benchId 非法({bench_id or '空'})")
                    if not rec_sku or (sku_code and rec_sku != sku_code):
                        bad_parts.append("缺少匹配 skuCode")
                    if not rec_rev or (revision and rec_rev != revision):
                        bad_parts.append("缺少匹配 revision")
                    if not rec_part or CONFLICT_SIGNOFF_PLACEHOLDER_RE.search(rec_part):
                        bad_parts.append("缺少有效 partName")
                    elif parts_set and rec_part not in parts_set:
                        bad_parts.append(f"部件 {rec_part} 未在真实部件清单中")
                    if not rec_proc:
                        bad_parts.append("缺少 processId")
                    if not signed_by or CONFLICT_SIGNOFF_PLACEHOLDER_RE.search(signed_by):
                        bad_parts.append("缺少有效 signedBy")
                    if not signed_date_raw or "YYYY-MM-DD" in signed_date_raw:
                        bad_parts.append("缺少真实 signedDate")
                    else:
                        try:
                            sd = date.fromisoformat(signed_date_raw)
                            if sd > ref_day:
                                bad_parts.append(f"signedDate {signed_date_raw} 晚于评估日")
                        except ValueError:
                            bad_parts.append(f"signedDate 格式非法({signed_date_raw})")
                    if bad_parts:
                        errs.append(
                            f"[BENCH_RECORD_INVALID] benchTests[{idx}] 声明 BENCH_APPROVED 但凭据无效：{'；'.join(bad_parts)}"
                        )
                    else:
                        has_approved = True
                        approved_tuples.add(quad)
                        approved_processes.add(rec_proc)

    # Reject placeholder legacy benchTestSignoff strings; production mode requires structured 4-tuple approval
    legacy_signoff = tp.get("benchTestSignoff")
    if legacy_signoff is not None and str(legacy_signoff).strip() != "":
        ls = str(legacy_signoff).strip()
        if CONFLICT_SIGNOFF_PLACEHOLDER_RE.search(ls):
            errs.append(f"[BENCH_RECORD_INVALID] benchTestSignoff 含占位/未定内容：{ls!r}")
        elif not raw_bt and not production_approval:
            has_approved = True

    raw_bt_status = str(tp.get("benchTestStatus", "")).strip().upper()
    if raw_bt_status in ("REVIEW_ONLY", "BENCH_PENDING", "UNVERIFIED_NEEDS_BENCH_TEST"):
        has_pending_or_review = True
        seen_states.add("REVIEW_ONLY" if raw_bt_status == "UNVERIFIED_NEEDS_BENCH_TEST" else raw_bt_status)

    if has_approved and not has_pending_or_review:
        state_lbl = "BENCH_APPROVED"
    elif "BENCH_PENDING" in seen_states:
        state_lbl = "BENCH_PENDING"
    elif has_pending_or_review:
        state_lbl = "REVIEW_ONLY"
    else:
        state_lbl = "NONE"
    return has_pending_or_review, has_approved, state_lbl, approved_tuples, pending_tuples, approved_processes


def check_tech_pack_engineering(
    tp_path: Path,
    require_refs: bool,
    valid_ids: set[str],
    bench_ids: set[str],
    override_ids: set[str],
    production_approval: bool = False,
    as_of_date: str | None = None,
    audit_report_path: Path | None = None,
) -> tuple[list[str], list[str], dict, dict | None]:
    errs: list[str] = []
    warns: list[str] = []
    empty_sum = {
        "foundRefs": [],
        "unknownRefs": [],
        "benchTestRequired": False,
        "benchTestTagged": False,
        "benchTestSigned": False,
        "benchApprovalState": "NOT_REQUIRED",
    }
    if not tp_path.is_file():
        return [f"[TECH_PACK_MISSING] 未找到起版参数单：{tp_path}"], warns, empty_sum, None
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

    known_parts = _collect_known_part_names(tp, audit_report_path, errs)
    bt_pending_or_review, bt_approved, bt_state, approved_tuples, pending_tuples, approved_procs = _validate_bench_tests(
        tp,
        valid_ids,
        errs,
        as_of_date=as_of_date,
        known_parts=known_parts,
        production_approval=production_approval,
    )
    has_bench_tag = (
        BENCH_TEST_TAG in raw_text
        or bt_pending_or_review
        or str(tp.get("benchTestStatus", "")).strip() == "UNVERIFIED_NEEDS_BENCH_TEST"
    )
    has_legacy_ref_sign = any(r.startswith("BENCH:") for r in valid_found)
    has_bench_sign = (bt_approved and not bt_pending_or_review) or (
        has_legacy_ref_sign and not tp.get("benchTests") and not production_approval
    )
    has_electroform_override = "GOLD-ELECTROFORM-3D5D" in valid_found and "GOLD-ELECTROFORM-3D5D" in override_ids

    dims = tp.get("dimensionsMm") or {}
    min_wall = dims.get("minWallThickness")
    min_wall_lim = float(limits["minWallThicknessMm"])
    min_hollow_lim = float(limits.get("minFiligreeWallMm", 0.65))
    min_decor_lim = float(limits.get("minFiligreeDecorWallMm", 0.15))
    extreme_wall = False
    if min_wall is None:
        errs.append(f"[MIN_WALL_VIOLATION] 最小壁厚缺失，低于硬门禁 {min_wall_lim}mm")
    else:
        min_wall_f = _positive_finite(min_wall, "dimensionsMm.minWallThickness", errs, "MIN_WALL_VIOLATION")
        if min_wall_f is not None and min_wall_f + 1e-4 < min_wall_lim:
            if has_electroform_override and min_wall_f + 1e-4 >= min_decor_lim:
                extreme_wall = True
            else:
                errs.append(
                    f"[MIN_WALL_VIOLATION] 最小壁厚 {min_wall}mm 低于硬门禁 {min_wall_lim}mm"
                )

    # Align 3-tier wall thicknesses when structured wallThicknessByTierMm is declared
    tier_walls = dims.get("wallThicknessByTierMm")
    if isinstance(tier_walls, dict):
        sw_tier = tier_walls.get("structural")
        if sw_tier is not None:
            swf = _positive_finite(sw_tier, "dimensionsMm.wallThicknessByTierMm.structural", errs, "MIN_WALL_VIOLATION")
            if swf is not None and swf + 1e-4 < min_wall_lim:
                if has_electroform_override and swf + 1e-4 >= min_decor_lim:
                    extreme_wall = True
                else:
                    errs.append(f"[MIN_WALL_VIOLATION] 承力层壁厚 {sw_tier}mm < {min_wall_lim}mm")
        hw_tier = tier_walls.get("hollow_skeleton")
        if hw_tier is not None:
            hwf = _positive_finite(hw_tier, "dimensionsMm.wallThicknessByTierMm.hollow_skeleton", errs, "HOLLOW_SKELETON_WALL_TOO_THIN")
            if hwf is not None and hwf + 1e-4 < min_hollow_lim:
                errs.append(f"[HOLLOW_SKELETON_WALL_TOO_THIN] 镂空骨架层壁厚 {hw_tier}mm < {min_hollow_lim}mm")
        dw_tier = tier_walls.get("filigree_decor")
        if dw_tier is not None:
            dwf = _positive_finite(dw_tier, "dimensionsMm.wallThicknessByTierMm.filigree_decor", errs, "FILIGREE_WALL_TOO_THIN")
            if dwf is not None and dwf + 1e-4 < min_decor_lim:
                errs.append(f"[FILIGREE_WALL_TOO_THIN] 细金丝/微装饰层壁厚 {dw_tier}mm < {min_decor_lim}mm")

    category = _infer_product_category(tp, errs)
    wear_class = _infer_wear_class(tp, category, errs)
    is_high_impact = category in ("ring", "bracelet") or wear_class == "high_impact"

    # Production stage mandatory structural fields by productCategory (P0-R07)
    if production_approval:
        if category == "unknown":
            errs.append(
                "[PRODUCTION_CATEGORY_REQUIRED] 生产终签阶段必须声明合法 productCategory"
                f"（可选 {'/'.join(VALID_PRODUCT_CATEGORIES)}）"
            )
        overall_lwh = dims.get("overallLWH")
        if not isinstance(overall_lwh, list) or len(overall_lwh) != 3:
            errs.append("[PRODUCTION_REQUIRED_FIELD_MISSING] 生产终签阶段缺少 dimensionsMm.overallLWH 三维毫米值")
        else:
            for d_idx, dv in enumerate(overall_lwh):
                _positive_finite(dv, f"dimensionsMm.overallLWH[{d_idx}]", errs, "PRODUCTION_REQUIRED_FIELD_MISSING")
        if dims.get("filletRadiusMm") is None:
            errs.append("[PRODUCTION_REQUIRED_FIELD_MISSING] 生产终签阶段缺少必填倒角半径 dimensionsMm.filletRadiusMm")
        if category == "ring":
            for req_f, lbl_f in (
                ("shankWidthBottom", "戒臂底宽"),
                ("shankThicknessBottom", "戒臂底厚"),
                ("crownHeight", "冠高"),
            ):
                if dims.get(req_f) is None:
                    errs.append(
                        f"[PRODUCTION_REQUIRED_FIELD_MISSING] 戒指生产终签缺少必填结构字段 dimensionsMm.{req_f}（{lbl_f}）"
                    )
        elif category == "earring":
            raw_ew_req = dims.get("singlePieceWeightG")
            if raw_ew_req is None:
                raw_ew_req = (tp.get("weightAndVolume") or {}).get("estimatedNetWeightG")
            if raw_ew_req is None:
                errs.append("[PRODUCTION_REQUIRED_FIELD_MISSING] 耳饰生产终签缺少必填单只重 singlePieceWeightG / estimatedNetWeightG")
            backing_req = str(dims.get("earringBacking", tp.get("earringBacking", ""))).strip()
            if not backing_req and not bool(dims.get("hasLargeClutchOrClip", False)):
                errs.append("[PRODUCTION_REQUIRED_FIELD_MISSING] 耳饰生产终签缺少必填耳堵/耳夹结构说明 earringBacking")
        elif category == "pendant":
            for req_f, lbl_f in (
                ("bailInnerDiameterMm", "过链孔内径"),
                ("chainClaspMaxMm", "链尾扣最大外径"),
            ):
                if dims.get(req_f) is None:
                    errs.append(
                        f"[PRODUCTION_REQUIRED_FIELD_MISSING] 吊坠生产终签缺少必填结构字段 dimensionsMm.{req_f}（{lbl_f}）"
                    )

    # Universal fillet radius check (>= 0.20mm)
    min_fillet = float(limits.get("minFilletRadiusMm", 0.20))
    if "filletRadiusMm" in dims and dims.get("filletRadiusMm") is not None:
        fr = _positive_finite(dims.get("filletRadiusMm"), "dimensionsMm.filletRadiusMm", errs, "FILLET_RADIUS_TOO_SMALL")
        if fr is not None and fr + 1e-4 < min_fillet:
            errs.append(f"[FILLET_RADIUS_TOO_SMALL] 贴肤/镂空倒角半径 {fr}mm < 硬门禁 {min_fillet}mm")

    # Ring ergonomic checks
    if category == "ring":
        sw = dims.get("shankWidthBottom")
        st = dims.get("shankThicknessBottom")
        ch = dims.get("crownHeight")
        if sw is not None:
            swf = _positive_finite(sw, "dimensionsMm.shankWidthBottom", errs, "RING_SHANK_WIDTH")
            if swf is not None and swf + 1e-4 < float(limits["minRingShankWidthBottomMm"]):
                errs.append(f"[RING_SHANK_WIDTH] 戒臂底宽 {sw}mm < {limits['minRingShankWidthBottomMm']}mm")
        if st is not None:
            stf = _positive_finite(st, "dimensionsMm.shankThicknessBottom", errs, "RING_SHANK_THICKNESS")
            if stf is not None and stf + 1e-4 < float(limits["minRingShankThicknessBottomMm"]):
                errs.append(f"[RING_SHANK_THICKNESS] 戒臂底厚 {st}mm < {limits['minRingShankThicknessBottomMm']}mm")
        if ch is not None:
            chf = _positive_finite(ch, "dimensionsMm.crownHeight", errs, "RING_CROWN_HEIGHT_EXCEEDED")
            max_ch = float(limits.get("maxDailyRingCrownHeightMm", 7.50))
            if chf is not None and chf - 1e-4 > max_ch:
                if wear_class in ("high_impact", "daily"):
                    errs.append(f"[RING_CROWN_HEIGHT_EXCEEDED] 日常/高磕碰戒指冠高 {ch}mm > 上限 {max_ch}mm（易勾挂磕碰）")
                else:
                    warns.append(f"[RING_CROWN_HEIGHT_WARN] 低磕碰礼服戒冠高 {ch}mm > 日常建议 {max_ch}mm，请确认佩戴场景")
        if dims.get("comfortFitInnerArc") is False:
            warns.append("[RING_COMFORT_FIT_WARN] 戒指未启用内壁贴肤微弧（comfortFitInnerArc=false），建议确认佩戴舒适度")

    # Earring ergonomic checks (<= 4.5g daily warn; > 6.0g requires large disc clutch or clip-on)
    if category == "earring":
        max_ear_w = float(limits.get("maxDailySingleEarringWeightG", 4.50))
        raw_ear_w = dims.get("singlePieceWeightG")
        if raw_ear_w is None:
            raw_ear_w = (tp.get("weightAndVolume") or {}).get("estimatedNetWeightG")
        if raw_ear_w is not None:
            ew = _positive_finite(raw_ear_w, "singlePieceWeightG", errs, "EARRING_WEIGHT_INVALID")
            backing = str(dims.get("earringBacking", tp.get("earringBacking", ""))).strip().lower()
            has_support = backing in ("large_disc_clutch", "clip_on") or bool(dims.get("hasLargeClutchOrClip", False))
            if ew is not None:
                if ew > 6.0 and not has_support:
                    errs.append(
                        f"[EARRING_WEIGHT_SUPPORT_REQUIRED] 耳饰单只重 {ew:.2f}g > 6.00g，"
                        "必须配置大飞碟耳堵（earringBacking=large_disc_clutch）或改耳夹（clip_on）"
                    )
                elif ew > max_ear_w:
                    warns.append(
                        f"[EARRING_WEIGHT_WARN] 耳饰单只重 {ew:.2f}g 超过日常舒适上限 {max_ear_w:.2f}g，请确认耳垂承重"
                    )
        if dims.get("earPostDiameterMm") is not None:
            epd = _positive_finite(dims.get("earPostDiameterMm"), "dimensionsMm.earPostDiameterMm", errs)
            if epd is not None and not (0.75 - 1e-4 <= epd <= 0.85 + 1e-4):
                warns.append(f"[EARRING_POST_SPEC_WARN] 耳针直径 {epd}mm 超出推荐区间 0.75–0.85mm")
        if dims.get("earPostLengthMm") is not None:
            epl = _positive_finite(dims.get("earPostLengthMm"), "dimensionsMm.earPostLengthMm", errs)
            if epl is not None and not (9.5 - 1e-4 <= epl <= 11.0 + 1e-4):
                warns.append(f"[EARRING_POST_SPEC_WARN] 耳针有效长 {epl}mm 超出推荐区间 9.5–11.0mm")

    # Pendant bail clearance check (>= chainClaspMaxMm + 0.60mm)
    if category == "pendant":
        bail_raw = dims.get("bailInnerDiameterMm")
        clasp_raw = dims.get("chainClaspMaxMm")
        if bail_raw is not None and clasp_raw is not None:
            bail_d = _positive_finite(bail_raw, "dimensionsMm.bailInnerDiameterMm", errs, "PENDANT_BAIL_CLEARANCE_VIOLATION")
            clasp_d = _positive_finite(clasp_raw, "dimensionsMm.chainClaspMaxMm", errs, "PENDANT_BAIL_CLEARANCE_VIOLATION")
            min_bail_cl = float(limits.get("minPendantBailClearanceMm", 0.60))
            if bail_d is not None and clasp_d is not None and bail_d + 1e-4 < clasp_d + min_bail_cl:
                errs.append(
                    f"[PENDANT_BAIL_CLEARANCE_VIOLATION] 吊坠过链孔内径 {bail_d:.2f}mm 低于链尾扣+余量门禁"
                    f"（{clasp_d:.2f}+{min_bail_cl:.2f}={clasp_d + min_bail_cl:.2f}mm）"
                )

    gem_db = materials.get("gemstones", {})
    min_main_prong = float(limits.get("minMainProngDiameterMm", 0.80))
    min_pave_prong = float(limits.get("minPaveProngDiameterMm", 0.55))
    extreme_pave = False
    for idx, gem in enumerate(tp.get("gemstoneTable") or [], 1):
        gkey = gem.get("speciesKey")
        role = str(gem.get("role", ""))
        setting_type = str(gem.get("settingType", ""))
        setting_stage = str(gem.get("settingStage", ""))
        mohs = gem.get("mohsHardness")
        heat_sensitive = bool(gem.get("heatSensitive", False))

        # Structured settingMethod & settingStageCode first; negation-aware text fallback for legacy files
        raw_sm = gem.get("settingMethod")
        text_exposed_prong = _parse_exposed_prong_text(setting_type)
        if raw_sm is not None and str(raw_sm).strip() != "":
            sm = str(raw_sm).strip().lower()
            if sm not in VALID_SETTING_METHODS:
                errs.append(f"[GEM_SETTING_METHOD_INVALID] 宝石#{idx} 非法 settingMethod：{raw_sm!r}")
                is_exposed_prong = text_exposed_prong
            else:
                struct_exposed = sm in ("prong", "pave")
                if setting_type and (struct_exposed != text_exposed_prong):
                    warns.append(
                        f"[SETTING_FIELD_TEXT_CONFLICT_WARN] 宝石#{idx} 结构化 settingMethod={sm} 与描述「{setting_type}」冲突"
                    )
                is_exposed_prong = struct_exposed or text_exposed_prong
        else:
            sm = ""
            is_exposed_prong = text_exposed_prong

        raw_sc = gem.get("settingStageCode")
        text_wax_setting = _parse_wax_setting_text(setting_stage)
        if raw_sc is not None and str(raw_sc).strip() != "":
            sc = str(raw_sc).strip().lower()
            if sc not in VALID_SETTING_STAGE_CODES:
                errs.append(f"[GEM_SETTING_STAGE_INVALID] 宝石#{idx} 非法 settingStageCode：{raw_sc!r}")
                is_wax_setting = text_wax_setting
            else:
                struct_wax = sc == "wax_set"
                if setting_stage and (struct_wax != text_wax_setting):
                    warns.append(
                        f"[SETTING_FIELD_TEXT_CONFLICT_WARN] 宝石#{idx} 结构化 settingStageCode={sc} 与描述「{setting_stage}」冲突"
                    )
                is_wax_setting = struct_wax or text_wax_setting
        else:
            is_wax_setting = text_wax_setting

        size_val = parse_first_float(gem.get("sizeMm"))
        if size_val is not None and size_val < 0.80:
            extreme_pave = True

        # Prong diameter numeric check
        raw_pd = gem.get("prongDiameterMm")
        if raw_pd is None and production_approval and (sm == "prong" or is_exposed_prong):
            errs.append(
                f"[PRODUCTION_REQUIRED_FIELD_MISSING] 生产终签阶段爪镶宝石#{idx} 缺少必填爪径 prongDiameterMm"
            )
        if raw_pd is not None:
            pd_f = _positive_finite(raw_pd, f"gemstoneTable[{idx}].prongDiameterMm", errs, "MAIN_PRONG_TOO_THIN")
            if pd_f is not None:
                if "主石" in role and sm != "pave":
                    if pd_f + 1e-4 < min_main_prong:
                        errs.append(f"[MAIN_PRONG_TOO_THIN] 宝石#{idx} 主石爪径 {pd_f}mm < 硬门禁 {min_main_prong}mm")
                elif pd_f + 1e-4 < min_pave_prong:
                    extreme_pave = True

        if gkey and gkey in gem_db:
            ref = gem_db[gkey]
            mohs = ref["mohs"] if mohs is None else mohs
            heat_sensitive = heat_sensitive or bool(ref["heatSensitive"])
            if not ref.get("waxSettingAllowed", True) and is_wax_setting:
                errs.append(f"[GEM_HEAT_VIOLATION] 宝石#{idx}({ref['label']}) 严禁蜡镶或高温焊烧：{setting_stage or raw_sc}")
            if is_high_impact and not ref.get("exposedProngRingAllowed", True) and is_exposed_prong:
                errs.append(
                    f"[GEM_MOHS_SETTING_VIOLATION] 高磕碰品类({category})宝石#{idx}({ref['label']}, 莫氏 {mohs}) "
                    f"严禁露边高爪镶（{setting_type or sm}），须改包镶或护边"
                )
        else:
            if heat_sensitive and is_wax_setting:
                errs.append(f"[GEM_HEAT_VIOLATION] 热敏宝石#{idx} 严禁蜡镶或高温焊烧")
            if is_high_impact and mohs is not None and float(mohs) < 7.0 and is_exposed_prong:
                errs.append(f"[GEM_MOHS_SETTING_VIOLATION] 高磕碰品类({category})软宝石#{idx}(莫氏 {mohs}<7.0) 严禁露边高爪镶")

    bench_ref_hits = [r for r in valid_found if r in bench_ids]
    required_extreme_procs: set[str] = set(bench_ref_hits)
    if extreme_pave:
        required_extreme_procs.add("PAVE-TIER-L1-EXTREME")
    if extreme_wall:
        required_extreme_procs.add("GOLD-ELECTROFORM-3D5D")
    bench_required = extreme_pave or extreme_wall or bool(bench_ref_hits)

    if extreme_pave and ("PAVE-TIER-L1-EXTREME" not in valid_found and not has_bench_sign):
        errs.append(
            "[EVIDENCE_REF_MISSING_FOR_EXTREME] 起版单含 <0.80mm 极限微镶厘石或 <0.55mm 微钉，必须在 evidenceRefs "
            "中具名引用 PAVE-TIER-L1-EXTREME 或已完成试版的 BENCH:<单号>"
        )
    if bench_required:
        if not (has_bench_tag or has_bench_sign):
            errs.append(
                f"[BENCH_TEST_TAG_MISSING] 起版单涉及极限或待试版工艺，缺少 {BENCH_TEST_TAG} 标注或 BENCH:<单号> 签字"
            )
        elif production_approval:
            # Production / factory signoff strictly requires 4-tuple BENCH_APPROVED covering all processes & zero pending parts
            procs_covered = (not required_extreme_procs) or required_extreme_procs.issubset(approved_procs)
            if not bt_approved or bt_pending_or_review or len(pending_tuples) > 0 or not approved_tuples or not procs_covered:
                missing_p = sorted(required_extreme_procs - approved_procs)
                pending_parts = sorted({q[2] or q[3] or "UNKNOWN" for q in pending_tuples})
                extra_msg = []
                if pending_parts:
                    extra_msg.append(f"仍有未批部件处于 BENCH_PENDING/REVIEW_ONLY：{', '.join(pending_parts)}")
                if missing_p:
                    extra_msg.append(f"缺少已签字四元组 BENCH_APPROVED 覆盖工艺：{', '.join(missing_p)}")
                elif not approved_tuples:
                    extra_msg.append("缺少结构化四元组 (skuCode, revision, partName, processId) BENCH_APPROVED 签字")
                errs.append(
                    "[BENCH_APPROVAL_REQUIRED_FOR_PRODUCTION] 量产批准/工厂发单模式禁止未批试版工艺放行"
                    f"（当前状态：{bt_state}；{'；'.join(extra_msg) or '存在待试版项'}）"
                )
        elif not bt_approved and has_bench_tag:
            warns.append(
                f"[BENCH_STATUS_NOT_PRODUCTION_READY_WARN] 起版单极限工艺当前仅处设计评审/待试版态（{bt_state}），"
                "阶段 03 评审放行，量产发单（--production-approval / 阶段 04 终签）前须补齐 BENCH_APPROVED 签字"
            )
    elif production_approval and (bt_pending_or_review or len(pending_tuples) > 0):
        pending_parts = sorted({q[2] or q[3] or "UNKNOWN" for q in pending_tuples})
        errs.append(
            "[BENCH_APPROVAL_REQUIRED_FOR_PRODUCTION] 量产批准/工厂发单模式存在未结项试版部件"
            f"（{', '.join(pending_parts) or bt_state}），严禁放行"
        )

    if require_refs and not valid_found:
        errs.append("[EVIDENCE_REF_MISSING] 开启 --require-evidence-refs 时，起版单必须提供有效 evidenceRefs")

    final_bench_state = "NOT_REQUIRED"
    if bench_required or bt_pending_or_review or bt_approved:
        final_bench_state = (
            "BENCH_APPROVED"
            if (bt_approved and not bt_pending_or_review and len(pending_tuples) == 0)
            else (bt_state if bt_state != "NONE" else ("REVIEW_ONLY" if has_bench_tag else "MISSING"))
        )

    summary = {
        "foundRefs": valid_found,
        "unknownRefs": unknown,
        "benchTestRequired": bench_required,
        "benchTestTagged": has_bench_tag,
        "benchTestSigned": has_bench_sign,
        "benchApprovalState": final_bench_state,
        "productCategory": category,
        "wearClass": wear_class,
    }
    return errs, warns, summary, tp


def _normalize_compliance_views(raw_line: str) -> tuple[str, str]:
    """Return (nfkc_clean, cjk_compact) to catch zero-width and intra-CJK-space evasion."""
    norm = ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", raw_line))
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


def _scan_ad_compliance_line(
    raw_line: str,
    loc_label: str,
    gates: dict,
    copy_context: str,
) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    exempt_cfg = gates.get("advertisingExemptionPatterns") or {}
    promo_pat = exempt_cfg.get("legitimatePromo", "")
    norm_line, compact_line = _normalize_compliance_views(raw_line)

    # Check unresolved [NEED_UNLOCK] tags by context
    for m_nu in NEED_UNLOCK_RE.finditer(norm_line):
        if copy_context == "public_copy":
            errs.append(
                f"[PUBLIC_COPY_UNRESOLVED_CLAIM] {loc_label} 正式对外文案残留未解锁声明标签：{m_nu.group(0)}"
            )
        else:
            warns.append(
                f"[INTERNAL_COPY_UNRESOLVED_CLAIM_WARN] {loc_label} 内部/调研文案含待解锁声明标签：{m_nu.group(0)}"
            )

    # Evaluate context independently per clause & match position BEFORE merging alerts/errors (P0-R13)
    emitted_err_keys: set[tuple[str, str]] = set()
    emitted_meta_warn_keys: set[tuple[str, str]] = set()
    terms_sorted = sorted(gates.get("advertisingForbiddenTerms", []), key=len, reverse=True)
    patterns = gates.get("advertisingForbiddenPatterns", [])

    for view_text in (norm_line, compact_line):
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
                        if copy_context == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] {loc_label} 含元合规拒绝表述（命中字面「{t_norm}」），"
                                "未误杀但建议对外文案删除字面违禁词以防平台机审误判"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM] {loc_label} 命中中国广告法/珠宝合规违禁词：{t_norm}")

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
                    # Legitimate promo exemption for non-disparaging flash sale phrasing
                    if promo_pat and "秒杀" in matched_txt and re.search(promo_pat, clause) and not re.search(
                        r"秒杀[^，。；\n]{0,6}(?:竞品|大牌|同行|友商|专柜|一线|老牌|其他品牌|传统品牌)", clause
                    ):
                        continue
                    if _is_meta_compliance_context(clause, m.start(), m.end(), exempt_cfg):
                        if copy_context == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] {loc_label} 含元合规拒绝表述（命中「{matched_txt}」），"
                                "未误杀但建议对外文案规避字面触发平台机审"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM:{cat}] {loc_label} 命中{label}：{matched_txt}")

    for pat_str in gates.get("aiTellPatterns", []):
        if re.search(pat_str, norm_line):
            warns.append(f"[AI_TELL_DETECTED] {loc_label} 疑似命中 AI 模板句式（模式：{pat_str}）")
    return errs, warns


def check_marketing_copy(
    copy_path: Path,
    copy_context: str = "public_copy",
) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    if not copy_path.is_file():
        return [f"[COPY_FILE_MISSING] 未找到待检文案文件：{copy_path}"], warns

    gates = load_json(GATES_PATH)
    text = copy_path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), 1):
        l_errs, l_warns = _scan_ad_compliance_line(line, f"第 {lineno} 行", gates, copy_context=copy_context)
        errs.extend(l_errs)
        warns.extend(l_warns)
    return errs, warns


def check_handoff(
    handoff_path: Path,
    allow_template: bool = False,
    strict_placeholders: bool = False,
) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    if not handoff_path.is_file():
        return [f"[HANDOFF_MISSING] 未找到交接卡：{handoff_path}"], warns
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

    builtin_ho = (PACK_DIR / "templates/HANDOFF.md").resolve()
    is_builtin_handoff_template = handoff_path.resolve() == builtin_ho
    is_template_mode = (is_builtin_handoff_template or allow_template) and (not strict_placeholders)

    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(lines, 1):
        cleaned = SAFE_RUNTIME_TAG_RE.sub(" ", line)
        m_hit = HANDOFF_UNFILLED_RE.search(cleaned)
        if m_hit:
            hits.append((lineno, m_hit.group(0).strip()))
    if hits:
        sample = ", ".join(f"L{ln}:{tok}" for ln, tok in hits[:4])
        if not is_template_mode:
            errs.append(
                f"[HANDOFF_UNFILLED_PLACEHOLDER] {handoff_path.name} 存在 {len(hits)} 处未填写模板占位符（{sample}）"
            )
        else:
            warns.append(
                f"[HANDOFF_TEMPLATE_UNFILLED_WARN] {handoff_path.name} 含 {len(hits)} 处模板占位符（{sample}），已按模板模式放行"
            )
    return errs, warns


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
    if part.get("benchApprovalState") and part["benchApprovalState"] != "NOT_REQUIRED":
        acc["benchApprovalState"] = part["benchApprovalState"]
    if part.get("extremeNumericHits"):
        acc.setdefault("extremeNumericHits", []).extend(part["extremeNumericHits"])



def require_fields(record, names, code):
    for key in names.split():
        if not str(record.get(key) or "").strip() or record[key] in ("TBD", "待签", "[UNKNOWN]"):
            raise ValueError(f"{code}:{key}")


def validate_stage(stage, row, today):
    require_fields(row, "author reviewer signedDate revision evidenceSha256", "SIGNATURE")
    if row["author"] == row["reviewer"] or date.fromisoformat(row["signedDate"]) > today:
        raise ValueError("SELF_OR_FUTURE_SIGN")
    if stage in ("01", "02", "startup"):
        quotes = row["quotes"]
        if set(quotes) != {"raw", "retail", "craft"}:
            raise ValueError("PRICE_SOURCES")
        for item in quotes.values():
            require_fields(item, "source unit currency sampledOn", "PRICE")
            if date.fromisoformat(item["sampledOn"]) != today:
                raise ValueError("PRICE_STALE")
        trade = date.fromisoformat(quotes["raw"]["tradeDate"])
        closed = {date.fromisoformat(x) for x in row.get("closedDays",[])}
        if trade > today or (today - trade).days > 7 or trade in closed or (trade != today and (
                not row.get("calendarEvidence") or any(date.fromordinal(day) not in closed
                for day in range(trade.toordinal()+1,today.toordinal()+1)))):
            raise ValueError("TRADE_DAY")
    if stage in ("01", "03"):
        require_fields(row["search"], "database region classification date query results similarity decision screenshotSha256 reviewer", "SEARCH")
    if stage == "01":
        if len({x["id"] for x in row["competitors"]}) < 5 or len({x["id"] for x in row["competitors"]}) != len(row["competitors"]):
            raise ValueError("COMPETITOR_COUNT")
        for x in row["competitors"]:
            require_fields(x, "id alloy weight stone price channel date imageSha256", "COMPETITOR")
    elif stage == "02":
        require_fields(row, "moq breakEven reuse schedule sizes antiPatterns scenarios", "PLANNING")
        if (len(row["antiPatterns"]) != 6 or {x["id"] for x in row["antiPatterns"]} != set(range(1,7))
                or any(x.get("decision") != "PASS" or not x.get("evidence") or x.get("reviewer") != row["reviewer"]
                       for x in row["antiPatterns"])):
            raise ValueError("ANTI_PATTERNS")
        if set(row["scenarios"]) != {"0.85", "1", "1.15"}:
            raise ValueError("SCENARIOS")
        for factor, case in row["scenarios"].items():
            if not math.isclose(case["rawPrice"], row["basePrice"] * float(factor)) or not 0 <= case["returnRate"] <= 1:
                raise ValueError("SCENARIO_PRICE")
        for item in row["sizes"]:
            require_fields(item, "sizeMm unit netG", "SIZE")
            if any(not isinstance(item.get(k),(int,float)) or item[k]<0 for k in ("craftCost","retailFee","polishLoss","castLoss")):
                raise ValueError("SIZE_COST")
            if not math.isclose(item["grossG"] * (1 - item["polishLoss"]), item["netG"]) or not math.isclose(item["grossG"] * (1 + item["castLoss"]), item["inputG"]):
                raise ValueError("LOSS_MISMATCH")
    elif stage == "03":
        require_fields(row, "approved3A approved3B stoneCountEvidence drawingMm checklist", "DESIGN")
        if row["approved3A"] != row["parent3B"] or row["approved3A"] == row["approved3B"]:
            raise ValueError("DESIGN_REVISION")
    elif stage == "04":
        require_fields(row, "whiteModelReview geometryAudit metalOnlyEvidence scaleMm factoryBoundary", "ENGINEERING")
        if row["variant"] == "v2_sample_return":
            require_fields(row, "sampleT08 benchApproval factoryApproval", "SAMPLE")
        elif row["variant"] != "v1_pre_mold" or row.get("productionApproval") is not False:
            raise ValueError("PRE_MOLD_ONLY")
    elif stage == "05":
        require_fields(row, "specSha256 dimensions printApproval", "PACKAGING")
        if row["revision"] != row["specRevision"] or row["cost"] != row["budgetPackagingCost"]:
            raise ValueError("PACKAGING_REVISION")
    elif stage == "06":
        require_fields(row, "channels claims", "MARKETING")
        for claim in row["claims"]:
            require_fields(claim, "channel proof approvedBy", "CLAIM")
        if set(row["channels"]) != {c["channel"] for c in row["claims"]}:
            raise ValueError("CHANNEL_COVERAGE")


PRESETS = {"全案": "01020304050607", "极速打样起版": "0304", "前期比稿提案": "01020307", "已有方案出大片": "06"}
MODULES = [f"0{i}" for i in range(1, 8)]
CONTROL = "_archive_and_scripts/control/project-scope.json"


def strict_json(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("DUPLICATE_KEY")
        return obj

    def reject(value):
        raise ValueError("NONFINITE")

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique, parse_constant=reject)


def object_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def project_file(root, name):
    p = root / name
    if Path(name).is_absolute() or ".." in Path(name).parts or p.resolve() != p or not p.is_file():
        raise ValueError("UNSAFE_SOURCE")
    return p


def validate_asset(asset, audience):
    require_fields(asset, "sourceId owner revision purpose approvedBy sha256 permission expires", "ASSET")
    if (asset.get("revoked") is not False or audience not in asset["audiences"]
            or date.fromisoformat(asset["expires"]) < date.today()
            or asset.get("privateOriginal") is not False):
        raise ValueError("ASSET_DENIED")
    if asset.get("derived"):
        require_fields(asset, "parentHash toolVersion parameters redaction", "PARENT")
        if not re.fullmatch("[0-9a-f]{64}", asset["parentHash"]):
            raise ValueError("PARENT_HASH")


def validate_modules(scope):
    modules = scope["modules"]
    if not modules or sorted(set(modules)) != modules or not set(modules) <= set(MODULES):
        raise ValueError("MODULE_CODES")
    preset = scope["preset"]
    if preset != "自由选" and PRESETS.get(preset) != "".join(modules):
        raise ValueError("PRESET_CONFLICT")
    if any(v not in {f"M{i}" for i in range(1, 8)} for v in scope["engineeringMaturity"].values()):
        raise ValueError("MATURITY_CODE")
    dependencies = {"01": [], "02": ["01"], "03": ["02"], "04": ["03"], "05": ["04"], "06": ["03"], "07": []}
    for product in scope["deliverables"]:
        require_fields(product, "id module audience purpose channel", "OUTPUT")
        if product["module"] not in modules:
            raise ValueError("OUTPUT_SCOPE")
        for flag in ("videoRequired", "turntableRequired", "wearingRequired", "displayRequired", "sceneRequired"):
            if type(product[flag]) is not bool:
                raise ValueError("SWITCH")
        if product["turntableRequired"] and "04" not in modules or product["displayRequired"] and "05" not in modules:
            raise ValueError("OUTPUT_DEPENDENCY")
        if product["module"] == "07":
            deck = product["deck"]
            if deck not in MODULES[:6] or deck in ("05","06") and modules != MODULES:
                raise ValueError("DECK_SCOPE")
            dependencies["07"].extend(MODULES[:6] if deck in ("05","06") else [deck])
    if any(x.get("replaces") and (x["replaces"] not in MODULES or x["replaces"] in modules) for x in scope["inputs"]):
        raise ValueError("INPUT_AUTHORITY")
    equivalents = {x["replaces"] for x in scope["inputs"] if x.get("replaces")}
    def visit(node, stack):
        if node in stack:
            raise ValueError("DEPENDENCY_CYCLE")
        if node not in modules:
            if node not in equivalents:
                raise ValueError("MISSING_DEPENDENCY:" + node)
            return
        for parent in dependencies[node] + scope.get("dependencies", {}).get(node, []):
            visit(parent, stack + [node])
    for node in modules:
        visit(node, [])


def validate_cost_chain(scope, receipt):
    # The reviewer keeps the previous accepted revision outside the project.
    if scope["revision"] > 1 and scope["previousHash"] != receipt["previousHash"]:
        raise ValueError("STALE_BASE")
    for change in scope.get("changes", []):
        require_fields(change,"author baseHash beforeHash afterHash sku evidenceSha256 risk","CHANGE")
        if change["baseHash"] != scope.get("previousHash") or change["sku"] not in scope["skuIds"]:
            raise ValueError("STALE_BASE")
        if change["beforeHash"] == change["afterHash"]:
            raise ValueError("EMPTY_CHANGE")
        if change["stage"] in ("03","05") and change["costImpact"] is not False:
            if "02" not in scope["modules"] or change["afterHash"] != scope["costHashes"][change["sku"]]:
                raise ValueError("REOPEN_02")
    for row in scope["gates"]:
        if row["stage"] >= "02" and "02" in scope["modules"]:
            if row.get("costHash") != scope["costHashes"][row["sku"]]:
                raise ValueError("REOPEN_02:" + row["sku"])


def verify_scenarios(root, scope):
    if "02" not in scope["modules"]:
        return
    planning = {r["sku"]:r for r in scope["gates"] if r["stage"] == "02"}
    packages = {r["sku"]:r["cost"] for r in scope["gates"] if r["stage"] == "05"}
    baseline = {}
    for factor in ("1","0.85","1.15"):
        source = scope["scenarioSources"][factor]
        path = project_file(root, source["path"])
        data = strict_json(path)
        if (_sha256_file_if_exists(path) != source["sha256"] or
                [x["skuCode"] for x in data["skus"]] != scope["skuIds"]):
            raise ValueError("BOM_SOURCE_DRIFT")
        proc = subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("jewelry_weight_bom.py")),
                               "--input",str(path),"--json"],capture_output=True,text=True)
        if proc.returncode:
            raise ValueError("SCENARIO_BOM:" + factor)
        report = json.loads(proc.stdout)
        if not report["passed"] or report["bomSourceSha256"] != source["sha256"]:
            raise ValueError("BOM_RESULT_DRIFT")
        for sku, result in zip(data["skus"],report["results"],strict=True):
            code = sku["skuCode"]
            row = planning[code]
            case = row["scenarios"][factor]
            econ = sku["bomEconomics"]
            gold = econ["pricingMode"] == "gold_by_gram"
            price = econ.get("settlementMetalPricePerG",econ.get("metalPricePerG")) if gold else econ["metalPricePerG"]
            if (result["skuCode"] != code or str(result["revision"]) != str(scope["revision"])
                    or not math.isclose(price,case["rawPrice"]) or econ["packagingCost"] != packages.get(code,econ["packagingCost"])):
                raise ValueError("SCENARIO_DRIFT:" + code)
            if factor == "1":
                if object_hash(sku) != row["costHash"]:
                    raise ValueError("REOPEN_02:" + code)
                baseline[code] = sku
            if row["retailPolicy"] not in ("locked","linked"):
                raise ValueError("RETAIL_POLICY")
            allowed = {"settlementMetalPricePerG","metalPricePerG"}
            if row["retailPolicy"] == "linked":
                allowed.add("retailGoldPricePerG" if gold else "retailPrice")
            def fixed(item):
                return dict(item,bomEconomics={k:v for k,v in item["bomEconomics"].items() if k not in allowed})
            if row["retailPolicy"] == "linked":
                retail_key = "retailGoldPricePerG" if gold else "retailPrice"
                slope = row["retailDeltaPerRawUnit"]
                if slope <= 0 or not math.isclose(econ[retail_key],baseline[code]["bomEconomics"][retail_key]+slope*(price-row["basePrice"])):
                    raise ValueError("RETAIL_LINK")
            if fixed(sku) != fixed(baseline[code]):
                raise ValueError("SCENARIO_COST_DRIFT")
            bom = result["bom"]
            loss = case["lossPerReturn"] * case["returnRate"]
            profit = bom.get("unitNetProfit",bom["retailPrice"]-bom["bomTotal"]) - loss
            if (case["lossPerReturn"] < 0 or not math.isclose(loss,case["returnImpact"],abs_tol=.005)
                    or not math.isclose(profit,case["afterReturns"],abs_tol=.005)
                    or profit < (bom["minNetProfit"] if gold else bom["retailPrice"]*bom["minGrossMargin"])):
                raise ValueError("RETURNS_MARGIN:" + code)


def verify_cost_sources(root, scope, receipt):
    # Snapshot the complete controlled drawers, including new and deleted files.
    live = {}
    for module,folder in (("03","03-design"),("05","05-vi-packaging")):
        if module not in scope["modules"]:
            continue
        path = root/folder
        if path.is_symlink():
            raise ValueError("CONTROL_LINK")
        for f in path.rglob("*"):
            if f.is_symlink() or not (f.is_file() or f.is_dir()):
                raise ValueError("CONTROL_LINK")
            if f.is_file():
                key = f.relative_to(root).as_posix()
                live[key] = _sha256_file_if_exists(f)
    if receipt["controlled"] != live:
        raise ValueError("REOPEN_02:CONTROL_DRIFT")
    for row in scope["gates"]:
        if row["stage"] >= "02" and row.get("sourceRevision") != object_hash(live):
            raise ValueError("DOWNSTREAM_STALE")
        if row["stage"] == "02":
            for test in row["antiPatterns"]:
                if _sha256_file_if_exists(project_file(root,test["evidence"])) != test["sha256"]:
                    raise ValueError("ANTI_PATTERN_DRIFT")
        if row["stage"] in ("01","02") and row.get("calendarEvidence"):
            calendar = project_file(root,row["calendarEvidence"])
            if _sha256_file_if_exists(calendar) != row["calendarHash"] or strict_json(calendar)["closedDays"] != row["closedDays"]:
                raise ValueError("TRADE_CALENDAR")
        if row["stage"]=="05":
            spec = strict_json(project_file(root,"05-vi-packaging/packaging/packaging-spec.json"))
            if (spec["packagingCost"] != row["cost"] or spec["revision"] != row["specRevision"]
                    or spec["dimensions"] != row["dimensions"]):
                raise ValueError("REOPEN_02:PACKAGING")
        if row["stage"]=="03":
            design = strict_json(project_file(root,row["costSource"]))
            if (not row["costSource"].startswith("03-design/") or design["skuCode"] != row["sku"]
                    or object_hash(design) != row["designHash"]):
                raise ValueError("REOPEN_02:DESIGN")
            if "02" in scope["modules"]:
                base = strict_json(project_file(root,scope["scenarioSources"]["1"]["path"]))
                sku = next((x for x in base["skus"] if x["skuCode"]==row["sku"]),{})
                if any(design[k] != sku.get(k) for k in ("gemstoneTable","bomEconomics","weightAndVolume","metalSpec")):
                    raise ValueError("REOPEN_02:DESIGN_COST")


def verify_rights(scope,receipt,asset,audience):
    by_hash = {x["sha256"]:x for x in scope["inputs"]}
    if len(by_hash)!=len(scope["inputs"]):
        raise ValueError("AMBIGUOUS_PARENT")
    purpose = asset["purpose"]
    visited = set()
    while True:
        digest = asset["sha256"]
        if digest in visited or digest in receipt["revokedHashes"] or asset.get("revoked") is not False:
            raise ValueError("REVOKED_OR_CYCLE")
        visited.add(digest)
        if (audience not in asset["audiences"] or purpose not in asset.get("allowedPurposes",[asset["purpose"]])
                or date.fromisoformat(asset["expires"]) < date.today()):
            raise ValueError("RIGHTS_INTERSECTION")
        if not asset.get("derived"):
            break
        if asset.get("parentHash") not in by_hash:
            raise ValueError("PARENT_UNKNOWN")
        asset = by_hash[asset["parentHash"]]


def verify_scope(root, approval_path=None, release=False):
    path = root / CONTROL
    anchors = [(root / name).read_text() if (root / name).is_file() else "" for name in ("COLLECTION_BRIEF.md", "HANDOFF.md")]
    if not path.exists():
        if path.is_symlink() or path.parent.exists() or any(re.search(r"scopeHash=[0-9a-fA-F]{64}",t) for t in anchors) or approval_path:
            raise ValueError("SCOPE_REMOVED")
        if release:
            raise ValueError("LEGACY_FULL_REVIEW_REQUIRED")
        return {"modules": MODULES, "legacy": True}
    scope = strict_json(project_file(root, CONTROL))
    validate_modules(scope)
    require_fields(scope, "projectId revision deliverables approval", "SCOPE")
    if scope["revision"] < 1 or scope["revision"] > 1 and not re.fullmatch("[0-9a-f]{64}",scope["previousHash"]):
        raise ValueError("SCOPE_REVISION")
    digest = object_hash({k:v for k,v in scope.items() if k not in ("approval", "gates")})
    approval = scope["approval"]
    require_fields(approval, "approvedBy signedDate", "SIGNATURE")
    if approval["scopeHash"] != digest or not all("scopeHash=" + digest in text for text in anchors):
        raise ValueError("SCOPE_DRIFT")
    skus = scope["skuIds"]
    if not skus or len(set(skus)) != len(skus) or set(scope["familyMap"]) != set(skus):
        raise ValueError("SKU_SET")
    if scope["modules"] != MODULES and (not scope["excluded"] or parse_brief_status(anchors[0])==("LOCKED",6)):
        raise ValueError("FALSE_FULL")
    for item in scope["inputs"]:
        require_fields(item,"id path sha256 owner revision permission reviewer","INPUT")
        if item.get("decks"):
            validate_asset(item,"presentation")
        if _sha256_file_if_exists(project_file(root,item["path"])) != item["sha256"]:
            raise ValueError("INPUT_DRIFT:" + item["id"])
    if release:
        if any(project_file(root,name).stat().st_nlink!=1 for name in (CONTROL,"HANDOFF.md","COLLECTION_BRIEF.md")):
            raise ValueError("CONTROL_ALIAS")
        if object_hash({"brief":_sha256_file_if_exists(root/"COLLECTION_BRIEF.md"),"handoff":_sha256_file_if_exists(root/"HANDOFF.md")}) != approval["recordHash"]:
            raise ValueError("FROZEN_RECORD_DRIFT")
        roles_path = PACK_DIR / "references/v2/roles.json"
        roles_cfg = json.loads(roles_path.read_text(encoding="utf-8")) if roles_path.is_file() else {}
        cw = str(roles_cfg.get("canonicalWriter") or "coordinator")
        cw_zh = str((roles_cfg.get("roles") or {}).get(cw, {}).get("labelZh") or "总控")
        valid_writers = {cw, cw_zh}
        if scope.get("frozenBy") not in valid_writers or scope.get("approval", {}).get("approvedBy") in valid_writers:
            raise ValueError("FREEZE_OWNER")
        if scope["modules"] == MODULES and parse_brief_status(anchors[0]) != ("LOCKED",6):
            raise ValueError("S6_REQUIRED")
        if not approval_path or root in approval_path.resolve().parents or approval_path.is_symlink():
            raise ValueError("INDEPENDENT_APPROVAL_REQUIRED")
        receipt = strict_json(approval_path)
        require_fields(receipt,"checkedBy checkedDate scopeFileSha256 files","MANUAL")
        if (receipt.get("projectRoot") != str(root) or receipt.get("projectId") != scope["projectId"]
                or receipt["checkedBy"] == approval["approvedBy"] or receipt["scopeFileSha256"] != _sha256_file_if_exists(path)
                or receipt.get("humanChecked") is not True or receipt.get("synthetic") is not False):
            raise ValueError("APPROVAL_STALE")
        if (approval.get("synthetic") or date.fromisoformat(approval["signedDate"]) > date.today()
                or not date.fromisoformat(approval["signedDate"]) <= date.fromisoformat(receipt["checkedDate"]) <= date.today()):
            raise ValueError("APPROVAL_DATE_OR_FIXTURE")
        errors, _ = check_handoff(project_file(root,"HANDOFF.md"),strict_placeholders=True)
        if errors:
            raise ValueError(errors[0])
        validate_cost_chain(scope,receipt)
        verify_cost_sources(root,scope,receipt)
        if len(set(x["id"] for x in scope["deliverables"])) != len(scope["deliverables"]):
            raise ValueError("DUPLICATE_PRODUCT")
        if scope["modules"] != MODULES and set(scope["excluded"]) != set(MODULES)-set(scope["modules"]):
            raise ValueError("EXCLUSIONS")
        for item in scope["inputs"]:
            if item["sha256"] in receipt["revokedHashes"] or item.get("revoked") is True:
                raise ValueError("REVOKED_INPUT")
            if item.get("decks"):
                verify_rights(scope,receipt,item,"presentation")
            if item.get("replaces"):
                if (set(item["skuIds"]) != set(skus) or item["revision"] != scope["revision"]
                        or item["reviewer"] == item["owner"] or item["gate"] != item["replaces"]
                        or item["precision"] != item["requiredPrecision"] or item["status"] != "PASS"):
                    raise ValueError("EQUIVALENT_INVALID")
        for waiver in scope.get("waivers",[]):
            if (waiver["module"] not in scope["modules"] or waiver["revision"] != scope["revision"]
                    or waiver["rule"] not in ("singleSKU","noFeature","staticOnly")
                    or not waiver["reason"] or waiver["reviewer"] == waiver["author"]
                    or (waiver["rule"]=="singleSKU" and len(skus)!=1)
                    or (waiver["rule"]=="staticOnly" and any(p["videoRequired"] or p["turntableRequired"] for p in scope["deliverables"]))
                    or (waiver["rule"]=="noFeature" and waiver["feature"] in scope["features"][waiver["sku"]])):
                raise ValueError("WAIVER_INVALID")
        expected = {(m,k) for m in scope["modules"] for k in skus}
        seen = set()
        for row in scope["gates"]:
            key = row["stage"],row["sku"]
            if key in seen or row["status"] != "PASS" or row["scopeHash"] != digest:
                raise ValueError("GATE_STALE")
            seen.add(key)
            signed = date.fromisoformat(row["signedDate"])
            if signed > date.today() or row["revision"] != scope["revision"]:
                raise ValueError("GATE_REVISION")
            validate_stage(key[0], row, signed)
            if key[0] == "05":
                pkg = project_file(root,"05-vi-packaging/packaging/packaging-spec.json")
                if row["specSha256"] != _sha256_file_if_exists(pkg):
                    raise ValueError("PACKAGING_DRIFT")
            if key[0] in ("01","03"):
                if _sha256_file_if_exists(project_file(root,row["search"]["screenshot"])) != row["search"]["screenshotSha256"]:
                    raise ValueError("SEARCH_DRIFT")
            if key[0] == "01":
                for item in row["competitors"]:
                    if _sha256_file_if_exists(project_file(root,item["image"])) != item["imageSha256"]:
                        raise ValueError("COMPETITOR_IMAGE")
            if key[0] == "03":
                for role in ("3A","3B"):
                    if _sha256_file_if_exists(project_file(root,row[role])) != row["approved"+role]:
                        raise ValueError("DESIGN_DRIFT")
            if _sha256_file_if_exists(project_file(root,row["evidence"])) != row["evidenceSha256"]:
                raise ValueError("EVIDENCE_DRIFT")
        if expected != seen:
            raise ValueError("GATE_COVERAGE")
        verify_scenarios(root,scope)
        files = receipt["files"]
        if (root/"DELIVERABLES").is_symlink() or any(p.is_symlink() or p.name.startswith(".") for p in (root/"DELIVERABLES").rglob("*")):
            raise ValueError("UNSAFE_OUTPUT")
        actual = {str(f.relative_to(root)) for f in (root/"DELIVERABLES").rglob("*") if not f.is_dir()}
        if set(files) != actual:
            raise ValueError("UNLISTED_OUTPUT")
        for name, asset in files.items():
            f = project_file(root,name)
            validate_asset(asset,asset["audience"])
            verify_rights(scope,receipt,asset,asset["audience"])
            if scope["modules"] != MODULES and ("全套汇报" in name or "总方案" in name or "全案" in name):
                raise ValueError("FALSE_FULL")
            if f.suffix.lower() == ".pptx" and asset["purpose"] != "deck":
                raise ValueError("DECK_PURPOSE")
            targets = {p["id"]:p for p in scope["deliverables"]}
            if (not asset["deliverableIds"] or not set(asset["skuIds"]) <= set(skus)
                    or any(k not in targets or asset["audience"] != targets[k]["audience"] for k in asset["deliverableIds"])):
                raise ValueError("AUDIENCE")
            if asset.get("derived") and asset["parentHash"] not in {i["sha256"] for i in scope["inputs"]}:
                raise ValueError("PARENT_UNKNOWN")
            if f.suffix.lower() in (".ai",".blend",".zip",".xlsx",".xls",".pdf",".ppt",".psd"):
                raise ValueError("PRIVATE_CONTAINER")
            if _sha256_file_if_exists(f) != asset["sha256"]:
                raise ValueError("OUTPUT_DRIFT")
            if not asset["skuIds"] or asset["revision"]!=scope["revision"]:
                raise ValueError("OUTPUT_REVISION")
            if asset["purpose"] == "techPack" and "02" in scope["modules"]:
                tech = strict_json(f)
                budget = strict_json(project_file(root,scope["scenarioSources"]["1"]["path"]))
                costs = dict(tech["bomEconomics"])
                costs.setdefault("pricingMode","fixed_price")
                selected = [x for x in budget["skus"] if x["skuCode"]==tech["skuCode"]]
                if (asset["skuIds"] != [tech["skuCode"]] or len(selected)!=1 or costs!=selected[0]["bomEconomics"]
                        or any(tech[k]!=selected[0][k] for k in ("metalSpec","weightAndVolume","gemstoneTable"))):
                    raise ValueError("REOPEN_02:FACTORY")
                if "packagingSpec" in tech and "05" in scope["modules"] and tech["packagingSpec"]!=strict_json(project_file(root,"05-vi-packaging/packaging/packaging-spec.json")):
                    raise ValueError("PACKAGING_EMBEDDED_DRIFT")
            if asset["purpose"] in ("copy","pr"):
                errors,warnings = check_marketing_copy(f)
                if errors or warnings:
                    raise ValueError("CHANNEL_COPY")
        if scope["modules"] == MODULES:
            for sku in skus:
                for role, suffix in (("techPack","FACTORY_TECH_PACK.json"),("stl",sku+"_ref_mm.stl")):
                    if not any(name.startswith("DELIVERABLES/02-给工厂起版包/") and Path(name).name==suffix and sku in asset["skuIds"] and asset["purpose"]==role for name,asset in files.items()):
                        raise ValueError("FACTORY_FILE:"+sku)
                roles = {a["purpose"] for a in files.values() if sku in a["skuIds"]}
                if not {"3B","checklist","techPack","stl","vi","packaging","copy","pr"} <= roles:
                    raise ValueError("FACTORY_BRAND_INCOMPLETE")
        for product in scope["deliverables"]:
            if not any(product["id"] in item["deliverableIds"] and item["purpose"]==product["purpose"] for item in files.values()):
                raise ValueError("MISSING_OUTPUT")
        verify_cost_sources(root,scope,receipt)
        if _sha256_file_if_exists(path)!=receipt["scopeFileSha256"] or any(_sha256_file_if_exists(project_file(root,k))!=v["sha256"] for k,v in files.items()):
            raise ValueError("CHANGED_DURING_REVIEW")
        scope["verifiedFiles"] = files
    return scope

def verify_v3_layout(project_root: Path) -> dict:
    """校验新规范（3.0）中文目录骨架；若检测到旧 2.x 项目则只读兼容，不修改不迁移。"""
    sys.path.insert(0, str(PACK_DIR / "scripts"))
    from v2.common import (
        LAYOUT_LEGACY,
        LAYOUT_V3,
        LEGACY_STAGE_MARKERS,
        V3_PHASE_SUBDIRS,
        V3_SKU_SUBDIRS,
        V3_STAGE_DIRS,
        V3_STORAGE_ONLY_STAGES,
        detect_project_layout,
    )

    root = project_root.resolve()
    layout = detect_project_layout(root)
    if layout == LAYOUT_LEGACY:
        return {
            "passed": True,
            "layoutVersion": LAYOUT_LEGACY,
            "readOnlyLegacy": True,
            "errors": [],
            "warnings": ["[LEGACY_READONLY] 检测到旧版 2.x 项目目录，保持只读兼容，不原位迁移、不删除、不改写。"],
        }

    errors: list[str] = []
    warnings: list[str] = []
    allowed_top = set(V3_STAGE_DIRS.values())
    storage_only_names = {V3_STAGE_DIRS[k] for k in V3_STORAGE_ONLY_STAGES}

    if not root.is_dir():
        return {"passed": False, "layoutVersion": LAYOUT_V3, "errors": [f"[V3_ROOT_MISSING] 项目目录不存在：{root}"], "warnings": []}

    for child in sorted(root.iterdir()):
        if child.name.startswith("."):
            continue
        if child.name in LEGACY_STAGE_MARKERS or child.name in ("control", "_archive_and_scripts", "00-待老板确认"):
            errors.append(f"[V3_LEGACY_DIR_FORBIDDEN] 新项目禁止生成旧英文目录/四大旧出口或根目录控制文件夹：{child.name}")
            continue
        if child.is_file() and child.name in ("COLLECTION_BRIEF.md", "HANDOFF.md", "truth.json", "project-scope.json"):
            errors.append(f"[V3_ROOT_TECH_FILE_FORBIDDEN] 新项目技术与控制文件须隔离至 99-系统管理/，不得散放根目录：{child.name}")
            continue
        if child.is_dir() and child.name not in allowed_top:
            errors.append(f"[V3_UNKNOWN_TOP_DIR] 新项目一级目录不在统一中文规范内：{child.name}")
            continue
        if child.is_dir():
            sub_dirs = [d.name for d in sorted(child.iterdir()) if d.is_dir() and not d.name.startswith(".")]
            if child.name in storage_only_names:
                if set(sub_dirs) & set(V3_PHASE_SUBDIRS):
                    errors.append(f"[V3_STORAGE_TWO_LAYER_FORBIDDEN] {child.name} 为存储/管理区，不得套用 过程/最终结果 两层目录")
            else:
                invalid_phases = [d for d in sub_dirs if d not in V3_PHASE_SUBDIRS]
                if invalid_phases:
                    errors.append(f"[V3_PHASE_SUBDIR_INVALID] {child.name} 仅允许 过程/ 与 最终结果/ 两个直接子目录，发现：{', '.join(invalid_phases)}")

    # 检查 04-产品设计/最终结果 下逐款目录命名与子目录
    design_final = root / V3_STAGE_DIRS["04"] / "最终结果"
    if design_final.is_dir():
        sku_subdir_set = set(V3_SKU_SUBDIRS)
        for item in sorted(design_final.iterdir()):
            if not item.is_dir() or item.name.startswith(".") or item.name == "00-系列整体":
                continue
            for sub in sorted(item.iterdir()):
                if sub.is_dir() and not sub.name.startswith(".") and sub.name not in sku_subdir_set:
                    errors.append(f"[V3_SKU_SUBDIR_INVALID] 逐款目录 {item.name} 含非规范子目录：{sub.name}")

    return {
        "passed": len(errors) == 0,
        "layoutVersion": LAYOUT_V3,
        "readOnlyLegacy": False,
        "errors": errors,
        "warnings": warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_gate_check.py",
        description="SHIP jewelry-rd L0 阶段门禁、宝石物理/工艺红线、包装公差、循证 craft evidence_refs 溯源、广告法禁词与 8 槽位 HANDOFF 确定性校验器。",
    )
    parser.add_argument("--brief", type=Path, default=None, help="COLLECTION_BRIEF.md 路径")
    parser.add_argument("--stage", choices=["01", "02", "03", "04", "05", "06"], default=None, help="当前待检阶段编号")
    parser.add_argument("--allow-template", action="store_true", help="允许未填占位符的模板 BRIEF/HANDOFF 降级为 WARN 放行")
    parser.add_argument("--strict-placeholders", action="store_true", help="严格模式：连包内建模板原件占位符也硬阻断")
    parser.add_argument("--as-of-date", default=None, help="金价时效评估基准日 YYYY-MM-DD（默认本机当天，供离线确定性测试）")
    parser.add_argument("--max-price-age-days", type=int, default=7, help="基准金价最大允许账龄天数（默认 7 天，严禁为负数）")
    parser.add_argument("--strict-price-date", action="store_true", help="严格金价时效门禁：超龄/缺失基准金价日期由 WARN 升格阻断 ERROR")
    parser.add_argument("--allow-frozen-price", action="store_true", help="已锁版项目（须处于独立 LOCKED-S1..S6 态）显式豁免冻结基准金价日期")
    parser.add_argument("--conflict-doc", type=Path, default=None, help="显式校验 CONFLICT_DECISIONS.md（拦截未勾选、多勾、未定态与缺签字/日期）")
    parser.add_argument("--no-auto-conflict", action="store_true", help="关闭 --brief 同目录及 00-reference-readonly/CONFLICT_DECISIONS.md 自动发现")
    parser.add_argument("--tech-pack", type=Path, default=None, help="FACTORY_TECH_PACK.json 路径（校验壁厚、宝石耐热/硬度、evidenceRefs 及内嵌 packagingSpec）")
    parser.add_argument("--audit-report", type=Path, default=None, help="可选：关联 Blender 审计报告 JSON（供生产终签联合核验 benchTests[].partName 真实存在性）")
    parser.add_argument("--packaging-spec", type=Path, default=None, help="可选：阶段 5 结构化包装公差/烫金/出血/防氧化 JSON 路径")
    parser.add_argument("--evidence-doc", type=Path, default=None, help="独立阶段报告 Markdown 路径（校验工艺 evidence_refs 与极限试版标注）")
    parser.add_argument("--require-evidence-refs", action="store_true", help="严格模式：强制要求存在至少 1 条合法工艺 evidence_refs（推荐阶段 03/04 开启）")
    parser.add_argument("--production-approval", action="store_true", help="量产批准/工厂发单模式：极限工艺强制要求结构化 BENCH_APPROVED 签字，拦截 REVIEW_ONLY/BENCH_PENDING")
    parser.add_argument("--copy", type=Path, default=None, help="阶段 6 推广文案路径（静态扫描广告法违禁词、语境消歧、残余 [NEED_UNLOCK] 与 AI 腔）")
    parser.add_argument(
        "--copy-context",
        choices=["public_copy", "internal_review", "research"],
        default="public_copy",
        help="文案合规审查语境（默认 public_copy：对外正式宣发阻断 [NEED_UNLOCK] 且元合规拒绝句降级 WARN）",
    )
    parser.add_argument("--handoff", type=Path, default=None, help="HANDOFF.md 路径（校验 <=40 行、<=1536B、8 槽位与未填占位符）")
    parser.add_argument("--strict-ai-tells", action="store_true", help="将 AI 模板腔告警升级为阻断错误")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 校验报告")
    parser.add_argument("--pre-mold", action="store_true")
    parser.add_argument("--scope-root", type=Path)
    parser.add_argument("--check-v3-layout", type=Path, default=None, help="校验新规范 3.0 中文目录结构（旧 2.x 项目只读兼容）")
    parser.add_argument("--approval-list", type=Path)
    parser.add_argument("--release", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.release and not args.scope_root:
        return 2
    if args.check_v3_layout:
        rep = verify_v3_layout(args.check_v3_layout)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] else 1
    if args.scope_root:
        try:
            scope = verify_scope(args.scope_root.resolve(), args.approval_list, args.release)
            print(json.dumps({"passed":True,"scope":scope},ensure_ascii=False))
            return 0
        except (OSError, ValueError, AttributeError, TypeError, KeyError, IndexError) as exc:
            print(json.dumps({"passed":False,"errors":[f"[SCOPE_BLOCKED] {exc}"]}))
            return 1
    if not any(
        [
            args.brief,
            args.conflict_doc,
            args.tech_pack,
            args.packaging_spec,
            args.evidence_doc,
            args.copy,
            args.handoff,
        ]
    ):
        print(
            "[ERROR] 至少需传入 --brief / --conflict-doc / --tech-pack / --packaging-spec / --evidence-doc / --copy / --handoff 之一（见 --help）",
            file=sys.stderr,
        )
        return 2

    if args.max_price_age_days < 0:
        print(f"[ERROR] --max-price-age-days 不能为负数：{args.max_price_age_days}", file=sys.stderr)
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
    resolved_tp: Path | None = None
    resolved_audit: Path | None = None
    resolved_pkg: Path | None = None
    resolved_conflict: Path | None = None
    resolved_evidence: Path | None = None
    resolved_copy: Path | None = None
    resolved_handoff: Path | None = None
    price_freshness: dict | None = None
    project_mode = "new"
    brief_is_template_mode = False
    conflict_summary: dict | None = None
    packaging_summary: dict | None = None
    loaded_tech_pack: dict | None = None

    if args.pre_mold and (args.production_approval or args.stage != "04" or not args.tech_pack):
        errors.append("[PRE_MOLD_CONFLICT] 仅限04起版预审")
    is_production_mode = bool(args.production_approval or (args.stage == "04" and not args.pre_mold))
    if args.as_of_date:
        try:
            date.fromisoformat(args.as_of_date)
        except ValueError:
            print(f"[ERROR] --as-of-date 格式非法（须为 YYYY-MM-DD）：{args.as_of_date}", file=sys.stderr)
            return 2

    if args.brief:
        resolved_brief = args.brief.expanduser().resolve()
        b_errs, b_warns, b_sum, price_freshness, project_mode, brief_is_template_mode = check_brief(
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
        if args.stage in ("01","02") and not brief_is_template_mode and not (args.allow_template and args.brief.read_bytes() == (PACK_DIR/"templates/COLLECTION_BRIEF.md").read_bytes()):
            try:
                source = resolved_brief.parent / "02-市场调研/过程/price-sources.json"
                if not source.is_file():
                    source = resolved_brief.parent / "01-market-research/price-sources.json"
                lock = strict_json(source)
                validate_stage("startup", lock, date.fromisoformat(args.as_of_date) if args.as_of_date else date.today())
                if lock.get("closedDays"):
                    calendar = project_file(resolved_brief.parent,lock["calendarEvidence"])
                    if _sha256_file_if_exists(calendar)!=lock["calendarHash"] or strict_json(calendar)["closedDays"]!=lock["closedDays"]:
                        raise ValueError("TRADE_CALENDAR")
                if args.allow_frozen_price or not price_freshness or price_freshness["priceDate"] != lock["quotes"]["raw"]["tradeDate"]:
                    raise ValueError("START_PRICE_MISMATCH")
            except (ValueError, OSError, KeyError, AttributeError, TypeError) as exc:
                errors.append(f"[START_PRICE_REQUIRED] {exc}")
        errors.extend(b_errs)
        warnings.extend(b_warns)
        merge_evidence_summary(ev_summary, b_sum)

    if args.conflict_doc:
        resolved_conflict = args.conflict_doc.expanduser().resolve()
        cf_errs, cf_warns, conflict_summary = check_conflict_decisions(
            resolved_conflict,
            as_of_date=args.as_of_date,
        )
        errors.extend(cf_errs)
        warnings.extend(cf_warns)
    elif resolved_brief is not None and not args.no_auto_conflict:
        found_cf = None
        for cand in (
            resolved_brief.parent / "00-原始资料/CONFLICT_DECISIONS.md",
            resolved_brief.parent / "00-reference-readonly/CONFLICT_DECISIONS.md",
            resolved_brief.parent / "CONFLICT_DECISIONS.md",
        ):
            if cand.is_file():
                found_cf = cand
                break
        if found_cf is not None:
            resolved_conflict = found_cf
            cf_errs, cf_warns, conflict_summary = check_conflict_decisions(found_cf, as_of_date=args.as_of_date)
            errors.extend(cf_errs)
            warnings.extend(cf_warns)
        elif project_mode == "takeover" and not brief_is_template_mode:
            conflict_summary = {"status": "MISSING", "decisionEntries": 0}
            errors.append(
                "[CONFLICT_DOC_MISSING] projectMode=takeover 存量接盘项目必须提供 "
                "00-原始资料/CONFLICT_DECISIONS.md（旧 2.x 项目兼容 00-reference-readonly/CONFLICT_DECISIONS.md，无冲突也须显式签署 NO_CONFLICT 并附签字与日期）"
            )

    if args.tech_pack:
        resolved_tp = args.tech_pack.expanduser().resolve()
        resolved_audit = args.audit_report.expanduser().resolve() if args.audit_report else None
        t_errs, t_warns, t_sum, loaded_tech_pack = check_tech_pack_engineering(
            resolved_tp,
            args.require_evidence_refs,
            valid_ids,
            bench_ids,
            override_ids,
            production_approval=is_production_mode,
            as_of_date=args.as_of_date,
            audit_report_path=resolved_audit,
        )
        errors.extend(t_errs)
        warnings.extend(t_warns)
        merge_evidence_summary(ev_summary, t_sum)

    # Decision 1A: structured packagingSpec validation when --packaging-spec provided or embedded in --tech-pack
    pkg_spec_obj: dict | None = None
    if args.packaging_spec:
        resolved_pkg = args.packaging_spec.expanduser().resolve()
        if not resolved_pkg.is_file():
            errors.append(f"[PACKAGING_SPEC_MISSING] 未找到结构化包装规格文件：{resolved_pkg}")
        else:
            pkg_spec_obj = load_json(resolved_pkg)
    elif loaded_tech_pack and isinstance(loaded_tech_pack.get("packagingSpec"), dict):
        pkg_spec_obj = loaded_tech_pack["packagingSpec"]

    if pkg_spec_obj is not None:
        if loaded_tech_pack and (loaded_tech_pack.get("packagingSpec",pkg_spec_obj) != pkg_spec_obj
                or (pkg_spec_obj.get("packagingCost") is not None and
                    loaded_tech_pack.get("bomEconomics",{}).get("packagingCost",pkg_spec_obj["packagingCost"]) != pkg_spec_obj["packagingCost"])):
            errors.append("[PACKAGING_EMBEDDED_DRIFT] 外置与内嵌包装成本或规格不同")
        p_errs, p_warns, packaging_summary = check_packaging_spec(
            pkg_spec_obj,
            loaded_tech_pack,
            load_json(GATES_PATH),
            load_json(MATERIALS_PATH),
        )
        errors.extend(p_errs)
        warnings.extend(p_warns)
    elif args.stage == "05" and args.brief and not brief_is_template_mode:
        warnings.append(
            "[PACKAGING_SPEC_RECOMMENDED_WARN] 阶段 05 已完成挂牌五要素真核验，建议补充 --packaging-spec <json> "
            "或在 FACTORY_TECH_PACK.json 内嵌 packagingSpec 完成内衬余量/盒盖净空/烫金/出血/防氧化实数校验"
        )

    if args.stage == "05" and not brief_is_template_mode and not resolved_pkg:
        errors.append("[PACKAGING_SPEC_REQUIRED] 需同版独立包装规格")
    if args.evidence_doc:
        resolved_evidence = args.evidence_doc.expanduser().resolve()
        if not resolved_evidence.is_file():
            errors.append(f"[EVIDENCE_DOC_MISSING] 未找到待检工艺文档：{resolved_evidence}")
        else:
            d_errs, d_warns, d_sum = check_markdown_evidence(
                resolved_evidence.read_text(encoding="utf-8"),
                resolved_evidence.name,
                args.require_evidence_refs,
                valid_ids,
                bench_ids,
                production_approval=is_production_mode,
            )
            errors.extend(d_errs)
            warnings.extend(d_warns)
            merge_evidence_summary(ev_summary, d_sum)

    if args.copy:
        resolved_copy = args.copy.expanduser().resolve()
        c_errs, c_warns = check_marketing_copy(resolved_copy, copy_context=args.copy_context)
        errors.extend(c_errs)
        if args.strict_ai_tells:
            for w in c_warns:
                if "[AI_TELL_DETECTED]" in w:
                    errors.append(w)
                else:
                    warnings.append(w)
        else:
            warnings.extend(c_warns)

    if args.handoff:
        resolved_handoff = args.handoff.expanduser().resolve()
        h_errs, h_warns = check_handoff(
            resolved_handoff,
            allow_template=args.allow_template,
            strict_placeholders=args.strict_placeholders,
        )
        errors.extend(h_errs)
        warnings.extend(h_warns)

    brief_sha = _sha256_file_if_exists(resolved_brief)
    tp_sha = _sha256_file_if_exists(resolved_tp)
    audit_sha = _sha256_file_if_exists(resolved_audit)
    pkg_sha = _sha256_file_if_exists(resolved_pkg)
    conflict_sha = _sha256_file_if_exists(resolved_conflict)
    evidence_sha = _sha256_file_if_exists(resolved_evidence)
    copy_sha = _sha256_file_if_exists(resolved_copy)
    handoff_sha = _sha256_file_if_exists(resolved_handoff)

    report_sku = str((loaded_tech_pack or {}).get("skuCode") or "").strip() or None
    report_rev = str((loaded_tech_pack or {}).get("version") or (loaded_tech_pack or {}).get("revision") or "").strip() or None

    passed = len(errors) == 0
    report = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-gate-check-report",
        "passed": passed,
        "stage": args.stage,
        "productionApproval": is_production_mode,
        "projectMode": project_mode,
        "copyContext": args.copy_context if args.copy else None,
        "skuCode": report_sku,
        "revision": report_rev,
        "briefSha256": brief_sha,
        "techPackSha256": tp_sha,
        "packagingSpecSha256": pkg_sha,
        "auditReportSha256": audit_sha,
        "inputs": {
            "briefPath": str(resolved_brief) if resolved_brief else None,
            "briefSha256": brief_sha,
            "conflictDocPath": str(resolved_conflict) if resolved_conflict else None,
            "conflictDocSha256": conflict_sha,
            "techPackPath": str(resolved_tp) if resolved_tp else None,
            "techPackSha256": tp_sha,
            "auditReportPath": str(resolved_audit) if resolved_audit else None,
            "auditReportSha256": audit_sha,
            "packagingSpecPath": str(resolved_pkg) if resolved_pkg else None,
            "packagingSpecSha256": pkg_sha,
            "evidenceDocPath": str(resolved_evidence) if resolved_evidence else None,
            "evidenceDocSha256": evidence_sha,
            "copyPath": str(resolved_copy) if resolved_copy else None,
            "copySha256": copy_sha,
            "handoffPath": str(resolved_handoff) if resolved_handoff else None,
            "handoffSha256": handoff_sha,
        },
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "evidenceSummary": ev_summary,
        "priceFreshness": price_freshness,
        "conflictSummary": conflict_summary,
        "packagingSummary": packaging_summary,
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
