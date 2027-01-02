"""独交卡的领域读数。自动检查与人工签核分开，禁止从模拟推定实测。"""
import datetime
import json
from collections import Counter
from decimal import Decimal as D
from itertools import product
from statistics import median
from .common import ROOT, axis, count, data, digest, distinct, evidence, need, number, positive, read, required, UNKNOWN
from .strategy import finance
from .store import display

STANDARDS_REGISTRY = ROOT / "references/standards-registry.json"


def load_standards_registry():
    return json.loads(read(STANDARDS_REGISTRY))


def standards(x):
    date = datetime.date.fromisoformat(x["saleDate"])
    need(x["category"] in ("jewelry", "precious"), "须核适用范围")
    reg = load_standards_registry()
    by_id = {s["id"]: s for s in reg["standards"]}
    out = []
    for key in ("28480", "11887"):
        sw_cfg = reg["mandatorySwitches"][key]
        if x["category"] not in sw_cfg["appliesToCategories"]:
            continue
        old_std = by_id[sw_cfg["oldId"]]
        new_std = by_id[sw_cfg["newId"]]
        start = new_std["effectiveDate"]
        switch = datetime.date.fromisoformat(start)
        cutoff_str = new_std.get("legacyStockSellUntil")
        batch = datetime.date.fromisoformat(x.get("batchDate", x["saleDate"]))
        need(batch <= date, "生产或进口日期晚于适用日")
        if cutoff_str:
            cutoff = datetime.date.fromisoformat(cutoff_str)
            transition = batch < switch <= date < cutoff
        else:
            transition = False
        live = date >= switch and not transition
        version = new_std["code"] if live else old_std["code"]
        chosen = x.get("versions", {}).get(key)
        need(not chosen or chosen == version, "G07 标准版本与适用日冲突 " + version)
        if transition:
            status_text = f"过渡期，{start} 前合规库存可售至 {cutoff_str}"
        elif live:
            status_text = "已实施"
        else:
            status_text = "实施前预警"
        amendment = None
        if not live and old_std.get("amendments"):
            amendment = old_std["amendments"][0].get("label")
        entry = dict(
            version=version,
            effective=start,
            oldBatchCutoff=cutoff_str,
            status=status_text,
            amendment=amendment,
            upcomingVersion=None if live else new_std["code"],
            source=new_std["officialSource"],
        )
        if not cutoff_str and live and batch < switch:
            entry["transitionNote"] = (
                f"{new_std['code']} 未公告实施后旧库存销售宽限期，旧批次须按届时监管细则与检测机构确认"
            )
        out.append(entry)
    return dict(
        standards=out,
        registryVersion=reg["schemaVersion"],
        warning="逐产品核地域、适用范围、实施过渡与检测依据。日期提示不构成合格结论。",
    )


def anchor(x):
    need(x["grammar"] in ("顶奢极简","东方意境") and len(x["borrow"])<=1,"主语法冲突")
    need(len(x["fixed"])>=2 and x["handedness"]==x["referenceSide"],"锚点或镜像")
    for k,v in x["fixed"].items():
        low,high=map(number,v)
        need(low<=number(x["measured"][k])<=high,"锚点变形 "+k)
    votes=x["blind"]
    distinct(v["reader"] for v in votes)
    need(votes and all(not v["logo"] and v["view"]==x["view"] for v in votes),"盲测污染")
    rate=D(sum(v["choice"]==x["object"] for v in votes))/len(votes)
    need(rate>=positive(x["minimum"]),"剪影辨识不足")
    need(len(set(x["changed"]))<=1 and not set(x["changed"])&set(x["fixed"]),"一次只改一个非冻结项")
    return dict(blindRate=rate,ratio=positive(x["width"])/positive(x["height"]),freeze=digest([x[k] for k in ("object","rev","fixed","grammar","handedness")]))


def threading(x):
    rows=[]
    for chain,loop,direction in product(x["chains"],x["loops"],("forward","reverse")):
        parts=chain["parts"]
        need(set(parts)>={"body","clasp","tag","ring","weld"},"D04 缺全链端件")
        path=loop[direction]
        need(path,"D04 内弯路径")
        limiting=min((positive(a)-number(loop["tolerance"])-positive(b)-number(chain["tolerance"]),k)
                     for p in path for k,component in parts.items() for a,b in zip(p,component,strict=True))
        need(limiting[0]>0,"D04 卡点 "+limiting[1])
        rows.append(dict(chain=chain["id"],loop=loop["id"],direction=direction,clearance=limiting[0],limiter=limiting[1]))
    need(rows,"D04 无组合")
    return dict(matrix=rows,physical=UNKNOWN,scope="只验几何，实链正反穿与取下另签")


