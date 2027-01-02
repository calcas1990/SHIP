"""研究分母按实体与成熟窗计算，财务使用相同 SKU、柜位和波次。"""
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_CEILING
from statistics import median
import unicodedata
from .common import axis, count, digest, distinct, need, number, positive, required, stamp, now, TIERS

GROUPS=("收藏","悦己","婚嫁","轻礼","复购")
STAGES=("awareness","interest","comparison","trial","retained","repeat")
DIMENSIONS=("position","symbol","craft","price","channel","display","content","buyer","moves","transfer")
SELF=("heritage","audience","network","assortment","supply","frontline")
CELLS=("segments","value","channels","relations","revenue","resources","activities","partners","cost")
CLASSES=("PUB","OBS","HYP","INT")


def finance(x):
    from .cooperation import CALCULATION_ORDER_V4, evaluate_our_rd_cost, validate_parameter_adjustments
    need(
        not x.get("topDownPresetVolume")
        and not x.get("reverseFromTargetRevenue")
        and not x.get("forceThreePartyProfit"),
        "严禁拍脑袋预设总销量、由目标收益倒推模型或强凑三方盈利",
    )
    param_adjustments = validate_parameter_adjustments(x)
    bottom_up = None
    if isinstance(x.get("storeCapacity"), dict):
        from .channel import derive_bottom_up_sales
        bottom_up = derive_bottom_up_sales(x["storeCapacity"])
    need(x["pricing"] in ("piece","gram") and x.get("supplierRef") and x.get("settlementRef")
         and x.get("costBasis")=="supplier","STR-13 结算及供方成本")
    gross=positive(x["price"]) if x["pricing"]=="piece" else positive(x["billGrams"])*positive(x["retailGram"])+number(x["retailFee"])
    revenue=gross-number(x["discount"])+number(x["subsidy"])
    need(revenue>0 and number(x["returnRate"])<=1 and number(x["commission"])<=1,"STR-15 收入或费用率")
    need("reverse" in x and "refurbish" in x and not x.get("exchangeAsSale"),"STR-15 逆向费或换货")
    need(all(k in x for k in ("locked","settlementGrams","rates","lockedRate")) and len(x["rates"])==3,"STR-14 缺敞口或压力档")
    locked=number(x["locked"])
    exposed=positive(x["settlementGrams"])-locked
    rates=list(map(positive,x["rates"]))
    need(exposed>=0 and rates[0]<rates[1]<rates[2] and (not locked or x.get("contract") and stamp(x["validTo"])>now()),"STR-14 锁量或三档")
    if x.get("quantity") is not None:
        qty = count(x["quantity"], 1)
    else:
        need(bottom_up is not None, "缺少销量 quantity 或单店容量参数 storeCapacity")
        qty = count(bottom_up["consumerRetailSales"], 0)
    moq=count(x["moq"],1)
    rd_cost=evaluate_our_rd_cost(x["ourSide"]) if isinstance(x.get("ourSide"),dict) else None
    fixed_val=rd_cost["knownTotalFixedCost"] if rd_cost is not None else number(x["fixed"])
    labor_eval=None
    quote_status="verified_factory_quote"
    ver_label="已核实工厂报价"
    if isinstance(x.get("laborSpec"),dict):
        from .cooperation import evaluate_labor_structure
        labor_eval=evaluate_labor_structure(x["laborSpec"],positive(x["settlementGrams"]))
        tier_key=str(x["laborSpec"].get("bomLaborTier") or "exFactoryLabor")
        need(tier_key in ("productionCost","exFactoryLabor"),"STR-13 严禁将终端零售工费混入供方成本")
        labor_fee=labor_eval["tiers"][tier_key]["midTotal"]
        quote_status=labor_eval["quoteStatus"]
        ver_label=labor_eval["verificationLabel"]
    else:
        labor_fee=number(x["labor"])
    fee=labor_fee+sum(number(x[k]) for k in ("pack","stones","loss","other"))
    returns=number(x["returnRate"])
    rows=[]
    imbalance_reasons=[]
    if qty == 0:
        imbalance_reasons.append("单店底向上推算实际可承接销量为 0，市场容量不成立")
    for rate in rates:
        cost=exposed*rate+locked*number(x["lockedRate"])+fee
        keep=revenue*(1-number(x["commission"]))-cost
        back=number(x["reverse"])+number(x["refurbish"])+number(x["unrecoverable"])
        net=keep*(1-returns)-back*returns-number(x["shipping"])-number(x["acquisition"])
        fixed=fixed_val
        breakeven=int((fixed/net).to_integral_value(rounding=ROUND_CEILING)) if net>0 else None
        cash=cost*qty+fixed
        eligible=(qty>0 and net>=number(x["floor"]) and net>0 and qty>=moq and breakeven is not None and qty>=breakeven and cash<=number(x["cash"]))
        if not eligible and qty > 0:
            if net<=0 or net<number(x["floor"]):
                imbalance_reasons.append(f"金价 {rate} 档单件贡献 {net} 低于底线 {x['floor']}")
            if breakeven is None or qty<breakeven:
                imbalance_reasons.append(f"金价 {rate} 档销量 {qty} 低于保本量 {breakeven}")
            if cash>number(x["cash"]):
                imbalance_reasons.append(f"金价 {rate} 档资金占用 {cash} 超出上限 {x['cash']}")
            if qty<moq:
                imbalance_reasons.append(f"金价 {rate} 档销量 {qty} 低于 MOQ {moq}")
        rows.append(dict(rate=rate,cost=cost,gross=(revenue-cost)/revenue,contribution=net,breakEven=breakeven,
                         cash=cash,profit=net*qty-fixed,eligible=eligible))
    orderable=qty>0 and all(s["eligible"] for s in rows)
    out=dict(revenue=revenue,unlocked=exposed,quantity=qty,fixedCost=fixed_val,scenarios=rows,
             worst=min(rows,key=lambda r:r["contribution"]),
             orderable=orderable,feasible=orderable,verdict="feasible" if orderable else "infeasible",
             imbalanceReasons=imbalance_reasons,calculationOrder=list(CALCULATION_ORDER_V4),
             parameterAdjustments=param_adjustments,quoteStatus=quote_status,verificationLabel=ver_label)
    if bottom_up is not None:
        out["bottomUpSales"]=bottom_up
    if rd_cost is not None:
        out["rdCostBreakdown"]=rd_cost
    if labor_eval is not None:
        out["laborBreakdown"]=labor_eval
    return out


