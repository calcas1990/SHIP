"""VI 07. Paired 06 projections, measured layout and live OOXML inspection."""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from decimal import Decimal as D
from pathlib import Path
from xml.etree import ElementTree as ET
from .common import ROOT,need,count,distinct,digest,number,positive,parse,read,required,now,stamp,safe
from .backfill import A,P,contract,ref
from .visual import png
from .production import findings

TOKENS=ROOT/"references/v2/tokens.json"
TRUTH="control/truth.json"
BRIEF="07-deck/editorial.json"
CORE=(108,144,1704,792)
ED=("short","full")


def tokens():
    return json.loads(read(TOKENS),parse_float=D)


def editorial_version():
    return str(tokens().get("version","1.0.0"))


def allowed_font_sets():
    raw=tokens()["typography"]["fontSets"]
    out={}
    for key,spec in raw.items():
        if isinstance(spec,dict):
            if spec.get("editorial06Allowed"):
                out[key]=(spec["ea"],spec["latin"])
        elif isinstance(spec,(list,tuple)) and len(spec)==2 and key=="D":
            out[key]=(spec[0],spec[1])
    return out


def font_pair(profile):
    allowed=allowed_font_sets()
    need(profile in allowed,"LAY-17 等宽数字须指定 tokens.json 允许的字族（可选：" + "/".join(sorted(allowed)) + "）")
    return allowed[profile]


def _normalize_font_key(name):
    return re.sub(r"[\s_-]+","",str(name).strip().lower())


def detect_installed_fonts():
    """Return normalized set of installed font family/file identifiers on current host."""
    override=os.environ.get("SHIP_INSTALLED_FONTS_OVERRIDE")
    if override is not None:
        return {_normalize_font_key(x) for x in override.split(",") if x.strip()}
    found=set()
    if shutil.which("fc-list"):
        try:
            proc=subprocess.run(["fc-list",":","family"],capture_output=True,text=True,check=False,timeout=5)
            if proc.returncode==0:
                for line in proc.stdout.splitlines():
                    for fam in line.split(","):
                        k=_normalize_font_key(fam)
                        if k:
                            found.add(k)
        except Exception:
            pass
    font_dirs=[]
    if sys.platform=="darwin":
        font_dirs=[
            Path("/System/Library/Fonts"),
            Path("/System/Library/AssetsV2"),
            Path("/Library/Fonts"),
            Path.home()/"Library/Fonts",
        ]
    elif sys.platform.startswith("linux"):
        font_dirs=[Path("/usr/share/fonts"),Path("/usr/local/share/fonts"),Path.home()/".local/share/fonts"]
    elif sys.platform=="win32":
        windir=os.environ.get("WINDIR","C:/Windows")
        font_dirs=[Path(windir)/"Fonts"]
    for d in font_dirs:
        if not d.is_dir():
            continue
        try:
            for p in d.rglob("*"):
                if p.suffix.lower() in (".ttf",".otf",".ttc",".otc"):
                    found.add(_normalize_font_key(p.stem))
        except OSError:
            continue
    return found


def _font_present(font_name,installed_keys):
    target=_normalize_font_key(font_name)
    if not target:
        return False
    if target in installed_keys:
        return True
    # Match common stem aliases (e.g. PingFang.ttc -> pingfang for PingFang SC)
    short_target=target[:-2] if target.endswith("sc") and len(target)>4 else target
    return any(target in k or (short_target and len(short_target)>=5 and short_target==k) for k in installed_keys)


def check_fonts(profile=None,installed_keys=None):
    """Probe local host fonts against tokens.json editorial06Allowed fontSets. Never silently substitutes."""
    allowed=allowed_font_sets()
    default_set=str(tokens()["typography"].get("defaultSet","D"))
    requested=profile or default_set
    installed=installed_keys if installed_keys is not None else detect_installed_fonts()
    available_sets={}
    for key,(ea,latin) in allowed.items():
        ea_ok=_font_present(ea,installed)
        latin_ok=_font_present(latin,installed)
        available_sets[key]={
            "ea":ea,
            "latin":latin,
            "eaInstalled":ea_ok,
            "latinInstalled":latin_ok,
            "ready":bool(ea_ok and latin_ok),
        }
    ready_profiles=sorted(k for k,v in available_sets.items() if v["ready"])
    if requested not in allowed:
        return {
            "passed":False,
            "requestedProfile":requested,
            "error":f"LAY-17 字族 {requested} 不在 tokens.json 允许集合（{', '.join(sorted(allowed))}）中",
            "readyProfiles":ready_profiles,
            "profiles":available_sets,
        }
    req_info=available_sets[requested]
    missing=[]
    if not req_info["eaInstalled"]:
        missing.append(req_info["ea"])
    if not req_info["latinInstalled"]:
        missing.append(req_info["latin"])
    if missing:
        hint=(
            f"本机已就绪可选字族：{', '.join(ready_profiles)}"
            if ready_profiles
            else "本机未检测到任何就绪的 editorial06Allowed 等宽字族，请先安装 Noto Sans CJK SC 与 JetBrains Mono"
        )
        return {
            "passed":False,
            "requestedProfile":requested,
            "missingFonts":missing,
            "error":f"LAY-17 请求字族 {requested} 在本机缺少字体：{', '.join(missing)}（严禁静默替换字体；{hint}）",
            "readyProfiles":ready_profiles,
            "profiles":available_sets,
        }
    return {
        "passed":True,
        "requestedProfile":requested,
        "missingFonts":[],
        "readyProfiles":ready_profiles,
        "profiles":available_sets,
    }


def require_fonts_installed(profile,installed_keys=None):
    rep=check_fonts(profile,installed_keys=installed_keys)
    need(rep["passed"],rep.get("error","LAY-17 字族校验失败"))
    return rep


def chars(text):
    units=0
    joined=False
    regional=False
    for c in unicodedata.normalize("NFC",text):
        if c=="\u200d":
            joined=True
            continue
        if c.isspace() or unicodedata.category(c).startswith(("M","C")) or 0x1F3FB<=ord(c)<=0x1F3FF:
            continue
        flag=0x1F1E6<=ord(c)<=0x1F1FF
        if not joined and not (regional and flag):
            units+=1 if "!"<=c<="~" else 2
        regional=flag and not regional
        joined=False
    return (units+1)//2


def linear(v):
    v=v/255
    return v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4


Y=[linear(i) for i in range(256)]


def luminance(rgb):
    return .2126*Y[rgb[0]]+.7152*Y[rgb[1]]+.0722*Y[rgb[2]]


def contrast(fg,bg):
    lo,hi=sorted(luminance(bytes.fromhex(s.lstrip("#"))) for s in (fg,bg))
    return (hi+.05)/(lo+.05)


def budget(skin,pct,area,accent):
    palette=tokens()["colors"]["skins"][skin]
    a,b,c=(number(v) for v in pct)
    need(a+b+c==100 and ((a,b,c)==(85,15,0) or 80<=a<=85 and 10<=b<=15 and 1<=c<=5),"LAY-19 预算总和、角色或区间")
    need(count(accent)*20<=count(area) and (c or not accent),"LAY-19 非摄影点缀面积")
    ratios={k:contrast(palette[k],palette["base"]) for k in ("ink","muted","accent")}
    need(ratios["ink"]>=4.5 and ratios["muted"]>=4.5 and ratios["accent"]>=3,"LAY-20 对比度")
    return dict(contrast={k:format(v,".3f") for k,v in ratios.items()},pct=pct,
                measuredPct=D(accent)*100/area if area else None)