def research(k,x):
    rows=required(x,"observations")["observations"]
    if k in ("A05","A06") and "events" in rows[0]:
        distinct((r["person"],r["task"]) for r in rows)
    else:
        distinct(r["id"] for r in rows)
    if k=="A01":
        need(all(r["scope"]==x["scope"] and r["unit"]==x["unit"] for r in rows),"容量分母不一致")
        total=sum(number(r["value"]) for r in rows)
        need(total<=positive(x["market"]),"容量越界")
        return dict(size=total,share=total/positive(x["market"]))
    if k in ("A02","A10"):
        need(all(r["basis"]==x["basis"] for r in rows),"价格不可比")
        units={r["operator"] for r in rows}
        need(k!="A10" or len(units)>=3,"行情不足三源")
        prices=sorted(positive(r["amount"])*positive(r["fx"])/positive(r["quantity"]) for r in rows)
        return dict(range=[prices[0],median(prices),prices[-1]],independent=len(units),partial=k=="A02" and len(units)<5)
    if k in ("A03","A04","A08","A09"):
        field={"A03":"process","A04":"features","A08":"priorArt","A09":"restricted"}[k]
        common={r["id"]:sorted(set(r[field])&set(x["candidate"])) for r in rows}
        need(k!="A09" or not any(common.values()),"A09 准入待审")
        return dict(intersections=common,review=[i for i,v in common.items() if v],legalOpinion=False)
    if k in ("A05","A06"):
        if "events" in rows[0]:
            from .strategy import journey
            need(all(r["role"] in (("wearer",) if k=="A05" else ("payer","receiver","veto","decision")) for r in rows),"访谈角色越界")
            paths=journey(rows)
            return dict(tasks=len(rows),journey={k:paths[k] for k in sorted({r["group"] for r in rows})})
        need(all(r["role"]==("wearer" if k=="A05" else "payer") for r in rows),"付款与佩戴角色混淆")
        return dict(budget=median(positive(r["budget"]) for r in rows),objections=dict(Counter(r["objection"] for r in rows)))
    need(all(number(r["base"])>0 and r["window"]==x["window"] for r in rows),"趋势基期")
    growth=[number(r["current"])/positive(r["base"])-1 for r in rows]
    return dict(medianChange=median(growth),counterexamples=sum(g<=0 for g in growth))


def business(k,x):
    if k in ("B04","B05","B06"):
        return finance(x)
    if k=="B01":
        scores={a:sum(number(s)*number(x["weights"][i]) for i,s in enumerate(v)) for a,v in x["alternatives"].items()}
        need(scores and sum(map(number,x["weights"]))==1 and all(len(v)==len(x["weights"]) for v in x["alternatives"].values()),"定位权重")
        return dict(priority=sorted(scores,key=scores.get,reverse=True),scores=scores)
    if k=="B02":
        cap=(positive(x["ceiling"])-number(x["fee"]))/positive(x["retailGram"])
        need(positive(x["billGrams"])<=cap,"B02 超预算")
        return dict(maxGrams=cap,paid=positive(x["billGrams"])*positive(x["retailGram"])+number(x["fee"]))
    if k=="B03":
        rows=x["skus"]
        distinct(r["sku"] for r in rows)
        tally=Counter(r["role"] for r in rows if r["available"]>0)
        need(tally,"无可售货盘")
        return dict(roles=dict(tally),ratio={key:D(n)/sum(tally.values()) for key,n in tally.items()})
    a,b=x["base"],x["next"]
    changes={k:[a.get(k),b.get(k)] for k in a.keys()|b.keys() if a.get(k)!=b.get(k)}
    need(changes and x["baseHash"]==digest(a),"B07 旧基线")
    return dict(delta=changes,stale=sorted({v for key in changes for v in x["dependents"][key]}))


def design(k,x):
    if k=="C06":
        return anchor(x)
    if k in ("C01","C02"):
        keep=set(x["observed"])-set(x["forbidden"])
        need(keep and set(x["invariants"])<=keep,"母题缺失或禁用")
        return dict(retain=sorted(keep),missing=sorted(set(x["reference"])-keep))
    if k=="C04":
        valid=[r["process"] for r in x["routes"] if x["material"] in r["supports"] and number(r["cost"])<=number(x["cap"])]
        need(valid,"无可用工艺")
        return dict(routes=valid)
    if k=="C05":
        need(len(x["sample"])==len(x["lab"])==3 and x["light"]==x["referenceLight"],"色样观察条件")
        delta=sum((number(a,None)-number(b,None))**2 for a,b in zip(x["sample"],x["lab"])).sqrt()
        need(delta<=number(x["limit"]),"色样超限")
        return dict(deltaE76=delta)
    ratio=positive(x["width"])/positive(x["height"])
    need(positive(x["low"])<=ratio<=positive(x["high"]),"长宽比")
    return dict(ratio=ratio,negativeArea=number(x["void"])/(positive(x["width"])*positive(x["height"])))


