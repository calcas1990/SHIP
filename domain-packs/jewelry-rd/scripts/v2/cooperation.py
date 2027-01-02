"""三方合作计件结算、投入回收反推、单款量价工程校核与受众披露过滤（单一真源计算引擎）。"""
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
import re
from .common import count, digest, need, number, positive, required

AUDIENCES = ("internal", "factory", "channel", "executor")
AUDIENCE_ALIASES = {
    "internal": "internal",
    "leadership": "internal",
    "内部": "internal",
    "内部领导": "internal",
    "factory": "factory",
    "工厂": "factory",
    "channel": "channel",
    "brand": "channel",
    "渠道": "channel",
    "品牌": "channel",
    "品牌或渠道": "channel",
    "executor": "executor",
    "执行人": "executor",
    "项目执行人": "executor",
}

NON_SALE_EVENT_TYPES = frozenset({"sample", "gift", "cancelled", "repair", "exchange"})
NON_RETAIL_MOVEMENT_TYPES = frozenset({"allocation", "transfer", "consignment_out", "stocking"})
QUOTE_STATUS_VERIFIED = "verified_factory_quote"
QUOTE_STATUS_ESTIMATED = "estimated_pending_verification"
PENDING_VERIFICATION_LABEL = "待核实"
LABOR_TIER_KEYS = ("productionCost", "exFactoryLabor", "retailLabor")

# 受众允许披露字段白名单（对外重组，而非就地脱敏）
AUDIENCE_ALLOWLIST = {
    "internal": None,  # 全字段可见
    "executor": None,  # 全字段可追溯
    "factory": {
        "seriesName", "scope", "audience", "skus", "designScope", "engineeringSpecs",
        "samplingTerms", "productionTerms", "factoryEconomics", "pieceSettlement",
        "sampleCalculation", "settlementTerms", "bilateralDisclosure", "pendingTerms",
        "nextSteps", "channelSummaryPublic",
    },
    "channel": {
        "seriesName", "scope", "audience", "skus", "targetCustomer", "merchandisingPlan",
        "firstBatchSelection", "retailPricing", "wholesaleSpace", "channelEconomics",
        "displaySupport", "promoDeliverables", "servicePackage", "bilateralDisclosure",
        "pendingTerms", "nextSteps",
    },
}

# 对外绝对禁止出现的内部敏感字段名与文本模式
EXTERNAL_FORBIDDEN_KEYS = frozenset({
    "internalFloorPrice", "ourProfit", "ourMargin", "ourFixedCost", "ourVariableCost",
    "ourTotalCost", "ourContribution", "ourNetCashflow", "ourPayback", "unreleasedChannels",
    "privateChannelList", "personalPhone", "personalEmail", "idCard", "wechatId",
    "personalAddress", "internalCost", "costFloor", "internalNotes",
})
FACTORY_FORBIDDEN_KEYS = EXTERNAL_FORBIDDEN_KEYS | frozenset({
    "channelUnauthorizedTerms", "channelServiceFeeInternal", "channelPrivateDiscount",
    "channelEconomicsInternal",
})
CHANNEL_FORBIDDEN_KEYS = EXTERNAL_FORBIDDEN_KEYS | frozenset({
    "factoryUnauthorizedTerms", "factoryUnitCostInternal", "factoryPieceFeeInternal",
    "factoryMarginInternal", "factoryEconomicsInternal", "factoryMoldCostInternal",
})

EXTERNAL_FORBIDDEN_TEXT_PATTERNS = (
    re.compile(r"内部底价|内部成本底线|我方利润|我方净利|我方毛利|我方固定成本|我方变动成本|未公开渠道名单"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),  # 手机号
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),  # 邮箱
)


def normalize_audience(raw: str | None) -> str:
    if raw is None or not str(raw).strip():
        return "internal"
    key = str(raw).strip().lower()
    if key in AUDIENCE_ALIASES:
        return AUDIENCE_ALIASES[key]
    raw_s = str(raw).strip()
    if raw_s in AUDIENCE_ALIASES:
        return AUDIENCE_ALIASES[raw_s]
    need(False, f"未知受众类型：{raw}（仅支持 internal / factory / channel / executor）")
    return "internal"


def _q2(val: D) -> D:
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _extract_range(val, field_name: str) -> tuple[D, D, D, bool]:
    """解析单值或 {low, mid, high} 区间估算，返回 (low, mid, high, is_range)。"""
    if val is None:
        return D(0), D(0), D(0), False
    if isinstance(val, dict):
        if any(k in val for k in ("low", "mid", "high")):
            lo = number(val.get("low", val.get("mid", 0)))
            hi = number(val.get("high", val.get("mid", lo)))
            md = number(val["mid"]) if val.get("mid") is not None else (lo + hi) / D(2)
            need(lo <= md <= hi, f"{field_name} 区间须满足 low <= mid <= high")
            return lo, md, hi, True
        # 支持特殊工艺附加费明细字典 {filigree: 30, enamel: 20}
        tot_lo = tot_md = tot_hi = D(0)
        is_rng = False
        for k, sub in val.items():
            slo, smd, shi, sr = _extract_range(sub, f"{field_name}.{k}")
            tot_lo += slo
            tot_md += smd
            tot_hi += shi
            is_rng = is_rng or sr
        return tot_lo, tot_md, tot_hi, is_rng
    if isinstance(val, list):
        tot_lo = tot_md = tot_hi = D(0)
        is_rng = False
        for idx, item in enumerate(val):
            raw_amt = item.get("amount", item.get("fee", 0)) if isinstance(item, dict) else item
            slo, smd, shi, sr = _extract_range(raw_amt, f"{field_name}[{idx}]")
            tot_lo += slo
            tot_md += smd
            tot_hi += shi
            is_rng = is_rng or sr
        return tot_lo, tot_md, tot_hi, is_rng
    v = number(val)
    return v, v, v, False


def _calc_labor_tier(tier_spec: dict | None, weight_g: D, tier_name: str) -> dict:
    """按公式联动计算单一层级的工费：按克(perGram)*克重 + 按件(perPiece) + 特殊工艺附加费(specialCraftSurcharge)。"""
    spec = tier_spec or {}
    need(isinstance(spec, dict), f"{tier_name} 必须为对象")
    pg_lo, pg_md, pg_hi, pg_r = _extract_range(spec.get("perGram", 0), f"{tier_name}.perGram")
    pp_lo, pp_md, pp_hi, pp_r = _extract_range(spec.get("perPiece", 0), f"{tier_name}.perPiece")
    sc_lo, sc_md, sc_hi, sc_r = _extract_range(spec.get("specialCraftSurcharge", 0), f"{tier_name}.specialCraftSurcharge")
    tot_lo = weight_g * pg_lo + pp_lo + sc_lo
    tot_md = weight_g * pg_md + pp_md + sc_md
    tot_hi = weight_g * pg_hi + pp_hi + sc_hi
    return {
        "perGram": {"low": _q2(pg_lo), "mid": _q2(pg_md), "high": _q2(pg_hi)},
        "perPiece": {"low": _q2(pp_lo), "mid": _q2(pp_md), "high": _q2(pp_hi)},
        "specialCraftSurcharge": {"low": _q2(sc_lo), "mid": _q2(sc_md), "high": _q2(sc_hi)},
        "total": {"low": _q2(tot_lo), "mid": _q2(tot_md), "high": _q2(tot_hi)},
        "midTotal": _q2(tot_md),
        "isRangeEstimate": pg_r or pp_r or sc_r,
    }


