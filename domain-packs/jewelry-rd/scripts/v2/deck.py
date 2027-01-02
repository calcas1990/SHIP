"""独立原生图附件。六册成品仍经原生构建、L1、L2 和编辑复验。"""
import io
import zipfile
from xml.etree import ElementTree as ET
from .common import digest, distinct, evidence, need, number, parse, required, read, safe
from .strategy import points
from jewelry_pptx_build import chart_parts

C="{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
S="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
for name,ns in (("c",C),("a",A),("r",R)):
    ET.register_namespace(name,ns[1:-1])


def emit(parts):
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        for key,value in parts.items():
            z.writestr(zipfile.ZipInfo(key),value)
    return out.getvalue()


def unzip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        keys=distinct(z.namelist())
        need(sum(i.file_size for i in z.infolist())<32*1024*1024,"附件过大")
        return {k:z.read(k) for k in keys}


def column(index):
    out=""
    while index:
        index,r=divmod(index-1,26)
        out=chr(65+r)+out
    return out


def native(table):
    pts=table["pairs"]
    need(3<=len(pts)<=26,"STR-16 单页密度需复审")
    fmt=lambda x:format(number(x),"f")
    xml,book=chart_parts(dict(kind="xy",series=[r["name"] for r in pts],
                             rows=[dict(values=[fmt(r["x"]),fmt(r["y"])]) for r in pts]))
    root=ET.fromstring(xml)
    parts=unzip(book)
    path="xl/worksheets/sheet1.xml"
    sheet=ET.fromstring(parts[path])
    # 复用旧 XY 生成器时，把 Z 后的单字符占位改成正式工作簿列号。
    for cell in sheet.iter(S+"c"):
        address=cell.get("r")
        cell.set("r",column(ord(address[0])-64)+address[1:])
    for formula in root.iter(C+"f"):
        name,letter,row=formula.text.split("$")
        formula.text="$".join([name,column(ord(letter)-64),row])
    chart=root.find(".//"+C+"scatterChart")
    chart.find(C+"scatterStyle").set("val","lineMarker")
    for row,obj in zip(chart.findall(C+"ser"),pts):
        if obj["own"]:
            fill=row.find(C+"marker/"+C+"spPr/"+A+"solidFill/"+A+"srgbClr")
            fill.set("val","FFFFFF")
    for scale in root.iter(C+"scaling"):
        scale.insert(1,ET.Element(C+"max",val="100"))
    body=sheet.find(S+"sheetData")
    x,y=map(fmt,(table["cuts"]["x"],table["cuts"]["y"]))
    pos=list(chart).index(chart.find(C+"dLbls"))
    for j,coords in enumerate(((("0","100"),(y,y)),((x,x),("0","100")))):
        series=ET.Element(C+"ser")
        chart.insert(pos+j,series)
        for key in ("idx","order"):
            ET.SubElement(series,C+key,val=str(len(pts)+j))
        stroke=ET.SubElement(ET.SubElement(series,C+"spPr"),A+"ln",w="12700")
        ET.SubElement(ET.SubElement(stroke,A+"solidFill"),A+"srgbClr",val="888888")
        ET.SubElement(ET.SubElement(series,C+"marker"),C+"symbol",val="none")
        ET.SubElement(ET.SubElement(series,C+"dLbls"),C+"delete",val="1")
        start=3+2*j
        rows=[ET.SubElement(body,S+"row",r=str(start+i)) for i in range(2)]
        for field,col,values in zip(("xVal","yVal"),"AB",coords):
            ref=ET.SubElement(ET.SubElement(series,C+field),C+"numRef")
            ET.SubElement(ref,C+"f").text="Sheet1!$%s$%d:$%s$%d"%(col,start,col,start+1)
            cache=ET.SubElement(ref,C+"numCache")
            ET.SubElement(cache,C+"formatCode").text="General"
            ET.SubElement(cache,C+"ptCount",val="2")
            for i,v in enumerate(values):
                ET.SubElement(ET.SubElement(cache,C+"pt",idx=str(i)),C+"v").text=v
                ET.SubElement(ET.SubElement(rows[i],S+"c",r=col+str(start+i),t="n"),S+"v").text=v
        ET.SubElement(series,C+"smooth",val="0")
    parts[path]=ET.tostring(sheet,encoding="utf-8")
    return ET.tostring(root,encoding="utf-8"),emit(parts)


