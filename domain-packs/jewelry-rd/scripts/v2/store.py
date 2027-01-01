"""三轨复尺。所有坐标和尺寸用 mm，密度另报规划米和净米。"""
from collections import Counter, defaultdict
from decimal import Decimal as D
from .common import axis, data, digest, distinct, need, count, positive, number, required, TIERS

ZONES=("B-L","B-C","B-R","F-L","F-C","F-R")
DENSITY=((2,1,2,2,3,2),(6,2,4,6,4,6),(8,2,8,10,6,10),(10,2,8,12,8,12))
SUPPORT={"pendant":"防缠斜托","ring":"软槽戒托","earrings":"成对耳托","bangle":"独立弧托",
         "bracelet":"限位弧托","set":"分件套托","stone":"中性独托","charm":"浅格限位","sign":"标牌脚座"}
THEMES=data("themes")


def fit(item,limit):
    kind=item["kind"]
    stand=required(item["stand"],"id size payload surface direction")
    need(stand["surface"] in ("soft","neutral") and kind in stand["fits"] and
         kind not in stand.get("forbidden",[]),"E05 接触面或禁配")
    need(kind!="stone" or stand["surface"]=="neutral","E05 石色干扰")
    need(kind!="earrings" or item["pieces"]==2,"E05 耳饰成对")
    need(number(stand["payload"])>=number(item["gross"]),"E05 超载")
    envelope=[positive(a)+number(b) for a,b in zip(stand["size"],item["allowance"])]
    need(len(envelope)==len(limit)==3 and all(a<=b for a,b in zip(envelope,limit)),"E06 含货、标签、取放包络超界")
    need(not any(stand.get(k) for k in ("pin","transfer","scratch","shedding","unstable","glare")),"E05 隔离问题托")
    return dict(serial=item["serial"],use=SUPPORT[kind],stand=stand["id"],envelope=envelope,
                direction=stand["direction"],reason=kind+" · "+stand["surface"])


