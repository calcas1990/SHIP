"""柜位版本独立评分、渠道冲突、跨柜资源、单店底向上销量推算与补货。"""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from itertools import combinations
from .common import (
    TIERS,
    V3_OPERATING_ROLES,
    V3_PLANNING_SHEETS,
    V3_PRODUCT_ATTRIBUTES,
    axis,
    count,
    data,
    digest,
    distinct,
    need,
    number,
    positive,
    required,
)

WEIGHTS = dict(demand=25,difference=20,contribution=25,supply=15,cabinet=15)
ROLES = ("couture","image","volume","traffic")
LEGACY_TO_OPERATING_ROLE = {"couture": "主推款", "image": "主推款", "volume": "辅助款", "traffic": "促销款"}
BOTTOM_UP_REQUIRED_FACTORS = (
    "storeCount",
    "countersPerStore",
    "seriesCount",
    "seriesSalesShare",
    "avgOrderValue",
    "sellThroughRate",
    "replenishmentCycleDays",
)


def derive_bottom_up_sales(spec: dict) -> dict:
    """从单店实际经营能力底向上推算可承接销量，严禁自上而下拍脑袋预设总销量。
    必填因子：storeCount / countersPerStore / seriesCount / seriesSalesShare /
    avgOrderValue / sellThroughRate / replenishmentCycleDays。
    """
    need(isinstance(spec, dict), "storeCapacity 必须为对象")
    need(
        not spec.get("topDownPresetVolume") and not spec.get("arbitraryTotalVolume"),
        "严禁自上而下拍脑袋预设总销量，须从单店实际经营能力底向上推算",
    )
    for k in BOTTOM_UP_REQUIRED_FACTORS:
        need(k in spec and spec[k] is not None, f"单店底向上推算缺少必填因子：{k}")

    store_count = count(spec["storeCount"], 1)
    counters_per_store = count(spec["countersPerStore"], 1)
    series_count = count(spec["seriesCount"], 1)
    series_sales_share = positive(spec["seriesSalesShare"])
    need(series_sales_share <= D(1), "单系列销售占比 seriesSalesShare 须在 (0, 1] 之间")
    need(
        series_count == 1 or series_sales_share < D(1),
        f"多系列门店（seriesCount={series_count}）中单系列销售占比 seriesSalesShare 必须小于 1",
    )
    avg_order_value = positive(spec["avgOrderValue"])
    sell_through_rate = positive(spec["sellThroughRate"])
    need(sell_through_rate <= D(1), "动销率 sellThroughRate 须在 (0, 1] 之间")
    replenishment_cycle_days = count(spec["replenishmentCycleDays"], 1)

    equal_share = (D(1) / D(series_count)).quantize(D("0.0001"), rounding=ROUND_HALF_UP)
    share_to_equal_ratio = (series_sales_share / (D(1) / D(series_count))).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    warnings: list[str] = []
    if series_count >= 2 and series_sales_share > min(D("0.50"), (D(1) / D(series_count)) * D(2)):
        warnings.append(
            f"[SERIES_SHARE_AGGRESSIVE_WARN] 单系列销售占比 {series_sales_share} 显著高于店均系列参考 {equal_share}"
            f"（seriesCount={series_count}，为均值 {share_to_equal_ratio} 倍），须附同柜历史实销依据"
        )

    horizon_days = count(spec["horizonDays"], 1) if spec.get("horizonDays") is not None else count(spec.get("horizonMonths", 1), 1) * 30
    cycles = D(horizon_days) / D(replenishment_cycle_days)
    months = D(horizon_days) / D(30)

    has_counter_rev = spec.get("monthlyCounterRevenue") is not None
    has_store_rev = spec.get("monthlyStoreRevenue") is not None
    has_display_units = spec.get("perStoreDisplayUnits") is not None
    need(
        has_counter_rev or has_store_rev or has_display_units,
        "单店底向上推算须提供 monthlyCounterRevenue、monthlyStoreRevenue 或 perStoreDisplayUnits 至少一项经营基数",
    )

    per_store_monthly_rev = None
    demand_units_per_store_horizon = None
    if has_store_rev:
        per_store_monthly_rev = positive(spec["monthlyStoreRevenue"])
    elif has_counter_rev:
        per_store_monthly_rev = positive(spec["monthlyCounterRevenue"]) * D(counters_per_store)

    if per_store_monthly_rev is not None:
        series_monthly_rev_per_store = per_store_monthly_rev * series_sales_share
        demand_units_per_store_horizon = (series_monthly_rev_per_store / avg_order_value) * months

    display_cap_units_per_store_horizon = None
    per_store_display_units = None
    if has_display_units:
        per_store_display_units = count(spec["perStoreDisplayUnits"], 1)
        display_cap_units_per_store_horizon = D(per_store_display_units) * sell_through_rate * cycles

    # 营业额口径已为门店实际成交折算件数，严禁重复乘 sellThroughRate；动销率仅用于陈列上限与铺货反推
    if demand_units_per_store_horizon is not None and display_cap_units_per_store_horizon is not None:
        per_store_horizon_real = min(demand_units_per_store_horizon, display_cap_units_per_store_horizon)
    elif demand_units_per_store_horizon is not None:
        per_store_horizon_real = demand_units_per_store_horizon
    else:
        per_store_horizon_real = display_cap_units_per_store_horizon

    total_consumer_sales = int((per_store_horizon_real * D(store_count)).to_integral_value(rounding=ROUND_FLOOR))
    per_store_monthly_units = (per_store_horizon_real / months).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    total_monthly_units = (D(total_consumer_sales) / months).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    if per_store_display_units is not None:
        rec_store_allocation = per_store_display_units * store_count
    else:
        eff_cycles = max(D(1), cycles)
        per_store_alloc = int((per_store_horizon_real / eff_cycles / sell_through_rate).to_integral_value(rounding=ROUND_CEILING)) if per_store_horizon_real > 0 else 0
        rec_store_allocation = per_store_alloc * store_count

    implied_horizon_rev = (D(total_consumer_sales) * avg_order_value).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    return {
        "method": "bottom_up_store_capacity",
        "topDownPresetBlocked": True,
        "horizonDays": horizon_days,
        "replenishmentCycles": cycles.quantize(D("0.01"), rounding=ROUND_HALF_UP),
        "factors": {
            "storeCount": store_count,
            "countersPerStore": counters_per_store,
            "seriesCount": series_count,
            "seriesSalesShare": series_sales_share,
            "avgOrderValue": avg_order_value,
            "sellThroughRate": sell_through_rate,
            "replenishmentCycleDays": replenishment_cycle_days,
            "equalSeriesShareReference": equal_share,
            "shareToEqualRatio": share_to_equal_ratio,
        },
        "warnings": warnings,
        "perStoreMonthlyUnits": per_store_monthly_units,
        "totalMonthlyConsumerUnits": total_monthly_units,
        "consumerRetailSales": total_consumer_sales,
        "recommendedStoreAllocation": rec_store_allocation,
        "impliedHorizonRetailRevenue": implied_horizon_rev,
    }