def normalize(s):
    return unicodedata.normalize("NFKC",s).strip().casefold()


def seed_view(brand,master,relations):
    """公共候选仅供选样，核过关系的覆盖项才能参与独立性计算。"""
    entries=[]
    known=distinct(row["brandId"] for row in master)
    need(set(relations)<=set(known),"主数据不存在的关系覆盖")
    for item in master:
        verified=relations.get(item["brandId"])
        if not verified:
            entries.append(item)
            continue
        required(verified,"tenantId groupId relationRef validTo")
        need(verified["tenantId"]==brand["tenantId"] and stamp(verified["validTo"])>now(),"STR-04 关系跨租户或过期")
        entries.append(dict(item,groupId=verified["groupId"],relationRef=verified["relationRef"],
                            aliases=sorted(set(item["aliases"]+verified.get("aliases",[]))),status="verified"))
    return entries


def pool(x):
    brand=x["brand"]
    need(brand["tenantId"]==x["tenantId"] and stamp(brand["validTo"])>now(),"STR-04 白标跨租户或过期")
    master,aliases={},{}
    for item in seed_view(brand,x["master"],x.get("relations",{})):
        k=item["brandId"]
        need(k not in master and item["pool"] in (1,2,3),"STR-05 重复品牌主键")
        master[k]=item
        for v in item["aliases"]:
            need(normalize(v) and aliases.setdefault(normalize(v),k)==k,"STR-04 别名多解")
    me=brand["brandId"]
    self_ids={me,*brand.get("owned",[])}
    for v in brand["aliases"]:
        need(aliases.setdefault(normalize(v),me)==me,"STR-04 委托别名冲突")
    unit,rows,subjects=set(),[],{}
    sample=x.get("sample")
    if not sample:
        sample=[dict(id=k,alias=v["aliases"][0]) for k,v in master.items()]
    for r in sample:
        k=aliases.get(normalize(r["alias"]))
        obj=master.get(k,{})
        if k in self_ids:
            need(not r.get("competitor"),"STR-04 自身误列对手")
            state="self"
        elif not k or obj.get("status")=="candidate" or not obj.get("relationRef"):
            state="pending"
        elif k in brand.get("excluded",[]):
            state="excluded"
        elif (obj["groupId"]==brand["groupId"] or k in brand.get("related",[])) and not obj.get("independenceRef"):
            state="related"
        elif obj["groupId"] in unit:
            state="duplicate"
        else:
            state="competitor"
            subjects[k]=obj
            unit.add(obj["groupId"])
        rows.append(dict(id=r["id"],brand=k,state=state))
    distinct(row["id"] for row in rows)
    sizes=[sum(v["pool"]==j for v in subjects.values()) for j in (1,2,3)]
    full=bool(min(sizes)) and len(subjects)>=5
    need(not x.get("complete") or full,"STR-05 不足五家独立主体或空池")
    matched={r["id"] for r in rows if r["state"] in ("competitor","duplicate")}
    return dict(assignment=rows,pools=sizes,independent=len(unit),brands=list(subjects),
                coverage="baseline" if full else "partial",own=me,visits=len({r["visit"] for r in sample if r["id"] in matched and r.get("visit")}),
                styles=len({r["style"] for r in sample if r["id"] in matched and r.get("style")}))