def display(x):
    theme=THEMES[x["theme"]]
    kind=x["furniture"]
    need(kind in ("flat","vertical","window"),"柜型")
    goods=required(x,"goods width depth height season")["goods"]
    distinct(g["serial"] for g in goods)
    n=count(x.get("columns",len(goods)),1)
    rows=(len(goods)+n-1)//n
    w,d,h=map(positive,[x["width"],x["depth"],x["height"]])
    bounds=[w/n,d/rows,h] if kind=="flat" else [w/n,d,h/rows]
    layouts=[]
    for j,g in enumerate(goods):
        info=fit(g,bounds)
        if kind!="flat":
            need(g["stand"].get("anchorRef"),"高位固定依据")
        info["origin"]=[j%n*bounds[0],j//n*bounds[1] if kind=="flat" else 0,j//n*bounds[2] if kind!="flat" else 0]
        layouts.append(info)
    if kind=="window":
        need(sum(g.get("focus") is True for g in goods)==1 and len(x["sightlines"])==3
             and all(0<=number(p["blockedArea"])<positive(p["maxArea"]) for p in x["sightlines"]),"E07 单焦点与远中近视线")
    previous=set(x.get("prior",[]))
    active={g["serial"] for g in goods}
    return dict(layout=layouts,design=theme,furniture=kind,season=x["season"],remove=sorted(previous-active),
                install=sorted(active-previous),retain=sorted(active&previous),recheck=["空托对光","极值装载","开闭取还","邻件复点"])


def intersects(a,b):
    x,y,w,d=a
    u,v,s,t=b
    return x<u+s and u<x+w and y<v+t and v<y+d


def section(c):
    m=c["measure"]
    for k,n in [("width",3),("depth",3),("height",5)]:
        need(len(m[k])==n,"复尺点缺失")
    width,depth,height=[min(map(positive,m[k])) for k in ("width","depth","height")]
    outer=list(map(positive,c["exterior"]))
    need(len(outer)==3 and all(a<=b for a,b in zip([width,depth,height],outer)),"外廓比实测净空小")
    margin,pad,dx,dy=[number(m[k]) for k in ("margin","padding","gapX","gapY")]
    w,d=(width-2*margin-2*dx)/3,(depth-2*margin-dy)/2
    need(w>2*pad and d>2*pad and w<=positive(m["opening"]) and height>positive(m["base"]),"E06 净空或抽盘口不足")
    limits=[w-2*pad,d-2*pad,height-number(m["base"])]
    slots,placed=[],[]
    need(set(c["zones"])==set(ZONES),"六区缺失")
    for j,key in enumerate(ZONES):
        z=c["zones"][key]
        cols,rows=count(z["columns"],1),count(z["rows"],1)
        cell=[limits[0]/cols,limits[1]/rows,limits[2]]
        need(len(z["items"])<=cols*rows,"E06 超额占位")
        for pos,item in enumerate(z["items"]):
            ix=count(item.get("position",pos))
            rw,rh=count(item.get("spanX",1),1),count(item.get("spanY",1),1)
            need(ix%cols+rw<=cols and ix//cols+rh<=rows,"跨格越界")
            ox=j%3*(w+dx)+pad+(ix%cols)*cell[0]
            oy=(j<3)*(d+dy)+pad+(ix//cols)*cell[1]
            rect=[ox,oy,rw*cell[0],rh*cell[1]]
            need(not any(intersects(rect,ob) for ob in placed+[list(map(number,r)) for r in m["forbidden"]]),"E06 重叠或禁摆")
            placed.append(rect)
            slot=fit(item,[*rect[2:],cell[2]])
            loc="/".join((c["outlet"],c["wave"],c["rev"],c["id"],c.get("face","A"),key,f"{ix+1:02d}"))
            slots.append(dict(slot,zone=key,rect=rect,kind=item["kind"],location=loc))
    density=DENSITY[TIERS.index(c["channelTier"])]
    actual=Counter(s["zone"] for s in slots if s["kind"]!="sign")
    return dict(id=c["id"],theme=c["theme"],style=THEMES[c["theme"]],planningM=D("1.5")*count(c["modules"],1),
                exterior=outer,netM=width/1000,block=[w,d],usable=limits,slots=slots,
                tierTarget=density,deviation=[actual[z]-v for z,v in zip(ZONES,density)])


def ledger(cabs,items):
    mass=defaultdict(lambda:defaultdict(D))
    for i in items:
        for material,grams in i["grams"].items():
            mass[i["ownership"]][material]+=number(grams)
    return dict(sections=len(cabs),planningM=sum(c["planningM"] for c in cabs),
                netM=sum(c["netM"] for c in cabs),skus=len({i["sku"] for i in items}),
                units=len(items),mass=dict(mass),funds=sum(number(i["cost"]) for i in items if i["ownership"]=="sale"))


def plan(x):
    axis(x)
    cabs=required(x,"cabinets inventory wave revision")["cabinets"]
    ids=distinct(c["id"] for c in cabs)
    inv={i["serial"]:i for i in x["inventory"]}
    need(len(inv)==len(x["inventory"]),"实物号重复")
    maps,guide,allitems,per,positions=[],[],[],{},{}
    features=x.get("features",[])
    distinct(f["id"] for f in features)
    wall={}
    for f in features:
        need(f["furniture"] in ("vertical","window") and f["to"] in ids,"立柜或橱窗缺回指")
        need(f["wave"]==x["wave"] and f["revision"]==x["revision"],"B07 焦点换版")
        wall[f["id"]]=dict(to=f["to"],design=display(f))
    bytheme=defaultdict(list)
    for c in cabs:
        need(c["wave"]==x["wave"] and c["rev"]==x["revision"],"B07 柜版漂移")
        sec=section(c)
        maps.append(sec)
        for slot in sec["slots"]:
            if slot["kind"]!="sign":
                positions[slot["serial"]]=slot["location"]
        local=[]
        for z in c["zones"].values():
            for item in z["items"]:
                if item["kind"]=="sign":
                    continue
                row=inv[item["serial"]]
                required(row,"sku grams ownership price tag use contents alternate")
                need(row["ownership"] in ("sale","sample","loan","reserved") and row["cabinet"]==c["id"],"跨柜占用或库存状态")
                need(number(row["price"])==number(row["tag"]) and item["kind"]==row["kind"],"G05 标价或货托不一致")
                need(sum(map(number,row["grams"].values()))<=number(item["gross"]),"B02 材质账超总重")
                local.append(row)
                guide.append(dict(cabinet=c["id"],word=c["theme"],reason=row["use"],
                                  next=ids[(ids.index(c["id"])+1)%len(ids)],status=row["ownership"],
                                  serviceOnly=row["ownership"]!="sale",pricing=row["pricing"],
                                  avoid=row["avoid"],**{k:row[k] for k in ("sku","use","tag","contents","alternate")}))
        need(local,"空柜")
        per[c["id"]]=ledger([sec],local)
        bytheme[c["theme"]]+=local
        allitems+=local
    distinct(i["serial"] for i in allitems)
    need({r["serial"] for r in allitems}=={k for k,v in inv.items() if v.get("cabinet")},"账物不平")
    themes={k:ledger([c for c in maps if c["theme"]==k],v) for k,v in bytheme.items()}
    total=ledger(maps,allitems)
    need(sum(t["units"] for t in themes.values())==total["units"],"主题汇总错")
    for feature in features:
        for good in feature["goods"]:
            need(good["serial"] not in positions and good["linkSku"] in {r["sku"] for r in allitems if r["cabinet"]==feature["to"]},"展示样重复占用或无下柜货")
    distinct(g["serial"] for f in features for g in f["goods"])
    for sec in maps:
        sec["wall"]={name:v for name,v in wall.items() if v["to"]==sec["id"]}
        skus=per[sec["id"]]["skus"]
        sec["density"]=dict(planning=D(skus)/sec["planningM"],net=D(skus)/sec["netM"])
    base=digest([x["wave"],x["revision"],maps,allitems,x["inventory"]])
    proof=x.get("inspection",{})
    checks=dict(space=set(proof.get("floor",[]))==set(ids) and bool(proof.get("pathRef")),
                ledger=proof.get("ledgerHash")==digest(total),
                fit=bool(proof.get("trials")) and set(proof["trials"])=={i["serial"] for i in allitems}
                and all(count(v["cycles"],1) and count(v["contacts"])==0 and v["ref"] for v in proof["trials"].values()),
                guide=proof.get("trainingHash")==digest(guide) and all(i["alternate"]!=i["sku"] for i in guide),
                version=proof.get("base")==base and proof.get("retired")==x.get("previous"))
    if x.get("receive"):
        need(all(checks.values()),"收货门禁 "+",".join(k for k,v in checks.items() if not v))
    lines=[dict(location=positions[i["serial"]],**{k:i[k] for k in ("sku","serial","pricing","ownership","grams","cost")}) for i in allitems]
    views={"space":maps,"operations":dict(total=total,byTheme=themes,byCabinet=per,lines=lines,
                                          stock=[{k:i[k] for k in ("serial","sku","ownership","grams","cost")} for i in inv.values() if not i.get("cabinet")]),
           "guide":guide}
    audience=x["audience"]
    return dict(base=base,wave=x["wave"],revision=x["revision"],audience=audience,view=views[audience],
                checks=checks,changed=base!=x.get("previous"),simulation=not all(checks.values()))
