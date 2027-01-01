"""柜位版本独立评分、渠道冲突、跨柜资源与补货。"""
from decimal import Decimal as D
from itertools import combinations
from .common import TIERS, axis, count, data, digest, distinct, need, number, positive, required

WEIGHTS = dict(demand=25,difference=20,contribution=25,supply=15,cabinet=15)
ROLES = ("couture","image","volume","traffic")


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


def diagnose(x):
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
