"""VI 03/05/06. Calculations are review inputs, never release signatures."""
import datetime as dt
import re
from decimal import Decimal as D, ROUND_CEILING
from .common import (need, required, distinct, data, evidence, digest, parse, number, count,
                     positive, TIERS, UNKNOWN)
from .cards import standards

LIBRARIES = {"CRAFT":"craft", "CAD":"cad", "DES":"design", "MKT":"gtm", "LAY":"layout"}


def lookup(key):
    name=LIBRARIES[key.split("-")[0]]
    rows=data(name)["risks"]
    need(key in rows,"未登记的风险")
    return rows[key]


def findings(x,root,name):
    """Evidence of failure is actionable. Missing feedback never grants approval."""
    rows=data(name)["risks"]
    result=[]
    for note in x.get("findings",[]):
        required(note,"id observation proof")
        key=note["id"]
        need(key in rows,"风险域冲突")
        raw=evidence(root,note["proof"],context=x)
        need(note["observation"] in raw.decode(),"证据不含该观察")
        result.append(dict(rows[key],observation=note["observation"],proof=digest(raw)))
    distinct(a["id"] for a in result)
    return result


def compliance(x):
    rule=required(x["standard"],"batchDate saleDate category")
    need(rule["category"]=="precious" or rule.get("nonPreciousBasis"),"须核纯度标识适用性")
    return standards(rule)


def decide(r):
    required(r,"form material feature service load batch envelope massCap")
    shell=r["form"]=="shell"
    need(r["form"] in ("shell","sheet","solid","lattice") and r["load"] in ("bearing","decorative"),"路线分类")
    qty=count(r["batch"],1)
    need(len(r["envelope"])==3 and all(positive(v) for v in r["envelope"]),"三轴外廓")
    choices=[]
    if r["load"]=="bearing" or set(r["service"])&{"resize","deepRepair","impact"}:
        need(not shell,"承力、改圈或深修不得用超薄电铸壳")
    if shell:
        need(r.get("drain") is True and r.get("removableCore") is True,"核脱芯、排液与通口")
        choices.append("electroform")
    elif r["form"]=="sheet":
        need(not r.get("deepUndercut"),"片壳深倒扣退回分件")
        if r.get("canSplit") and r.get("seamAllowed") and qty>=count(r["toolBreakEven"],1):
            choices.append("press")
        if r.get("flat"):
            choices.append("stamp" if qty>=count(r["toolBreakEven"],1) else "laser")
    elif r["form"]=="lattice":
        need(r.get("evacuate") is True,"粉末无法清除")
        choices.append("metalPrint")
    else:
        choices.append("cast")
    if not shell and r.get("accessible") and r.get("fixture") and r.get("stockVerified"):
        choices.append("CNC")
    return choices


def craft(x,root):
    d=data("craft")
    library=d["catalog"]
    keys=distinct(x["codes"])
    need(keys and set(keys)<=library.keys(),"工序或纠偏索引")
    selections={k:library[k] for k in keys}
    if x.get("operation")=="lookup":
        return dict(entries=selections,families=d["families"],
                    sections={k:d["sections"][k] for k in x.get("sections",[])},status=UNKNOWN)
    r=x["recipe"]
    missing=[k for k in "form material feature service load batch envelope massCap".split() if not r.get(k)]
    if missing:
        return dict(missing=missing,options=["cast","press","electroform","laser","CNC","metalPrint"],
                    status=UNKNOWN,approved=False)
    options=decide(r)
    need(r["route"] in options,"硬化是工步，成形路线不匹配")
    mount=None
    if "mount" in x:
        from .visual import craft as private_reference
        mount=private_reference(x,root)
        lo,hi=mount["record"]["limits"]
        need(mount["record"]["unit"]==r["unit"] and number(lo,None)<=number(r["measured"],None)<=number(hi,None),
             "工厂同版实测或单位越界")
    spec=compliance(x)
    for row in findings(x,root,"craft"):
        need(False,row["id"]+" "+row["repair"])
    seq=distinct(r["steps"])
    need(seq and seq[0]==r["route"],"先成形再处理")
    for hot in ("cast","weld","anneal","fire","enamel","braze"):
        for cold in ("harden","set","glue","plate","seal"):
            need(hot not in seq or cold not in seq or seq.index(hot)<seq.index(cold),"热序反转，退回重排")
    if r.get("clasp"):
        c=r["clasp"]
        need(positive(c["boreMin"])>=positive(c["terminalMax"])+positive(c["margin"]),"链尾含公差无法通过")
        required(c,"closure loadTest")
    if r["form"]=="shell":
        vol=positive(r["areaMm2"])*positive(r["meanWallMm"])
        need(positive(r["wallMin"])>=positive(r["factoryMin"]) and number(r["wallMin"])<=number(r["meanWallMm"]),"最薄点不足")
    else:
        vol=positive(r["netMm3"])
    mass=vol*positive(r["density"])/1000+number(r["accessoryG"])
    need(mass<=positive(r["massCap"]),"超克重，退回改结构")
    b=x["batch"]
    good=count(b["accepted"],1)
    need(good<=r["batch"],"良品分母")
    loss=sum(number(b[k])*sign for k,sign in
             zip(("opening","input","delivered","recovered","closing"),(1,1,-1,-1,-1)))
    need(loss>=0 and not b.get("lossIncluded"),"料账不平或重复计耗")
    fees=sum(number(b[k]) for k in ("tool","labor","consumables","inspection","rework"))
    work=max(number(b["minimum"]),fees)/good
    cost=(mass+loss/good)*positive(b["price"])+work+number(b["stonesPerItem"])
    proofs={k:digest(evidence(root,v,context=x)) for k,v in x.get("measurements",{}).items()}
    return dict(entries=selections,reference=mount,options=options,steps=seq,netG=mass,lossG=loss,
                workPerItem=work,costPerItem=cost,standard=spec,evidence=proofs,
                status=UNKNOWN,needs=["密度与实重","截面与测点","排液与热序试片","成色标识与链扣寿命"],
                revision=digest(x),invalidate=["B04","D02","C02","F04","XDeck"])


