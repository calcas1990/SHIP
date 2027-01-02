"""XDECK-01. Independently derive slots from project records, then verify the OOXML relationships."""
from datetime import date
from pathlib import Path
import json
import posixpath
import re
from xml.etree import ElementTree as ET
from .common import count, digest, distinct, need, number, parse, read, required, safe
from .visual import png

BOOKS=dict(zip(("market-research","product-planning","product-design","3d-prototyping",
                "vi-packaging-marketing","master-proposal"),("01","02","03","04","05","06")))
CONTROL="_archive_and_scripts/control/project-scope.json"
INDEX="visual-inventory.json"
NS="http://schemas.openxmlformats.org/"
A="{"+NS+"drawingml/2006/main}"
P="{"+NS+"presentationml/2006/main}"
R="{"+NS+"officeDocument/2006/relationships}"
TIERS={"product":{"T03","T04","T05","T06","T08","T09"},"competitor":{"T01"},
       "prop":{"T07","T09"},"vi":{"T07","T09"},"photo":{"T06","T09","T10"}}
NAMES={"thumb":"高清缩略图","scene":"场景图"}


def member(root,name):
    need(isinstance(name,str) and name and not Path(name).is_absolute() and ".." not in Path(name).parts,"图件越界")
    return safe(root/name)


def subjects(root,brief,book,scope,order):
    """Do not infer absence from the slides. The brief, signed ledger and evidence survive slide deletion."""
    text=brief.decode("utf-8")
    sku=set(order)|set(scope.get("skuIds",[]))|set(re.findall(r"(?<![A-Za-z0-9_-])SKU-[a-zA-Z0-9_-]+",text))
    attached=set()
    for line in text.splitlines():
        for role,key in re.findall(r"(product|competitor|photo|prop|vi)@([0-9A-Za-z_.-]+)",line):
            attached.add((role,key))
    rivals=set(scope.get("competitorIds",[]))
    stages=scope.get("gates",[])
    by_source={}
    for stage in stages:
        if stage.get("stage")=="01":
            for row in stage["competitors"]:
                name=str(row["id"])
                rivals.add(name)
                by_source["competitor",name]=row["imageSha256"]
        if stage.get("stage")=="03":
            by_source["product",stage["sku"]]=stage["approved3A"]
    if book=="01":
        from jewelry_deck_plan import competitor_rows
        for s in (text,*[read(member(root,k)).decode("utf-8") for k in
                         ["01-market-research/01-market-research.md"] if member(root,k).is_file()]):
            tables=re.findall(r"(?m)(?:^\s*\|.*\|\s*$\n?)+",s)
            for table in tables:
                rows=[[t.strip() for t in line.strip().strip("|").split("|")] for line in table.splitlines() if line.strip()]
                if rows and re.search("品牌|竞品",rows[0][0]):
                    rivals.update(r[0] for r in competitor_rows(rows))
    needed={("competitor",k) for k in rivals} if book=="01" else {("product",k) for k in sku}
    needed.update(attached)
    # Read the stage records independently of the proposed pages or the selected images.
    from jewelry_deck_plan import load_blueprints,parse_stage_summary_doc
    rules=load_blueprints()
    for stage,rel in rules["formalStageDocs"].items():
        if stage!=book and book!="06":
            continue
        doc=member(root,rel)
        if not doc.is_file():
            continue
        text=read(doc).decode("utf-8")
        needed.update(("product",k) for k in re.findall(r"(?<![\w-])SKU-[A-Za-z0-9_-]+",text))
        for asset in parse_stage_summary_doc(doc,rules)["assets"]:
            typ={"T06":"photo","T10":"photo","T07":"prop" if re.search("柜|陈列|道具",asset["role"]) else "vi"}.get(asset["tierCode"])
            if not typ:
                continue
            source=member(doc.parent,asset["path"])
            key=(typ,asset["role"])
            origin=digest(read(source))
            need(by_source.get(key,origin)==origin,"同名不同源，须先区分阶段角色")
            by_source[key]=origin
            needed.add(key)
    if book in ("05","06"):
        needed.update(("prop",k) for k in scope.get("boxIds",[]))
    for row in scope.get("inputs",[]):
        if book in row.get("decks",[]) and row.get("purpose")!="chart":
            typ=row.get("visualKind") or {"陈列":"prop","场景":"photo","佩戴":"photo","竞品实图":"competitor","VI":"vi"}.get(row.get("role"))
            if typ:
                needed.add((typ,row["subject"]))
    for row in scope.get("visualObjects",[]):
        if book in row["books"]:
            needed.add((row["kind"],row["object"]))
    return needed,by_source