def mismatch(c):
    tier=c["channelTier"]
    sku=c["variants"]
    trans=c.get("transactions",[])
    conflicts=[
        tier=="CT-M1" and any(i.get("solidClaim") and i.get("construction") in ("hollow","electroform") for i in sku),
        tier=="CT-M4" and all(number(i["price"])>number(c["budget"]) and i.get("status")!="appointment" for i in sku),
        any(i.get("exclusive") and i.get("otherBom")==i["bom"] for i in sku),
        any(i.get("clearance") and i.get("limited")=="permanent" for i in sku),
        any(t.get("action") in ("fine","priceFloor") and t.get("source")=="screenshot" for t in trans),
        any(t.get("type") in ("repair","transfer","loan") and t.get("sale") for t in trans),
        any(t.get("type") in ("queue","favorite","event") and t.get("forecast") for t in trans),
        any(i.get("compareUnit",i["unit"])!=i["unit"] for i in sku),
        any(len({i["pricing"] for i in sku if i["area"]==j["area"]})>1 for j in sku),
        any(i.get("exchange") and not (i.get("exchangeScope") and "exchangeFee" in i and i.get("limits")) for i in sku),
        any(i.get("mediaBom",i["bom"])!=i["bom"] or i.get("mediaParts",i.get("parts"))!=i.get("parts") for i in sku),
        any("eye" in i and positive(i["eye"])<=positive(i["tail"]) for i in sku),
        any(i.get("strengthClaim") and not i.get("benchRef") for i in sku),
        any(number(i["net"],None)-number(i["box"])-number(i["freight"])<0 for i in sku),
        any(t.get("type")=="loan" and t.get("pickup") for t in trans),
        not count(c["minSlots"])<=count(c["slots"],1)<=count(c["maxSlots"],1),
        any(len(t.get("vouchers",[]))!=len(set(t.get("vouchers",[]))) for t in trans)
        or any(min(number(v,None) for v in i["stress"])<number(i.get("floor",0),None) for i in sku),
        tier not in TIERS
    ]
    for bad,rule in zip(conflicts,data("checks/channel")):
        need(not bad,rule["id"]+" "+rule["rework"])