def evaluate_labor_structure(labor_spec: dict, weight_g: D) -> dict:
    """三层工费口径（生产成本 / 出厂工费 / 零售工费）与按克/按件/特艺附加费严格分离计算。
    - 优先复用真实有效工厂报价；无真实报价时记录水贝等产业带调研依据，并强制标注「待核实」。
    - 严禁将终端零售工费混入工厂生产成本或出厂工费。
    """
    need(isinstance(labor_spec, dict), "laborSpec 必须为对象")
    need(not labor_spec.get("mixRetailIntoFactory"), "严禁将终端零售工费混入工厂生产成本或出厂工费")
    basis = str(labor_spec.get("factoryCostBasis") or "production_cost").strip()
    need(basis != "retail_labor", "严禁以终端零售工费冒充工厂生产成本或出厂工费")

    prod = _calc_labor_tier(labor_spec.get("productionCost"), weight_g, "productionCost")
    ex_fac = _calc_labor_tier(labor_spec.get("exFactoryLabor"), weight_g, "exFactoryLabor")
    retail = _calc_labor_tier(labor_spec.get("retailLabor"), weight_g, "retailLabor")

    any_range = prod["isRangeEstimate"] or ex_fac["isRangeEstimate"] or retail["isRangeEstimate"]
    raw_status = str(labor_spec.get("quoteStatus") or "").strip()
    has_real_quote = bool(labor_spec.get("factoryQuoteRef") or labor_spec.get("realFactoryQuote"))
    if raw_status == QUOTE_STATUS_VERIFIED and has_real_quote and not any_range:
        quote_status = QUOTE_STATUS_VERIFIED
        pending = False
        label = "已核实工厂报价"
    else:
        # 缺乏真实报价或使用区间估算时，强制标「待核实」，绝不冒充实盘报价
        quote_status = QUOTE_STATUS_ESTIMATED
        pending = True
        label = PENDING_VERIFICATION_LABEL

    research = labor_spec.get("marketResearch") or {}
    research_record = {
        "market": str(research.get("market") or ("深圳水贝等珠宝产业带（待调研补充）" if pending else "项目真实工厂报价")),
        "craftCategory": str(research.get("craftCategory") or ""),
        "source": str(research.get("source") or labor_spec.get("factoryQuoteRef") or ""),
        "researchedAt": str(research.get("researchedAt") or research.get("date") or ""),
    }

    factory_processing_margin = _q2(ex_fac["midTotal"] - prod["midTotal"])
    channel_labor_markup = _q2(retail["midTotal"] - ex_fac["midTotal"])
    return {
        "weightG": weight_g.quantize(D("0.001"), rounding=ROUND_HALF_UP),
        "quoteStatus": quote_status,
        "pendingVerification": pending,
        "verificationLabel": label,
        "isFirmQuote": not pending,
        "marketResearch": research_record,
        "tiers": {
            "productionCost": prod,
            "exFactoryLabor": ex_fac,
            "retailLabor": retail,
        },
        "factoryProcessingMarginMid": factory_processing_margin,
        "channelLaborMarkupMid": channel_labor_markup,
        "tierSeparationEnforced": True,
    }


def _eval_marginal_tiers(billable_units: int, tiers: list[dict]) -> D:
    """按边际阶梯分段计费：每档格式 {upTo: int|None, rate: str|int}，upTo 按计费件数累计上限升序。"""
    if billable_units <= 0:
        return D(0)
    need(bool(tiers), "边际阶梯缺少档位定义")
    total = D(0)
    prev_cap = 0
    for idx, tier in enumerate(tiers):
        rate = number(tier["rate"])
        cap = tier.get("upTo")
        if cap is None:
            qty_in_tier = max(0, billable_units - prev_cap)
            total += D(qty_in_tier) * rate
            prev_cap = billable_units
            break
        cap_i = count(cap, prev_cap + 1)
        qty_in_tier = max(0, min(billable_units, cap_i) - prev_cap)
        total += D(qty_in_tier) * rate
        prev_cap = cap_i
        if billable_units <= cap_i:
            break
        if idx == len(tiers) - 1 and billable_units > cap_i:
            total += D(billable_units - cap_i) * rate
    return total


def _resolve_free_units(terms: dict) -> tuple[int, int]:
    """解析起收条件：支持 freeUnits (N) 或 startFromUnit (K，自动换算 N = K - 1)。"""
    has_n = "freeUnits" in terms and terms["freeUnits"] is not None
    has_k = "startFromUnit" in terms and terms["startFromUnit"] is not None
    if has_n and has_k:
        n_val = count(terms["freeUnits"], 0)
        k_val = count(terms["startFromUnit"], 1)
        need(n_val == k_val - 1, f"起收件数冲突：freeUnits={n_val} 与 startFromUnit={k_val} 不满足 N=K-1")
        return n_val, k_val
    if has_k:
        k_val = count(terms["startFromUnit"], 1)
        return k_val - 1, k_val
    n_val = count(terms.get("freeUnits", 0), 0)
    return n_val, n_val + 1