def measure(raw,limits):
    """No universal resolution or sharpness cutoff. Apply both approved sets of output constraints."""
    image=png(raw)
    minimum=[max(count(spec[k],1) for spec in limits) for k in ("width","height")]
    need(image.width>=minimum[0] and image.height>=minimum[1],"低清或放大补像素")
    threshold=max(number(spec["minEdge"]) for spec in limits)
    need(threshold>0,"清晰度须由用途规格给出")
    # Mean absolute horizontal and vertical luminance differences, in 8-bit code values.
    total=edges=0
    previous=None
    for rawrow in image.iter_rows_rgba():
        row=[(54*r+183*g+19*b)//256 if a==255 else None
             for r,g,b,a in zip(rawrow[::4],rawrow[1::4],rawrow[2::4],rawrow[3::4])]
        for i,v in enumerate(row):
            if v is None:
                continue
            for adjacent in (row[i-1] if i else None,previous[i] if previous else None):
                if adjacent is not None:
                    total+=abs(v-adjacent)
                    edges+=1
        previous=row
    need(edges and total>=edges*threshold,"实图无细节、空白或边缘清晰度不足")
    return dict(width=image.width,height=image.height,edgeSum=total,edgePairs=edges)


def identity_patch(raw,box,limits):
    """Hash the agreed unretouched product detail, never a thumbnail caption or filename."""
    x,y,w,h=map(count,box)
    img=png(raw)
    need(w and h and x+w<=img.width and y+h<=img.height and
         w*h>=max(count(r["minIdentityPixels"],1) for r in limits),"受保护实物细节不足或越界")
    from hashlib import sha256
    checksum=sha256()
    varied=False
    first=None
    for i,row in enumerate(img.iter_rows_rgba()):
        if i<y or i>=y+h:
            continue
        segment=row[4*x:4*(x+w)]
        need(all(v==255 for v in segment[3::4]),"锁区内不能有透明替身")
        first=first or segment[:4]
        varied=varied or segment!=first*w
        checksum.update(segment)
    need(varied,"不可用纯色或空白区域代替对象特征")
    return checksum.hexdigest()


