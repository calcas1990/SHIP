#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic PPT style router, 6-deck blueprint planner & 1-page HTML preview generator.
100% Python 3 standard library; zero external dependencies.

Capabilities:
  1. Two-level style routing from COLLECTION_BRIEF.md:
     - Level 1 (Stages 01-04 / unfrozen §7): Weighted signal-word scoring across 5 curated jewelry presets
       with template field-label & IP-blacklist anti-pollution stripping.
     - Level 2 (Stage 05+ §7 formally frozen with explicit ZH + EN font roles): Records brand palette and selects fonts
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
from datetime import date
import hashlib
import html
import json
import math
import re
import struct
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_DIR / "scripts"))
from v2 import backfill
from v2.chart_png_utils import (
    chart_allowed,
    chart_data,
    chart_json,
    chart_sources,
    check_png_palette_indices as _shared_check_png_palette_indices,
    expand_presets_config,
    paeth_predictor as _png_paeth_predictor,
    unfilter_png_scanline as _png_unfilter_scanline,
)
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"
BOM_SCRIPT = PACK_DIR / "scripts/jewelry_weight_bom.py"
AUDIT_SCRIPT = PACK_DIR / "scripts/blender_jewelry_audit.py"
GATE_SCRIPT = PACK_DIR / "scripts/jewelry_gate_check.py"

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
RASTER_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

HEX_RE = re.compile(r"#([0-9A-Fa-f]{6})\b")
BRACKET_PLACEHOLDER_RE = re.compile(r"\[(?:如：|面向谁|列明|系列代号|系列名称|待填|小红书/|具名引用)[^\]]*\]")
UNFILLED_HINT_RE = re.compile(r"(?:___+|YYYY-MM-DD|\[(?:如：|待填|系列代号|系列名称|面向谁|列明)[^\]]*\]|\bTBD\b|\bTODO\b)", re.IGNORECASE)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
SKU_CODE_RE = re.compile(r"\b(SKU-[A-Za-z0-9_-]+)\b")
TAIL_PAGE_SUFFIX_RE = re.compile(r"([（(]\d+/\d+[）)])$")
FINAL_VISIBLE_FORBIDDEN_RE = re.compile(
    r"(?:\[UNKNOWN(?::[^\]]*)?\]|\[待解锁见备注\]|\[UNVERIFIED_NEEDS_BENCH_TEST\]|"
    r"\[ESTIMATE_NEEDS_FACTORY_QUOTE\]|\bTBD\b|\bTODO\b|\bXXXX+\b|"
    r"\[待填\]|\[系列代号\]|\[系列名称\]|\[未填(?:写)?\]|\[待确认\]|YYYY-MM-DD|___+)",
    re.IGNORECASE,
)

PROCESS_LOG_LINE_RE = re.compile(
    r"(?:\[(?:OK|WARN|FAIL|BLOCKED|DEBUG|INFO|TRACE)\]|exit_code\s*=|returncode\s*=|"
    r"python3\s+-B|stdout\s*[:：]|stderr\s*[:：]|过程审计日志|审计流水|命令回显|\d{4}-\d{2}-\d{2}T\d{2}:\d{2})",
    re.IGNORECASE,
)
NEED_UNLOCK_RE = re.compile(r"\[(?:NEED_UNLOCK(?::[^\]]*)?|UNVERIFIED_NEEDS_BENCH_TEST)\]", re.IGNORECASE)
REQUIRED_AUDIT_CHECK_KEYS = (
    "manifoldWatertight",
    "normalsOutward",
    "transformsClean",
    "minWallPass",
    "gemClearancePass",
    "weightBudgetPass",
)
FINANCIAL_RECON_REQUIRED_DECKS = {"product-planning", "3d-prototyping", "master-proposal"}
UNFILLED_LITERAL_VALUES = {"未填", "未填写", "待填", "待确认", "待补充", "待定", "暂无", "缺失", "TBD", "TODO", "N/A", "[UNKNOWN]"}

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

V3_SIX_ANGLE_ROLES = (
    ("01-正面.png", ("01-正面", "front"), "正面纯白正交"),
    ("02-背面.png", ("02-背面", "back"), "背面纯白正交"),
    ("03-左侧面.png", ("03-左侧面", "left"), "左侧面纯白正交"),
    ("04-右侧面.png", ("04-右侧面", "right"), "右侧面纯白正交"),
    ("05-顶面.png", ("05-顶面", "top"), "顶面纯白正交"),
    ("06-底面.png", ("06-底面", "bottom"), "底面纯白正交"),
)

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


def _scan_v3_project_assets(project_root: Path | str | None) -> dict:
    """扫描 3.0 项目目录 04-产品设计/最终结果/（系列整体/设计图/工程结构图/六面图）与过程清单，自动回填提案素材。"""
    if not project_root:
        return {"skuAssets": {}, "heroImageRefs": [], "engineeringDrawingSkus": [], "designManifest": None}
    root = Path(project_root).expanduser().resolve()
    from v2.common import V3_SIX_VIEW_FILES, V3_STAGE_DIRS

    design_stage = root / V3_STAGE_DIRS["04"]
    final_dir = design_stage / "最终结果"
    sku_assets: dict[str, dict] = {}
    hero_refs: list[dict] = []
    eng_skus: list[str] = []

    def _imgs_in(d: Path) -> list[Path]:
        if not d.is_dir():
            return []
        return [
            f for f in sorted(d.iterdir())
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in RASTER_IMAGE_EXTS
        ]

    # 1. 00-系列整体 主图
    series_dir = final_dir / "00-系列整体"
    for img in _imgs_in(series_dir)[:2]:
        hero_refs.append({"path": str(img), "caption": "系列整体主视觉", "subcaption": img.stem, "mode": "cover"})

    # 2. 逐款 01-设计图 / 03-工程结构图 / 04-六面白底图
    if final_dir.is_dir():
        for sub in sorted(final_dir.iterdir()):
            if not sub.is_dir() or sub.name.startswith(".") or sub.name.startswith("00-"):
                continue
            m_sku = SKU_CODE_RE.search(sub.name)
            parts_n = sub.name.split("-")
            sku_code = m_sku.group(1).rstrip("-_") if m_sku else (parts_n[1] if len(parts_n) >= 3 and parts_n[0].isdigit() else sub.name)
            design_imgs = _imgs_in(sub / "01-设计图")
            eng_imgs = _imgs_in(sub / "03-工程结构图")
            six_dir = sub / "04-六面白底图"
            six_present = [fn for fn in V3_SIX_VIEW_FILES if (six_dir / fn).is_file()] if six_dir.is_dir() else []
            sku_assets[sku_code] = {
                "folder": str(sub.relative_to(root)),
                "designImages": [str(p) for p in design_imgs],
                "engineeringDrawings": [str(p) for p in eng_imgs],
                "sixViewCount": len(six_present),
                "sixViewsComplete": len(six_present) == len(V3_SIX_VIEW_FILES),
            }
            if eng_imgs:
                eng_skus.append(sku_code)
            if len(hero_refs) < 3 and design_imgs:
                hero_refs.append({"path": str(design_imgs[0]), "caption": f"{sku_code} · 产品设计图", "subcaption": "01-设计图", "mode": "cover"})
            if len(hero_refs) < 3 and eng_imgs:
                hero_refs.append({"path": str(eng_imgs[0]), "caption": f"{sku_code} · 工程结构图", "subcaption": "03-工程结构图", "mode": "contain"})

    manifest_p = design_stage / "过程" / "design-exploration-manifest.json"
    design_manifest = None
    if manifest_p.is_file():
        try:
            design_manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            design_manifest = None

    return {
        "skuAssets": sku_assets,
        "heroImageRefs": hero_refs[:3],
        "engineeringDrawingSkus": eng_skus,
        "designManifest": design_manifest,
    }


def build_v3_proposal_plan(
    series_name: str,
    skus: list[dict],
    channel_plan: dict | None = None,
    representative_skus: list[str] | None = None,
    scope: str = "full",
    stages: list[str] | None = None,
    audience: str = "internal",
    cooperation: dict | None = None,
    separate_stage_decks: bool = False,
    slides_override: list[dict] | None = None,
    bilateral_disclosure: dict | None = None,
    include_section_dividers: bool = False,
    project_root: Path | str | None = None,
    kpis: list[dict] | None = None,
    marketing_timeline: list[str] | None = None,
) -> dict:
    """生成新规范（3.0）纯白瑞士极简高奢画册 PPT 规划（统一受众过滤、SSOT 规划快照、画册母版节奏调度与项目目录自动收口）：
    - scope='full'（默认）：完整项目输出 1 份七章精简领导提案（8–12 页）及同源 PDF；
    - scope='stage'：仅输出指定阶段独立 PPTX（支持 separate_stage_decks=True 各出独立册），不强制七章、不反向触发其他阶段；
    - scope='cooperation'：仅输出合作报价/洽谈页（按 audience=internal/factory/channel/executor 重组字段）。
    """
    from v2.common import LAYOUT_V3, V3_PROPOSAL_CHAPTERS, build_v3_delivery_plan
    from v2.cooperation import (
        compute_three_party_economics,
        filter_disclosure,
        normalize_audience,
    )
    from v2.editorial import bw_minimal_theme, resolve_bw_overflow, select_bw_master
    from v2.planning_ssot import normalize_planning_snapshot

    eff_audience = normalize_audience(audience)
    theme = bw_minimal_theme()
    style_obj = {
        "routingLevel": "V3_BW_MINIMAL",
        "pptSkin": theme["skin"],
        "palette": theme["palette"],
        "fonts": theme["fonts"],
        "fontSizesPt": theme["fontSizesPt"],
        "grid": theme["grid"],
        "layoutStyle": {"presentation": "swiss", "bwMinimal": True, "imageBorderOnLight": False},
    }

    # 自动扫描项目目录（04 设计/结构/六面图 + 05 过程货盘 SSOT）
    scanned_assets = _scan_v3_project_assets(project_root)
    ssot_snap = normalize_planning_snapshot(
        {
            "seriesName": series_name,
            "skus": skus,
            "channelPlan": channel_plan,
            "cooperation": cooperation,
        },
        project_root=Path(project_root) if project_root else None,
    )
    eff_skus = list(skus or [])
    if not eff_skus and ssot_snap["skus"]:
        eff_skus = ssot_snap["skus"]

    # 单一真源复算合作数据（若传入原始未计算输入而非已算结果）
    coop_calc = None
    if isinstance(cooperation, dict) and cooperation:
        already_computed = bool(
            cooperation.get("calculationOrder")
            or cooperation.get("feeEvidence")
            or cooperation.get("feasibilityAssessment")
        )
        if not already_computed and any(k in cooperation for k in ("settlement", "ourSide", "factorySide", "channelSide", "reverseQuote")):
            coop_calc = compute_three_party_economics(cooperation)
        else:
            coop_calc = dict(cooperation)
    from decimal import Decimal as _D

    def _jsonable(obj):
        if isinstance(obj, _D):
            return format(obj, "f")
        if isinstance(obj, dict):
            return {k: _jsonable(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_jsonable(v) for v in obj]
        return obj

    coop_disclosed = (
        _jsonable(
            filter_disclosure(
                {
                    **(coop_calc or {}),
                    "seriesName": series_name,
                    "scope": scope,
                    "audience": eff_audience,
                    "settlementTerms": (cooperation or {}).get("settlementTerms"),
                    "servicePackage": (cooperation or {}).get("servicePackage"),
                    "pendingTerms": (cooperation or {}).get("pendingTerms"),
                },
                eff_audience,
                bilateral_disclosure=bilateral_disclosure or (cooperation or {}).get("bilateralDisclosure"),
            )
        )
        if coop_calc
        else None
    )

    def _collect_sku_image_refs() -> list[dict]:
        refs: list[dict] = list(scanned_assets["heroImageRefs"])
        for s in eff_skus:
            if not isinstance(s, dict):
                continue
            for img_k, cap_suffix in (("imagePath", "产品效果图"), ("designImage", "设计图"), ("engineeringDrawing", "工程结构图")):
                p_val = str(s.get(img_k) or "").strip()
                if p_val and len(refs) < 3 and not any(r.get("path") == p_val for r in refs):
                    code = str(s.get("sku") or s.get("id") or "").strip()
                    refs.append({
                        "path": p_val,
                        "caption": f"{code} · {cap_suffix}" if code else cap_suffix,
                        "subcaption": str(s.get("name") or ""),
                        "mode": "contain" if img_k == "engineeringDrawing" else "cover",
                    })
            for ref in (s.get("imageRefs") or []):
                if isinstance(ref, dict) and ref.get("path") and len(refs) < 3:
                    if not any(r.get("path") == ref["path"] for r in refs):
                        refs.append(dict(ref))
        return refs[:3]

    def _build_channel_table() -> dict | None:
        tiers = ssot_snap["tiers"]
        if not tiers:
            return None
        rows = []
        for t_code, info in tiers.items():
            t_skus = info.get("skus") or []
            rows.append([
                str(t_code),
                str(len(t_skus) or info.get("uniqueSkuCount", 0)),
                str(info.get("initialLaunchUnits", 0)),
                str(info.get("appointmentCount", 0)),
                str(info.get("netProductionUnits", 0)),
            ])
        shared_n = len(ssot_snap["sharedSkus"])
        excl_n = len(ssot_snap["exclusiveSkus"])
        total_init = sum(int(float(info.get("initialLaunchUnits") or 0)) for info in tiers.values())
        total_appt = sum(int(info.get("appointmentCount") or 0) for info in tiers.values())
        total_net = sum(int(float(info.get("netProductionUnits") or 0)) for info in tiers.values())
        rows.append([
            "合计（去重）",
            f"唯一{ssot_snap['seriesUniqueSkuCount']}/合{ssot_snap['channelSkuSum']}",
            str(total_init),
            str(total_appt),
            f"{total_net}（共{shared_n}/专{excl_n}）",
        ])
        return {
            "headers": ["渠道层级", "入选款数", "首批件数", "预约款数", "净生产/分布"],
            "rows": rows,
            "highlightRows": [len(rows) - 1],
        }

    def _build_series_kpis() -> list[dict]:
        if isinstance(kpis, list) and kpis:
            return kpis[:3]
        out_k: list[dict] = []
        uniq_n = ssot_snap["seriesUniqueSkuCount"] or len(eff_skus)
        if uniq_n > 0:
            ch_sum = ssot_snap["channelSkuSum"]
            sub_txt = f"跨级渠道合计 {ch_sum} 款（共用 {len(ssot_snap['sharedSkus'])} 款）" if ch_sum else "全系列去重唯一款号"
            out_k.append({"value": f"{uniq_n} 款", "label": "系列规划总款数", "sub": sub_txt})
        bu = ssot_snap.get("bottomUpSales") or (coop_calc or {}).get("bottomUpSales")
        if isinstance(bu, dict) and bu.get("consumerRetailSales") is not None:
            out_k.append({
                "value": f"{bu['consumerRetailSales']} 件",
                "label": "底向上预计实销",
                "sub": f"建议首铺 {bu.get('recommendedStoreAllocation', 0)} 件 · 月均 {bu.get('totalMonthlyConsumerUnits', 0)} 件",
            })
        elif ssot_snap["tiers"]:
            tot_init = sum(int(float(info.get("initialLaunchUnits") or 0)) for info in ssot_snap["tiers"].values())
            out_k.append({
                "value": f"{tot_init} 件",
                "label": "M1–M4 首铺件数",
                "sub": f"覆盖 {len(ssot_snap['tiers'])} 个渠道层级",
            })
        prices = []
        for s in ssot_snap["skus"]:
            rp = s.get("retailPrice")
            if rp not in ("", None):
                try:
                    prices.append(float(rp))
                except (TypeError, ValueError):
                    pass
        if prices:
            lo_p, hi_p = min(prices), max(prices)
            p_val = f"¥{int(round(lo_p)):,}" if abs(lo_p - hi_p) < 1 else f"¥{int(round(lo_p)):,}–{int(round(hi_p)):,}"
            out_k.append({"value": p_val, "label": "核心零售价带", "sub": "按 SSOT 规划价格带汇总"})
        elif len(out_k) < 3:
            out_k.append({"value": "7 章", "label": "全链路研发闭环", "sub": "先 04 产品设计后 05 产品规划"})
        return out_k[:3]

    def _finalize_slides(raw_slides: list[dict]) -> list[dict]:
        finalized = []
        for idx, raw_sl in enumerate(raw_slides, 1):
            sl = dict(raw_sl)
            sl["slideNo"] = idx
            sl["audience"] = eff_audience
            sl["disclosureScope"] = eff_audience
            sl["bwMaster"] = select_bw_master(sl)
            sl["layoutType"] = sl["bwMaster"]
            sl, overflow_actions = resolve_bw_overflow(sl)
            if overflow_actions:
                sl["overflowActions"] = overflow_actions
            sl.setdefault("footer", series_name)
            finalized.append(sl)
        return finalized

    def _build_cooperation_slide(slide_no: int, chapter_code: str = "05") -> dict:
        st = (coop_disclosed or {}).get("pieceSettlement") or {}
        our = (coop_disclosed or {}).get("ourSide") or {}
        ch = (coop_disclosed or {}).get("channelEconomics") or {}
        bilateral = (coop_disclosed or {}).get("bilateralDisclosure") or {}

        if eff_audience == "factory":
            free_n = st.get("freeUnits", "待议")
            start_k = st.get("startFromUnit", "待议")
            rate = st.get("unitRate")
            rate_txt = f"{rate} 元/件" if rate is not None else "待议"
            bullets = [
                f"分工：我方负责系列策划、设计与上市素材；贵方承担打版、试制与生产",
                f"计费：前 {free_n} 件免收设计服务费，第 {start_k} 件起 {rate_txt}，按期扣退货对账",
            ]
            if bilateral.get("disclosed"):
                bullets.append(f"双向服务说明：{bilateral.get('statement')}")
            rows = []
            for p in (st.get("periods") or [])[:4]:
                rows.append([
                    str(p.get("period", "")),
                    str(p.get("soldUnits", 0)),
                    str(p.get("validReturnedUnits", 0)),
                    str(p.get("cumulativeBillableUnits", 0)),
                    f"{p.get('periodFeeDelta', 0)} 元",
                ])
            tbl = (
                {"headers": ["周期", "售出", "退货", "累计计费件", "本期变动"], "rows": rows, "highlightRows": [len(rows) - 1]}
                if rows
                else None
            )
            return {
                "slideNo": slide_no,
                "chapterCode": chapter_code,
                "bwMaster": "cooperation_proposal" if tbl else "decision_page",
                "title": "三方合作与工厂结算建议",
                "bullets": bullets,
                **({"table": tbl} if tbl else {}),
                "notesSummary": "对厂洽谈版：仅含工厂端分工、起收门槛与结算测算，不含内部底价与我方利润。",
            }

        if eff_audience == "channel":
            pkg = (coop_disclosed or {}).get("servicePackage") or {}
            bullets = [
                f"采购与资金模式：{ch.get('procurementMode', '待约定')}（库存资金承担方：{ch.get('inventoryCapitalBearer', '待约定')}）",
                f"独立服务包：{pkg.get('deliverables', '选品组合、柜台摆位与上市推广素材')}，费用 {pkg.get('fee', '待议')}",
            ]
            if bilateral.get("disclosed"):
                bullets.append(f"双向服务说明：{bilateral.get('statement')}")
            rows = []
            if ch:
                rows.append(["预计净成交额", f"{ch.get('netGmv', 0)} 元"])
                rows.append(["渠道毛利", f"{ch.get('grossProfit', 0)} 元"])
                rows.append(["渠道项目贡献", f"{ch.get('projectContribution', 0)} 元"])
                rows.append(["渠道资金占用", f"{ch.get('channelCapitalOutlay', 0)} 元"])
            tbl = (
                {"headers": ["渠道经营指标", "测算值"], "rows": rows, "highlightRows": [2] if len(rows) > 2 else [0]}
                if rows
                else None
            )
            return {
                "slideNo": slide_no,
                "chapterCode": chapter_code,
                "bwMaster": "cooperation_proposal" if tbl else "decision_page",
                "title": "渠道选品支持与合作方案",
                "bullets": bullets,
                **({"table": tbl} if tbl else {}),
                "notesSummary": "对渠道洽谈版：仅含选品、上柜支持与渠道端测算，不含工厂底价与我方利润。",
            }

        # internal / executor
        base = our.get("baselineWithoutChannelFee") or {}
        be_units = (base.get("breakEven") or {}).get("breakEvenUnits")
        bullets = [
            f"起收规则：前 {st.get('freeUnits', '待议')} 件免收，第 {st.get('startFromUnit', '待议')} 件起 {st.get('unitRate', '待议')} 元/件（累计应计 {st.get('cumulativeAccruedFee', 0)} 元）",
            f"含已确认渠道费累计收入 {our.get('totalAccruedRevenue', 0)} 元，扣投入 {our.get('totalCost', 0)} 元后项目贡献 {our.get('projectContribution', 0)} 元",
            f"不利情景（无渠道费）：累计应计 {base.get('accruedRevenue', 0)} 元，距回本差 {base.get('remainingToBreakEven', 0)} 元（回本件数 {be_units if be_units is not None else '不可达'} 件）",
        ]
        rows = [
            ["工厂累计应计费", f"{our.get('factoryAccruedFee', 0)} 元"],
            ["已确认渠道服务费", f"{our.get('confirmedChannelFee', 0)} 元"],
            ["我方总投入", f"{our.get('totalCost', 0)} 元"],
            ["项目贡献（含渠道）", f"{our.get('projectContribution', 0)} 元"],
            ["无渠道费回本件数", f"{be_units if be_units is not None else '不可达'} 件"],
        ]
        return {
            "slideNo": slide_no,
            "chapterCode": chapter_code,
            "bwMaster": "cooperation_proposal",
            "title": "合作模式、回收门槛与保守情景",
            "bullets": bullets,
            "table": {"headers": ["内部经营指标", "测算结果"], "rows": rows, "highlightRows": [3]},
            "notesSummary": "内部决策版：含三方投入回收、回本件数与不含渠道费保守情景。",
        }

    # 自定义短样（如 4 页实测或专项定制）
    if isinstance(slides_override, list) and slides_override:
        final_slides = _finalize_slides(slides_override)
        return {
            "docType": "jewelry-v3-proposal-plan",
            "layoutVersion": LAYOUT_V3,
            "scope": scope,
            "stages": [str(s).strip().zfill(2) for s in (stages or []) if str(s).strip()],
            "audience": eff_audience,
            "requireSameSourcePdf": scope == "full",
            "fullProposalTriggered": scope == "full",
            "modelingTriggered": False,
            "videoTriggered": False,
            "forbidExtraEditions": True,
            "seriesName": series_name,
            "proposalPptx": f"08-整体提案/最终结果/{series_name}-{eff_audience}.pptx",
            "proposalPdf": f"08-整体提案/最终结果/{series_name}-{eff_audience}.pdf" if scope == "full" else None,
            "chapters": [],
            "planningSourceHash": ssot_snap["sourceHash"],
            "cooperationSummary": coop_disclosed,
            "slideCount": len(final_slides),
            "slides": final_slides,
            "style": style_obj,
        }

    if scope == "cooperation":
        slides = [
            {
                "slideNo": 1,
                "chapterCode": "00",
                "bwMaster": "text_cover",
                "title": f"{series_name} · 合作方案",
                "subtitle": f"受众：{'内部领导' if eff_audience == 'internal' else '工厂洽谈' if eff_audience == 'factory' else '品牌与渠道' if eff_audience == 'channel' else '项目执行'}",
                "bullets": [],
            },
            _build_cooperation_slide(2, "05"),
        ]
        final_slides = _finalize_slides(slides)
        return {
            "docType": "jewelry-v3-proposal-plan",
            "layoutVersion": LAYOUT_V3,
            "scope": "cooperation",
            "stages": [],
            "audience": eff_audience,
            "requireSameSourcePdf": False,
            "fullProposalTriggered": False,
            "modelingTriggered": False,
            "videoTriggered": False,
            "forbidExtraEditions": True,
            "seriesName": series_name,
            "proposalPptx": f"05-产品规划/最终结果/{series_name}-合作方案-{eff_audience}.pptx",
            "proposalPdf": None,
            "chapters": [],
            "planningSourceHash": ssot_snap["sourceHash"],
            "cooperationSummary": coop_disclosed,
            "slideCount": len(final_slides),
            "slides": final_slides,
            "style": style_obj,
        }

    sku_img_refs = _collect_sku_image_refs()
    ch_table = _build_channel_table()
    series_kpis = _build_series_kpis()

    if scope == "stage":
        req_stages = [str(s).strip().zfill(2) for s in (stages or []) if str(s).strip()]
        chapter_map = {c: (t, d) for c, t, d in V3_PROPOSAL_CHAPTERS}
        if not req_stages:
            raise ValueError("scope='stage' 必须显式指定 stages（如 ['02', '04']）")
        unknown = [c for c in req_stages if c not in chapter_map]
        if unknown:
            raise ValueError(f"未知阶段编号：{unknown}（可选：{sorted(chapter_map)}）")

        if separate_stage_decks and len(req_stages) > 1:
            sub_decks = [
                build_v3_proposal_plan(
                    series_name,
                    eff_skus,
                    channel_plan=channel_plan,
                    representative_skus=representative_skus,
                    scope="stage",
                    stages=[st_code],
                    audience=eff_audience,
                    cooperation=cooperation if st_code == "05" else None,
                    separate_stage_decks=False,
                    bilateral_disclosure=bilateral_disclosure,
                    include_section_dividers=include_section_dividers,
                    project_root=project_root,
                    kpis=kpis,
                    marketing_timeline=marketing_timeline,
                )
                for st_code in req_stages
            ]
            return {
                "docType": "jewelry-v3-stage-deck-bundle",
                "layoutVersion": LAYOUT_V3,
                "scope": "stage",
                "separateStageDecks": True,
                "stages": req_stages,
                "audience": eff_audience,
                "requireSameSourcePdf": False,
                "fullProposalTriggered": False,
                "modelingTriggered": "04" in req_stages,
                "videoTriggered": "07" in req_stages,
                "seriesName": series_name,
                "planningSourceHash": ssot_snap["sourceHash"],
                "decks": sub_decks,
                "style": style_obj,
            }

        bp_data = load_blueprints().get("v3ProposalBlueprint", {}).get("stageDeckBlueprints", {})
        chapters = [{"code": c, "title": chapter_map[c][0], "stageDir": chapter_map[c][1]} for c in req_stages]
        label = "与".join(chapter_map[c][0] for c in req_stages)
        stage_dir = chapter_map[req_stages[-1]][1]
        if len(req_stages) == 1 and req_stages[0] in bp_data:
            fn = bp_data[req_stages[0]]["filenamePattern"].replace("{seriesName}", series_name)
            stage_pptx = f"{stage_dir}/最终结果/{fn}"
        else:
            stage_pptx = f"{stage_dir}/最终结果/{series_name}-{label}方案.pptx"

        slides: list[dict] = []
        if len(req_stages) > 1:
            slides.append({
                "slideNo": 1,
                "chapterCode": "00",
                "bwMaster": "text_cover",
                "title": f"{series_name} · {label}方案",
                "subtitle": f"专项阶段交付（{', '.join(req_stages)}）",
                "bullets": [],
            })
        for ch in chapters:
            if include_section_dividers and len(req_stages) > 1:
                slides.append({
                    "chapterCode": ch["code"],
                    "bwMaster": "section_divider",
                    "title": ch["title"],
                    "titleEn": f"STAGE {ch['code']}",
                    "bullets": [],
                })
            st_bp = bp_data.get(ch["code"])
            st_slides = (st_bp or {}).get("slides") or []
            if st_slides:
                for raw_idx, tpl in enumerate(st_slides):
                    if len(req_stages) > 1 and raw_idx == 0 and tpl.get("bwMaster") == "text_cover":
                        continue
                    sl_item = {
                        "chapterCode": ch["code"],
                        "bwMaster": tpl.get("bwMaster", "decision_page"),
                        "title": str(tpl.get("title", "")).replace("{seriesName}", series_name),
                        "bullets": [str(b).replace("{seriesName}", series_name) for b in (tpl.get("bullets") or [])],
                    }
                    if tpl.get("subtitle"):
                        sl_item["subtitle"] = str(tpl["subtitle"]).replace("{seriesName}", series_name)
                    if ch["code"] == "04" and sl_item["bwMaster"] in ("series_selection", "single_hero") and sku_img_refs:
                        sl_item["imageRefs"] = sku_img_refs if sl_item["bwMaster"] == "series_selection" else sku_img_refs[:1]
                    if ch["code"] == "05" and "分级渠道布局" in sl_item["title"] and ch_table:
                        sl_item["table"] = ch_table
                    if ch["code"] == "05" and sl_item["bwMaster"] == "cooperation_proposal" and coop_disclosed:
                        sl_item = _build_cooperation_slide(len(slides) + 1, "05")
                    slides.append(sl_item)
            else:
                slides.append({
                    "chapterCode": ch["code"],
                    "title": f"{ch['code']} {ch['title']}",
                    "bullets": [f"核心结论与业务明细见 {ch['stageDir']}/最终结果/"],
                })
        final_slides = _finalize_slides(slides)
        suggested_range = (bp_data.get(req_stages[0]) or {}).get("suggestedSlideRange") if len(req_stages) == 1 else [len(final_slides), len(final_slides)]
        return {
            "docType": "jewelry-v3-proposal-plan",
            "layoutVersion": LAYOUT_V3,
            "scope": "stage",
            "stages": req_stages,
            "audience": eff_audience,
            "requireSameSourcePdf": False,
            "fullProposalTriggered": False,
            "modelingTriggered": "04" in req_stages,
            "videoTriggered": "07" in req_stages,
            "forbidExtraEditions": True,
            "suggestedSlideRange": suggested_range,
            "seriesName": series_name,
            "proposalPptx": stage_pptx,
            "proposalPdf": None,
            "chapters": chapters,
            "planningSourceHash": ssot_snap["sourceHash"],
            "scannedProjectAssets": scanned_assets["skuAssets"] if project_root else None,
            "cooperationSummary": coop_disclosed,
            "slideCount": len(final_slides),
            "slides": final_slides,
            "style": style_obj,
        }

    delivery = build_v3_delivery_plan(series_name, eff_skus, scope="full")
    sku_codes = [e["sku"] for e in delivery["skuDeliverables"]]
    if representative_skus is not None:
        rep_skus = [s for s in representative_skus if s in sku_codes]
    elif scanned_assets["engineeringDrawingSkus"]:
        rep_skus = [s for s in scanned_assets["engineeringDrawingSkus"] if s in sku_codes][:2] or sku_codes[:1]
    else:
        hero_skus = [
            str(s.get("sku") or s.get("id") or "").strip()
            for s in eff_skus
            if str(s.get("role") or s.get("operatingRole") or "").strip() == "主推款"
        ]
        rep_skus = [s for s in hero_skus if s in sku_codes][:2] or sku_codes[:1]

    section_divider_en = {
        "04": "Design & 3D",
        "05": "Product Planning",
        "07": "Marketing",
    }
    chapters = []
    slides = [
        {
            "slideNo": 1,
            "chapterCode": "00",
            "bwMaster": "text_cover",
            "title": f"{series_name}整体研发提案",
            "subtitle": f"唯一款数 {len(sku_codes)} 款 · 七章单册",
            "bullets": [],
        }
    ]
    for ch in delivery["chapters"]:
        if include_section_dividers and ch["code"] in section_divider_en:
            slides.append({
                "chapterCode": ch["code"],
                "bwMaster": "section_divider",
                "title": ch["title"],
                "titleEn": section_divider_en[ch["code"]],
                "bullets": [],
            })
        item = dict(ch)
        bullets = [f"明细留存：{ch['stageDir']}/最终结果/"]
        tbl = None
        master_hint = None
        extra_fields: dict = {}

        if ch["code"] == "01" and series_kpis:
            master_hint = "kpi_metrics"
            extra_fields["kpis"] = series_kpis
            extra_fields["subtitle"] = f"研发目标与核心指标基线 · 明细见 {ch['stageDir']}/最终结果/"
        elif ch["code"] == "04":
            item["focus"] = ["系列全貌", "主推款", "设计亮点", "代表性结构图"]
            item["representativeDrawingSkus"] = rep_skus
            item["engineeringDrawingSkus"] = rep_skus
            item["engineeringDrawingDirs"] = {e["sku"]: e["engineeringDrawingDir"] for e in delivery["skuDeliverables"]}
            item["sixViewCount"] = delivery["counts"]["sixViewWhiteRenders"]
            if scanned_assets["skuAssets"]:
                item["scannedAssetStatus"] = scanned_assets["skuAssets"]
            bullets.append(f"代表性结构图：{', '.join(rep_skus)}")
            if len(sku_img_refs) >= 2:
                master_hint = "series_selection"
                extra_fields["imageRefs"] = sku_img_refs
                extra_fields["subtitle"] = f"系列全貌与代表性结构图（{', '.join(rep_skus)}）"
            elif len(sku_img_refs) == 1:
                master_hint = "single_hero"
                extra_fields["imageRefs"] = sku_img_refs
            else:
                master_hint = "decision_page"
        elif ch["code"] == "05":
            item["seriesUniqueSkuCount"] = ssot_snap["seriesUniqueSkuCount"] or len(sku_codes)
            item["channelSkuSum"] = ssot_snap["channelSkuSum"] or len(sku_codes)
            item["sharedSkus"] = ssot_snap["sharedSkus"]
            item["exclusiveSkus"] = ssot_snap["exclusiveSkus"]
            bullets.append(f"唯一款数 {item['seriesUniqueSkuCount']} / 渠道款数合计 {item['channelSkuSum']}")
            if ch_table:
                master_hint = "channel_economics"
                tbl = ch_table
        elif ch["code"] == "07":
            item["marketingOutputs"] = delivery["marketingOutputs"]
            master_hint = "timeline"
            extra_fields["milestones"] = list(marketing_timeline) if marketing_timeline else [
                "发布｜核心母形主视觉与首铺造势",
                "推广｜15–20s 4K 纯音乐展示片与新媒体扩散",
                "销售｜M1–M4 终端陈列试戴与预约转化",
                "复购｜年度限量衍生与会员回访",
            ]
            extra_fields["subtitle"] = "长期主线、四阶段节奏与 5 项监测指标"

        chapters.append(item)
        sl_obj = {
            "chapterCode": ch["code"],
            "title": f"{ch['code']} {ch['title']}",
            "bullets": bullets,
            **({"bwMaster": master_hint} if master_hint else {}),
            **({"table": tbl} if tbl else {}),
            **extra_fields,
        }
        slides.append(sl_obj)
    if coop_disclosed:
        slides.append(_build_cooperation_slide(len(slides) + 1, "05"))
    slides.append({
        "chapterCode": "08",
        "bwMaster": "decision_page",
        "title": "关键决策与放行清单",
        "bullets": ["确认系列基本型、渠道规划、包装陈列与推广排期", "详表与逐款工程图纸均留存对应中文业务目录"],
    })
    final_slides = _finalize_slides(slides)
    return {
        "docType": "jewelry-v3-proposal-plan",
        "layoutVersion": delivery["layoutVersion"],
        "workflowOrder": "design-before-planning",
        "scope": "full",
        "stages": [c["code"] for c in chapters],
        "audience": eff_audience,
        "includeSectionDividers": bool(include_section_dividers),
        "requireSameSourcePdf": True,
        "fullProposalTriggered": True,
        "suggestedSlideRange": [8, 12],
        "flexiblePagination": True,
        "presentationStyle": "结论优先、大图为主、文字精简，黑白极简画册排版",
        "detailedDataLocation": "详细成本、商品规划、工程参数、市场调研、营销执行明细保留在对应业务文件夹",
        "forbidExtraEditions": True,
        "seriesName": series_name,
        "proposalPptx": delivery["proposalPptx"],
        "proposalPdf": delivery["proposalPdf"],
        "chapters": chapters,
        "chapter04RepresentativeDrawingSkus": rep_skus,
        "chapter04DrawingSkus": rep_skus,
        "chapter05RepresentativeDrawingSkus": rep_skus,
        "chapter05DrawingSkus": rep_skus,
        "requiredFolderDrawingSkus": sku_codes,
        "planningSourceHash": ssot_snap["sourceHash"],
        "scannedProjectAssets": scanned_assets["skuAssets"] if project_root else None,
        "cooperationSummary": coop_disclosed,
        "counts": delivery["counts"],
        "slideCount": len(final_slides),
        "slides": final_slides,
        "style": style_obj,
    }


def load_presets() -> dict:
    return expand_presets_config(json.loads(PRESETS_PATH.read_text(encoding="utf-8")))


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


def _normalize_guard_text(text: str) -> str:
    return ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", text or ""))


def _has_need_unlock(text: str) -> bool:
    return bool(NEED_UNLOCK_RE.search(_normalize_guard_text(text)))


def _is_placeholder_value(val: str) -> bool:
    s = _normalize_guard_text(val).strip()
    if not s:
        return True
    if s.upper() in {v.upper() for v in UNFILLED_LITERAL_VALUES}:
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
    if _is_placeholder_value(cleaned_title) or "[系列" in _normalize_guard_text(cleaned_title):
        cleaned_title = "[UNKNOWN]"

    cid_match = re.search(r"\b(COL-[A-Za-z0-9_-]+)\b", title_line or text[:400])
    collection_id = cid_match.group(1) if cid_match else ""

    head_lines = "\n".join(text.splitlines()[:12])
    rev_match = re.search(r"版本[：:]\s*`?([^`|\n]+)`?", head_lines)
    revision_val = rev_match.group(1).strip() if rev_match else ""
    if _is_placeholder_value(revision_val):
        revision_val = ""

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
        "collectionId": collection_id,
        "revision": revision_val,
        "collectionTitle": cleaned_title,
        "briefStatus": parse_brief_status(text),
        "goldBenchmark": gold_ref,
        "category": _field("目标赛道与品类"),
        "positioning": _field("品牌定位一句话"),
        "launchChannel": _field("首发渠道与上市节点"),
        "philosophy": _field("视觉哲学与母形 DNA"),
    }