def verify(table,xml,book):
    source=ET.fromstring(xml)
    parts=unzip(book)
    sheet=ET.fromstring(parts["xl/worksheets/sheet1.xml"])
    cells={c.get("r"):"".join(c.itertext()) for c in sheet.iter(S+"c")}
    series=source.findall(".//"+C+"ser")
    need(len(series)==len(table["pairs"])+2,"STR-16 系列缺失")
    for i,r in enumerate(table["pairs"]):
        name=series[i].findtext(".//"+C+"tx//"+C+"v")
        need(name==r["name"]==cells[column(2+i*2)+"1"],"STR-16 标签")
        for j,k in enumerate(("x","y")):
            v=series[i].findtext(".//"+C+k+"Val//"+C+"v")
            need(number(v)==number(cells[column(1+i*2+j)+"2"])==r[k],"STR-16 坐标回读")
    need((xml,book)==native(table),"STR-16 分割线、缓存、隐藏列、标签或外链")
    return dict(points=len(series)-2,thresholdSeries=2,chart=digest(xml),workbook=digest(book))


def pptx(table):
    """原生单页，独立白板，不嵌入其他工作簿。"""
    xml,book=native(table)
    p="http://schemas.openxmlformats.org/presentationml/2006/main"
    rel=R[1:-1]
    def links(*rows):
        return '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(
            f'<Relationship Id="rId{i}" Type="{rel}/{kind}" Target="{path}"/>' for i,(kind,path) in enumerate(rows,1))+'</Relationships>'
    types={"presentation":"presentation.main","slides/slide1":"slide","slideMasters/slideMaster1":"slideMaster","slideLayouts/slideLayout1":"slideLayout"}
    pkg={"[Content_Types].xml":'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/><Override PartName="/ppt/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'+''.join(f'<Override PartName="/ppt/{k}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.{v}+xml"/>' for k,v in types.items())+'</Types>',
         "_rels/.rels":links(("officeDocument","ppt/presentation.xml")),
         "ppt/_rels/presentation.xml.rels":links(("slideMaster","slideMasters/slideMaster1.xml"),("slide","slides/slide1.xml")),
         "ppt/slides/_rels/slide1.xml.rels":links(("chart","../charts/chart1.xml"),("slideLayout","../slideLayouts/slideLayout1.xml")),
         "ppt/slideLayouts/_rels/slideLayout1.xml.rels":links(("slideMaster","../slideMasters/slideMaster1.xml")),
         "ppt/slideMasters/_rels/slideMaster1.xml.rels":links(("slideLayout","../slideLayouts/slideLayout1.xml")),
         "ppt/charts/_rels/chart1.xml.rels":links(("package","../embeddings/data.xlsx")),
         "ppt/charts/chart1.xml":xml,"ppt/embeddings/data.xlsx":book}
    ns=f'xmlns:p="{p}" xmlns:r="{rel}" xmlns:a="{A[1:-1]}" xmlns:c="{C[1:-1]}"'
    pkg["ppt/presentation.xml"]=f'<p:presentation {ns}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    def page(label,frame="",tail=""):
        return f'<p:{label} {ns}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{frame}</p:spTree></p:cSld>{tail}</p:{label}>'
    frame=f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="2" name="辨认与首选（%）"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="609600" y="780000"/><a:ext cx="10972800" cy="5735100"/></p:xfrm><a:graphic><a:graphicData uri="{C[1:-1]}"><c:chart r:id="rId1"/></a:graphicData></a:graphic></p:graphicFrame>'
    header=('<p:sp><p:nvSpPr><p:cNvPr id="3" name="可编辑图题"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="609600" y="135000"/><a:ext cx="10972800" cy="530000"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>'
            '<a:p><a:r><a:rPr lang="zh-CN" sz="2000" b="1"/><a:t>同条件辨认与首选意向　横轴为盲测正确率，纵轴为首选率（%）</a:t></a:r></a:p>'
            '</p:txBody></p:sp>')
    pkg["ppt/slides/slide1.xml"]=page("sld",header+frame)
    pkg["ppt/slideLayouts/slideLayout1.xml"]=page("sldLayout")
    pkg["ppt/slideMasters/slideMaster1.xml"]=page("sldMaster",tail='<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>')
    return emit(pkg)