def journey(records):
    distinct((r["person"],r["task"]) for r in records)
    distinct((r["order"] for r in records if r["events"][4]=="yes"),"STR-09 重复原单")
    grid={group:{t:[] for t in TIERS} for group in GROUPS}
    for r in records:
        need(r["role"]==r["observedRole"] and not r.get("favoriteAsSale"),"STR-09 归因错误")
        path=r["events"]
        need(len(path)==6 and all(v in ("yes","no","pending","missing") for v in path),"STR-10 旅程状态")
        need((path[4]!="yes" or r.get("order") and r.get("retainedAt")) and
             (path[5]=="pending" or r["mature"] or path[4]!="yes") and
             (path[5]!="yes" or r.get("repeatType")=="new"),"STR-10 订单或复购窗")
        need(not any(v=="yes" and path[i-1]!="yes" for i,v in enumerate(path) if i),"STR-10 漏斗逆流")
        grid[r["group"]][r["channelTier"]].append(path)
    result={}
    for g,cells in grid.items():
        result[g]={}
        for tier,paths in cells.items():
            steps={}
            for j,name in enumerate(STAGES):
                tally=Counter(p[j] for p in paths if not j or p[j-1]=="yes")
                n=tally["yes"]+tally["no"]
                steps[name]=dict(events=dict(tally),n=n,conversion=D(tally["yes"])/n if n else None)
            result[g][tier]=steps
    return result


