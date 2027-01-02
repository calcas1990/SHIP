"""VI01 store orders, VI02 photography and optional process references."""
from datetime import date,timedelta
from decimal import Decimal as D
import re
from .common import (Block,count,data,digest,distinct,evidence,need,now,number,parse,
                     positive,read,required,safe,stamp)

ROUGH=dict(polished=["0.08","0.14","0.20"],matte=["0.28","0.38","0.48"])
FRAMES={"16:9":[6,6,6,6],"4:5":[8,16,8,10],"3:4":[8,15,8,12],"1:1":[10]*4}
LAB={"A1":[[48,60],[76,84]],"A2":[[72,90]],"A3":[[50,70]],"A4":[[60,85]],"A5":[[9,16],[25,38]]}
GAPS={"brand":"空牌留白","floor":"概念布局，禁施工标注","goods":"替身示意，禁认定容量",
      "service":"获准素材或通用虚构成人","copy":"不置入未核文字","materials":"材料待签样"}


def png(raw):
    from jewelry_media_audit import PngRgbaStream
    img=PngRgbaStream(raw)
    img.verify_full()
    return img


def identity(x):
    required(x,"tenantId projectId object rev")
    return {k:x[k] for k in ("tenantId","projectId","object","rev")}


def verified(x,root,k,actions):
    return evidence(root,x[k],actions,x)


def reject(code,why):
    rule=data("visual-risks")[code]
    raise Block(code+" "+why+"。"+rule["rework"])


def defects(domain,records):
    rows={r["trigger"]:r for r in data("visual-risks").values() if r["domain"]==domain}
    need(rows and set(records)==set(rows),"未逐项记录适用性及观察")
    for k,r in rows.items():
        item=required(records[k],"area observation occurrences")
        need(all(isinstance(item[p],str) and item[p].strip().lower() not in ("passed","ok","通过","true") for p in ("area","observation")),"需记录实测位置和观察")
        if count(item["occurrences"]):
            reject(r["id"],r["reject"]+" "+item["area"])


def inspected(x,root,vault,pin,domain,work):
    need(vault and pin,"缺独立复核及外部摘要")
    target=safe(vault)
    need(not target.is_relative_to(safe(root)),"复核资料须在项目之外")
    raw=read(target/"visual.json")
    need(digest(raw)==pin,"复核摘要不符")
    r=required(parse(raw),"author reviewer at validTo")
    need(identity(r)==identity(x) and r["domain"]==domain and r["reviewer"]!=r["author"]
         and stamp(r["at"])<=now()<stamp(r["validTo"]) and not r.get("revoked"),"复核错版、自签、过期或撤销")
    need(r["workHash"]==digest(work) and r["inputs"]==digest({k:v for k,v in x.items() if k!="action"}),"工单、对象或图件已变更")
    defects(domain,r["defects"])
    return r


def budget(x):
    orders=[]
    distinct((item["component"] for item in x["orders"]),"VI-24 重复计价")
    for item in x["orders"]:
        qty=max(count(item["qty"],1),count(item["moq"]))
        subtotal=qty*number(item["price"])+number(item["fixed"])+number(item["freight"])
        days=sum(count(item[k]) for k in ("production","transit","buffer","samples"))
        end=date.fromisoformat(item["arrive"])
        if item["workingDays"]:
            calendar=sorted(set(date.fromisoformat(d) for d in item["calendar"]) - {end})
            usable=[d for d in calendar if d<end]
            need(len(usable)>=days,"工作日历不足")
            end=usable[-days] if days else end
        else:
            end-=timedelta(days=days)
        orders.append(dict(component=item["component"],orderQty=qty,subtotal=subtotal,orderBy=end.isoformat()))
    available=number(x["approved"])-number(x["committed"])-number(x["reserve"])-sum(a["subtotal"] for a in orders)
    return dict(available=available,orders=orders,hold=available<0,release=False)


def craft(x,root):
    card=x["card"]
    need(card in data("index") and card[0] in "BCDF","不适用工艺接口")
    if "mount" not in x:
        return dict(state="absent",card=card,release=False)
    mount=required(x["mount"],"source permission schemaVersion")
    doc=parse(verified(x,root,"mount",("read","reference")))
    need(identity(doc)==identity(x) and doc["schemaVersion"]=="craft-03/1"
         and all(doc[k]==mount[k] for k in ("source","permission","schemaVersion"))
         and card in doc["cards"],"工艺授权、结构版、适用域或来源错误")
    distinct(row["id"] for row in doc["records"])
    rows=[r for r in doc["records"] if r["id"]==x["recordId"]]
    need(len(rows)==1,"未知工艺记录")
    row=required(rows[0],"source locator procedure unit limits cards")
    lo,hi=row["limits"]
    need(card in row["cards"] and doc["source"]==row["source"] and number(lo,None)<=number(hi,None),"记录来源、适用卡或区间错误")
    return dict(state="reference",record=row,sourceHash=mount["sha256"],release=False)