def quadrant(x,root):
    grant=x["grant"]
    raw=evidence(root,grant,["read","display"],x)
    need(x["audience"] in grant["audiences"] and x["books"]=={"01":digest(raw),"02":digest(raw)},"STR-16 跨册错版或受众")
    table=points(parse(raw))
    if "extract" not in grant["actions"]:
        need(not x.get("requiredNative") and x.get("fallback")=="text" and "text" in grant["actions"],"STR-16 禁提取或承诺原生")
        return dict(format="text",summary=[(r["name"],r["region"]) for r in table["pairs"]],deliveryReady=False)
    raw=pptx(table)
    target=safe(root)/"quadrant.pptx"
    with target.open("xb") as f:
        f.write(raw)
    payload=read(target)
    z=unzip(payload)
    need(raw==payload,"原生件写后漂移")
    from jewelry_media_audit import _inspect_ooxml_pptx
    valid,pages,reason=_inspect_ooxml_pptx(target)
    need(valid and pages==1,"原生图单页验件 "+reason)
    result=verify(table,z["ppt/charts/chart1.xml"],z["ppt/embeddings/data.xlsx"])
    return dict(format="native",source=table["source"],L1=result,pptx=digest(payload),pending=["六册整合","L2","编辑保存重开"],deliveryReady=False)


def compose(x,root):
    required(x,"conclusion data assets decision evidence audience book scopeRev")
    need(x["book"] in ("proposal","01","02","03","04","05","06","custom"),"册号")
    sources={}
    for source in x["evidence"]:
        need(source["id"] not in sources and x["audience"] in source["audiences"],"重复来源或受众越权")
        raw=evidence(root,source,["read","display"],x)
        if any(a["source"]==source["id"] for a in x["assets"]):
            from jewelry_media_audit import _is_valid_image_bytes
            need(_is_valid_image_bytes(raw),"图槽无法真解码")
        sources[source["id"]]=digest(raw)
    for row in x["data"]:
        required(row,"factId value unit denominator at confidence source")
        need(row["source"] in sources and row["confidence"]=="verified","数据未核")
    slots=distinct(a["slot"] for a in x["assets"])
    for a in x["assets"]:
        required(a,"source type caption crop role alt parent")
        need(a["source"] in sources and a["parent"] in sources.values(),"图槽父件失配")
        if a["role"]=="wearing":
            need(a["type"] in ("wearing","ai_wearing","model_wearing"),"佩戴图槽须绑定真实 AI 佩戴图用途，禁止拿任意图片冒充")
    need(set(x["requiredSlots"])<=set(slots),"必选图槽缺件")
    locks={name:digest(x[name]) for name in ("plan","upstream","media","style","preview")}
    need(locks==x["locks"] and x["media"]==sources and x["upstream"]==digest([x[k] for k in ("conclusion","data","assets","decision","audience","scopeRev")]),"五锁漂移")
    backfill=None
    if x.get("phase") or (root/"COLLECTION_BRIEF.md").exists():
        from .backfill import feed
        backfill=feed(dict(x,phase=x.get("phase","draft")),root)
        if x.get("phase")=="final":
            manifest=backfill["backfill"]
            if manifest["slots"]:
                need(isinstance(x["plan"],dict) and x["plan"].get("backfill")==digest(manifest),"XDECK-01 计划未锁回填")
            for slot in manifest["slots"]:
                rows=[a for a in x["assets"] if a["source"]==slot["asset"]]
                need(len(rows)==1 and sources[slot["asset"]]==slot["sha256"] and rows[0]["role"]==slot["role"]
                     and rows[0].get("object")==slot["object"] and rows[0]["parent"]==slot["sourceHash"],"XDECK-01 缺供稿、错款或角色不符")
    if x["book"]=="06" and x.get("phase")=="final":
        from .editorial import editorial
        versions=editorial(x,root)
        need(x["plan"].get("editions")=={k:v["binding"] for k,v in versions.items()},"06 双版未锁")
    from .editorial import tokens,palette
    skin=x["style"].get("skin",tokens()["colors"]["defaultSkin"]) if isinstance(x["style"],dict) else tokens()["colors"]["defaultSkin"]
    if x["book"]=="06" and x.get("phase")=="final":
        chosen=versions["short"]["slides"][0]["editorial"]["skin"]
        need(not isinstance(x["style"],dict) or x["style"].get("skin",chosen)==chosen,"双版选肤冲突")
        skin=chosen
    return dict(pptSkin=skin,palette=palette(skin),book=x["book"],slots=slots,locks=locks,backfill=backfill,source=digest(x),deliveryReady=False,
                next=["jewelry_deck_plan.py","jewelry_pptx_build.py","jewelry_deck_qa.py","L2及编辑复验"])