def points(x):
    required(x,"x y own minimum threshold scope")
    dims={}
    for key in ("x","y"):
        vals={}
        for r in x[key]:
            b=r["brand"]
            need(b not in vals and r["scope"]==x["scope"] and r["metric"]==("blind" if key=="x" else "choice")
                 and r["pointId"]==b+"."+x["scope"] and r.get("factId"),"STR-16 错配或重复")
            need("denominator" in r and count(r["denominator"],1)>=count(x["minimum"],1)
                 and count(r["numerator"])<=r["denominator"],"STR-16 有效分母")
            vals[b]=D(100)*r["numerator"]/r["denominator"]
        dims[key]=vals
    distinct((v["factId"] for k in ("x","y") for v in x[k]),"STR-16 重复轴事实")
    need(dims["x"].keys()==dims["y"].keys() and len(dims["x"])>=3,"STR-16 不足三个有效配对点")
    need(len({v["denominator"] for v in x["y"]})==1 and sum(v["numerator"] for v in x["y"])+count(x["none"])==x["y"][0]["denominator"],"STR-16 首选含均不买")
    rule=x["threshold"]
    need(rule.get("frozenRef") and rule["method"] in ("median","fixed"),"STR-16 预设阈值")
    cuts={k:median([v for b,v in values.items() if b!=x["own"]]) if rule["method"]=="median" else number(rule[k])
          for k,values in dims.items()}
    need(all(0<v<100 for v in cuts.values()),"STR-16 分割线")
    pairs=[]
    for b in sorted(dims["x"]):
        p={k:v[b] for k,v in dims.items()}
        delta=[p[k]-cuts[k] for k in ("x","y")]
        side="boundary" if 0 in delta else "uncertain" if min(map(abs,delta))<=number(x["error"]) else "".join("H" if n>0 else "L" for n in delta)
        pairs.append(dict(name=b,**p,region=side,own=b==x["own"]))
    return dict(pairs=pairs,cuts=cuts,source=digest(x))


def self_metrics(values):
    heritage=values["heritage"]["data"]
    audience=values["audience"]["data"]
    stores=values["network"]["data"]
    goods=values["assortment"]["data"]
    supply=values["supply"]["data"]
    demos=values["frontline"]["data"]
    need(stores and goods and heritage["rightsRef"] and supply["batch"],"STR-11 缺供方或样本")
    def rate(v):
        total=count(v["total"],1)
        hit=count(v["positive"])
        need(hit<=total,"STR-11 分母不足")
        return D(hit)/total
    need(number(audience["target"])<=1,"STR-11 客群占比")
    distinct(((s["outlet"],s["zone"],s["wave"]) for s in stores),"STR-11 柜位去重")
    return dict(blindRecognition=rate(heritage),buyerGap=rate(audience)-number(audience["target"]),
                outlets=len({s["outlet"] for s in stores}),counters=len(stores),
                contribution=sum(number(s["contribution"],None) for s in stores),
                stockoutDays=sum(count(g["stockout"]) for g in goods),
                unsupplied=[g["sku"] for g in goods if count(g["demand"])>count(g["available"])],
                firstPass=rate(supply),demonstrated=rate(demos),demoErrors=count(demos["total"])-count(demos["positive"]))


def cooperation_summary(spec):
    """委托统一结算与三方投入回收引擎（单源复算，不另写第二套公式）。"""
    from .cooperation import (
        compute_three_party_economics,
        evaluate_sku_unit_economics,
        filter_disclosure,
    )
    out = compute_three_party_economics(spec)
    if "unitEconomics" in spec:
        out["unitEconomics"] = evaluate_sku_unit_economics(spec["unitEconomics"])
    audience = spec.get("audience")
    if audience:
        out = filter_disclosure(out, audience, bilateral_disclosure=spec.get("bilateralDisclosure"))
    return out