def compute_piece_settlement(spec: dict) -> dict:
    """三方计件结算统一算法：
    - Q = 合格唯一销售件数 - 关联原单的有效退货件数；
    - 计费件数 = max(0, Q - N)（第 K 件起收则 N = K - 1）；
    - 支持 uniform（统一单价）、per_sku（按订单行时间与稳定序号分配起收件）、marginal_tiers（边际阶梯）；
    - 本期应计变动 = F(Q_end) - F(Q_prev)，允许负调整（严禁截零）；
    - 退货防重扣、重复流水按 (source, orderId, lineId) 去重、超原单/缺归属单列异常；
    - 应收余额与实际到账分列。
    """
    terms = spec.get("terms") or spec
    sales_event = str(terms.get("salesEvent") or "retail_net")
    need(sales_event in ("retail_net", "factory_net_shipped", "custom"), f"未知销售事件口径：{sales_event}")
    pricing_mode = str(terms.get("pricingMode") or "uniform")
    need(pricing_mode in ("uniform", "per_sku", "marginal_tiers"), f"未知计费模式：{pricing_mode}")
    free_units, start_from = _resolve_free_units(terms)

    unit_rate = None
    sku_rates: dict[str, D] = {}
    tiers: list[dict] = []
    if pricing_mode == "uniform":
        if terms.get("unitRate") is not None:
            unit_rate = number(terms["unitRate"])
    elif pricing_mode == "per_sku":
        raw_rates = terms.get("skuRates") or {}
        need(bool(raw_rates), "分款单价模式缺少 skuRates")
        sku_rates = {str(k): number(v) for k, v in raw_rates.items()}
    else:
        tiers = list(terms.get("tiers") or [])
        need(bool(tiers), "边际阶梯模式缺少 tiers")

    opening_receivable = number(spec.get("openingReceivable", 0), None)
    anomalies: list[dict] = []
    seen_order_lines: set[tuple[str, str, str]] = set()
    seen_return_ids: set[str] = set()
    sale_line_qty: dict[str, int] = {}
    sale_line_returned: dict[str, int] = {}
    sale_line_sku: dict[str, str] = {}

    # 两种输入形态：1) periods[] 汇总/明细；2) orderLines[] 逐行流水
    periods_input = spec.get("periods")
    if periods_input is None and "orderLines" in spec:
        by_period: dict[str, list[dict]] = {}
        for row in spec["orderLines"]:
            p_key = str(row.get("period") or "P1")
            by_period.setdefault(p_key, []).append(row)
        periods_input = [{"period": k, "events": v} for k, v in by_period.items()]
    need(isinstance(periods_input, list) and len(periods_input) > 0, "结算输入缺少 periods 或 orderLines")

    cum_sales = 0
    cum_returns = 0
    prev_accrued = D(0)
    receivable = opening_receivable
    total_cash_received = D(0)
    total_adjustments = D(0)
    # 供 per_sku 模式按 (eventTime, stableSeq) 顺序追踪每件净售状态
    active_unit_queue: list[dict] = []  # [{"lineKey": str, "sku": str, "eventTime": str, "seq": int}]
    period_rows: list[dict] = []

    def _compute_cum_fee(q_net: int) -> D:
        if q_net <= free_units:
            return D(0)
        billable = q_net - free_units
        if pricing_mode == "uniform":
            return D(billable) * (unit_rate if unit_rate is not None else D(0))
        if pricing_mode == "marginal_tiers":
            return _eval_marginal_tiers(billable, tiers)
        # per_sku: 按订单行时间与稳定序号分配起收件（前 free_units 件免收，超出部分逐件按各自 SKU 费率计费）
        ordered = sorted(active_unit_queue, key=lambda u: (u["eventTime"], u["seq"]))
        billed_units = ordered[free_units:]
        total = D(0)
        for u in billed_units:
            sku = u["sku"]
            need(sku in sku_rates, f"分款计费缺少款号 {sku} 费率")
            total += sku_rates[sku]
        return total

    seq_counter = 0
    for p_idx, p in enumerate(periods_input, 1):
        p_name = str(p.get("period") or f"P{p_idx}")
        p_sales = 0
        p_returns = 0
        p_amount_adj = D(0)

        if "events" in p and isinstance(p["events"], list):
            for ev in p["events"]:
                ev_type = str(ev.get("type") or "sale")
                source = str(ev.get("source") or "default")
                order_id = str(ev.get("orderId") or "").strip()
                line_id = str(ev.get("lineId") or "1").strip()
                sku = str(ev.get("sku") or "DEFAULT").strip()
                qty = count(ev.get("qty", 0), 0)
                ev_time = str(ev.get("eventTime") or f"{p_idx:04d}-{seq_counter:06d}")

                if ev_type in NON_SALE_EVENT_TYPES:
                    continue
                if sales_event == "retail_net" and ev_type in NON_RETAIL_MOVEMENT_TYPES:
                    continue
                if ev_type == "partial_refund_no_return":
                    # 部分退款未退件：不扣件数，仅记录金额类调整
                    p_amount_adj += number(ev.get("feeAdjustment", 0), None)
                    continue

                if ev_type == "sale":
                    if not order_id:
                        anomalies.append({"period": p_name, "code": "MISSING_ORDER_ID", "event": ev})
                        continue
                    dedup_key = (source, order_id, line_id)
                    if dedup_key in seen_order_lines:
                        anomalies.append({"period": p_name, "code": "DUPLICATE_ORDER_LINE", "key": list(dedup_key)})
                        continue
                    seen_order_lines.add(dedup_key)
                    line_ref = f"{order_id}:{line_id}"
                    sale_line_qty[line_ref] = qty
                    sale_line_returned[line_ref] = 0
                    sale_line_sku[line_ref] = sku
                    p_sales += qty
                    for _ in range(qty):
                        seq_counter += 1
                        active_unit_queue.append({
                            "lineRef": line_ref,
                            "sku": sku,
                            "eventTime": ev_time,
                            "seq": count(ev.get("stableSeq", seq_counter), 0),
                        })
                elif ev_type == "return":
                    ret_id = str(ev.get("returnId") or f"{source}:{order_id}:{line_id}:{p_name}").strip()
                    if ret_id in seen_return_ids:
                        anomalies.append({"period": p_name, "code": "DUPLICATE_RETURN_BLOCKED", "returnId": ret_id})
                        continue
                    orig_ref = str(ev.get("refOrderLineId") or (f"{ev.get('originalOrderId','')}:{ev.get('originalLineId','1')}" if ev.get("originalOrderId") else "")).strip()
                    if not orig_ref or orig_ref not in sale_line_qty:
                        anomalies.append({"period": p_name, "code": "RETURN_MISSING_ORIGINAL_ORDER", "returnId": ret_id, "ref": orig_ref})
                        continue
                    already = sale_line_returned[orig_ref]
                    if already + qty > sale_line_qty[orig_ref]:
                        anomalies.append({
                            "period": p_name,
                            "code": "RETURN_EXCEEDS_ORIGINAL_QTY",
                            "returnId": ret_id,
                            "ref": orig_ref,
                            "originalQty": sale_line_qty[orig_ref],
                            "attemptedTotalReturn": already + qty,
                        })
                        continue
                    seen_return_ids.add(ret_id)
                    sale_line_returned[orig_ref] = already + qty
                    p_returns += qty
                    # 从 active_unit_queue 移除对应原单件（防重扣）
                    removed_n = 0
                    new_queue = []
                    for u in active_unit_queue:
                        if u["lineRef"] == orig_ref and removed_n < qty:
                            removed_n += 1
                            continue
                        new_queue.append(u)
                    active_unit_queue = new_queue
                else:
                    anomalies.append({"period": p_name, "code": "UNKNOWN_EVENT_TYPE", "type": ev_type})
        else:
            # 简化汇总期输入（如 sold / returned），仍按累计净售重算且校验退货不超累计售出
            p_sales = count(p.get("sold", 0), 0)
            p_returns = count(p.get("returned", 0), 0)
            if cum_returns + p_returns > cum_sales + p_sales:
                anomalies.append({
                    "period": p_name,
                    "code": "RETURN_EXCEEDS_CUMULATIVE_SALES",
                    "sold": p_sales,
                    "returned": p_returns,
                })
                p_returns = max(0, (cum_sales + p_sales) - cum_returns)

        cum_sales += p_sales
        cum_returns += p_returns
        q_net = cum_sales - cum_returns
        billable = max(0, q_net - free_units)
        cum_accrued = _compute_cum_fee(q_net) + p_amount_adj
        # 允许负调整，严禁截零！
        period_delta = cum_accrued - prev_accrued
        prev_accrued = cum_accrued

        cash_received = number(p.get("cashReceived", 0))
        approved_adj = number(p.get("approvedAdjustment", 0), None)
        receivable = receivable + period_delta - cash_received + approved_adj
        total_cash_received += cash_received
        total_adjustments += approved_adj

        period_rows.append({
            "period": p_name,
            "soldUnits": p_sales,
            "validReturnedUnits": p_returns,
            "cumulativeNetUnits": q_net,
            "cumulativeBillableUnits": billable,
            "cumulativeAccruedFee": _q2(cum_accrued),
            "periodFeeDelta": _q2(period_delta),
            "periodCashReceived": _q2(cash_received),
            "approvedAdjustment": _q2(approved_adj),
            "endingReceivableBalance": _q2(receivable),
        })

    rate_status = "pending" if (pricing_mode == "uniform" and unit_rate is None) else "confirmed"
    formal_receivable_allowed = bool(terms.get("contractSigned", True)) and rate_status == "confirmed"
    return {
        "salesEvent": sales_event,
        "pricingMode": pricing_mode,
        "freeUnits": free_units,
        "startFromUnit": start_from,
        "unitRate": unit_rate,
        "rateStatus": rate_status,
        "formalReceivableAllowed": formal_receivable_allowed,
        "currency": str(terms.get("currency") or "CNY"),
        "taxBasis": str(terms.get("taxBasis") or "待约定含税口径"),
        "cumulativeSalesUnits": cum_sales,
        "cumulativeValidReturns": cum_returns,
        "cumulativeNetUnits": cum_sales - cum_returns,
        "cumulativeBillableUnits": max(0, (cum_sales - cum_returns) - free_units),
        "cumulativeAccruedFee": _q2(prev_accrued),
        "totalCashReceived": _q2(total_cash_received),
        "totalApprovedAdjustments": _q2(total_adjustments),
        "endingReceivableBalance": _q2(receivable),
        "periods": period_rows,
        "anomalies": anomalies,
        "sourceHash": digest(spec),
    }