def contract(root,book,order=(),revoked=(),draft=False,audience=None):
    root=safe(root)
    need(book in BOOKS.values(),"册型")
    brief=read(root/"COLLECTION_BRIEF.md")
    path=safe(root/CONTROL)
    scope={}
    if path.exists() or path.parent.exists() or b"scopeHash=" in brief:
        from jewelry_gate_check import verify_scope
        scope=verify_scope(root)
    needed,anchors=subjects(root,brief,book,scope,order)
    index=safe(root/INDEX)
    if not index.exists():
        need(draft or not (needed or scope.get("visualHash") or b"visualHash=" in brief),
             "缺视觉上游清单，不能签终稿")
        slots=[]
        for t,k in sorted(needed):
            scene=t in ("prop","vi","photo") or (t=="product" and any((root/d).is_dir() for d in ("03-design","04-3d-cad","05-vi-packaging","06-marketing")))
            for role in (["thumb","scene"] if scene else ["thumb"]):
                slots.append(dict(kind=t,object=k,role=role,owner="供稿方",status="待回填"))
        return dict(book=book,slots=slots,state="skeleton" if slots else "qualitative"),[]
    raw=read(index)
    h=digest(raw)
    m=parse(raw)
    required(m,"projectId revision audience reviewer owner")
    need(m["owner"]!=m["reviewer"] and m["version"]=="visual/1" and
         (audience is None or audience==m["audience"]),"自签、受众或契约版本")
    if scope:
        need(scope.get("visualHash")==h and scope["projectId"]==m["projectId"] and
             scope["revision"]==m["revision"],"冻结范围与视觉件不同版")
    else:
        need(re.findall(rb"(?m)^visualHash=([0-9a-f]{64})\r?$",brief)==[h.encode()],"未在需求书唯一冻结清单")
    objects=m["objects"]
    distinct((o["kind"],o["object"]) for o in objects)
    inventory={(o["kind"],o["object"]):o for o in objects}
    need(needed<=inventory.keys(),"上游实件漏列 "+str(sorted(needed-inventory.keys())))
    distinct(item["id"] for item in m["assets"])
    distinct(item["sha256"] for item in m["assets"])
    count(m["revision"],1)
    need(not needed or objects,"涉图对象清单为空")
    registry={item["sha256"]:item for item in m["assets"]}
    used,slots,paths=set(),[],[index]
    if scope:
        paths.extend((path,member(root,"HANDOFF.md")))
    gates={r["stage"] for r in scope.get("gates",[])}
    scene_required=any(r.get("sceneRequired") or r.get("displayRequired") or r.get("wearingRequired")
                       for r in scope.get("deliverables",[]))
    for key,obj in sorted(inventory.items()):
        kind,sku=key
        required(obj,"object owner")
        need(isinstance(sku,str) and not re.search(r"待定|待填|占位|UNKNOWN|TODO|TBD",sku,re.I),"对象不能是占位符")
        need(kind in TIERS and obj["books"] and set(obj["books"])<=set(BOOKS.values()),"对象或册号错配")
        if book not in obj["books"]:
            need(key not in needed,"删册不能免图")
            continue
        need(obj["revision"]==m["revision"],"对象错版")
        origin=obj["sourceHash"]
        need(anchors.get(key,origin)==origin,"对象与已核源不符")
        final=obj["stage"] in ("design","render","vi","photo")
        if kind=="product" and re.fullmatch(r"SKU-[A-Za-z0-9_-]+",sku):
            hero=member(root,"03-design/"+sku+"/hero_3a.png")
            if hero.is_file():
                need(digest(read(hero))==origin,"实物源与 3A 母图不符")
                paths.append(hero)
        need(final or obj["stage"] in ("concept","research"),"未知成熟度")
        scene=kind in ("prop","vi","photo") or (kind=="product" and
              (final or scene_required or gates.intersection(("03","04","05","06")) or
               any((root/d).is_dir() for d in ("03-design","04-3d-cad","05-vi-packaging","06-marketing"))))
        roles=["thumb"]+(["scene"] if scene else [])
        for role in roles:
            desc=dict(kind=kind,object=sku,role=role,owner=obj["owner"],sourceHash=origin)
            asset_id=obj["slots"].get(role)
            if draft and not asset_id:
                slots.append(dict(desc,status="待回填"))
                continue
            need(asset_id and asset_id not in used,"缺图、重复图或缺场景 "+sku+" "+role)
            used.add(asset_id)
            link=asset_id
            trail=set()
            while True:
                need(link not in trail and link in registry and link not in revoked,"父链缺失、成环或撤权")
                trail.add(link)
                a=registry[link]
                required(a,"id permission reviewer owner")
                need(a["owner"]!=a["reviewer"] and a["kind"]==kind and a["object"]==sku and
                     a["revision"]==m["revision"] and a["projectId"]==m["projectId"],"错款、错版、跨项目或自签")
                need(a["revoked"] is False and m["audience"] in a["audiences"] and book in a["books"]
                     and "backfill" in a.get("allowedPurposes",["backfill"]) and a["permission"] not in ("denied","none","forbidden")
                     and {"read","display"}<=set(a["actions"]) and date.fromisoformat(a["expires"])>=date.today(),
                     "图片权限不足、撤销或过期")
                file=member(root,a["path"])
                raw=read(file)
                need(digest(raw)==link,"图片替换或源漂移")
                paths.append(file)
                if link==asset_id:
                    need(a["role"]==role and a["tier"] in TIERS[kind] and a["privateOriginal"] is False,"图槽用途或素材等级错误")
                    limits=[m["spec"][book][role],obj["limits"][role]]
                    from .visual import delivery_pixels,fusion
                    delivery_pixels(raw,file.name)
                    if role=="scene" and kind in ("photo","prop","vi","product"):
                        ctx=dict(tenantId=m["tenantId"],projectId=m["projectId"],object=sku,rev=m["revision"])
                        purpose="display" if kind in ("prop","vi") else a.get("sceneType","scene")
                        need(purpose in ("wearing","display","scene"),"未知场景")
                        f_rec = a.get("commercialVisual") or a["fusion"]
                        f_res = fusion(root,ctx,f_rec,raw,purpose)
                        if f_res.get("requires3dAnchor", True):
                            paths.extend(member(root,f_rec[k]["path"]) for k in ("model","anchor","plate"))
                        else:
                            ref_p = f_rec.get("referenceImage") or (f_rec.get("reference") or {}).get("path")
                            if isinstance(ref_p, str) and ref_p.strip():
                                paths.append(member(root, ref_p))
                    stats=measure(raw,limits)
                    feature=required(a["feature"],"landmark sourceBox targetBox")
                    need(feature["sourceBox"][2:]==feature["targetBox"][2:],"锁定图层被拉伸")
                    fingerprint=identity_patch(raw,feature["targetBox"],limits)
                    for dimension in ("displayWidthEmu","displayHeightEmu"):
                        stats[dimension]=max(count(item.get(dimension,1),1) for item in limits)
                    if scope:
                        match=[i for i in scope["inputs"] if i["sha256"]==link and i["path"]==a["path"] and book in i.get("decks",[])]
                        need(len(match)==1 and match[0]["revision"]==m["revision"] and match[0]["subject"]==sku and
                             match[0]["purpose"]=="backfill" and match[0]["id"]==a["id"],"未列入同版素材范围")
                        from jewelry_gate_check import verify_rights
                        verify_rights(scope,{"revokedHashes":list(revoked)},match[0],m["audience"])
                    desc.update(asset=a["id"],path=a["path"],sha256=link,tier=a["tier"],stats=stats,status="待复验")
                if link==origin:
                    need(not a.get("parentHash") and a["role"]=="source" and "adapt" in a["actions"],"源图不可派生")
                    need(fingerprint==identity_patch(raw,feature["sourceBox"],limits),"图槽与授权来源的实物细节不一致")
                    desc["featureHash"]=fingerprint
                    break
                need(a.get("parentHash") and (link==asset_id or "adapt" in a["actions"]),"图件无来源或无改作权")
                link=a["parentHash"]
            slots.append(desc)
    return dict(book=book,slots=slots,indexHash=h,state="skeleton" if draft else "bound",
                audience=m["audience"],revision=m["revision"]),paths