def isolate_meta_need_unlock(meta: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Strip any [NEED_UNLOCK] statements from collection meta so cover/preview HTML never leaks them."""
    clean = dict(meta)
    unlocks: list[str] = []
    for key in ("collectionTitle", "goldBenchmark", "category", "positioning", "launchChannel", "philosophy"):
        val = str(clean.get(key) or "")
        if _has_need_unlock(val):
            if val not in unlocks:
                unlocks.append(val)
            clean[key] = "[待解锁见备注]"
    return clean, unlocks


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

    from v2.editorial import tokens,palette
    ppt_skin=tokens()["colors"]["defaultSkin"]
    effective_palette=palette(ppt_skin)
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
            brand = vi_parsed["palette"]
            effective_typo = vi_parsed["typography"]
            vi_override_info = {
                "applied": True,
                "brandPalette": brand,
                "detectedHexColors": vi_parsed["detectedHexColors"],
                "preservedLayoutPreset": base_preset["id"],
            }
            routing_reason += "；检测到 §7 正式冻结系列 VI 与双语字体角色，保留品牌原色供实物核对，演示色板独立"

            body_cr = contrast_ratio(brand["textPrimary"], brand["bg"])
            accent_cr = contrast_ratio(brand["accent"], brand["bg"])
            min_body = float(policy["viOverride"]["minBodyContrast"])
            min_large = float(policy["viOverride"]["minLargeTextContrast"])
            if body_cr < min_body:
                suggested = "#F4EFE6" if is_dark_hex(brand["bg"]) else "#1A1A18"
                warnings.append(
                    f"[VI_CONTRAST_WARN] 二级 VI 正文对比度 {body_cr}:1 低于 WCAG {min_body}:1"
                    f"（底色 {brand['bg']} vs 主字 {brand['textPrimary']}），"
                    f"未静默篡改品牌色，建议人工确认加深/提亮主字至 {suggested}"
                )
            if accent_cr < min_large:
                warnings.append(
                    f"[VI_CONTRAST_WARN] 二级 VI 强调色 {brand['accent']} 与底色 {brand['bg']} "
                    f"对比度 {accent_cr}:1 低于大标题 {min_large}:1 门槛，建议仅作非文字细线装饰或人工微调明度"
                )

    return {
        "routingLevel": routing_level,
        "basePresetId": base_preset["id"],
        "basePresetLabel": base_preset["label"],
        "reason": routing_reason,
        "pptSkin": ppt_skin,
        "palette": effective_palette,
        "typography": effective_typo,
        "layoutStyle": base_preset["layoutStyle"],
        "antiSlopBlacklist": cfg["antiSlopBlacklist"],
        "viOverride": vi_override_info,
        "scores": score_board,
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


def _png_check_palette_indices(row: bytearray, width: int, bit_depth: int, plte_entries: int) -> bool:
    return _shared_check_png_palette_indices(row, width, bit_depth, plte_entries)[0]


def _decode_png_verified_wh(data: bytes) -> tuple[int, int] | None:
    """Pure-stdlib strict RFC 2083 PNG verification:
    8B signature, sole first 13B IHDR (compression=0, filter=0, interlace in 0/1, legal color_type/bit_depth),
    all chunk CRC-32, contiguous IDAT, PLTE ordering/length/index bounds, zero-length IEND with no trailing bytes,
    bounded streaming zlib EOF, and full scanline unfiltering (including Adam7 7-pass).
    """
    n = len(data)
    if n < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    saw_ihdr = False
    saw_iend = False
    saw_plte = False
    plte_entries = 0
    idat_state = 0  # 0=before IDAT, 1=in contiguous IDAT run, 2=after IDAT run
    w = h = bit_depth = color_type = comp_method = filter_method = interlace = 0
    idat_chunks: list[bytes] = []
    while pos < n:
        if pos + 8 > n:
            return None
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        pos += 8
        if length > 0x7FFFFFFF or length > 64 * 1024 * 1024 or pos + length + 4 > n:
            return None
        if not ctype.isalpha():
            return None
        if not (ctype[0] & 0x20) and ctype not in (b"IHDR", b"PLTE", b"IDAT", b"IEND"):
            return None
        payload = data[pos : pos + length]
        pos += length
        expected_crc = struct.unpack(">I", data[pos : pos + 4])[0]
        pos += 4
        if (zlib.crc32(ctype + payload) & 0xFFFFFFFF) != expected_crc:
            return None
        if not saw_ihdr:
            if ctype != b"IHDR" or length != 13:
                return None
            w, h, bit_depth, color_type, comp_method, filter_method, interlace = struct.unpack(">IIBBBBB", payload)
            if w <= 0 or h <= 0 or w > 16384 or h > 16384 or (w * h) > 64_000_000:
                return None
            if comp_method != 0 or filter_method != 0 or interlace not in (0, 1):
                return None
            if color_type not in _PNG_ALLOWED_BIT_DEPTHS or bit_depth not in _PNG_ALLOWED_BIT_DEPTHS[color_type]:
                return None
            saw_ihdr = True
            continue
        if ctype == b"IHDR":
            return None
        if ctype == b"IDAT":
            if idat_state == 2:
                return None
            idat_state = 1
            idat_chunks.append(payload)
            continue
        if idat_state == 1:
            idat_state = 2
        if ctype == b"PLTE":
            if saw_plte or idat_state != 0 or color_type in (0, 4):
                return None
            if length < 3 or length > 768 or (length % 3) != 0:
                return None
            plte_entries = length // 3
            if color_type == 3 and plte_entries > (1 << bit_depth):
                return None
            saw_plte = True
        elif ctype == b"IEND":
            if length != 0 or pos != n:
                return None
            saw_iend = True
            break

    if not (saw_ihdr and saw_iend and idat_chunks) or pos != n:
        return None
    if color_type == 3 and not saw_plte:
        return None

    bits_per_pixel = _PNG_CHANNELS[color_type] * bit_depth
    filter_bpp = max(1, (bits_per_pixel + 7) // 8)
    if interlace == 0:
        passes = [(w, h)]
    else:
        passes = []
        for x0, y0, dx, dy in _PNG_ADAM7_PASSES:
            pw = (w - x0 + dx - 1) // dx if w > x0 else 0
            ph = (h - y0 + dy - 1) // dy if h > y0 else 0
            if pw > 0 and ph > 0:
                passes.append((pw, ph))

    pass_idx = 0
    row_in_pass = 0
    cur_pw, cur_ph = passes[0]
    cur_row_data_len = (cur_pw * bits_per_pixel + 7) // 8
    cur_scanline_len = 1 + cur_row_data_len
    prev_row = bytearray(cur_row_data_len)
    done_passes = False

    def _consume_buf(buf: bytearray) -> bool:
        nonlocal pass_idx, row_in_pass, cur_pw, cur_ph, cur_row_data_len, cur_scanline_len, prev_row, done_passes
        while not done_passes and len(buf) >= cur_scanline_len:
            raw_row = buf[:cur_scanline_len]
            del buf[:cur_scanline_len]
            unfiltered = _png_unfilter_scanline(raw_row, prev_row, filter_bpp)
            if unfiltered is None:
                return False
            if color_type == 3 and not _png_check_palette_indices(unfiltered, cur_pw, bit_depth, plte_entries):
                return False
            prev_row = unfiltered
            row_in_pass += 1
            if row_in_pass == cur_ph:
                pass_idx += 1
                row_in_pass = 0
                if pass_idx == len(passes):
                    done_passes = True
                    break
                cur_pw, cur_ph = passes[pass_idx]
                cur_row_data_len = (cur_pw * bits_per_pixel + 7) // 8
                cur_scanline_len = 1 + cur_row_data_len
                prev_row = bytearray(cur_row_data_len)
        if done_passes and len(buf) > 0:
            return False
        return True

    decomp = zlib.decompressobj()
    buf = bytearray()
    try:
        for idx_c, chunk in enumerate(idat_chunks):
            if decomp.eof and len(chunk) > 0:
                return None
            off = 0
            clen = len(chunk)
            while off < clen or decomp.unconsumed_tail:
                if decomp.eof:
                    return None
                if decomp.unconsumed_tail:
                    src_b = decomp.unconsumed_tail
                else:
                    src_b = chunk[off : off + 16384]
                    off += len(src_b)
                need = 1 if done_passes else max(1, cur_scanline_len - len(buf))
                piece = decomp.decompress(src_b, need)
                if piece:
                    if done_passes:
                        return None
                    buf.extend(piece)
                    if not _consume_buf(buf):
                        return None
                if decomp.eof:
                    if decomp.unused_data or decomp.unconsumed_tail or off < clen:
                        return None
                    if any(len(c) > 0 for c in idat_chunks[idx_c + 1 :]):
                        return None
                    break
        while not decomp.eof:
            need = 1 if done_passes else max(1, cur_scanline_len - len(buf))
            tail = decomp.flush(need)
            if not tail:
                break
            if done_passes:
                return None
            buf.extend(tail)
            if not _consume_buf(buf):
                return None
        extra_tail = decomp.flush(1)
        if extra_tail:
            return None
    except zlib.error:
        return None
    if not done_passes or len(buf) != 0 or not decomp.eof or decomp.unused_data or decomp.unconsumed_tail:
        return None
    return (w, h)


def probe_image_size_strict(img_path: Path) -> tuple[dict | None, str]:
    """P0-N06: Pure-stdlib full-stream pixel-verified raster validator.
    Formal evidence ONLY accepts full-decoded PNG (CRC-32 + streaming zlib + EOF + IEND).
    Header-only JPEG/WebP (including 21-byte scanless fake JPEG) are strictly rejected.
    """
    if img_path.is_symlink():
        return None, "图像路径禁止为符号链接"
    if not img_path.is_file():
        return None, "图像文件不存在"
    try:
        data = img_path.read_bytes()
    except OSError as exc:
        return None, f"无法读取图像字节：{exc}"
    if len(data) < 20:
        return None, f"图像文件体积过小（{len(data)} 字节），非合法可解码 PNG"
    ext = img_path.suffix.lower()
    if data[:8] == b"\x89PNG\r\n\x1a\n" or ext == ".png":
        wh = _decode_png_verified_wh(data)
        if wh:
            return {"width": wh[0], "height": wh[1], "aspect": round(wh[0] / wh[1], 4), "format": "PNG"}, ""
        return None, "PNG 像素流全量解码校验失败（疑似截断、CRC 损坏或伪造文件）"
    if data[:2] == b"\xff\xd8" or ext in (".jpg", ".jpeg"):
        return None, "纯标准库环境无法完成 JPEG 像素级真解码，正式证据禁止凭 JPEG 文件头获取资格，请转无损 PNG 提交"
    if (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or ext == ".webp":
        return None, "纯标准库环境无法完成 WebP 像素级真解码，正式证据禁止凭 WebP 文件头获取资格，请转无损 PNG 提交"
    return None, f"不支持或无法完成像素解码的图像格式（后缀={ext or '无'}），请转无损 PNG 提交"


def probe_image_size(img_path: Path) -> dict | None:
    """Strict pixel-verified PNG validator; returns None for header-only JPEG/WebP or corrupt images."""
    dims, _ = probe_image_size_strict(img_path)
    return dims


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
    """Separate verified content lines from process/audit logs and full [NEED_UNLOCK] statements (NFKC-aware)."""
    clean_lines: list[str] = []
    log_lines: list[str] = []
    unlock_statements: list[str] = []
    for raw in (section_text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if _has_need_unlock(s):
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
    # Protect trailing table continuation suffix like （1/3）
    tail_suffix = ""
    m_suf = TAIL_PAGE_SUFFIX_RE.search(s)
    if m_suf:
        tail_suffix = m_suf.group(1)
        s = s[: m_suf.start()].strip()
    if count_cjk(s) <= max_cjk:
        return f"{s}{tail_suffix}"
    no_paren = re.sub(r"[（(][^）)]{2,}[）)]", "", s).strip()
    no_paren = re.sub(r"\s+", " ", no_paren).rstrip(" ·：:、，,")
    if no_paren and count_cjk(no_paren) <= max_cjk:
        return f"{no_paren}{tail_suffix}"
    return f"{_safe_truncate_by_cjk(no_paren or s, max_cjk)}{tail_suffix}"


def compress_bullet_point(text: str, max_cjk: int = MAX_BULLET_CJK) -> tuple[str | None, str | None]:
    """Compress a bullet safely.
    Returns (slide_bullet, withheld_unlock_statement).
    If the text carries [NEED_UNLOCK...] (half-width or full-width NFKC) or [UNVERIFIED_NEEDS_BENCH_TEST],
    returns (None, full_text) so tags are NEVER stripped onto slides!
    """
    raw = (text or "").strip()
    if not raw:
        return None, None
    if _has_need_unlock(raw):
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
    """Deterministically parse the fixed 5-heading report summary section from a formal stage Markdown doc.
    Enforces exact heading match (no prefix match like `## 汇报结论草稿`), rejects [UNKNOWN]-only shells,
    and validates strict 10-tier asset enum T01..T10 without auto-promoting missing/invalid tiers to T05.
    """
    if doc_path is None or not doc_path.is_file():
        return None
    text = doc_path.read_text(encoding="utf-8")
    req_headings = list(
        blueprints.get("requiredSummaryHeadings")
        or ["## 汇报结论", "## 关键数据", "## 精选素材", "## 待决策项", "## 证据来源"]
    )
    req_set = set(req_headings)
    buckets: dict[str, list[str]] = {h: [] for h in req_headings}
    seen_headings: set[str] = set()
    current: str | None = None
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("## "):
            norm_h = re.sub(r"\s+", " ", s).strip()
            if norm_h in req_set:
                current = norm_h
                seen_headings.add(norm_h)
            else:
                current = None
            continue
        if current is not None and s:
            buckets[current].append(s)

    def _clean_items(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
        items: list[str] = []
        logs: list[str] = []
        unlocks: list[str] = []
        for ln in lines:
            if _has_need_unlock(ln):
                unlocks.append(re.sub(r"^[-*]\s*", "", ln).strip())
                continue
            if PROCESS_LOG_LINE_RE.search(ln):
                logs.append(ln[:160])
                continue
            body = re.sub(r"^[-*]\s*", "", ln).strip()
            if not body:
                continue
            norm_body = _normalize_guard_text(body)
            if _is_placeholder_value(norm_body) or re.fullmatch(r"\[UNKNOWN(?::[^\]]*)?\]", norm_body, re.IGNORECASE):
                continue
            items.append(body)
        return items, logs, unlocks

    conclusions, l1, u1 = _clean_items(buckets["## 汇报结论"])
    key_data_raw, l2, u2 = _clean_items(buckets["## 关键数据"])
    assets_raw, l3, u3 = _clean_items(buckets["## 精选素材"])
    decisions, l4, u4 = _clean_items(buckets["## 待决策项"])
    sources, l5, u5 = _clean_items(buckets["## 证据来源"])

    kv_data: list[dict] = []
    key_data_table_rows: list[list[str]] = []
    for item in key_data_raw:
        if item.startswith("|"):
            if re.match(r"^\|[\s:\-|]+\|$", item):
                continue
            cols = [c.strip().strip("`") for c in item.strip("|").split("|")]
            if cols and not any(h in cols[0] for h in ("指标", "维度", "字段", "项目")):
                if any(c and not _is_placeholder_value(c) for c in cols):
                    key_data_table_rows.append(cols)
            continue
        parts = re.split(r"[：:]", item, maxsplit=1)
        if len(parts) == 2:
            k = re.sub(r"\*", "", parts[0]).strip()
            v_all = parts[1].strip()
            v_parts = [p.strip() for p in v_all.split("|")]
            val_clean = v_parts[0]
            if k and val_clean and not _is_placeholder_value(val_clean) and not re.search(r"\[UNKNOWN(?::[^\]]*)?\]", _normalize_guard_text(val_clean), re.IGNORECASE):
                kv_data.append({"label": k, "value": val_clean, "note": v_parts[1] if len(v_parts) > 1 else ""})

    assets: list[dict] = []
    invalid_assets: list[dict] = []
    tier_lookup = {str(t["code"]).upper(): str(t["label"]) for t in (blueprints.get("assetAuthenticityTiers") or [])}
    for item in assets_raw:
        if item.startswith("|") and re.match(r"^\|[\s:\-|]+\|$", item):
            continue
        cols = [c.strip().strip("`") for c in item.strip("|").split("|")]
        if len(cols) >= 2 and not any(h in cols[0] for h in ("角色", "素材角色", "编号")):
            if _is_placeholder_value(cols[0]) or _is_placeholder_value(cols[1]):
                continue
            raw_tier = _normalize_guard_text(cols[2]).strip().upper() if len(cols) >= 3 else ""
            if raw_tier in tier_lookup:
                assets.append({
                    "role": cols[0],
                    "path": cols[1],
                    "tierCode": raw_tier,
                    "tierLabel": tier_lookup[raw_tier],
                    "tierValid": True,
                    "note": cols[3] if len(cols) >= 4 else "",
                })
            else:
                invalid_assets.append({
                    "role": cols[0],
                    "path": cols[1],
                    "rawTier": raw_tier or "[MISSING]",
                    "reason": "MISSING_ASSET_TIER" if not raw_tier else f"INVALID_ASSET_TIER:{raw_tier}",
                })

    section_has_substantive = {
        "## 汇报结论": bool(conclusions),
        "## 关键数据": bool(kv_data or key_data_table_rows),
        "## 精选素材": bool(assets),
        "## 待决策项": bool(decisions),
        "## 证据来源": bool(sources),
    }
    present_headings = [h for h in req_headings if h in seen_headings and section_has_substantive.get(h, False)]
    empty_headings = [h for h in req_headings if h in seen_headings and not section_has_substantive.get(h, False)]
    missing_headings = [h for h in req_headings if h not in present_headings]
    return {
        "path": str(doc_path),
        "presentHeadings": present_headings,
        "emptyHeadings": empty_headings,
        "missingHeadings": missing_headings,
        "conclusions": conclusions,
        "keyData": kv_data,
        "keyDataTableRows": key_data_table_rows,
        "assets": assets,
        "invalidAssets": invalid_assets,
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


def parse_brief_families(sections: dict[str, str], brief_skus: list[dict], bom_budget: dict | None = None, stage_summaries: dict[str, dict] | None = None) -> list[str]:
    families: list[str] = []
    for k in ("3", "4", "5"):
        for m in re.finditer(r"产品家族[：:]\s*([^\n]+)", sections.get(k, "")):
            for tok in re.split(r"[、,/，|]+", m.group(1)):
                t = tok.strip().strip("`* ")
                if t and not _is_placeholder_value(t) and t not in families:
                    families.append(t)
    if isinstance(bom_budget, dict) and isinstance(bom_budget.get("skus"), list):
        for item in bom_budget["skus"]:
            if isinstance(item, dict):
                fam = str(item.get("family") or item.get("productFamily") or "").strip()
                if fam and not _is_placeholder_value(fam) and fam not in families:
                    families.append(fam)
    if stage_summaries and "03" in stage_summaries:
        for kv in stage_summaries["03"].get("keyData") or []:
            if "家族" in str(kv.get("label", "")):
                for tok in re.split(r"[、,/，|]+", str(kv.get("value", ""))):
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


def _run_sibling_json(script_path: Path, cli_args: list[str]) -> tuple[int, dict | None, str]:
    """Invoke sibling domain-pack CLI read-only with -B (zero shared .py modules, zero __pycache__)."""
    if not script_path.is_file():
        return 2, None, f"未找到同级校验脚本：{script_path}"
    proc = subprocess.run(
        [sys.executable, "-B", str(script_path), *cli_args, "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    out = (proc.stdout or "").strip()
    if not out:
        return proc.returncode, None, (proc.stderr or "").strip()[:240]
    try:
        parsed = json.loads(out)
    except ValueError as exc:
        return proc.returncode, None, f"同级脚本 JSON 解析失败：{exc}"
    return proc.returncode, parsed if isinstance(parsed, dict) else None, (proc.stderr or "").strip()[:240]


def _index_bom_report_items(report: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not isinstance(report, dict):
        return out
    if isinstance(report.get("results"), list):
        for it in report["results"]:
            if isinstance(it, dict) and str(it.get("skuCode") or "").strip():
                out[str(it["skuCode"]).strip()] = it
    elif str(report.get("skuCode") or "").strip():
        out[str(report["skuCode"]).strip()] = report
    return out


def _verify_bom_report_chain(
    bom_path: Path | None,
    bom_report: dict | None,
    bom_report_path: Path | None,
    canonical_deck: str,
    mode: str,
    target_sku: str | None = None,
    tp_path: Path | None = None,
) -> dict:
    """P0-N01 / Decision 1A: Independently live-evaluate BOTH bom-budget.json and FACTORY_TECH_PACK.json
    via python3 -B jewelry_weight_bom.py (ZERO shared eval_map self-comparison) + SHA-256 anti-forgery check.
    """
    errors: list[str] = []
    warnings: list[str] = []
    live_report: dict | None = None
    live_by_sku: dict[str, dict] = {}
    tp_live_report: dict | None = None
    tp_live_by_sku: dict[str, dict] = {}

    need_strict = (mode == "final" and canonical_deck in FINANCIAL_RECON_REQUIRED_DECKS)

    if bom_path is not None and bom_path.is_file():
        _, live_report, live_err = _run_sibling_json(BOM_SCRIPT, ["--input", str(bom_path)])
        if live_report is None:
            msg = f"[FINAL_BOM_REPORT_FAILED] jewelry_weight_bom.py 预算源实时财务核算失败：{live_err or '空输出'}"
            if need_strict:
                errors.append(msg)
            else:
                warnings.append(msg)
        else:
            live_by_sku = _index_bom_report_items(live_report)

    tp_source_ok = True
    if tp_path is not None and tp_path.is_file():
        _, tp_live_report, tp_live_err = _run_sibling_json(BOM_SCRIPT, ["--input", str(tp_path)])
        if tp_live_report is None:
            tp_source_ok = False
            msg = f"[FINAL_TP_BOM_FAILED] [FINAL_BOM_REPORT_FAILED] 起版单 {tp_path.name} 独立 BOM 实时复算调用失败：{tp_live_err or '空输出'}"
            if need_strict:
                errors.append(msg)
            else:
                warnings.append(f"[TP_BOM_EVAL_FAILED_WARN] {msg}")
        else:
            tp_live_by_sku = _index_bom_report_items(tp_live_report)
            tp_viols = list(tp_live_report.get("violations") or [])
            for _it in tp_live_by_sku.values():
                if _it.get("passed") is not True:
                    tp_viols.extend(_it.get("violations") or ["passed=false"])
            if tp_live_report.get("passed") is not True or bool(tp_viols):
                tp_source_ok = False
                v_summary = "; ".join(str(v) for v in tp_viols[:3]) or "passed=false"
                msg = (
                    f"[FINAL_TP_BOM_FAILED] [FINAL_BOM_REPORT_FAILED] 起版单 {tp_path.name} 独立 BOM 实时复算未通过"
                    f"（阻断单边亏损/超底线）：{v_summary}"
                )
                if need_strict:
                    errors.append(msg)
                else:
                    warnings.append(f"[TP_BOM_EVAL_FAILED_WARN] 草稿提示：{msg}")

    report_by_sku = _index_bom_report_items(bom_report)

    if bom_path is not None and bom_path.is_file():
        live_src_sha = sha256_file(bom_path).lower()
        if bom_report is None or bom_report_path is None:
            msg = "[FINAL_BOM_REPORT_MISSING] 正式模式缺少已落盘的 jewelry_weight_bom.py 财务核算报告（--bom-report 或 02-product-planning/bom-report.json）"
            if need_strict:
                errors.append(msg)
            else:
                warnings.append(msg.replace("[FINAL_BOM_REPORT_MISSING]", "[BOM_REPORT_MISSING_WARN]"))
        else:
            if bom_report.get("docType") != "jewelry-bom-report":
                errors.append(f"[FINAL_BOM_REPORT_STALE] 财务报告 {bom_report_path.name} docType 非 jewelry-bom-report")
            rec_sha = str(bom_report.get("bomSourceSha256") or "").strip().lower()
            if not SHA256_HEX_RE.match(rec_sha) or rec_sha != live_src_sha:
                errors.append(
                    f"[FINAL_BOM_REPORT_STALE] 财务报告 {bom_report_path.name} 的 bomSourceSha256 ({rec_sha[:12] or '缺失'}) "
                    f"与当前 {bom_path.name} ({live_src_sha[:12]}) 不一致，请重跑 jewelry_weight_bom.py"
                )
            if bom_report.get("passed") is not True or bool(bom_report.get("violations")):
                errors.append(
                    f"[FINAL_BOM_REPORT_FAILED] 财务报告 {bom_report_path.name} 整体未通过（passed={bom_report.get('passed')}）"
                )
            # Check applicable SKUs inside bom_report
            check_skus = (
                [target_sku]
                if (canonical_deck == "3d-prototyping" and target_sku and target_sku != "[UNKNOWN]")
                else list(report_by_sku.keys())
            )
            for sc in check_skus:
                item = report_by_sku.get(sc)
                if item is None:
                    errors.append(f"[FINAL_BOM_REPORT_FAILED] 财务报告 {bom_report_path.name} 缺少适用款号 {sc} 的核算条目")
                elif item.get("passed") is not True or bool(item.get("violations")):
                    v_txt = "; ".join(str(v) for v in (item.get("violations") or [])[:2])
                    errors.append(
                        f"[FINAL_BOM_REPORT_FAILED] 财务报告款号 {sc} 未通过核算：{v_txt or 'passed=false'}"
                    )
            # Anti-forgery cross-check against live jewelry_weight_bom.py output
            if live_report is not None:
                if live_report.get("passed") is not True:
                    live_fail_skus = [
                        f"{sc}({'; '.join(str(v) for v in (it.get('violations') or [])[:1])})"
                        for sc, it in live_by_sku.items()
                        if it.get("passed") is not True
                    ]
                    errors.append(
                        f"[FINAL_BOM_REPORT_FAILED] jewelry_weight_bom.py 实时复算未通过（阻断亏损/超底线或伪造通过报告）："
                        f"{', '.join(live_fail_skus[:4]) or '; '.join(str(v) for v in (live_report.get('violations') or [])[:2])}"
                    )
                else:
                    for sc, lit in live_by_sku.items():
                        rit = report_by_sku.get(sc)
                        if rit is None:
                            errors.append(f"[FINAL_BOM_REPORT_STALE] 财务报告缺少实时核算款号 {sc}")
                            continue
                        lb = lit.get("bom") or {}
                        rb = rit.get("bom") or {}
                        for fld in ("bomTotal", "retailPrice", "unitNetProfit", "grossMargin"):
                            lv = _to_float(lb.get(fld))
                            rv = _to_float(rb.get(fld))
                            if lv is not None and rv is not None and abs(lv - rv) > 0.05:
                                errors.append(
                                    f"[FINAL_BOM_REPORT_STALE] 财务报告款号 {sc} 字段 {fld} ({rv}) 与实时核算 ({lv}) 不一致"
                                )
        if not need_strict and live_report is not None and live_report.get("passed") is not True:
            # Draft mode warns on losing BOM but never blocks exploration
            draft_fails = [sc for sc, it in live_by_sku.items() if it.get("passed") is not True]
            warnings.append(f"[BOM_EVAL_FAILED_WARN] 草稿提示：BOM 实时核算存在未通过款号（{', '.join(draft_fails) or '整体失败'}）")
            # Clear strict-only errors in draft mode (move to warnings)
            warnings.extend(errors)
            errors = []

    effective_by_sku = live_by_sku if live_by_sku else report_by_sku
    budget_ok = (
        (live_report.get("passed") is True)
        if live_report is not None
        else ((bom_report.get("passed") is True) if bom_report is not None else (tp_live_report is not None))
    )
    return {
        "passed": len(errors) == 0 and budget_ok and tp_source_ok,
        "evalBySku": effective_by_sku,
        "tpEvalBySku": tp_live_by_sku,
        "tpPassed": tp_source_ok,
        "reportBySku": report_by_sku,
        "liveReport": live_report,
        "tpLiveReport": tp_live_report,
        "reportPath": str(bom_report_path) if bom_report_path else None,
        "sourceSha256": sha256_file(bom_path) if (bom_path and bom_path.is_file()) else None,
        "errors": errors,
        "warnings": warnings,
    }


def _derive_bom_display(bom: dict | None, wv: dict | None, bom_eval_item: dict | None = None) -> dict:
    """P0-N01: Display metrics strictly sourced from jewelry_weight_bom.py evaluated report (ZERO self-invented 5% formula)."""
    b = bom if isinstance(bom, dict) else {}
    ev_bom = (bom_eval_item.get("bom") if isinstance(bom_eval_item, dict) else None) or {}
    if not isinstance(ev_bom, dict):
        ev_bom = {}
    raw_mode = ev_bom.get("pricingMode") or b.get("pricingMode")
    pricing_mode = "fixed_price" if (raw_mode is None or str(raw_mode).strip() == "") else str(raw_mode).strip()

    if pricing_mode == "gold_by_gram":
        retail_rev = _to_float(ev_bom.get("retailRevenue"))
        if retail_rev is None:
            retail_rev = _to_float(ev_bom.get("retailPrice"))
        if retail_rev is None:
            retail_rev = _to_float(b.get("retailRevenue"))
        unit_profit = _to_float(ev_bom.get("unitNetProfit"))
        if unit_profit is None:
            unit_profit = _to_float(b.get("unitNetProfit"))
        min_profit = _to_float(ev_bom.get("minNetProfit"))
        if min_profit is None:
            min_profit = _to_float(b.get("minNetProfit"))
        if min_profit is None:
            min_profit = 0.01
        retail_gold_pg = _to_float(ev_bom.get("retailGoldPricePerG"))
        if retail_gold_pg is None:
            retail_gold_pg = _to_float(b.get("retailGoldPricePerG"))

        price_disp = f"按克¥{int(round(retail_rev)):,}" if (retail_rev is not None and retail_rev > 0) else "[UNKNOWN]"
        if unit_profit is not None:
            profit_disp = f"净利¥{unit_profit:,.0f}"
        elif min_profit is not None and retail_rev is not None:
            profit_disp = f"底线>=¥{min_profit:g}"
        else:
            profit_disp = "[UNKNOWN]"

        eval_passed = (bom_eval_item.get("passed") is True) if isinstance(bom_eval_item, dict) else False
        complete = bool(eval_passed and retail_rev is not None and retail_rev > 0 and unit_profit is not None)
        return {
            "pricingMode": "gold_by_gram",
            "priceValue": retail_rev,
            "priceDisplay": price_disp,
            "priceLabel": "按克零售收入",
            "priceNote": (f"挂牌¥{retail_gold_pg:g}/g+工费" if retail_gold_pg is not None else "足金按克计价"),
            "profitValue": unit_profit,
            "profitDisplay": profit_disp,
            "profitLabel": "单件净利",
            "profitNote": f"净利底线 >=¥{min_profit:g}（含扣点）",
            "retailGoldPricePerG": retail_gold_pg,
            "minNetProfit": min_profit,
            "complete": complete,
        }

    rp_raw = _to_float(ev_bom.get("retailPrice"))
    if rp_raw is None:
        rp_raw = _to_float(b.get("retailPrice"))
    mg_raw = _to_float(ev_bom.get("minGrossMargin"))
    if mg_raw is None:
        mg_raw = _to_float(b.get("minGrossMargin"))
    price_disp = f"¥{int(round(rp_raw)):,}" if (rp_raw is not None and rp_raw > 0) else "[UNKNOWN]"
    profit_disp = f">={int(round(mg_raw * 100))}%" if mg_raw is not None else "[UNKNOWN]"
    eval_ok = (bom_eval_item.get("passed") is True) if isinstance(bom_eval_item, dict) else True
    return {
        "pricingMode": "fixed_price",
        "priceValue": rp_raw,
        "priceDisplay": price_disp,
        "priceLabel": "目标零售定价",
        "priceNote": "全渠道价格带锚点",
        "profitValue": mg_raw,
        "profitDisplay": profit_disp,
        "profitLabel": "最低毛利红线",
        "profitNote": "含渠道扣点与包材",
        "retailGoldPricePerG": None,
        "minNetProfit": None,
        "complete": bool(eval_ok and rp_raw is not None and rp_raw > 0 and mg_raw is not None),
    }


def _money_diverges(a: float, b: float) -> bool:
    diff = abs(a - b)
    if diff <= 0.05:
        return False
    denom = max(abs(a), abs(b), 1e-9)
    return (diff / denom) > 0.005


def reconcile_financials(
    sections: dict[str, str],
    brief_skus: list[dict],
    bom_budget: dict | None,
    tech_pack: dict | None,
    canonical_deck: str = "master-proposal",
    mode: str = "draft",
    bom_eval_by_sku: dict[str, dict] | None = None,
    bom_chain_passed: bool = True,
    tp_bom_eval_by_sku: dict[str, dict] | None = None,
) -> dict:
    """P0-N01 / Decision 2A: Strictly cross-file, independent dual-source, same-SKU reconciliation.
    NEVER compares a source against itself using a shared eval_map, and NEVER counts unrelated SKUs in checkedPairs.
    """
    mismatches: list[str] = []
    checked_pairs: list[str] = []
    budget_eval_map = bom_eval_by_sku or {}
    tp_eval_map = tp_bom_eval_by_sku or {}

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

    brief_by_sku = {s["skuCode"]: s for s in brief_skus}
    brief_sku_set = set(brief_by_sku.keys())
    bom_sku_set = set(bom_skus.keys())
    tp_sku = str((tech_pack or {}).get("skuCode") or "").strip()

    # Decision 2A: Tiered SKU set coverage checks across BRIEF §4, bom-budget.json & FACTORY_TECH_PACK.json
    if canonical_deck in ("product-planning", "master-proposal"):
        if brief_sku_set and bom_sku_set:
            missing_in_bom = sorted(brief_sku_set - bom_sku_set)
            orphan_in_bom = sorted(bom_sku_set - brief_sku_set)
            if missing_in_bom:
                mismatches.append(
                    f"[FINANCIAL_SKU_COVERAGE_MISMATCH] BRIEF §4 以下款号未覆盖于 bom-budget.json：{', '.join(missing_in_bom)}"
                )
            if orphan_in_bom:
                mismatches.append(
                    f"[FINANCIAL_SKU_COVERAGE_MISMATCH] bom-budget.json 含未在 BRIEF §4 登记的孤儿/无关款号：{', '.join(orphan_in_bom)}"
                )
    elif canonical_deck == "3d-prototyping":
        if tp_sku and brief_sku_set and tp_sku not in brief_sku_set:
            mismatches.append(
                f"[FINANCIAL_SKU_COVERAGE_MISMATCH] 起版单款号 {tp_sku} 未在 BRIEF §4 SKU 矩阵中登记"
            )

    # 1. Cross-file same-SKU reconciliation: bom-budget.json <-> FACTORY_TECH_PACK.json (STRICT independent dual-source)
    if tech_pack and bom_skus:
        if tp_sku and tp_sku in bom_skus:
            b_item = bom_skus[tp_sku]
            b_be = b_item.get("bomEconomics") or {}
            t_be = tech_pack.get("bomEconomics") or {}
            b_mode = str(b_be.get("pricingMode") or "fixed_price").strip()
            t_mode = str(t_be.get("pricingMode") or "fixed_price").strip()
            checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:pricingMode)")
            if b_mode != t_mode:
                mismatches.append(
                    f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 计价模式在 bom-budget.json ({b_mode}) 与起版单 ({t_mode}) 不一致"
                )
            b_eval = budget_eval_map.get(tp_sku)
            t_eval = tp_eval_map.get(tp_sku)
            b_disp = _derive_bom_display(b_be, b_item.get("weightAndVolume"), b_eval)
            t_disp = _derive_bom_display(t_be, tech_pack.get("weightAndVolume"), t_eval)
            b_rp = b_disp["priceValue"]
            t_rp = t_disp["priceValue"]
            can_compare_rp = (
                b_rp is not None and t_rp is not None and b_rp > 0
                and (b_mode != "gold_by_gram" or (b_eval is not None and t_eval is not None))
            )
            if can_compare_rp:
                checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:retailPrice)")
                if _money_diverges(b_rp, t_rp):
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 零售价在 bom-budget.json (¥{b_rp:g}) 与起版单独立复算 (¥{t_rp:g}) 不一致"
                    )

            # Independent dual-source evaluated BOM metrics cross-check (blocks craftCost / fee drift)
            if isinstance(b_eval, dict) and isinstance(t_eval, dict):
                b_ev_bom = b_eval.get("bom") if isinstance(b_eval.get("bom"), dict) else {}
                t_ev_bom = t_eval.get("bom") if isinstance(t_eval.get("bom"), dict) else {}
                for mfld, mlabel in (("bomTotal", "BOM总成本"), ("unitNetProfit", "单件净利")):
                    bv = _to_float(b_ev_bom.get(mfld))
                    tv = _to_float(t_ev_bom.get(mfld))
                    if bv is not None and tv is not None:
                        checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:{mfld})")
                        if _money_diverges(bv, tv):
                            mismatches.append(
                                f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 独立复算 {mlabel} 在 bom-budget.json (¥{bv:g}) 与起版单 (¥{tv:g}) 不一致"
                            )
                b_gm = _to_float(b_ev_bom.get("grossMargin"))
                t_gm = _to_float(t_ev_bom.get("grossMargin"))
                if b_gm is not None and t_gm is not None and b_mode != "gold_by_gram":
                    checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:grossMargin)")
                    if abs(b_gm - t_gm) > 0.005:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 独立复算毛利率在 bom-budget.json ({b_gm:.2%}) 与起版单 ({t_gm:.2%}) 不一致"
                        )
                b_ew = _to_float(b_eval.get("estimatedNetWeightG"))
                t_ew = _to_float(t_eval.get("estimatedNetWeightG"))
                if b_ew is not None and t_ew is not None:
                    checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:estimatedNetWeightG)")
                    if abs(b_ew - t_ew) > 0.02:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 独立复算预估净重在 bom-budget.json ({b_ew}g) 与起版单 ({t_ew}g) 不一致"
                        )

            b_w = _to_float((b_item.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
            t_w = _to_float((tech_pack.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
            if b_w is not None and t_w is not None:
                checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:targetWeightBudgetMaxG)")
                if abs(b_w - t_w) > 0.02:
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 净重上限在 bom-budget.json ({b_w}g) 与起版单 ({t_w}g) 不一致"
                    )
            if b_mode == "gold_by_gram":
                b_gp = _to_float(b_be.get("retailGoldPricePerG"))
                t_gp = _to_float(t_be.get("retailGoldPricePerG"))
                if b_gp is not None and t_gp is not None:
                    checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:retailGoldPricePerG)")
                    if abs(b_gp - t_gp) > 0.5:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 按克挂牌金价在 bom-budget.json (¥{b_gp:g}/g) 与起版单 (¥{t_gp:g}/g) 不一致"
                        )
                b_cf = _to_float(b_be.get("retailCraftFeePerG"))
                t_cf = _to_float(t_be.get("retailCraftFeePerG"))
                if b_cf is not None and t_cf is not None:
                    checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:retailCraftFeePerG)")
                    if abs(b_cf - t_cf) > 0.5:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 按克零售工费在 bom-budget.json (¥{b_cf:g}/g) 与起版单 (¥{t_cf:g}/g) 不一致"
                        )
            else:
                b_mg = _to_float(b_be.get("minGrossMargin"))
                t_mg = _to_float(t_be.get("minGrossMargin"))
                if b_mg is not None and t_mg is not None:
                    checked_pairs.append(f"bom-budget.json <-> FACTORY_TECH_PACK.json ({tp_sku}:minGrossMargin)")
                    if abs(b_mg - t_mg) > 0.005:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] SKU {tp_sku} 最低毛利门禁在 bom-budget.json ({b_mg:.1%}) 与起版单 ({t_mg:.1%}) 不一致"
                        )
        elif tp_sku:
            mismatches.append(
                f"[FINANCIAL_RECONCILIATION_MISMATCH] 起版单 SKU {tp_sku} 未在 bom-budget.json 中登记"
            )

    # 2. Cross-file same-SKU reconciliation: BRIEF §4 <-> bom-budget.json / FACTORY_TECH_PACK.json (source-isolated eval_map)
    tp_map = {tp_sku: tech_pack} if (tech_pack and tp_sku) else {}
    for src_label, src_map, src_eval_map in (
        ("bom-budget.json", bom_skus, budget_eval_map),
        ("FACTORY_TECH_PACK.json", tp_map, tp_eval_map),
    ):
        for sku, obj in src_map.items():
            if sku not in brief_by_sku:
                continue
            be = obj.get("bomEconomics") or {}
            o_mode = str(be.get("pricingMode") or "fixed_price").strip()
            bs = brief_by_sku[sku]
            if o_mode != "gold_by_gram":
                o_mg = _to_float(be.get("minGrossMargin"))
                if brief_min_margin is not None and o_mg is not None:
                    checked_pairs.append(f"BRIEF §3 <-> {src_label} ({sku}:minGrossMargin)")
                    if o_mg + 1e-6 < brief_min_margin:
                        mismatches.append(
                            f"[FINANCIAL_RECONCILIATION_MISMATCH] {src_label} SKU {sku} 最低毛利 {o_mg:.1%} 低于 BRIEF §3 红线 {brief_min_margin:.1%}"
                        )
            b_rp = _to_float(bs.get("retailPrice"))
            o_eval = src_eval_map.get(sku)
            o_rp = _derive_bom_display(be, obj.get("weightAndVolume"), o_eval)["priceValue"]
            if b_rp is not None and o_rp is not None and b_rp > 0 and (o_mode != "gold_by_gram" or o_eval is not None):
                checked_pairs.append(f"BRIEF §4 <-> {src_label} ({sku}:retailPrice)")
                if _money_diverges(b_rp, o_rp):
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] BRIEF §4 与 {src_label} 在 SKU {sku} 零售价不一致 (¥{b_rp:g} vs ¥{o_rp:g})"
                    )
            b_wm = _to_float(bs.get("weightMaxG"))
            o_wm = _to_float((obj.get("weightAndVolume") or {}).get("targetWeightBudgetMaxG"))
            if b_wm is not None and o_wm is not None:
                checked_pairs.append(f"BRIEF §4 <-> {src_label} ({sku}:targetWeightBudgetMaxG)")
                if abs(b_wm - o_wm) > 0.02:
                    mismatches.append(
                        f"[FINANCIAL_RECONCILIATION_MISMATCH] BRIEF §4 与 {src_label} 在 SKU {sku} 净重上限不一致 ({b_wm}g vs {o_wm}g)"
                    )

    if not bom_chain_passed and canonical_deck in FINANCIAL_RECON_REQUIRED_DECKS and mode == "final":
        recon_status = "BOM_FAILED"
        passed = False
    elif mismatches:
        recon_status = "MISMATCH"
        passed = False
    elif not checked_pairs:
        recon_status = "NOT_VERIFIED"
        if mode == "final" and canonical_deck in FINANCIAL_RECON_REQUIRED_DECKS:
            mismatches.append(
                f"[FINAL_FINANCIAL_RECONCILIATION_UNVERIFIED] {canonical_deck} 在 final 模式下未完成任何跨文件同款号财务对账（checkedPairs=[]），禁止空转通过"
            )
            passed = False
        else:
            passed = (canonical_deck not in FINANCIAL_RECON_REQUIRED_DECKS)
    else:
        recon_status = "VERIFIED"
        passed = True

    return {
        "passed": passed,
        "reconciliationStatus": recon_status,
        "checkedPairs": checked_pairs,
        "mismatches": mismatches,
    }


def _resolve_safe_project_asset(raw_path: str, project_root: Path | None, extra_base: Path | None = None) -> Path | None:
    """Resolve an asset path safely inside project_root (or extra_base) without path traversal."""
    s = str(raw_path or "").strip()
    if not s or _is_placeholder_value(s):
        return None
    p = Path(s)
    if set(p.parts) & {"00-reference-readonly","_archive_and_scripts","00-待老板确认",".."}:
        return None
    bases: list[Path] = []
    if extra_base is not None:
        bases.append(extra_base.resolve())
    if project_root is not None:
        bases.append(project_root.resolve())
    if p.is_absolute():
        rp = p.resolve()
        if rp != p or not rp.is_file():
            return None
        if not bases or any(rp == b or b in rp.parents for b in bases):
            return rp
        return None
    for b in bases:
        cand = (b / p).resolve()
        if cand == b / p and (cand == b or b in cand.parents) and cand.is_file():
            return cand
    return None


def _resolve_stage_assets_by_tiers(
    stage_summaries: dict[str, dict],
    project_root: Path | None,
    stage_keys: tuple[str, ...],
    allowed_tiers: set[str],
) -> list[dict]:
    """Resolve existing, path-safe curated image assets from stage summary docs filtered by valid T01..T10 tiers."""
    resolved: list[dict] = []
    seen_paths: set[str] = set()
    for sk in stage_keys:
        ss = stage_summaries.get(sk)
        if not ss:
            continue
        doc_dir = Path(ss["path"]).parent
        for a in ss.get("assets") or []:
            tcode = str(a.get("tierCode") or "").upper()
            if not a.get("tierValid") or tcode not in allowed_tiers:
                continue
            fp = _resolve_safe_project_asset(a.get("path", ""), project_root, extra_base=doc_dir)
            if fp is None:
                continue
            dims = probe_image_size(fp)
            if fp.suffix.lower() in RASTER_IMAGE_EXTS and (dims is None or dims.get("width", 0) <= 0 or dims.get("height", 0) <= 0):
                continue
            fstr = str(fp)
            if fstr in seen_paths:
                continue
            seen_paths.add(fstr)
            resolved.append({
                "role": str(a.get("role") or fp.stem),
                "path": fstr,
                "exists": True,
                "dimensions": dims,
                "assetTier": tcode,
                "assetTierLabel": str(a.get("tierLabel") or tcode),
                "note": str(a.get("note") or ""),
            })
    return resolved


def _evaluate_audit_evidence(
    audit_report: dict | None,
    audit_path: Path | None,
    audit_verify_report: dict | None,
    audit_verify_path: Path | None,
    tech_pack: dict | None,
    tp_path: Path | None,
    bom_report_path: Path | None,
    min_wall_val: str,
    net_wt_val: str,
    max_wt_val: str,
    mode: str = "draft",
) -> dict:
    """P0-N04 / Decision 1A: Delegate audit verification directly to blender_jewelry_audit.py + SHA-256 binding."""
    tp_sku = str((tech_pack or {}).get("skuCode") or "").strip()
    tp_rev = str((tech_pack or {}).get("version") or (tech_pack or {}).get("revision") or "").strip()

    if audit_path is not None and audit_path.is_file():
        if not isinstance(audit_report, dict) or not audit_report:
            return {
                "status": "INCOMPLETE",
                "bullets": [
                    "audit.json 为空对象或缺少有效实测结构（待验证）",
                    "请运行 blender_jewelry_audit.py 输出含非空 parts[] 与关键实测字段的审计报告",
                    "严禁对空审计输出 0 非流形/0 穿透的虚假确定性结论",
                ],
                "issues": ["audit.json 为空对象"],
            }

        strict_mode = (mode == "final")
        live_args = ["--verify-report", str(audit_path)]
        if strict_mode:
            live_args.extend(["--strict-gem-clearance", "--strict-volume"])
        _, live_res, live_err = _run_sibling_json(AUDIT_SCRIPT, live_args)
        if live_res is None:
            return {
                "status": "VERIFIED_FAIL",
                "bullets": [
                    "blender_jewelry_audit.py 核验调用失败",
                    f"拦截项：{live_err or '空输出'}",
                    "须先修复审计报告并复跑 blender_jewelry_audit.py 全绿",
                ],
                "issues": [f"blender_jewelry_audit.py 调用失败：{live_err or '空输出'}"],
            }

        fail_reasons: list[str] = list(live_res.get("errors") or [])

        # In final mode, also verify pre-saved audit-verify.json binding (SHA-256, SKU, revision, strict flags)
        if strict_mode:
            live_audit_sha = sha256_file(audit_path).lower()
            if audit_verify_report is None or audit_verify_path is None:
                fail_reasons.append(
                    "[FINAL_AUDIT_VERIFY_REPORT_MISSING] 正式模式缺少 blender_jewelry_audit.py --verify-report 核验报告（--audit-verify-report 或 audit-verify.json）"
                )
            else:
                if audit_verify_report.get("docType") != "jewelry-blender-audit-verification":
                    fail_reasons.append(f"[FINAL_AUDIT_VERIFY_REPORT_STALE] {audit_verify_path.name} docType 非法")
                av_sha = str(audit_verify_report.get("auditReportSha256") or "").strip().lower()
                if not SHA256_HEX_RE.match(av_sha) or av_sha != live_audit_sha:
                    fail_reasons.append(
                        f"[FINAL_AUDIT_VERIFY_REPORT_STALE] {audit_verify_path.name} 的 auditReportSha256 与当前 audit.json 不一致"
                    )
                if audit_verify_report.get("passed") is not True or bool(audit_verify_report.get("errors")):
                    fail_reasons.append(f"[FINAL_AUDIT_FAILED] {audit_verify_path.name} 核验未通过")
                if audit_verify_report.get("strictGemClearance") is not True or audit_verify_report.get("strictVolume") is not True:
                    fail_reasons.append(
                        f"[FINAL_AUDIT_VERIFY_REPORT_STALE] {audit_verify_path.name} 须开启 --strict-gem-clearance 与 --strict-volume"
                    )
                av_sku = str(audit_verify_report.get("skuCode") or "").strip()
                av_rev = str(audit_verify_report.get("revision") or "").strip()
                if tp_sku and (not av_sku or av_sku != tp_sku):
                    fail_reasons.append(f"[FINAL_AUDIT_VERIFY_REPORT_STALE] 审计核验报告 skuCode ({av_sku or '空'}) 与起版单 ({tp_sku}) 不一致")
                if tp_rev and (not av_rev or av_rev != tp_rev):
                    fail_reasons.append(f"[FINAL_AUDIT_VERIFY_REPORT_STALE] 审计核验报告 revision ({av_rev or '空'}) 与起版单 ({tp_rev}) 不一致")

            # Also cross-check tech pack against audit & bom via blender_jewelry_audit.py --verify-tech-pack
            if tp_path is not None and tp_path.is_file():
                vtp_args = ["--verify-tech-pack", str(tp_path), "--strict-audit-flags", "--audit-report", str(audit_path)]
                if bom_report_path is not None and bom_report_path.is_file():
                    vtp_args.extend(["--bom-report", str(bom_report_path)])
                _, vtp_res, vtp_err = _run_sibling_json(AUDIT_SCRIPT, vtp_args)
                if vtp_res is None:
                    fail_reasons.append(f"[FINAL_TECH_PACK_VERIFY_FAILED] 起版单严格核验失败：{vtp_err}")
                elif vtp_res.get("passed") is not True:
                    fail_reasons.extend(vtp_res.get("errors") or ["[FINAL_TECH_PACK_VERIFY_FAILED] 起版单与审计/BOM 联合核验未通过"])

        parts = audit_report.get("parts") if isinstance(audit_report.get("parts"), list) else []
        if fail_reasons:
            nm_total = sum(int(p.get("nonManifoldEdges", 0)) for p in parts if isinstance(p, dict) and isinstance(p.get("nonManifoldEdges"), int))
            raw_cav = audit_report.get("sealedHollowCavities", 0)
            return {
                "status": "VERIFIED_FAIL",
                "bullets": [
                    f"blender_jewelry_audit.py 实测未通过（部件 {len(parts)} 项，非流形 {nm_total}，空腔 {raw_cav}）",
                    f"拦截项：{'; '.join(str(x) for x in fail_reasons[:2])}",
                    "须先修复几何/身份缺陷并复跑 blender_jewelry_audit.py 全绿",
                ],
                "issues": fail_reasons,
            }

        total_vol = _to_float(audit_report.get("totalNetVolumeMm3")) or 0.0
        raw_pen = audit_report.get("gemPavilionPenetrations") if isinstance(audit_report.get("gemPavilionPenetrations"), list) else []
        raw_cav = audit_report.get("sealedHollowCavities", 0)
        nm_total = sum(int(p.get("nonManifoldEdges", 0)) for p in parts if isinstance(p, dict))
        bd_total = sum(int(p.get("boundaryEdges", 0)) for p in parts if isinstance(p, dict))
        return {
            "status": "VERIFIED_PASS",
            "bullets": [
                f"实测部件 {len(parts)} 项：非流形边 {nm_total}，边界边 {bd_total}，密闭空腔 {raw_cav}",
                f"宝石亭部穿透 {len(raw_pen)} 项，净体积 {total_vol:g}mm3",
                "数据来源：经 blender_jewelry_audit.py 核验通过的完整 audit.json 实测报告",
            ],
            "issues": [],
        }

    # Without audit.json: final mode NEVER accepts bare tech_pack booleans as VERIFIED_PASS!
    checks = (tech_pack or {}).get("auditChecksPassed")
    if isinstance(checks, dict):
        missing_ck = [k for k in REQUIRED_AUDIT_CHECK_KEYS if k not in checks]
        false_ck = [k for k in REQUIRED_AUDIT_CHECK_KEYS if k in checks and checks.get(k) is not True]
        if not missing_ck and not false_ck and mode != "final":
            return {
                "status": "DRAFT_SELF_REPORTED",
                "bullets": [
                    "起版单 6 项几何审计标志已勾选（草稿态，待附 audit.json 核验）",
                    f"最小壁厚 {min_wall_val}，净重 {net_wt_val}（上限 {max_wt_val}）",
                    "正式出片前须补跑 blender_jewelry_audit.py --verify-report 并绑定摘要",
                ],
                "issues": ["缺少 audit.json 与 blender_jewelry_audit.py 核验报告"],
            }
        bad = missing_ck + false_ck
        issue_msg = (
            f"起版单 auditChecksPassed 缺失或未通过：{', '.join(bad)}"
            if bad
            else "正式模式禁止仅凭起版单 6 项裸布尔值放行，须提供 audit.json 与 audit-verify.json"
        )
        return {
            "status": "INCOMPLETE",
            "bullets": [
                f"几何审计尚未闭环（{'缺/假项：' + ', '.join(bad[:3]) if bad else '缺少 audit.json 实测核验'}）",
                "待运行 blender_jewelry_audit.py --verify-report 输出实测核验报告",
                f"当前最小壁厚登记值 {min_wall_val}，严禁未经专业门禁宣称 PASS",
            ],
            "issues": [issue_msg],
        }
    return {
        "status": "MISSING",
        "bullets": [
            "尚未接入 audit.json 或起版单实测审计记录（[UNKNOWN]）",
            "待执行 blender_jewelry_audit.py 核验水密/三层壁厚/空腔与间隙",
            "未完成 L0 几何实测前严禁进入正式发厂阶段",
        ],
        "issues": ["缺少 audit.json 与 blender_jewelry_audit.py 核验报告"],
    }


def _evaluate_v2_sample_return(
    sample_return: dict | None,
    sample_return_path: Path | None,
    tech_pack: dict | None,
    stage_summaries: dict[str, dict],
    project_root: Path | None,
    expected_sku: str,
) -> dict:
    """Decision 2A + P0-N06 dual-entry V2 sample return evaluator: verifies SKU, revision, measured weight,
    fit/benchTests & true-decoded T08 raster photos (blocks 1-byte/corrupt fake images).
    """
    src = sample_return if isinstance(sample_return, dict) else (
        tech_pack.get("sampleReturn") if isinstance((tech_pack or {}).get("sampleReturn"), dict) else None
    )
    issues: list[str] = []
    t08_photos: list[dict] = []
    seen_p: set[str] = set()
    extra_base = sample_return_path.parent if sample_return_path else None

    if isinstance(src, dict):
        for ph in src.get("samplePhotos") or []:
            raw_p = ph.get("path") if isinstance(ph, dict) else str(ph)
            role = (ph.get("role") if isinstance(ph, dict) else None) or "sample_return_t08"
            fp = _resolve_safe_project_asset(raw_p, project_root, extra_base=extra_base)
            if fp is None:
                issues.append(f"[V2_SAMPLE_PHOTO_INVALID] V2 样品实拍图不存在或路径越界：{raw_p}")
                continue
            if fp.suffix.lower() not in RASTER_IMAGE_EXTS:
                issues.append(f"[V2_SAMPLE_PHOTO_INVALID] V2 样品实拍图非有效光栅图像格式（请转无损 PNG 提交）：{fp.name}")
                continue
            dims, img_reason = probe_image_size_strict(fp)
            if dims is None or dims.get("width", 0) <= 0 or dims.get("height", 0) <= 0:
                issues.append(
                    f"[V2_SAMPLE_PHOTO_INVALID] V2 样品实拍图未通过纯 PNG 像素流真解码，严禁获得 T08 资格（{img_reason or '非合法无损 PNG'}）：{fp.name}"
                )
                continue
            if str(fp) not in seen_p:
                seen_p.add(str(fp))
                t08_photos.append({
                    "role": str(role),
                    "path": str(fp),
                    "exists": True,
                    "dimensions": dims,
                    "assetTier": "T08",
                    "assetTierLabel": "样品实拍",
                })
    # Also accept real true-decoded T08 sample photos declared in 04-prototyping-review.md ## 精选素材
    for a in _resolve_stage_assets_by_tiers(stage_summaries, project_root, ("04",), {"T08"}):
        dims_a = a.get("dimensions")
        if Path(a["path"]).suffix.lower() not in RASTER_IMAGE_EXTS or not isinstance(dims_a, dict) or dims_a.get("width", 0) <= 0 or dims_a.get("height", 0) <= 0:
            continue
        if a["path"] not in seen_p:
            seen_p.add(a["path"])
            t08_photos.append(a)

    if not isinstance(src, dict) or not src:
        issues.append("缺少 V2 样品回版实测记录（--sample-return / sample-return.json / techPack.sampleReturn）")
        if not t08_photos:
            issues.append("缺少本地实存真解码 T08 样品实拍图")
        return {
            "passed": False,
            "skuCode": "[UNKNOWN]",
            "revision": "[UNKNOWN]",
            "measuredWeightG": None,
            "weightDeltaPct": None,
            "fitCheckPassed": False,
            "wearTestSummary": "[UNKNOWN]",
            "t08Photos": t08_photos,
            "issues": issues,
        }

    sr_sku = str(src.get("skuCode") or "").strip()
    if not sr_sku or _is_placeholder_value(sr_sku):
        issues.append("V2 样品实测缺少有效 skuCode")
    elif expected_sku and expected_sku != "[UNKNOWN]" and sr_sku != expected_sku:
        issues.append(f"V2 样品实测 skuCode ({sr_sku}) 与起版单 ({expected_sku}) 不一致")

    sr_rev = str(src.get("revision") or src.get("sampleRevision") or "").strip()
    tp_ver = str((tech_pack or {}).get("version") or "").strip()
    if not sr_rev or _is_placeholder_value(sr_rev):
        issues.append("V2 样品实测缺少修订号 revision")
    elif tp_ver and sr_rev != tp_ver and str(src.get("techPackVersion") or "").strip() != tp_ver:
        issues.append(f"V2 样品修订号 ({sr_rev}) 与起版单版本 ({tp_ver}) 不匹配")

    mw = _to_float(src.get("measuredWeightG"))
    est_w = _to_float(((tech_pack or {}).get("weightAndVolume") or {}).get("estimatedNetWeightG"))
    delta_pct: float | None = None
    if mw is None or mw <= 0:
        issues.append("V2 样品实测缺少合法正值 measuredWeightG")
    elif est_w is not None and est_w > 0:
        delta_pct = round((mw - est_w) / est_w * 100.0, 2)
        if abs(delta_pct) > 10.0 and src.get("deltaCheckPassed") is not True:
            issues.append(f"V2 样品实测克重偏差 {delta_pct:+.2f}% 超 ±10% 且未记录 deltaCheckPassed=true")

    fit_ok = src.get("fitCheckPassed") is True
    wear_sum = str(src.get("wearTestSummary") or "").strip()
    if not fit_ok or not wear_sum or _is_placeholder_value(wear_sum):
        issues.append("V2 样品缺少佩戴复核通过结论（fitCheckPassed=true 与 wearTestSummary）")

    bench_tests = (tech_pack or {}).get("benchTests")
    if isinstance(bench_tests, list) and bench_tests:
        unapproved = [
            str(b.get("benchId") or b.get("processId") or "unknown")
            for b in bench_tests
            if not isinstance(b, dict) or str(b.get("status") or "").upper() != "BENCH_APPROVED"
        ]
        if unapproved:
            issues.append(f"V2 尚有未达成 BENCH_APPROVED 的试版项：{', '.join(unapproved[:4])}")

    if not t08_photos:
        issues.append("V2 缺少至少 1 张本地实存且真解码通过的 T08 样品实拍图")

    return {
        "passed": len(issues) == 0,
        "skuCode": sr_sku or "[UNKNOWN]",
        "revision": sr_rev or "[UNKNOWN]",
        "measuredWeightG": mw,
        "weightDeltaPct": delta_pct,
        "fitCheckPassed": fit_ok,
        "wearTestSummary": wear_sum if (wear_sum and not _is_placeholder_value(wear_sum)) else "[UNKNOWN]",
        "t08Photos": t08_photos,
        "issues": issues,
    }


def _evaluate_packaging_and_gb_gate(
    brief_path: Path,
    pkg_path: Path | None,
    tp_path: Path | None,
    pkg_gate_report: dict | None,
    pkg_gate_report_path: Path | None,
    as_of_date: date,
    mode: str = "draft",
) -> tuple[bool, list[str]]:
    """P0-N04 / Decision 1A: Delegate Stage 05 GB 5-element & packagingSpec verification directly to jewelry_gate_check.py."""
    issues: list[str] = []
    if pkg_path is None or not pkg_path.is_file():
        issues.append("缺少 packaging-spec.json 实测记录")
        return False, issues

    cli_args = [
        "--brief", str(brief_path),
        "--stage", "05",
        "--packaging-spec", str(pkg_path),
        "--as-of-date", as_of_date.isoformat(),
    ]
    if tp_path is not None and tp_path.is_file():
        cli_args.extend(["--tech-pack", str(tp_path)])
    _, gate_res, gate_err = _run_sibling_json(GATE_SCRIPT, cli_args)
    if gate_res is None:
        issues.append(f"[FINAL_PACKAGING_GATE_FAILED] jewelry_gate_check.py 包装与国标核验调用失败：{gate_err or '空输出'}")
    elif gate_res.get("passed") is not True:
        issues.extend(gate_res.get("errors") or ["[FINAL_PACKAGING_GATE_FAILED] 包装或阶段 05 国标门禁未通过"])

    if mode == "final":
        live_pkg_sha = sha256_file(pkg_path).lower()
        live_brief_sha = sha256_file(brief_path).lower()
        if pkg_gate_report is None or pkg_gate_report_path is None:
            issues.append(
                "[FINAL_PACKAGING_GATE_REPORT_MISSING] 正式模式缺少阶段 05 jewelry_gate_check.py 核验报告（--packaging-gate-report 或 05-vi-packaging/packaging/gate-report.json）"
            )
        else:
            if pkg_gate_report.get("docType") != "jewelry-gate-check-report":
                issues.append(f"[FINAL_PACKAGING_GATE_REPORT_STALE] {pkg_gate_report_path.name} docType 非法")
            if pkg_gate_report.get("passed") is not True or int(pkg_gate_report.get("error_count", 0)) != 0:
                issues.append(f"[FINAL_PACKAGING_GATE_FAILED] {pkg_gate_report_path.name} 核验未通过")
            if str(pkg_gate_report.get("stage") or "") != "05":
                issues.append(f"[FINAL_PACKAGING_GATE_REPORT_STALE] {pkg_gate_report_path.name} stage 非 '05'")
            r_pkg_sha = str(pkg_gate_report.get("packagingSpecSha256") or (pkg_gate_report.get("inputs") or {}).get("packagingSpecSha256") or "").strip().lower()
            r_brf_sha = str(pkg_gate_report.get("briefSha256") or (pkg_gate_report.get("inputs") or {}).get("briefSha256") or "").strip().lower()
            if not SHA256_HEX_RE.match(r_pkg_sha) or r_pkg_sha != live_pkg_sha:
                issues.append(f"[FINAL_PACKAGING_GATE_REPORT_STALE] {pkg_gate_report_path.name} packagingSpecSha256 与当前 packaging-spec.json 不一致")
            if not SHA256_HEX_RE.match(r_brf_sha) or r_brf_sha != live_brief_sha:
                issues.append(f"[FINAL_PACKAGING_GATE_REPORT_STALE] {pkg_gate_report_path.name} briefSha256 与当前 BRIEF 不一致")

    return len(issues) == 0, issues


def _evaluate_tp_production_gate(
    tp_path: Path | None,
    tech_pack: dict | None,
    audit_path: Path | None,
    gate_report: dict | None,
    gate_report_path: Path | None,
    as_of_date: date,
    mode: str = "draft",
    pre_mold: bool = False,
) -> tuple[bool, list[str]]:
    """P0-N04 / Decision 1A: Verify tech_pack via jewelry_gate_check.py --production-approval + gate-report.json binding."""
    issues: list[str] = []
    if tp_path is None or not tp_path.is_file() or not isinstance(tech_pack, dict):
        return False, ["缺少 FACTORY_TECH_PACK.json"]

    tp_sku = str(tech_pack.get("skuCode") or "").strip()
    tp_rev = str(tech_pack.get("version") or tech_pack.get("revision") or "").strip()
    cli_args = ["--tech-pack", str(tp_path), *(["--stage", "04", "--pre-mold"] if pre_mold else ["--production-approval"]), "--as-of-date", as_of_date.isoformat()]
    if audit_path is not None and audit_path.is_file():
        cli_args.extend(["--audit-report", str(audit_path)])
    _, gres, gerr = _run_sibling_json(GATE_SCRIPT, cli_args)
    if gres is None:
        issues.append(f"[FINAL_TECH_PACK_GATE_FAILED] jewelry_gate_check.py 生产门禁调用失败：{gerr or '空输出'}")
    elif gres.get("passed") is not True:
        issues.extend(gres.get("errors") or ["[FINAL_TECH_PACK_GATE_FAILED] 起版单未通过 jewelry_gate_check.py --production-approval"])

    if mode == "final":
        live_tp_sha = sha256_file(tp_path).lower()
        if gate_report is None or gate_report_path is None:
            issues.append(
                "[FINAL_GATE_REPORT_MISSING] 正式模式缺少起版单生产门禁报告（--gate-report 或 04-3d-cad/<sku>/gate-report.json）"
            )
        else:
            if gate_report.get("docType") != "jewelry-gate-check-report":
                issues.append(f"[FINAL_GATE_REPORT_STALE] {gate_report_path.name} docType 非法")
            if gate_report.get("passed") is not True or int(gate_report.get("error_count", 0)) != 0:
                issues.append(f"[FINAL_TECH_PACK_GATE_FAILED] {gate_report_path.name} 核验未通过")
            if gate_report.get("productionApproval") is not (not pre_mold) and not (pre_mold and gate_report.get("productionApproval") is True):
                issues.append(f"[FINAL_GATE_REPORT_STALE] {gate_report_path.name} 未开启 --production-approval 严格生产门禁")
            r_tp_sha = str(gate_report.get("techPackSha256") or (gate_report.get("inputs") or {}).get("techPackSha256") or "").strip().lower()
            if not SHA256_HEX_RE.match(r_tp_sha) or r_tp_sha != live_tp_sha:
                issues.append(f"[FINAL_GATE_REPORT_STALE] {gate_report_path.name} techPackSha256 与当前起版单不一致")
            r_sku = str(gate_report.get("skuCode") or "").strip()
            r_rev = str(gate_report.get("revision") or "").strip()
            if tp_sku and (not r_sku or r_sku != tp_sku):
                issues.append(f"[FINAL_GATE_REPORT_STALE] {gate_report_path.name} skuCode ({r_sku or '空'}) 与起版单 ({tp_sku}) 不一致")
            if tp_rev and (not r_rev or r_rev != tp_rev):
                issues.append(f"[FINAL_GATE_REPORT_STALE] {gate_report_path.name} revision ({r_rev or '空'}) 与起版单 ({tp_rev}) 不一致")

    return len(issues) == 0, issues


def _evaluate_domain_gates(
    sections: dict[str, str],
    brief_path: Path,
    stage_summaries: dict[str, dict],
    bom_budget: dict | None,
    bom_chain: dict,
    reconciliation: dict,
    tech_pack: dict | None,
    tp_path: Path | None,
    audit_path: Path | None,
    audit_eval: dict,
    v2_eval: dict | None,
    pkg_path: Path | None,
    gate_report: dict | None,
    gate_report_path: Path | None,
    pkg_gate_report: dict | None,
    pkg_gate_report_path: Path | None,
    prototype_variant: str,
    as_of_date: date,
    mode: str = "draft",
) -> dict[str, dict]:
    """P0-N04: Derive real audit checkStatus strictly from authoritative professional gate scripts."""
    doc01 = stage_summaries.get("01")
    sec2 = sections.get("2", "")
    ip_has_blacklist = bool(re.search(r"外观侵权避雷|高维权|规避|严禁", sec2)) and not UNFILLED_HINT_RE.search(sec2)
    ip_ok = bool(ip_has_blacklist and doc01 and doc01.get("sources"))

    plan_ok = bool(bom_budget and bom_chain.get("passed") and reconciliation.get("reconciliationStatus") == "VERIFIED")

    doc03 = stage_summaries.get("03")
    sec5 = sections.get("5", "")
    has_ev_refs = bool(re.search(r"evidence_refs\s*[：:]\s*\[[^\]]+\]", sec5)) or bool((tech_pack or {}).get("evidenceRefs"))
    design_ok = bool(doc03 and not doc03.get("missingHeadings") and has_ev_refs)

    tp_gate_ok, tp_gate_issues = _evaluate_tp_production_gate(
        tp_path, tech_pack, audit_path, gate_report, gate_report_path, as_of_date, mode=mode, pre_mold=prototype_variant == "v1_pre_mold"
    )
    proto_ok = bool(
        tech_pack is not None
        and audit_eval.get("status") == "VERIFIED_PASS"
        and tp_gate_ok
        and (prototype_variant != "v2_sample_return" or bool(v2_eval and v2_eval.get("passed")))
    )
    proto_issues = list(audit_eval.get("issues") or []) + tp_gate_issues

    gb_ok, gb_issues = _evaluate_packaging_and_gb_gate(
        brief_path=brief_path,
        pkg_path=pkg_path,
        tp_path=tp_path,
        pkg_gate_report=pkg_gate_report,
        pkg_gate_report_path=pkg_gate_report_path,
        as_of_date=as_of_date,
        mode=mode,
    )

    doc06 = stage_summaries.get("06")
    mkt_ok = bool(doc06 and not doc06.get("missingHeadings") and doc06.get("sources") and doc06.get("conclusions"))

    master_ok = bool(ip_ok and plan_ok and design_ok and proto_ok and gb_ok and mkt_ok)
    return {
        "ip_clearance": {"passed": ip_ok, "status": "PASS" if ip_ok else "PENDING"},
        "planning_gate": {"passed": plan_ok, "status": "PASS" if plan_ok else "PENDING"},
        "design_gate": {"passed": design_ok, "status": "PASS" if design_ok else "PENDING"},
        "factory_boundary": {"passed": proto_ok, "status": "PASS" if proto_ok else "PENDING", "issues": proto_issues},
        "gb_packaging": {"passed": gb_ok, "status": "PASS" if gb_ok else "PENDING", "issues": gb_issues},
        "marketing_gate": {"passed": mkt_ok, "status": "PASS" if mkt_ok else "PENDING"},
        "master_closure": {"passed": master_ok, "status": "PASS" if master_ok else "PENDING"},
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
                dims = probe_image_size(cand)
                if cand.suffix.lower() in RASTER_IMAGE_EXTS and (dims is None or dims.get("width", 0) <= 0 or dims.get("height", 0) <= 0):
                    continue
                return {
                    "role": role_id,
                    "path": str(cand),
                    "exists": True,
                    "dimensions": dims,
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
    """Paginate tables exceeding max_rows into clean continuation slides (never drops rows or flips layout)."""
    tbl = base_slide.get("table")
    if not tbl or len(tbl.get("rows") or []) <= max_rows:
        sl = dict(base_slide)
        if tbl:
            sl["layoutType"] = "comparison_table"
            sl["isTableContinuation"] = False
            sl["tablePageIndex"] = 1
            sl["tablePageTotal"] = 1
        return [sl]
    rows = tbl["rows"]
    headers = tbl.get("headers") or []
    total_pages = math.ceil(len(rows) / max_rows)
    out: list[dict] = []
    for p_idx in range(total_pages):
        chunk = rows[p_idx * max_rows : (p_idx + 1) * max_rows]
        sl = dict(base_slide)
        sl["title"] = f"{base_slide['title']}（{p_idx + 1}/{total_pages}）"
        sl["table"] = {"headers": headers, "rows": chunk}
        sl["layoutType"] = "comparison_table"
        sl["isTableContinuation"] = p_idx > 0
        sl["tablePageIndex"] = p_idx + 1
        sl["tablePageTotal"] = total_pages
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


def _format_category_ergonomics(tech_pack: dict | None) -> tuple[str, str, str]:
    """Return category-aware (spec_col_header, spec_cell_val, ergo_summary_bullet) without forcing ring-only dims."""
    dims = (tech_pack or {}).get("dimensionsMm") or {}
    cat = str((tech_pack or {}).get("productCategory") or "ring").strip().lower()
    min_wall = _fmt_val(dims.get("minWallThickness"), suffix="mm")
    if cat == "earring":
        spw = _fmt_val(dims.get("singlePieceWeightG"), suffix="g")
        fillet = _fmt_val(dims.get("filletRadiusMm"), suffix="mm")
        return "单只重与倒角", f"{spw} / {fillet}", f"耳饰单只净重 {spw}（日常红线 <=4.5g），倒角 {fillet}"
    if cat == "pendant":
        bail = _fmt_val(dims.get("bailInnerDiameterMm"), suffix="mm")
        clasp = _fmt_val(dims.get("chainClaspMaxMm"), suffix="mm")
        return "过链孔与链扣", f"{bail} / {clasp}", f"吊坠过链孔 {bail}（链扣 {clasp}，余量 >=0.60mm）"
    if cat in ("bracelet", "necklace", "bangle", "brooch"):
        lwh = dims.get("overallLWH")
        lwh_s = "×".join(str(x) for x in lwh) + "mm" if (isinstance(lwh, list) and len(lwh) == 3) else "[UNKNOWN]"
        fillet = _fmt_val(dims.get("filletRadiusMm"), suffix="mm")
        return "外廓与倒角", f"{lwh_s} / {fillet}", f"整体外廓 {lwh_s}，最小壁厚 {min_wall}，倒角 {fillet}"
    # Default: ring
    size_std = _fmt_val(dims.get("sizeStandard"))
    crown_h = _fmt_val(dims.get("crownHeight"), suffix="mm")
    shank_w = _fmt_val(dims.get("shankWidthBottom"), suffix="mm")
    shank_t = _fmt_val(dims.get("shankThicknessBottom"), suffix="mm")
    return "尺码与冠高", f"{size_std} / {crown_h}", f"戒臂底宽/厚 {shank_w} / {shank_t}，日常冠高 {crown_h}"


def _sanitize_slide_need_unlock(
    sl: dict,
    slide_idx: int,
    max_bullets: int,
    all_unlocks: list[str],
    mode: str,
) -> tuple[dict, list[str], list[str]]:
    """NFKC-aware full-field [NEED_UNLOCK] isolator across title, subtitle, kicker, bullets, columnTitles, KPIs & tables."""
    slide_unlocks: list[str] = []
    blocked_slots: list[str] = []

    def _record_unlock(raw_str: str, slot_name: str) -> None:
        cleaned = re.sub(r"^[-*]\s*", "", str(raw_str)).strip()
        if cleaned and cleaned not in slide_unlocks:
            slide_unlocks.append(cleaned)
        if cleaned and cleaned not in all_unlocks:
            all_unlocks.append(cleaned)
        blocked_slots.append(f"S{slide_idx}:{slot_name}")

    out = dict(sl)

    # 1. Title
    raw_title = str(out.get("title", "")).strip()
    if _has_need_unlock(raw_title):
        _record_unlock(raw_title, "title")
        final_title = f"第 {slide_idx:02d} 页（待解锁项见备注）"
    else:
        final_title = raw_title if slide_idx == 1 else compress_action_title(raw_title, MAX_ACTION_TITLE_CJK)
    out["title"] = final_title

    # 2. Subtitle & kicker
    for fld in ("subtitle", "kicker"):
        if fld in out and out.get(fld) is not None:
            fv = str(out.get(fld) or "")
            if _has_need_unlock(fv):
                _record_unlock(fv, fld)
                out[fld] = "[待解锁见备注]"

    # 3. columnTitles
    if isinstance(out.get("columnTitles"), list):
        safe_ct: list[str] = []
        for ci, ct in enumerate(out["columnTitles"], 1):
            cts = str(ct)
            if _has_need_unlock(cts):
                _record_unlock(cts, f"columnTitles[{ci}]")
                safe_ct.append(f"维度 0{ci}（待解锁见备注）")
            else:
                safe_ct.append(cts)
        out["columnTitles"] = safe_ct

    # 4. KPIs
    if isinstance(out.get("kpis"), list):
        safe_kpis: list[dict] = []
        for ki, kpi in enumerate(out["kpis"], 1):
            if not isinstance(kpi, dict):
                continue
            kcopy = dict(kpi)
            for kf in ("value", "label", "note"):
                kv = str(kcopy.get(kf, ""))
                if _has_need_unlock(kv):
                    _record_unlock(kv, f"kpis[{ki}].{kf}")
                    kcopy[kf] = "[待解锁见备注]"
            safe_kpis.append(kcopy)
        out["kpis"] = safe_kpis

    # 5. Bullets
    cleaned_bullets: list[str] = []
    for b in list(out.get("bullets") or []):
        bs = str(b)
        cb, withheld = compress_bullet_point(bs, MAX_BULLET_CJK)
        if withheld:
            _record_unlock(withheld, "bullets")
            continue
        if cb:
            cleaned_bullets.append(cb)
        if len(cleaned_bullets) >= max_bullets:
            break
    if not cleaned_bullets and slide_unlocks and mode == "draft":
        cleaned_bullets = ["相关待证宣称已完整转入备注待解锁清单"]
    out["bullets"] = cleaned_bullets

    # 6. Tables (headers + rows)
    if isinstance(out.get("table"), dict):
        tbl = out["table"]
        safe_headers = []
        for hi, hcell in enumerate(tbl.get("headers") or [], 1):
            hs = str(hcell)
            if _has_need_unlock(hs):
                _record_unlock(hs, f"table.headers[{hi}]")
                safe_headers.append("[待解锁见备注]")
            else:
                safe_headers.append(hs)
        safe_rows = []
        for ri, row in enumerate(tbl.get("rows") or [], 1):
            safe_row = []
            for ci, cell in enumerate(row, 1):
                cs = str(cell)
                if _has_need_unlock(cs):
                    _record_unlock(cs, f"table.rows[{ri}][{ci}]")
                    safe_row.append("[待解锁见备注]")
                else:
                    safe_row.append(cs)
            safe_rows.append(safe_row)
        out["table"] = {**tbl, "headers": safe_headers, "rows": safe_rows}

    return out, slide_unlocks, blocked_slots



def competitor_rows(rows):
    aliases = [("品牌","品牌名称","竞品","竞品角色","竞品品牌","竞品名称","对标品牌"),
               ("成色与克重区间","成色与克重","材质成色与克重","成色克重"), ("主石","主石配置","主石类型"),
               ("零售价带","零售价","价格带"), ("差异化空位","核心差异空位","差异化","差异空位")]
    result, mapping = [], None
    for row in rows:
        headers = [str(v).strip(" *`") for v in row]
        indexes = [[i for i,h in enumerate(headers) if h in names] for names in aliases]
        if indexes[0]:
            if any(len(v)>1 for v in indexes) or not all(indexes[i] for i in (0,1,3,4)):
                raise ValueError("COMPETITOR_HEADER")
            mapping = indexes
            width = len(row)
        elif mapping and not re.fullmatch(r"[\s:|-]+","".join(row)):
            if len(row) != width:
                raise ValueError("COMPETITOR_WIDTH")
            result.append([row[v[0]] if v else "[UNKNOWN]" for v in mapping])
    return result


def reconcile_competitors(brief, summary):
    first,second = competitor_rows(brief),competitor_rows(summary)
    if first and second and sorted(first)!=sorted(second):
        raise ValueError("COMPETITOR_CONFLICT")
    return first or second


# chart_allowed / chart_data / chart_json / chart_sources 已统一收敛至 v2.chart_png_utils 并于顶部重导出。


def slot_keys(number, scope, variant):
    keys = []
    skus = scope["skuIds"]
    if number == "01":
        keys.extend((key,"竞品实图") for key in scope["competitorIds"])
    if number == "02":
        for sku in skus:
            keys.extend((sku,"尺寸示意-"+key) for key in scope["sizes"][sku])
    if number == "03":
        for family in dict.fromkeys(scope["familyMap"].values()):
            keys.extend((family,role) for role in ("母题来源","提炼","变体"))
        for sku in skus:
            keys.extend((sku,role) for role in ("3A","3B","比例线稿","工艺定位","检索截图（脱敏）"))
    if number in ("03","06") and len(skus)>1:
        keys.append(("系列","系列阵图"))
    if number == "04":
        for sku in skus:
            roles = ["工艺定位","壁厚局部","表面分区"] + list(scope["features"][sku])
            roles += ["返样实拍"] if variant=="v2_sample_return" else ["白模叠图","3B"]
            keys.extend((sku,role) for role in roles)
    if number in ("05","06"):
        for box in scope["boxIds"]:
            keys.extend((box,role) for role in ("开盒","闭盒","内托剖面"))
        for product in scope["deliverables"]:
            for flag,role in (("display","陈列"),("wearing","佩戴"),("scene","场景"),("video","定帧")):
                if product[flag+"Required"]:
                    keys.append((product["id"],role))
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("SLOT_CARDINALITY")
    return keys


def scope_pages(number, scope, root, variant):
    targets = slot_keys(number, scope, variant)
    items = {}
    for item in scope["inputs"]:
        if item.get("purpose") in ("chart","backfill") or number not in item.get("decks",[]):
            continue
        key = (item["subject"], item["role"])
        if key in items or (key not in targets and not item.get("optional")):
            raise ValueError("SLOT_MISMATCH")
        if key not in targets:
            targets.append(key)
        items[key] = item
    pages, used = [], set()
    for subject,role in targets:
        item = items.get((subject,role))
        label = subject+" · "+role
        ref = dict(role=label,exists=False,path="",assetTier="T01")
        if item:
            allowed = {"竞品实图":["T01"],"3A":["T03"],"3B":["T04"],"返样实拍":["T08"],"定帧":["T10"],
                       "开盒":["T07","T09"],"闭盒":["T07","T09"],"内托剖面":["T07","T09"],
                       "佩戴":["T06","T09"],"场景":["T06","T09"],"陈列":["T07","T09"]}
            if role in allowed and item["tier"] not in allowed[role]:
                raise ValueError("SLOT_TIER:"+label)
            path = _resolve_safe_project_asset(item["path"],root)
            dims = probe_image_size(path) if path else None
            if not dims or item["sha256"] in used or sha256_file(path)!=item["sha256"]:
                raise ValueError("SLOT_ASSET:"+label)
            used.add(item["sha256"])
            ref.update(path=str(path),dimensions=dims,exists=True,assetTier=item["tier"],sourceId=item["id"])
        pages.append(dict(layoutType="macro_gallery_pair",kicker="EVIDENCE / "+number,title=label,
                          imageRefs=[ref],bullets=[item["caption"] if item else "待补 "+label],
                          notesSource="批准素材索引" if item else "待补",provenance={"slot":label}))
    return pages

def build_slides_for_deck(
    canonical_deck: str,
    deck_bp: dict,
    meta: dict[str, str],
    sections: dict[str, str],
    brief_path: Path,
    stage_summaries: dict[str, dict],
    brief_skus: list[dict],
    bom_budget: dict | None,
    bom_chain: dict,
    tech_pack: dict | None,
    tp_path: Path | None,
    audit_report: dict | None,
    audit_path: Path | None,
    audit_verify_report: dict | None,
    audit_verify_path: Path | None,
    packaging_spec: dict | None,
    pkg_path: Path | None,
    gate_report: dict | None,
    gate_report_path: Path | None,
    pkg_gate_report: dict | None,
    pkg_gate_report_path: Path | None,
    bom_report_path: Path | None,
    renders_dir: Path | None,
    project_root: Path | None,
    presets_cfg: dict,
    as_of_date: date,
    prototype_variant: str = "v1_pre_mold",
    mode: str = "draft",
    reconciliation: dict | None = None,
    sample_return: dict | None = None,
    sample_return_path: Path | None = None,
    meta_unlocks: list[str] | None = None,
) -> dict:
    """Build slides strictly from verified sources with zero hardcoded fake numbers,
    per-deck/per-category field checks, gold_by_gram support, real audit & gate status,
    SKU continuation preservation, NFKC full-field [NEED_UNLOCK] isolation, and dynamic expansion.
    """
    missing_facts: list[str] = []
    all_logs: list[str] = []
    all_unlocks: list[str] = list(meta_unlocks or [])
    need_unlock_blocked_slots: list[str] = []
    source_sku_order: list[str] = []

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

    # Read-only extraction (NO unconditional missing_facts pollution across deck types!)
    bom_skus_list: list[dict] = []
    if isinstance(bom_budget, dict):
        if isinstance(bom_budget.get("skus"), list):
            bom_skus_list = [x for x in bom_budget["skus"] if isinstance(x, dict)]
        elif bom_budget.get("skuCode"):
            bom_skus_list = [bom_budget]

    sku_code = str(
        (tech_pack or {}).get("skuCode")
        or (brief_skus[0]["skuCode"] if brief_skus else (bom_skus_list[0].get("skuCode") if bom_skus_list else "[UNKNOWN]"))
    )

    angles = _resolve_six_angles(tech_pack, renders_dir, project_root, sku_code)
    hero_angle = angles[0]
    bottom_angle = angles[4]
    macro_angle = angles[5]

    dims = (tech_pack or {}).get("dimensionsMm") or {}
    wv = (tech_pack or {}).get("weightAndVolume") or {}
    bom = (tech_pack or {}).get("bomEconomics") or {}
    if not bom and bom_skus_list:
        bom = bom_skus_list[0].get("bomEconomics") or {}
        if not wv:
            wv = bom_skus_list[0].get("weightAndVolume") or {}

    bom_eval_by_sku = bom_chain.get("evalBySku") or {}
    tp_eval_by_sku = bom_chain.get("tpEvalBySku") or {}
    primary_bom_eval = (
        tp_eval_by_sku.get(sku_code)
        if (canonical_deck == "3d-prototyping" and sku_code in tp_eval_by_sku)
        else (bom_eval_by_sku.get(sku_code) or tp_eval_by_sku.get(sku_code))
    )
    bom_disp = _derive_bom_display(bom, wv, primary_bom_eval)
    alloy_val = _fmt_val(
        ((tech_pack or {}).get("metalSpec") or {}).get("alloy")
        or (brief_skus[0]["alloy"] if brief_skus else None)
        or (((bom_skus_list[0].get("metalSpec") or {}).get("alloy")) if bom_skus_list else None)
    )
    net_wt_val = _fmt_val(wv.get("estimatedNetWeightG"), suffix="g")
    raw_max_wt = wv.get("targetWeightBudgetMaxG") or (brief_skus[0]["weightMaxG"] if brief_skus else None)
    max_wt_val = _fmt_val(raw_max_wt, suffix="" if str(raw_max_wt or "").endswith("g") else "g")
    if max_wt_val == "[UNKNOWN]g":
        max_wt_val = "[UNKNOWN]"
    vol_val = _fmt_val(wv.get("blenderNetVolumeMm3"), suffix="mm3")
    min_wall_val = _fmt_val(dims.get("minWallThickness"), suffix="mm")
    spec_col_hdr, spec_col_val, ergo_bullet = _format_category_ergonomics(tech_pack)
    price_val = bom_disp["priceDisplay"]
    profit_val = bom_disp["profitDisplay"]
    price_label = bom_disp["priceLabel"]
    profit_label = bom_disp["profitLabel"]

    # Real audit evaluation delegated to blender_jewelry_audit.py (P0-N04)
    audit_eval = _evaluate_audit_evidence(
        audit_report=audit_report,
        audit_path=audit_path,
        audit_verify_report=audit_verify_report,
        audit_verify_path=audit_verify_path,
        tech_pack=tech_pack,
        tp_path=tp_path,
        bom_report_path=bom_report_path,
        min_wall_val=min_wall_val,
        net_wt_val=net_wt_val,
        max_wt_val=max_wt_val,
        mode=mode,
    )
    audit_bullets = audit_eval["bullets"]

    # Real V2 sample return evaluation (Decision 2A + P0-N06)
    v2_eval = (
        _evaluate_v2_sample_return(sample_return, sample_return_path, tech_pack, stage_summaries, project_root, sku_code)
        if (canonical_deck == "3d-prototyping" and prototype_variant == "v2_sample_return")
        else None
    )

    # Real domain gate evaluation strictly delegated to professional gate scripts (P0-N04)
    domain_gates = _evaluate_domain_gates(
        sections=sections,
        brief_path=brief_path,
        stage_summaries=stage_summaries,
        bom_budget=bom_budget,
        bom_chain=bom_chain,
        reconciliation=reconciliation or {"passed": False, "reconciliationStatus": "NOT_VERIFIED", "checkedPairs": [], "mismatches": []},
        tech_pack=tech_pack,
        tp_path=tp_path,
        audit_path=audit_path,
        audit_eval=audit_eval,
        v2_eval=v2_eval,
        pkg_path=pkg_path,
        gate_report=gate_report,
        gate_report_path=gate_report_path,
        pkg_gate_report=pkg_gate_report,
        pkg_gate_report_path=pkg_gate_report_path,
        prototype_variant=prototype_variant if canonical_deck == "3d-prototyping" else "production",
        as_of_date=as_of_date,
        mode=mode,
    )

    # Build real SKU table rows (supports both fixed_price & gold_by_gram)
    sku_table_headers = (
        ["SKU 编号", "角色", "材质成色", "净重上限", "按克零售收入", "单件净利"]
        if bom_disp["pricingMode"] == "gold_by_gram"
        else ["SKU 编号", "角色", "材质成色", "净重上限", "零售价", "毛利率"]
    )
    sku_table_rows: list[list[str]] = []
    sku_family_map: dict[str, str] = {}
    hero_skus: list[str] = []
    bom_by_sku = {str(x.get("skuCode")): x for x in bom_skus_list if x.get("skuCode")}

    if brief_skus:
        for s in brief_skus:
            sc = s["skuCode"]
            b_obj = bom_by_sku.get(sc)
            row_price = s["retailPrice"]
            row_profit = s["grossMargin"]
            if b_obj:
                d_row = _derive_bom_display(b_obj.get("bomEconomics"), b_obj.get("weightAndVolume"), bom_eval_by_sku.get(sc))
                if d_row["pricingMode"] == "gold_by_gram":
                    row_price = d_row["priceDisplay"]
                    row_profit = d_row["profitDisplay"]
                else:
                    if row_price == "[UNKNOWN]" and d_row["priceDisplay"] != "[UNKNOWN]":
                        row_price = d_row["priceDisplay"]
                    if row_profit == "[UNKNOWN]" and d_row["profitDisplay"] != "[UNKNOWN]":
                        row_profit = d_row["profitDisplay"]
                fam = str(b_obj.get("family") or b_obj.get("productFamily") or "").strip()
                if fam:
                    sku_family_map[sc] = fam
            sku_table_rows.append([sc, s["role"], s["alloy"], s["weightMaxG"], row_price, row_profit])
            if any(tok in str(s.get("role", "")) for tok in ("主推", "核心", "形象", "Hero", "hero")):
                hero_skus.append(sc)
    elif bom_skus_list:
        for item in bom_skus_list:
            sc = str(item.get("skuCode", "[UNKNOWN]"))
            wvv = item.get("weightAndVolume") or {}
            d_row = _derive_bom_display(item.get("bomEconomics"), wvv, bom_eval_by_sku.get(sc))
            role_txt = str(item.get("role") or item.get("productCategory") or "[UNKNOWN]")
            sku_table_rows.append([
                sc,
                role_txt,
                str(((item.get("metalSpec") or {}).get("alloy")) or "[UNKNOWN]"),
                f"{wvv['targetWeightBudgetMaxG']}g" if wvv.get("targetWeightBudgetMaxG") is not None else "[UNKNOWN]",
                d_row["priceDisplay"],
                d_row["profitDisplay"],
            ])
            fam = str(item.get("family") or item.get("productFamily") or "").strip()
            if fam:
                sku_family_map[sc] = fam
            if item.get("isHero") is True or any(tok in role_txt for tok in ("主推", "核心", "形象", "Hero", "hero")):
                hero_skus.append(sc)
    elif tech_pack:
        sku_table_rows.append([sku_code, str(tech_pack.get("productCategory", "[UNKNOWN]")), alloy_val, max_wt_val, price_val, profit_val])
        hero_skus.append(sku_code)
    else:
        sku_table_rows.append(["[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]"])

    # Packaging real summary (no fake green)
    pkg_rows: list[list[str]] = []
    if isinstance(packaging_spec, dict) and packaging_spec:
        pkg_cost = packaging_spec.get("packagingCost")
        pkg_rp = packaging_spec.get("retailPrice")
        ratio_txt = f"{(float(pkg_cost) / float(pkg_rp)) * 100:.1f}%" if (pkg_cost and pkg_rp) else "[UNKNOWN]"
        pkg_rows = [
            ["首饰盒与内衬", f"槽位 {packaging_spec.get('insertSlotLWMm', '[UNKNOWN]')} / 盖净高 {packaging_spec.get('lidInnerHeadroomMm', '[UNKNOWN]')}mm", f"出血 {packaging_spec.get('printBleedMm', '[UNKNOWN]')}mm", f"占比 {ratio_txt}"],
            ["防氧化内衬", f"无硫内衬={'是' if packaging_spec.get('sulfurFreeLiner') else '否'}（材质 {packaging_spec.get('alloy', '[UNKNOWN]')}）", "禁含硫胶水", "实测数据"],
            ["印后工艺", f"烫金字高 {packaging_spec.get('foilTextHeightMm', '[UNKNOWN]')}mm", f"线宽 {packaging_spec.get('foilLineWidthMm', '[UNKNOWN]')}mm", f"单套 ¥{pkg_cost if pkg_cost is not None else '[UNKNOWN]'}"],
        ]
    else:
        pkg_rows = [
            ["外盒与内衬槽", "[UNKNOWN]（待读 packaging-spec.json）", "规范要求出血 3.0mm", "[UNKNOWN]"],
            ["防氧化内衬", "[UNKNOWN]（易氧化材质须无硫内衬）", "禁含硫胶水", "[UNKNOWN]"],
            ["印后与国标挂牌", "[UNKNOWN]（待核 GB 11887-2012/2026、GB 28480-2012/2026、GB/T 16552-2017）", "字高 >=2.2mm / 线宽 >=0.25mm", "[UNKNOWN]"],
        ]

    # Parse real competitors from BRIEF §2 or 01 stage summary (ZERO hardcoded 头部标杆 A)
    scope = deck_bp.get("scope")
    try:
        table = [line.strip().strip("|").split("|") for line in sections.get("2","").splitlines() if line.strip().startswith("|")]
        comp_rows = reconcile_competitors([[c.strip() for c in r] for r in table],
                                          stage_summaries.get("01",{}).get("keyDataTableRows",[]))
    except ValueError as exc:
        missing_facts.append(str(exc))
        comp_rows = []
    if canonical_deck == "market-research" and (len({r[0] for r in comp_rows}) < 5 or any("[UNKNOWN]" in r for r in comp_rows)):
        missing_facts.append("COMPETITOR_INCOMPLETE")
    has_real_comp_rows = bool(comp_rows)
    if not comp_rows:
        comp_rows = [
            ["[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "[UNKNOWN]", "待补 5 竞品实采表"],
            ["本系列卡位", meta["category"], "[UNKNOWN]", price_val, meta["positioning"]],
        ]

    families = parse_brief_families(sections, brief_skus, bom_budget=bom_budget, stage_summaries=stage_summaries)
    if scope:
        sku_family_map = scope["familyMap"]
        families = list(dict.fromkeys(sku_family_map.values()))
    # Stage-curated real assets for dynamic visual expansion (P1-R06)
    s03_design_assets = _resolve_stage_assets_by_tiers(stage_summaries, project_root, ("03",), {"T03", "T04", "T05"})

    def _prov(files: list[str], secs: list[str], bindings: list[str] | None = None, tiers: list[str] | None = None) -> dict:
        return {
            "sourceFiles": files,
            "sections": secs,
            "dataBindings": bindings or [],
            "assetTiers": tiers or [],
        }

    def _register_sku_rows_for_integrity(rows: list[list[str]]) -> None:
        for r in rows:
            if r:
                m_s = SKU_CODE_RE.search(str(r[0]))
                if m_s:
                    source_sku_order.append(m_s.group(1))

    raw_slides: list[dict] = []

    if canonical_deck == "market-research":
        doc01 = stage_summaries.get("01")
        src01 = ["COLLECTION_BRIEF.md"] + ([doc01["path"]] if doc01 else [])
        # Stage 01 KPI #3 avoids injecting Stage 02 BOM [UNKNOWN] when BOM not yet created
        s01_kpi3_val = profit_val if profit_val != "[UNKNOWN]" else (
            (doc01["keyData"][0]["value"][:14] if (doc01 and doc01.get("keyData")) else f"{len(comp_rows)} 样本")
            if has_real_comp_rows
            else "[UNKNOWN]"
        )
        s01_kpi3_lbl = profit_label if profit_val != "[UNKNOWN]" else (
            (doc01["keyData"][0]["label"][:14] if (doc01 and doc01.get("keyData")) else "竞品实采样本")
            if has_real_comp_rows
            else "竞品实采基准"
        )
        s01_kpi3_note = "阶段 01 商业立项基准" if profit_val == "[UNKNOWN]" else "以阶段 02 终审为准"
        # Retain the source labels. A category or audience is not a capacity or process claim.
        capability = [v for v in dict.fromkeys(s1 + s2) if v.startswith(("供应链产能：", "核心工艺优势："))]
        if not capability:
            capability = list(dict.fromkeys(s1[:1] + s2[:1]))
        if not capability:
            capability = ["供应链产能：[UNKNOWN]", "核心工艺优势：[UNKNOWN]"]
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "bullets": [meta["category"], f"基准金价：{meta['goldBenchmark']}"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["header", "§1"])},
            {"layoutType": "executive_summary", "kicker": "01 / R&D CHARTER", "title": "研发目标任务书与核心立项结论", "bullets": _or_unknown(s1, "stage01.conclusions"), "notesSource": "COLLECTION_BRIEF §1 + 01-market-research.md", "provenance": _prov(src01, ["§1", "## 汇报结论"])},
            {"layoutType": "two_column_cards", "kicker": "02 / SCOPE & CHANNEL", "title": "目标赛道定界与首发渠道策略", "columnTitles": ["赛道与定位", "首发渠道与节点"], "bullets": [f"赛道品类：{meta['category']}", f"定位声明：{meta['positioning']}", f"渠道节点：{meta['launchChannel']}", "依据阶段 01 实采口径定界"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["§1"])},
            {"layoutType": "kpi_metrics", "kicker": "03 / GOLD SENSITIVITY", "title": "当日基准金价与波动承受边界", "kpis": [{"value": meta["goldBenchmark"][:14], "label": "基准金价锚点", "note": "严禁混入品牌零售价"}, {"value": "±15%", "label": "规划测算范围", "note": "情景结果见02分册"}, {"value": s01_kpi3_val, "label": s01_kpi3_lbl, "note": s01_kpi3_note}], "bullets": [f"基准金价：{meta['goldBenchmark']}", f"首发渠道：{meta['launchChannel']}"], "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src01, ["§1"], ["goldBenchmark"])},
        ]
        raw_slides.extend(_chunk_table_slides(
            {"layoutType": "comparison_table", "kicker": "04 / COMPETITORS", "title": "竞品材质成色、克重区间与价带拆解", "table": {"headers": ["竞品角色", "成色与克重", "主石配置", "零售价带", "核心差异空位"], "rows": comp_rows}, "bullets": _or_unknown(s2[:2], "stage01.competitors"), "notesSource": "COLLECTION_BRIEF §2", "provenance": _prov(src01, ["§2", "## 关键数据"])},
            max_rows=max_table_rows,
        ))
        raw_slides.extend([
            {"layoutType": "three_column_pillars", "kicker": "05 / CAPABILITY", "title": "自有资源与供应链承接能力盘点", "bullets": [*capability[:2], f"渠道承接：{meta['launchChannel']}"], "notesSource": "01-market-research.md", "provenance": _prov(src01, ["§1", "§2"])},
            {"layoutType": "two_column_cards", "kicker": "06 / JTBD & SOCIAL", "title": "核心客群画像与社媒意图实证", "columnTitles": ["客群待办任务", "社媒意图与规模"], "bullets": _or_unknown(s2, "stage01.jtbd_social"), "notesSource": "01-market-research.md", "provenance": _prov(src01, ["§2"])},
            {"layoutType": "compliance_checklist", "kicker": "07 / IP CLEARANCE", "title": "外观近似点与检索范围", "checkStatus": domain_gates["ip_clearance"]["status"], "bullets": ["高维权经典母形禁区已写入阶段 03 设计否决依据", "所有竞品外观差异化证据归档至 01-market-research/", "未补采数据一律标待补证严禁拍脑袋编造"], "notesSource": "COLLECTION_BRIEF §2", "provenance": _prov(src01, ["§2"])},
            {"layoutType": "closing_signoff", "kicker": "DECISION GATE", "title": "阶段 01 立项拍板与下阶段契约", "bullets": (doc01.get("decisions")[:3] if (doc01 and doc01.get("decisions")) else ["确认研发目标任务书、赛道品类与首发渠道", "确认当日基准金价日期与外观侵权避雷清单"]), "notesSource": "HANDOFF.md", "provenance": _prov(src01, ["## 待决策项"])},
        ])

    elif canonical_deck == "product-planning":
        doc02 = stage_summaries.get("02")
        src02 = ["COLLECTION_BRIEF.md"] + ([doc02["path"]] if doc02 else []) + (["02-product-planning/bom-budget.json"] if bom_budget else [])
        sku_cnt = len([r for r in sku_table_rows if r and r[0] != "[UNKNOWN]"])
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "bullets": [meta["category"], f"SKU 数量：{sku_cnt or '[UNKNOWN]'}"], "notesSource": "COLLECTION_BRIEF §3–§4", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "executive_summary", "kicker": "01 / POSITIONING", "title": "系列定位宣言与商业企划结论", "bullets": _or_unknown(s3, "stage02.conclusions"), "notesSource": "02-product-planning.md", "provenance": _prov(src02, ["§3", "## 汇报结论"])},
            {"layoutType": "timeline_roadmap", "kicker": "02 / LAUNCH WAVES", "title": "主推、辅助、促销结构与分批上市波次", "bullets": _or_unknown(s3[:3], "stage02.launchWaves") + [f"首发渠道：{meta['launchChannel']}"], "notesSource": "COLLECTION_BRIEF §3–§4", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "kpi_metrics", "kicker": "03 / ECONOMICS", "title": "价格带锚定、克重上限与盈利红线", "kpis": [{"value": max_wt_val, "label": "代表款净重上限", "note": "严控金重防定价脱节"}, {"value": price_val, "label": price_label, "note": bom_disp["priceNote"]}, {"value": profit_val, "label": profit_label, "note": bom_disp["profitNote"]}], "bullets": _or_unknown(s3[:2], "stage02.financials"), "notesSource": "bom-budget.json", "provenance": _prov(src02, ["§3", "bom-budget.json"], ["pricingMode", bom_disp["pricingMode"]])},
        ]
        _register_sku_rows_for_integrity(sku_table_rows)
        raw_slides.extend(_chunk_table_slides(
            {"layoutType": "comparison_table", "kicker": "04 / SKU MATRIX", "title": "SKU 金字塔矩阵与单款 BOM 预算表", "table": {"headers": sku_table_headers, "rows": sku_table_rows}, "bullets": ["逐款核对净重上限、售价和毛利率", "成本与预算差异须重新核算"], "notesSource": "COLLECTION_BRIEF §4 + bom-budget.json", "provenance": _prov(src02, ["§4", "bom-budget.json"])},
            max_rows=max_table_rows,
        ))
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "05 / ANTI-PATTERNS", "title": "六项规划风险与核验记录", "checkStatus": domain_gates["planning_gate"]["status"], "bullets": ["先锁金重上限与 BOM 再出设计图，禁倒置流程", "配石规格与通用链扣复用，控开模与备石周期", "核对渠道扣点、退货改圈与国检证书周期"], "notesSource": "02-product-planning.md", "provenance": _prov(src02, ["§3", "§4"])},
            {"layoutType": "closing_signoff", "kicker": "PLANNING GATE", "title": "阶段 02 财务模型与 SKU 矩阵签字", "bullets": (doc02.get("decisions")[:3] if (doc02 and doc02.get("decisions")) else ["确认 SKU 矩阵、净重上限与盈利门禁", "冻结 bom-budget.json 移交阶段 03 产品设计"]), "notesSource": "HANDOFF.md", "provenance": _prov(src02, ["## 待决策项"])},
        ])

    elif canonical_deck == "product-design":
        doc03 = stage_summaries.get("03")
        src03 = ["COLLECTION_BRIEF.md"] + ([doc03["path"]] if doc03 else [])
        cover_design_img = s03_design_assets[0] if s03_design_assets else hero_angle
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["philosophy"], "imageRefs": [cover_design_img], "bullets": [meta["category"], f"产品家族数：{len(families) or '[UNKNOWN]'}"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src03, ["§5"], tiers=[cover_design_img["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "01 / DESIGN DNA", "title": "视觉哲学、固定基因与跨品类变化规则", "bullets": _or_unknown(s5, "stage03.philosophy"), "notesSource": "03-product-design.md", "provenance": _prov(src03, ["§5", "## 汇报结论"])},
        ]
        # Expand strictly by real product families & curated stage 03 assets (P1-R06 + P0-R03 zero-drop pagination)
        for f_idx, fam in enumerate(families or ["[UNKNOWN]"], 1):
            fam_rows = [r for r in sku_table_rows if r and sku_family_map.get(r[0]) == fam]
            if not fam_rows:
                missing_facts.append("FAMILY_MAPPING:" + fam)
                raw_slides.append(dict(layoutType="macro_gallery_pair",kicker="FAMILY / DESIGN",title=fam+" · 母题与比例待核",imageRefs=[dict(role=role,exists=False,path="",assetTier="T03") for role in ("母题演变","比例线稿")],bullets=["按款补签后归入矩阵"],notesSource="§5",provenance=_prov(src03,["§5"])))
                raw_slides.append(dict(layoutType="executive_summary",kicker="FAMILY",title=fam+" · 款号映射待补",bullets=["待核家族与款号"],notesSource="§4",provenance=_prov(src03,["§4"])))
                continue
            fam_sku = fam_rows[0][0] if (fam_rows and fam_rows[0][0] != "[UNKNOWN]") else sku_code
            fam_alloy = fam_rows[0][2] if (fam_rows and len(fam_rows[0]) > 2 and fam_rows[0][2] != "[UNKNOWN]") else alloy_val
            raw_slides.append(
                {"layoutType": "section_divider", "kicker": f"FAMILY {f_idx:02d} / 主视觉", "title": f"{fam} · 主视觉与美学方向", "subtitle": meta["philosophy"], "bullets": [f"家族：{fam}"], "notesSource": "03-product-design.md", "provenance": _prov(src03, ["§5"])}
            )
            family_notes = ["按真实 SKU 清单展开，禁空款凑页"]
            if len(fam_rows) == 1:
                missing = [h for h, v in zip(sku_table_headers, fam_rows[0]) if v == "[UNKNOWN]"]
                family_notes.append("核对依据：COLLECTION_BRIEF §4 SKU 矩阵与 §5 设计约束")
                if missing:
                    family_notes.append("待补字段：" + "、".join(missing))
            _register_sku_rows_for_integrity(fam_rows)
            raw_slides.extend(_chunk_table_slides(
                {"layoutType": "comparison_table", "kicker": f"FAMILY {f_idx:02d} / 全款矩阵", "title": f"{fam} 全款矩阵与配石材质配置", "table": {"headers": sku_table_headers, "rows": fam_rows}, "bullets": family_notes, "notesSource": "COLLECTION_BRIEF §4–§5", "provenance": _prov(src03, ["§4", "§5"])},
                max_rows=max_table_rows,
            ))
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": f"FAMILY {f_idx:02d} / 主推款与工艺细节", "title": f"{fam} 主推款 3A 母图与 3B 工艺细节", "columnTitles": ["主推款母形与 3A", "工艺细节与 3B 标注"], "bullets": [f"代表款号：{fam_sku}（材质 {fam_alloy}）", f"{spec_col_hdr}：{spec_col_val}" if tech_pack else f"设计规则：{s5[0] if s5 else '[UNKNOWN]'}", f"最小壁厚 {min_wall_val}" if tech_pack else "严格遵循 0.05mm 三视图叠标规范", "严禁简笔画替代 3A 正交高清母图"], "notesSource": "03-design/tech_drawings", "provenance": _prov(src03, ["§5"], tiers=["T03", "T04"])}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "DESIGN GATE", "title": "镶嵌门禁、外观维权与打样清单核验", "checkStatus": domain_gates["design_gate"]["status"], "bullets": ["莫氏硬度 <7.0 宝石与热敏石镶嵌方式逐款核对", "外观维权禁区复筛清零，无撞脸风险", "工艺证据挂接 craft-standards-matrix.json 具名 ID"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src03, ["§5"])},
            {"layoutType": "closing_signoff", "kicker": "SAMPLE GATE", "title": "阶段 03 设计母图与打样清单签字", "bullets": (doc03.get("decisions")[:3] if (doc03 and doc03.get("decisions")) else ["确认 3A 高清正交母图与 3B 0.05mm 三视图", "冻结首轮打样清单移交阶段 04 3D 预检起版"]), "notesSource": "HANDOFF.md", "provenance": _prov(src03, ["## 待决策项"])},
        ])

    elif canonical_deck == "3d-prototyping":
        doc04 = stage_summaries.get("04")
        src04 = ["COLLECTION_BRIEF.md"] + ([doc04["path"]] if doc04 else []) + (["FACTORY_TECH_PACK.json"] if tech_pack else []) + (["audit.json"] if audit_report else [])
        variant_cfg = (deck_bp.get("prototypeVariants") or {}).get(prototype_variant) or {}
        variant_label = variant_cfg.get("label", "V1 起版前评审")
        mat_range = " → ".join(variant_cfg.get("maturityRange") or ["M1", "M2", "M3", "M4"])
        raw_slides = [
            {"layoutType": "cover_asymmetric", "kicker": f"{en_kicker} · {variant_label}", "title": f"{col_title} · {zh_deck_title}", "subtitle": f"{variant_label}（工程成熟度 {mat_range}）", "imageRefs": [hero_angle], "bullets": [f"核心代表款：{sku_code} | 材质：{alloy_val}", f"评审形态：{variant_label}"], "notesSource": "COLLECTION_BRIEF §6 + 01_hero_3q", "provenance": _prov(src04, ["§6"], tiers=[hero_angle["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "01 / MATURITY & SCOPE", "title": f"{variant_label}与工程成熟度定位", "bullets": [f"当前评审态：{variant_label}（覆盖 {mat_range}）", f"代表款号：{sku_code}，净重上限 {max_wt_val}"] + ([audit_bullets[0], "量产须凭返样实测和独立签收"] if audit_eval["status"] != "VERIFIED_PASS" else _or_unknown(s6[:2], "stage04.conclusions")), "notesSource": "04-prototyping-review.md", "provenance": _prov(src04, ["§6", "## 汇报结论"])},
            dict(layoutType="timeline_roadmap", kicker="02 / EVIDENCE",title="本版工程依据与待签事项",bullets=[variant_label, *audit_bullets[:2], "返样与量产须分签"],notesSource="04-prototyping-review.md",provenance=_prov(src04,["§6"])),
            {"layoutType": "comparison_table", "kicker": "03 / ENGINEERING SPEC", "title": "起版核心工程参数与打样清单核对", "table": {"headers": ["款号", "材质成色", "净重上限", "最小壁厚", spec_col_hdr], "rows": [[sku_code, alloy_val, max_wt_val, min_wall_val, spec_col_val]]}, "bullets": [ergo_bullet, "精度要求：所有尺寸精确至 0.05mm", "尺寸溯源：起版单 FACTORY_TECH_PACK.json"], "notesSource": "FACTORY_TECH_PACK.json", "provenance": _prov(src04, ["FACTORY_TECH_PACK.json"])},
            {"layoutType": "six_angle_grid", "kicker": "04 / 6-ANGLE STUDIO", "title": "Blender Cycles 六视角棚拍总览", "imageRefs": angles, "bullets": ["主视 3/4 + 五工程微距视角等比呈现，严禁拉伸"], "notesSource": "04-3d-cad/studio_renders", "provenance": _prov(src04, ["studio_renders"], tiers=[a["assetTier"] for a in angles])},
            {"layoutType": "macro_gallery_pair", "kicker": "05 / MACRO AUDIT", "title": "仰视底托掏底与微距镶口结构核查", "imageRefs": [bottom_angle, macro_angle], "bullets": [f"承力最小壁厚登记值：{min_wall_val}（门禁 >=0.80mm）", "主石爪径 >=0.80mm，亭部与底托间隙 >=0.25mm"], "notesSource": "05_bottom_gallery + 06_macro_setting", "provenance": _prov(src04, ["studio_renders"], tiers=[bottom_angle["assetTier"], macro_angle["assetTier"]])},
            {"layoutType": "three_column_pillars", "kicker": "06 / GEOMETRY AUDIT", "title": "几何预检实测结果与缺陷追踪", "bullets": audit_bullets, "notesSource": "blender_jewelry_audit.py", "provenance": _prov(src04, ["audit.json"])},
            {"layoutType": "kpi_metrics", "kicker": "07 / WEIGHT & BOM", "title": "净体积克重与 BOM 盈利三方对账", "kpis": [{"value": net_wt_val, "label": "预估/实测净重", "note": f"预算上限 {max_wt_val}"}, {"value": price_val, "label": price_label, "note": f"净体积 {vol_val}"}, {"value": profit_val, "label": profit_label, "note": bom_disp["profitNote"]}], "bullets": [f"净体积 {vol_val}，净重 {net_wt_val}（上限 {max_wt_val}）", f"{price_label} {price_val}，{profit_label} {profit_val}"], "notesSource": "jewelry_weight_bom.py", "provenance": _prov(src04, ["bom-budget.json", "FACTORY_TECH_PACK.json"], ["estimatedNetWeightG", bom_disp["pricingMode"]])},
        ]
        if prototype_variant == "v2_sample_return" and v2_eval is not None:
            mw_txt = f"{v2_eval['measuredWeightG']}g" if v2_eval["measuredWeightG"] is not None else "[UNKNOWN]"
            delta_txt = f"{v2_eval['weightDeltaPct']:+.2f}%" if v2_eval["weightDeltaPct"] is not None else "[UNKNOWN]"
            v2_bullets = [
                f"样品 SKU：{v2_eval['skuCode']} | 修订号：{v2_eval['revision']}",
                f"样品实测克重：{mw_txt}（相对预估偏差 {delta_txt}）",
                f"试戴与手感复核：{v2_eval['wearTestSummary']}",
                f"实拍 T08 证据：{len(v2_eval['t08Photos'])} 张（{'齐备' if v2_eval['t08Photos'] else '[UNKNOWN]'}）",
            ]
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "08 / V2 SAMPLE RETURN", "title": "样品回版实测偏差与试版闭环核验", "columnTitles": ["实物与理论偏差", "试戴复核与试版闭环"], "bullets": v2_bullets, "notesSource": "sample-return.json + 04-prototyping-review.md", "provenance": _prov(src04, ["§6", "sample-return.json"], tiers=["T08"] if v2_eval["t08Photos"] else [])}
            )
            if v2_eval["t08Photos"]:
                t08_pair = v2_eval["t08Photos"][:2]
                raw_slides.append(
                    {"layoutType": "macro_gallery_pair", "kicker": "08B / T08 SAMPLE PHOTOS", "title": "首版实物样品 T08 实拍与卡尺复核", "imageRefs": t08_pair, "bullets": [f"样品实拍 SKU {v2_eval['skuCode']} ({v2_eval['revision']}) 实测 {mw_txt}", f"佩戴复核：{v2_eval['wearTestSummary']}"], "notesSource": "04-prototyping-review.md + sample-return.json", "provenance": _prov(src04, ["sample-return.json"], tiers=[p["assetTier"] for p in t08_pair])}
                )
        elif section_has_real_content(sections.get("5", "")) and (section_has_real_content(sections.get("6", "")) or tech_pack is not None):
            raw_slides.append(
                {"layoutType": "two_column_cards", "kicker": "08 / ERGONOMICS", "title": "佩戴人体工学红线与工艺证据溯源", "columnTitles": ["佩戴人体工学实测", "循证工艺引用"], "bullets": [ergo_bullet, f"最小壁厚实测 {min_wall_val}（承力红线 >=0.80mm）", "全部工程参数挂接 craft-standards-matrix.json 具名 ID", "极限工艺按试版三态审批追踪"], "notesSource": "COLLECTION_BRIEF §5", "provenance": _prov(src04, ["§5", "§6"])}
            )
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "09 / FACTORY BOUNDARY", "title": "概念预检与工厂精修 CAD 责任边界", "checkStatus": domain_gates["factory_boundary"]["status"], "bullets": ["失蜡缩水率放尺（1.5%–3.5%）与水口精修归属工厂 CAD", "移交 1:1 毫米 STL、FACTORY_TECH_PACK.json 与 6 视角精渲", "首版蜡模/银版实测签字后方可进入下一成熟度阶段"], "notesSource": "factory-cad-boundary.md", "provenance": _prov(src04, ["§6"])},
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
            {"layoutType": "compliance_checklist", "kicker": "04 / GB COMPLIANCE", "title": "国标印记与挂牌合规核验", "checkStatus": domain_gates["gb_packaging"]["status"], "bullets": ["贵金属纯度印记与厂家代号符合 GB 11887-2012（含第1号修改单；2027-11-01 换版 GB 11887-2026 预警）", "有害元素符合 GB 28480-2012（2027-04-01 换版 GB 28480-2026 预警），主石规范名称符合 GB/T 16552-2017", "挂牌五要素实填清零未填占位"], "notesSource": "COLLECTION_BRIEF §7", "provenance": _prov(src056, ["§7"])},
            {"layoutType": "three_column_pillars", "kicker": "05 / RETAIL DISPLAY", "title": "终端平柜、立柜分层与橱窗陈列方案", "bullets": ["平柜摆位：主推/辅助/促销分区动线与道具尺寸", "立柜分层：高/中/低视线层级与灯箱视觉配比", "橱窗模拟图：过 <=25% 比例门禁与人工终签"], "notesSource": "05-vi-packaging/display", "provenance": _prov(src056, ["§7"], tiers=["T07"])},
        ]
        raw_slides.extend([
            {"layoutType": "two_column_cards", "kicker": "06 / STORY & AD-LAW", "title": "主叙事故事文案与广告法合规审校", "columnTitles": ["主叙事依据", "广告法与去 AI 腔"], "bullets": _or_unknown(s8[:2], "stage06.copy") + ["逐条核对卖点与签版数据、实测记录", "须经 jewelry_gate_check.py --copy-context public_copy 复核"], "notesSource": "06-marketing-promotion.md", "provenance": _prov(src056, ["§8"])},
            {"layoutType": "timeline_roadmap", "kicker": "07 / NEW MEDIA", "title": "新媒体内容排期矩阵与素材分发", "bullets": ["预热期：3D 微距与工艺实证种草建立专业信任", "首发期：过审佩戴图、开箱仪式感与克重透明披露", "延续期：真实返图、达人测评与礼赠节点承接"], "notesSource": "06-marketing-promotion.md", "provenance": _prov(src056, ["§8"], tiers=["T06", "T10"])},
        ])
        raw_slides.extend([
            {"layoutType": "two_column_cards", "kicker": "08 / PR & UNLOCK", "title": "公关活动方案、媒体资料包与待解锁项", "columnTitles": ["公关与媒体资料包", "待解锁宣称隔离"], "bullets": ["公关活动：品鉴", "媒体资料包：中英文故事、棚拍与参数实证", "缺证宣称：全部转入备注待解锁清单，严禁上正文"], "notesSource": "COLLECTION_BRIEF §8", "provenance": _prov(src056, ["§8"])},
            {"layoutType": "closing_signoff", "kicker": "LAUNCH GATE", "title": "包材打样、终端陈列与宣发排期终审", "bullets": (doc06.get("decisions")[:3] if (doc06 and doc06.get("decisions")) else ["确认包装成本清单、国标挂牌与终端陈列道具打样", "终稿归集至 DELIVERABLES/03-给品牌与宣发包/ 与 04-视觉与视频资产包/"]), "notesSource": "HANDOFF.md", "provenance": _prov(src056, ["## 待决策项"])},
        ])

    else:  # master-proposal: strict locked 9-chapter order + single-ownership dedup + dynamic expansion (P1-R06)
        src_all = ["COLLECTION_BRIEF.md"] + [v["path"] for v in stage_summaries.values()]
        real_sku_cnt = len([r for r in sku_table_rows if r and r[0] != "[UNKNOWN]"])
        raw_slides = [
            # 开篇封面 + 开篇摘要
            {"layoutType": "cover_asymmetric", "kicker": en_kicker, "title": f"{col_title} · {zh_deck_title}", "subtitle": meta["positioning"], "imageRefs": [hero_angle], "bullets": [meta["category"], meta["launchChannel"]], "chapterCode": "OPENING", "notesSource": "COLLECTION_BRIEF §1–§8", "provenance": _prov(src_all, ["§1–§8"], tiers=[hero_angle["assetTier"]])},
            {"layoutType": "executive_summary", "kicker": "OPENING / 开篇摘要", "title": "开篇摘要与九章研发决策总览", "bullets": [f"系列定位：{meta['positioning']}", f"代表款与定价：{sku_code} / {price_val}（{profit_label} {profit_val}）", f"首发渠道与金价：{meta['launchChannel']} | {meta['goldBenchmark']}"], "chapterCode": "OPENING", "notesSource": "COLLECTION_BRIEF §1–§8", "provenance": _prov(src_all, ["§1–§8"])},
            # 01研发目标
            {"layoutType": "two_column_cards", "kicker": "CHAPTER 01 / 01研发目标", "title": "01研发目标：任务书、利润与周期边界", "columnTitles": ["研发任务目标", "资源与周期约束"], "bullets": _or_unknown(s1[:2], "ch01.rd_charter") + [f"基准金价：{meta['goldBenchmark']}", f"首发节点：{meta['launchChannel']}"], "chapterCode": "01", "notesSource": "COLLECTION_BRIEF §1", "provenance": _prov(src_all, ["§1"])},
        ]
        raw_slides.append(dict(layoutType="executive_summary",kicker="CHAPTER 02 / MARKET",title="市场结论与风险例外",chapterCode="02",bullets=_or_unknown(s2[:2],"market")+["详见01分册"],notesSource="01",provenance=_prov(src_all,["§2"])))
        # 03研发方向（唯一归属：定位哲学 + 固定/变化基因）
        raw_slides.append(
            {"layoutType": "three_column_pillars", "kicker": "CHAPTER 03 / 03研发方向", "title": "03研发方向：视觉哲学与母形基因规则", "bullets": [f"系列定位：{meta['positioning']}", f"视觉哲学：{meta['philosophy']}", f"家族延展：共 {len(families) or '[UNKNOWN]'} 个真实产品家族（{'、'.join(families[:3])}）"], "chapterCode": "03", "notesSource": "COLLECTION_BRIEF §3, §5", "provenance": _prov(src_all, ["§3", "§5"])}
        )
        # 04产品设计（按真实产品家族与阶段 03 精选资产动态展开）
        raw_slides.append(
            {"layoutType": "two_column_cards", "kicker": "CHAPTER 04 / 04产品设计", "title": "04产品设计：母图、三视图与人体工学", "columnTitles": ["设计母图与 3B 工程", "镶嵌与佩戴红线"], "bullets": _or_unknown(s5[:2], "ch04.design") + [f"最小壁厚 {min_wall_val}，{ergo_bullet}", "软石/热敏石严守镶嵌与冷镶红线"], "chapterCode": "04", "notesSource": "COLLECTION_BRIEF §5 + 03-product-design.md", "provenance": _prov(src_all, ["§5"], tiers=["T03", "T04"])}
        )
        if len(families) >= 2:
            raw_slides.extend(_chunk_table_slides(dict(layoutType="comparison_table", kicker="CHAPTER 04 / FAMILIES",title="家族与设计索引",chapterCode="04",table={"headers":["家族","分册"],"rows":[[f,"03 产品设计"] for f in families]},bullets=[],notesSource="03",provenance=_prov(src_all,["§5"]))))
        # 05商品规划（唯一归属：SKU 金字塔 + BOM 财务模型，多 SKU 动态挂载续表）
        raw_slides.append(
            {"layoutType": "kpi_metrics", "kicker": "CHAPTER 05 / 05商品规划", "title": "05商品规划：SKU 矩阵与 BOM 盈利防线", "kpis": [{"value": net_wt_val, "label": "代表款净重", "note": f"预算上限 {max_wt_val}"}, {"value": price_val, "label": price_label, "note": f"SKU 数 {real_sku_cnt or len(sku_table_rows)}"}, {"value": profit_val, "label": profit_label, "note": bom_disp["profitNote"]}], "bullets": _or_unknown(s3[:2], "ch05.planning"), "chapterCode": "05", "notesSource": "COLLECTION_BRIEF §3–§4 + bom-budget.json", "provenance": _prov(src_all, ["§3", "§4", "bom-budget.json"])}
        )
        if real_sku_cnt >= 1:
            _register_sku_rows_for_integrity(sku_table_rows)
            raw_slides.extend(_chunk_table_slides(
                {"layoutType": "comparison_table", "kicker": "CHAPTER 05 / SKU BUDGET", "title": "05商品规划：全系列 SKU 预算明细表", "table": {"headers": sku_table_headers, "rows": sku_table_rows}, "bullets": ["唯一归属第五章：全系列 SKU 克重与盈利预算对账"], "chapterCode": "05", "notesSource": "COLLECTION_BRIEF §4 + bom-budget.json", "provenance": _prov(src_all, ["§4", "bom-budget.json"])},
                max_rows=max_table_rows,
            ))
        # 06工艺验证（唯一归属：6 视角 + 微距审计 + M1-M7 + 工厂 CAD 边界 + 多主推/T08 实拍动态展开）
        raw_slides.extend([
            {"layoutType": "section_divider", "kicker": "CHAPTER 06 / 06工艺验证", "title": "06工艺验证：3D 预检与工厂起版边界", "subtitle": "六视角棚拍、微距底托审计与七级工程成熟度核验", "bullets": [f"代表款：{sku_code}（{alloy_val}）"], "chapterCode": "06", "notesSource": "COLLECTION_BRIEF §6", "provenance": _prov(src_all, ["§6"])},
            dict(layoutType="executive_summary",kicker="CHAPTER 06 / RISK",title="实测偏差与工艺风险",chapterCode="06",bullets=audit_bullets[:2]+["证据详见04分册"],notesSource="04",provenance=_prov(src_all,["§6"]))
        ])
        # 07VI包装终端（唯一归属：VI 色板字体 + 包装公差 + 国标印记 + 终端陈列）
        raw_slides.extend([
            {"layoutType": "vi_palette_board", "kicker": "CHAPTER 07 / 07VI包装终端", "title": "07VI包装终端：色板字阶与品牌识别", "bullets": _or_unknown(s7[:3], "ch07.vi"), "chapterCode": "07", "notesSource": "COLLECTION_BRIEF §7 + 05-vi-packaging.md", "provenance": _prov(src_all, ["§7"])},
            {"layoutType": "comparison_table", "kicker": "CHAPTER 07 / PACKAGING & GB", "title": "07VI包装终端：包装公差、国标与陈列", "table": {"headers": ["组件", "结构公差与材质", "印后与国标门禁", "实测状态"], "rows": pkg_rows}, "bullets": ["涵盖平柜摆位/立柜分层/橱窗模拟与 GB 11887-2012/2026、GB 28480-2012/2026、GB/T 16552-2017 挂牌"], "chapterCode": "07", "notesSource": "packaging-spec.json + 05-vi-packaging/display", "provenance": _prov(src_all, ["§7", "packaging-spec.json"], tiers=["T07"])},
        ])
        # 08上市推广（唯一归属：主叙事 + 广告法 0 禁词 + 新媒体排期 + PR 资料包）
        raw_slides.append(
            {"layoutType": "timeline_roadmap", "kicker": "CHAPTER 08 / 08上市推广", "title": "08上市推广：主叙事、社媒排期与公关", "bullets": _or_unknown(s8[:2], "ch08.marketing") + ["预热/首发/延续三段新媒体矩阵与公关资料包", "全量对外文案须过广告法 0 禁词与去 AI 腔审校"], "chapterCode": "08", "notesSource": "COLLECTION_BRIEF §8 + 06-marketing-promotion.md", "provenance": _prov(src_all, ["§8"], tiers=["T06", "T10"])}
        )
        # 09实施计划与决策 + 封底
        raw_slides.extend([
            {"layoutType": "compliance_checklist", "kicker": "CHAPTER 09 / 09实施计划与决策", "title": "09实施计划与决策：风险台账与闭环项", "checkStatus": domain_gates["master_closure"]["status"], "bullets": ["核对 10 类过程材料的排除记录", "全部待解锁宣称与试版项仅在此章台账与备注统一追踪", "四大交付包须单独核验，以签收记录为准"], "chapterCode": "09", "notesSource": "COLLECTION_BRIEF §1–§8 + HANDOFF.md", "provenance": _prov(src_all, ["§1–§8"])},
            {"layoutType": "closing_signoff", "kicker": "CLOSING / 封底", "title": "封底：全案终审拍板与上市放行签字", "bullets": ["确认九章总方案、单款财务盈利与首版打样/包材/宣发排期", "批准四大终稿交付包归集发布"], "chapterCode": "CLOSING", "notesSource": "HANDOFF.md", "provenance": _prov(src_all, ["HANDOFF.md"])},
        ])

    if scope:
        number = f"{deck_bp['order']:02d}"
        if number in ("02","06"):
            rows = []
            for gate in scope["gates"]:
                if gate["stage"] != "02":
                    continue
                for size in gate.get("sizes",[]):
                    rows.append([gate["sku"],str(size.get("sizeMm","[UNKNOWN]")),str(size.get("unit","[UNKNOWN]")),
                                 str(size.get("netG","[UNKNOWN]")),str(size.get("craftCost","[UNKNOWN]")),
                                 str(size.get("retailFee","[UNKNOWN]")),str(size.get("polishLoss","[UNKNOWN]")),str(size.get("castLoss","[UNKNOWN]"))])
            if rows:
                _register_sku_rows_for_integrity(rows)
                pos = next((i for i,r in enumerate(raw_slides) if r.get("chapterCode")=="06"),len(raw_slides)-2)
                raw_slides[pos:pos] = _chunk_table_slides(dict(layoutType="comparison_table",kicker="SIZE / COST",title="尺寸与工费损耗明细",chapterCode="05",table={"headers":["款号","尺寸mm","单位","净重g","加工元","零售工费","抛损率","铸损率"],"rows":rows},bullets=[],notesSource="02",provenance={"stage":"02"}))
            else:
                missing_facts.append("SLOT_SIZE_COST")
        if len(scope["modules"]) < 7:
            raw_slides[0]["subtitle"] = "部分交付 " + "、".join(scope["modules"]) + " · 排除 " + "、".join(scope["excluded"])
        try:
            for page in scope_pages(number,scope,project_root,prototype_variant):
                if not page["imageRefs"][0]["exists"]:
                    missing_facts.append("SLOT_MISSING:"+page["title"])
                if number=="06":
                    chapter = "04" if "阵图" in page["title"] else "08" if any(t in page["title"] for t in ("佩戴","场景","定帧")) else "07"
                    page["chapterCode"] = chapter
                    pos = max(i for i,r in enumerate(raw_slides) if r.get("chapterCode")==chapter)+1
                else:
                    pos = len(raw_slides)-1
                raw_slides.insert(pos,page)
        except (KeyError,ValueError,TypeError,OSError) as exc:
            missing_facts.append("SLOT_INVALID:"+str(exc))
        try:
            for spec in chart_sources(project_root,scope,number):
                topic=spec["topic"]
                chapter="05" if topic=="cost" else "02"
                title={"price":"竞品价格（元）","weight":"竞品克重（克）","cost":"成本与毛利额（元）",
                       "gold":"金价走势（元/克）","position":"单价（元）与客群渗透率（%）"}[topic]
                pos=len(raw_slides)-1
                if number=="06":
                    pos=max(i for i,r in enumerate(raw_slides) if r.get("chapterCode")==chapter)+1
                raw_slides.insert(pos,dict(layoutType="native_chart",chartSpec=spec,chapterCode=chapter,
                    title=title,kicker="DATA / "+spec["asOf"],notesSource="已审核数据",bullets=[],
                    provenance={"stage":"02" if topic=="cost" else "01"}))
        except (KeyError,TypeError,ValueError,OSError,ArithmeticError):
            raise ValueError("CHART_SOURCE_INVALID")
    # Move the original reference before sanitization, numbering and hashing.
    cover = raw_slides[0]
    cover["layoutType"] = "cover_centered"
    refs = cover.pop("imageRefs", [])
    if refs:
        pos = next((i for i, page in enumerate(raw_slides) if page["layoutType"] == "six_angle_grid"), 3)
        raw_slides.insert(pos, {"layoutType": "hero_image", "kicker": "COLLECTION",
            "title": col_title, "imageRefs": refs, "notesSource": cover["notesSource"],
            "provenance": cover["provenance"], "bullets": []})
    # Use actual subject transitions. Never split continuation tables.
    sections_to_show = {
        "market-research": ("04 /","07 /"), "product-planning": ("04 /",),
        "vi-packaging-marketing": ("04 /","07 /"), "3d-prototyping": ("06 /","09 /"),
        "master-proposal": ("CHAPTER 03 /","CHAPTER 09 /"),
    }.get(canonical_deck, ())
    if sections_to_show:
        for index in reversed([i for i, row in enumerate(raw_slides)
                               if row["kicker"].startswith(sections_to_show) and
                               not raw_slides[i-1]["kicker"].startswith(sections_to_show)]):
            if len(raw_slides)+1 >= deck_bp["suggestedSlideRange"][1]:
                break
            row = raw_slides[index]
            raw_slides.insert(index, {"layoutType":"section_divider", "kicker":row["kicker"],
                "title":re.sub(r"（\d+/\d+）$", "", row["title"]), "notesSource":row["notesSource"], "provenance":row["provenance"]})
    # A real decision block can close a long run after the last family or SKU table.
    if canonical_deck in ("product-planning", "product-design") and len(raw_slides)+1 < deck_bp["suggestedSlideRange"][1]:
        boundary = len(raw_slides)-2
        start = max((i for i, page in enumerate(raw_slides[:boundary])
                     if page["layoutType"] in ("section_divider", "hero_image", "macro_gallery_pair")), default=0)
        decision = raw_slides[boundary]
        if boundary-start-1 in (3, 4) and decision["layoutType"] == "compliance_checklist":
            design = canonical_deck == "product-design"
            raw_slides.insert(boundary, {
                "layoutType": "section_divider",
                "kicker": f"{len(families or [None])+1:02d} / DESIGN REVIEW" if design else "05 / PLANNING REVIEW",
                "title": "设计核验与打样决策" if design else "商品规划核验与签字",
                "notesSource": decision["notesSource"], "provenance": decision["provenance"],
            })
    raw_slides.insert(1, {"layoutType":"contents", "kicker":"CONTENTS", "title":"目录",
        "notesSource":cover["notesSource"], "provenance":cover["provenance"]})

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
        has_table = isinstance(sl.get("table"), dict) and bool(sl["table"].get("rows"))
        lt = "comparison_table" if has_table else sl["layoutType"]
        # P0-R03: Table & continuation slides are explicitly EXEMPT from anti-consecutive layout rewriting!
        if lt == prev_layout == "macro_gallery_pair":
            lt = "gallery_pair_continued"
        if not has_table and lt == prev_layout and lt!="native_chart":
            lt = "two_column_cards" if lt != "two_column_cards" else "three_column_pillars"
        prev_layout = lt

        sanitized, slide_unlocks, blocked_slots = _sanitize_slide_need_unlock(sl, idx, max_bullets, all_unlocks, mode)
        need_unlock_blocked_slots.extend(blocked_slots)
        final_title = sanitized["title"]
        cleaned_bullets = sanitized["bullets"]

        note_parts = [f"依据：{sanitized.get('notesSource', 'COLLECTION_BRIEF.md')}"]
        prov = sanitized.get("provenance") or {}
        if prov.get("sourceFiles"):
            note_parts.append("溯源：" + ", ".join(Path(f).name for f in prov["sourceFiles"][:3]))
        if all_logs and idx in (2, len(raw_slides)):
            note_parts.append(f"过程日志已过滤 {len(all_logs)} 条（不上正文页）")
        merged_unlocks = list(dict.fromkeys(slide_unlocks + (all_unlocks if idx == len(raw_slides) else [])))
        if merged_unlocks:
            note_parts.append("待解锁项（完整声明）：" + "；".join(merged_unlocks))
        notes_summary = " | ".join(note_parts)

        selected_assets = [str(ref.get("path", "")) for ref in (sanitized.get("imageRefs") or []) if ref.get("path")]
        all_text = " ".join([final_title, str(sanitized.get("subtitle", "")), *cleaned_bullets])
        slides.append({
            "slideNo": idx,
            **sanitized,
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

    topics = [p for p in slides[2:] if p["layoutType"] not in
              ("section_divider", "hero_image", "macro_gallery_pair", "gallery_pair_continued", "six_angle_grid")
              and not (p.get("table") and slides[p["slideNo"]-2].get("table"))]
    if canonical_deck == "master-proposal":
        topics = [next(p for p in slides if p.get("chapterCode") == n) for n in ("01","03","05","07")]
    slides[1]["bullets"] = [f"{p['slideNo']:02d}  {p['title']}" for p in
                            (topics[i * len(topics) // 4] for i in range(4))]
    slides[1]["bulletMaxCjkCount"] = max(map(count_cjk, slides[1]["bullets"]))
    slides[1]["cjkCharCount"] = count_cjk("目录" + "".join(slides[1]["bullets"]))
    return {
        "slides": slides,
        "missingFacts": missing_facts,
        "allUnlocks": all_unlocks,
        "needUnlockBlockedSlots": need_unlock_blocked_slots,
        "sourceSkuOrder": source_sku_order,
        "auditEval": audit_eval,
        "v2Eval": v2_eval,
        "domainGates": domain_gates,
        "bomDisp": bom_disp,
        "angles": angles,
        "families": families,
        "heroSkus": hero_skus,
    }


def _validate_required_core_fields(
    canonical_deck: str,
    deck_bp: dict,
    meta: dict[str, str],
    sections: dict[str, str],
    stage_summaries: dict[str, dict],
    bom_budget: dict | None,
    bom_disp: dict,
    tech_pack: dict | None,
    audit_eval: dict,
    angles: list[dict],
    style_info: dict,
    packaging_spec: dict | None,
) -> list[str]:
    """Check blueprint requiredCoreFields strictly per deck type and productCategory (never demands ring dims on non-rings)."""
    missing: list[str] = []
    req_fields = list(deck_bp.get("requiredCoreFields") or [])

    def _add(k: str) -> None:
        if k not in missing:
            missing.append(k)

    for field in req_fields:
        if field == "collectionTitle":
            if meta.get("collectionTitle") in ("", "[UNKNOWN]", "[待解锁见备注]"):
                _add("collectionTitle")
        elif field == "category":
            if meta.get("category") in ("", "[UNKNOWN]", "[待解锁见备注]"):
                _add("category")
        elif field == "positioning":
            if meta.get("positioning") in ("", "[UNKNOWN]", "[待解锁见备注]"):
                _add("positioning")
        elif field == "goldBenchmark":
            if meta.get("goldBenchmark") in ("", "[UNKNOWN]", "[待解锁见备注]"):
                _add("goldBenchmark")
        elif field == "philosophy":
            if meta.get("philosophy") in ("", "[UNKNOWN]", "[待解锁见备注]"):
                _add("philosophy")
        elif field == "designRules":
            doc03 = stage_summaries.get("03")
            if not section_has_real_content(sections.get("5", "")) and not (doc03 and doc03.get("conclusions")):
                _add("designRules")
        elif field == "bomFinancials":
            if not bom_budget or not bom_disp.get("complete"):
                _add("bomFinancials")
        elif field == "techPack":
            if not isinstance(tech_pack, dict) or not tech_pack:
                _add("techPack")
            else:
                if not tech_pack.get("skuCode"):
                    _add("techPack.skuCode")
                if not ((tech_pack.get("metalSpec") or {}).get("alloy")):
                    _add("techPack.metalSpec.alloy")
                wv = tech_pack.get("weightAndVolume") or {}
                if _to_float(wv.get("estimatedNetWeightG")) is None:
                    _add("techPack.weightAndVolume.estimatedNetWeightG")
                if _to_float(wv.get("targetWeightBudgetMaxG")) is None:
                    _add("techPack.weightAndVolume.targetWeightBudgetMaxG")
                dims = tech_pack.get("dimensionsMm") or {}
                if _to_float(dims.get("minWallThickness")) is None:
                    _add("techPack.dimensionsMm.minWallThickness")
                cat = str(tech_pack.get("productCategory") or "ring").strip().lower()
                if cat == "ring":
                    for rk in ("shankWidthBottom", "shankThicknessBottom", "crownHeight", "sizeStandard"):
                        val = dims.get(rk)
                        if val is None or str(val).strip() == "":
                            _add(f"techPack.dimensionsMm.{rk}")
                elif cat == "earring":
                    if _to_float(dims.get("singlePieceWeightG")) is None:
                        _add("techPack.dimensionsMm.singlePieceWeightG")
                elif cat == "pendant":
                    if _to_float(dims.get("bailInnerDiameterMm")) is None:
                        _add("techPack.dimensionsMm.bailInnerDiameterMm")
        elif field == "auditReport":
            if audit_eval.get("status") != "VERIFIED_PASS":
                _add("auditReport")
        elif field == "sixAngleRenders":
            existing_paths = [a["path"] for a in angles if a.get("exists")]
            if len(existing_paths) < 6 or len(set(existing_paths)) < 6:
                _add("sixAngleRenders")
        elif field == "viSystem":
            if style_info.get("routingLevel") != "L2_VI_OVERRIDE":
                _add("viSystem")
        elif field == "packagingSpec":
            if not isinstance(packaging_spec, dict) or not packaging_spec:
                _add("packagingSpec")
            else:
                for pk in ("packagingCost", "printBleedMm", "foilTextHeightMm", "foilLineWidthMm", "lidInnerHeadroomMm"):
                    if _to_float(packaging_spec.get(pk)) is None:
                        _add(f"packagingSpec.{pk}")
        elif field == "marketingCopy":
            doc06 = stage_summaries.get("06")
            if not (doc06 and doc06.get("conclusions")) and not section_has_real_content(sections.get("8", "")):
                _add("marketingCopy")
    return missing


def _validate_stage_docs_and_tiers(
    canonical_deck: str,
    deck_bp: dict,
    project_root: Path,
    stage_summaries: dict[str, dict],
    bom_budget: dict | None,
    packaging_spec: dict | None,
    slides: list[dict],
    prototype_variant: str,
    blueprints: dict,
    mode: str,
) -> tuple[list[str], list[str]]:
    """Enforce blueprint requiredStageDocs, 5-heading summary integrity, T01..T10 validity & minAssetTier."""
    errs: list[str] = []
    warns: list[str] = []
    formal_docs = blueprints.get("formalStageDocs") or {}
    rel_to_stage = {v: k for k, v in formal_docs.items() if k in ("01", "02", "03", "04", "05", "06")}
    tier_order = {str(t["code"]).upper(): idx for idx, t in enumerate(blueprints.get("assetAuthenticityTiers") or [], 1)}
    core_allowed = {str(t["code"]).upper(): bool(t.get("allowedInFinalCoreSlot")) for t in (blueprints.get("assetAuthenticityTiers") or [])}

    # 1. Invalid asset tiers in any parsed stage doc (NEVER silently promoted to T05!)
    for st_k, ss in stage_summaries.items():
        for bad_a in ss.get("invalidAssets") or []:
            msg = (
                f"[INVALID_ASSET_TIER] 阶段 {st_k} 文档 {Path(ss['path']).name} 中素材 {bad_a['role']} "
                f"分级非法或缺失（{bad_a['rawTier']}），须严格使用 T01..T10 且严禁自动提级 T05"
            )
            if mode == "final":
                errs.append(msg)
            else:
                warns.append(msg)

    # 2. Blueprint requiredStageDocs (enforced in final mode)
    for rel_doc in deck_bp.get("requiredStageDocs") or []:
        if rel_doc.endswith(".json"):
            if "bom-budget.json" in rel_doc:
                if not bom_budget:
                    errs.append(f"[FINAL_STAGE_DOC_MISSING] {canonical_deck} 缺少蓝图必需财务文档：{rel_doc}")
            elif "packaging-spec.json" in rel_doc:
                if not packaging_spec:
                    errs.append(f"[FINAL_STAGE_DOC_MISSING] {canonical_deck} 缺少蓝图必需包装规范：{rel_doc}")
            elif not (project_root / rel_doc).is_file():
                errs.append(f"[FINAL_STAGE_DOC_MISSING] {canonical_deck} 缺少蓝图必需 JSON 文档：{rel_doc}")
            continue
        st_key = rel_to_stage.get(rel_doc)
        ss = stage_summaries.get(st_key) if st_key else None
        if ss is None:
            errs.append(f"[FINAL_STAGE_DOC_MISSING] {canonical_deck} 缺少蓝图必需阶段详版文档：{rel_doc}")
            continue
        if ss.get("missingHeadings") or ss.get("emptyHeadings"):
            errs.append(
                f"[FINAL_STAGE_SUMMARY_INCOMPLETE] 阶段文档 {rel_doc} 固定 5 段摘要不完整或含空壳段："
                f"缺失/无效={ss.get('missingHeadings')}"
            )

    # 3. Collect real existing asset tiers from slides + parsed required stage docs
    observed_tiers: set[str] = set()
    for sl in slides:
        for ref in sl.get("imageRefs") or []:
            if ref.get("exists"):
                tc = str(ref.get("assetTier") or "").upper()
                if tc in tier_order:
                    observed_tiers.add(tc)
                    if canonical_deck in ("product-design", "3d-prototyping", "vi-packaging-marketing", "master-proposal"):
                        if not core_allowed.get(tc, False):
                            errs.append(
                                f"[FINAL_ASSET_TIER_FORBIDDEN] S{sl['slideNo']} 核心视觉槽位禁止在 final 模式使用参考级素材 {tc}"
                            )
    for st_k in deck_bp.get("triggerStages") or []:
        ss = stage_summaries.get(st_k)
        if not ss:
            continue
        doc_dir = Path(ss["path"]).parent
        for a in ss.get("assets") or []:
            tc = str(a.get("tierCode") or "").upper()
            if a.get("tierValid") and tc in tier_order:
                fp = _resolve_safe_project_asset(a.get("path", ""), project_root, extra_base=doc_dir)
                if fp is not None:
                    if fp.suffix.lower() in RASTER_IMAGE_EXTS:
                        dims_ok, img_err = probe_image_size_strict(fp)
                        if dims_ok is None:
                            msg = f"[FINAL_ASSET_IMAGE_INVALID] 阶段 {st_k} 精选素材 {fp.name} 无法通过纯 PNG 像素解码校验（{img_err}）"
                            if mode == "final":
                                errs.append(msg)
                            else:
                                warns.append(msg)
                            continue
                    observed_tiers.add(tc)

    # Check 03-design/<sku>/tech_drawings/ for T04 when 04 V1 runs
    if canonical_deck == "3d-prototyping" and prototype_variant == "v1_pre_mold":
        td_root = project_root / "03-design"
        if td_root.is_dir():
            for td_img in td_root.glob("*/tech_drawings/*"):
                if not td_img.is_file():
                    continue
                td_ext = td_img.suffix.lower()
                if td_ext in RASTER_IMAGE_EXTS:
                    if probe_image_size(td_img) is not None:
                        observed_tiers.add("T04")
                        break
                elif td_ext in (".pdf", ".svg"):
                    observed_tiers.add("T04")
                    break

    min_tier = str(deck_bp.get("minAssetTier") or "T01").upper()
    min_rank = tier_order.get(min_tier, 1)
    if min_rank > 1:
        max_seen = max((tier_order.get(t, 0) for t in observed_tiers), default=0)
        if max_seen < min_rank:
            errs.append(
                f"[FINAL_ASSET_TIER_INSUFFICIENT] {canonical_deck} 要求至少具备 {min_tier} 级实存资产，当前最高仅检测到 {sorted(observed_tiers) or ['NONE']}"
            )

    if canonical_deck == "3d-prototyping":
        vcfg = (deck_bp.get("prototypeVariants") or {}).get(prototype_variant) or {}
        for req_t in vcfg.get("requiredAssetTiers") or []:
            rt = str(req_t).upper()
            if rt not in observed_tiers:
                errs.append(
                    f"[FINAL_ASSET_TIER_INSUFFICIENT] 04 {prototype_variant} 缺少必需 {rt} 级实存素材（已检出：{sorted(observed_tiers) or ['NONE']}）"
                )

    return errs, warns


def _scan_final_visible_fields(slides: list[dict], meta: dict[str, str]) -> list[str]:
    """Exhaustively scan ALL visible slide & cover fields for [UNKNOWN], placeholders or blank required strings."""
    hits: list[str] = []

    def _chk(val: object, loc: str, allow_empty: bool = False) -> None:
        s = _normalize_guard_text(str(val if val is not None else "")).strip()
        if not s:
            if not allow_empty:
                hits.append(f"{loc}(空值)")
            return
        m = FINAL_VISIBLE_FORBIDDEN_RE.search(s)
        if m:
            hits.append(f"{loc}({m.group(0)})")
        elif s.upper() in {v.upper() for v in UNFILLED_LITERAL_VALUES}:
            hits.append(f"{loc}({s})")

    _chk(meta.get("collectionTitle"), "meta.collectionTitle")
    for sl in slides:
        sno = sl.get("slideNo", 0)
        _chk(sl.get("title"), f"S{sno}.title")
        if "subtitle" in sl and sl.get("subtitle") is not None:
            _chk(sl.get("subtitle"), f"S{sno}.subtitle", allow_empty=True)
        if "kicker" in sl and sl.get("kicker") is not None:
            _chk(sl.get("kicker"), f"S{sno}.kicker")
        for bi, b in enumerate(sl.get("bullets") or [], 1):
            _chk(b, f"S{sno}.bullets[{bi}]")
        for ci, ct in enumerate(sl.get("columnTitles") or [], 1):
            _chk(ct, f"S{sno}.columnTitles[{ci}]")
        for ki, kpi in enumerate(sl.get("kpis") or [], 1):
            if isinstance(kpi, dict):
                _chk(kpi.get("value"), f"S{sno}.kpis[{ki}].value")
                _chk(kpi.get("label"), f"S{sno}.kpis[{ki}].label")
                _chk(kpi.get("note"), f"S{sno}.kpis[{ki}].note", allow_empty=True)
        if isinstance(sl.get("table"), dict):
            tbl = sl["table"]
            for hi, hcell in enumerate(tbl.get("headers") or [], 1):
                _chk(hcell, f"S{sno}.table.headers[{hi}]")
            for ri, row in enumerate(tbl.get("rows") or [], 1):
                for ci, cell in enumerate(row, 1):
                    _chk(cell, f"S{sno}.table.R{ri}C{ci}")
    return hits


def _validate_final_approval(
    approval_record: dict | None,
    approval_path: Path | None,
    requested_build_state: str | None,
    mode: str,
    canonical_deck: str,
    meta: dict[str, str],
    tech_pack: dict | None,
    stage_summaries: dict[str, dict],
    as_of_date: date,
    pre_approval_content_sha: str,
    upstream_evidence_sha: str,
    blueprints: dict | None = None,
) -> tuple[str, list[str], dict]:
    """Decision 1A + P0-N03: FINAL_APPROVED MUST bind scope (collectionId, deckType, revision) + content/evidence SHA-256."""
    errors: list[str] = []
    if mode == "draft":
        if requested_build_state in ("FORMAL_PROPOSAL", "FINAL_APPROVED"):
            errors.append(
                f"[FINAL_APPROVAL_INVALID] draft 模式禁止声明 buildState={requested_build_state}（须使用 --mode final）"
            )
        return "INTERNAL_REVIEW", errors, {"verified": False, "path": str(approval_path) if approval_path else None}

    # In final mode, default without approval receipt is strictly FORMAL_PROPOSAL
    want_final_approved = (requested_build_state == "FINAL_APPROVED") or (
        requested_build_state is None and approval_record is not None
    )
    if not want_final_approved:
        return (requested_build_state or "FORMAL_PROPOSAL"), errors, {"verified": False, "path": None}

    if not isinstance(approval_record, dict) or not approval_record:
        errors.append(
            "[FINAL_APPROVAL_REQUIRED] FINAL_APPROVED 必须绑定真实终签审批回执 JSON（--approval-record 或 07-deck/final-approval.json）"
        )
        return "FORMAL_PROPOSAL", errors, {"verified": False, "path": str(approval_path) if approval_path else None}

    if approval_record.get("approved") is not True:
        errors.append("[FINAL_APPROVAL_INVALID] 终签审批回执中 approved 必须为 true")

    approver = str(approval_record.get("approvedBy") or "").strip()
    if not approver or _is_placeholder_value(approver) or approver in ("待签", "签字人"):
        errors.append("[FINAL_APPROVAL_INVALID] 终签审批回执缺少真实非占位 approvedBy 签字人")

    adate_str = str(approval_record.get("approvedDate") or "").strip()
    try:
        adate = date.fromisoformat(adate_str)
        if adate > as_of_date:
            errors.append(f"[FINAL_APPROVAL_INVALID] 终签日期 {adate_str} 晚于核验基准日 {as_of_date.isoformat()}")
    except ValueError:
        errors.append(f"[FINAL_APPROVAL_INVALID] 终签审批回执缺少合法 ISO approvedDate：{adate_str!r}")

    if meta.get("briefStatus") != "LOCKED-S6":
        errors.append(f"[FINAL_APPROVAL_INVALID] FINAL_APPROVED 要求 BRIEF 状态为 LOCKED-S6，当前为 {meta.get('briefStatus')}")

    # Mandatory scope binding: collectionId, deckType, revision (empty scope FORBIDDEN)
    raw_rec_deck = str(approval_record.get("deckType") or "").strip()
    rec_deck = normalize_deck_type(raw_rec_deck, blueprints) if raw_rec_deck else ""
    if not rec_deck:
        errors.append("[FINAL_APPROVAL_SCOPE_MISSING] 终签审批回执缺少必填 deckType 绑定（禁止空范围跨方案复用）")
    elif rec_deck != canonical_deck:
        errors.append(f"[FINAL_APPROVAL_INVALID] 终签回执 deckType ({raw_rec_deck}) 与当前目标 ({canonical_deck}) 不一致")

    rec_cid = str(approval_record.get("collectionId") or "").strip()
    expected_cid = str(meta.get("collectionId") or (tech_pack or {}).get("collectionId") or "").strip()
    if not rec_cid:
        errors.append("[FINAL_APPROVAL_SCOPE_MISSING] 终签审批回执缺少必填 collectionId 绑定（禁止跨系列复用）")
    elif not expected_cid or rec_cid != expected_cid:
        errors.append(f"[FINAL_APPROVAL_INVALID] 终签回执 collectionId ({rec_cid}) 与本系列 ({expected_cid or '未声明'}) 不一致")

    rec_rev = str(approval_record.get("revision") or "").strip()
    expected_rev = str(meta.get("revision") or (tech_pack or {}).get("version") or "").strip()
    if not rec_rev:
        errors.append("[FINAL_APPROVAL_SCOPE_MISSING] 终签审批回执缺少必填项目 revision 绑定")
    elif not expected_rev or rec_rev != expected_rev:
        errors.append(f"[FINAL_APPROVAL_INVALID] 终签回执 revision ({rec_rev}) 与当前项目版本 ({expected_rev or '未声明'}) 不一致")

    # Mandatory content & upstream evidence digest binding (auto-invalidates on any upstream MD/data edit)
    rec_pre_sha = str(approval_record.get("preApprovalContentSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(rec_pre_sha):
        errors.append("[FINAL_APPROVAL_DIGEST_MISSING] 终签审批回执缺少合法 64 位 preApprovalContentSha256 内容摘要绑定")
    elif rec_pre_sha != pre_approval_content_sha.lower():
        errors.append(
            f"[FINAL_APPROVAL_CONTENT_DRIFT] 终签回执 preApprovalContentSha256 ({rec_pre_sha[:12]}) "
            f"与当前规范化正文 ({pre_approval_content_sha[:12]}) 不一致，上游文案或数据变更后旧回执自动失效"
        )

    rec_ev_sha = str(approval_record.get("upstreamEvidenceSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(rec_ev_sha):
        errors.append("[FINAL_APPROVAL_DIGEST_MISSING] 终签审批回执缺少合法 64 位 upstreamEvidenceSha256 上游证据摘要绑定")
    elif rec_ev_sha != upstream_evidence_sha.lower():
        errors.append(
            f"[FINAL_APPROVAL_EVIDENCE_DRIFT] 终签回执 upstreamEvidenceSha256 ({rec_ev_sha[:12]}) "
            f"与当前上游证据集 ({upstream_evidence_sha[:12]}) 不一致，请基于最新稿重新签署"
        )

    missing_all_stages = [
        st for st in ("01", "02", "03", "04", "05", "06")
        if st not in stage_summaries or stage_summaries[st].get("missingHeadings")
    ]
    if missing_all_stages:
        errors.append(
            f"[FINAL_APPROVAL_INVALID] FINAL_APPROVED 要求 01-06 全部阶段详版文档齐备并通过五段校验，缺失/不完整阶段：{', '.join(missing_all_stages)}"
        )

    if errors:
        return "FORMAL_PROPOSAL", errors, {"verified": False, "path": str(approval_path) if approval_path else None}
    return "FINAL_APPROVED", [], {
        "verified": True,
        "path": str(approval_path) if approval_path else None,
        "approvedBy": approver,
        "approvedDate": adate_str,
        "collectionId": rec_cid,
        "deckType": rec_deck,
        "revision": rec_rev,
        "preApprovalContentSha256": rec_pre_sha,
        "upstreamEvidenceSha256": rec_ev_sha,
    }


def _canonical_plan_payload(
    plan: dict,
    asset_hashes: dict[str, str] | None = None,
    *,
    include_build_state: bool = True,
) -> dict:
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
                "sourceId": str(ref.get("sourceId") or ""),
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
            **({"chartSpec": sl["chartSpec"]} if "chartSpec" in sl else {}),
            "checkStatus": sl.get("checkStatus"),
            "notesSource": sl.get("notesSource"),
            "notesSummary": sl.get("notesSummary"),
            "imageRefs": norm_imgs,
            **({"editorial":sl["editorial"]} if "editorial" in sl else {}),
        })
    style = plan.get("style") or {}
    meta = plan.get("collectionMeta") or {}
    payload: dict = {
        "deckType": plan.get("deckType"),
        "mode": plan.get("mode"),
        "prototypeVariant": plan.get("prototypeVariant"),
        "collectionTitle": meta.get("collectionTitle"),
        "sourceSkuOrder": plan.get("sourceSkuOrder") or [],
        "style": {
            "routingLevel": style.get("routingLevel"),
            "basePresetId": style.get("basePresetId"),
            "palette": style.get("palette"),
            "typography": style.get("typography"),
            "layoutStyle": style.get("layoutStyle"),
        },
        "slides": norm_slides,
        **({"edition":plan["edition"]} if "edition" in plan else {}),
        **({"backfill":plan["backfill"]} if "backfill" in plan else {}),
    }
    if include_build_state:
        payload["buildState"] = plan.get("buildState")
    else:
        payload["collectionId"] = meta.get("collectionId")
        payload["revision"] = meta.get("revision")
    return payload


def compute_pre_approval_content_sha256(plan: dict, asset_hashes: dict[str, str] | None = None) -> str:
    """P0-N03: Canonical digest BEFORE approval binding (excludes buildState & finalApproval to prevent circular dependency)."""
    payload = _canonical_plan_payload(plan, asset_hashes, include_build_state=False)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compute_plan_content_sha256(plan: dict, asset_hashes: dict[str, str] | None = None) -> str:
    """P0-N07: Canonical SHA-256 digest over ALL rendered slide & style fields (byte-identical to jewelry_pptx_build.py)."""
    payload = _canonical_plan_payload(plan, asset_hashes, include_build_state=True)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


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
        "演示层 Swiss · 单图审阅 " + json.dumps(st["layoutStyle"].get("heroReview", "未确认，白底"), ensure_ascii=False),
        "## 逐页萃取大纲表",
        "",
        "| 页码 | 版式类型 | 结论型标题（汉字数） | 短要点（每条 <=25 字） | 精选素材与等级 | Speaker Notes 与溯源摘要 |",
        "|---:|---|---|---|---|---|",
    ]
    for warning in st.get("warnings", []) + plan.get("warnings", []):
        if "PAGE_REVIEW_REQUIRED" in str(warning):
            lines.insert(2, str(warning))
    for sl in plan.get("slides", []):
        bullets_txt = "；".join(sl.get("bullets") or []) or "—"
        if sl.get("chartSpec"):
            bullets_txt=chart_preview(sl)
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


def chart_preview(sl):
    spec=sl["chartSpec"]
    return " · ".join([sl["title"],spec["kind"],*spec["series"],
                     *(r["label"]+" "+"/".join(r["values"]) for r in spec["rows"])])


def render_style_preview_html(plan: dict) -> str:
    cover = plan["slides"][0]
    e = html.escape
    charts="".join("<p>"+e(chart_preview(sl))+"</p>" for sl in plan["slides"] if sl.get("chartSpec"))
    if "edition" in plan:
        from v2.editorial import tokens
        skin=tokens()["colors"]["skins"][cover["editorial"]["skin"]]
        return ("<!doctype html><meta charset=utf-8><style>body{width:1920px;height:1080px;margin:0;"
                "background:"+skin["base"]+";color:"+skin["ink"]+";font:144px/162px Noto Sans CJK SC}"
                "main{position:absolute;left:108px;top:312px;width:948px}footer{font-size:24px;margin-left:108px}"
                "</style><main>"+e(cover["title"])+"</main><footer>"+e(plan["filename"])+" · "+
                e(str(plan["slideCount"]))+" · "+e(plan["edition"]["content"])+"</footer>"+charts)
    from v2.editorial import palette,tokens
    colors=palette(tokens()["colors"]["defaultSkin"])
    title = e(cover["kicker"].split(" · ")[0])
    meta = [e(str(v)) for v in cover.get("bullets", [])] + ["", ""]
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>
    body{{margin:0;width:1920px;height:1080px;position:relative;background:{colors['bg']};color:{colors['textPrimary']};
    font:20px/1.15 "Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif;letter-spacing:3px}}
    header,footer{{position:absolute;left:108px;right:108px;display:flex;justify-content:space-between}}
    header{{top:94px}}footer{{bottom:80px}}main{{position:absolute;top:50%;left:108px;width:1704px;text-align:center;transform:translateY(-50%)}}
    h1{{font-size:144px;line-height:1.05;letter-spacing:-2px;margin:0 0 40px}}
    h2{{font:500 40px/1.2 "PingFang SC","Microsoft YaHei",sans-serif;letter-spacing:1px}}
    p{{font-size:26px;letter-spacing:0;color:{colors['textSecondary']}}}</style><body>
    <header><span>{meta[0]}</span><span>{meta[1]}</span></header>
    <main><h1>{title}</h1><h2>{e(cover['title'])}</h2><p>{e(cover.get('subtitle',''))}</p></main>
    <footer><span>COLLECTION</span><span>01</span></footer>{'<section style="padding-top:1080px">'+charts+'</section>' if charts else ''}</body></html>"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_deck_plan.py",
        description=(
            "SHIP jewelry-rd L0 珠宝汇报 PPT 两级自动风格路由、6 份正式蓝图大纲规划（兼容旧 4 份别名）与 1 页 16:9 视觉锁版生成器"
            "（100% Python 3 标准库，零外部依赖，零硬编码假数据；支持 --mode draft/final 与 V1/V2 起版评审双态）。"
        ),
    )
    parser.add_argument("--brief", type=Path, default=None, help="COLLECTION_BRIEF.md 路径（旧 2.x 蓝图模式必填；--v3-proposal 模式可选）")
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
        default=None,
        help="目标珠宝汇报 PPT 类型（旧 2.x 蓝图模式必填；--v3-proposal 模式无需指定）",
    )
    parser.add_argument("--v3-proposal", type=Path, default=None, help="新规范 3.0 提案规划输入 JSON（含 seriesName、skus、可选 scope/stages/audience/cooperation/channelPlan/representativeSkus）")
    parser.add_argument("--scope", choices=["full", "stage", "cooperation"], default=None, help="3.0 提案范围：full（默认七章+同源PDF）、stage（仅指定阶段 PPT）或 cooperation（仅合作报价方案）")
    parser.add_argument("--stages", default=None, help="配合 --scope stage 指定阶段编号，逗号分隔如 02,04")
    parser.add_argument("--audience", default=None, help="3.0 目标受众：internal（内部领导）/ factory（工厂）/ channel（品牌或渠道）/ executor（项目执行人）")
    parser.add_argument("--project-root", type=Path, default=None, help="可选：3.0 项目根目录（自动扫描 04 设计/结构/六面图 与 05 过程去重货盘回填规划）")
    parser.add_argument("--separate-stage-decks", action="store_true", help="配合 --scope stage：多阶段各出独立 PPTX 规划")
    parser.add_argument("--include-section-dividers", action="store_true", help="3.0 提案可选插入黑底右半锚定章节过渡页（section_divider）")
    parser.add_argument("--mode", choices=["draft", "final"], default="draft", help="出片严格档位（默认 draft 标 [UNKNOWN]；final 强制前置冻结、零缺失核心数据与财务对账）")
    parser.add_argument("--prototype-variant", choices=["v1_pre_mold", "v2_sample_return"], default="v1_pre_mold", help="04 产品工程与起版评审形态（V1 起版前评审 / V2 样品回版评审）")
    parser.add_argument("--build-state", choices=["INTERNAL_REVIEW", "FORMAL_PROPOSAL", "FINAL_APPROVED"], default=None, help="可选出片状态标签（内部评审版 / 正式提案版 / 最终批准版）")
    parser.add_argument("--tech-pack", type=Path, default=None, help="可选：FACTORY_TECH_PACK.json 路径")
    parser.add_argument("--bom-budget", type=Path, default=None, help="可选：bom-budget.json 路径（默认自动探测 02-product-planning/bom-budget.json）")
    parser.add_argument("--bom-report", type=Path, default=None, help="可选：jewelry_weight_bom.py 输出的核算报告 JSON 路径（默认自动探测 02-product-planning/bom-report.json）")
    parser.add_argument("--audit-report", type=Path, default=None, help="可选：Blender 几何审计 audit.json 路径")
    parser.add_argument("--audit-verify-report", type=Path, default=None, help="可选：blender_jewelry_audit.py --verify-report 输出的核验报告 JSON 路径（默认自动探测 audit-verify.json）")
    parser.add_argument("--gate-report", type=Path, default=None, help="可选：jewelry_gate_check.py 起版生产门禁报告 JSON 路径（默认自动探测 04-3d-cad/<sku>/gate-report.json）")
    parser.add_argument("--packaging-spec", type=Path, default=None, help="可选：packaging-spec.json 路径（默认自动探测 05-vi-packaging/packaging/packaging-spec.json）")
    parser.add_argument("--packaging-gate-report", type=Path, default=None, help="可选：jewelry_gate_check.py 阶段 05 包装国标门禁报告 JSON 路径（默认自动探测 05-vi-packaging/packaging/gate-report.json）")
    parser.add_argument("--renders-dir", type=Path, default=None, help="可选：6 视角 Blender 渲染图目录")
    parser.add_argument("--sample-return", type=Path, default=None, help="可选（2A）：04 V2 样品回版实测 JSON 路径（默认自动探测 04-3d-cad/<sku>/sample-return.json 或读起版单 sampleReturn）")
    parser.add_argument("--approval-record", type=Path, default=None, help="可选（1A）：FINAL_APPROVED 真实终签审批回执 JSON 路径（默认自动探测 07-deck/final-approval.json）")
    parser.add_argument("--as-of-date", default=None, help="可选：离线核验基准日 YYYY-MM-DD（默认今日，防未来签署日期）")
    parser.add_argument("--style-override", default=None, help="可选：人工覆盖一级风格预设 ID")
    parser.add_argument("--hero-review", type=Path, help="单图人工审阅 JSON，需包含 slideNo、role、sha256、background、reviewer、textSafe")
    parser.add_argument("--edition", choices=("short","full"), help="06 精简或完整版，分别出计划和锁")
    parser.add_argument("--out-dir", type=Path, default=None, help="输出目录（写入 deck-plan.json、deck-outline.md 与 style-preview.html）")
    parser.add_argument("--json", action="store_true", help="将结构化规划结果输出至 stdout")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.v3_proposal is not None:
        spec_path = args.v3_proposal.expanduser().resolve()
        if not spec_path.is_file():
            print(f"[ERROR] 未找到 3.0 提案输入文件：{spec_path}", file=sys.stderr)
            return 2
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            eff_scope = args.scope or str(spec.get("scope") or "full")
            eff_stages = (
                [s.strip() for s in args.stages.split(",") if s.strip()]
                if args.stages
                else spec.get("stages")
            )
            eff_audience = args.audience or spec.get("audience") or "internal"
            eff_sep = bool(args.separate_stage_decks or spec.get("separateStageDecks"))
            eff_dividers = bool(args.include_section_dividers or spec.get("includeSectionDividers"))
            eff_proj = args.project_root.expanduser().resolve() if args.project_root else (
                Path(spec["projectRoot"]).expanduser().resolve() if spec.get("projectRoot") else None
            )
            v3_plan = build_v3_proposal_plan(
                spec["seriesName"],
                spec.get("skus", []),
                channel_plan=spec.get("channelPlan"),
                representative_skus=spec.get("representativeSkus"),
                scope=eff_scope,
                stages=eff_stages,
                audience=eff_audience,
                cooperation=spec.get("cooperation"),
                separate_stage_decks=eff_sep,
                slides_override=spec.get("slides"),
                bilateral_disclosure=spec.get("bilateralDisclosure"),
                include_section_dividers=eff_dividers,
                project_root=eff_proj,
                kpis=spec.get("kpis"),
                marketing_timeline=spec.get("marketingTimeline"),
            )
        except (OSError, ValueError, KeyError) as exc:
            print(f"[BLOCKED] 3.0 提案规划失败：{exc}", file=sys.stderr)
            return 1
        if args.out_dir:
            out_dir = args.out_dir.expanduser().resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            plan_file = out_dir / "v3-proposal-plan.json"
            plan_file.write_text(json.dumps(v3_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            v3_plan["planFile"] = str(plan_file)
        if args.json:
            print(json.dumps(v3_plan, ensure_ascii=False, indent=2))
        else:
            print(
                f"[OK] 3.0 提案规划完成：series={v3_plan['seriesName']} | scope={v3_plan['scope']} | "
                f"audience={v3_plan.get('audience', 'internal')} | chapters={len(v3_plan.get('chapters') or [])} | "
                f"slides={v3_plan.get('slideCount', len(v3_plan.get('decks') or []))}"
            )
        return 0

    if not args.brief or not args.deck_type:
        parser.error("旧 2.x 蓝图模式需要 --brief 与 --deck-type（新 3.0 提案请传 --v3-proposal）")
    brief_path = args.brief.expanduser().resolve()
    if not brief_path.is_file():
        print(f"[ERROR] 未找到 COLLECTION_BRIEF.md：{brief_path}", file=sys.stderr)
        return 2

    if args.as_of_date:
        try:
            as_of_date = date.fromisoformat(args.as_of_date)
        except ValueError:
            print(f"[ERROR] 非法 --as-of-date 格式：{args.as_of_date}（须 YYYY-MM-DD）", file=sys.stderr)
            return 2
    else:
        as_of_date = date.today()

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

    def _load_optional_json_multi(explicit: Path | None, auto_cands: list[Path | None]) -> tuple[dict | None, Path | None]:
        if explicit is not None:
            p = explicit.expanduser().resolve()
            if not p.is_file():
                raise FileNotFoundError(f"未找到指定 JSON 文件：{p}")
            return json.loads(p.read_text(encoding="utf-8")), p
        for cand in auto_cands:
            if cand is not None and cand.is_file():
                return json.loads(cand.read_text(encoding="utf-8")), cand.resolve()
        return None, None

    sections = split_brief_sections(brief_text)
    raw_meta = extract_collection_meta(brief_text)
    meta, meta_unlocks = isolate_meta_need_unlock(raw_meta)
    brief_skus = parse_brief_sku_table(sections.get("4", ""))
    brief_sku_hint = brief_skus[0]["skuCode"] if brief_skus else ""

    try:
        tech_pack, tp_path = _load_optional_json(args.tech_pack, None)
        bom_budget, bom_path = _load_optional_json(args.bom_budget, "02-product-planning/bom-budget.json")
        bom_report, bom_report_path = _load_optional_json_multi(
            args.bom_report,
            [
                (bom_path.parent / "bom-report.json") if bom_path is not None else None,
                project_root / "02-product-planning/bom-report.json",
            ],
        )
        tp_sku_hint = str((tech_pack or {}).get("skuCode") or "").strip()
        audit_sku_hint = tp_sku_hint or brief_sku_hint
        audit_report, audit_path = _load_optional_json_multi(
            args.audit_report,
            [
                (tp_path.parent / "audit.json") if tp_path is not None else None,
                (project_root / f"04-3d-cad/{audit_sku_hint}/audit.json") if audit_sku_hint else None,
            ],
        )
        audit_verify_report, audit_verify_path = _load_optional_json_multi(
            args.audit_verify_report,
            [
                (audit_path.parent / "audit-verify.json") if audit_path is not None else None,
                (project_root / f"04-3d-cad/{audit_sku_hint}/audit-verify.json") if audit_sku_hint else None,
            ],
        )
        gate_report, gate_report_path = _load_optional_json_multi(
            args.gate_report,
            [
                (tp_path.parent / "gate-report.json") if tp_path is not None else None,
                (project_root / f"04-3d-cad/{tp_sku_hint}/gate-report.json") if tp_sku_hint else None,
            ],
        )
        packaging_spec, pkg_path = _load_optional_json(args.packaging_spec, "05-vi-packaging/packaging/packaging-spec.json")
        pkg_gate_report, pkg_gate_report_path = _load_optional_json_multi(
            args.packaging_gate_report,
            [
                (pkg_path.parent / "gate-report.json") if pkg_path is not None else None,
                project_root / "05-vi-packaging/packaging/gate-report.json",
            ],
        )
        approval_record, approval_path = _load_optional_json(args.approval_record, (f"07-deck/{args.edition}/final-approval.json" if args.edition else "07-deck/final-approval.json"))
        sample_auto_rel = f"04-3d-cad/{tp_sku_hint}/sample-return.json" if tp_sku_hint else None
        sample_return, sample_return_path = _load_optional_json(args.sample_return, sample_auto_rel)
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

    scope_path = project_root / "_archive_and_scripts/control/project-scope.json"
    handoff_path = project_root / "HANDOFF.md"
    markers = brief_text + (handoff_path.read_text(encoding="utf-8") if handoff_path.is_file() else "")
    if scope_path.exists() or scope_path.is_symlink() or re.search(r"scopeHash=[a-fA-F0-9]{64}", markers) or scope_path.parent.exists():
        rc, checked, reason = _run_sibling_json(GATE_SCRIPT,["--scope-root",str(project_root)])
        if rc or not checked or not checked.get("passed"):
            parser.error(str((checked or {}).get("errors") or reason))
        scope = checked["scope"]
        if not any(item.get("deck") == f"{deck_bp['order']:02d}" for item in scope["deliverables"]):
            parser.error("DECK_OUT_OF_SCOPE")
        deck_bp = dict(deck_bp,scope=scope)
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

    bom_chain = _verify_bom_report_chain(
        bom_path=bom_path,
        bom_report=bom_report,
        bom_report_path=bom_report_path,
        canonical_deck=canonical_deck,
        mode=args.mode,
        target_sku=tp_sku_hint or None,
        tp_path=tp_path,
    )
    reconciliation = reconcile_financials(
        sections,
        brief_skus,
        bom_budget,
        tech_pack,
        canonical_deck=canonical_deck,
        mode=args.mode,
        bom_eval_by_sku=bom_chain["evalBySku"],
        bom_chain_passed=bom_chain["passed"],
        tp_bom_eval_by_sku=bom_chain["tpEvalBySku"],
    )
    built = build_slides_for_deck(
        canonical_deck=canonical_deck,
        deck_bp=deck_bp,
        meta=meta,
        sections=sections,
        brief_path=brief_path,
        stage_summaries=stage_summaries,
        brief_skus=brief_skus,
        bom_budget=bom_budget,
        bom_chain=bom_chain,
        tech_pack=tech_pack,
        tp_path=tp_path,
        audit_report=audit_report,
        audit_path=audit_path,
        audit_verify_report=audit_verify_report,
        audit_verify_path=audit_verify_path,
        packaging_spec=packaging_spec,
        pkg_path=pkg_path,
        gate_report=gate_report,
        gate_report_path=gate_report_path,
        pkg_gate_report=pkg_gate_report,
        pkg_gate_report_path=pkg_gate_report_path,
        bom_report_path=bom_report_path,
        renders_dir=renders_dir,
        project_root=project_root,
        presets_cfg=presets_cfg,
        as_of_date=as_of_date,
        prototype_variant=args.prototype_variant,
        mode=args.mode,
        reconciliation=reconciliation,
        sample_return=sample_return,
        sample_return_path=sample_return_path,
        meta_unlocks=meta_unlocks,
    )
    slides = built["slides"]
    style_info["layoutStyle"]["viFonts"] = [style_info["typography"][key][0] for key in ("zhTitle","enTitle")]
    all_unlocks = built["allUnlocks"]
    audit_eval = built["auditEval"]
    v2_eval = built["v2Eval"]
    domain_gates = built["domainGates"]
    bom_disp = built["bomDisp"]
    angles = built["angles"]
    source_sku_order = built["sourceSkuOrder"]

    # Per-deck & per-category requiredCoreFields (replaces global unconditional ring-field checks)
    core_missing = _validate_required_core_fields(
        canonical_deck=canonical_deck,
        deck_bp=deck_bp,
        meta=meta,
        sections=sections,
        stage_summaries=stage_summaries,
        bom_budget=bom_budget,
        bom_disp=bom_disp,
        tech_pack=tech_pack,
        audit_eval=audit_eval,
        angles=angles,
        style_info=style_info,
        packaging_spec=packaging_spec,
    )
    missing_facts = list(dict.fromkeys(built["missingFacts"] + core_missing))
    if v2_eval is not None and not v2_eval["passed"] and "v2SampleReturn" not in missing_facts:
        missing_facts.append("v2SampleReturn")

    errors: list[str] = []
    warnings: list[str] = list(style_info.get("warnings") or [])
    if args.mode == "final":
        errors.extend("[FINAL_SLOT] "+x for x in missing_facts if x.startswith(("SLOT_","COMPETITOR_","FAMILY_MAPPING")))
    visual=None
    visual_files=[]
    try:
        visual,visual_files=backfill.contract(project_root,f"{deck_bp['order']:02d}",source_sku_order,draft=args.mode!="final")
        for page in backfill.pages(project_root,visual):
            if canonical_deck=="master-proposal":
                pos=max(i for i,r in enumerate(slides) if r.get("chapterCode")=="08")+1
            else:
                pos=len(slides)-1
            slides.insert(pos,page)
        for n,slide in enumerate(slides,1):
            slide["slideNo"]=n
    except (KeyError,ValueError,IndexError,TypeError,OSError,AttributeError,ArithmeticError) as exc:
        (errors if args.mode=="final" else warnings).append("[XDECK-01] "+str(exc))
    cap = deck_bp["suggestedSlideRange"][1]
    if len(slides) > cap:
        delta = "、".join(f"{row['slideNo']} {row['title']}" for row in slides[cap:])
        warnings.append(f"[PAGE_REVIEW_REQUIRED] 超出建议上限 {cap} 页，须单独核准：{delta}")
    verified_checks = ["style_routing", "blueprint_schema", "need_unlock_isolation", "anti_consecutive_layout", "sku_continuation_preservation"]
    skipped_checks: list[str] = []

    warnings.extend(bom_chain.get("warnings") or [])
    if args.mode == "final" and canonical_deck in FINANCIAL_RECON_REQUIRED_DECKS:
        errors.extend(bom_chain.get("errors") or [])

    if not reconciliation["passed"]:
        if args.mode == "final":
            errors.extend(reconciliation["mismatches"])
        else:
            warnings.extend(reconciliation["mismatches"])
    elif reconciliation.get("reconciliationStatus") == "VERIFIED":
        verified_checks.append("financial_reconciliation")

    # Stage doc & asset tier validation
    doc_tier_errs, doc_tier_warns = _validate_stage_docs_and_tiers(
        canonical_deck=canonical_deck,
        deck_bp=deck_bp,
        project_root=project_root,
        stage_summaries=stage_summaries,
        bom_budget=bom_budget,
        packaging_spec=packaging_spec,
        slides=slides,
        prototype_variant=args.prototype_variant,
        blueprints=blueprints,
        mode=args.mode,
    )
    warnings.extend(doc_tier_warns)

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
        errors.extend(doc_tier_errs)
        if missing_facts:
            errors.append(f"[FINAL_CORE_DATA_MISSING] final 模式禁止核心数据缺失（[UNKNOWN]）：{', '.join(missing_facts)}")
        # Real audit gate for 04 / 06 + cross-stage failure veto for 04 / 05 / 06 (P0-N04)
        has_audit_evidence = (audit_path is not None or audit_report is not None)
        has_pkg_evidence = (pkg_path is not None or packaging_spec is not None)
        if canonical_deck in ("3d-prototyping", "master-proposal"):
            if audit_eval["status"] in ("INCOMPLETE", "MISSING", "DRAFT_SELF_REPORTED"):
                errors.append(
                    f"[FINAL_AUDIT_EVIDENCE_INVALID] {canonical_deck} 缺少完整实测 audit.json 或 blender_jewelry_audit.py 核验报告：{'; '.join(audit_eval['issues'])}"
                )
            elif audit_eval["status"] == "VERIFIED_FAIL":
                errors.append(
                    f"[FINAL_AUDIT_FAILED] {canonical_deck} 几何审计实测未通过：{'; '.join(audit_eval['issues'])}"
                )
        elif canonical_deck == "vi-packaging-marketing":
            if has_audit_evidence and audit_eval["status"] != "VERIFIED_PASS":
                errors.append(
                    f"[FINAL_CROSS_STAGE_AUDIT_FAILED] [FINAL_AUDIT_FAILED] {canonical_deck} 检测到已提供几何审计证据实测未通过，执行跨阶段一票否决：{'; '.join(audit_eval['issues'])}"
                )
            if tp_path is not None and not domain_gates["factory_boundary"]["passed"]:
                fb_issues = domain_gates["factory_boundary"].get("issues") or []
                errors.append(
                    f"[FINAL_CROSS_STAGE_GATE_FAILED] {canonical_deck} 检测到起版/几何门禁未通过，禁止单项通过掩盖跨阶段失败：{'; '.join(str(x) for x in fb_issues[:3])}"
                )

        if canonical_deck == "3d-prototyping" and has_pkg_evidence and not domain_gates["gb_packaging"]["passed"]:
            pkg_issues = domain_gates["gb_packaging"].get("issues") or []
            errors.append(
                f"[FINAL_CROSS_STAGE_PACKAGING_FAILED] [FINAL_PACKAGING_GATE_FAILED] {canonical_deck} 检测到已提供包装规范证据核验未通过，执行跨阶段一票否决：{'; '.join(str(x) for x in pkg_issues[:3])}"
            )
        # Decision 2A: PPT 04 V2 sample return hard gate
        if v2_eval is not None and not v2_eval["passed"]:
            errors.append(
                f"[FINAL_V2_SAMPLE_EVIDENCE_MISSING] 04 V2 样品回版评审缺少真实实测/SKU/修订号或 T08 实拍证据：{'; '.join(v2_eval['issues'])}"
            )
        # Domain real gate checks (no fake PASS from shallow existence)
        gate_key_by_deck = {
            "market-research": "ip_clearance",
            "product-planning": "planning_gate",
            "product-design": "design_gate",
            "3d-prototyping": "factory_boundary",
            "vi-packaging-marketing": "gb_packaging",
            "master-proposal": "master_closure",
        }
        if canonical_deck == "vi-packaging-marketing" and not domain_gates["marketing_gate"]["passed"]:
            errors.append("[MARKETING_REQUIRED] 缺推广凭证")
        gkey = gate_key_by_deck.get(canonical_deck)
        if gkey and not domain_gates[gkey]["passed"]:
            detail_issues = domain_gates[gkey].get("issues") or []
            if gkey == "master_closure":
                for sub_k in ("factory_boundary", "gb_packaging"):
                    detail_issues.extend(domain_gates.get(sub_k, {}).get("issues") or [])
            suffix_d = f"（{'; '.join(str(x) for x in detail_issues[:3])}）" if detail_issues else ""
            errors.append(
                f"[FINAL_GATE_UNVERIFIED] {canonical_deck} 对应真实审核门禁 ({gkey}) 未获专业门禁核验通过，禁止标 PASS 或正式出片{suffix_d}"
            )
        # Check required images for slides with visual slots
        missing_imgs = []
        for sl in slides:
            if sl["layoutType"] in ("six_angle_grid", "macro_gallery_pair", "gallery_pair_continued"):
                for ref in sl.get("imageRefs") or []:
                    if not ref.get("exists"):
                        missing_imgs.append(f"S{sl['slideNo']}:{ref.get('role', ref.get('path'))}")
        if missing_imgs:
            errors.append(f"[FINAL_REQUIRED_ASSET_MISSING] final 模式缺失必选渲染图：{', '.join(missing_imgs[:8])}")
        if canonical_deck == "vi-packaging-marketing" and style_info["routingLevel"] != "L2_VI_OVERRIDE":
            errors.append("[FINAL_VI_OVERRIDE_REQUIRED] 05 品牌体验与上市推广方案在 final 模式下须冻结 §7 VI 色板与双语字体")
        if built["needUnlockBlockedSlots"]:
            errors.append(
                f"[FINAL_UNRESOLVED_CLAIM_BLOCKED] final 模式可见字段命中未解锁声明：{', '.join(built['needUnlockBlockedSlots'][:8])}"
            )
        visible_hits = _scan_final_visible_fields(slides, meta)
        if visible_hits:
            errors.append(
                f"[FINAL_VISIBLE_UNKNOWN_BLOCKED] final 模式全量可见字段扫描检出 [UNKNOWN]/占位或空值：{', '.join(visible_hits[:10])}"
            )
        if not errors:
            verified_checks.extend(["final_strict_completeness_gate", "final_visible_zero_unknown", "stage_doc_and_asset_tiers"])
    else:
        skipped_checks.append("final_strict_completeness_gate")
        if audit_eval["status"] in ("INCOMPLETE", "VERIFIED_FAIL") and audit_report is not None:
            warnings.append(f"[AUDIT_EVIDENCE_INCOMPLETE_WARN] {'; '.join(audit_eval['issues'])}")

    # Compute deterministic upstream evidence & media asset digests BEFORE approval validation (P0-N03 zero circular dependency)
    upstream_files: list[Path] = [brief_path, PRESETS_PATH, BLUEPRINTS_PATH, *stage_doc_paths]
    for opt_p in (
        tp_path, bom_path, bom_report_path, audit_path, audit_verify_path,
        gate_report_path, pkg_path, pkg_gate_report_path, sample_return_path,
    ):
        if opt_p is not None and opt_p.is_file():
            upstream_files.append(opt_p)

    upstream_files.extend(visual_files)
    edition_info={}
    if args.edition:
        from v2.editorial import BRIEF,TRUTH,TOKENS,compile_pair,chart_map,palette,editorial_version
        if canonical_deck!="master-proposal" or args.mode!="final":
            parser.error("双版只用于 06 终稿")
        try:
            version=compile_pair(project_root,visual,source_sku_order,chart_map(project_root))[args.edition]
            upstream_files.extend([project_root/BRIEF,project_root/TRUTH,TOKENS])
            slides=version["slides"]
            style_info["pptSkin"]=slides[0]["editorial"]["skin"]
            style_info["palette"]=palette(slides[0]["editorial"]["skin"])
            style_info["layoutStyle"]=dict(presentation="swiss",editorial=editorial_version(),imageBorderOnLight=False)
            edition_info=dict(edition=version["binding"],editionReview=version["summary"],
                              filename="06-"+args.edition+".pptx")
            errors.extend(_scan_final_visible_fields(slides,meta))
        except (OSError,ValueError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
            errors.append("[LAY-07] "+str(exc))
    elif canonical_deck=="master-proposal" and args.mode=="final" and (project_root/"control/truth.json").exists():
        errors.append("[06] 两版分别调 --edition short 与 --edition full")
    asset_hashes: dict[str, str] = {}
    for sl in slides:
        for ref in sl.get("imageRefs") or []:
            if isinstance(ref, dict) and ref.get("exists") and ref.get("path"):
                ap = Path(str(ref["path"]))
                if ap.is_file():
                    ap_str = str(ap)
                    asset_hashes[ap_str] = sha256_file(ap)
                    upstream_files.append(ap)

    if scope_path.is_file():
        approved = {str(project_root / x["path"]) for x in scope["inputs"] if x.get("decks") and f"{deck_bp['order']:02d}" in x["decks"]}
        if set(asset_hashes) - approved:
            errors.append("[UNAPPROVED_MEDIA] 不在本册授权清单")
        upstream_files.extend([scope_path,handoff_path])
        upstream_files.extend(project_root/x["path"] for x in scope["inputs"]
                              if any(sl.get("chartSpec",{}).get("source")==x["id"] for sl in slides))
    if args.hero_review:
        try:
            review = json.loads(args.hero_review.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            parser.error(f"单图审阅文件不可读：{exc}")
        heroes = [p for p in slides if p["layoutType"] == "hero_image"]
        if len(heroes) != 1 or not isinstance(review, dict):
            parser.error("本册没有可审阅的唯一主图或回执格式错误")
        page = heroes[0]
        ref = page["imageRefs"][0]
        digest = asset_hashes.get(ref["path"])
        if (not digest or review.get("sha256") != digest or review.get("role") != ref["role"]
                or review.get("slideNo") != page["slideNo"]):
            parser.error("单图审阅与页号、角色或文件摘要不符")
        upstream_files.append(args.hero_review.resolve())
        if (review.get("background") in ("transparent-png", "native-dark")
                and review.get("textSafe") is True and isinstance(review.get("reviewer"), str) and review["reviewer"].strip()):
            if review["background"] == "transparent-png" and not Path(ref["path"]).read_bytes().startswith(b"\x89PNG"):
                parser.error("透明图必须为 PNG")
            page["layoutType"] = "full_bleed_hero"
            style_info["layoutStyle"]["heroReview"] = review
    upstream_hashes: dict[str, str] = {}
    for fp in sorted(set(upstream_files), key=lambda x: str(x)):
        upstream_hashes[str(fp)] = sha256_file(fp)
    upstream_evidence_sha = sha256_bytes(json.dumps(upstream_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8"))

    pre_plan_stub = {
        **edition_info,
        "backfill": visual,
        "deckType": canonical_deck,
        "mode": args.mode,
        "prototypeVariant": args.prototype_variant if canonical_deck == "3d-prototyping" else None,
        "sourceSkuOrder": source_sku_order,
        "collectionMeta": meta,
        "style": style_info,
        "slides": slides,
    }
    pre_approval_content_sha = compute_pre_approval_content_sha256(pre_plan_stub, asset_hashes)

    # Decision 1A + P0-N03: Resolve buildState with mandatory scope + content/evidence digest binding
    build_state, approval_errs, approval_meta = _validate_final_approval(
        approval_record=approval_record,
        approval_path=approval_path,
        requested_build_state=args.build_state,
        mode=args.mode,
        canonical_deck=canonical_deck,
        meta=meta,
        tech_pack=tech_pack,
        stage_summaries=stage_summaries,
        as_of_date=as_of_date,
        pre_approval_content_sha=pre_approval_content_sha,
        upstream_evidence_sha=upstream_evidence_sha,
        blueprints=blueprints,
    )
    errors.extend(approval_errs)
    if approval_meta.get("verified"):
        verified_checks.append("final_approval_receipt")
    state_labels = {s["code"]: s["label"] for s in (blueprints.get("deckBuildStates") or [])}
    build_state_label = state_labels.get(build_state, "内部评审版")

    # Full inputHashes (includes approval_path if present) for previewLockGate drift checks
    input_hashes = dict(upstream_hashes)
    if approval_path is not None and approval_path.is_file():
        input_hashes[str(approval_path)] = sha256_file(approval_path)
    plan_inputs_sha = sha256_bytes(json.dumps(input_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8"))

    passed = len(errors) == 0
    degraded = args.mode == "draft"
    delivery_ready = bool(build_state == "FINAL_APPROVED" and passed and (args.mode == "final") and not missing_facts
                          and reconciliation["passed"] and prereq_ok and not (visual or {}).get("slots"))

    plan = {
        **edition_info,
        "backfill": visual,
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
        "finalApproval": approval_meta,
        "preApprovalContentSha256": pre_approval_content_sha,
        "upstreamEvidenceSha256": upstream_evidence_sha,
        "evidenceChain": {
            "bomReportPath": bom_chain.get("reportPath"),
            "bomSourceSha256": bom_chain.get("sourceSha256"),
            "auditVerifyReportPath": str(audit_verify_path) if audit_verify_path else None,
            "gateReportPath": str(gate_report_path) if gate_report_path else None,
            "packagingGateReportPath": str(pkg_gate_report_path) if pkg_gate_report_path else None,
        },
        "prototypeVariant": args.prototype_variant if canonical_deck == "3d-prototyping" else None,
        "v2SampleReturn": v2_eval,
        "deckType": canonical_deck,
        "requestedDeckType": args.deck_type,
        "reportTitle": deck_bp["zhTitle"],
        "milestoneTrigger": deck_bp["milestoneTrigger"],
        "milestoneTargetFile": edition_info.get("filename", deck_bp["filename"]),
        "extractionPolicy": {
            "maxActionTitleCjk": MAX_ACTION_TITLE_CJK,
            "maxBulletCjk": MAX_BULLET_CJK,
            "maxBulletsPerSlide": int((presets_cfg.get("densityLimits") or {}).get("maxBulletsPerSlide", 4)),
            "noProcessLogsOnSlide": True,
            "noNeedUnlockStripOnSlide": True,
        },
        "sourceBrief": str(brief_path),
        "inputHashes": input_hashes,
        "assetHashes": asset_hashes,
        "planInputsSha256": plan_inputs_sha,
        "sourceSkuOrder": source_sku_order,
        "collectionMeta": meta,
        "financialReconciliation": reconciliation,
        "auditEvidenceStatus": audit_eval["status"],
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

    plan_content_sha = compute_plan_content_sha256(plan, asset_hashes)
    plan["planContentSha256"] = plan_content_sha

    preview_html = render_style_preview_html(plan)
    preview_sha = sha256_bytes(preview_html.encode("utf-8"))
    plan["previewLockGate"] = {
        "required": True,
        "lockFileName": "style-preview.lock.json",
        "previewHtmlSha256": preview_sha,
        "planInputsSha256": plan_inputs_sha,
        "planContentSha256": plan_content_sha,
        "assetCount": len(asset_hashes),
        "instruction": "须审核 deck-outline.md 与 1 页 style-preview.html 并签署 style-preview.lock.json（含 previewHtmlSha256、planInputsSha256 与 planContentSha256）后再调用 jewelry_pptx_build.py 合成 .pptx",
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
