"""3.0 产品规划与三方合作单一事实源（SSOT）轻量数据适配层。
统一兼容 channel.py、jewelry_weight_bom.py、cooperation.py 及历史别名键，
供 workspace_tools.py（《产品规划总表.xlsx》）与 jewelry_deck_plan.py（05 章 PPT）共用。
"""
import json
from decimal import Decimal as D, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from .common import V3_STAGE_DIRS, digest


def _to_json_scalar(val):
    if isinstance(val, D):
        return format(val, "f")
    if isinstance(val, dict):
        return {k: _to_json_scalar(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_to_json_scalar(v) for v in val]
    return val


def _first_present(obj: dict, *keys, default=""):
    if not isinstance(obj, dict):
        return default
    for k in keys:
        if k in obj and obj[k] is not None and obj[k] != "":
            return obj[k]
    return default


def _to_pct(val):
    if val is None or val == "":
        return ""
    try:
        d = D(str(val))
    except (InvalidOperation, ValueError):
        return val
    # 若上游传入小数比例（如 0.65），统一转百分数（65.00）
    if D("-1") < d < D("1") and d != D(0):
        d = d * D(100)
    return format(d.quantize(D("0.01"), rounding=ROUND_HALF_UP), "f")


def _load_optional_json(root: Path | None, rel_candidates: tuple[str, ...]) -> dict:
    if root is None:
        return {}
    for rel in rel_candidates:
        p = root / rel
        if p.is_file():
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    return obj
            except (OSError, ValueError):
                continue
    return {}


def _extract_bom_map(bom_json: dict, raw_skus: list) -> dict[str, dict]:
    by_sku: dict[str, dict] = {}

    def _ingest(item: dict):
        if not isinstance(item, dict):
            return
        code = str(_first_present(item, "sku", "skuCode", "id", default="")).strip()
        if not code:
            return
        bom = item.get("bom") if isinstance(item.get("bom"), dict) else {}
        stress = item.get("stressScenarios") if isinstance(item.get("stressScenarios"), dict) else {}
        stress_up = stress.get("up") if isinstance(stress.get("up"), dict) else {}
        stress_dn = stress.get("down") if isinstance(stress.get("down"), dict) else {}
        prev = dict(by_sku.get(code) or {})
        merged = {
            **prev,
            **{k: v for k, v in item.items() if v is not None and v != ""},
        }
        retail = _first_present(
            item, "retailPrice", "netRetailPrice", "retailPriceCny", "priceCny", default=""
        )
        if retail == "" and bom:
            retail = _first_present(bom, "retailPrice", "retailRevenue", default="")
        cost = _first_present(
            item, "bomTotal", "unitCostBase", "unitCost", "bomCostCny", "totalCostCny", default=""
        )
        if cost == "" and bom:
            cost = _first_present(bom, "bomTotal", "factoryBomTotal", default="")
        weight = _first_present(
            item,
            "targetWeightG",
            "actualWeightG",
            "estimatedNetWeightG",
            "targetWeightBudgetMaxG",
            "maxWeightG",
            "weightG",
            default="",
        )
        gm = _first_present(item, "grossMarginPct", "grossMarginBasePct", default="")
        if gm == "" and bom and bom.get("grossMargin") is not None:
            gm = _to_pct(bom["grossMargin"])
        elif gm != "":
            gm = _to_pct(gm)
        gm_up = _first_present(
            item, "stressGoldPlus15MarginPct", default=_first_present(stress_up, "grossMarginPct", default="")
        )
        gm_dn = _first_present(
            item, "stressGoldMinus15MarginPct", default=_first_present(stress_dn, "grossMarginPct", default="")
        )
        pricing_mode = _first_present(
            item, "pricingMode", default=_first_present(bom, "pricingMode", default="")
        )
        merged["sku"] = code
        if retail != "":
            merged["retailPrice"] = _to_json_scalar(retail)
        if cost != "":
            merged["bomTotal"] = _to_json_scalar(cost)
        if weight != "":
            merged["targetWeightG"] = _to_json_scalar(weight)
        if gm != "":
            merged["grossMarginPct"] = gm
        if gm_up != "":
            merged["stressGoldPlus15MarginPct"] = _to_pct(gm_up)
        if gm_dn != "":
            merged["stressGoldMinus15MarginPct"] = _to_pct(gm_dn)
        if pricing_mode != "":
            merged["pricingMode"] = pricing_mode
        by_sku[code] = merged

    for lst in (
        bom_json.get("results") if isinstance(bom_json, dict) else None,
        bom_json.get("skus") if isinstance(bom_json, dict) else None,
        raw_skus,
    ):
        if isinstance(lst, list):
            for it in lst:
                _ingest(it)
    if isinstance(bom_json, dict) and bom_json.get("skuCode"):
        _ingest(bom_json)
    return by_sku


def normalize_planning_snapshot(data: dict | None = None, *, project_root: Path | None = None) -> dict:
    """将上游 channel.py、jewelry_weight_bom.py、cooperation.py 及历史别名键规范化为单一规划快照（附 sourceHash）。"""
    root = Path(project_root).expanduser().resolve() if project_root else None
    planning_file = _load_optional_json(
        root,
        (
            f"{V3_STAGE_DIRS['05']}/过程/planning-data.json",
            f"{V3_STAGE_DIRS['05']}/过程/channel-allocation.json",
        ),
    )
    bom_file = _load_optional_json(
        root,
        (
            f"{V3_STAGE_DIRS['05']}/过程/bom-budget.json",
            f"{V3_STAGE_DIRS['05']}/过程/bom-report.json",
            "02-product-planning/bom-budget.json",
            "02-product-planning/bom-report.json",
        ),
    )
    raw = data if isinstance(data, dict) else {}
    inner = raw.get("planning") if isinstance(raw.get("planning"), dict) else raw
    merged = {**planning_file, **inner}

    channel_plan = merged.get("channelPlan") or merged.get("allocation") or {}
    if not isinstance(channel_plan, dict):
        channel_plan = {}
    if not channel_plan and isinstance(merged.get("tiers"), dict):
        channel_plan = merged

    raw_bom = merged.get("bomReport") or merged.get("bom") or bom_file
    if not isinstance(raw_bom, dict):
        raw_bom = {}
    if isinstance(merged.get("bomResults"), list) and "results" not in raw_bom:
        raw_bom = {**raw_bom, "results": list(merged["bomResults"])}
    raw_skus = list(merged.get("skus") or merged.get("products") or [])
    if isinstance(merged.get("costProfit"), list):
        raw_skus = raw_skus + list(merged["costProfit"])
    sku_map = _extract_bom_map(raw_bom, raw_skus)

    # 保持原始 SKU 顺序
    ordered_codes: list[str] = []
    for src_list in (merged.get("skus"), merged.get("products"), raw_bom.get("results"), raw_bom.get("skus"), merged.get("costProfit")):
        if isinstance(src_list, list):
            for it in src_list:
                if isinstance(it, dict):
                    c = str(_first_present(it, "sku", "skuCode", "id", default="")).strip()
                    if c and c not in ordered_codes and c in sku_map:
                        ordered_codes.append(c)
    for c in sku_map:
        if c not in ordered_codes:
            ordered_codes.append(c)

    normalized_skus: list[dict] = []
    for c in ordered_codes:
        s = sku_map[c]
        normalized_skus.append({
            "sku": c,
            "name": str(_first_present(s, "name", "skuName", default="")),
            "category": str(_first_present(s, "category", default="")),
            "operatingRole": str(_first_present(s, "operatingRole", "role", default="")),
            "productAttribute": str(_first_present(s, "productAttribute", "attribute", default="")),
            "material": str(_first_present(s, "material", "alloy", "alloyLabel", default="")),
            "targetWeightG": _first_present(s, "targetWeightG", default=""),
            "retailPrice": _first_present(s, "retailPrice", default=""),
            "bomTotal": _first_present(s, "bomTotal", default=""),
            "grossMarginPct": _first_present(s, "grossMarginPct", default=""),
            "stressGoldPlus15MarginPct": _first_present(s, "stressGoldPlus15MarginPct", default=""),
            "stressGoldMinus15MarginPct": _first_present(s, "stressGoldMinus15MarginPct", default=""),
            "priceTier": str(_first_present(s, "priceTier", "priceBand", default="")),
            "pricingMode": str(_first_present(s, "pricingMode", default="")),
            "exclusiveTier": str(_first_present(s, "exclusiveTier", default="")),
            "costCapCny": _first_present(s, "costCapCny", "bomTotal", default=""),
            "dueDate": str(_first_present(s, "dueDate", default="")),
            "owner": str(_first_present(s, "owner", default="")),
        })

    # 规范化 M1-M4 渠道层级（兼容 channel.py 的 initialLaunchUnits / appointmentSkus 与旧别名 spotUnits / appointmentCount）
    raw_tiers = channel_plan.get("tiers") or channel_plan.get("graded") or merged.get("channels") or {}
    normalized_tiers: dict[str, dict] = {}
    if isinstance(raw_tiers, dict):
        for tier_code, info in raw_tiers.items():
            if not isinstance(info, dict):
                continue
            tier_skus = list(info.get("skus") or [])
            appt_skus = list(info.get("appointmentSkus") or [])
            appt_cnt = info.get("appointmentCount")
            if appt_cnt is None or appt_cnt == "":
                appt_cnt = len(appt_skus)
            init_units = _first_present(info, "initialLaunchUnits", "spotUnits", default=0)
            net_prod = _first_present(info, "netProductionUnits", "netProduction", default=0)
            res_units = _first_present(info, "reserveUnits", "reserve", default=0)
            uniq_cnt = info.get("uniqueSkuCount")
            if uniq_cnt is None or uniq_cnt == "":
                uniq_cnt = len(tier_skus)
            normalized_tiers[str(tier_code)] = {
                "channelTier": str(tier_code),
                "label": str(_first_present(info, "label", "positioning", default="")),
                "skus": tier_skus,
                "spotSkus": list(info.get("spotSkus") or []),
                "appointmentSkus": appt_skus,
                "uniqueSkuCount": int(uniq_cnt),
                "initialLaunchUnits": _to_json_scalar(init_units),
                "spotUnits": _to_json_scalar(init_units),
                "appointmentCount": int(appt_cnt),
                "reserveUnits": _to_json_scalar(res_units),
                "netProductionUnits": _to_json_scalar(net_prod),
                "pricingMode": str(_first_present(info, "pricingMode", default="")),
                "investment": _to_json_scalar(info.get("investment", 0)),
                "roleCounts": dict(info.get("roleCounts") or {}),
            }

    # 规范化配货明细（兼容显式 allocations、channel.py tiers 与 firstBatch stores）
    raw_allocs = channel_plan.get("allocations") or merged.get("allocations") or []
    normalized_allocs: list[dict] = []
    if isinstance(raw_allocs, list) and raw_allocs:
        for row in raw_allocs:
            if not isinstance(row, dict):
                continue
            tier = str(_first_present(row, "tier", "channelTier", default=""))
            sku = str(_first_present(row, "sku", "skuCode", default=""))
            mode = str(_first_present(row, "mode", default="sale"))
            stores = _first_present(row, "stores", default="")
            per_store = _first_present(row, "perStore", "perStoreQty", default="")
            reserve = _first_present(row, "reserve", "reserveQty", default=0)
            net_prod = _first_present(row, "netProduction", "netProductionUnits", default="")
            if net_prod == "" and isinstance(stores, int) and isinstance(per_store, int):
                net_prod = 0 if mode == "appointment" else max(
                    0, stores * per_store + int(reserve or 0) - int(row.get("availableStock") or 0) - int(row.get("inboundQty") or 0)
                )
            normalized_allocs.append({
                "tier": tier,
                "sku": sku,
                "mode": mode,
                "stores": stores,
                "perStore": per_store,
                "reserve": reserve,
                "netProduction": net_prod,
            })
    elif normalized_tiers:
        for t_code, t_info in normalized_tiers.items():
            for s_code in t_info["skus"]:
                is_appt = s_code in t_info["appointmentSkus"]
                normalized_allocs.append({
                    "tier": t_code,
                    "sku": s_code,
                    "mode": "appointment" if is_appt else "sale",
                    "stores": "",
                    "perStore": "",
                    "reserve": 0 if is_appt else t_info["reserveUnits"],
                    "netProduction": 0 if is_appt else t_info["netProductionUnits"],
                })

    # 汇总款数口径与共用/专供分布
    sku_tiers_map: dict[str, list[str]] = {}
    for t_code, t_info in normalized_tiers.items():
        for s_code in t_info["skus"]:
            sku_tiers_map.setdefault(s_code, []).append(t_code)
    shared_skus = channel_plan.get("sharedSkus") or {k: v for k, v in sku_tiers_map.items() if len(v) > 1}
    exclusive_skus = {k: v[0] for k, v in sku_tiers_map.items() if len(v) == 1}
    series_unique_cnt = int(
        channel_plan.get("seriesUniqueSkuCount")
        or len(normalized_skus)
        or len(sku_tiers_map)
    )
    channel_sku_sum = int(
        channel_plan.get("channelSkuSum")
        or sum(t["uniqueSkuCount"] for t in normalized_tiers.values())
    )
    appointment_skus = list(
        channel_plan.get("appointmentSkus")
        or sorted({s for t in normalized_tiers.values() for s in t["appointmentSkus"]})
    )

    # 三方合作与四层数量口径兼容
    coop_raw = merged.get("cooperation") or raw.get("cooperation") or {}
    if not isinstance(coop_raw, dict):
        coop_raw = {}
    bottom_up = merged.get("bottomUpSales") or channel_plan.get("bottomUpSales") or coop_raw.get("bottomUpSales")
    volume_layers = merged.get("volumeLayers") or channel_plan.get("volumeLayers") or coop_raw.get("volumeLayers") or {}

    sales_forecast = list(merged.get("salesForecast") or [])
    if not sales_forecast and (volume_layers or bottom_up):
        vl = volume_layers if isinstance(volume_layers, dict) else {}
        bu = bottom_up if isinstance(bottom_up, dict) else {}
        sales_forecast = [{
            "wave": "首发/基准周期",
            "tier": ",".join(normalized_tiers.keys()) if normalized_tiers else "全渠道",
            "factoryShipments": vl.get("factoryShipments", "未知"),
            "channelPurchases": vl.get("channelPurchases", "未知"),
            "storeAllocation": vl.get("storeAllocation", bu.get("recommendedStoreAllocation", "未知")),
            "consumerRetailSales": vl.get("consumerRetailSales", bu.get("consumerRetailSales", "未知")),
            "forecastRevenueCny": _to_json_scalar(bu.get("impliedHorizonRetailRevenue", "")),
            "bepUnits": "",
        }]

    coop_summary = None
    if coop_raw:
        fac_side = coop_raw.get("factorySide") or coop_raw.get("factoryEconomics")
        ch_side = coop_raw.get("channelSide") or coop_raw.get("channelEconomics")
        our_side = coop_raw.get("ourSide")
        settlement = coop_raw.get("settlement") or coop_raw.get("pieceSettlement")
        coop_summary = _to_json_scalar({
            "feasible": coop_raw.get("feasible"),
            "verdict": coop_raw.get("verdict"),
            "quoteStatus": coop_raw.get("quoteStatus"),
            "factorySide": fac_side,
            "channelSide": ch_side,
            "ourSide": our_side,
            "settlement": settlement,
            "reverseQuote": coop_raw.get("reverseQuote"),
        })

    snapshot = {
        "schema": "jewelry-planning-ssot-v1",
        "seriesName": str(_first_present(merged, "seriesName", default="")),
        "seriesUniqueSkuCount": series_unique_cnt,
        "channelSkuSum": channel_sku_sum,
        "sharedSkus": _to_json_scalar(shared_skus),
        "exclusiveSkus": _to_json_scalar(exclusive_skus),
        "appointmentSkus": appointment_skus,
        "tiers": _to_json_scalar(normalized_tiers),
        "allocations": _to_json_scalar(normalized_allocs),
        "skus": _to_json_scalar(normalized_skus),
        "bottomUpSales": _to_json_scalar(bottom_up),
        "volumeLayers": _to_json_scalar(volume_layers),
        "salesForecast": _to_json_scalar(sales_forecast),
        "launchPlan": _to_json_scalar(list(merged.get("launchPlan") or [])),
        "cooperationSummary": coop_summary,
    }
    snapshot["sourceHash"] = digest(snapshot)
    return snapshot