def ref(root,slot):
    label=slot["object"]+" · "+NAMES[slot["role"]]
    return dict(role=label,sourceId=slot["asset"],assetTier=slot["tier"],exists=True,
                path=str(root/slot["path"]),dimensions=[slot["stats"]["width"],slot["stats"]["height"]])


def pages(root,manifest):
    for slot in manifest["slots"]:
        if "asset" not in slot:
            continue
        media=ref(root,slot)
        yield dict(layoutType="macro_gallery_pair",kicker="VISUAL / "+manifest["book"],
                   title=media["role"],imageRefs=[media],bullets=[NAMES[slot["role"]]],
                   notesSource="已核视觉素材",notesSummary="",chapterCode="08" if manifest["book"]=="06" else None)


def recheck(plan,archive=None,project=None,revoked=(),audience=None):
    if plan.get("mode")!="final":
        need(plan.get("buildState") not in ("FINAL_APPROVED","FORMAL_PROPOSAL"),"草稿不能签版")
        return
    src=plan.get("sourceBrief")
    need(src and Path(src).name=="COLLECTION_BRIEF.md" and plan.get("buildState") in ("FORMAL_PROPOSAL","FINAL_APPROVED"),"终稿缺上游原件或发布状态")
    root=safe(src).parent
    need(project is None or root==project,"交件项目不符")
    manifest,files=contract(root,BOOKS[plan["deckType"]],plan.get("sourceSkuOrder",[]),revoked,audience=audience)
    need(plan.get("backfill")==manifest,"回填缺失或图槽版本漂移")
    for path in [Path(src),*files]:
        need(plan["inputHashes"].get(str(path))==digest(read(path)),"输入未锁或已换版")
    if plan.get("buildState")=="FINAL_APPROVED":
        check_final(plan)
    if "edition" in plan or any("editorial" in sl for sl in plan["slides"]) or (
            plan["deckType"]=="master-proposal" and (root/"control/truth.json").exists()):
        from .editorial import verify_plan
        need(plan["deckType"]=="master-proposal" and "edition" in plan,"06 双版缺失")
        verify_plan(plan,root,archive)
    targets={s["asset"]:s for s in manifest["slots"]}
    checked=set()
    for n,slide in enumerate(plan["slides"],1):
        refs=slide.get("imageRefs",[])
        for index,item in enumerate(refs):
            key=item.get("sourceId")
            if key not in targets:
                continue
            slot=targets[key]
            expected=ref(root,slot)
            need(item==expected and key not in checked and plan["assetHashes"].get(item["path"])==slot["sha256"],"错图、重用或角色被改")
            checked.add(key)
            if archive is not None:
                verify_page(archive,n,index,slot)
    need(checked==targets.keys(),"有图未上页或删槽")