def reverse_price_quote(spec: dict) -> dict:
    """反推报价上下限（强顺序：先按真实出厂口径核定工厂扣费前真实利润与留存，再反推我方合理收费区间与上限）：
    - 严禁根据我方预期收益倒推或虚构工厂利润；工厂无承受空间时直接标明不可行及调整建议。
    - 最低可接受单价 = max(0, 我方总投入 + 目标贡献 - 可确认的其他收入) / 预计计费件数
    - 工厂可承受单价上限 = (厂方扣费前真实项目贡献 - 厂方要求保留的贡献) / 预计计费件数
    - 计费件数为 0 -> NOT_TRIGGERED（未触发收费）
    - 工厂扣费前真实利润 <= 工厂最低留存 -> FACTORY_INFEASIBLE（工厂无承受空间，绝不伪造利润）
    - 下限 > 上限 -> NO_INTERSECTION（不相交，给出调整方向并指明承担方）
    """
    need(
        not spec.get("deriveFactoryProfitFromOurTarget") and not spec.get("fabricateFactoryProfit"),
        "严禁根据我方预期收益倒推或虚构工厂利润，必须先按真实出厂口径计算工厂实际利润",
    )
    expected_net_units = count(spec.get("expectedNetUnits", 0), 0)
    free_units, start_from = _resolve_free_units(spec)
    billable = max(0, expected_net_units - free_units)
    quote_status = str(spec.get("quoteStatus") or QUOTE_STATUS_VERIFIED)
    pending_ver = quote_status != QUOTE_STATUS_VERIFIED
    ver_label = PENDING_VERIFICATION_LABEL if pending_ver else "已核实工厂报价"

    if billable == 0:
        return {
            "status": "NOT_TRIGGERED",
            "message": "预计净销量未超过免收门槛，未触发按件收费",
            "calculationOrder": ["factory_real_profit_and_payback", "our_fee_ceiling_and_range"],
            "expectedNetUnits": expected_net_units,
            "freeUnits": free_units,
            "startFromUnit": start_from,
            "expectedBillableUnits": 0,
            "minAcceptableUnitFee": None,
            "factoryMaxUnitFee": None,
            "allowableFeeRange": None,
            "feasible": False,
            "quoteStatus": quote_status,
            "verificationLabel": ver_label,
        }

    our_total_cost = number(spec.get("ourTotalCost", 0))
    target_contrib = number(spec.get("targetContribution", 0))
    confirmed_other_rev = number(spec.get("confirmedOtherRevenue", 0))
    factory_pre_fee_contrib = number(spec.get("factoryPreFeeContribution", 0), None)
    factory_min_retained = number(spec.get("factoryMinRetainedContribution", 0))

    min_fee = max(D(0), our_total_cost + target_contrib - confirmed_other_rev) / D(billable)
    factory_distributable = factory_pre_fee_contrib - factory_min_retained
    if factory_distributable <= D(0):
        return {
            "status": "FACTORY_INFEASIBLE",
            "feasible": False,
            "factoryHasRoom": False,
            "calculationOrder": ["factory_real_profit_and_payback", "our_fee_ceiling_and_range"],
            "expectedNetUnits": expected_net_units,
            "freeUnits": free_units,
            "startFromUnit": start_from,
            "expectedBillableUnits": billable,
            "factoryPreFeeContribution": _q2(factory_pre_fee_contrib),
            "factoryMinRetainedContribution": _q2(factory_min_retained),
            "factoryDistributableProfit": _q2(factory_distributable),
            "minAcceptableUnitFee": _q2(min_fee),
            "factoryMaxUnitFee": D("0.00"),
            "allowableFeeRange": None,
            "quoteStatus": quote_status,
            "verificationLabel": ver_label,
            "message": (
                f"工厂扣费前真实利润 {_q2(factory_pre_fee_contrib)} 未高于合理留存 {_q2(factory_min_retained)}，"
                "工厂无承受空间（不可行，严禁虚构工厂利润）"
            ),
            "adjustments": [
                {"lever": "reduce_factory_cost_or_mold", "description": "优化工艺损耗、降低单件生产成本或压缩打版开模投入", "bearingParty": "factory"},
                {"lever": "adjust_ex_factory_quote", "description": "与渠道重谈合理出厂工费或供货结算价", "bearingParty": "factory_and_channel"},
                {"lever": "increase_order_volume", "description": "提升首批/累计有效销量以摊薄打版开模成本", "bearingParty": "channel"},
                {"lever": "trim_our_scope", "description": "缩减我方前期投入或改为渠道独立采购服务包", "bearingParty": "our_side_or_channel"},
            ],
        }

    max_fee = factory_distributable / D(billable)

    if min_fee <= max_fee:
        suggested = _q2((min_fee + max_fee) / D(2))
        return {
            "status": "FEASIBLE",
            "feasible": True,
            "factoryHasRoom": True,
            "calculationOrder": ["factory_real_profit_and_payback", "our_fee_ceiling_and_range"],
            "expectedNetUnits": expected_net_units,
            "freeUnits": free_units,
            "startFromUnit": start_from,
            "expectedBillableUnits": billable,
            "factoryPreFeeContribution": _q2(factory_pre_fee_contrib),
            "factoryMinRetainedContribution": _q2(factory_min_retained),
            "factoryDistributableProfit": _q2(factory_distributable),
            "minAcceptableUnitFee": _q2(min_fee),
            "factoryMaxUnitFee": _q2(max_fee),
            "suggestedUnitFee": suggested,
            "allowableFeeRange": {"min": _q2(min_fee), "max": _q2(max_fee), "suggested": suggested},
            "quoteStatus": quote_status,
            "verificationLabel": ver_label,
            "adjustments": [],
        }

    gap_per_unit = _q2(min_fee - max_fee)
    return {
        "status": "NO_INTERSECTION",
        "feasible": False,
        "factoryHasRoom": True,
        "calculationOrder": ["factory_real_profit_and_payback", "our_fee_ceiling_and_range"],
        "expectedNetUnits": expected_net_units,
        "freeUnits": free_units,
        "startFromUnit": start_from,
        "expectedBillableUnits": billable,
        "factoryPreFeeContribution": _q2(factory_pre_fee_contrib),
        "factoryMinRetainedContribution": _q2(factory_min_retained),
        "factoryDistributableProfit": _q2(factory_distributable),
        "minAcceptableUnitFee": _q2(min_fee),
        "factoryMaxUnitFee": _q2(max_fee),
        "allowableFeeRange": None,
        "gapPerUnit": gap_per_unit,
        "quoteStatus": quote_status,
        "verificationLabel": ver_label,
        "message": f"双方单价区间不相交（我方下限 {_q2(min_fee)} > 工厂上限 {_q2(max_fee)}，单件缺口 {gap_per_unit}）",
        "adjustments": [
            {"lever": "lower_free_threshold", "description": "下调免收门槛 N 以扩大计费件数", "bearingParty": "factory"},
            {"lever": "trim_service_scope", "description": "精简我方前期交付范围以降低固定投入", "bearingParty": "our_side"},
            {"lever": "adjust_supply_or_channel_fee", "description": "优化供货价差或由渠道另行采购独立服务包分摊", "bearingParty": "channel_or_factory"},
        ],
    }