def engineering(k,x):
    if k=="D04":
        return threading(x)
    if k in ("D01","D03","D06"):
        key={"D01":"outline","D03":"dimensions","D06":"walls"}[k]
        if k=="D03":
            need(not x.get("envelopeAsSurface") and set(x["views"])>={"front","top","side"},"POOL-001 极位包络不作实面")
        margins={p["id"]:min(number(p["actual"])-number(p["min"]),number(p["max"])-number(p["actual"]))-number(p["tolerance"]) for p in x[key]}
        need(margins and min(margins.values())>=0,"尺寸公差越界")
        return dict(margins=margins)
    if k=="D02":
        need(x["common"] and x["variants"],"缺模块族谱")
        return dict(family={sku:distinct(x["common"]+parts) for sku,parts in x["variants"].items()})
    if k=="D05":
        total=sum(positive(p["mass"]) for p in x["parts"])
        center=sum(positive(p["mass"])*number(p["x"],None) for p in x["parts"])/positive(total)
        need(abs(center-number(x["pivot"],None))<=number(x["offset"]),"重心偏移")
        return dict(centerX=center)
    if k=="D07":
        need(all(positive(r["maxHeat"])>=number(x["heat"]) and positive(r["seat"])>=positive(r["size"]) for r in x["stones"]),"石位或热史")
        return dict(ct=sum(positive(r["ct"])*count(r["quantity"],1) for r in x["stones"]))
    if k in ("D08","D09"):
        need(x.get("renderScope","engineering") in ("engineering","transparent-anchor","orthographic","product-gradient","product-video","exploded-video"),"非产品渲染")
        need(x["solver"] and not count(x["openEdges"]) and not count(x["overlap"]),"白模开口或交叠")
        predicted=sum(positive(r["volume"])*positive(r["density"])/1000 for r in x["parts"])
        if x.get("theoreticalWeightOnly") and x.get("weighed") is None:
            return dict(grams=predicted,deviation=None,theoreticalWeightOnly=True,verificationLabel="待打样实测复核")
        gap=abs(predicted-positive(x["weighed"]))/positive(x["weighed"])
        need(gap<=number(x["tolerance"]),"未舍入偏差超限")
        return dict(grams=predicted,deviation=gap)
    if k=="D10":
        need(x["engineeringMaturity"] in ("ENG-M4","ENG-M5","ENG-M6","ENG-M7") and x["bom"]==x["factoryBom"],"工厂交接错版")
        return dict(fingerprint=digest(x["bom"]),production=False)
    size=count(x["sample"],1)
    defects=count(x["rejects"])+count(x["rework"])
    rate=D(size-defects)/size
    need(rate>=number(x["floor"]) and not x["critical"],"样件或良率未过")
    if k=="D12":
        need(x["engineeringMaturity"]=="ENG-M7" and x["authorization"]=="V2","量产另签")
    return dict(firstPass=rate,production=False)


def packaging(k,x):
    if k in ("E05","E06","E07"):
        need(k!="E07" or x["furniture"]=="window","橱窗柜型")
        return display(x)
    if k in ("E01","E03"):
        need(x["logoHash"]==x["approved"] and x["name"] in x["permitted"],"原标或名称")
        space=min(map(number,x["clearance"]))
        need(space>=number(x["minimum"]),"标志净空")
        return dict(clearance=space)
    if k=="E02":
        margins=[positive(a)-positive(b)-2*number(x["padding"]) for a,b in zip(x["box"],x["product"],strict=True)]
        need(len(margins)==3 and min(margins)>=0,"内衬碰件")
        return dict(free=margins)
    if k=="E04":
        diff={f for f in x["fields"] if x["label"][f]!=x["ticket"][f]}
        need(not diff,"挂牌随件不符")
        return dict(bound=digest(x["label"]))
    total=sum(number(p["cost"])*count(p["qty"],1) for p in x["materials"])+number(x["shipping"])
    need(total<=number(x["cap"]) and count(x["damage"])==0,"开箱损坏或超支")
    return dict(landed=total)