def check_final(plan):
    """A state label or an approved flag alone is never a final signature."""
    from jewelry_deck_plan import compute_pre_approval_content_sha256,parse_brief_status,normalize_deck_type
    stamp=required(plan["finalApproval"],"path approvedBy")
    path=stamp["path"]
    raw=read(path)
    upstream=dict(plan["inputHashes"])
    need(upstream.pop(path,None)==digest(raw),"终签回执未锁定或发生漂移")
    evidence=digest(json.dumps(upstream,sort_keys=True,ensure_ascii=False).encode())
    content=compute_pre_approval_content_sha256(plan,plan["assetHashes"])
    r=parse(raw)
    from jewelry_deck_plan import extract_collection_meta
    brief=read(plan["sourceBrief"]).decode()
    meta=extract_collection_meta(brief)
    need(parse_brief_status(brief)=="LOCKED-S6" and r["approved"] is True
         and (not meta["collectionId"] or meta["collectionId"]==r["collectionId"])
         and (not meta["revision"] or str(r["revision"])==meta["revision"])
         and r["approvedBy"]==stamp["approvedBy"] and not r.get("revoked")
         and date.fromisoformat(r["approvedDate"])<=date.today() and normalize_deck_type(r["deckType"])==plan["deckType"]
         and stamp["verified"] is True and r["collectionId"]==stamp["collectionId"] and r["revision"]==stamp["revision"]
         and content==r["preApprovalContentSha256"]==plan["preApprovalContentSha256"]
         and evidence==r["upstreamEvidenceSha256"]==plan["upstreamEvidenceSha256"],"签版、证据或正文已失效")