def select(x):
    kind=x["set"]
    if kind=="full":
        return [f"R{n:02d}-{c}" for n in range(1,19) for c in "ABC"]
    if kind=="first":
        need(type(x["tea"]) is bool,"确认茶歇范围")
        return [f"R{n:02d}-A" for n in (1,2,4,5,7,8,9,10,13,16 if x["tea"] else 15)]
    if kind=="detail":
        extra=distinct(x.get("extra",[]))
        need(set(extra)<=set("R03 R06 R11 R12 R17 R18".split()),"未列入选补组")
        return ([f"R{n:02d}-{c}" for n in (2,5,7,9,10,13) for c in "BC"]+
                [g+"-"+c for g in ["R14","R15",*extra] for c in "ABC"])
    need(kind=="single" and re.fullmatch(r"R(?:0[1-9]|1[0-8])-[ABC]",x["shot"]),"镜号或范围错误")
    return [x["shot"]]


def store_vi(x,root,vault=None,pin=None):
    ctx=identity(x)
    db=data("vi-store")
    if "prototype" not in x and x.get("action","plan")=="plan":
        return dict(context=ctx,choose=db["prototypes"],status="待定铺型",release=False)
    required(x,"variant purpose prototype")
    need(x["purpose"] in ("提案","选材","操作复核"),"用途不符")
    need(
        x.get("method", "photo-ai-3d") in ("ai-generated", "ai_generated", "ai-commercial", "photo-ai-3d"),
        "VI 效果图须由 AI 图像生成，禁止纯三维假人或三维场景",
    )
    proto=x["prototype"]
    shop=db["prototypes"][proto]
    inputs=x.get("inputs",{})
    need(set(inputs)<=GAPS.keys(),"未知门店输入")
    hashes={k:digest(evidence(root,a,["read","adapt"],x)) for k,a in inputs.items()}
    if x.get("fasciaApproved"):
        permit=parse(verified(x,root,"fasciaRef",("read","reference")))
        need(identity(permit)==ctx and proto=="S11" and permit["prototype"]==proto and permit["locator"]
             and permit["owner"]!=permit["reviewer"] and permit["variant"]==x["variant"],"门楣许可与店型、变体或签署范围不符")
        hashes["fascia"]=x["fasciaRef"]["sha256"]
    if "storeRef" in x:
        spatial=parse(verified(x,root,"storeRef",("read","reference")))
        need(spatial["audience"]=="space" and spatial["wave"]==x["wave"] and spatial["revision"]==x["rev"],
             "E06 仅接收同波次同版空间图")
        available=distinct(s["id"] for s in spatial["view"])
        need(x["cabinets"] and set(distinct(x["cabinets"]))<=set(available),"E06 柜号未入图")
        hashes["spatial"]=digest([spatial["base"],spatial["view"],x["cabinets"]])
    gaps={k:v for k,v in GAPS.items() if k not in hashes}
    continuity=digest([ctx,proto,x["variant"],hashes,x.get("fixed",{})])
    shots=[]
    risks=[r for r in data("visual-risks").values() if r["domain"]=="VI01"]
    for key in select(x):
        group,c=key.split("-")
        g=db["groups"][group]
        shot=dict(g["shots"][c])
        if proto=="S12" and group=="R02":
            shot["view"],shot["layout"]={"A":("主客流面视平","端头标、柜楣与地插定位，不设假门"),
                "B":("同机位夜景","同组柜楣夜间识别，保留转角"),"C":("端面斜侧","可拆标与端面接点，不设假墙")}[c]
        if group=="R03" and (proto=="S12" or x.get("window") is False):
            shot["view"]=shot["view"].replace("窗外","端头").replace("同窗","同端")
            shot["layout"]="端头主题位，"+shot["layout"]
        if proto=="S11" and group=="R02" and not x.get("fasciaApproved"):
            shot["layout"]="店界内主墙或入口端柜识别，保留柱位及邻铺界线，"+("核识别侧厚及接点" if c=="C" else "只改主光" if c=="B" else "按商场通道视点复查")
        if group=="R06" and x.get("vipRoom") is False:
            shot["layout"]="半围合洽谈位，保留出入路径和私密距离。"+shot["layout"]
        if group=="R13" and x["set"]=="first":
            shot["layout"]="只摆在售盒型，登记适用范围。"+shot["layout"]
        na="无寄递业务" if group=="R18" and x.get("shipping") is False else "无茶歇服务" if group=="R16" and x.get("tea") is False else ""
        shot.update(render=db["render"],shot=key,task="_".join((proto,key,x["variant"],str(x["rev"]))),scope=x["set"],
                    purpose=x["purpose"],continuity=continuity,prototype=proto,object=x["object"],
                    name=g["name"],material=g["material"],components=g["links"],reject=g["reject"],
                    status="不适用" if na else "概念" if gaps else "待确认",reason=na,
                    text="无字底图，批准文字和标识独立后置",fixed=x.get("fixed",{}),
                    deliver=["preview","base","layout","counts","notes"])
        shot["risks"]=[r["id"] for r in risks if r["applicable"]=="*" or group[1:] in r["applicable"].split(",")]
        shots.append(shot)
    work=dict(context=ctx,store=shop,inputs=hashes,missing=gaps,shots=shots,acceptance=db["inspect"],
              reuse=["R01","R02","R04","R13"],release=False)
    if x.get("preparation"):
        work.update(components=db["orders"],priorities=db["purchase"])
    if "budget" in x:
        work["budget"]=budget(x["budget"])
    if x.get("action","plan")=="plan":
        return work
    need(x["action"]=="inspect" and not gaps,"缺授权依据或无效操作")
    need(not work.get("budget",{}).get("hold"),"预算不足，重谈后复核")
    review=inspected(x,root,vault,pin,"VI01",work)
    jobs={s["task"]:s for s in shots if not s["reason"]}
    need(jobs and jobs.keys()==review["shots"].keys()==x["files"].keys(),"逐镜送审，不得缺图")
    unique=[]
    for key,s in jobs.items():
        rec=review["shots"][key]
        files=x["files"][key]
        fusion(root,ctx,rec["fusion"],evidence(root,files["preview"],["read","display"],ctx),"display")
        need(rec["view"]==s["view"] and rec["continuity"]==continuity,"机位或定位关系漂移")
        need(rec["counts"]==files["counts"] and rec["counts"] and all(count(i) for i in rec["counts"].values()),"物品数量不符")
        need(rec["notes"].keys()==db["inspect"].keys() and all(isinstance(i,str) and i.strip() and i not in ("通过","passed") for i in rec["notes"].values()),"缺五步校对记录")
        for k in ("preview","base","layout"):
            raw=verified(dict(ctx,ref=files[k]),root,"ref",("read","adapt") if k!="preview" else ("read","display"))
            need(rec[k]==digest(raw),"换图，退回重新签校")
            unique.append(rec[k])
            if k=="layout":
                layer=parse(raw)
                need(layer["base"]==rec["base"] and {"文字","标识"}<=set(layer["layers"]),"缺可编辑层或空白底图不符")
            else:
                a,b=map(int,s["aspect"].split(":"))
                img=png(raw)
                need(img.width*b==img.height*a,"镜头画幅不符")
    distinct(unique,"重复图层或镜头")
    return dict(status="待实测与签样",shots=list(jobs),review=pin,release=False,
                assets=[dict(shot=k,kind="vi",object=x["object"],version=x["rev"],sourceHash=review["shots"][k]["preview"],
                             continuity=continuity,review=pin) for k in jobs])