def compute_three_party_economics(spec: dict) -> dict:
    """三方投入回收、现金流最低点与回本件数统一测算（单一真源）。
    严禁将工厂垫付金料/生产费或终端货值计为我方收入或占款。
    """
    settlement = compute_piece_settlement(spec["settlement"]) if "settlement" in spec else None
    terms = (spec.get("settlement") or {}).get("terms") or spec.get("terms") or {}
    free_units, start_from = _resolve_free_units(terms)

    # 1. 我方（规划设计服务方）
    our_in = spec.get("ourSide") or {}
    our_fixed = number(our_in.get("fixedCost", 0))
    our_var_per_unit = number(our_in.get("variableCostPerUnit", 0))
    cum_net_units = settlement["cumulativeNetUnits"] if settlement else count(our_in.get("netUnits", 0), 0)
    our_var_total = our_var_per_unit * D(cum_net_units)
    our_total_cost = our_fixed + our_var_total

    factory_accrued = settlement["cumulativeAccruedFee"] if settlement else number(our_in.get("factoryAccruedFee", 0))
    factory_cash_in = settlement["totalCashReceived"] if settlement else number(our_in.get("factoryCashReceived", 0))

    channel_fee_in = our_in.get("channelServiceFee") or {}
    channel_fee_amount = number(channel_fee_in.get("amount", 0))
    channel_fee_confirmed = bool(channel_fee_in.get("confirmed", False))
    channel_fee_cash_in = number(channel_fee_in.get("cashReceived", 0)) if channel_fee_confirmed else D(0)
    other_confirmed_rev = number(our_in.get("otherConfirmedRevenue", 0))

    # 基准情景（不含未签约渠道费）vs 含已确认渠道费情景
    baseline_accrued_rev = factory_accrued + other_confirmed_rev
    baseline_contribution = baseline_accrued_rev - our_total_cost
    confirmed_channel_rev = channel_fee_amount if channel_fee_confirmed else D(0)
    total_accrued_rev = factory_accrued + confirmed_channel_rev + other_confirmed_rev
    project_contribution = total_accrued_rev - our_total_cost

    # 最低累计净现金流（严禁把工厂垫金或终端货值算入我方现金流）
    cashflow_points = []
    running_cash = -our_fixed
    min_cash = running_cash
    cashflow_points.append({"stage": "initial_outlay", "cumulativeNetCashflow": _q2(running_cash)})
    if settlement and settlement["periods"]:
        for p in settlement["periods"]:
            p_var = our_var_per_unit * D(p["soldUnits"] - p["validReturnedUnits"])
            running_cash = running_cash + p["periodCashReceived"] - p_var
            if running_cash < min_cash:
                min_cash = running_cash
            cashflow_points.append({"stage": p["period"], "cumulativeNetCashflow": _q2(running_cash)})
    if channel_fee_cash_in > 0:
        running_cash += channel_fee_cash_in
        cashflow_points.append({"stage": "channel_fee_cash_in", "cumulativeNetCashflow": _q2(running_cash)})

    # 回本件数（区分无渠道费基准 vs 含已确认渠道费）
    def _calc_breakeven(other_rev: D) -> dict:
        uncovered = our_fixed - other_rev
        if uncovered <= 0 and our_var_per_unit == 0:
            return {"reachable": True, "breakEvenUnits": 0, "reason": "其他已确认收入已覆盖我方固定投入"}
        pmode = str(terms.get("pricingMode") or "uniform")
        if pmode == "uniform":
            rate = number(terms["unitRate"]) if terms.get("unitRate") is not None else D(0)
            net_per_billable = rate - our_var_per_unit
            if net_per_billable <= 0:
                return {"reachable": False, "breakEvenUnits": None, "reason": "单件净收费不大于零，无法靠按件收费回本"}
            # 免收期内若有变动成本，需一并覆盖
            uncovered_at_n = uncovered + our_var_per_unit * D(free_units)
            if uncovered_at_n <= 0:
                return {"reachable": True, "breakEvenUnits": 0, "reason": "其他收入已覆盖免收期及固定投入"}
            extra = int((uncovered_at_n / net_per_billable).to_integral_value(rounding=ROUND_CEILING))
            return {"reachable": True, "breakEvenUnits": free_units + extra, "reason": None}
        if pmode == "marginal_tiers":
            tiers = list(terms.get("tiers") or [])
            uncovered_at_n = uncovered + our_var_per_unit * D(free_units)
            if uncovered_at_n <= 0:
                return {"reachable": True, "breakEvenUnits": 0, "reason": "其他收入已覆盖投入"}
            cum_contrib = D(0)
            prev_cap = 0
            for idx, tier in enumerate(tiers):
                rate = number(tier["rate"]) - our_var_per_unit
                cap = tier.get("upTo")
                if rate <= 0:
                    if cap is None:
                        return {"reachable": False, "breakEvenUnits": None, "reason": "边际阶梯净收费非正，不可达"}
                    prev_cap = count(cap, prev_cap + 1)
                    continue
                if cap is None:
                    rem = uncovered_at_n - cum_contrib
                    extra = int((rem / rate).to_integral_value(rounding=ROUND_CEILING))
                    return {"reachable": True, "breakEvenUnits": free_units + prev_cap + extra, "reason": None}
                cap_i = count(cap, prev_cap + 1)
                span = cap_i - prev_cap
                tier_max = D(span) * rate
                if cum_contrib + tier_max >= uncovered_at_n:
                    rem = uncovered_at_n - cum_contrib
                    extra = int((rem / rate).to_integral_value(rounding=ROUND_CEILING))
                    return {"reachable": True, "breakEvenUnits": free_units + prev_cap + extra, "reason": None}
                cum_contrib += tier_max
                prev_cap = cap_i
                if idx == len(tiers) - 1:
                    rem = uncovered_at_n - cum_contrib
                    extra = int((rem / rate).to_integral_value(rounding=ROUND_CEILING))
                    return {"reachable": True, "breakEvenUnits": free_units + prev_cap + extra, "reason": None}
            return {"reachable": False, "breakEvenUnits": None, "reason": "阶梯未覆盖投入"}
        return {"reachable": False, "breakEvenUnits": None, "reason": "多款混销需按实际销售组合分段累计"}

    be_without_channel = _calc_breakeven(other_confirmed_rev)
    be_with_confirmed_channel = _calc_breakeven(other_confirmed_rev + confirmed_channel_rev)

    our_summary = {
        "fixedCost": _q2(our_fixed),
        "variableCost": _q2(our_var_total),
        "totalCost": _q2(our_total_cost),
        "factoryAccruedFee": _q2(factory_accrued),
        "factoryCashReceived": _q2(factory_cash_in),
        "confirmedChannelFee": _q2(confirmed_channel_rev),
        "channelFeeConfirmed": channel_fee_confirmed,
        "otherConfirmedRevenue": _q2(other_confirmed_rev),
        "totalAccruedRevenue": _q2(total_accrued_rev),
        "projectContribution": _q2(project_contribution),
        "baselineWithoutChannelFee": {
            "accruedRevenue": _q2(baseline_accrued_rev),
            "projectContribution": _q2(baseline_contribution),
            "remainingToBreakEven": _q2(max(D(0), -baseline_contribution)),
            "breakEven": be_without_channel,
        },
        "breakEvenWithConfirmedChannel": be_with_confirmed_channel,
        "minCumulativeNetCashflow": _q2(min_cash),
        "cashflowTimeline": cashflow_points,
        "excludesFactoryGoldAndRetailGmv": True,
    }

    # 2. 工厂（打版生产方）——强约束：必须先按真实出厂口径算工厂实际利润与打版回收，再反推我方收费
    fac_in = spec.get("factorySide") or {}
    factory_summary = None
    quote_status = QUOTE_STATUS_VERIFIED
    pending_verification = False
    if fac_in:
        need(
            not fac_in.get("deriveFactoryProfitFromOurTarget") and not fac_in.get("fabricateFactoryProfit"),
            "严禁根据我方预期收益倒推或虚构工厂利润",
        )
        labor_eval = None
        if isinstance(fac_in.get("laborSpec"), dict):
            w_g = number(fac_in.get("weightG", 0))
            labor_eval = evaluate_labor_structure(fac_in["laborSpec"], w_g)
            if labor_eval["pendingVerification"]:
                quote_status = QUOTE_STATUS_ESTIMATED
                pending_verification = True

        mat_cost = number(fac_in.get("materialCost", 0))
        if fac_in.get("productionCost") is not None:
            prod_cost = number(fac_in.get("productionCost", 0))
        elif labor_eval is not None:
            prod_cost = labor_eval["tiers"]["productionCost"]["midTotal"]
        else:
            prod_cost = D(0)
        if fac_in.get("supplyNetPrice") is not None:
            supply_price = number(fac_in.get("supplyNetPrice", 0))
        elif labor_eval is not None:
            # 出厂结算净价 = 原料结算 + 出厂工费（严禁混入终端零售工费）
            mat_settle = number(fac_in.get("materialSettlement", mat_cost))
            supply_price = mat_settle + labor_eval["tiers"]["exFactoryLabor"]["midTotal"]
        else:
            supply_price = D(0)

        loss_cost = number(fac_in.get("lossCost", 0))
        inspection_cost = number(fac_in.get("inspectionCost", 0))
        packaging_cost = number(fac_in.get("packagingCost", 0))
        aftersales_cost = number(fac_in.get("aftersalesCost", 0))
        other_unit_cost = number(fac_in.get("otherUnitCost", 0))
        mold_cost = number(fac_in.get("moldAndSamplingCost", 0))
        mold_mode = str(fac_in.get("moldAccounting", "one_time"))
        need(mold_mode in ("one_time", "amortized"), "模具列支方式须为 one_time 或 amortized")
        shipped_qty = count(fac_in.get("shippedUnits", cum_net_units), 0)
        unit_fee = number(terms.get("unitRate", 0)) if terms.get("unitRate") is not None else D(0)
        unit_cost_total = mat_cost + prod_cost + loss_cost + inspection_cost + packaging_cost + aftersales_cost + other_unit_cost
        free_unit_contrib = supply_price - unit_cost_total
        post_unit_contrib = free_unit_contrib - unit_fee
        upfront_batch_qty = count(fac_in.get("upfrontBatchUnits", shipped_qty), 0)
        peak_capital = mold_cost + unit_cost_total * D(upfront_batch_qty)
        # 工厂打版/开模扣费前回收件数与扣费后回收件数
        pre_fee_payback = None
        if mold_cost <= 0:
            pre_fee_payback = 0
        elif free_unit_contrib > 0:
            pre_fee_payback = int((mold_cost / free_unit_contrib).to_integral_value(rounding=ROUND_CEILING))
        fac_payback = None
        if mold_cost <= 0:
            fac_payback = 0
        elif free_unit_contrib > 0:
            free_cap_contrib = free_unit_contrib * D(free_units)
            if free_cap_contrib >= mold_cost:
                fac_payback = int((mold_cost / free_unit_contrib).to_integral_value(rounding=ROUND_CEILING))
            elif post_unit_contrib > 0:
                rem = mold_cost - free_cap_contrib
                fac_payback = free_units + int((rem / post_unit_contrib).to_integral_value(rounding=ROUND_CEILING))

        monthly_units_raw = fac_in.get("monthlySalesUnits") or fac_in.get("expectedMonthlyUnits")
        payback_months = None
        payback_days = None
        if monthly_units_raw is not None and fac_payback is not None:
            m_units = positive(monthly_units_raw)
            payback_months = _q2(D(fac_payback) / m_units)
            payback_days = int((D(fac_payback) * D(30) / m_units).to_integral_value(rounding=ROUND_CEILING))

        total_pre_fee_contrib = free_unit_contrib * D(shipped_qty) - mold_cost
        factory_summary = {
            "supplyNetPrice": _q2(supply_price),
            "unitProductionTotalCost": _q2(unit_cost_total),
            "freePeriodUnitContribution": _q2(free_unit_contrib),
            "postThresholdUnitContribution": _q2(post_unit_contrib),
            "moldAndSamplingCost": _q2(mold_cost),
            "moldAccounting": mold_mode,
            "shippedUnits": shipped_qty,
            "retailSettledUnits": cum_net_units,
            "peakUpfrontCapital": _q2(peak_capital),
            "preFeePaybackUnits": pre_fee_payback,
            "paybackUnits": fac_payback,
            "paybackMonths": payback_months,
            "paybackDays": payback_days,
            "totalPreFeeContribution": _q2(total_pre_fee_contrib),
            "totalNetContribution": _q2(total_pre_fee_contrib - factory_accrued),
            "laborBreakdown": labor_eval,
            "quoteStatus": quote_status,
            "verificationLabel": PENDING_VERIFICATION_LABEL if pending_verification else "已核实工厂报价",
        }

    # 3. 品牌或渠道（销售方）
    ch_in = spec.get("channelSide") or {}
    channel_summary = None
    if ch_in:
        bearing = str(ch_in.get("procurementMode") or "buyout")
        need(bearing in ("buyout", "consignment"), "采购模式须为 buyout（买断）或 consignment（寄售）")
        net_gmv = number(ch_in.get("netGmv", 0))
        cogs = number(ch_in.get("soldGoodsCost", 0))
        selling_exp = number(ch_in.get("sellingExpenses", 0))
        service_fee = number(ch_in.get("serviceFee", confirmed_channel_rev))
        props_cost = number(ch_in.get("propsCost", 0))
        opex = number(ch_in.get("operatingCost", 0))
        inv_capital = number(ch_in.get("inventoryCapital", 0))
        gross_profit = net_gmv - cogs
        gross_margin = (gross_profit / net_gmv) if net_gmv > 0 else None
        contrib = gross_profit - selling_exp - service_fee - props_cost - opex
        channel_summary = {
            "procurementMode": bearing,
            "inventoryCapitalBearer": "channel" if bearing == "buyout" else "factory",
            "netGmv": _q2(net_gmv),
            "soldGoodsCost": _q2(cogs),
            "grossProfit": _q2(gross_profit),
            "grossMarginPct": _q2(gross_margin * D(100)) if gross_margin is not None else None,
            "projectContribution": _q2(contrib),
            "inventoryCapitalTieUp": _q2(inv_capital),
            "channelCapitalOutlay": _q2((inv_capital if bearing == "buyout" else D(0)) + props_cost + service_fee),
            "factoryConsignmentCapital": _q2(inv_capital if bearing == "consignment" else D(0)),
        }

    # 4. 反推我方合理收费区间与上限（严格在步骤 2 算完工厂真实利润与打版回收后执行）
    quote = None
    if "reverseQuote" in spec:
        rq_in = dict(spec["reverseQuote"])
        if factory_summary is not None and "factoryPreFeeContribution" not in rq_in:
            rq_in["factoryPreFeeContribution"] = factory_summary["totalPreFeeContribution"]
        if "quoteStatus" not in rq_in:
            rq_in["quoteStatus"] = quote_status
        quote = reverse_price_quote(rq_in)
    elif factory_summary is not None and fac_in.get("minRetainedContribution") is not None:
        rq_auto = {
            "expectedNetUnits": factory_summary["shippedUnits"],
            "freeUnits": free_units,
            "ourTotalCost": our_summary["totalCost"],
            "targetContribution": our_in.get("targetContribution", 0),
            "confirmedOtherRevenue": confirmed_channel_rev + other_confirmed_rev,
            "factoryPreFeeContribution": factory_summary["totalPreFeeContribution"],
            "factoryMinRetainedContribution": fac_in["minRetainedContribution"],
            "quoteStatus": quote_status,
        }
        quote = reverse_price_quote(rq_auto)

    return {
        "calculationOrder": ["factory_real_profit_and_payback", "our_fee_ceiling_and_range"],
        "quoteStatus": quote_status,
        "pendingVerification": pending_verification,
        "verificationLabel": PENDING_VERIFICATION_LABEL if pending_verification else "已核实工厂报价",
        "settlement": settlement,
        "ourSide": our_summary,
        "factorySide": factory_summary,
        "channelSide": channel_summary,
        "reverseQuote": quote,
        "sourceHash": digest(spec),
    }


