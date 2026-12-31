#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 deterministic metal weight, loss & BOM margin checker.
Pure Python 3 standard library; zero external dependencies.
Calculates estimated finished net weight and casting input weight from net volume (mm3)
and alloy density, then validates against weight budgets, packaging cost ratio, and gross margin gates.
"""
import argparse
import json
import math
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
MATERIALS_PATH = PACK_DIR / "references/jewelry-materials.json"
GATES_PATH = PACK_DIR / "references/engineering-gates.json"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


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
) -> dict:
    materials = materials_db or load_json(MATERIALS_PATH)
    gates = gates_db or load_json(GATES_PATH)
    metals = materials.get("metals", {})
    if alloy not in metals:
        raise ValueError(f"未知贵金属成色代号：{alloy}（支持：{', '.join(sorted(metals))}）")

    m = metals[alloy]
    density = float(m["densityGPerCm3"])
    s_polish = float(m["polishLossDefault"] if polish_loss is None else polish_loss)
    l_cast = float(m["castLossDefault"] if cast_loss is None else cast_loss)

    if not (0.0 <= s_polish < 0.5) or not (0.0 <= l_cast < 0.5):
        raise ValueError("抛光损耗与铸造损耗系数须在 [0.0, 0.5) 区间内")

    if volume_mm3 is not None:
        if volume_mm3 <= 0:
            raise ValueError("净体积 volume_mm3 必须大于 0")
        vol_cm3 = volume_mm3 / 1000.0
        raw_cast_weight_g = vol_cm3 * density
        net_weight_g = raw_cast_weight_g * (1.0 - s_polish)
        cast_input_weight_g = raw_cast_weight_g * (1.0 + l_cast)
    elif estimated_net_weight_g is not None and estimated_net_weight_g > 0:
        net_weight_g = float(estimated_net_weight_g)
        raw_cast_weight_g = net_weight_g / max(1e-6, 1.0 - s_polish)
        vol_cm3 = raw_cast_weight_g / density
        cast_input_weight_g = raw_cast_weight_g * (1.0 + l_cast)
    else:
        raise ValueError("必须提供大于 0 的 volume_mm3 或 estimated_net_weight_g")

    violations: list[str] = []
    if target_weight_max_g is not None and net_weight_g > float(target_weight_max_g):
        over_g = round(net_weight_g - float(target_weight_max_g), 3)
        violations.append(
            f"[WEIGHT_BUDGET_EXCEEDED] 预估成品净重 {net_weight_g:.2f}g 超过预算上限 "
            f"{float(target_weight_max_g):.2f}g（超重 +{over_g:.3f}g，须掏底减重或调整结构）"
        )

    bom_summary = None
    if bom:
        metal_price = float(bom.get("metalPricePerG", 0.0))
        metal_cost = cast_input_weight_g * metal_price
        gem_cost = float(bom.get("gemTotalCost", 0.0))
        craft_cost = float(bom.get("craftCost", 0.0))
        setting_cost = float(bom.get("settingCost", 0.0))
        plating_cost = float(bom.get("platingCost", 0.0))
        cert_cost = float(bom.get("certCost", 0.0))
        pkg_cost = float(bom.get("packagingCost", 0.0))
        retail_price = float(bom.get("retailPrice", 0.0))
        min_margin = float(
            bom.get(
                "minGrossMargin",
                gates.get("bomMarginDefaults", {}).get("fineJewelryMinGrossMargin", 0.60),
            )
        )
        max_pkg_ratio = float(
            bom.get(
                "maxPackagingCostRatio",
                gates.get("packagingGates", {}).get("maxPackagingCostRatio", 0.06),
            )
        )
        bom_total = metal_cost + gem_cost + craft_cost + setting_cost + plating_cost + cert_cost + pkg_cost
        gross_margin = ((retail_price - bom_total) / retail_price) if retail_price > 0 else -1.0
        pkg_ratio = (pkg_cost / retail_price) if retail_price > 0 else 1.0
        markup_ratio = (retail_price / bom_total) if bom_total > 0 else 0.0

        if retail_price <= 0:
            violations.append("[RETAIL_PRICE_INVALID] 目标零售价 retailPrice 必须大于 0")
        elif gross_margin < min_margin:
            violations.append(
                f"[GROSS_MARGIN_BLOCKED] 实测毛利率 {gross_margin * 100:.2f}% 低于红线 "
                f"{min_margin * 100:.2f}%（BOM ¥{bom_total:.2f} / 零售 ¥{retail_price:.2f}）"
            )
        if retail_price > 0 and pkg_ratio > max_pkg_ratio:
            violations.append(
                f"[PACKAGING_RATIO_EXCEEDED] 包装成本占比 {pkg_ratio * 100:.2f}% 超过上限 "
                f"{max_pkg_ratio * 100:.2f}%（包装 ¥{pkg_cost:.2f} / 零售 ¥{retail_price:.2f}）"
            )

        bom_summary = {
            "metalCost": round(metal_cost, 2),
            "nonMetalCost": round(bom_total - metal_cost, 2),
            "bomTotal": round(bom_total, 2),
            "retailPrice": round(retail_price, 2),
            "grossMargin": round(gross_margin, 4),
            "minGrossMargin": round(min_margin, 4),
            "markupRatio": round(markup_ratio, 2),
            "packagingCostRatio": round(pkg_ratio, 4),
            "maxPackagingCostRatio": round(max_pkg_ratio, 4),
        }

    return {
        "passed": len(violations) == 0,
        "alloy": alloy,
        "alloyLabel": m["label"],
        "hallmark": m["hallmark"],
        "densityGPerCm3": density,
        "netVolumeCm3": round(vol_cm3, 4),
        "rawCastWeightG": round(raw_cast_weight_g, 3),
        "estimatedNetWeightG": round(net_weight_g, 3),
        "castInputWeightG": round(cast_input_weight_g, 3),
        "polishLossRatio": s_polish,
        "castLossRatio": l_cast,
        "targetWeightBudgetMaxG": target_weight_max_g,
        "bom": bom_summary,
        "violations": violations,
    }


def evaluate_file(input_path: Path) -> dict:
    data = load_json(input_path)
    if "skus" in data and isinstance(data["skus"], list):
        items = []
        all_ok = True
        for sku in data["skus"]:
            res = evaluate_weight_and_bom(
                alloy=sku["alloy"],
                volume_mm3=sku.get("blenderNetVolumeMm3"),
                estimated_net_weight_g=sku.get("estimatedNetWeightG"),
                target_weight_max_g=sku.get("targetWeightBudgetMaxG"),
                polish_loss=sku.get("polishLossRatio"),
                cast_loss=sku.get("castLossRatio"),
                bom=sku.get("bomEconomics"),
            )
            res["skuCode"] = sku.get("skuCode", "UNKNOWN")
            if not res["passed"]:
                all_ok = False
            items.append(res)
        return {"passed": all_ok, "mode": "batch", "count": len(items), "results": items}

    wv = data.get("weightAndVolume") or {}
    ms = data.get("metalSpec") or {}
    alloy = ms.get("alloy") or data.get("alloy")
    if not alloy:
        raise ValueError("输入 JSON 缺少 metalSpec.alloy 或 alloy 字段")
    res = evaluate_weight_and_bom(
        alloy=alloy,
        volume_mm3=wv.get("blenderNetVolumeMm3"),
        estimated_net_weight_g=wv.get("estimatedNetWeightG"),
        target_weight_max_g=wv.get("targetWeightBudgetMaxG"),
        polish_loss=wv.get("polishLossRatio"),
        cast_loss=wv.get("castLossRatio"),
        bom=data.get("bomEconomics"),
    )
    res["skuCode"] = data.get("skuCode", input_path.stem)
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
        )
        net_weight_g = float(eval_res["estimatedNetWeightG"])
        cast_input_g = float(eval_res["castInputWeightG"])
    elif est_net_g is not None and float(est_net_g) > 0:
        net_weight_g = float(est_net_g)
        cast_input_g = net_weight_g
    else:
        raise ValueError(f"快照 {fallback_name} 缺少可用克重/体积字段")

    return {
        "skuCode": data.get("skuCode", fallback_name),
        "alloy": alloy,
        "netWeightG": net_weight_g,
        "castInputWeightG": cast_input_g,
        "targetWeightBudgetMaxG": float(target_max_g) if target_max_g is not None else None,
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
    """Bidirectional symmetric delta-check: triggers whenever |weightDelta%| > threshold or |gemCountDelta%| > threshold.
    Optional `--ack-weight-reduction` allows exit 0 with structured warnings ONLY when weight decreases < -threshold
    and all budget, gross margin, packaging ratio, and gem count gates pass.
    """
    if threshold_pct <= 0:
        raise ValueError("阈值 --threshold-pct 必须大于 0")

    base_snap = _extract_sku_snapshot(load_json(baseline_path), baseline_path.stem) if baseline_path else None
    curr_snap = _extract_sku_snapshot(load_json(current_path), current_path.stem) if current_path else None

    b_weight = float(base_weight_g) if base_weight_g is not None else (base_snap["netWeightG"] if base_snap else None)
    if b_weight is None or b_weight <= 0:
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
    target_max_g = (
        curr_snap["targetWeightBudgetMaxG"]
        if curr_snap and curr_snap["targetWeightBudgetMaxG"] is not None
        else (base_snap["targetWeightBudgetMaxG"] if base_snap else None)
    )

    if new_weight_g is not None:
        c_weight = float(new_weight_g)
        if c_weight <= 0:
            raise ValueError("--new-weight-g 必须大于 0")
    elif new_volume_mm3 is not None:
        if not alloy:
            raise ValueError("使用 --new-volume-mm3 时，--baseline 或 --current 必须包含贵金属 alloy 字段")
        vol_eval = evaluate_weight_and_bom(
            alloy=alloy,
            volume_mm3=float(new_volume_mm3),
            polish_loss=polish_loss,
            cast_loss=cast_loss,
        )
        c_weight = float(vol_eval["estimatedNetWeightG"])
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

    weight_delta_pct = round(((c_weight - b_weight) / b_weight) * 100.0, 2)
    if b_gems == 0:
        gem_delta_pct = 0.0 if c_gems == 0 else 100.0
    else:
        gem_delta_pct = round(((c_gems - b_gems) / b_gems) * 100.0, 2)

    weight_triggered = abs(weight_delta_pct) > threshold_pct
    gem_triggered = abs(gem_delta_pct) > threshold_pct
    delta_triggered = weight_triggered or gem_triggered

    violations: list[str] = []
    warnings: list[str] = []
    if gem_triggered:
        direction = "增石" if gem_delta_pct > 0 else "减石"
        violations.append(
            f"[DELTA_GEM_COUNT_EXCEEDED] 配石颗数变动 {gem_delta_pct:+.2f}%（{direction}：{b_gems} -> {c_gems} 颗），"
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
            and float(base_bom.get("gemTotalCost", 0.0)) > 0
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
            )
            nb = new_eval["bom"]
            new_cast_input_g = new_eval["castInputWeightG"]
        else:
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
            gross_margin = ((retail_price - bom_total) / retail_price) if retail_price > 0 else -1.0
            nb = {
                "metalCost": round(metal_cost, 2),
                "nonMetalCost": round(other_cost, 2),
                "bomTotal": round(bom_total, 2),
                "retailPrice": round(retail_price, 2),
                "grossMargin": round(gross_margin, 4),
                "minGrossMargin": round(min_margin, 4),
                "markupRatio": round((retail_price / bom_total) if bom_total > 0 else 0.0, 2),
                "packagingCostRatio": round((float(effective_bom.get("packagingCost", 0.0)) / retail_price) if retail_price > 0 else 1.0, 4),
                "maxPackagingCostRatio": float(
                    effective_bom.get(
                        "maxPackagingCostRatio",
                        gates.get("packagingGates", {}).get("maxPackagingCostRatio", 0.06),
                    )
                ),
            }
            new_cast_input_g = round(c_weight, 3)

        min_m = float(nb["minGrossMargin"])
        suggested_exact = round(nb["bomTotal"] / max(1e-6, 1.0 - min_m), 2) if min_m < 1.0 else nb["retailPrice"]
        suggested_rounded = float(math.ceil(suggested_exact / 100.0) * 100)

        margin_breached = nb["retailPrice"] <= 0 or nb["grossMargin"] < min_m
        if margin_breached:
            violations.append(
                f"[DELTA_MARGIN_BREACHED] 变更后毛利率 {nb['grossMargin'] * 100:.2f}% 低于红线 {min_m * 100:.2f}%"
                f"（新 BOM ¥{nb['bomTotal']:.2f} / 现零售 ¥{nb['retailPrice']:.2f}，按目标毛利反推建议零售价 ¥{suggested_rounded:.0f}）"
            )
        max_pkg = float(nb.get("maxPackagingCostRatio", 0.06))
        pkg_exceeded = nb["retailPrice"] > 0 and float(nb.get("packagingCostRatio", 0.0)) > max_pkg
        if pkg_exceeded:
            violations.append(
                f"[DELTA_PACKAGING_RATIO_EXCEEDED] 变更后包装成本占比 {float(nb['packagingCostRatio']) * 100:.2f}% "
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
    else:
        margin_breached = False
        pkg_exceeded = False

    weight_reduction_acked = False
    if weight_triggered:
        can_ack_reduction = (
            ack_weight_reduction
            and weight_delta_pct < -threshold_pct
            and not gem_triggered
            and not budget_exceeded
            and not margin_breached
            and not pkg_exceeded
        )
        if can_ack_reduction:
            weight_reduction_acked = True
            warnings.append(
                f"[DELTA_WEIGHT_REDUCTION_ACKED] 净重减重 {weight_delta_pct:+.2f}%（{b_weight:.3f}g -> {c_weight:.3f}g）"
                "已获减重放行授权，且克重预算、毛利与配石红线均达标，已附最新 BOM/毛利/建议零售价"
            )
        else:
            direction = "增重" if weight_delta_pct > 0 else "减重"
            violations.insert(
                0,
                f"[DELTA_WEIGHT_EXCEEDED] 净重变动 {weight_delta_pct:+.2f}%（{direction}：{b_weight:.3f}g -> {c_weight:.3f}g），"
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
        description="SHIP jewelry-rd L0 贵金属体积×密度×损耗克重核算、BOM 毛利红线与跨阶段 --delta-check 确定性校验器。",
    )
    parser.add_argument("--input", type=Path, default=None, help="FACTORY_TECH_PACK.json 或含 skus[] 的 bom-budget.json")
    parser.add_argument("--alloy", default=None, help="贵金属代号（如 Au750-YG, Au750-RG, Au750-WG, Au585, Pt950, Au999, Ag925）")
    parser.add_argument("--volume-mm3", type=float, default=None, help="Blender 实测净体积（mm3）")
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
    parser.add_argument("--ack-weight-reduction", action="store_true", help="--delta-check 主动减重放行开关（仅减重 <-10%% 且克重/毛利/配石均达标时返回 exit 0 与 warnings）")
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
            report = evaluate_file(args.input.expanduser().resolve())
        elif args.alloy and args.volume_mm3 is not None:
            report = evaluate_weight_and_bom(
                alloy=args.alloy,
                volume_mm3=args.volume_mm3,
                target_weight_max_g=args.target_weight_g,
                polish_loss=args.polish_loss,
                cast_loss=args.cast_loss,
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