def swatch(x,root):
    context=identity(x)
    material=data("vis-studio")["materials"][x["material"]]
    values=ROUGH[x["finish"]]
    if "trialValues" in x:
        required(x,"trialBasis")
        values=x["trialValues"]
        lo,mid,hi=map(number,values)
        need(lo<mid<hi<=1,"比样须三档不同且在材质参数区间内")
    need(not x.get("anisotropy") or x.get("brushDirection"),"无纹向依据")
    work=dict(context=context,material=material,shader="Principled BSDF",roughness=values,
              metallicStart=1 if x.get("bareMetal") else None,release=False,
              compare=["同尺度、同机位、同长条反射屏","亮带扩散","暗线清晰度","转角连续性","与实拍比对，不推成色"])
    if "samples" in x:
        hashes=[]
        for sample,value in zip(x["samples"],values,strict=True):
            need(number(sample["roughness"])==D(value) and sample["setup"]==x["setup"],"三档参数或环境漂移")
            raw=evidence(root,sample["image"],["read","display"],x)
            png(raw)
            hashes.append(digest(raw))
        work["samples"]=distinct(hashes,"重复比样")
        ref=verified(x,root,"reference",("read","display"))
        png(ref)
        work["reference"]=digest(ref)
        need(work["reference"] not in hashes,"禁止拿渲染档代实拍")
    return work