def evaluate_sku_unit_economics(spec: dict) -> dict:
    """单款量价、允许成本/允许金重、工程体积密度折重、原料压力情景与组合加权毛利率。
    - 允许成本 = 净售价 * (1 - 目标毛利率)
    - 允许金重 = (允许成本 - 其余成本) / 单克有效成本（含损/成材率规则择一，按克工费入分母）
    - 汇总毛利率 = 总毛利 / 总净收入（禁止简单平均）
    - 工程折重：分件净体积 * 密度，扣重叠、补强抵减取料、活动件不同状态只计一次
    - 购买总预算：裸件 / 必需配件 / 可选配件分列，未确认搭售不计必然收入
    """
    skus = spec.get("skus") or []
    need(isinstance(skus, list) and len(skus) > 0, "至少需要 1 款 SKU")
    stress_pct = number(spec.get("materialStressPct", "0.15"))
    need(D(0) <= stress_pct < D(1), "原料压力变动幅度须在 [0, 1) 之间")

    rows = []
    tot_rev = D(0)
    tot_cost = D(0)
    tot_rev_up = D(0)
    tot_cost_up = D(0)
    tot_rev_dn = D(0)
    tot_cost_dn = D(0)

    for s in skus:
        required(s, "sku netRetailPrice targetGrossMargin materialPricePerG")
        sku_code = str(s["sku"]).strip()
        net_price = positive(s["netRetailPrice"])
        target_gm = number(s["targetGrossMargin"])
        need(D(0) <= target_gm < D(1), f"款号 {sku_code} 目标毛利率须在 [0, 1)")
        mat_price = positive(s["materialPricePerG"])
        qty = count(s.get("qty", 1), 1)

        # 损耗规则二选一：lossAddonRate（加耗，如 0.05 -> 1.05）或 yieldRate（成材率，如 0.95 -> 1/0.95）
        if s.get("yieldRate") is not None:
            yr = positive(s["yieldRate"])
            need(yr <= D(1), "成材率须 <= 1")
            loss_factor = D(1) / yr
            loss_rule = "yieldRate"
        else:
            loss_rate = number(s.get("lossAddonRate", 0))
            loss_factor = D(1) + loss_rate
            loss_rule = "lossAddonRate"

        labor_eval = None
        if isinstance(s.get("laborSpec"), dict):
            # 按三层口径严格分离：BOM 仅取生产成本或出厂工费，严禁混入终端零售工费
            basis_key = str(s["laborSpec"].get("bomLaborTier") or "exFactoryLabor")
            need(basis_key in ("productionCost", "exFactoryLabor"), "BOM 工费仅允许取 productionCost 或 exFactoryLabor，严禁混入 retailLabor")
            tier_in = (s["laborSpec"].get(basis_key) or {})
            _, labor_per_g, _, _ = _extract_range(tier_in.get("perGram", 0), f"{sku_code}.{basis_key}.perGram")
            _, pp_mid, _, _ = _extract_range(tier_in.get("perPiece", 0), f"{sku_code}.{basis_key}.perPiece")
            _, sc_mid, _, _ = _extract_range(tier_in.get("specialCraftSurcharge", 0), f"{sku_code}.{basis_key}.specialCraftSurcharge")
            fixed_labor_from_spec = pp_mid + sc_mid
        else:
            labor_per_g = number(s.get("laborFeePerG", 0))
            fixed_labor_from_spec = number(s.get("fixedLaborCost", 0))
        effective_per_g = mat_price * loss_factor + labor_per_g
        other_cost = fixed_labor_from_spec + sum(
            number(s.get(k, 0))
            for k in ("stoneOrEnamelCost", "assemblyCost", "inspectionCost", "packagingCost", "freightCost", "aftersalesCost")
        )
        allowable_cost = net_price * (D(1) - target_gm)
        allowable_gold_g = (allowable_cost - other_cost) / effective_per_g if effective_per_g > 0 else D(0)

        # 工程分件体积密度折重（活动件同 partId/group 只计一次）
        eng_weight_g = None
        if isinstance(s.get("engineeringParts"), list) and s["engineeringParts"]:
            seen_articulated: set[str] = set()
            w_sum = D(0)
            for part in s["engineeringParts"]:
                if part.get("articulatedGroup"):
                    g_key = str(part["articulatedGroup"])
                    if g_key in seen_articulated:
                        continue
                    seen_articulated.add(g_key)
                net_vol_mm3 = number(part.get("netVolumeMm3", 0))
                overlap_mm3 = number(part.get("overlapDeductionMm3", 0))
                reinforce_mm3 = number(part.get("reinforceAddMm3", 0))
                hollow_mm3 = number(part.get("hollowReduceMm3", 0))
                eff_mm3 = max(D(0), net_vol_mm3 - overlap_mm3 + reinforce_mm3 - hollow_mm3)
                density = positive(part["densityGPerCm3"])
                w_sum += (eff_mm3 / D(1000)) * density
            eng_weight_g = w_sum

        actual_weight_g = number(s["weightG"]) if s.get("weightG") is not None else (eng_weight_g if eng_weight_g is not None else D(0))
        if isinstance(s.get("laborSpec"), dict):
            labor_eval = evaluate_labor_structure(s["laborSpec"], actual_weight_g)
        sku_quote_status = labor_eval["quoteStatus"] if labor_eval else str(s.get("quoteStatus") or QUOTE_STATUS_VERIFIED)
        sku_pending_ver = sku_quote_status != QUOTE_STATUS_VERIFIED
        sku_ver_label = PENDING_VERIFICATION_LABEL if sku_pending_ver else "已核实工厂报价"
        unit_cost_base = actual_weight_g * effective_per_g + other_cost
        unit_cost_up = actual_weight_g * (mat_price * (D(1) + stress_pct) * loss_factor + labor_per_g) + other_cost
        unit_cost_dn = actual_weight_g * (mat_price * (D(1) - stress_pct) * loss_factor + labor_per_g) + other_cost

        gm_base = (net_price - unit_cost_base) / net_price
        gm_up = (net_price - unit_cost_up) / net_price
        gm_dn = (net_price - unit_cost_dn) / net_price
        weight_headroom = allowable_gold_g - actual_weight_g
        feasible = allowable_gold_g > 0 and weight_headroom >= 0

        # 购买总预算分列（未确认搭售不算必然收入）
        bare_price = number(s.get("barePiecePrice", net_price))
        req_acc_price = number(s.get("requiredAccessoryPrice", 0))
        opt_acc_price = number(s.get("optionalAccessoryPrice", 0))
        purchase_budget = {
            "barePiecePrice": _q2(bare_price),
            "requiredAccessoryPrice": _q2(req_acc_price),
            "guaranteedCompletePrice": _q2(bare_price + req_acc_price),
            "optionalAccessoryPrice": _q2(opt_acc_price),
            "bundleWithOptionalPrice": _q2(bare_price + req_acc_price + opt_acc_price),
            "optionalIncludedInGuaranteedRevenue": False,
        }

        tot_rev += net_price * D(qty)
        tot_cost += unit_cost_base * D(qty)
        tot_rev_up += net_price * D(qty)
        tot_cost_up += unit_cost_up * D(qty)
        tot_rev_dn += net_price * D(qty)
        tot_cost_dn += unit_cost_dn * D(qty)

        rows.append({
            "sku": sku_code,
            "qty": qty,
            "lossRule": loss_rule,
            "netRetailPrice": _q2(net_price),
            "targetGrossMarginPct": _q2(target_gm * D(100)),
            "allowableCost": _q2(allowable_cost),
            "allowableGoldWeightG": allowable_gold_g.quantize(D("0.001"), rounding=ROUND_HALF_UP),
            "actualWeightG": actual_weight_g.quantize(D("0.001"), rounding=ROUND_HALF_UP),
            "engineeringComputedWeightG": eng_weight_g.quantize(D("0.001"), rounding=ROUND_HALF_UP) if eng_weight_g is not None else None,
            "weightHeadroomG": weight_headroom.quantize(D("0.001"), rounding=ROUND_HALF_UP),
            "feasible": feasible,
            "infeasibleReason": None if feasible else "允许金重不足或克重超限，建议减重/改工艺/调价或暂缓",
            "unitCostBase": _q2(unit_cost_base),
            "grossMarginBasePct": _q2(gm_base * D(100)),
            "stressScenarios": {
                "stressPct": str(stress_pct),
                "down": {"unitCost": _q2(unit_cost_dn), "grossMarginPct": _q2(gm_dn * D(100))},
                "base": {"unitCost": _q2(unit_cost_base), "grossMarginPct": _q2(gm_base * D(100))},
                "up": {"unitCost": _q2(unit_cost_up), "grossMarginPct": _q2(gm_up * D(100))},
            },
            "purchaseBudget": purchase_budget,
            "laborBreakdown": labor_eval,
            "quoteStatus": sku_quote_status,
            "pendingVerification": sku_pending_ver,
            "verificationLabel": sku_ver_label,
            # 保留多来源证据层互不覆盖
            "evidenceLayers": s.get("evidenceLayers") or {},
        })

    # 加权汇总毛利率 = 总毛利 / 总净收入（严禁简单平均）
    w_gm_base = ((tot_rev - tot_cost) / tot_rev * D(100)) if tot_rev > 0 else None
    w_gm_up = ((tot_rev_up - tot_cost_up) / tot_rev_up * D(100)) if tot_rev_up > 0 else None
    w_gm_dn = ((tot_rev_dn - tot_cost_dn) / tot_rev_dn * D(100)) if tot_rev_dn > 0 else None
    any_pending = any(r["pendingVerification"] for r in rows)
    return {
        "skus": rows,
        "portfolio": {
            "totalNetRevenue": _q2(tot_rev),
            "totalCostBase": _q2(tot_cost),
            "totalGrossProfitBase": _q2(tot_rev - tot_cost),
            "weightedGrossMarginBasePct": _q2(w_gm_base) if w_gm_base is not None else None,
            "weightedGrossMarginDownPct": _q2(w_gm_dn) if w_gm_dn is not None else None,
            "weightedGrossMarginUpPct": _q2(w_gm_up) if w_gm_up is not None else None,
            "aggregationMethod": "weighted_total_profit_over_total_net_revenue",
            "hasPendingVerificationQuotes": any_pending,
            "quoteStatus": QUOTE_STATUS_ESTIMATED if any_pending else QUOTE_STATUS_VERIFIED,
            "verificationLabel": PENDING_VERIFICATION_LABEL if any_pending else "已核实工厂报价",
        },
        "sourceHash": digest(spec),
    }