def visual(k,x):
    need(x["identity"]==x["reference"] and x["angles"] and set(x["requiredViews"])<=set(x["angles"]),"缺角度或错件")
    area=positive(x["width"])*positive(x["height"])
    fraction=positive(x["productArea"])/area
    need(fraction<=1 and x["mask"]=="black-protected" and count(x["changedProtected"])==0,"锁区或遮罩")
    result=dict(coverage=fraction,review=["原像素","交付尺寸","缩略图"])
    if k=="F02":
        need(x["plane"]==x["referencePlane"] and x["view"]==x["referenceView"] and x["neckline"],"戴01 尺度条件")
        projected=positive(x["referenceMM"])*positive(x["productPX"])/positive(x["referencePX"])
        need(abs(projected-positive(x["actualMM"]))<=number(x["tolerance"]),"佩戴比例超限")
        result["projectedMM"]=projected
    elif k=="F01":
        need(min(map(number,x["background"]))>=number(x["whiteMin"]) and not count(x["clipped"]),"白底或高光")
    elif k=="F03":
        need(not count(x["floating"]) and x["light"]==x["reflection"],"悬空或光向冲突")
    elif k=="F04":
        need(x["cropParent"]==x["reference"] and positive(x["cropPixels"])>=positive(x["targetPixels"]),"微距失真")
    elif k=="F05":
        need(sorted(x["contents"])==sorted(x["ticket"]) and x["locations"]==x["map"],"终端错位")
    else:
        need(count(x["frames"],2)==positive(x["fps"])*positive(x["seconds"]),"帧长")
        need(k!="F06" or len(set(x["cameraPositions"]))>=3 and x["modelRef"],"多景别产品展示片镜头单")
        need(k!="F07" or count(x["loopDelta"])<=count(x["limit"]),"循环断点")
        result["duration"]=number(x["frames"])/positive(x["fps"])
    return result


def copy_review(k,x):
    terms=[word for word in x["banned"] if word.casefold() in x["text"].casefold()]
    need(not terms,"禁词 "+",".join(terms))
    need(x["channel"] in x["allowed"] and x["audience"] in x["audiences"],"受众或渠道")
    required(x,"claims text")
    for c in x["claims"]:
        need(c["quote"] in x["text"] and c["source"] in x["sources"] and c["quote"] in x["sources"][c["source"]],"[NEED_UNLOCK] 缺证主张")
    special={"G02":"title disclosure","G03":"cover disclosure","G04":"consent optOut","G05":"use objection alternative",
             "G06":"price includes afterSale","G08":"cueSheet schedule rights","G09":"proposal scope exclusions",
             "G10":"assumptions downside exit"}
    required(x,special.get(k,""))
    if k=="G10":
        need(not x.get("guaranteedReturn"),"收益承诺")
    return dict(chars=len(x["text"]),linked=len(x["claims"]),release=False,
                rules=standards(x) if k=="G07" else None)


def compute(key,x):
    item=data("index")[key]
    axis(x)
    required(x,"object rev")
    funcs=dict(A=research,B=business,C=design,D=engineering,E=packaging,F=visual,G=copy_review)
    result=funcs[key[0]](key,x)
    return dict(card=key,object=x["object"],rev=x["rev"],deliverable=item["output"],result=result,
                inputHash=digest(x),status="review",release=False,checks=item["checks"])