def focus(f):
    for k in ("main_contour","featured_craft"):
        value=f[k]
        need((not value and k=="featured_craft") or
             (isinstance(value,str) and value.strip() and not re.search(r"[+、,，/与和]|以及",value)),"焦点超支")
    parts=f["accents"]
    need(len(parts)<=2 and len(f.get("accentMaterials",parts))<=2,"辅色超支")
    distinct(p["color"] for p in parts)
    pixels=f["projection"]
    denom=count(pixels["frame"],1)-sum(count(pixels[k]) for k in ("holes","background","skin","shadow","plainChain"))
    areas=pixels["visible"]
    need(denom>0 and len(areas)==1+len(parts) and sum(count(a,1) for a in areas)==denom,"投影分母或高光重复扣除")
    shares=[positive(p["area_pct"]) for p in [f["primary"],*parts]]
    need(all(a*100==s*denom for a,s in zip(areas,shares)),"投影面积不合")
    need((not parts and shares==[100] and f["color_mode"]=="单色") or
         (parts and 70<=shares[0]<=85 and 15<=sum(shares[1:])<=30),"主辅色预算")
    return dict(visible=denom,pct=shares)


def score(stage,reviews,weights,open_items,missing):
    need(stage in ("草图","三视图"),"评审关")
    distinct(r["reviewer"] for r in reviews)
    veto=any(any(r["scores"].get(k) is not None and count(r["scores"][k])<=2
                 for k in ("D01","D04","D07","D09","D10")) for r in reviews)
    if veto or any(item.startswith("否") for item in open_items):
        return dict(decision="否决重构")
    if (not reviews or missing or any(item.startswith("补") for item in open_items)
        or any(any(r["scores"].get(k) is None for k in weights) for r in reviews)):
        return dict(decision="待补证",missing=missing)
    for r in reviews:
        need(r["scores"].keys()==weights.keys() and all(count(n)<=5 for n in r["scores"].values()),"十维尺范围")
    for k in weights:
        marks=[r["scores"][k] for r in reviews]
        if max(marks)-min(marks)>=2:
            return dict(decision="待补证",arbitration=k)
    totals=[sum(D(r["scores"][k])*v["weight"]/5 for k,v in weights.items()) for r in reviews]
    floor=80 if stage=="草图" else 85
    eligible=min(totals)>=floor and not open_items and all(
        n>=(4 if k in ("D01","D04","D09") else 3) for r in reviews for k,n in r["scores"].items())
    decision=("母型重构" if min(totals)<70 else "返修" if not eligible else
              "自审" if len(reviews)==1 else stage+"通过")
    return dict(decision=decision,totals=[format(v,".1f") for v in totals])