def _strip_forbidden_keys(obj, forbidden_keys: frozenset[str]):
    if isinstance(obj, dict):
        return {
            k: _strip_forbidden_keys(v, forbidden_keys)
            for k, v in obj.items()
            if k not in forbidden_keys
        }
    if isinstance(obj, list):
        return [_strip_forbidden_keys(v, forbidden_keys) for v in obj]
    return obj


def filter_disclosure(payload: dict, audience: str, *, bilateral_disclosure: dict | None = None) -> dict:
    """按受众从允许披露字段重组内容（对外严禁直接透传内部对象）。
    双向收费关系按约披露，不可借分版隐瞒。
    """
    aud = normalize_audience(audience)
    if aud in ("internal", "executor"):
        out = dict(payload)
        out["audience"] = aud
        return out

    allow = AUDIENCE_ALLOWLIST[aud]
    forbidden = FACTORY_FORBIDDEN_KEYS if aud == "factory" else CHANNEL_FORBIDDEN_KEYS
    rebuilt = {}
    for k in sorted(allow):
        if k in payload:
            rebuilt[k] = _strip_forbidden_keys(payload[k], forbidden)
    rebuilt["audience"] = aud
    rebuilt["disclosureMode"] = "allowlist_reconstructed"
    if bilateral_disclosure and bilateral_disclosure.get("enabled"):
        rebuilt["bilateralDisclosure"] = {
            "disclosed": True,
            "statement": str(bilateral_disclosure.get("statement") or "我方同时向合作各方提供约定范围内的独立服务，各向服务与收费边界按双方协议单独列明"),
        }
    return rebuilt