def direction(x,root,catalog):
    code=x.get("director")
    if "directorRef" in x:
        mapping=parse(verified(x,root,"directorRef",("read","reference")))
        need(not code and mapping["schemaVersion"]=="director/1" and identity(mapping)==identity(x),"受控参照错版或双来源")
        code=mapping["directors"][x["choice"]]
    need(code in catalog["directors"],"需选择白标导演指令")
    return dict(key=code,**catalog["directors"][code])


def slots(x,db):
    form=x["slots"]
    def check(template,value):
        if isinstance(template,dict):
            need(isinstance(value,dict) and set(value)==set(template),"4.3 槽位缺漏")
            for k,v in template.items():
                check(v,value[k])
        elif isinstance(template,list):
            need(isinstance(value,list) and len(value)>=len(template),"4.3 列表缺漏")
            for v in value:
                check("",v)
        else:
            need(isinstance(value,str) and value.strip() and not re.search(r"<|>|待填|TODO",value),"4.3 槽位未填写")
    check(db["slots"],form)
    task=form["任务"]
    need(task["主件"]==x["object"] and task["用途"] in ("主视觉","商品主图","工艺特写","佩戴尺度","套系")
         and task["方式"] in ("实拍","三维","生成式合成") and form["状态"] in ("待核对","概念示意"),"4.3 对象或状态不符")
    pose=form["品类景别与动作"]["镜头编号"]
    light=form["布光配方"]["基础"]
    bg=form["背景"]["类型"]
    wear=pose!="静物视角"
    allow_custom_creative = bool(x.get("customCreative", False))
    need((not wear and form["服装材质"]=="不适用" and form["品类景别与动作"]["佩戴"]=="不适用" and x.get("support"))
         or (wear and (pose in db["poses"] or allow_custom_creative) and (light=="L4" or allow_custom_creative)
             and form["服装材质"]!="不适用" and form["品类景别与动作"]["佩戴"]!="不适用"),"佩戴、静物支点或人像光型")
    need((bg in db["backgrounds"] or allow_custom_creative) and (light in db["lights"] or allow_custom_creative) and (wear or light!="L4"),"背景或光型")
    need(len(x.get("fill",[]))<=1 and all(isinstance(i,str) and i.strip() for i in x.get("fill",[])),"只允许一个明确用途的局部补光")
    need(distinct(form["相机与输出"]["画幅"].replace("∶",":").split("/"))==list(x["targets"]),"交付画幅未逐一登记")
    return bg,pose,light