LEADERSHIP_DECK_RULES = {
    "singleProposalDefault": True,
    "requireSameSourcePdf": True,
    "chaptersCount": 7,
    "suggestedSlideRange": (8, 12),
    "flexiblePagination": True,
    "audience": "leadership",
    "sectionDividerMaster": "section_divider",
    "style": "纯白瑞士极简高奢画册（内容页纯白 #FFFFFF 零装饰、65%–75% 留白、顶部 4 点极细眉标、左大金句右短事实、巨数三栏与极细规格表、底部 3 栏微脚标）+ 专门黑底白字纯标题章节过渡页（section_divider，#0A0A0A 纯黑留白 + #FFFFFF/#D0D0D0 标题，可选左侧品牌微标槽位）",
    "chapter04Focus": ("系列全貌", "主推款", "设计亮点", "代表性结构图"),
    "workflowOrder": "design-before-planning",
    "requirePerSkuDrawingInFolder": True,
    "requireAllSkuDrawingsInPpt": False,
    "forbidExtraEditions": True,
}


def check_v3_leadership_deck(spec):
    """核验 3.0 领导汇报单份七章提案规则（scope='full'）、单独委托阶段方案（scope='stage'）或合作报价方案（scope='cooperation'），
    并在受众为 factory / channel 时同步执行对外披露零泄露校验。"""
    from .cooperation import audit_external_disclosure, normalize_audience

    scope = str(spec.get("scope") or "full")
    stages = spec.get("stages")
    audience = normalize_audience(spec.get("audience"))
    need(not spec.get("extraEditions") and not spec.get("duplicateReports"),
         "领导汇报禁止额外生成长版、短版及重复报告")

    # 对外披露零泄露检查（合并入现有校验，不另建审批）
    if audience in ("factory", "channel"):
        texts = []
        for sl in spec.get("slides") or []:
            texts.append(str(sl.get("title") or ""))
            texts.append(str(sl.get("subtitle") or ""))
            texts.extend(str(b) for b in (sl.get("bullets") or []))
            texts.append(str(sl.get("notesSummary") or ""))
            tbl = sl.get("table") or {}
            texts.extend(str(h) for h in (tbl.get("headers") or []))
            for r in (tbl.get("rows") or []):
                texts.extend(str(v) for v in r)
        leak_errs = audit_external_disclosure(texts, audience, forbidden_values=spec.get("forbiddenValues"))
        need(not leak_errs, "; ".join(leak_errs))

    # 可选真实 PPTX 硬拦截复核（当调用方传入真实存在的 pptxPath 或显式 inspectPptx 时）
    pptx_inspection = None
    pptx_file = spec.get("pptxPath")
    if pptx_file:
        from pathlib import Path as _Path
        from jewelry_deck_qa import inspect_v3_pptx_file
        p_obj = _Path(str(pptx_file)).expanduser()
        if p_obj.is_file() or spec.get("inspectPptx"):
            pptx_inspection = inspect_v3_pptx_file(
                p_obj,
                spec,
                audience=audience,
                forbidden_values=spec.get("forbiddenValues"),
            )
            need(pptx_inspection.get("passed"), "; ".join(pptx_inspection.get("errors") or ["PPTX 校验未通过"]))

    if scope == "cooperation":
        target_pptx = spec.get("proposalPptx") or spec.get("stagePptx") or ""
        need(str(target_pptx).endswith(".pptx"), "合作方案须输出有效 .pptx 路径")
        return dict(
            passed=True,
            scope="cooperation",
            audience=audience,
            requireSameSourcePdf=False,
            fullProposalTriggered=False,
            forbidExtraEditions=True,
            pptxInspection=pptx_inspection,
            rules=LEADERSHIP_DECK_RULES,
        )
    if scope == "full":
        need(not spec.get("stageDecks"), "完整系列领导汇报禁止默认额外生成阶段册")
        need(spec.get("edition") not in ("short", "full"), "新项目禁止拆分为长版/短版，须输出单份可编辑 PPTX 与同源 PDF")
        need(str(spec.get("proposalPptx") or "").endswith(".pptx") and str(spec.get("proposalPdf") or "").endswith(".pdf"),
             "完整系列默认输出一份可编辑 PPTX 及同源 PDF")
    else:
        need(scope == "stage", f"不支持的 scope：{scope}")
        target_pptx = spec.get("proposalPptx") or spec.get("stagePptx") or ""
        need(str(target_pptx).endswith(".pptx"), "单独阶段方案须输出有效 .pptx 路径")
    from .editorial import validate_v3_proposal_chapters
    res = validate_v3_proposal_chapters(
        spec.get("chapters") or [],
        spec.get("skus") or spec.get("requiredFolderDrawingSkus") or [],
        sku_drawing_folders=spec.get("skuDrawingFolders"),
        slide_count=spec.get("slideCount"),
        scope=scope,
        stages=stages,
    )
    return dict(res, audience=audience, rules=LEADERSHIP_DECK_RULES)