def verify_page(z,n,index,slot):
    path=f"ppt/slides/slide{n}.xml"
    presentation=ET.fromstring(z.read("ppt/presentation.xml"))
    turn=presentation.findall(P+"sldIdLst/"+P+"sldId")[n-1].get(R+"id")
    links=ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
    relationship,=[r for r in links if r.get("Id")==turn]
    need(relationship.get("Type")==NS+"officeDocument/2006/relationships/slide" and
         relationship.get("TargetMode","Internal")=="Internal" and
         posixpath.normpath("ppt/"+relationship.get("Target"))==path,"图页与实际放映次序不符")
    page=ET.fromstring(z.read(path))
    pics=page.findall("./"+P+"cSld/"+P+"spTree/"+P+"pic")
    pic=pics[index]
    blip=pic.find(P+"blipFill/"+A+"blip")
    rid=blip.get(R+"embed")
    need(rid and not blip.get(R+"link") and not list(blip),"外链或隐藏特效")
    rel=ET.fromstring(z.read(f"ppt/slides/_rels/slide{n}.xml.rels"))
    row,=[r for r in rel if r.get("Id")==rid]
    need(row.get("Type")==NS+"officeDocument/2006/relationships/image" and not row.get("TargetMode") in ("External","external"),"关系不是内嵌图片")
    target=posixpath.normpath("ppt/slides/"+row.get("Target"))
    need(re.fullmatch("ppt/media/[^/]+",target) and digest(z.read(target))==slot["sha256"],"图片不在指定页或嵌入漂移")
    need(pic.find(".//"+P+"cNvPr").get("hidden","0") in ("0","false") and page.get("show","1") in ("1","true"),"隐藏页或图")
    transform=pic.find(P+"spPr/"+A+"xfrm")
    xy=transform.find(A+"off")
    wh=transform.find(A+"ext")
    w,h=int(wh.get("cx")),int(wh.get("cy"))
    size=presentation.find(P+"sldSz")
    x,y=int(xy.get("x")),int(xy.get("y"))
    need(w>=slot["stats"]["displayWidthEmu"] and h>=slot["stats"]["displayHeightEmu"] and x>=0 and y>=0
         and x+w<=int(size.get("cx")) and y+h<=int(size.get("cy")),"图件不可见、尺寸不足或越界")
    tree=list(page.find(P+"cSld/"+P+"spTree"))
    for shape in tree[tree.index(pic)+1:]:
        t=shape.find(".//"+A+"xfrm")
        if t is None:
            continue
        origin,ext=t.find(A+"off"),t.find(A+"ext")
        if origin is None or ext is None:
            continue
        u,v=int(origin.get("x")),int(origin.get("y"))
        need(not (u<=x and v<=y and u+int(ext.get("cx"))>=x+w and
                  v+int(ext.get("cy"))>=y+h),"有图层完整遮住图件")
    rect=pic.find(P+"blipFill/"+A+"srcRect")
    need(rect is None or not any(int(v) for v in rect.attrib.values()),"缩略图或场景不得任意裁切")


def audit_delivery(vault,path,item,book,project_id,audience,revoked):
    from jewelry_gate_check import verify_scope,MODULES
    from jewelry_media_audit import verify_delivery_deck
    root=member(vault,item["folder"])
    need(item["audience"]==audience,"交件受众与授权不符")
    scope=verify_scope(root)
    need(not scope.get("legacy") and scope["projectId"]==project_id and
         any(d.get("deck")==book for d in scope["deliverables"]),"交付范围不符")
    plan=json.loads(read(member(root,item["plan"])))
    need(BOOKS[plan["deckType"]]==book,"跨册冒用")
    need(not any(i["id"] in revoked or i["sha256"] in revoked for i in scope["inputs"]),"供稿授权失效")
    need(path.is_relative_to(safe(vault)) and not path.is_symlink(),"交件越界")
    verify_delivery_deck(root,path,item,scope["modules"]!=MODULES,scope,revoked)
    if book=="06":
        need("edition" in plan,"2.0 总方案必须双版")


def feed(x,root):
    book=x["book"]
    manifest,_=contract(root,book,x.get("skuIds",[]),draft=x["phase"]=="draft",audience=x["audience"])
    need(x["phase"] in ("draft","final"),"无效供稿状态")
    return dict(backfill=manifest,pages=list(pages(root,manifest)),deliveryReady=False)