def crop(width,height,ratio,target,box):
    a,b=map(int,ratio.split(":"))
    unit=min(width//a,height//b)
    w,h=a*unit,b*unit
    tw,th=map(lambda n:count(n,1),target["pixels"])
    need(tw*b==th*a and w>=tw and h>=th,"VIS-17 原生分辨率不足或目标比例错误")
    left,top=map(number,target.get("origin",[str(D(width-w)/2),str(D(height-h)/2)]))
    need(left+w<=width and top+h<=height,"VIS-17 裁切越界")
    margins=target.get("safe",FRAMES[ratio])
    l,t,r,d=(number(v)/100 for v in margins)
    bounds=[left+l*w,top+t*h,left+w-r*w,top+h-d*h]
    x1,y1,x2,y2=map(number,box)
    if not (bounds[0]<=x1<x2<=bounds[2] and bounds[1]<=y1<y2<=bounds[3]):
        reject("VIS-17",ratio+" 关键结构侵界")
    for rect in target.get("blocked",[]):
        x,y,u,v=map(number,rect)
        need(x<u<=100 and y<v<=100,"字区或中缝坐标")
        if x1<left+w*u/100 and x2>left+w*x/100 and y1<top+h*v/100 and y2>top+h*y/100:
            reject("VIS-17","字区、中缝或终端遮挡")
    return dict(rect=[left,top,w,h],safe=bounds,pixels=[tw,th])


def coverage(x):
    """Each integer 0..199 selects half of one cell of a 10 by 10 guide."""
    layers=x["layers"]
    need(set(layers)<=set(("prop","effect","symbol","contrast")),"未知占幅层")
    sets={}
    for name,points in layers.items():
        need(isinstance(points,list) and all(count(i)<200 for i in points),"占幅坐标")
        sets[name]=set(distinct(points))
    area=set().union(*(sets.get(k,set()) for k in ("prop","effect","symbol")))
    hot=sets.get("contrast",set())
    need(hot<=area,"反差区超出并集")
    if len(area)>40 or len(hot)>10 or count(x["props"])>1 or count(x["effects"])>1 or count(x["occlusion"])>0:
        reject("VIS-04","陪衬、效果、关键遮挡或高反差超限")
    need(bool(sets.get("prop"))==bool(x["props"]) and bool(sets.get("effect"))==bool(x["effects"]),"陪衬层缺测")
    return dict(unionPercent=D(len(area))/2,contrastPercent=D(len(hot))/2,symbolPercent=D(len(sets.get("symbol",())))/2)


def scale(measure):
    if measure["projection"]=="coplanar":
        expected=positive(measure["productMm"])*positive(measure["referencePx"])/positive(measure["referenceMm"])
    else:
        need(measure["projection"] in ("camera","worn") and measure["referenceHash"],"曲面或斜面须配同角度参照")
        expected=positive(measure["projectedPx"])
    drift=positive(measure["actualPx"])/expected-1
    return dict(expected=expected,drift=drift,recheck=abs(drift)>D("0.05"))


def lightness(rgb):
    channels=[]
    for v in rgb:
        value=D(v)/255
        channels.append(value/D("12.92") if value<=D("0.04045") else ((value+D("0.055"))/D("1.055"))**D("2.4"))
    y=sum(v*D(k) for v,k in zip(channels,("0.2126","0.7152","0.0722"),strict=True))
    return 116*y**(D(1)/3)-16 if y>D(216)/24389 else D(24389)*y/27


def edge_samples(image,points):
    need(set(points)==set(("top","bottom","left","right","joint")),"五处轮廓采样")
    coords={}
    for name,pair in points.items():
        need(len(pair)==2,"须边内和邻底成对采样")
        for i,(u,v) in enumerate(pair):
            need(count(u)<image.width and count(v)<image.height,"采样越界")
            coords[name,i]=(u,v)
    distinct(coords.values(),"重复取样点")
    lab={}
    for v,row in enumerate(image.iter_rows_rgba()):
        for k,(px,py) in coords.items():
            if py==v:
                need(row[4*px+3]==255,"先合成不透明交付底")
                lab[k]=lightness(row[4*px:4*px+3])
    return {name:dict(background=lab[name,1],delta=abs(lab[name,1]-lab[name,0])) for name in points}


def srgb(raw):
    # Inspect the actual PNG metadata. An annotation cannot establish a colour space.
    p=8
    tagged=False
    while p<len(raw):
        n=int.from_bytes(raw[p:p+4],"big")
        kind=raw[p+4:p+8]
        if kind==b"sRGB":
            need(not tagged and n==1 and raw[p+8] in range(4),"重复或损坏的 sRGB 标记")
            tagged=True
        need(kind!=b"iCCP","带独立配置的图件须先按交付配置核色并导出 sRGB 验件")
        p+=12+n
    return tagged


def studio(x,root,vault=None,pin=None):
    context=identity(x)
    db=data("vis-studio")
    bg,pose,light=slots(x,db)
    form=x["slots"]
    directives=direction(x,root,db)
    frames={k:db["frames"][k] for k in x["targets"]}
    for ratio,target in x["targets"].items():
        a,b=map(int,ratio.split(":"))
        w,h=target["pixels"]
        need(count(w,1)*b==count(h,1)*a,"交付像素与画幅不符")
    refs={}
    for name,item in x.get("references",{}).items():
        raw=evidence(root,item,["read","adapt"],x)
        png(raw)
        refs[name]=digest(raw)
    distinct(refs.values(),"参考角度重复")
    is_v3_concept = bool(
        x.get("layoutVersion") == "3.0"
        or str(x.get("imageSourceType") or "").strip().lower() == "concept"
        or (isinstance(x.get("commercialVisual"), dict) and str(x["commercialVisual"].get("imageSourceType") or "").strip().lower() == "concept")
    )
    gaps=list(form["待补证据"])
    if form["状态"]=="概念示意" and not is_v3_concept:
        gaps.append("须重开同版实物核对工单")
    min_refs = 1 if is_v3_concept else 3
    if set(refs)!=set(form["实物锁定"]["授权参考"]) or len(refs)<min_refs:
        gaps.append("正面、侧背、尺度或同角度试戴" if not is_v3_concept else "用户确认的产品参考效果图")
    if not is_v3_concept:
        if not x.get("dimensions") or len(x["dimensions"])<3 or not all(positive(v) for v in x["dimensions"]):
            gaps.append("实测尺寸")
        else:
            stated=re.findall(r"\d+(?:\.\d+)?",form["实物锁定"]["尺寸毫米"])
            need(list(map(number,stated[:3]))==list(map(number,x["dimensions"][:3])),"尺寸槽与实测不符")
    elif x.get("dimensions") and len(x["dimensions"])>=3 and all(positive(v) for v in x["dimensions"]):
        stated=re.findall(r"\d+(?:\.\d+)?",form["实物锁定"]["尺寸毫米"])
        if len(stated)>=3:
            need(list(map(number,stated[:3]))==list(map(number,x["dimensions"][:3])),"尺寸槽与实测不符")
    role="wearing" if pose!="静物视角" or form["任务"]["用途"]=="佩戴尺度" else "scene"
    if role=="scene" and x.get("role")=="display":
        role="display"
    simple=role=="scene" and bg.startswith("A") and x.get("renderScope")=="product-gradient"
    need(simple or form["任务"]["方式"]=="生成式合成","真实场景或佩戴须使用 AI 商业生成（严禁三维假人及三维场景）")
    work=dict(render="product-gradient" if simple else db["render"],context=context,direction=directives,background=db["backgrounds"][bg],suggestedL=LAB.get(bg),
              lighting=db["lights"][light],pose=db["poses"].get(pose,{"support":x.get("support")}),
              wardrobe=db["wardrobe"].get(pose[0],[]) if pose!="静物视角" else [],
              material=db["materials"][x["material"]],camera=db["camera"][x["camera"]],frames=frames,
              referenceHashes=refs,missing=gaps,status="概念示意" if gaps else "待核对",slotHash=digest(form),
              inspection=db["rounds"],release=False)
    if "swatch" in x:
        work["swatch"]=swatch(dict(x["swatch"],**context,material=x["material"]),root)
    if x.get("action","plan")=="plan":
        return work
    need(x["action"]=="inspect" and not gaps,"证据缺口，仅供概念")
    review=inspected(x,root,vault,pin,"VI02",work)
    need(set(review["frames"])==set(frames)==set(x["outputs"]),"各画幅须逐件验收")
    result={}
    for ratio,cfg in x["targets"].items():
        rec=review["frames"][ratio]
        raw=evidence(root,x["outputs"][ratio],["read","display"],x)
        img=delivery_pixels(raw)
        if not simple:
            f_rec = rec.get("commercialVisual") or rec["fusion"]
            f_res = fusion(root, context, f_rec, raw, role)
            if f_res.get("requires3dAnchor", True):
                need(number(f_rec["widthMm"]) in map(number, x["dimensions"]), "锚点与实测错版")
            else:
                need(
                    bool(
                        f_rec.get("referenceImage")
                        or f_rec.get("userConfirmedRef")
                        or f_rec.get("confirmedDesignRef")
                        or f_rec.get("modelRef")
                        or f_rec.get("physicalSampleRef")
                    ),
                    "3.0 AI 商业视觉须绑定已确认参考图",
                )
        need(rec["hash"]==digest(raw) and rec["profile"]=="sRGB" and srgb(raw) and rec["usage"]==form["任务"]["用途"],"交片版本、用途或颜色配置不符")
        need([img.width,img.height]==cfg["pixels"] and rec["displayPixels"]==cfg["pixels"],"使用场景尺寸不符")
        if rec["observedFacts"]!=form["实物锁定"]["不可改动"]:
            reject("VIS-19","实物锁定项变更")
        if rec["first"]!=x["object"] or rec["blindWidth"]!=320 or rec["seconds"]!=2:
            reject("VIS-04","两秒缩图主角不符")
        if bg.startswith("C:") and (not rec.get("association") or rec.get("symbols")!=1):
            reject("VIS-18","主题线索须唯一并可读")
        if bg.startswith("C:"):
            isolated=evidence(root,x["withoutTheme"][ratio],["read","display"],x)
            control=png(isolated)
            need(rec["withoutTheme"]==digest(isolated)!=digest(raw) and rec["firstWithoutTheme"]==x["object"]
                 and (control.width,control.height)==(img.width,img.height),"VIS-18 关掉主题层复看或对照件缺失")
        if rec["zoom"]!=100 or set(rec["focusAreas"])!=set(form["任务"]["放大核对"]):
            reject("VIS-16","失焦或未查全部承诺区域")
        frame=crop(img.width,img.height,ratio,cfg,rec["box"])
        ratio_check=scale(rec["scale"])
        need(rec["scale"]["referenceHash"] in refs.values(),"尺度参考未绑定")
        if rec["scale"]["projection"]=="coplanar":
            need(number(rec["scale"]["productMm"]) in map(number,x["dimensions"]),"尺度量点与实物不符")
        if ratio_check["recheck"]:
            need(rec.get("perspectiveReview") and rec["perspectiveReview"] in refs.values() and
                 rec["perspectiveReview"]!=rec["scale"]["referenceHash"],"VIS-07/08 比例偏差超过 5%，先复核透视与尺度")
        area=coverage(rec["occupancy"])
        if bg.startswith("A") and area["unionPercent"]:
            reject("VIS-04","无影背景出现独立陪衬")
        if bg.startswith("C:"):
            need(area["symbolPercent"]>0,"主题面积缺测")
        readings=edge_samples(img,rec["points"])
        for segment in rec["brokenSegments"]:
            need(len(distinct(segment))>=2 and all(k in readings for k in segment),"断线区定位")
            if all(readings[k]["delta"]<8 for k in segment):
                reject("VIS-08","连续弱反差且缩图断线")
        guidance=dict(preferredDelta=[12,25],typicalCoverage=[5,15],themeCoverage=[3,8] if bg.startswith("C:") else None,
                      weakSegments=[k for k,r in readings.items() if r["delta"]<8])
        result[ratio]=dict(frame=frame,area=area,scale=ratio_check,readings=readings,guidance=guidance,hash=digest(raw))
    return dict(status="可交付候选",frames=result,review=pin,release=False,
                assets=[dict(ratio=k,kind="photo",object=x["object"],version=x["rev"],sourceHash=r["hash"],review=pin)
                        for k,r in result.items()])


def delivery_pixels(raw,name=""):
    """终稿专用。先跑完整 PNG 验证，内部遮罩、量尺、原片不走本判据。"""
    img=png(raw)
    need(not re.search(r"(?i)(?:^|[_ .-])(mask|depth|normal|alpha|ao|roughness|idpass|shadow|zpass|遮罩|法线|深度)(?:$|[_ .-])",name),"误交通道图")
    if img.bit_depth==8 and not img.interlace and img.color_type in (0,2,4,6) and b"tRNS" not in raw:
        rows=img.iter_rows_rgba()
    else:
        import shutil,subprocess
        tool=shutil.which("ffmpeg")
        need(tool,"此 PNG 须补充像素解码能力")
        cmd=[tool,"-nostdin","-v","error","-xerror","-f","image2pipe","-c:v","png","-i","-",
             "-frames:v","1","-pix_fmt","rgba","-f","rawvideo","-"]
        result=subprocess.run(cmd,input=raw,capture_output=True,timeout=60)
        need(result.returncode==0 and len(result.stdout)==img.width*img.height*4,"像素解码失败")
        rows=[result.stdout]
    colors=set()
    maxima=[0]*3
    visible=0
    for row in rows:
        for r,g,b,a in zip(row[::4],row[1::4],row[2::4],row[3::4]):
            if a<4:
                continue
            visible+=1
            if len(colors)<4:
                colors.add((r,g,b,a))
            maxima[0]=max(maxima[0],r)
            maxima[1]=max(maxima[1],g)
            maxima[2]=max(maxima[2],b)
    need(visible>=2 and sum(v>0 for v in maxima)>=2,"全黑、全透明或纯色通道")
    need(len(colors)>1 or visible<img.width*img.height,"空白单色")
    need(visible<img.width*img.height or not all(r==g==b and r in (0,255) for r,g,b,a in colors),"二值遮罩")
    return img


IMAGE_SOURCE_TYPES = ("concept", "model-render", "physical-photo")
FORBIDDEN_3D_COMMERCIAL_METHODS = (
    "pure-3d",
    "3d-human",
    "3d-mannequin",
    "3d-avatar",
    "3d-scene",
    "blender-human",
    "blender-scene",
    "cg-human",
)


def validate_ai_commercial_reference(record, root=None, ctx=None, role="wearing"):
    """新规范 3.0 AI 商业视觉校验：
    1. 明确区分三类图像源：concept（概念设计图）、model-render（模型效果图）、physical-photo（实物摄影）；
    2. 允许前期直接使用用户确认的产品效果图（concept）作为 AI 参考，不强制 3D 模型、四件透明锚点或工厂返样；
    3. 严禁拿 concept 冒充工程模型/实物摄影；
    4. 严守底线：人物、配搭、场景、包装及空间商业效果必须由 AI 生成，严禁三维假人及三维场景替代。
    """
    need(isinstance(record, dict), "AI 商业视觉记录必须为 JSON 对象")
    method = str(record.get("method") or record.get("renderMethod") or "").strip().lower()
    need(
        method not in FORBIDDEN_3D_COMMERCIAL_METHODS and not record.get("uses3dHuman") and not record.get("uses3dScene"),
        f"商业视觉底线阻断：人物/配搭/场景/包装/空间必须由 AI 生成，严禁三维假人或三维场景替代（当前：{method or '3d'}）",
    )
    need(
        method in ("ai-generated", "ai_generated", "photo-ai-3d", "ai-commercial"),
        f"商业视觉须由 AI 图像生成（当前：{method}）",
    )
    src_type = str(record.get("imageSourceType") or record.get("sourceType") or "").strip().lower()
    need(
        src_type in IMAGE_SOURCE_TYPES,
        f"图像源类型必须为 {IMAGE_SOURCE_TYPES} 之一（当前：{src_type}）",
    )
    if src_type == "concept":
        need(
            not record.get("claimsEngineeringModel") and not record.get("claimsPhysicalSample"),
            "概念设计图（concept）严禁冒充工程三维模型或实物摄影",
        )
        need(
            bool(record.get("userConfirmedRef") or record.get("confirmedDesignRef") or record.get("referenceImage")),
            "概念设计图参考须绑定用户确认的产品效果图",
        )
    elif src_type == "model-render":
        need(
            bool(record.get("modelRef") or record.get("sixViewRefs") or record.get("referenceImage")),
            "模型效果图（model-render）须绑定同版三维模型或六面正交参考",
        )
    elif src_type == "physical-photo":
        need(
            bool(record.get("physicalSampleRef") or record.get("referenceImage")),
            "实物摄影（physical-photo）须绑定真实实物实拍参考",
        )
    if root is not None and ctx is not None and isinstance(record.get("reference"), dict):
        evidence(root, record["reference"], ["read", "adapt"], ctx)
    return dict(
        passed=True,
        role=role,
        method=method,
        imageSourceType=src_type,
        requires3dAnchor=False,
        requiresFactorySample=(src_type == "physical-photo"),
        binding=digest(record),
    )


def fusion(root,ctx,record,raw,role):
    """同画布 1:1 锚层（2.x 兼容）或 3.0 AI 商业视觉参考绑定（不强制 3D 透明锚层与工厂返样）。"""
    if isinstance(record, dict) and (
        record.get("layoutVersion") == "3.0"
        or record.get("imageSourceType") in IMAGE_SOURCE_TYPES
    ):
        need(record.get("output") in (None, digest(raw)), "AI 商业图输出摘要漂移")
        return validate_ai_commercial_reference(record, root=root, ctx=ctx, role=role)
    from .motion import model_volume
    need(record.get("method")=="photo-ai-3d" and record["output"]==digest(raw),"缺摄影级 AI 融合或换图")
    need(identity(record)==identity(ctx) and record["role"]==role,"错款、错版或用途漂移")
    model,anchor,plate=[evidence(root,record[k],["read","adapt"],ctx) for k in ("model","anchor","plate")]
    model_volume(model)
    need(record["model"].get("anchorHash")==digest(anchor),"模型未绑定锚层")
    distinct(map(digest,(anchor,plate,raw)),"锚层、AI 底片和成图不得互代")
    images=[delivery_pixels(b) for b in (anchor,plate,raw)]
    w,h=images[0].width,images[0].height
    need(images[0].color_type==6 and all((i.width,i.height)==(w,h) for i in images),"锚层须为同画布 RGBA")
    left,right,locked,matched,changed=w,-1,0,0,0
    for src,bg,out in zip(*(i.iter_rows_rgba() for i in images),strict=True):
        for j in range(0,len(src),4):
            if src[j+3]==255:
                need(src[j:j+4]==out[j:j+4],"产品轮廓内像素漂移")
                left=min(left,j//4)
                right=max(right,j//4)
                locked+=1
                changed+=bg[j:j+4]!=out[j:j+4]
            elif src[j+3]==0 and bg[j+3]==255 and bg[j:j+4]==out[j:j+4]:
                matched+=1
    need(min(locked,matched,changed)>=max(2,w*h//1000),"缺有效锚区或环境底片不符")
    need(positive(record["widthMm"])*positive(record["pxPerMm"])==right-left+1,"1:1 标尺与轮廓不合")
    notes=record["observations"]
    fields=["contour","hiddenPassage","keyLight","contactShadow"]
    if role=="wearing":
        fields+=["skin","fabric"]
    if role=="display":
        fields+=["caseLight"]
    need(all(isinstance(notes.get(k),str) and len(notes[k].strip())>=4 for k in fields),"缺逐项质感观察")
    distinct(notes[k] for k in fields)
    return dict(locked=locked,platePixels=matched,span=right-left+1,binding=digest(record))