def crop(source,box,focus,rois):
    w,h=map(positive,source)
    x,y=map(number,focus)
    need(x<=w and y<=h and rois,"LAY-22 焦点")
    scale=max(positive(box[0])/w,positive(box[1])/h)
    sw,sh=number(box[0])/scale,number(box[1])/scale
    u=min(max(D(0),x-sw/2),w-sw)
    v=min(max(D(0),y-sh/2),h-sh)
    for a,b,c,d in rois:
        need(u<=number(a) and v<=number(b) and number(a)+positive(c)<=u+sw and number(b)+positive(d)<=v+sh,
             "LAY-22 侵入保护区，改构图")
    return [u,v,sw,sh]


def tiles(box,pad=0):
    x,y,w,h=box
    return {(i,j) for i in range(max(0,(x-pad)//12),min(160,(x+w+pad+11)//12))
            for j in range(max(0,(y-pad)//12),min(90,(y+h+pad+11)//12))}


def whitespace(busy):
    remaining=tiles((0,0,1920,1080))-busy
    good=set()
    while remaining:
        stack=[remaining.pop()]
        group=set(stack)
        while stack:
            x,y=stack.pop()
            for p in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if p in remaining:
                    remaining.remove(p)
                    group.add(p)
                    stack.append(p)
        if len(group)>=72:
            good.update(group)
    return D(len(good))/14400,D(len(good & tiles(CORE)))/9372


def image_busy(raw,box,rois):
    img=png(raw)
    x,y,w,h=box
    need(abs(w*img.height-h*img.width)*100<=w*img.height,"LAY-22 需按目标框重新出图")
    need(rois,"LAY-14 无主体蒙版，待复核")
    busy=set()
    for roi in rois:
        a,b,c,d=(count(v) for v in roi)
        need(c*d and a+c<=img.width and b+d<=img.height,"LAY-22 保护范围")
        u,v=a*w//img.width,b*h//img.height
        busy.update(tiles((x+u,y+v,math.ceil((a+c)*w/img.width)-u,math.ceil((b+d)*h/img.height)-v)))
    sums={}
    for j,row in enumerate(img.iter_rows_rgba()):
        for i in range(img.width):
            if row[4*i+3]==0:
                continue
            value=luminance(row[i*4:i*4+3])
            key=((x+i*w//img.width)//12,(y+j*h//img.height)//12)
            z=sums.setdefault(key,[0,0.,0.])
            z[0]+=1
            z[1]+=value
            z[2]+=value*value
    busy.update(k for k,(n,s,t) in sums.items() if t/n-(s/n)**2>.04**2)
    return busy


def coverage(box):
    x,y,w,h=box
    return D(max(0,min(1812,x+w)-max(108,x))*max(0,min(936,y+h)-max(144,y)))/1349568


def pacing(pages,edition):
    cfg=tokens()
    rule=cfg["editions"][edition]
    rhythm=cfg["pacing"]
    masters={m["id"]:m for m in cfg["masters"]}
    n=len(pages)
    need(n and (edition=="full" or 15<=n<=25),"精简版页数")
    large=biz=run=text=0
    last=None
    reviews=[]
    for i,p in enumerate(pages,1):
        m=p["master"]
        k=masters[m]
        eq=p["chars"]
        need(eq<=min(k["maxCharEq"][edition],rule["maxCharEq"]),"LAY-15 字量超限")
        w=number(p["W"])
        need(w>=k["minWhitespace"],"LAY-13 留白不足")
        if w>k["targetTop"] or not number(p["W_core"]):
            reviews.append([i,"LAY-14"])
        rest=m in rhythm["restIds"] and eq<=rhythm["restMaxCharEq"]
        need(run<rule["maxDenseRun"] or rest,"LAY-24 到期须停顿")
        run=run+1 if m in rhythm["denseIds"] or eq>rule["denseAbove"] else 0
        hero=any(coverage(b)>=rhythm["largeSinglePhotoMainCoverageMin"] for b in p["images"])
        if hero:
            need(p.get("view") and (edition!="short" or p["view"]!=last),"连续大图须换景别")
        last=p.get("view") if hero else None
        large+=hero
        biz+=m in rhythm["businessIds"]
        text=0 if p["images"] or m in rhythm["businessIds"] or m=="M02" else text+1
        if text>=rule["textOnlyReviewAt"]:
            reviews.append([i,"LAY-24"])
    for value,key in ((large,"largePhotoRange"),(biz,"businessRange")):
        low,high=rule[key]
        need(low*n<=value<=high*n,"版序比例不合 "+key)
    need(not run,"末页须收回行动")
    return dict(pages=n,large=large,business=biz,review=reviews)


def reconcile(truth,sku):
    need(truth["schemaVersion"] in ("2.0","2.1") and sku,"06 真值与 SKU")
    ledger={k:{} for k in distinct(sku)}
    subjects={s["id"]:s for s in truth["subjects"]}
    need(set(ledger)=={k for k,v in subjects.items() if v["kind"]=="sku"},"06 款数或主体不一致")
    for f in truth["facts"]:
        name="weight" if f["field"]=="mass" else f["field"]
        k=f["subjectId"]
        if k not in ledger or name not in ("weight","price","cost","engineeringMaturity"):
            continue
        need(f["confidence"]=="verified" and (not f["validTo"] or stamp(f["validTo"])>now())
             and stamp(f["observedAt"])<=now() and name not in ledger[k],"06 重复、未核或过期")
        need(f["unit"]=={"weight":"g","price":"CNY","cost":"CNY","engineeringMaturity":"1"}[name],"06 单位")
        ledger[k][name]=f["value"]
    total=mass=cost=D(0)
    maturity=[]
    for k,row in ledger.items():
        required(row,"weight price cost engineeringMaturity")
        mass+=positive(row["weight"])
        total+=positive(row["price"])
        cost+=number(row["cost"])
        need(re.fullmatch("ENG-M[1-7]",row["engineeringMaturity"]),"工程成熟度错轴")
        maturity.append(k+" "+row["engineeringMaturity"])
    return dict(skuCount=str(len(ledger)),weight=format(mass,"f"),price=format(total,"f"),
                margin=format((total-cost)*100/total,".2f"),engineeringMaturity="、".join(maturity))


def layout_page(row,seq,edition,slots,root,values,chart_map,skin):
    m=row["master"]
    required(row,"title chapter basis group")
    need(re.fullmatch("0[1-9]",row["chapter"]) and row["group"] in list("ABCDEFG"),"决策章节")
    boxes=[]
    busy=set()
    refs=[]
    text=[]
    used=set()
    def expand(value):
        def inject(match):
            used.add(match[1])
            return values[match[1]]
        need(isinstance(value,str) and value.strip() and not re.search(r"UNKNOWN|NEED_UNLOCK|待补|废稿|占位|内部报价|供应商|/[^/]+/[^/]+/",value),"正文或受众越界")
        need(value in {v["object"] for v in slots.values()} or not re.search(r"\d",re.sub(r"\{[A-Za-z]+\}","",value)),"数字须由同版事实回填")
        rendered=re.sub(r"\{([A-Za-z]+)\}",inject,value)
        text.append(rendered)
        return rendered
    def box(kind,b,**kwargs):
        boxes.append(dict(kind=kind,box=b,**kwargs))
        busy.update(tiles(b,6 if kind=="textbox" else 0))
    def label(t,b,style="body"):
        box("textbox",b,text=expand(t),style=style)
    photos=row.get("photos",[])
    frames={"M01":[[1128,144,684,792]],"M03":[[0,0,1920,1080]],"M04":[[108,144,1092,792]],
            "M06":[[108,144,1128,792]],"M12":[[1404,360,408,480]]}.get(m,[])
    if m=="M05":
        need(2<=len(photos)<=4,"M05 并列数量")
        width=1728//len(photos)
        frames=[[108+i*width,300,width-24,504] for i in range(len(photos))]
    need(len(photos)==len(frames) or (not photos and m in ("M01","M12")),"母版图件不符")
    for p,b in zip(photos,frames):
        slot=slots[p["asset"]]
        media=ref(root,slot)
        iw,ih=media["dimensions"]
        if m=="M03":
            need(iw*9==ih*16,"LAY-22 须回上游准备 16:9 母图")
        scale=min(D(b[2])/iw,D(b[3])/ih)
        fw,fh=round(iw*scale),round(ih*scale)
        b=[b[0]+(b[2]-fw)//2,b[1]+(b[3]-fh)//2,fw,fh]
        raw=read(media["path"])
        need(digest(raw)==slot["sha256"],"XDECK-01 文件漂移")
        mask=image_busy(raw,b,p["protect"])
        if m=="M03":
            need(not mask & tiles([108,144,840,84],6),"LAY-20 标题压主体或亮斑")
            ink=luminance(bytes.fromhex(palette(skin)["textPrimary"][1:]))
            for j,pixels in enumerate(png(raw).iter_rows_rgba()):
                if 142*ih<=j*1080<=230*ih:
                    for i in range(106*iw//1920,math.ceil(950*iw/1920)):
                        rgb=pixels[4*i:4*i+4]
                        light=luminance(rgb)
                        need(rgb[3]==255 and (max(ink,light)+.05)/(min(ink,light)+.05)>=4.5,"LAY-20 叠字实图对比不足")
        busy.update(mask)
        boxes.append(dict(kind="image_slot",box=b,index=len(refs)))
        refs.append(media)
    body=row.get("body",[])
    title=row["title"]
    table=chart=None
    if m=="M01":
        label(title,[108,312,948,402],"display")
    elif m=="M02":
        label(title,[108,348,1704,252],"section")
    elif m=="M03":
        label(title,[108,144,840,84],"lead")
    elif m in ("M04","M06"):
        u=1224 if m=="M04" else 1260
        label(title,[u,264,1812-u,150],"lead")
        need(1<=len(body)<=(2 if edition=="short" else 3),"标注数量")
        label("　".join(body),[u,432,1812-u,432])
    else:
        label(title,[108,144,1704,108] if m=="M09" else [108,144,1704,132],"section")
        if m=="M07":
            t=row["table"]
            h=list(map(expand,t["headers"]))
            rs=[list(map(expand,a)) for a in t["rows"]]
            need(1<=len(rs)<=(5 if edition=="short" else 9) and 1<=len(h)<=(5 if edition=="short" else 6)
                 and all(len(a)==len(h) for a in rs),"LAY-16 表格规格")
            for col in zip(*rs):
                need(len({len(a.partition(".")[2]) for a in col if re.fullmatch(r"\d+(?:\.\d+)?",a)})<=1,"LAY-17 小数对齐")
            table=dict(headers=h,rows=rs)
            box("table",[108,324,1704,540])
        elif m=="M09":
            chart=chart_map[row["chart"]]
            need(len(chart["series"])<=(2 if edition=="short" else 3),"LAY-18 系列超限")
            text.extend(str(v) for a in chart["rows"] for v in [a["label"],*a["values"]])
            box("chart",[round(a*144) for a in chart["box"]])
        elif m=="M10":
            need(len(body)==4,"四象限")
            for i,t in enumerate(body):
                label(t,[108+(i%2)*864,324+i//2*300,840,264])
        elif m=="M11":
            need(1<=len(body)<=(5 if edition=="short" else 6),"时间轴")
            for i,t in enumerate(body):
                label(t,[108,312+i*102,1704,96])
        elif m=="M08":
            need(1<=len(body)<=3,"KPI 数量")
            for i,t in enumerate(body):
                label(t,[108,312+i*192,1704,168],"lead")
        elif m=="M12":
            need(len(body)==1,"唯一决策")
            label(body[0],[108,360,1248,504])
        else:
            need(m=="M05","未知母版")
    if m in ("M07","M08","M11"):
        need(used or (table and all(re.fullmatch("SKU-[A-Za-z0-9_-]+",a[0]) for a in table["rows"])),"商业页无事实")
    w,core=whitespace(busy)
    metrics=dict(master=m,chars=chars("".join(text)),W=str(w),W_core=str(core),images=[p["box"] for p in boxes if p["kind"]=="image_slot"],view=row.get("view"))
    slide=dict(slideNo=seq,kicker=row["basis"],layoutType="native_chart" if chart else "editorial_"+m,chapterCode=row["chapter"],
               title=text[0],bullets=text[1:],imageRefs=refs,notesSource=row["basis"],notesSummary="",
               editorial=dict(master=m,skin=skin,boxes=boxes,metrics=metrics,used=sorted(used)))
    if chart:
        slide["chartSpec"]=chart
    if table:
        slide["table"]=table
    return slide


def compile_pair(root,manifest,order,charts=()):
    req=parse(read(root/BRIEF))
    truth=parse(read(root/TRUTH))
    from .truth import validate
    validate(truth)
    required(manifest,"slots revision audience")
    need(req["truthHash"]==digest(truth) and req["revision"]==manifest["revision"]==truth["revision"] and
         req["projectId"]==truth["projectId"] and req["tenantId"]==truth["tenantId"],"双版真源漂移")
    need(not findings(req,root,"layout"),"LAY 退回处理")
    cfg=tokens()
    skin_name=req.get("skin",cfg["colors"]["defaultSkin"])
    skin=cfg["colors"]["skins"][skin_name]
    profile=req.get("fontSet",cfg["typography"].get("defaultSet","D"))
    font_pair(profile)
    need(contrast(skin["ink"],skin["base"])>=4.5 and contrast(skin["accent"],skin["base"])>=3,"LAY-20 对比度")
    budget(skin_name,req.get("colorBudget",[85,10,5]),0,0)
    slots={s["asset"]:s for s in manifest["slots"]}
    need(slots and set(slots)==set(req["assets"]) and len(slots)==len(manifest["slots"]),"双版素材清单")
    need(all(s["object"] in order for s in slots.values() if s["kind"]=="product"),"06 主体与图槽不一致")
    need({(s["object"],s["role"]) for s in slots.values() if s["kind"]=="product"}==
         {(k,r) for k in order for r in ("thumb","scene")},"XDECK-01 逐款同版缩略图和场景图")
    stats=reconcile(truth,order)
    need(stats==req["figures"],"06 交叉反算不一致")
    bundle=dict(truthHash=digest(truth),inputs=digest(req),media=digest(manifest),tokens=digest(read(TOKENS)),
                facts=digest(stats),scope=truth["scopeHash"],audience=manifest["audience"])
    versions={}
    if req.get("external"):
        from .backfill import INDEX
        target=required(req,"externalAudience")["externalAudience"]
        need(target not in ("internal","内部"),"必须声明实际外发受众")
        inventory=parse(read(root/INDEX))
        need(all(target in a["audiences"] and "distribute" in a["actions"] and
                 a["permission"] not in ("internal","private") and not a["privateOriginal"]
                 for a in inventory["assets"] if "06" in a["books"]),"外发图件含内部或不可分发的父链")
    for key in ED:
        rows=req[key]
        need(rows[0]["master"]=="M01" and rows[-1]["master"]=="M12","首尾母版")
        if key=="full":
            need(set(r["group"] for r in rows)==set("ABCDEFG") and set(r["chapter"] for r in rows)=={f"0{i}" for i in range(1,10)},"完整版 A–G 和决策依据缺失")
        need(all(re.fullmatch("[A-Za-z0-9_-]+",r["basis"]) and r["basis"] in req["claims"] and
                 manifest["audience"] in req["claims"][r["basis"]]["audiences"] and
                 req["claims"][r["basis"]]["content"]==digest(r) for r in rows),"未授权观点或外发越界")
        slides=[layout_page(r,n,key,slots,root,stats,charts,skin_name) for n,r in enumerate(rows,1)]
        for slide in slides:
            slide["editorial"]["fontSet"]=profile
        need([a[0] for sl in slides for a in sl.get("table",{}).get("rows",[]) if a[0].startswith("SKU-")]==list(order),
             "06 表格须保留逐款顺序")
        need(set(distinct(a["sourceId"] for s in slides for a in s["imageRefs"]))==set(slots),"XDECK-01 双版缺图或重用")
        used=set(k for s in slides for k in s["editorial"]["used"])
        need(used==stats.keys() if key=="full" else used and used<=stats.keys(),"款数、克重、价格、毛利与成熟度")
        need(set(distinct(s["chartSpec"]["topic"] for s in slides if "chartSpec" in s))==set(charts),
             "已核图表须原生入册，不能删图或改用截图")
        if key=="short" and req.get("external"):
            need("margin" not in used and all(s.get("chartSpec",{}).get("topic")!="cost" for s in slides)
                 and all(req["externalAudience"] in req["claims"][s["notesSource"]]["audiences"] for s in slides),
                 "精简版外发越权")
        if manifest["audience"] not in ("internal","内部"):
            need("margin" not in used and not charts,"外发不得含内部数据")
        versions[key]=dict(slides=slides,summary=pacing([s["editorial"]["metrics"] for s in slides],key))
    return {k:dict(v,binding=dict(bundle,edition=k,content=digest(json.dumps(v["slides"],sort_keys=True).encode()))) for k,v in versions.items()}


def editorial(x,root):
    if x.get("operation")=="budget":
        return budget(x.get("skin",tokens()["colors"]["defaultSkin"]),x["percent"],x["nonPhotoPixels"],x["accentPixels"])
    if x.get("operation")=="crop":
        return dict(window=crop(x["source"],x["box"],x["focus"],x["protect"]))
    order=x["skuIds"]
    manifest,_=contract(root,"06",order,audience=x["audience"])
    return compile_pair(root,manifest,order,chart_map(root))


def chart_map(root):
    from jewelry_deck_plan import chart_sources
    from jewelry_gate_check import verify_scope
    if not (root/"_archive_and_scripts/control/project-scope.json").exists():
        return {}
    return {s["topic"]:s for s in chart_sources(root,verify_scope(root),"06")}


def palette(name):
    c=tokens()["colors"]["skins"][name]
    return dict(
        bg=c["base"],
        textPrimary=c["ink"],
        textBody=c.get("body",c["ink"]),
        textTable=c.get("tableText",c.get("body",c["ink"])),
        textTableFirst=c.get("tableFirstCol",c["ink"]),
        tableHighlightBg=c.get("tableHighlightBg","#F4F4F4"),
        textSecondary=c["muted"],
        textEyebrow=c.get("eyebrow",c["muted"]),
        textFooter=c.get("footer",c["muted"]),
        textFolio=c.get("folio",c["muted"]),
        hairline=c["rule"],
        headerRule=c.get("headerRule",c["rule"]),
        footerRule=c.get("footerRule","#BFBFBF"),
        accent=c["accent"],
        sectionDividerBg=c.get("sectionDividerBg","#0A0A0A"),
        sectionDividerTitle=c.get("sectionDividerTitle","#FFFFFF"),
        sectionDividerSub=c.get("sectionDividerSub","#D0D0D0"),
    )


BW_MASTERS = (
    "text_cover",
    "section_divider",
    "kpi_metrics",
    "toc",
    "single_hero",
    "dual_compare",
    "series_selection",
    "process",
    "timeline",
    "channel_economics",
    "cooperation_proposal",
    "decision_page",
)

# 仅匹配整格纯数值（允许金额/正负/范围/百分比/纯数值单位，严禁含中文描述词组）
PURE_NUMERIC_CELL_RE = re.compile(
    r"^(?:约\s*)?"
    r"(?:[><≤≥≈~±+\-−]\s*)?"
    r"(?:[¥￥$€£]\s*)?"
    r"\d[\d,]*(?:\.\d+)?"
    r"(?:\s*(?:[-–—~]|至)\s*(?:[¥￥$€£]\s*)?\d[\d,]*(?:\.\d+)?)?"
    r"(?:\s*(?:%|‰|g|kg|mg|ct|mm|cm|元/件|元/克|元/g|万元|亿元|元|万|亿|件|款|倍|x|X))?"
    r"$"
)
NUMERIC_PLACEHOLDER_RE = re.compile(r"^(?:—|--|-|N/A|n/a|/|空)$")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def is_pure_numeric_cell(text: str) -> bool:
    """判定单个表格单元格是否为「整格纯数值」（金额、数字、百分比、数值区间等），含中文描述短语一律返回 False。"""
    s = str(text or "").strip()
    if not s:
        return False
    return bool(PURE_NUMERIC_CELL_RE.fullmatch(s))


def detect_numeric_table_columns(rows: list[list], n_cols: int) -> set[int]:
    """按整列判定纯数值列：仅当该列所有非空非占位数据行均为纯数值（且至少有 1 个真实数值）时，整列右对齐。"""
    numeric_cols: set[int] = set()
    for c_idx in range(n_cols):
        vals = [str(r[c_idx]).strip() for r in rows if c_idx < len(r) and str(r[c_idx]).strip()]
        non_placeholder = [v for v in vals if not NUMERIC_PLACEHOLDER_RE.fullmatch(v)]
        if non_placeholder and all(is_pure_numeric_cell(v) for v in non_placeholder):
            numeric_cols.add(c_idx)
    return numeric_cols


def text_visual_em_width(text: str) -> float:
    """按 CJK 全角 / ASCII 半角宽比例估算单行字符串视觉 em 宽度（略留安全余量防渲染器提前折行）。"""
    total = 0.0
    for ch in unicodedata.normalize("NFC", str(text or "")):
        if ch in ("\n", "\r"):
            continue
        if ch.isspace():
            total += 0.34
            continue
        eaw = unicodedata.east_asian_width(ch)
        if eaw in ("W", "F"):
            total += 1.04
        elif "A" <= ch <= "Z":
            total += 0.66
        elif "a" <= ch <= "z" or "0" <= ch <= "9":
            total += 0.56
        elif ch in ".,;:|!iIl'`\"()[]{}":
            total += 0.38
        else:
            total += 0.72
    return total


def estimate_wrapped_lines(
    text: str,
    box_width_in: float,
    font_size_pt: float,
    margin_lr_in: float = 0.0,
) -> int:
    """按实际文本框宽度、字号、左右边距与 CJK/ASCII 宽度比精确估算折行行数。"""
    s = str(text or "")
    if not s.strip():
        return 1
    avail_pt = max(12.0, (float(box_width_in) - float(margin_lr_in)) * 72.0)
    cap_em = max(1.0, avail_pt / max(1.0, float(font_size_pt)))
    total_lines = 0
    for seg in s.splitlines():
        if not seg.strip():
            total_lines += 1
            continue
        em_w = text_visual_em_width(seg)
        total_lines += max(1, math.ceil(em_w / cap_em))
    return max(1, total_lines)


def estimate_textbox_height_in(
    paragraphs: list[str],
    box_width_in: float,
    font_size_pt: float,
    line_spacing: float = 1.55,
    space_after_pt: float = 0.0,
    pad_tb_in: float = 0.04,
) -> float:
    """精确估算多段文本框在给定宽度下的真实渲染总高（英寸）。"""
    clean = [str(p) for p in paragraphs if str(p).strip()]
    if not clean:
        return 0.0
    total_pt = 0.0
    for idx, para in enumerate(clean):
        n_lines = estimate_wrapped_lines(para, box_width_in, font_size_pt)
        total_pt += n_lines * float(font_size_pt) * float(line_spacing)
        if idx < len(clean) - 1:
            total_pt += float(space_after_pt)
    return round(total_pt / 72.0 + float(pad_tb_in), 4)


def compute_table_col_widths_in(
    headers: list[str],
    rows: list[list],
    total_width_in: float,
    min_col_in: float = 1.05,
    max_share: float = 0.42,
) -> list[float]:
    """按每列实际最大视觉文本宽度精确加权分配非均等列宽（消除短列过宽造成的列间空洞）。"""
    n_cols = max(1, len(headers) or (len(rows[0]) if rows else 1))
    if n_cols == 1:
        return [round(float(total_width_in), 4)]
    weights: list[float] = []
    for c in range(n_cols):
        lens = []
        if c < len(headers):
            lens.append(max(2.0, text_visual_em_width(str(headers[c]))))
        for r in rows:
            if c < len(r):
                lens.append(max(1.5, text_visual_em_width(str(r[c]))))
        max_l = max(lens) if lens else 4.0
        avg_l = (sum(lens) / len(lens)) if lens else 4.0
        score = 0.80 * max_l + 0.20 * avg_l
        weights.append(max(2.2, score ** 0.95))

    eff_min = min(float(min_col_in), float(total_width_in) / n_cols * 0.72)
    eff_max = float(total_width_in) * (float(max_share) if n_cols >= 3 else 0.68)
    sum_w = sum(weights) or 1.0
    widths = [float(total_width_in) * (w / sum_w) for w in weights]

    for _ in range(8):
        clamped = [min(eff_max, max(eff_min, w)) for w in widths]
        diff = float(total_width_in) - sum(clamped)
        if abs(diff) < 1e-4:
            widths = clamped
            break
        adjustable = [
            i for i, w in enumerate(clamped)
            if (diff > 0 and w < eff_max - 1e-4) or (diff < 0 and w > eff_min + 1e-4)
        ]
        if not adjustable:
            widths = clamped
            break
        adj_sum = sum(weights[i] for i in adjustable) or 1.0
        for i in adjustable:
            clamped[i] += diff * (weights[i] / adj_sum)
        widths = clamped

    rounded = [round(w, 4) for w in widths]
    rounded[-1] = round(float(total_width_in) - sum(rounded[:-1]), 4)
    return rounded


def estimate_table_layout(
    headers: list[str],
    rows: list[list],
    total_width_in: float,
    max_height_in: float,
    font_size_pt: float = 9.0,
    header_font_size_pt: float = 8.8,
    line_spacing: float = 1.32,
) -> dict:
    """精确计算紧致利落的瑞士规格表非均等列宽、阶梯字号（9.0 -> 8.5 -> 8.2 pt）、逐行真实行高与总高。
    表头行高 ~0.38 in，单行数据行高 ~0.42–0.44 in，凝聚成块不松散；若超安全区返回 overflows=True 供 QA 硬拦截。
    """
    n_cols = max(1, len(headers) or (len(rows[0]) if rows else 1))
    col_widths = compute_table_col_widths_in(headers, rows, total_width_in)
    all_rows = ([list(headers)] if headers else []) + [list(r) for r in rows]

    base_pt = min(9.5, max(8.2, float(font_size_pt)))
    tiers = []
    if base_pt >= 8.9:
        tiers.append((base_pt, min(9.0, float(header_font_size_pt)), 8.5, 10.0))
    if base_pt >= 8.4:
        tiers.append((8.5, 8.5, 7.8, 9.5))
    tiers.append((8.2, 8.2, 7.2, 9.0))

    best = None
    for body_pt, hdr_pt, mar_tb_pt, mar_lr_pt in tiers:
        row_heights: list[float] = []
        margin_lr_in = (2.0 * mar_lr_pt) / 72.0
        for r_idx, row_vals in enumerate(all_rows):
            is_hdr = bool(headers) and r_idx == 0
            cur_pt = hdr_pt if is_hdr else body_pt
            max_lines = 1
            for c_idx in range(n_cols):
                cell_s = str(row_vals[c_idx]) if c_idx < len(row_vals) else ""
                n_lines = estimate_wrapped_lines(cell_s, col_widths[c_idx], cur_pt, margin_lr_in=margin_lr_in)
                if n_lines > max_lines:
                    max_lines = n_lines
            min_row_in = 0.38 if is_hdr else 0.42
            rh_in = max(min_row_in, (max_lines * cur_pt * float(line_spacing) + 2.0 * mar_tb_pt + 2.0) / 72.0)
            row_heights.append(round(rh_in, 4))
        total_h = round(sum(row_heights), 4)
        cand = {
            "colWidthsIn": col_widths,
            "rowHeightsIn": row_heights,
            "totalHeightIn": total_h,
            "bodyFontPt": body_pt,
            "headerFontPt": hdr_pt,
            "lineSpacing": float(line_spacing),
            "marLrPt": mar_lr_pt,
            "marTbPt": mar_tb_pt,
            "marLrEmu": max(114300, int(round(mar_lr_pt * 12700))),
            "marTbEmu": max(88900, int(round(mar_tb_pt * 12700))),
            "overflows": total_h > float(max_height_in) + 1e-4,
        }
        best = cand
        if not cand["overflows"]:
            return cand
    return best


def bw_minimal_theme():
    """纯白瑞士极简高奢画册统一主题真源（全套纯白 #FFFFFF、65%–75% 留白、顶部 4 点极细眉标、左右分栏大标与短事实、巨数三栏、底部 3 栏微脚标）。"""
    pal = palette("mono")
    return {
        "skin": "mono",
        "canvasIn": {"width": 13.3333, "height": 7.5},
        "grid": {
            "columns": 12,
            "marginLeftIn": 0.72,
            "marginRightIn": 0.72,
            "marginTopIn": 0.42,       # 顶部 4 点式极细眉标 y=0.42 in
            "marginBottomIn": 0.55,    # 底部 3 栏微脚标 y=6.95 in
            "gutterIn": 0.30,
        },
        "palette": {
            "bg": pal["bg"],                          # #FFFFFF 全套纯白无装饰
            "title": pal["textPrimary"],              # #111111 纯黑主标与巨数
            "textPrimary": pal["textPrimary"],        # #111111
            "body": pal["textBody"],                  # #333333 右侧短事实/正文
            "tableFirstCol": pal["textTableFirst"],   # #111111 表格首列纯黑加粗
            "tableText": pal["textTable"],            # #4A4A4A 表格中间说明列
            "tableHighlightBg": pal["tableHighlightBg"],  # #F4F4F4 重点行极浅灰底
            "textSecondary": pal["textSecondary"],    # #767676 浅灰短解读
            "eyebrow": pal["textEyebrow"],            # #8C8C8C 顶部中左/右侧微标
            "tableHeader": pal["textPrimary"],        # #111111 表头纯黑加粗
            "footer": pal["textFooter"],              # #8C8C8C 底部左/中右微脚标
            "folio": pal["textFolio"],                # #555555 底部最右双位页码
            "hairline": pal["hairline"],              # #E3E3E3 0.5pt 行间细横线
            "headerRule": pal["headerRule"],          # #111111 1.25pt 表头纯黑锚线
            "footerRule": pal["footerRule"],          # #BFBFBF 0.75pt 表底收口线
            "accent": pal["accent"],                  # #222222
            "sectionDividerBg": pal["sectionDividerBg"],        # #0A0A0A 章节过渡纯黑底
            "sectionDividerTitle": pal["sectionDividerTitle"],  # #FFFFFF 章节主标纯白
            "sectionDividerSub": pal["sectionDividerSub"],      # #D0D0D0 章节英文副标浅灰白
        },
        "fonts": {
            "zh": ["PingFang SC", "Hiragino Sans GB", "STHeiti"],
            "en": ["Helvetica Neue", "Avenir Next", "Arial"],
            "zhPrimary": "PingFang SC",
            "enPrimary": "Helvetica Neue",
        },
        "fontSizesPt": {
            "running": 8.5,        # 8.5 pt 顶部 4 点眉标与底部 3 栏微脚标
            "kicker": 8.5,
            "cover": 46.0,         # 44–48 pt 纯白封面主标
            "subtitle": 12.5,      # 12–13 pt 右侧极简短事实/副标
            "title": 40.0,         # 38–42 pt 内页超大中文金句主标
            "tableTitle": 38.0,    # 38 pt 规格表页左侧主标
            "body": 12.5,          # 12–13 pt 短事实/要点
            "kpi": 68.0,           # 66–72 pt 巨型核心数字
            "kpiLabel": 11.5,      # 11.5 pt 加粗纯黑短标签
            "kpiSub": 10.0,        # 10.0 pt 浅灰短解读
            "challengeNum": 48.0,  # 44–52 pt 纯白决策页大编号 01/02/03
            "tableHeader": 8.8,    # 8.5–9 pt 表头纯黑加粗
            "table": 9.0,          # 9.0 pt 表体（溢出阶梯降至 8.5 / 8.2 pt）
            "footer": 8.5,         # 8.5 pt 底部 3 栏微脚标
            "sectionDividerTitle": 27.0,  # 26–28 pt 黑底纯白章节主标
            "sectionDividerSub": 25.0,    # 24–26 pt 黑底浅灰白英文副标
            "sectionDividerSolo": 28.0,   # 28 pt 纯中文单行极简大标题
        },
        "imageHeroRatioRange": [0.48, 0.56],
        "forbid": [
            "dark_grain_bg",
            "colored_table_header",
            "zebra_stripes",
            "rounded_cards",
            "cream_beige_default_bg",
            "shadows",
            "gradients",
            "decorative_icons",
            "decorative_title_rules",
            "footer_rules",
            "repeated_header_logo",
        ],
    }


def select_bw_master(slide: dict) -> str:
    """按页面内容自动选择纯白瑞士极简画册母版。"""
    lt = str(slide.get("bwMaster") or slide.get("layoutType") or slide.get("master") or "").strip()
    if lt in BW_MASTERS:
        return lt
    if lt in ("cover", "text_cover", "title"):
        return "text_cover"
    if lt in ("section", "divider", "section_divider", "chapter", "chapter_divider", "chapter_title", "transition"):
        return "section_divider"
    if lt in ("kpi", "kpi_metrics", "metrics") or slide.get("kpis"):
        return "kpi_metrics"
    if lt in ("toc", "contents", "table_of_contents"):
        return "toc"
    if lt in ("process", "design_process"):
        return "process"
    if lt in ("timeline", "estimated_timeline"):
        return "timeline"
    if lt in ("decision", "decision_page", "closing", "challenge", "scope"):
        return "decision_page"
    if lt in ("cooperation", "cooperation_proposal", "quote"):
        return "cooperation_proposal"
    imgs = [r for r in (slide.get("imageRefs") or []) if isinstance(r, dict) and r.get("path")]
    has_table = bool(slide.get("table") and (slide["table"].get("headers") or slide["table"].get("rows")))
    if slide.get("cooperationBlock") or "合作" in str(slide.get("title") or ""):
        return "cooperation_proposal"
    if has_table and not imgs:
        return "channel_economics"
    if len(imgs) == 1:
        return "single_hero"
    if len(imgs) == 2:
        return "dual_compare"
    if len(imgs) >= 3:
        return "series_selection"
    if has_table:
        return "channel_economics"
    return "decision_page"


def resolve_bw_overflow(slide: dict, *, trim_table: bool = False) -> tuple[dict, list[str]]:
    """溢出按序处理：1) 删冗余说明 -> 2) 标记超长表（默认保留全部行由渲染器阶梯降字号与 QA 硬拦截，不静默丢数据） -> 3) 调图文比例 -> 4) 标明需拆页。
    绝不切关键数字、不拉伸产品图、不把正文缩成脚注。
    """
    out = dict(slide)
    actions: list[str] = []
    # 1. 删冗余说明：普通页最多 3 个重点；编号列/流程/时间轴/目录母版允许 5–9 条
    bullets = [str(b).strip() for b in (out.get("bullets") or []) if str(b).strip()]
    master_hint = str(out.get("bwMaster") or out.get("layoutType") or "").strip()
    max_bullets = 9 if master_hint == "toc" else (5 if master_hint in ("decision_page", "process", "timeline") else 3)
    if len(bullets) > max_bullets:
        overflow_bullets = bullets[max_bullets:]
        bullets = bullets[:max_bullets]
        actions.append(f"trimmed_redundant_bullets:{len(overflow_bullets)}")
        out["appendixOverflow"] = list(out.get("appendixOverflow") or []) + overflow_bullets
    out["bullets"] = bullets

    # 2. 表格规模检查：默认不静默裁行，交由真实高度测算与 QA 硬拦截
    tbl = out.get("table")
    if isinstance(tbl, dict):
        headers = list(tbl.get("headers") or [])
        rows = [list(r) for r in (tbl.get("rows") or [])]
        if trim_table and len(headers) > 5:
            headers = headers[:5]
            rows = [r[:5] for r in rows]
            actions.append("trimmed_table_cols_to_5_full_in_workbook")
        if len(rows) > 6:
            extra_n = len(rows) - 6
            if trim_table:
                rows = rows[:6]
                actions.append(f"trimmed_table_rows_to_6_extra_{extra_n}_in_workbook")
                out["tableTruncatedNote"] = f"完整明细（另含 {extra_n} 行）见配套工作簿"
            else:
                out["overflowSplitAdvisory"] = True
                actions.append(f"table_rows_exceed_recommended_6_actual_{len(rows)}")
        new_tbl = dict(tbl)
        new_tbl["headers"] = headers
        new_tbl["rows"] = rows
        if isinstance(new_tbl.get("highlightRows"), list):
            clean_hl: list[int] = []
            for r_i in new_tbl["highlightRows"]:
                try:
                    idx_i = int(r_i)
                except (TypeError, ValueError):
                    continue
                if 0 <= idx_i < len(rows) and idx_i not in clean_hl:
                    clean_hl.append(idx_i)
            new_tbl["highlightRows"] = clean_hl
        out["table"] = new_tbl

    # 3. 调整图文比例（60%-68% 大图优先区间）
    total_chars = sum(len(b) for b in bullets) + len(str(out.get("title") or ""))
    if total_chars > 95 and out.get("imageRefs"):
        out["heroImageShare"] = 0.60
        actions.append("adjusted_image_ratio_to_0.60")
    elif out.get("imageRefs"):
        out.setdefault("heroImageShare", 0.64)

    # 4 & 5. 若仍超过 120 汉字，标记需入底表或拆页
    if total_chars > 120:
        out["overflowSplitAdvisory"] = True
        actions.append("advised_move_to_appendix_or_split_slide")
    return out, actions


def primitives(sl):
    from jewelry_pptx_build import compute_pure_geometry_topology_hash
    objects=[]
    styles=tokens()["typography"]["styles"]
    for row in sl["editorial"]["boxes"]:
        kind=row["kind"]
        x,y,w,h=(a/144 for a in row["box"])
        p=dict(kind=kind,role=kind,left=x,top=y,width=w,height=h)
        if kind=="textbox":
            style=styles[row["style"]]
            p.update(text=row["text"],sizePt=style["pt"],colorKey="textPrimary",align="left",
                     lineSpacing=float(style["lineRatio"]),tracking=0,role=row["style"])
        elif kind=="table":
            p.update(table=sl["table"])
        elif kind=="chart":
            p.update(chartSpec=sl["chartSpec"])
        else:
            p.update(placement=dict(action="place_image",left=x,top=y,width=w,height=h,
                                    path=sl["imageRefs"][row["index"]]["path"],crop={}))
        objects.append(p)
    fingerprint=compute_pure_geometry_topology_hash(objects)
    return dict(slideNo=sl["slideNo"],layoutType=sl["layoutType"],rendererBranch=sl["editorial"]["master"],
                primitiveCount=len(objects),geometryTopologyHash=fingerprint,layoutFingerprint=fingerprint,primitives=objects)


def inspect_slide(z,sl):
    n=sl["slideNo"]
    page=ET.fromstring(z.read(f"ppt/slides/slide{n}.xml"))
    need(page.get("show","1") in ("1","true"),"隐藏页")
    skin=palette(sl["editorial"]["skin"])
    bg=page.find(P+"cSld/"+P+"bg/"+P+"bgPr/"+A+"solidFill/"+A+"srgbClr")
    need(bg is not None and bg.get("val")==skin["bg"][1:],"LAY-19 皮肤漂移")
    tree=list(page.find(P+"cSld/"+P+"spTree"))[2:]
    boxes=sl["editorial"]["boxes"]
    need(len(tree)==len(boxes),"LAY-01 额外装饰或删件")
    fonts=set()
    tiers=set()
    styles=tokens()["typography"]["styles"]
    east,latin=font_pair(sl["editorial"]["fontSet"])
    for shape,b in zip(tree,boxes):
        kind=b["kind"]
        tag={"image_slot":"pic","textbox":"sp","table":"graphicFrame","chart":"graphicFrame"}[kind]
        need(shape.tag==P+tag and not any(el.tag in (A+"outerShdw",A+"gradFill",A+"scene3d",A+"bevelT",A+"glow") for el in shape.iter()),"LAY-03 伪立体或替换")
        need(shape.find(".//"+P+"cNvPr").get("hidden","0") in ("0","false"),"隐藏件")
        xf=shape.find(P+"xfrm") if tag=="graphicFrame" else shape.find(P+"spPr/"+A+"xfrm")
        need(xf is not None and not xf.attrib,"LAY-22 未授权变换")
        actual=[int(xf.find(A+k).get(a)) for k,a in (("off","x"),("off","y"),("ext","cx"),("ext","cy"))]
        expected=([int(v*914400) for v in sl["chartSpec"]["box"]] if kind=="chart"
                  else [v*6350 for v in b["box"]])
        need(all(abs(a-v)<=1 for a,v in zip(actual,expected)),"LAY-12 网格漂移")
        if kind in ("textbox","table"):
            for run in shape.iter(A+"rPr"):
                need(all([e.get("typeface") for e in run.findall(A+k)]==[name]
                         for k,name in (("ea",east),("latin",latin))),"LAY-17 等宽字族漂移")
        if kind=="textbox":
            need("".join(e.text or "" for e in shape.iter(A+"t"))==b["text"],"LAY-15 可见文字漂移")
            style=styles[b["style"]]
            tiers.add(style["tier"])
            runs=list(shape.iter(A+"rPr"))
            need(len(runs)==1 and int(runs[0].get("sz","0"))==style["pt"]*100,"LAY-05 字号")
            fill=runs[0].find(A+"solidFill/"+A+"srgbClr")
            need(fill is not None and fill.get("val")==skin["textPrimary"][1:],"LAY-20 文字颜色或对比")
            need(all(p.get("algn")=="l" for p in shape.iter(A+"pPr")),"LAY-09 非左齐")
            fonts.update(e.get("typeface") for k in ("latin","ea") for e in runs[0].iter(A+k))
        elif kind=="table":
            t=sl["table"]
            need([e.text for e in shape.iter(A+"t")]==[v for row in [t["headers"],*t["rows"]] for v in row],"LAY-16 非原生或改表")
            t_headers = t.get("headers") or []
            t_rows = t.get("rows") or []
            num_cols = detect_numeric_table_columns(t_rows, max(1, len(t_headers) or (len(t_rows[0]) if t_rows else 1)))
            for r_i, tr in enumerate(shape.findall(".//" + A + "tr")):
                for c_i, cell in enumerate(tr.findall(A + "tc")):
                    runs=list(cell.iter(A+"rPr"))
                    need(len(runs)==1 and runs[0].get("sz")=="1800","LAY-16 表格字号")
                    c_txt="".join(e.text or "" for e in cell.iter(A+"t")).strip()
                    if c_i in num_cols and c_txt:
                        need([p.get("algn") for p in cell.iter(A+"pPr")]==["r"],"LAY-17 数字未靠右")
                    elif r_i > 0 and c_txt and not is_pure_numeric_cell(c_txt) and CJK_CHAR_RE.search(c_txt):
                        need([p.get("algn") for p in cell.iter(A+"pPr")]!=["r"],"LAY-17 中文描述不得右对齐")
            need(all(e.get("w")=="6350" for e in shape.iter(A+"lnB")),"LAY-23 表线")
    need(len(tiers)<=3 and len(fonts)<=2,"LAY-06/07 字阶或字体家族")
    need(all(len(f)==1 and f[0].tag==A+"srgbClr" and not len(f[0]) for f in page.iter(A+"solidFill")),"LAY-19 主题色或颜色变换")
    need(all(s.get("val") in {v[1:] for v in skin.values()} for s in page.iter(A+"srgbClr")),"LAY-19 非皮肤颜色")
    # This renderer emits ink only. A newly introduced accent requires a new measured mask.
    need(not any(s.get("val")==skin["accent"][1:] for s in page.iter(A+"srgbClr")),"LAY-19 未锁点缀像素")


def verify_plan(plan,root,z=None):
    info=plan["edition"]
    expected=compile_pair(root,plan["backfill"],plan["sourceSkuOrder"],chart_map(root))[info["edition"]]
    need(plan["filename"]=="06-"+info["edition"]+".pptx","双版文件名")
    need(info==expected["binding"] and plan["slides"]==expected["slides"],"双版来源、章节或重签失效")
    need(plan["style"]["layoutStyle"]==dict(presentation="swiss",editorial=editorial_version(),imageBorderOnLight=False),"瑞士网格锁")
    name=plan["slides"][0]["editorial"]["skin"]
    need(plan["style"].get("pptSkin",name)==name and plan["style"]["palette"]==palette(name),"LAY-19 皮肤")
    for f in (root/BRIEF,root/TRUTH,TOKENS):
        need(plan["inputHashes"].get(str(f))==digest(read(f)),"双版文件未入锁")
    if plan["buildState"]=="FINAL_APPROVED":
        approval=parse(read(plan["finalApproval"]["path"]))
        review=approval["layoutReview"]
        need(review["binding"]==digest(info) and review["reviewer"]!=review["author"] and
             set(review["records"])=={r["key"] for r in tokens()["ruleIndex"]},"缺独立 LAY 审阅或跨版")
        for check in tokens()["ruleIndex"]:
            r=review["records"][check["key"]]
            required(r,"page observation proof")
            from .common import evidence
            record=evidence(root,r["proof"],["read","review"],parse(read(root/BRIEF)))
            need(count(r["page"],1)<=len(plan["slides"]) and r["observation"].encode() in record and
                 r["observation"] not in ("通过","ok","passed") and count(r["occurrences"])==0,check["id"]+" 退回重签")
    if z is not None:
        doc=ET.fromstring(z.read("ppt/presentation.xml"))
        size=doc.find(P+"sldSz")
        need((size.get("cx"),size.get("cy"))==("12192000","6858000"),"LAY-12 画布")
        need(len(doc.find(P+"sldIdLst"))==len(plan["slides"]),"交付页数")
        for slide in plan["slides"]:
            inspect_slide(z,slide)


def validate_v3_proposal_chapters(
    chapters,
    skus,
    *,
    sku_drawing_folders=None,
    extra_editions=None,
    slide_count=None,
    scope="full",
    stages=None,
):
    """核对 3.0 领导汇报单份固定七章提案（scope='full'）或单独阶段方案（scope='stage'，仅核对委托阶段，不强制七章、不强制 PDF、不反向触发其他阶段）。"""
    from .common import V3_PROPOSAL_CHAPTERS
    need(not extra_editions, f"禁止额外生成长版、短版、阶段册及重复报告：{extra_editions}")
    all_expected = [c for c, _, _ in V3_PROPOSAL_CHAPTERS]
    actual = [str(ch.get("code") or "") for ch in chapters]
    if scope == "stage":
        req_stages = [str(s).strip().zfill(2) for s in (stages or actual) if str(s).strip()]
        need(bool(req_stages), "单独阶段方案须显式指定阶段编号（如 02,04）")
        need(set(req_stages) <= set(all_expected), f"包含未知阶段编号：{sorted(set(req_stages) - set(all_expected))}")
        need(actual == req_stages, f"单独阶段方案章节须严格匹配委托阶段 {req_stages}，当前：{actual}")
        return dict(
            passed=True,
            scope="stage",
            stages=req_stages,
            chapters=actual,
            requireSameSourcePdf=False,
            fullProposalTriggered=False,
            forbidExtraEditions=True,
        )
    need(actual == all_expected, f"整体提案章节须固定七章 {all_expected}，当前：{actual}")
    expected_skus = [str(s["sku"] if isinstance(s, dict) else s) for s in skus]
    need(expected_skus, "至少需要 1 款有效 SKU")
    ch_design = next((ch for ch in chapters if str(ch.get("code")) == "04"), {})
    if sku_drawing_folders is not None:
        if isinstance(sku_drawing_folders, dict):
            covered = {str(k) for k, v in sku_drawing_folders.items() if v}
        else:
            covered = {str(k) for k in sku_drawing_folders}
        missing_folder = sorted(set(expected_skus) - covered)
        need(not missing_folder, f"每款产品须在业务目录 03-工程结构图/ 输出独立三维结构平面图，缺失：{missing_folder}")
    elif isinstance(ch_design.get("engineeringDrawingDirs"), dict):
        missing_dirs = sorted(set(expected_skus) - set(ch_design["engineeringDrawingDirs"].keys()))
        need(not missing_dirs, f"每款产品须声明独立 03-工程结构图/ 目录，缺失：{missing_dirs}")
    rep_skus = list(ch_design.get("representativeDrawingSkus") or ch_design.get("engineeringDrawingSkus") or [])
    need(len(rep_skus) >= 1, "第四章（产品设计与三维建模）须至少展示 1 款代表性三维结构平面图")
    unknown_rep = sorted(set(rep_skus) - set(expected_skus))
    need(not unknown_rep, f"第四章代表性结构图含未知款号：{unknown_rep}")
    note = None
    if slide_count is not None:
        sc = int(slide_count)
        if sc < 8 or sc > 12:
            note = f"当前 {sc} 页（建议 8–12 页，可按实际内容灵活调整）"
    return dict(
        passed=True,
        scope="full",
        workflowOrder="design-before-planning",
        chapters=all_expected,
        suggestedSlideRange=[8, 12],
        paginationNote=note,
        chapter04RepresentativeDrawingSkus=rep_skus,
        chapter04DrawingSkus=rep_skus,
        chapter05RepresentativeDrawingSkus=rep_skus,
        chapter05DrawingSkus=rep_skus,
        requiredFolderDrawingSkus=expected_skus,
        requireSameSourcePdf=True,
        forbidExtraEditions=True,
    )


def pair(plans):
    need(len(plans)==2 and {p["edition"]["edition"] for p in plans}==set(ED),"06 缺同源双版")
    a,b=plans
    def shared(p):
        return {k:v for k,v in p["edition"].items() if k not in ("edition","content")}
    need(shared(a)==shared(b) and a["filename"]!=b["filename"] and a["assetHashes"]==b["assetHashes"]
         and a["sourceSkuOrder"]==b["sourceSkuOrder"] and a["backfill"]==b["backfill"],"06 真值、素材或口径不一致")
    need(all(p["buildState"]=="FINAL_APPROVED" and p["mode"]=="final" for p in plans) and
         a["finalApproval"]["path"]!=b["finalApproval"]["path"],"06 两版独立重签")
