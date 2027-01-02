#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic metal weight, loss & BOM margin checker.
Pure Python 3 standard library; zero external dependencies.
Supports:
  1. Pure weight estimation (`--alloy` + `--volume-mm3` [+ `--target-weight-g`]).
  2. Strict financial BOM evaluation (`--input <json>`, single SKU or batch `skus[]`),
     supporting both `pricingMode="fixed_price"` and `pricingMode="gold_by_gram"`.
  3. Bidirectional `--delta-check` with unrounded float threshold comparisons, SKU consistency,
     frozen budget cap protection, and BOM-gated `--ack-weight-reduction`.
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
MATERIALS_PATH = PACK_DIR / "references/jewelry-materials.json"
GATES_PATH = PACK_DIR / "references/engineering-gates.json"

FIXED_PRICE_REQUIRED_KEYS = (
    "metalPricePerG",
    "gemTotalCost",
    "craftCost",
    "settingCost",
    "platingCost",
    "certCost",
    "packagingCost",
    "retailPrice",
)
GOLD_BY_GRAM_COST_KEYS = (
    "gemTotalCost",
    "craftCost",
    "settingCost",
    "platingCost",
    "certCost",
    "packagingCost",
)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_finite_float(
    value: object,
    field_name: str,
    violations: list[str],
    *,
    allow_negative: bool = False,
) -> float | None:
    """Parse a numeric field, recording structured non-finite/negative violations instead of silently coercing."""
    if isinstance(value, bool) or value is None:
        violations.append(f"[BOM_NON_FINITE_VALUE] 字段 {field_name} 非合法数值：{value!r}")
        return None
    try:
        fval = float(value)
    except (TypeError, ValueError):
        violations.append(f"[BOM_NON_FINITE_VALUE] 字段 {field_name} 无法解析为有限浮点数：{value!r}")
        return None
    if not math.isfinite(fval):
        violations.append(f"[BOM_NON_FINITE_VALUE] 字段 {field_name} 含非法非有限浮点（NaN/Inf）：{value!r}")
        return None
    if not allow_negative and fval < 0.0:
        violations.append(f"[BOM_NEGATIVE_VALUE] 字段 {field_name} 严禁为负数：{fval}")
        return None
    return fval


def _validate_cli_finite(value: float | None, flag: str, *, allow_zero: bool = False, allow_negative: bool = False) -> None:
    if value is None:
        return
    if not math.isfinite(value):
        raise ValueError(f"{flag} 含非法非有限浮点（NaN/Inf）：{value}")
    if not allow_negative and value < 0.0:
        raise ValueError(f"{flag} 不能为负数：{value}")
    if not allow_zero and not allow_negative and value == 0.0:
        raise ValueError(f"{flag} 必须大于 0：{value}")


def _eval_bom_fee_evidence(bom: dict, labor_eval: dict | None, violations: list[str]) -> dict:
    """规则 6：记录工费、模具费、渠道服务费、设计费及免收门槛的依据状态；缺依据显式标为 unknown（未知），严禁猜数伪装实盘。"""
    if bom.get("allowGuessedFees"):
        violations.append("[FEE_GUESSED_BLOCKED] 严禁靠猜填数伪装实盘，缺依据的关键费用与门槛必须显式标为「未知」(unknown)")
    raw_basis = bom.get("feeBasis") if isinstance(bom.get("feeBasis"), dict) else {}

    def _is_unk(v) -> bool:
        if v is None:
            return True
        return isinstance(v, str) and v.strip().lower() in ("", "unknown", "未知", "tbd", "n/a")

    def _resolve(key: str, default_val, default_basis: str | None = None, verified: bool = False) -> dict:
        item = raw_basis.get(key)
        if isinstance(item, dict):
            val = item.get("value", default_val)
            basis = str(item.get("basis") or item.get("source") or "").strip()
            st = str(item.get("status") or "").strip().lower()
            if _is_unk(val) or st in ("unknown", "未知") or (not basis and st not in ("verified", "confirmed")):
                return {"value": "unknown" if _is_unk(val) else val, "status": "unknown", "label": "未知", "basis": basis or "未知"}
            return {"value": val, "status": st or "verified", "label": "已核实" if st in ("", "verified", "confirmed") else "待核实", "basis": basis}
        if isinstance(item, str) and item.strip():
            if _is_unk(item):
                return {"value": "unknown" if _is_unk(default_val) else default_val, "status": "unknown", "label": "未知", "basis": "未知"}
            return {"value": default_val, "status": "verified", "label": "已核实", "basis": item.strip()}
        if verified and not _is_unk(default_val):
            return {"value": default_val, "status": "verified", "label": "已核实", "basis": default_basis or "已核实工厂报价"}
        if default_basis and not _is_unk(default_basis) and not _is_unk(default_val):
            return {"value": default_val, "status": "estimated_with_basis", "label": "待核实", "basis": default_basis}
        return {"value": "unknown" if _is_unk(default_val) else default_val, "status": "unknown", "label": "未知", "basis": "未知"}

    labor_val = labor_eval["bomCraftMid"] if labor_eval else bom.get("craftCost")
    labor_basis = (labor_eval.get("marketResearch") or {}).get("source") if labor_eval else bom.get("laborFeeBasis")
    labor_verified = bool(labor_eval and labor_eval.get("isFirmQuote"))
    items = {
        "laborFee": _resolve("laborFee", labor_val, labor_basis, labor_verified),
        "moldFee": _resolve("moldFee", bom.get("moldFee"), bom.get("moldFeeBasis"), bool(bom.get("moldFeeBasis"))),
        "channelServiceFee": _resolve("channelServiceFee", bom.get("channelServiceFee"), bom.get("channelServiceFeeBasis"), bool(bom.get("channelServiceFeeBasis"))),
        "designFee": _resolve("designFee", bom.get("designFee"), bom.get("designFeeBasis"), bool(bom.get("designFeeBasis"))),
        "freeThreshold": _resolve("freeThreshold", bom.get("freeThreshold"), bom.get("freeThresholdBasis"), bool(bom.get("freeThresholdBasis"))),
    }
    unknown_fields = [k for k, v in items.items() if v["status"] == "unknown"]
    return {
        "items": items,
        "unknownFields": unknown_fields,
        "hasUnknownFees": len(unknown_fields) > 0,
        "unknownLabel": "未知",
    }