def mix(c,tier):
    eligible={}
    stock=0
    funds=hours=D(0)
    orders={}
    for i in c["variants"]:
        required(i,"sku role status bom pricing unit area")
        need(i["role"] in ROLES and i["pricing"] in ("gram","piece"),"B03 主角色或报价")
        need(len(i["stress"])==3,"CT-17 缺压力档")
        if i["status"]!="sale" and not (i["status"]=="order" and i.get("delivery") and i.get("capacityRef")):
            continue
        key=i["sku"]
        if key in eligible:
            need(i==eligible[key],"同一货号多版或多角色")
            continue
        eligible[key]=i
        q=i["inventory"]
        demand=sum(count(q[k]) for k in ("retained","safety","protected","quarantine"))
        supply=count(q["unlocked"])+count(q["inbound"])
        moq=count(q["moq"],1)
        order=(max(0,demand-supply)+moq-1)//moq*moq
        orders[key]=order
        stock+=supply+order
        funds+=(supply+order)*number(i["cost"])
        hours+=order*number(i["hours"])
    need(eligible,"无合格可售或可接订 SKU")
    n=len(eligible)
    roles=[sum(i["role"]==role for i in eligible.values()) for role in ROLES]
    ratios=[int(s.strip(" %")) for s in tier["mix"].split("/")]
    targets=[n*r//100 for r in ratios]
    for j in sorted(range(4),key=lambda j:-(n*ratios[j]%100))[:n-sum(targets)]:
        targets[j]+=1
    return dict(width=n,roles=roles,targets=targets,delta=[v-t for v,t in zip(roles,targets)],
                orders=orders,units=stock,funds=funds,hours=hours,
                feasible=stock<=c["slots"] and funds<=number(c["capital"]) and hours<=number(c["hours"]))


def classify(observations):
    axes=("catchment","neighbours","position","purchase")
    need(set(observations)<=set(axes),"未知判档轴")
    votes={}
    refs=set()
    for name,record in observations.items():
        if record is None:
            continue
        need(record.get("tier") in TIERS and record.get("ref") and record["ref"] not in refs,"需独立柜位证据")
        need(count(record["sample"],1)>count(record.get("immature",0)),"未成熟观察")
        votes[name]=record["tier"]
        refs.add(record["ref"])
    ranked={k:list(votes.values()).count(k) for k in TIERS}
    leader=next((k for k,v in ranked.items() if v>=3 and votes.get("purchase")==votes.get("position")==k),None)
    return dict(tier=leader,candidates=[k for k,n in ranked.items() if n],votes=ranked,
                action="bind" if leader else "split" if list(ranked.values()).count(2)==2 else "supplement")


def plan_series_allocation(x):
    """M1-M4 产品规划总表（8工作表）与配货去重计算：
    - 系列总款数按唯一款号去重；每级渠道按入选款号去重，四级之和允许大于系列总款数；
    - 经营角色统一用 主推款/辅助款/促销款（高定/形象/走量/引流仅作产品属性）；
    - 单列预约款不虚增现货；专供款不得跨渠道混铺；
    - 首批净生产需求 = max(0, 首铺 + 独立备货 - 可用库存 - 可按时到货数量)。
    """
    products = x.get("products") or []
    allocations = x.get("allocations") or []
    need(products and allocations, "产品规划与渠道配货不能为空")
    catalog = {}
    for p in products:
        required(p, "sku name category unitCost retailPrice")
        sku = str(p["sku"]).strip()
        need(sku not in catalog, "产品规划存在重复款号：" + sku)
        op_role = p.get("operatingRole") or LEGACY_TO_OPERATING_ROLE.get(p.get("role", ""), "")
        need(op_role in V3_OPERATING_ROLES, f"款号 {sku} 经营角色须为主推款/辅助款/促销款")
        attr = p.get("productAttribute")
        if attr is not None:
            need(attr in V3_PRODUCT_ATTRIBUTES, f"款号 {sku} 产品属性无效：{attr}")
        if p.get("exclusiveTier") is not None:
            need(p["exclusiveTier"] in TIERS, f"款号 {sku} 专供层级须为 CT-M1..CT-M4")
        catalog[sku] = dict(p, sku=sku, operatingRole=op_role)

    tier_rows = {}
    seen_channel_sku = set()
    appointment_skus = set()
    shared_sku_tiers = {}
    for row in allocations:
        required(row, "sku mode stores perStoreQty")
        tier = row.get("channelTier") or row.get("tier")
        need(tier in TIERS, "未知渠道层级（须为 CT-M1..CT-M4）：" + str(tier))
        sku = str(row["sku"]).strip()
        need(sku in catalog, "配货引用未知款号：" + sku)
        prod = catalog[sku]
        exclusive_tier = prod.get("exclusiveTier")
        if exclusive_tier:
            need(exclusive_tier == tier, f"CT-03 专供款 {sku} 仅限 {exclusive_tier}，禁止混铺至 {tier}")
        pair_key = (tier, sku)
        need(pair_key not in seen_channel_sku, f"渠道 {tier} 重复登记款号 {sku}")
        seen_channel_sku.add(pair_key)
        shared_sku_tiers.setdefault(sku, []).append(tier)

        role = row.get("operatingRole") or prod["operatingRole"]
        need(role in V3_OPERATING_ROLES, f"渠道 {tier} 款号 {sku} 角色须为主推款/辅助款/促销款")
        mode = row["mode"]
        need(mode in ("sale", "appointment"), "渠道上柜模式须为 sale 或 appointment")
        stores = count(row["stores"])
        per_store = count(row["perStoreQty"])
        reserve_qty = count(row.get("reserveQty", 0))
        available_stock = count(row.get("availableStock", 0))
        inbound_qty = count(row.get("inboundQty", 0))
        moq = count(row.get("moq", 1), 1)
        initial_launch = 0 if mode == "appointment" else stores * per_store
        if mode == "appointment":
            appointment_skus.add(sku)
            net_production = 0
        else:
            raw_net = max(0, initial_launch + reserve_qty - available_stock - inbound_qty)
            net_production = ((raw_net + moq - 1) // moq * moq) if raw_net > 0 else 0
        unit_cost = number(prod["unitCost"])
        invest = unit_cost * (initial_launch + reserve_qty)

        bucket = tier_rows.setdefault(tier, {
            "channelTier": tier,
            "skus": [],
            "spotSkus": [],
            "appointmentSkus": [],
            "roleCounts": {r: 0 for r in V3_OPERATING_ROLES},
            "priceBandCounts": {},
            "initialLaunchUnits": 0,
            "reserveUnits": 0,
            "netProductionUnits": 0,
            "investment": D(0),
            "packagingIds": [],
            "materialIds": [],
        })
        bucket["skus"].append(sku)
        if mode == "appointment":
            bucket["appointmentSkus"].append(sku)
        else:
            bucket["spotSkus"].append(sku)
        bucket["roleCounts"][role] += 1
        band = str(row.get("priceBand") or prod.get("priceBand") or "未分档")
        bucket["priceBandCounts"][band] = bucket["priceBandCounts"].get(band, 0) + 1
        bucket["initialLaunchUnits"] += initial_launch
        bucket["reserveUnits"] += reserve_qty if mode == "sale" else 0
        bucket["netProductionUnits"] += net_production
        bucket["investment"] += invest
        if row.get("packagingId") and row["packagingId"] not in bucket["packagingIds"]:
            bucket["packagingIds"].append(row["packagingId"])
        for mid in row.get("materialIds", []):
            if mid not in bucket["materialIds"]:
                bucket["materialIds"].append(mid)

    channel_sku_sum = sum(len(b["skus"]) for b in tier_rows.values())
    shared_skus = {sku: tiers for sku, tiers in shared_sku_tiers.items() if len(tiers) > 1}

    # 三口径分离（全系铺满 / 首批试销 / 增补货）与逐店逐款交集首批投入（按承担方归集）
    first_batch_skus = set(str(s).strip() for s in (x.get("firstBatchSkus") or []) if str(s).strip())
    stores_spec = x.get("stores") or []
    replenishment_spec = x.get("replenishment") or []
    first_batch_units = 0
    first_batch_by_bearer = {"channel": D(0), "factory": D(0)}
    first_batch_store_rows = []
    if stores_spec:
        for st in stores_spec:
            st_id = str(st.get("storeId") or st.get("id") or "STORE").strip()
            tier = st.get("channelTier") or st.get("tier")
            need(tier in TIERS, f"门店 {st_id} 渠道层级无效：{tier}")
            bearer_mode = str(st.get("procurementMode") or x.get("procurementMode") or "buyout")
            need(bearer_mode in ("buyout", "consignment"), f"门店 {st_id} 采购模式须为 buyout 或 consignment")
            bearer = "channel" if bearer_mode == "buyout" else "factory"
            eligible_skus = [str(s).strip() for s in (st.get("eligibleSkus") or []) if str(s).strip()]
            qty_map = st.get("perSkuQty") or {}
            selected = [s for s in eligible_skus if (not first_batch_skus or s in first_batch_skus)]
            st_units = 0
            st_cap = D(0)
            for s in selected:
                need(s in catalog, f"门店 {st_id} 引用未知款号：{s}")
                excl = catalog[s].get("exclusiveTier")
                if excl:
                    need(excl == tier, f"CT-03 专供款 {s} 仅限 {excl}，禁止混铺至门店 {st_id}({tier})")
                q = count(qty_map.get(s, st.get("defaultPerSkuQty", 1)), 0)
                st_units += q
                unit_cap = number(st.get("bearerUnitCost", {}).get(s, catalog[s]["unitCost"]))
                st_cap += unit_cap * D(q)
            first_batch_units += st_units
            first_batch_by_bearer[bearer] += st_cap
            first_batch_store_rows.append({
                "storeId": st_id,
                "channelTier": tier,
                "procurementMode": bearer_mode,
                "capitalBearer": bearer,
                "matchedSkus": selected,
                "firstBatchUnits": st_units,
                "firstBatchCapital": st_cap,
            })

    one_time_outlay = {
        "props": number((x.get("oneTimeOutlay") or {}).get("props", 0)),
        "molds": number((x.get("oneTimeOutlay") or {}).get("molds", 0)),
        "promotion": number((x.get("oneTimeOutlay") or {}).get("promotion", 0)),
    }
    replenishment_rows = []
    replenishment_net_prod = 0
    for rep in replenishment_spec:
        sku = str(rep["sku"]).strip()
        need(sku in catalog, f"补货引用未知款号：{sku}")
        demand = count(rep.get("demandQty", 0), 0)
        avail = count(rep.get("availableStock", 0), 0)
        inbound = count(rep.get("validInbound", 0), 0)
        safety = count(rep.get("safetyBuffer", 0), 0)
        moq = count(rep.get("moq", 1), 1)
        raw_net = max(0, demand + safety - avail - inbound)
        net_prod = ((raw_net + moq - 1) // moq * moq) if raw_net > 0 else 0
        replenishment_net_prod += net_prod
        replenishment_rows.append({
            "sku": sku,
            "demandQty": demand,
            "safetyBuffer": safety,
            "availableStock": avail,
            "validInbound": inbound,
            "moq": moq,
            "netProductionDemand": net_prod,
        })

    scopes_summary = {
        "fullAssortment": {
            "uniqueSkuCount": len(catalog),
            "channelSkuSum": channel_sku_sum,
            "totalInitialLaunchUnits": sum(b["initialLaunchUnits"] for b in tier_rows.values()),
            "totalNetProductionUnits": sum(b["netProductionUnits"] for b in tier_rows.values()),
            "totalInvestment": sum((b["investment"] for b in tier_rows.values()), D(0)),
        },
        "firstBatch": {
            "skuCount": len(first_batch_skus) if first_batch_skus else len(catalog),
            "firstBatchUnits": first_batch_units,
            "capitalByBearer": first_batch_by_bearer,
            "oneTimeOutlay": one_time_outlay,
            "stores": first_batch_store_rows,
        },
        "replenishment": {
            "totalNetProductionDemand": replenishment_net_prod,
            "items": replenishment_rows,
        },
    }

    bottom_up = derive_bottom_up_sales(x["storeCapacity"]) if isinstance(x.get("storeCapacity"), dict) else None
    full_initial_alloc = scopes_summary["fullAssortment"]["totalInitialLaunchUnits"]
    full_net_prod = scopes_summary["fullAssortment"]["totalNetProductionUnits"]
    raw_layers = x.get("volumeLayers") if isinstance(x.get("volumeLayers"), dict) else {}
    need(
        not raw_layers.get("equateVolumeLayers") and not raw_layers.get("treatShipmentsAsRetailSales"),
        "严禁混用或等同工厂出货量、渠道采购量、门店铺货量与消费者实际购买量",
    )
    volume_layers = {
        "factoryShipments": count(raw_layers["factoryShipments"], 0) if raw_layers.get("factoryShipments") is not None else full_net_prod,
        "channelPurchases": count(raw_layers["channelPurchases"], 0) if raw_layers.get("channelPurchases") is not None else (first_batch_units if first_batch_units > 0 else "unknown"),
        "storeAllocation": count(raw_layers["storeAllocation"], 0) if raw_layers.get("storeAllocation") is not None else full_initial_alloc,
        "consumerRetailSales": (
            count(raw_layers["consumerRetailSales"], 0)
            if raw_layers.get("consumerRetailSales") is not None
            else (bottom_up["consumerRetailSales"] if bottom_up is not None else "unknown")
        ),
        "layersStrictlySeparated": True,
    }

    return {
        "workbook": "05-产品规划/最终结果/产品规划总表.xlsx",
        "sheets": list(V3_PLANNING_SHEETS),
        "seriesUniqueSkuCount": len(catalog),
        "channelSkuSum": channel_sku_sum,
        "sharedSkus": shared_skus,
        "appointmentSkus": sorted(appointment_skus),
        "tiers": tier_rows,
        "scopes": scopes_summary,
        "bottomUpSales": bottom_up,
        "volumeLayers": volume_layers,
        "uncoveredTiers": [t for t in TIERS if t not in tier_rows],
        "referenceOnlyPricing": True,
        "binding": digest({"products": catalog, "tiers": tier_rows, "scopes": scopes_summary, "volumeLayers": volume_layers}),
    }


def diagnose(x):
    if "products" in x and "allocations" in x:
        return plan_series_allocation(x)
    axis(x)
    tiers=data("tiers")
    if "observations" in x:
        required(x,"outlet zone wave")
        return dict(classify(x["observations"]),key=[x[k] for k in ("outlet","zone","wave")],evidence=digest(x))
    counters=required(x,"counters capital hours")["counters"]
    distinct((c["outlet"],c["zone"],c["wave"],c["series"],c["rev"]) for c in counters)
    weights=x.get("weights",WEIGHTS)
    need(weights.keys()==WEIGHTS.keys() and sum(positive(v) for v in weights.values())==100,"评分权重")
    seen,leases,rows,viable={},[],[],[]
    for c in counters:
        required(c,"channelTier grades role variants tierEvidence budget")
        k=c["channelTier"]
        mismatch(c)
        profile=classify(c["observations"])
        need(profile["tier"]==k,"柜位判级未定或与实证冲突")
        for i in c["variants"]:
            for old in seen.get(i["bom"],[]):
                need(not (i.get("exclusive") or old.get("exclusive")) or i["sku"]==old["sku"] and k==old["tier"],"CT-03 跨柜同物专供")
                need(not (i.get("limited")=="permanent" and old.get("clearance") or old.get("limited")=="permanent" and i.get("clearance")),"CT-04 限量冲突")
            seen.setdefault(i["bom"],[]).append(dict(i,tier=k))
            if i.get("pickup"):
                a,b=i["window"]
                need(a<b and not any(code==i["serial"] and a<end and b>start for code,start,end in leases),"CT-15 实物重复承诺")
                leases.append((i["serial"],a,b))
        lo=high=D(0)
        unknown=[]
        for name,w in weights.items():
            grade=c["grades"].get(name)
            if grade is None:
                high+=number(w)
                unknown.append(name)
                continue
            required(grade,"score ref")
            value=count(grade["score"])
            need(value<=2 and (value<2 or grade["ref"] in c["tierEvidence"]),"判档缺本柜证据")
            lo+=number(w)*value/2
            high+=number(w)*value/2
        width=mix(c,tiers[k])
        benefit=number(c["increment"],None)-number(c["expansion"])
        state="supplement" if unknown or 60<=lo<80 else "exit" if lo<60 else "qualify"
        if not width["feasible"] or benefit<=0 or not c.get("serviceRef") or not c.get("securityRef"):
            state="hold"
        row=dict(key=[c[f] for f in ("outlet","zone","wave","series","rev")],tier=k,low=lo,high=high,
                 gaps=unknown,config=tiers[k],risk="CT-01…18",sku=width,state=state,
                 benefit=benefit,role=c["role"],evidence=digest(c),basis="预算窗待本柜实盘校准",
                 diagnosis=profile,checks=[v["id"] for v in data("checks/channel")],
                 handoff=dict(A=profile,B=width,C=tiers[k]["process"],D=tiers[k]["verify"],
                              E=[tiers[k]["box"],tiers[k]["display"]],F=tiers[k]["campaign"],
                              G=[tiers[k]["ask"],tiers[k]["feedback"]],XDeck=dict(tier=k,source=digest(c))))
        rows.append(row)
        if state=="qualify":
            viable.append(row)
    best=()
    for n in range(1,min(4,len(viable))+1):
        for group in combinations(viable,n):
            codes={r["tier"] for r in group}
            if len(codes)!=n or len({r["role"] for r in group})!=n:
                continue
            if max(map(TIERS.index,codes))-min(map(TIERS.index,codes))>=2 and not x.get("crossShopRef"):
                continue
            if sum(r["sku"]["hours"] for r in group)>number(x["hours"]) or sum(r["sku"]["funds"] for r in group)>number(x["capital"]):
                continue
            if sum(r["benefit"] for r in group)>sum(r["benefit"] for r in best):
                best=group
    return dict(selection=["pause","single","dual","segmented","all"][len(best)],selected=[r["key"] for r in best],
                rows=rows,route=["B01","B03","B05","B07"],binding=digest(rows))