def run(key,job,root,vault=None,pin=None):
    raw=evidence(root,job["measurements"],["read"],job)
    from .common import parse
    measured=parse(raw)
    need(measured["object"]==job["object"] and measured["rev"]==job["rev"] and measured["card"]==key,"测量文件错版或错卡")
    result=compute(key,measured)
    if measured.get("visualProfile")=="VI02":
        need("studio" in job,"缺摄影五轮验件")
    if measured.get("visualProfile")=="VI01":
        need("storeVI" in job and job["storeVI"].get("action")=="inspect","缺门店五步验件")
    if key in ("F01","F02","F03","F04","F05"):
        img_src_type = str(job.get("imageSourceType") or measured.get("imageSourceType") or "").strip().lower()
        if img_src_type == "concept" and "pixels" not in job:
            from .visual import validate_ai_commercial_reference
            vis_rec = dict(job.get("commercialVisual") or job.get("fusion") or {})
            vis_rec.setdefault("method", "ai-generated")
            vis_rec.setdefault("imageSourceType", "concept")
            if job.get("referenceImage") and not vis_rec.get("referenceImage"):
                vis_rec["referenceImage"] = job["referenceImage"]
            role_map = {"F01": "product", "F02": "wearing", "F03": "scene", "F04": "macro", "F05": "display"}
            result["commercialVisual"] = validate_ai_commercial_reference(vis_rec, root=root, ctx=job, role=role_map[key])
            result["pixels"] = dict(mode="concept_ai_reference", hardMaskSkipped=True)
        else:
            from jewelry_media_audit import PngRgbaStream
            files=job["pixels"]
            layers=[]
            for layer in ("reference","mask","candidate"):
                image=evidence(root,files[layer],["read"],job)
                png=PngRgbaStream(image)
                png.verify_full()
                need((png.width,png.height)==(measured["width"],measured["height"]),"影像尺寸错版")
                layers.append(png)
            need(files["reference"]["sha256"]==measured["reference"],"原片 SHA 错版")
            locked=0
            for source,mask,out in zip(*(p.iter_rows_rgba() for p in layers),strict=True):
                for j in range(0,len(mask),4):
                    color=mask[j:j+4]
                    need(color in (b"\0\0\0\xff",b"\xff"*4),"遮罩非纯黑白或透明")
                    if color[0]==0:
                        need(source[j:j+4]==out[j:j+4] and source[j+3]>0,"黑区像素漂移")
                        locked+=1
            need(locked==measured["productArea"],"保护区面积")
            from .visual import delivery_pixels,fusion
            candidate=evidence(root,files["candidate"],["read"],job)
            delivery_pixels(candidate)
            if key in ("F02","F03","F05") and "studio" not in job:
                result["fusion"]=fusion(root,job,job.get("commercialVisual") or job["fusion"],candidate,{"F02":"wearing","F03":"scene","F05":"display"}[key])
            result["pixels"]=dict(locked=locked,candidate=files["candidate"]["sha256"])
    from . import visual as checks
    for name,groups in (("cad04","D"),("design05","C"),("gtm06","G"),("craft03","BCDF"),("storeVI","E"),("studio","F"),("swatch","D")):
        if name not in job:
            continue
        cfg=dict(job[name])
        need(key[0] in groups,"扩展不适用此卡")
        for field,value in checks.identity(job).items():
            need(cfg.setdefault(field,value)==value,"联动工单身份冲突")
        if name=="cad04":
            from .cad import audit
            result[name]=audit(cfg,root,vault,pin)
        elif name in ("design05","gtm06"):
            from .production import design,gtm
            result[name]=(design if name=="design05" else gtm)(cfg,root)
        elif name=="craft03" and ("operation" in cfg or "recipe" in cfg):
            from .production import craft
            result[name]=craft(cfg,root)
        elif name=="craft03":
            need(cfg.setdefault("card",key)==key,"工艺卡号不符")
            result[name]=checks.craft(cfg,root)
        elif name=="swatch":
            need(key in ("D08","D09"),"材质比样须关联建模与渲染")
            result[name]=checks.swatch(cfg,root)
        elif name=="studio":
            need(key in ("F01","F02","F03","F04","F05") and cfg["action"]=="inspect","须送审实际影像")
            if key in ("F02","F03","F05"):
                need(cfg.get("renderScope")!="product-gradient","场景卡禁止转纯产品")
                need((key=="F02")== (cfg["slots"]["品类景别与动作"]["镜头编号"]!="静物视角"),"场景类别错配")
                if key=="F05":
                    need(cfg.get("role")=="display","终端须核柜灯")
            result[name]=checks.studio(cfg,root,vault,pin)
            need(result["pixels"]["candidate"] in {r["hash"] for r in result[name]["frames"].values()},"VIS-19 送审件不是本卡候选图")
        else:
            result[name]=checks.store_vi(cfg,root,vault,pin)
    for task,expected in measured.get("productionInputs",{}).items():
        need(task in ("cad04","design05","gtm06","craft03") and task in result and digest(job[task])==expected,
             "专业卡输入缺件或漂移")
    if key=="F06":
        if job.get("legacyAudioCompat") is True:
            result["sound"]={"audioMode":"legacy-nine-shot","required":["bgm","foley"],"foley":True,"voice":bool(job.get("voice",False))}
        else:
            need(not job.get("voice",False) and not job.get("foley",False),"3.0 产品展示片仅允许纯音乐，严禁人声、旁白与拟音")
            result["sound"]={"audioMode":"pure-instrumental","required":["bgm"],"foley":False,"voice":False}
        if job.get("master"):
            from jewelry_media_audit import audit_video
            evidence(root,job["master"],["read","display"],job)
            rc,report=audit_video(root/job["master"]["path"],float(result["result"]["duration"]),.05,require_ffprobe=True,sound_context=checks.identity(job))
            need(not rc and report["mix"]["voice"] is bool(job.get("voice",False)),"成片声音或规格不合")
            result["mix"]=report["mix"]
    result["evidence"]=digest(raw)
    return result