def design(x,root):
    d=data("design")
    c=x["card"]
    need(c["schema_version"]=="C-design-0.1" and d["card"].keys()<=c.keys(),"设计 JSON 卡")
    required(c,"brief motif theme geometry hidden_faces wear originality card_id")
    need(c["decision"] in ("待补证","待审",None) and not c["review"].get("open_issues"),"不得预签评审或跳过未闭环项")
    need(c["review"].get("weighted_total") is None and not c["review"].get("veto_ids"),"不得预签分数或藏匿否决")
    stage=c["stage"]
    names=("grammar","extension","eastern","palette")
    need(all(count(x[k],1)<=len(d[k]) for k in names),"设计选项越界")
    selected={k:d[k][x[k]-1] for k in names}
    required(c["motif"],"anchors mutable translations")
    texture=x["texture"]
    need(re.fullmatch("(T|AS)[0-9]{2}",texture) and texture in data("craft")["catalog"],"画前肌理依据")
    selected["texture"]=data("craft")["catalog"][texture]
    required(c["brief"],"category")
    required(c["hidden_faces"],"back contact service")
    required(c["wear"],"support motion hazards_to_test")
    required(c["geometry"],"envelope_mm surface light_path")
    need(c["theme"].get("structural_metaphor"),"缺东方结构转译")
    budgets=[focus(c["focus_budget"])]
    if x.get("reversible"):
        budgets.append(focus(x["backFace"]))
    refs={k:digest(evidence(root,v,context=x)) for k,v in c["evidence"].items() if v}
    want=set("sketch silhouette_actual_size worn_mockup sections back motion_or_support far_3m near_15cm".split())
    if stage=="三视图":
        want.update(("views_front_side_top","gray_model","swatches"))
        prev=x["sketchJob"]
        need(prev["card"]["stage"]=="草图" and prev["card"]["card_id"]==c["card_id"] and
             all(x[k]==prev[k] for k in ("tenantId","projectId","object")) and
             c["previous_review"]==digest(prev) and design(prev,root)["decision"]=="草图通过","缺同源草图关")
    missing=sorted(want-refs.keys())
    orig=c["originality"]
    drafts=distinct(digest(evidence(root,v,context=x)) for v in orig["draft_evidence"])
    if len(drafts)<3 or not orig.get("search_scope") or not orig.get("nearest_comparisons") or orig.get("risk")!="已核清":
        missing.append("三案原创检索与争议")
    problems=findings(x,root,"design")
    if len(set(refs.values()))!=len(refs):
        missing.append("分项图证不可复用同件")
    if not c["originality"].get("source_log"):
        missing.append("原创来源")
    need(not c["wear"].get("fit_result") or "sample" in refs,"无样件不可声明试戴结果")
    reviews=[]
    for proof in x["reviews"]:
        r=parse(evidence(root,proof,["read","review"],x))
        need(r["cardHash"]==digest(c) and r["stage"]==stage,"评审串版")
        required(r,"reviewer observations scores")
        need(set(r["observations"])==set(d["dimensions"]) and all(isinstance(t,str) and t.strip() and
             t not in ("通过","passed","ok") for t in r["observations"].values()),"十维须有独立观察")
        reviews.append(r)
    outcome=score(stage,reviews,d["dimensions"],[a["inspect"] for a in problems],missing)
    return dict(outcome,selection=selected,projection=budgets,proofs=refs,issues=problems,
                revision=digest(x),sample=UNKNOWN,rightsCleared=False)


def live_records(event):
    end=dt.date.fromisoformat(event["end"])
    if end<dt.date(2026,2,1) or event["kind"]!="直播电商":
        return {"basis":"另核适用依据"}
    try:
        until=end.replace(year=end.year+3)
    except ValueError:
        until=dt.date(end.year+3,3,1)
    need(set(event["records"])=={"核验","审核","纠错"} and dt.date.fromisoformat(event["retainThrough"])>=until,
         "直播电商核验、审核、纠错至少留三年，不含营销线索")
    return dict(minimumThrough=until.isoformat(),records=event["records"])


def attribution(budget,contribution,retain,probability,cohort):
    need(retain<100 and probability<=100,"比例超限")
    cap=contribution*(1-retain/100)
    result=dict(unit_contribution_cny=contribution,max_incremental_order_cost_cny=cap,
                breakeven_incremental_orders=int((budget/contribution).to_integral_value(rounding=ROUND_CEILING)),
                max_booking_cost_cny=cap*probability/100)
    if cohort:
        if not cohort.get("comparable") or not cohort.get("mature"):
            return dict(result,state="仅关联，冻结扩量")
        counts={}
        all_ids=[]
        for key in ("testBefore","testAfter","controlBefore","controlAfter"):
            orders=cohort[key]
            ids=distinct(a["receipt"] for a in orders)
            need(all(ids) and all(type(a["refund"]) is bool for a in orders),"净单凭据")
            all_ids.extend(ids)
            counts[key]=sum(not a["refund"] for a in orders)
        distinct(all_ids,"跨组小票重复")
        inc=counts["testAfter"]-counts["testBefore"]-counts["controlAfter"]+counts["controlBefore"]
        net=inc*contribution-budget
        over=inc*cap<budget
        result.update(netOrders=counts,incremental=inc,net=net,roi=net/budget,
                      state=("暂停重测" if cohort.get("previousOver") else "停止扩量") if over else "待复核")
    return result