def audit_external_disclosure(
    text_items: list[str],
    audience: str,
    *,
    forbidden_values: list[str] | None = None,
) -> list[str]:
    """扫描对外文件正文、备注、表格、隐藏页或元数据，阻断内部底价、我方利润、个人信息或未授权条款泄露。"""
    aud = normalize_audience(audience)
    if aud in ("internal", "executor"):
        return []
    errors: list[str] = []
    joined = "\n".join(str(t) for t in text_items if t)
    for pat in EXTERNAL_FORBIDDEN_TEXT_PATTERNS:
        m = pat.search(joined)
        if m:
            errors.append(f"[EXTERNAL_DISCLOSURE_LEAK] 对外版({aud})命中禁止泄露内容：{m.group(0)}")
    if aud == "factory":
        m = re.search(r"渠道内部折扣|未授权渠道条款|我方内部底价", joined)
        if m:
            errors.append(f"[EXTERNAL_DISCLOSURE_LEAK] 对厂版命中未授权渠道/内部条款：{m.group(0)}")
    elif aud == "channel":
        m = re.search(r"工厂内部底价|按件设计费底价|工厂开模底价|我方内部利润", joined)
        if m:
            errors.append(f"[EXTERNAL_DISCLOSURE_LEAK] 对渠道版命中未授权工厂/内部条款：{m.group(0)}")
    for val in (forbidden_values or []):
        sval = str(val).strip()
        if sval and sval in joined:
            errors.append(f"[EXTERNAL_DISCLOSURE_VALUE_LEAK] 对外版({aud})泄露内部受控值：{sval}")
    return errors