def _eval_bom_labor_spec(labor_spec: dict, net_weight_g: float, violations: list[str]) -> dict | None:
    """复用 v2.cooperation.evaluate_labor_structure 解析三层工费（生产成本/出厂工费/零售工费）与按克/按件/特艺附加费。"""
    if not isinstance(labor_spec, dict):
        violations.append("[LABOR_SPEC_INVALID] bomEconomics.laborSpec 必须为对象")
        return None
    scripts_dir = str(PACK_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from decimal import Decimal
    from v2.cooperation import evaluate_labor_structure
    try:
        res = evaluate_labor_structure(labor_spec, Decimal(str(round(net_weight_g, 6))))
    except Exception as exc:
        violations.append(f"[LABOR_TIER_MIX_BLOCKED] {exc}")
        return None
    basis_key = str(labor_spec.get("bomLaborTier") or "exFactoryLabor")
    if basis_key not in ("productionCost", "exFactoryLabor"):
        violations.append("[LABOR_TIER_MIX_BLOCKED] BOM 成本仅允许采用 productionCost 或 exFactoryLabor，严禁混入 retailLabor")
        return None
    tier = res["tiers"][basis_key]
    return {
        "bomLaborTier": basis_key,
        "quoteStatus": res["quoteStatus"],
        "pendingVerification": res["pendingVerification"],
        "verificationLabel": res["verificationLabel"],
        "isFirmQuote": res["isFirmQuote"],
        "marketResearch": res["marketResearch"],
        "bomCraftLow": float(tier["total"]["low"]),
        "bomCraftMid": float(tier["total"]["mid"]),
        "bomCraftHigh": float(tier["total"]["high"]),
        "tiers": {
            k: {
                "totalLow": float(v["total"]["low"]),
                "totalMid": float(v["total"]["mid"]),
                "totalHigh": float(v["total"]["high"]),
            }
            for k, v in res["tiers"].items()
        },
        "factoryProcessingMarginMid": float(res["factoryProcessingMarginMid"]),
        "channelLaborMarkupMid": float(res["channelLaborMarkupMid"]),
    }


def evaluate_weight_and_bom(
    alloy: str,
    volume_mm3: float | None = None,
    estimated_net_weight_g: float | None = None,
    target_weight_max_g: float | None = None,
    polish_loss: float | None = None,
    cast_loss: float | None = None,
    bom: dict | None = None,
    materials_db: dict | None = None,
    gates_db: dict | None = None,
    strict_financial: bool = False,
) -> dict:
    materials = materials_db or load_json(MATERIALS_PATH)
    gates = gates_db or load_json(GATES_PATH)
    metals = materials.get("metals", {})
    if alloy not in metals:
        raise ValueError(f"未知贵金属成色代号：{alloy}（支持：{', '.join(sorted(metals))}）")

    m = metals[alloy]
    density = float(m["densityGPerCm3"])
    violations: list[str] = []

    raw_polish = m["polishLossDefault"] if polish_loss is None else polish_loss
    raw_cast = m["castLossDefault"] if cast_loss is None else cast_loss
    s_polish = _parse_finite_float(raw_polish, "polishLossRatio", violations)
    l_cast = _parse_finite_float(raw_cast, "castLossRatio", violations)
    if s_polish is None:
        s_polish = float(m["polishLossDefault"])
    if l_cast is None:
        l_cast = float(m["castLossDefault"])
    if not (0.0 <= s_polish < 0.5) or not (0.0 <= l_cast < 0.5):
        raise ValueError("抛光损耗与铸造损耗系数须在 [0.0, 0.5) 区间内")

    vol_cm3 = 0.0
    raw_cast_weight_g = 0.0
    net_weight_g = 0.0
    cast_input_weight_g = 0.0
    weight_valid = False

    if volume_mm3 is not None:
        v_mm3 = _parse_finite_float(volume_mm3, "blenderNetVolumeMm3", violations)
        if v_mm3 is not None:
            if v_mm3 <= 0.0:
                violations.append(f"[BOM_NEGATIVE_VALUE] 净体积 blenderNetVolumeMm3 必须大于 0：{v_mm3}")
            else:
                vol_cm3 = v_mm3 / 1000.0
                raw_cast_weight_g = vol_cm3 * density
                net_weight_g = raw_cast_weight_g * (1.0 - s_polish)
                cast_input_weight_g = raw_cast_weight_g * (1.0 + l_cast)
                weight_valid = True
    elif estimated_net_weight_g is not None:
        w_est = _parse_finite_float(estimated_net_weight_g, "estimatedNetWeightG", violations)
        if w_est is not None:
            if w_est <= 0.0:
                violations.append(f"[BOM_NEGATIVE_VALUE] 预估净重 estimatedNetWeightG 必须大于 0：{w_est}")
            else:
                net_weight_g = w_est
                raw_cast_weight_g = net_weight_g / max(1e-6, 1.0 - s_polish)
                vol_cm3 = raw_cast_weight_g / density
                cast_input_weight_g = raw_cast_weight_g * (1.0 + l_cast)
                weight_valid = True
    else:
        raise ValueError("必须提供大于 0 的 volume_mm3 或 estimated_net_weight_g")

    target_max_f: float | None = None
    if target_weight_max_g is None:
        if strict_financial:
            violations.append("[WEIGHT_BUDGET_MISSING] 正式财务核算模式缺少必填克重上限 targetWeightBudgetMaxG")
    else:
        parsed_cap = _parse_finite_float(target_weight_max_g, "targetWeightBudgetMaxG", violations)
        if parsed_cap is not None:
            if parsed_cap == 0.0:
                violations.append("[WEIGHT_BUDGET_MISSING] 克重上限 targetWeightBudgetMaxG 必须大于 0")
            else:
                target_max_f = parsed_cap
                if weight_valid and net_weight_g > target_max_f:
                    over_g = round(net_weight_g - target_max_f, 3)
                    violations.append(
                        f"[WEIGHT_BUDGET_EXCEEDED] 预估成品净重 {net_weight_g:.2f}g 超过预算上限 "
                        f"{target_max_f:.2f}g（超重 +{over_g:.3f}g，须掏底减重或调整结构）"
                    )

    bom_summary = None
    raw_metrics: dict[str, float | str | bool | None] = {
        "rawNetWeightG": net_weight_g,
        "rawCastInputWeightG": cast_input_weight_g,
        "pricingMode": None,
        "rawGrossMargin": None,
        "rawMinGrossMargin": None,
        "rawPackagingCostRatio": None,
        "rawMaxPackagingCostRatio": None,
        "rawUnitNetProfit": None,
        "rawMinNetProfit": None,
        "marginBreached": False,
        "netProfitBreached": False,
        "pkgExceeded": False,
    }

    if bom is None:
        if strict_financial:
            violations.append("[BOM_REQUIRED_FIELD_MISSING] 正式财务核算模式缺少必填 bomEconomics 成本与定价对象")
    elif not isinstance(bom, dict) or len(bom) == 0:
        violations.append("[BOM_REQUIRED_FIELD_MISSING] bomEconomics 必须为非空 JSON 对象")
    else:
        raw_mode = bom.get("pricingMode")
        pricing_mode = "fixed_price" if (raw_mode is None or str(raw_mode).strip() == "") else str(raw_mode).strip()
        raw_metrics["pricingMode"] = pricing_mode

        default_max_pkg = float(gates.get("packagingGates", {}).get("maxPackagingCostRatio", 0.06))
        if "maxPackagingCostRatio" in bom and bom.get("maxPackagingCostRatio") is not None:
            max_pkg_ratio = _parse_finite_float(bom.get("maxPackagingCostRatio"), "bomEconomics.maxPackagingCostRatio", violations)
            if max_pkg_ratio is None:
                max_pkg_ratio = default_max_pkg
            elif max_pkg_ratio >= 1.0:
                violations.append(f"[BOM_NON_FINITE_VALUE] maxPackagingCostRatio 须小于 1.0：{max_pkg_ratio}")
        else:
            max_pkg_ratio = default_max_pkg
        raw_metrics["rawMaxPackagingCostRatio"] = max_pkg_ratio

        if pricing_mode not in ("fixed_price", "gold_by_gram"):
            violations.append(
                f"[BOM_PRICING_MODE_INVALID] 不支持的 pricingMode：{pricing_mode}（仅支持 fixed_price | gold_by_gram）"
            )
        elif pricing_mode == "fixed_price":
            labor_eval = (
                _eval_bom_labor_spec(bom["laborSpec"], net_weight_g, violations)
                if (weight_valid and "laborSpec" in bom and bom.get("laborSpec") is not None)
                else None
            )
            missing_keys = [
                k for k in FIXED_PRICE_REQUIRED_KEYS
                if (k not in bom or bom.get(k) is None) and not (k == "craftCost" and labor_eval is not None)
            ]
            if missing_keys:
                violations.append(
                    f"[BOM_REQUIRED_FIELD_MISSING] fixed_price 模式缺少必填财务字段：{', '.join(missing_keys)}"
                    "（禁止静默按 0 成本虚算 100% 毛利；素金/无电镀请显式填 0）"
                )
            parsed: dict[str, float] = {}
            for k in FIXED_PRICE_REQUIRED_KEYS:
                if k == "craftCost" and (k not in bom or bom.get(k) is None) and labor_eval is not None:
                    parsed[k] = labor_eval["bomCraftMid"]
                elif k in bom and bom.get(k) is not None:
                    v = _parse_finite_float(bom.get(k), f"bomEconomics.{k}", violations)
                    if v is not None:
                        parsed[k] = v

            default_min_margin = float(gates.get("bomMarginDefaults", {}).get("fineJewelryMinGrossMargin", 0.60))
            if "minGrossMargin" in bom and bom.get("minGrossMargin") is not None:
                min_margin = _parse_finite_float(bom.get("minGrossMargin"), "bomEconomics.minGrossMargin", violations)
                if min_margin is None:
                    min_margin = default_min_margin
                elif min_margin >= 1.0:
                    violations.append(f"[BOM_NON_FINITE_VALUE] minGrossMargin 须小于 1.0：{min_margin}")
            else:
                min_margin = default_min_margin
            raw_metrics["rawMinGrossMargin"] = min_margin

            if "metalPricePerG" in parsed and parsed["metalPricePerG"] == 0.0:
                violations.append("[BOM_METAL_PRICE_INVALID] 贵金属原料单价 metalPricePerG 必须大于 0（严禁 0 元金价造假毛利）")
            if "retailPrice" in parsed and parsed["retailPrice"] == 0.0:
                violations.append("[RETAIL_PRICE_INVALID] 目标零售价 retailPrice 必须大于 0")

            if len(parsed) == len(FIXED_PRICE_REQUIRED_KEYS) and weight_valid:
                metal_price = parsed["metalPricePerG"]
                metal_cost = cast_input_weight_g * metal_price
                gem_cost = parsed["gemTotalCost"]
                craft_cost = parsed["craftCost"]
                setting_cost = parsed["settingCost"]
                plating_cost = parsed["platingCost"]
                cert_cost = parsed["certCost"]
                pkg_cost = parsed["packagingCost"]
                retail_price = parsed["retailPrice"]
                bom_total = metal_cost + gem_cost + craft_cost + setting_cost + plating_cost + cert_cost + pkg_cost
                gross_margin = ((retail_price - bom_total) / retail_price) if retail_price > 0.0 else -1.0
                pkg_ratio = (pkg_cost / retail_price) if retail_price > 0.0 else 1.0
                markup_ratio = (retail_price / bom_total) if bom_total > 0.0 else 0.0

                raw_metrics["rawGrossMargin"] = gross_margin
                raw_metrics["rawPackagingCostRatio"] = pkg_ratio

                if retail_price <= 0.0:
                    raw_metrics["marginBreached"] = True
                elif gross_margin < min_margin:
                    raw_metrics["marginBreached"] = True
                    violations.append(
                        f"[GROSS_MARGIN_BLOCKED] 实测毛利率 {gross_margin * 100:.2f}% 低于红线 "
                        f"{min_margin * 100:.2f}%（BOM ¥{bom_total:.2f} / 零售 ¥{retail_price:.2f}）"
                    )
                if retail_price > 0.0 and pkg_ratio > max_pkg_ratio:
                    raw_metrics["pkgExceeded"] = True
                    violations.append(
                        f"[PACKAGING_RATIO_EXCEEDED] 包装成本占比 {pkg_ratio * 100:.2f}% 超过上限 "
                        f"{max_pkg_ratio * 100:.2f}%（包装 ¥{pkg_cost:.2f} / 零售 ¥{retail_price:.2f}）"
                    )

                bom_summary = {
                    "pricingMode": "fixed_price",
                    "metalCost": round(metal_cost, 2),
                    "nonMetalCost": round(bom_total - metal_cost, 2),
                    "bomTotal": round(bom_total, 2),
                    "retailPrice": round(retail_price, 2),
                    "grossMargin": round(gross_margin, 4),
                    "minGrossMargin": round(min_margin, 4),
                    "markupRatio": round(markup_ratio, 2),
                    "packagingCostRatio": round(pkg_ratio, 4),
                    "maxPackagingCostRatio": round(max_pkg_ratio, 4),
                    "feeEvidence": _eval_bom_fee_evidence(bom, labor_eval, violations),
                }
                if labor_eval is not None:
                    bom_low = bom_total - craft_cost + labor_eval["bomCraftLow"]
                    bom_high = bom_total - craft_cost + labor_eval["bomCraftHigh"]
                    bom_summary["laborBreakdown"] = labor_eval
                    bom_summary["quoteStatus"] = labor_eval["quoteStatus"]
                    bom_summary["verificationLabel"] = labor_eval["verificationLabel"]
                    bom_summary["bomTotalRange"] = {
                        "low": round(bom_low, 2),
                        "mid": round(bom_total, 2),
                        "high": round(bom_high, 2),
                    }
        else:
            # pricingMode == "gold_by_gram" (Decision 2A: explicit channelCommissionRate required; consume goldByGramMinNetProfit)
            labor_eval_gbg = (
                _eval_bom_labor_spec(bom["laborSpec"], net_weight_g, violations)
                if (weight_valid and "laborSpec" in bom and bom.get("laborSpec") is not None)
                else None
            )
            missing_gbg: list[str] = []
            has_settle = (
                ("settlementMetalPricePerG" in bom and bom.get("settlementMetalPricePerG") is not None)
                or ("metalPricePerG" in bom and bom.get("metalPricePerG") is not None)
            )
            if not has_settle:
                missing_gbg.append("settlementMetalPricePerG/metalPricePerG")
            if "retailGoldPricePerG" not in bom or bom.get("retailGoldPricePerG") is None:
                missing_gbg.append("retailGoldPricePerG")
            has_retail_craft = (
                ("retailCraftFee" in bom and bom.get("retailCraftFee") is not None)
                or ("retailCraftFeePerG" in bom and bom.get("retailCraftFeePerG") is not None)
                or (labor_eval_gbg is not None)
            )
            if not has_retail_craft:
                missing_gbg.append("retailCraftFee/retailCraftFeePerG")
            if "channelCommissionRate" not in bom or bom.get("channelCommissionRate") is None:
                missing_gbg.append("channelCommissionRate")
            for k in GOLD_BY_GRAM_COST_KEYS:
                if (k not in bom or bom.get(k) is None) and not (k == "craftCost" and labor_eval_gbg is not None):
                    missing_gbg.append(k)
            if missing_gbg:
                violations.append(
                    f"[BOM_REQUIRED_FIELD_MISSING] gold_by_gram 模式缺少必填字段：{', '.join(missing_gbg)}"
                    "（直营零扣点须显式填 channelCommissionRate: 0.0）"
                )

            settle_raw = (
                bom.get("settlementMetalPricePerG")
                if ("settlementMetalPricePerG" in bom and bom.get("settlementMetalPricePerG") is not None)
                else bom.get("metalPricePerG")
            )
            settle_price = (
                _parse_finite_float(settle_raw, "bomEconomics.settlementMetalPricePerG", violations)
                if has_settle
                else None
            )
            if settle_price is not None and settle_price == 0.0:
                violations.append("[BOM_METAL_PRICE_INVALID] 结算原料克价 settlementMetalPricePerG 必须大于 0")

            retail_gold_price = (
                _parse_finite_float(bom.get("retailGoldPricePerG"), "bomEconomics.retailGoldPricePerG", violations)
                if ("retailGoldPricePerG" in bom and bom.get("retailGoldPricePerG") is not None)
                else None
            )
            if retail_gold_price is not None and retail_gold_price == 0.0:
                violations.append("[RETAIL_PRICE_INVALID] 零售挂牌克价 retailGoldPricePerG 必须大于 0")

            retail_craft_flat = 0.0
            if "retailCraftFee" in bom and bom.get("retailCraftFee") is not None:
                v = _parse_finite_float(bom.get("retailCraftFee"), "bomEconomics.retailCraftFee", violations)
                if v is not None:
                    retail_craft_flat = v
            retail_craft_per_g = 0.0
            if "retailCraftFeePerG" in bom and bom.get("retailCraftFeePerG") is not None:
                v = _parse_finite_float(bom.get("retailCraftFeePerG"), "bomEconomics.retailCraftFeePerG", violations)
                if v is not None:
                    retail_craft_per_g = v

            comm_rate = (
                _parse_finite_float(bom.get("channelCommissionRate"), "bomEconomics.channelCommissionRate", violations)
                if ("channelCommissionRate" in bom and bom.get("channelCommissionRate") is not None)
                else None
            )
            if comm_rate is not None and comm_rate >= 1.0:
                violations.append(f"[BOM_NON_FINITE_VALUE] channelCommissionRate 须小于 1.0：{comm_rate}")

            parsed_costs: dict[str, float] = {}
            for k in GOLD_BY_GRAM_COST_KEYS:
                if k == "craftCost" and (k not in bom or bom.get(k) is None) and labor_eval_gbg is not None:
                    parsed_costs[k] = labor_eval_gbg["bomCraftMid"]
                elif k in bom and bom.get(k) is not None:
                    v = _parse_finite_float(bom.get(k), f"bomEconomics.{k}", violations)
                    if v is not None:
                        parsed_costs[k] = v

            default_min_profit = float(gates.get("bomMarginDefaults", {}).get("goldByGramMinNetProfit", 0.01))
            if "minNetProfit" in bom and bom.get("minNetProfit") is not None:
                min_net_profit = _parse_finite_float(
                    bom.get("minNetProfit"),
                    "bomEconomics.minNetProfit",
                    violations,
                    allow_negative=False,
                )
                if min_net_profit is None:
                    min_net_profit = default_min_profit
            else:
                min_net_profit = default_min_profit
            raw_metrics["rawMinNetProfit"] = min_net_profit

            if (
                not missing_gbg
                and weight_valid
                and settle_price is not None
                and settle_price > 0.0
                and retail_gold_price is not None
                and retail_gold_price > 0.0
                and comm_rate is not None
                and comm_rate < 1.0
                and len(parsed_costs) == len(GOLD_BY_GRAM_COST_KEYS)
            ):
                metal_cost = cast_input_weight_g * settle_price
                non_metal_cost = sum(parsed_costs.values())
                factory_bom_total = metal_cost + non_metal_cost
                craft_fee_revenue = (
                    (retail_craft_flat + net_weight_g * retail_craft_per_g)
                    if (retail_craft_flat > 0.0 or retail_craft_per_g > 0.0 or labor_eval_gbg is None)
                    else labor_eval_gbg["tiers"]["retailLabor"]["totalMid"]
                )
                retail_revenue = net_weight_g * retail_gold_price + craft_fee_revenue
                channel_commission = retail_revenue * comm_rate
                unit_net_profit = retail_revenue - channel_commission - factory_bom_total
                gross_margin = ((retail_revenue - factory_bom_total) / retail_revenue) if retail_revenue > 0.0 else -1.0
                pkg_ratio = (parsed_costs["packagingCost"] / retail_revenue) if retail_revenue > 0.0 else 1.0
                markup_ratio = (retail_revenue / factory_bom_total) if factory_bom_total > 0.0 else 0.0

                raw_metrics["rawGrossMargin"] = gross_margin
                raw_metrics["rawPackagingCostRatio"] = pkg_ratio
                raw_metrics["rawUnitNetProfit"] = unit_net_profit

                if retail_revenue <= 0.0:
                    raw_metrics["netProfitBreached"] = True
                    violations.append("[RETAIL_PRICE_INVALID] 足金按克零售总收入必须大于 0")
                elif unit_net_profit < min_net_profit:
                    raw_metrics["netProfitBreached"] = True
                    violations.append(
                        f"[GOLD_BY_GRAM_NET_PROFIT_BLOCKED] 足金按克单件净利 ¥{unit_net_profit:.2f} 低于底线 ¥{min_net_profit:.2f}"
                        f"（零售总收入 ¥{retail_revenue:.2f} - 渠道扣点 ¥{channel_commission:.2f} - 工厂 BOM ¥{factory_bom_total:.2f}）"
                    )
                if retail_revenue > 0.0 and pkg_ratio > max_pkg_ratio:
                    raw_metrics["pkgExceeded"] = True
                    violations.append(
                        f"[PACKAGING_RATIO_EXCEEDED] 包装成本占比 {pkg_ratio * 100:.2f}% 超过上限 "
                        f"{max_pkg_ratio * 100:.2f}%（包装 ¥{parsed_costs['packagingCost']:.2f} / 零售 ¥{retail_revenue:.2f}）"
                    )

                bom_summary = {
                    "pricingMode": "gold_by_gram",
                    "settlementMetalPricePerG": round(settle_price, 2),
                    "retailGoldPricePerG": round(retail_gold_price, 2),
                    "craftFeeRevenue": round(craft_fee_revenue, 2),
                    "metalCost": round(metal_cost, 2),
                    "nonMetalCost": round(non_metal_cost, 2),
                    "factoryBomTotal": round(factory_bom_total, 2),
                    "bomTotal": round(factory_bom_total, 2),
                    "retailRevenue": round(retail_revenue, 2),
                    "retailPrice": round(retail_revenue, 2),
                    "channelCommissionRate": round(comm_rate, 4),
                    "channelCommission": round(channel_commission, 2),
                    "unitNetProfit": round(unit_net_profit, 2),
                    "minNetProfit": round(min_net_profit, 2),
                    "grossMargin": round(gross_margin, 4),
                    "markupRatio": round(markup_ratio, 2),
                    "packagingCostRatio": round(pkg_ratio, 4),
                    "maxPackagingCostRatio": round(max_pkg_ratio, 4),
                    "feeEvidence": _eval_bom_fee_evidence(bom, labor_eval_gbg, violations),
                }
                if labor_eval_gbg is not None:
                    bom_summary["laborBreakdown"] = labor_eval_gbg
                    bom_summary["quoteStatus"] = labor_eval_gbg["quoteStatus"]
                    bom_summary["verificationLabel"] = labor_eval_gbg["verificationLabel"]

    return {
        "passed": len(violations) == 0,
        "alloy": alloy,
        "alloyLabel": m["label"],
        "hallmark": m["hallmark"],
        "densityGPerCm3": density,
        "netVolumeCm3": round(vol_cm3, 4),
        "netVolumeMm3": round(vol_cm3 * 1000.0, 4),
        "rawCastWeightG": round(raw_cast_weight_g, 3),
        "estimatedNetWeightG": round(net_weight_g, 3),
        "castInputWeightG": round(cast_input_weight_g, 3),
        "polishLossRatio": s_polish,
        "castLossRatio": l_cast,
        "targetWeightBudgetMaxG": target_max_f if target_max_f is not None else target_weight_max_g,
        "bom": bom_summary,
        "violations": violations,
        "_raw": raw_metrics,
    }


def evaluate_unit_economics_via_shared_engine(spec: dict) -> dict:
    """复用 v2.cooperation.evaluate_sku_unit_economics 单一真源计算单款允许成本/金重、工程体积折重、±15%原料压力与加权毛利。"""
    scripts_dir = str(PACK_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from v2.cooperation import evaluate_sku_unit_economics
    return evaluate_sku_unit_economics(spec)


def _strip_internal_fields(report: dict) -> dict:
    out = {k: v for k, v in report.items() if not k.startswith("_")}
    if "results" in out and isinstance(out["results"], list):
        out["results"] = [{k: v for k, v in item.items() if not k.startswith("_")} for item in out["results"]]
    return out


def evaluate_file(input_path: Path) -> dict:
    bom_source_sha = sha256_file(input_path)
    data = load_json(input_path)
    top_revision = str(data.get("version") or data.get("revision") or "").strip() or None
    if "skus" in data:
        skus = data["skus"]
        if not isinstance(skus, list) or len(skus) == 0:
            return {
                "schemaVersion": "1.0.0",
                "docType": "jewelry-bom-report",
                "bomSourcePath": str(input_path),
                "bomSourceSha256": bom_source_sha,
                "revision": top_revision,
                "passed": False,
                "mode": "batch",
                "count": 0,
                "results": [],
                "violations": ["[BOM_SKUS_EMPTY] 批量财务核算输入的 skus 数组为空或非数组，严禁零款放行"],
            }
        items = []
        top_violations: list[str] = []
        seen_skus: set[str] = set()
        all_ok = True
        for idx, sku in enumerate(skus, 1):
            if not isinstance(sku, dict):
                all_ok = False
                top_violations.append(f"[BOM_REQUIRED_FIELD_MISSING] skus[{idx}] 必须为对象")
                continue
            wv = sku.get("weightAndVolume") or {}
            ms = sku.get("metalSpec") or {}
            alloy = ms.get("alloy") or sku.get("alloy")
            sku_code_raw = str(sku.get("skuCode", "")).strip()
            sku_code = sku_code_raw or f"SKU#{idx}"
            sku_rev = str(sku.get("version") or sku.get("revision") or top_revision or "").strip() or None
            if not alloy:
                all_ok = False
                res = {
                    "passed": False,
                    "skuCode": sku_code,
                    "revision": sku_rev,
                    "alloy": None,
                    "estimatedNetWeightG": 0.0,
                    "castInputWeightG": 0.0,
                    "bom": None,
                    "violations": [f"[BOM_REQUIRED_FIELD_MISSING] 款号 {sku_code} 缺少贵金属成色 alloy 字段"],
                }
            else:
                res = evaluate_weight_and_bom(
                    alloy=alloy,
                    volume_mm3=wv.get("blenderNetVolumeMm3") if "blenderNetVolumeMm3" in wv else sku.get("blenderNetVolumeMm3"),
                    estimated_net_weight_g=wv.get("estimatedNetWeightG") if "estimatedNetWeightG" in wv else sku.get("estimatedNetWeightG"),
                    target_weight_max_g=wv.get("targetWeightBudgetMaxG") if "targetWeightBudgetMaxG" in wv else sku.get("targetWeightBudgetMaxG"),
                    polish_loss=wv.get("polishLossRatio") if "polishLossRatio" in wv else sku.get("polishLossRatio"),
                    cast_loss=wv.get("castLossRatio") if "castLossRatio" in wv else sku.get("castLossRatio"),
                    bom=sku.get("bomEconomics"),
                    strict_financial=True,
                )
                res["skuCode"] = sku_code
                res["revision"] = sku_rev

            if sku_code_raw:
                if sku_code_raw in seen_skus:
                    dup_msg = f"[BOM_DUPLICATE_SKU] 批量 skus[] 存在重复款号 skuCode：{sku_code_raw}"
                    res["violations"].append(dup_msg)
                    res["passed"] = False
                    top_violations.append(dup_msg)
                else:
                    seen_skus.add(sku_code_raw)
            else:
                miss_sku_msg = f"[BOM_REQUIRED_FIELD_MISSING] 批量 skus[{idx}] 缺少必填 skuCode"
                res["violations"].append(miss_sku_msg)
                res["passed"] = False
                top_violations.append(miss_sku_msg)

            if not res["passed"]:
                all_ok = False
            items.append(res)
        return {
            "schemaVersion": "1.0.0",
            "docType": "jewelry-bom-report",
            "bomSourcePath": str(input_path),
            "bomSourceSha256": bom_source_sha,
            "revision": top_revision,
            "passed": all_ok and len(top_violations) == 0,
            "mode": "batch",
            "count": len(items),
            "results": items,
            "violations": top_violations,
        }

    wv = data.get("weightAndVolume") or {}
    ms = data.get("metalSpec") or {}
    alloy = ms.get("alloy") or data.get("alloy")
    if not alloy:
        raise ValueError("输入 JSON 缺少 metalSpec.alloy 或 alloy 字段")
    res = evaluate_weight_and_bom(
        alloy=alloy,
        volume_mm3=wv.get("blenderNetVolumeMm3") if "blenderNetVolumeMm3" in wv else data.get("blenderNetVolumeMm3"),
        estimated_net_weight_g=wv.get("estimatedNetWeightG") if "estimatedNetWeightG" in wv else data.get("estimatedNetWeightG"),
        target_weight_max_g=wv.get("targetWeightBudgetMaxG") if "targetWeightBudgetMaxG" in wv else data.get("targetWeightBudgetMaxG"),
        polish_loss=wv.get("polishLossRatio") if "polishLossRatio" in wv else data.get("polishLossRatio"),
        cast_loss=wv.get("castLossRatio") if "castLossRatio" in wv else data.get("castLossRatio"),
        bom=data.get("bomEconomics"),
        strict_financial=True,
    )
    res["schemaVersion"] = "1.0.0"
    res["docType"] = "jewelry-bom-report"
    res["mode"] = "single"
    res["bomSourcePath"] = str(input_path)
    res["bomSourceSha256"] = bom_source_sha
    res["skuCode"] = data.get("skuCode", input_path.stem)
    res["revision"] = top_revision
    return res


def _extract_sku_snapshot(data: dict, fallback_name: str) -> dict:
    """Normalize FACTORY_TECH_PACK.json or single-SKU dict for delta-check comparisons."""
    if "skus" in data and isinstance(data["skus"], list):
        if len(data["skus"]) != 1:
            raise ValueError("--delta-check 对比文件须为单款 SKU 或 FACTORY_TECH_PACK.json（当前含多款 skus）")
        data = data["skus"][0]

    wv = data.get("weightAndVolume") or {}
    ms = data.get("metalSpec") or {}
    alloy = ms.get("alloy") or data.get("alloy")
    vol_mm3 = wv.get("blenderNetVolumeMm3") if "blenderNetVolumeMm3" in wv else data.get("blenderNetVolumeMm3")
    est_net_g = wv.get("estimatedNetWeightG") if "estimatedNetWeightG" in wv else data.get("estimatedNetWeightG")
    target_max_g = (
        wv.get("targetWeightBudgetMaxG")
        if "targetWeightBudgetMaxG" in wv
        else data.get("targetWeightBudgetMaxG")
    )
    polish_loss = wv.get("polishLossRatio") if "polishLossRatio" in wv else data.get("polishLossRatio")
    cast_loss = wv.get("castLossRatio") if "castLossRatio" in wv else data.get("castLossRatio")
    bom = data.get("bomEconomics")

    if isinstance(data.get("gemstoneTable"), list):
        gem_count = sum(max(0, int(g.get("qty", 1))) for g in data["gemstoneTable"])
    elif data.get("gemCount") is not None:
        gem_count = int(data["gemCount"])
    else:
        gem_count = 0

    eval_res = None
    if alloy and (vol_mm3 is not None or (est_net_g is not None and float(est_net_g) > 0)):
        eval_res = evaluate_weight_and_bom(
            alloy=alloy,
            volume_mm3=vol_mm3,
            estimated_net_weight_g=est_net_g,
            target_weight_max_g=target_max_g,
            polish_loss=polish_loss,
            cast_loss=cast_loss,
            bom=bom,
            strict_financial=False,
        )
        net_weight_g = float(eval_res["_raw"]["rawNetWeightG"])
        cast_input_g = float(eval_res["_raw"]["rawCastInputWeightG"])
    elif est_net_g is not None and float(est_net_g) > 0:
        if not math.isfinite(float(est_net_g)):
            raise ValueError(f"快照 {fallback_name} 的 estimatedNetWeightG 非有限浮点")
        net_weight_g = float(est_net_g)
        cast_input_g = net_weight_g
    else:
        raise ValueError(f"快照 {fallback_name} 缺少可用克重/体积字段")

    explicit_sku = str(data.get("skuCode")).strip() if data.get("skuCode") is not None else ""
    parsed_cap = None
    if target_max_g is not None:
        cap_f = float(target_max_g)
        if not math.isfinite(cap_f) or cap_f <= 0.0:
            raise ValueError(f"快照 {fallback_name} 的 targetWeightBudgetMaxG 非法：{target_max_g}")
        parsed_cap = cap_f

    return {
        "skuCode": explicit_sku or fallback_name,
        "explicitSkuCode": explicit_sku or None,
        "alloy": alloy,
        "netWeightG": net_weight_g,
        "castInputWeightG": cast_input_g,
        "targetWeightBudgetMaxG": parsed_cap,
        "polishLossRatio": polish_loss,
        "castLossRatio": cast_loss,
        "gemCount": gem_count,
        "bom": dict(bom) if isinstance(bom, dict) else None,
        "eval": eval_res,
    }


def evaluate_delta_check(
    baseline_path: Path | None = None,
    current_path: Path | None = None,
    base_weight_g: float | None = None,
    new_weight_g: float | None = None,
    new_volume_mm3: float | None = None,
    base_gem_count: int | None = None,
    new_gem_count: int | None = None,
    new_gem_cost: float | None = None,
    threshold_pct: float = 10.0,
    ack_weight_reduction: bool = False,
) -> dict:
    """Bidirectional symmetric delta-check using unrounded float comparisons.
    Optional `--ack-weight-reduction` allows exit 0 with structured warnings ONLY when BOM is available,
    weight decreases < -threshold, and SKU consistency, frozen budget cap, profit/margin, packaging ratio,
    and gem count gates all pass.
    """
    _validate_cli_finite(threshold_pct, "--threshold-pct")
    _validate_cli_finite(base_weight_g, "--base-weight-g")
    _validate_cli_finite(new_weight_g, "--new-weight-g")
    _validate_cli_finite(new_volume_mm3, "--new-volume-mm3")
    _validate_cli_finite(new_gem_cost, "--new-gem-cost", allow_zero=True)

    base_snap = _extract_sku_snapshot(load_json(baseline_path), baseline_path.stem) if baseline_path else None
    curr_snap = _extract_sku_snapshot(load_json(current_path), current_path.stem) if current_path else None

    violations: list[str] = []
    warnings: list[str] = []

    sku_mismatch = False
    if base_snap and curr_snap and base_snap["explicitSkuCode"] and curr_snap["explicitSkuCode"]:
        if base_snap["explicitSkuCode"] != curr_snap["explicitSkuCode"]:
            sku_mismatch = True
            violations.append(
                f"[DELTA_SKU_MISMATCH] 基线款号 {base_snap['explicitSkuCode']} 与变更后款号 "
                f"{curr_snap['explicitSkuCode']} 不一致，严禁跨款比对"
            )

    base_cap = base_snap["targetWeightBudgetMaxG"] if base_snap else None
    curr_cap = curr_snap["targetWeightBudgetMaxG"] if curr_snap else None
    budget_cap_relaxed = False
    if base_cap is not None and curr_cap is not None and curr_cap > base_cap:
        budget_cap_relaxed = True
        violations.append(
            f"[DELTA_BUDGET_CAP_RELAXED] 新快照克重上限 {curr_cap:.3f}g 高于基线冻结上限 "
            f"{base_cap:.3f}g，未经重开上游预算门禁严禁擅自放宽克重上限"
        )
    # Always enforce the stricter frozen baseline cap when both exist
    if base_cap is not None and curr_cap is not None:
        target_max_g = min(base_cap, curr_cap)
    else:
        target_max_g = base_cap if base_cap is not None else curr_cap

    b_weight = float(base_weight_g) if base_weight_g is not None else (base_snap["netWeightG"] if base_snap else None)
    if b_weight is None or b_weight <= 0.0:
        raise ValueError("--delta-check 必须提供大于 0 的基线克重（--baseline 或 --base-weight-g）")

    b_gems = int(base_gem_count) if base_gem_count is not None else (base_snap["gemCount"] if base_snap else 0)
    if b_gems < 0:
        raise ValueError("基线配石颗数不能为负数")

    alloy = (curr_snap["alloy"] if curr_snap and curr_snap["alloy"] else None) or (base_snap["alloy"] if base_snap else None)
    polish_loss = (
        curr_snap["polishLossRatio"]
        if curr_snap and curr_snap["polishLossRatio"] is not None
        else (base_snap["polishLossRatio"] if base_snap else None)
    )
    cast_loss = (
        curr_snap["castLossRatio"]
        if curr_snap and curr_snap["castLossRatio"] is not None
        else (base_snap["castLossRatio"] if base_snap else None)
    )

    if new_weight_g is not None:
        c_weight = float(new_weight_g)
    elif new_volume_mm3 is not None:
        if not alloy:
            raise ValueError("使用 --new-volume-mm3 时，--baseline 或 --current 必须包含贵金属 alloy 字段")
        vol_eval = evaluate_weight_and_bom(
            alloy=alloy,
            volume_mm3=float(new_volume_mm3),
            polish_loss=polish_loss,
            cast_loss=cast_loss,
            strict_financial=False,
        )
        c_weight = float(vol_eval["_raw"]["rawNetWeightG"])
    elif curr_snap is not None:
        c_weight = curr_snap["netWeightG"]
    else:
        c_weight = b_weight

    if new_gem_count is not None:
        c_gems = int(new_gem_count)
    elif curr_snap is not None:
        c_gems = curr_snap["gemCount"]
    else:
        c_gems = b_gems
    if c_gems < 0:
        raise ValueError("变更后配石颗数不能为负数")

    # Strict unrounded float threshold comparisons (round is display-only)
    raw_weight_delta_pct = ((c_weight - b_weight) / b_weight) * 100.0
    if b_gems == 0:
        raw_gem_delta_pct = 0.0 if c_gems == 0 else 100.0
    else:
        raw_gem_delta_pct = ((c_gems - b_gems) / b_gems) * 100.0

    weight_delta_pct = round(raw_weight_delta_pct, 2)
    gem_delta_pct = round(raw_gem_delta_pct, 2)

    weight_triggered = abs(raw_weight_delta_pct) > threshold_pct
    gem_triggered = abs(raw_gem_delta_pct) > threshold_pct
    delta_triggered = weight_triggered or gem_triggered

    if gem_triggered:
        direction = "增石" if raw_gem_delta_pct > 0.0 else "减石"
        violations.append(
            f"[DELTA_GEM_COUNT_EXCEEDED] 配石颗数变动 {raw_gem_delta_pct:+.2f}%（{direction}：{b_gems} -> {c_gems} 颗），"
            f"超过 ±{threshold_pct:.1f}% 双向复算阈值，须重新确认石费、毛利与定价"
        )
    budget_exceeded = target_max_g is not None and c_weight > target_max_g
    if budget_exceeded:
        violations.append(
            f"[DELTA_WEIGHT_BUDGET_EXCEEDED] 变更后净重 {c_weight:.3f}g 超过预算上限 {target_max_g:.3f}g"
        )

    base_bom = base_snap["bom"] if base_snap and base_snap["bom"] else None
    curr_bom_raw = curr_snap["bom"] if curr_snap and curr_snap["bom"] else None
    effective_bom = dict(curr_bom_raw or base_bom) if (curr_bom_raw or base_bom) else None
    bom_recalc = None
    bom_check_failed = False

    if effective_bom is not None:
        gates = load_json(GATES_PATH)
        gem_cost_estimated = False
        if new_gem_cost is not None:
            effective_bom["gemTotalCost"] = float(new_gem_cost)
        elif (
            curr_bom_raw is None
            and base_bom is not None
            and c_gems != b_gems
            and b_gems > 0
            and base_bom.get("gemTotalCost") is not None
            and float(base_bom["gemTotalCost"]) > 0.0
        ):
            effective_bom["gemTotalCost"] = round(float(base_bom["gemTotalCost"]) * (c_gems / b_gems), 2)
            gem_cost_estimated = True

        if alloy:
            new_eval = evaluate_weight_and_bom(
                alloy=alloy,
                estimated_net_weight_g=c_weight,
                target_weight_max_g=target_max_g,
                polish_loss=polish_loss,
                cast_loss=cast_loss,
                bom=effective_bom,
                strict_financial=False,
            )
            nb = new_eval["bom"]
            raw_m = new_eval["_raw"]
            new_cast_input_g = new_eval["castInputWeightG"]
            # Forward structural BOM validation errors (missing/negative/non-finite fields)
            for v in new_eval["violations"]:
                if any(
                    tag in v
                    for tag in (
                        "[BOM_REQUIRED_FIELD_MISSING]",
                        "[BOM_NON_FINITE_VALUE]",
                        "[BOM_NEGATIVE_VALUE]",
                        "[BOM_METAL_PRICE_INVALID]",
                        "[BOM_PRICING_MODE_INVALID]",
                        "[RETAIL_PRICE_INVALID]",
                    )
                ):
                    violations.append(v)
                    bom_check_failed = True
        else:
            # Fallback when no alloy is provided (pure CLI weight + bom)
            new_eval = None
            raw_m = {
                "pricingMode": str(effective_bom.get("pricingMode") or "fixed_price"),
                "marginBreached": False,
                "netProfitBreached": False,
                "pkgExceeded": False,
            }
            metal_price = float(effective_bom.get("metalPricePerG", 0.0))
            metal_cost = c_weight * metal_price
            other_cost = sum(
                float(effective_bom.get(k, 0.0))
                for k in ("gemTotalCost", "craftCost", "settingCost", "platingCost", "certCost", "packagingCost")
            )
            bom_total = metal_cost + other_cost
            retail_price = float(effective_bom.get("retailPrice", 0.0))
            min_margin = float(
                effective_bom.get(
                    "minGrossMargin",
                    gates.get("bomMarginDefaults", {}).get("fineJewelryMinGrossMargin", 0.60),
                )
            )
            max_pkg = float(
                effective_bom.get(
                    "maxPackagingCostRatio",
                    gates.get("packagingGates", {}).get("maxPackagingCostRatio", 0.06),
                )
            )
            gross_margin = ((retail_price - bom_total) / retail_price) if retail_price > 0.0 else -1.0
            pkg_ratio = (float(effective_bom.get("packagingCost", 0.0)) / retail_price) if retail_price > 0.0 else 1.0
            raw_m["rawGrossMargin"] = gross_margin
            raw_m["rawMinGrossMargin"] = min_margin
            raw_m["rawPackagingCostRatio"] = pkg_ratio
            raw_m["rawMaxPackagingCostRatio"] = max_pkg
            raw_m["marginBreached"] = retail_price <= 0.0 or gross_margin < min_margin
            raw_m["pkgExceeded"] = retail_price > 0.0 and pkg_ratio > max_pkg
            nb = {
                "pricingMode": "fixed_price",
                "metalCost": round(metal_cost, 2),
                "nonMetalCost": round(other_cost, 2),
                "bomTotal": round(bom_total, 2),
                "retailPrice": round(retail_price, 2),
                "grossMargin": round(gross_margin, 4),
                "minGrossMargin": round(min_margin, 4),
                "markupRatio": round((retail_price / bom_total) if bom_total > 0.0 else 0.0, 2),
                "packagingCostRatio": round(pkg_ratio, 4),
                "maxPackagingCostRatio": round(max_pkg, 4),
            }
            new_cast_input_g = round(c_weight, 3)

        if nb is not None:
            pricing_mode = nb.get("pricingMode", "fixed_price")
            if pricing_mode == "gold_by_gram":
                comm_rate = float(nb.get("channelCommissionRate", 0.0))
                min_np = float(nb.get("minNetProfit", 0.01))
                suggested_exact = round((nb["bomTotal"] + min_np) / max(1e-6, 1.0 - comm_rate), 2)
                suggested_rounded = float(math.ceil(suggested_exact / 100.0) * 100)
                if raw_m.get("netProfitBreached"):
                    bom_check_failed = True
                    violations.append(
                        f"[GOLD_BY_GRAM_NET_PROFIT_BLOCKED] 变更后足金按克单件净利 ¥{nb['unitNetProfit']:.2f} 低于底线 ¥{min_np:.2f}"
                        f"（新 BOM ¥{nb['bomTotal']:.2f} / 现零售收入 ¥{nb['retailPrice']:.2f}，建议最低零售收入 ¥{suggested_exact:.2f}）"
                    )
            else:
                min_m = float(raw_m.get("rawMinGrossMargin") if raw_m.get("rawMinGrossMargin") is not None else nb["minGrossMargin"])
                suggested_exact = round(nb["bomTotal"] / max(1e-6, 1.0 - min_m), 2) if min_m < 1.0 else nb["retailPrice"]
                suggested_rounded = float(math.ceil(suggested_exact / 100.0) * 100)
                if raw_m.get("marginBreached"):
                    bom_check_failed = True
                    raw_gm = float(raw_m.get("rawGrossMargin") if raw_m.get("rawGrossMargin") is not None else nb["grossMargin"])
                    violations.append(
                        f"[DELTA_MARGIN_BREACHED] 变更后毛利率 {raw_gm * 100:.2f}% 低于红线 {min_m * 100:.2f}%"
                        f"（新 BOM ¥{nb['bomTotal']:.2f} / 现零售 ¥{nb['retailPrice']:.2f}，按目标毛利反推建议零售价 ¥{suggested_rounded:.0f}）"
                    )

            if raw_m.get("pkgExceeded"):
                bom_check_failed = True
                max_pkg = float(raw_m.get("rawMaxPackagingCostRatio") or nb.get("maxPackagingCostRatio", 0.06))
                raw_pr = float(raw_m.get("rawPackagingCostRatio") if raw_m.get("rawPackagingCostRatio") is not None else nb.get("packagingCostRatio", 0.0))
                violations.append(
                    f"[DELTA_PACKAGING_RATIO_EXCEEDED] 变更后包装成本占比 {raw_pr * 100:.2f}% "
                    f"超过上限 {max_pkg * 100:.2f}%"
                )

            base_bom_total = (
                base_snap["eval"]["bom"]["bomTotal"]
                if (base_snap and base_snap.get("eval") and base_snap["eval"].get("bom"))
                else None
            )
            bom_recalc = {
                **nb,
                "baselineBomTotal": base_bom_total,
                "newCastInputWeightG": new_cast_input_g,
                "gemCostEstimatedByCountRatio": gem_cost_estimated,
                "suggestedRetailPriceExact": suggested_exact,
                "suggestedRetailPriceRounded": suggested_rounded,
            }

    weight_reduction_acked = False
    if weight_triggered:
        if ack_weight_reduction and raw_weight_delta_pct < -threshold_pct and bom_recalc is None:
            violations.insert(
                0,
                "[DELTA_ACK_REQUIRES_BOM] 启用 --ack-weight-reduction 放行减重时必须提供完整 BOM 数据（bomAvailable=true），严禁无财务复核空口放行",
            )
        else:
            can_ack_reduction = (
                ack_weight_reduction
                and raw_weight_delta_pct < -threshold_pct
                and bom_recalc is not None
                and not sku_mismatch
                and not budget_cap_relaxed
                and not gem_triggered
                and not budget_exceeded
                and not bom_check_failed
            )
            if can_ack_reduction:
                weight_reduction_acked = True
                warnings.append(
                    f"[DELTA_WEIGHT_REDUCTION_ACKED] 净重减重 {raw_weight_delta_pct:+.2f}%（{b_weight:.3f}g -> {c_weight:.3f}g）"
                    "已获减重放行授权，且克重预算、毛利/净利与配石红线均达标，已附最新 BOM/盈利/建议零售价"
                )
            else:
                direction = "增重" if raw_weight_delta_pct > 0.0 else "减重"
                violations.insert(
                    0,
                    f"[DELTA_WEIGHT_EXCEEDED] 净重变动 {raw_weight_delta_pct:+.2f}%（{direction}：{b_weight:.3f}g -> {c_weight:.3f}g），"
                    f"超过 ±{threshold_pct:.1f}% 双向复算阈值，须重新确认 BOM、毛利与定价",
                )

    return {
        "passed": len(violations) == 0,
        "mode": "delta-check",
        "skuCode": (curr_snap["skuCode"] if curr_snap else None) or (base_snap["skuCode"] if base_snap else "DELTA-SKU"),
        "alloy": alloy,
        "thresholdPct": round(float(threshold_pct), 2),
        "deltaTriggered": delta_triggered,
        "weightTriggered": weight_triggered,
        "gemCountTriggered": gem_triggered,
        "weightReductionAcked": weight_reduction_acked,
        "baseline": {
            "netWeightG": round(b_weight, 3),
            "gemCount": b_gems,
        },
        "current": {
            "netWeightG": round(c_weight, 3),
            "gemCount": c_gems,
        },
        "weightDeltaPct": weight_delta_pct,
        "gemCountDeltaPct": gem_delta_pct,
        "bomAvailable": bom_recalc is not None,
        "bom": bom_recalc,
        "warnings": warnings,
        "violations": violations,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_weight_bom.py",
        description="SHIP jewelry-rd L0 贵金属体积×密度×损耗克重核算、BOM 毛利/足金按克净利红线与跨阶段 --delta-check 确定性校验器。",
    )
    parser.add_argument("--input", type=Path, default=None, help="FACTORY_TECH_PACK.json 或含 skus[] 的 bom-budget.json（正式财务核算模式）")
    parser.add_argument("--alloy", default=None, help="贵金属代号（如 Au750-YG, Au750-RG, Au750-WG, Au585, Pt950, Au999, Ag925）")
    parser.add_argument("--volume-mm3", type=float, default=None, help="Blender 实测净体积（mm3，纯估重模式）")
    parser.add_argument("--target-weight-g", type=float, default=None, help="成品净重预算上限（g）")
    parser.add_argument("--polish-loss", type=float, default=None, help="抛光减重系数（可选，默认读材质表）")
    parser.add_argument("--cast-loss", type=float, default=None, help="铸造金耗系数（可选，默认读材质表）")
    parser.add_argument("--delta-check", action="store_true", help="跨阶段轻量变更复算模式（克重或配石颗数双向超 ±10%% 触发新 BOM/毛利/建议零售价反推）")
    parser.add_argument("--baseline", type=Path, default=None, help="--delta-check 基线 JSON（FACTORY_TECH_PACK 或单款 SKU JSON）")
    parser.add_argument("--current", type=Path, default=None, help="--delta-check 变更后 JSON（可选，可改用 --new-weight-g/--new-gem-count）")
    parser.add_argument("--base-weight-g", type=float, default=None, help="--delta-check 命令行基线净重（g）")
    parser.add_argument("--new-weight-g", type=float, default=None, help="--delta-check 变更后净重（g）")
    parser.add_argument("--new-volume-mm3", type=float, default=None, help="--delta-check 变更后净体积（mm3，结合基线成色换算克重）")
    parser.add_argument("--base-gem-count", type=int, default=None, help="--delta-check 基线配石总颗数")
    parser.add_argument("--new-gem-count", type=int, default=None, help="--delta-check 变更后配石总颗数")
    parser.add_argument("--new-gem-cost", type=float, default=None, help="--delta-check 变更后总配石采购成本（¥，可选）")
    parser.add_argument("--threshold-pct", type=float, default=10.0, help="--delta-check 双向触发百分比阈值（默认 10.0）")
    parser.add_argument("--ack-weight-reduction", action="store_true", help="--delta-check 主动减重放行开关（须有完整 BOM 且减重 <-10%% 与所有红线达标方返回 exit 0）")
    parser.add_argument("--json", action="store_true", help="以结构化 JSON 输出核算报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.delta_check:
            report = evaluate_delta_check(
                baseline_path=args.baseline.expanduser().resolve() if args.baseline else None,
                current_path=args.current.expanduser().resolve() if args.current else None,
                base_weight_g=args.base_weight_g,
                new_weight_g=args.new_weight_g,
                new_volume_mm3=args.new_volume_mm3,
                base_gem_count=args.base_gem_count,
                new_gem_count=args.new_gem_count,
                new_gem_cost=args.new_gem_cost,
                threshold_pct=args.threshold_pct,
                ack_weight_reduction=args.ack_weight_reduction,
            )
        elif args.input:
            report = _strip_internal_fields(evaluate_file(args.input.expanduser().resolve()))
        elif args.alloy and args.volume_mm3 is not None:
            _validate_cli_finite(args.volume_mm3, "--volume-mm3")
            _validate_cli_finite(args.target_weight_g, "--target-weight-g")
            _validate_cli_finite(args.polish_loss, "--polish-loss", allow_zero=True)
            _validate_cli_finite(args.cast_loss, "--cast-loss", allow_zero=True)
            report = _strip_internal_fields(
                evaluate_weight_and_bom(
                    alloy=args.alloy,
                    volume_mm3=args.volume_mm3,
                    target_weight_max_g=args.target_weight_g,
                    polish_loss=args.polish_loss,
                    cast_loss=args.cast_loss,
                    strict_financial=False,
                )
            )
        else:
            print("[ERROR] 请传入 --input <json>、--delta-check 或组合传入 --alloy 与 --volume-mm3（使用 --help 查看用法）", file=sys.stderr)
            return 2
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "[OK]" if report["passed"] else "[BLOCKED]"
        if report.get("mode") == "delta-check":
            print(
                f"{status} {report['skuCode']} 跨阶段变更复算：净重 {report['baseline']['netWeightG']}g -> "
                f"{report['current']['netWeightG']}g ({report['weightDeltaPct']:+.2f}%) | "
                f"配石 {report['baseline']['gemCount']} -> {report['current']['gemCount']} 颗 ({report['gemCountDeltaPct']:+.2f}%)"
            )
            if report.get("bom"):
                b = report["bom"]
                if b.get("pricingMode") == "gold_by_gram":
                    print(
                        f"  足金按克 BOM ¥{b['bomTotal']} | 零售收入 ¥{b['retailPrice']} | 单件净利 ¥{b['unitNetProfit']} (底线 ¥{b['minNetProfit']})"
                    )
                else:
                    print(
                        f"  新 BOM ¥{b['bomTotal']} | 新毛利率 {b['grossMargin'] * 100:.2f}% (红线 {b['minGrossMargin'] * 100:.2f}%) | "
                        f"反推建议零售价 ¥{b['suggestedRetailPriceExact']}（整百参考 ¥{b['suggestedRetailPriceRounded']:.0f}）"
                    )
            for w in report.get("warnings", []):
                print(f"  [WARN] {w}")
            for v in report["violations"]:
                print(f"  - {v}", file=sys.stderr)
        elif report.get("mode") == "batch":
            print(f"{status} 批量 BOM 与克重核算完成（共 {report['count']} 款）")
            for v in report.get("violations", []):
                print(f"  - {v}", file=sys.stderr)
            for item in report["results"]:
                tag = "PASS" if item["passed"] else "FAIL"
                print(
                    f"  - [{tag}] {item['skuCode']} ({item['alloy']}): "
                    f"净重 {item['estimatedNetWeightG']}g / 投料 {item['castInputWeightG']}g"
                )
                for v in item["violations"]:
                    print(f"      * {v}", file=sys.stderr)
        else:
            print(
                f"{status} {report.get('skuCode', report['alloy'])} ({report['alloyLabel']}): "
                f"净重 {report['estimatedNetWeightG']}g | 投料 {report['castInputWeightG']}g | 印记 {report['hallmark']}"
            )
            if report.get("bom"):
                b = report["bom"]
                if b.get("pricingMode") == "gold_by_gram":
                    print(
                        f"  足金按克 BOM ¥{b['bomTotal']} | 零售收入 ¥{b['retailPrice']} | "
                        f"渠道扣点 ¥{b['channelCommission']} | 单件净利 ¥{b['unitNetProfit']} (底线 ¥{b['minNetProfit']}) | "
                        f"包装占比 {b['packagingCostRatio'] * 100:.2f}%"
                    )
                else:
                    print(
                        f"  BOM ¥{b['bomTotal']} | 零售 ¥{b['retailPrice']} | "
                        f"毛利率 {b['grossMargin'] * 100:.2f}% (红线 {b['minGrossMargin'] * 100:.2f}%) | "
                        f"包装占比 {b['packagingCostRatio'] * 100:.2f}%"
                    )
            for v in report["violations"]:
                print(f"  - {v}", file=sys.stderr)

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