def gtm(x,root):
    d=data("gtm")
    c=x["card"]
    need(c["block"]=="G" and c["card_id"] and c["input"].keys()==d["card"]["input"].keys(),"G JSON 身份")
    i,o=c["input"],c["output"]
    need(o.keys()==d["card"]["output"].keys(),"G JSON 交付字段")
    required(i,"series_theme selling_points audience launch_date pricing_mode budget_band")
    low,high=map(number,i["price_band_cny"])
    need(low<=number(i["unit_scenario"]["net_cny"])<=high,"主款净额不在预算带")
    required(o,"brief goal trust_assets o2o stop_and_resume platform_mix")
    tier=i["tier"]
    need(tier in TIERS and tier==x["channelTier"],"跨级分卡")
    need(count(x["series"],1)<=6,"系列越界")
    series=d["series"][x["series"]-1]
    b=positive(i["budget_cny"])
    creator=number(i["creator_pool_cny"])
    need(creator<=b,"达人池重复或超支")
    costs={}
    for field,total in (("channel_pct",b),("creator_pct",creator)):
        split=o[field]
        need(split.keys()==d["card"]["output"][field].keys() and sum(number(v) for v in split.values())==100,"四维分配")
        costs[field]={k:total*number(v)/100 for k,v in split.items()}
    launch=dt.date.fromisoformat(i["launch_date"])
    need(x["standard"]["saleDate"]==i["launch_date"],"标准适用日漂移")
    schedule=o["timeline"]
    need(len(schedule)==4 and sum(number(p["budget_pct"]) for p in schedule)==100,"阶段预算")
    for event,offset in zip(schedule,(-30,-14,0,30)):
        required(event,"owner deliverable gate")
        need(event["phase"]==("T-0" if not offset else f"T{offset:+d}") and
             dt.date.fromisoformat(event["date"])==launch+dt.timedelta(days=offset),"排期相对上市日")
    offline=o["offline"]
    required(offline,"format invite visual_and_refreshments route offer forbidden")
    limit=count(offline["sessions"])*count(offline["groups_per_session"])
    need(count(offline["max_bookings"])==limit,"容量须按场次重算")
    text=" ".join(str(offline[k]) for k in offline if k!="forbidden")+" "+str(o["brief"])
    need(not re.search("强制加微|强制授权|稳赚|永远保值|抗通胀必升值|千足金|万足金",text),"MKT-01 权益或宣称越界")
    need(not (tier in TIERS[:2] and re.search("喇叭|倒计时|地贴|低价叫卖|甩卖",text)) and
         not (tier==TIERS[-1] and re.search("重装|大型搭建|封场|重资产",text)),"跨级线下禁令")
    unit=i["unit_scenario"]
    net=positive(unit["net_cny"])
    gross=net-number(unit["goods_cost_cny"])
    contribution=gross-number(unit["variable_cost_cny"])
    need(net>=number(unit["min_allowed_net_cny"]) and gross*100>=net*number(i["min_gross_margin_pct"])
         and contribution>0 and not x.get("duplicateCommission"),"底价、最低毛利、贡献或佣金")
    kpi=o["kpi"]
    probability=number(kpi["assumed_incremental_orders_per_booking_pct"])
    stats=attribution(b,contribution,number(i["retain_pct"]),probability,x.get("orders"))
    for k in ("unit_contribution_cny","max_incremental_order_cost_cny","breakeven_incremental_orders","max_booking_cost_cny"):
        need(kpi.get(k) is None or number(kpi[k])==stats[k],"KPI 与反算不符 "+k)
    review=o["review"]
    need(review["release_ready"] is False and not review["passed"],"禁自签发布")
    need(not re.search("保本|稳赚|治失眠|护心|转运改命|永远保值|个人收款码",str(o["platform_mix"])),"MKT 传播违规")
    scope=list(review["required"])
    need(not review["failed"] and not x.get("rightsRevoked"),"未解决失败或撤权")
    need(not x.get("forcedConsent") and not x.get("tiedReview") and not x.get("tiedFollow"),"服务与营销强绑")
    if tier=="CT-M2" and "中庭" in text:
        need(count(x["samples"],1) and limit and not x.get("overdue"),"中庭无样无座或等待逾期")
    if tier=="CT-M4" and x.get("incrementalServiceCost") is not None:
        need(number(x["incrementalServiceCost"])<=stats["max_incremental_order_cost_cny"],"取消付费引流")
    if "gold" in x:
        price=x["gold"]
        required(price,"financeVersion effectiveAt channels obligations action")
        need(set(price["channels"])=={"store","commerce","live","service","POS"} and
             set(price["channels"].values())=={price["financeVersion"]} and
             price["obligations"]=="honor" and price["action"] in ("rise","fall","volatile"),"金价版本、承诺或换价动作")
        need(net-number(price["replacement"])-number(unit["variable_cost_cny"])>0,"重置成本止损")
    for group in review["not_applicable"]:
        required(group,"reason ids")
        scope.extend(group["ids"])
    need(set(distinct(scope))==d["risks"].keys(),"MKT 缺项或冲突")
    opened=list(review["required"])
    for rec in review["evidence_refs"]:
        obj=parse(evidence(root,rec["proof"],["read","review"],x))
        need(obj["id"]==rec["id"] and obj["input"]==digest(i) and obj["role"]==rec["role"] and
             obj["date"]==rec["date"] and obj["observations"],"复核证据不匹配")
    problems=findings(x,root,"gtm")
    pending=[]
    for p in o["platform_mix"]:
        required(p,"platform tactic next_action check")
        key=p["platform"]
        need(key in d["platforms"],"未定义平台")
        if not p.get("policy"):
            pending.append(key)
        else:
            rule=parse(evidence(root,p["policy"],["read","review"],x))
            need(rule["platform"]==key and rule["tactic"]==p["tactic"] and
                 dt.date.fromisoformat(rule["checked"])<=dt.date.today() and
                 dt.date.fromisoformat(rule["checked"])<=launch<=dt.date.fromisoformat(rule["until"]) and
                 rule["source"] and rule["reviewer"],"平台口径过期或串用")
    if x.get("publish"):
        need(not pending,"平台待复核，禁止发布")
        need(False,"仅审营销方案，不执行发布")
    required(o["o2o"],"hooks events primary_rule dedup_key window_days control privacy refund")
    count(o["o2o"]["window_days"],1)
    need(not x.get("withdrawnConsent") or x.get("suppressed") is True,"撤回同意后必须抑制触达")
    return dict(series=series,goldAction=d["ops"]["gold"][["rise","fall","volatile"].index(x["gold"]["action"])] if x.get("gold") else None,
                tier=d["tier"][tier],platforms={p["platform"]:d["platforms"][p["platform"]] for p in o["platform_mix"]},
                ops={k:d["ops"][k] for k in x.get("ops",[])},stages=d["stages"],budget=costs,
                standard=compliance(x),kpi=stats,capacity=limit,waitlist=max(0,count(x.get("bookings",0))-limit),
                capacityGap=limit*stats["max_booking_cost_cny"]<b,live=[live_records(a) for a in x.get("live",[])],
                issues=problems,open_checks=sorted(set(opened+review["failed"]+[a["id"] for a in problems])),
                pendingPlatforms=pending,release_ready=False,revision=digest(x))