def analyze(x):
    if x.get("purpose") == "cooperation":
        return cooperation_summary(x)
    axis(x)
    base=pool(x)
    if x.get("purpose")=="pool":
        return dict(pool=base,source=digest(x),next="A02")
    sources={r["id"]:r for r in x["sources"]}
    need(len(sources)==len(x["sources"]),"重复来源")
    def verify(key,code):
        s=sources.get(key,{})
        need(s.get("class") in CLASSES and s["class"]!="HYP" and s.get("locator") and s.get("scope")==x["scope"]
             and stamp(s["validTo"])>now() and s.get("tenantId")==x["tenantId"],code+" 来源或效期")
        return s["class"]
    prices,ten=[],{}
    for k in base["brands"]:
        row=x["dimensions"][k]
        required(row," ".join(DIMENSIONS))
        for key in DIMENSIONS:
            r=row[key]
            cls=verify(r["ref"],"STR-06")
            need(r.get("value") and not (r.get("verified") and cls=="PUB" or r.get("announced") and r.get("occurred")),"STR-06 宣称代实测")
        need(row["channel"].get("tierRef") and row["channel"].get("channelTier") in TIERS,"STR-07 柜位判级")
        price=row["price"]
        need(price["basis"]==x["priceBasis"],"STR-08 计价不可比")
        prices.append(positive(price["value"]))
        ten[k]=digest(row)
    market=x["market"]
    need(market["unit"]=="brand" and market["scope"]==market["denominatorScope"]==x["scope"] and
         number(market["value"])<=positive(market["total"]),"STR-03 分子分母")
    verify(market["ref"],"STR-03")
    records=x["journey"]
    need(records and (not x.get("complete") or any(r["events"][4]=="no" for r in records)),"STR-10 只访已购")
    grid=journey(records)
    for dim in SELF:
        f=x["self"].get(dim,{})
        need(all(f.get(key) for key in ("ref","negative","limit","reading")),"STR-11 自诊缺证")
        verify(f["ref"],"STR-11")
        verify(f["negative"],"STR-11")
    metrics=self_metrics(x["self"])
    factors={}
    for f in x["factors"]:
        need(f["id"] not in factors and f["side"] in ("S","W","O","T") and f.get("baseline") and f.get("difference")
             and f["scope"]==x["scope"] and f.get("ref"),"STR-01 空泛因素")
        verify(f["ref"],"STR-01")
        factors[f["id"]]=f["side"]
    for key in ("SO","WO","ST","WT"):
        action=x["actions"].get(key,{})
        need(all(action.get(k) for k in ("owner","stop","rollback","pilot","control","deadline"))
             and "".join(factors.get(k,"?") for k in action["pair"])==key,"STR-12 行动缺件或错配")
        need(stamp(action["deadline"])>now(),"STR-12 试点已过期")
        need(number(action["hours"])<=number(action["available"]) and number(action["spend"])<=number(action["cap"]),"STR-02 承接不足")
    for k in CELLS:
        cell=x["canvas"].get(k,{})
        need(cell.get("ref") and cell.get("value"),"STR-13 BMC 缺格")
        verify(cell["ref"],"STR-13")
    costs=x["finance"]
    need(costs,"STR-13 无财务")
    distinct((r["sku"],r["zone"],r["wave"]) for r in costs)
    distinct(((r["contract"],r["allocation"]) for r in costs if number(r["locked"])),"STR-14 锁量重复")
    budgets=[finance(r) for r in costs]
    eff_qty = lambda r, b: b["quantity"] if "quantity" in b else r["quantity"]
    eff_fixed = lambda r, b: b["fixedCost"] if "fixedCost" in b else number(r["fixed"])
    totals={k:sum(eff_qty(r,b)*b["scenarios"][i]["contribution"]-eff_fixed(r,b) for r,b in zip(costs,budgets))
            for i,k in enumerate(("low","base","high"))}
    expected=sum(eff_qty(r,b)*b["revenue"] for r,b in zip(costs,budgets))
    budget_cost=sum(eff_qty(r,b)*b["scenarios"][1]["cost"] for r,b in zip(costs,budgets))
    need(number(x["canvas"]["revenue"]["amount"])==expected and number(x["canvas"]["cost"]["amount"])==budget_cost,
         "STR-13 画布收入或基档成本未对账")
    decisions={"01":dict(sample=base["independent"],coverage=base["coverage"],researchOnly=base["coverage"]!="baseline"),
               "02":dict(profit=totals,expand=base["coverage"]=="baseline" and all(b["orderable"] for b in budgets))}
    p=x["points"]
    need(p["own"]==base["own"] and p["scope"]==x["scope"] and {r["brand"] for r in p["x"]}<=set(base["brands"]+[base["own"]]),"STR-16 白标或范围")
    return dict(pool=base,dimensions=ten,selfMetrics=metrics,median=median(prices) if prices else None,share=number(market["value"])/number(market["total"]),
                journey=grid,diagnosis={d:x["self"][d]["reading"] for d in SELF},swot=factors,actions=x["actions"],
                bmc=x["canvas"],budgets=budgets,quadrant=points(p),bookKeys=["01","02"],
                books={k:dict(v,pointsHash=digest(p)) for k,v in decisions.items()},source=digest(x))