def inspect_register(x,root,vault,pin,name,work):
    """Independent observations keyed by the defect itself. Never accept a submitted result."""
    from .common import safe,read,stamp,now
    from .visual import identity
    need(vault and pin,"必须独立复核")
    target=safe(vault)
    need(not target.is_relative_to(safe(root)) and not safe(root).is_relative_to(target),"授权根须隔离")
    raw=read(target/"production-review.json")
    need(digest(raw)==pin,"复核摘要不符")
    receipt=parse(raw)
    required(receipt,"reviewer author at validTo records")
    need(identity(receipt)==identity(x) and receipt["author"]!=receipt["reviewer"]
         and receipt["domain"]==name and receipt["job"]==digest(x) and receipt["work"]==digest(work)
         and stamp(receipt["at"])<=now()<stamp(receipt["validTo"]) and not receipt.get("revoked"),"复核身份、时效或版本")
    rows=data(name)["risks"]
    observations=receipt["records"]
    need(set(observations)=={digest(r["reject"]) for r in rows.values()},"未逐项核对")
    for rule in rows.values():
        item=observations[digest(rule["reject"])]
        required(item,"area observation proof")
        proof=evidence(root,item["proof"],["read","review"],x)
        need(item["observation"] not in ("通过","ok","passed") and item["observation"].encode() in proof,"缺实测记录")
        if count(item["occurrences"]):
            need(False,rule["id"]+" "+rule["reject"]+" → "+rule["repair"])
    return dict(proof=pin,checked=len(rows),release=False)
