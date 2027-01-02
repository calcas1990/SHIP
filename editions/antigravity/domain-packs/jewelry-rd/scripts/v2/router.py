"""Gate 0. Match deliverables, never infer permission to run dependencies."""
import re
import subprocess
import sys
from .common import (
    LAYOUT_LEGACY,
    LAYOUT_V3,
    ROOT,
    V3_PROPOSAL_CHAPTERS,
    axis,
    card_to_v3_chapter,
    card_to_v3_stage,
    data,
    need,
    parse,
    topo,
    MODES,
)

EXT = {"channel":["B01","B03","B05","B07"], "store":["B02","B03","E05","E06","E07","G05","B07"],
       "display":["E05","E06","E07"],"film":["F06"],"strategy":["A01","A02","A03","A04","A05","A06","B01","XDeck"],
       "quadrant":["XDeck"],"deck":["XDeck"],"anchor":["C06"],"standards":["G07"],
       "cooperation":["B04","B05","B06","G09"]}
TRIGGERS = {"channel":"渠道分级|渠道能级|柜位判级|渠道诊断|分档配货|CT-M[1-4]",
            "store":"整店|六本账|六区试排|三张地图|换款联动|跨柜",
            "display":"按货配托|道具选配|换季|五主题|陈列方案",
            "film":"九镜|商业片|广告片|30秒.*(?:横版|广告|视频)|F06进阶","strategy":"战略|品牌全景|三梯队|SWOT|BMC|商业模式画布|竞品矩阵|消费者旅程|品牌自诊",
            "quadrant":"四象限|定位图","deck":"XDeck|出册|汇报册|PPT|制稿|deck:0[1-6]",
            "anchor":"审美锚|剪影盲测","standards":"国标|GB ?(?:28480|11887)",
            "cooperation":"三方合作|合作报价|按件计费|起收件|合作结算|投入回收|反推报价|工厂结算|渠道服务费"}
PACKAGES = {"full":"全案|全流程","odm":"ODM|工厂提案","quick":"快反测款|电商测款","photo":"单品棚拍","prototype":"极速打样起版","pitch":"前期比稿提案","shoot":"已有方案出大片"}
EXT.update(storeVI=["E01","E06","F05","XDeck"],studio=["F01","F02","F03","F04","F05"],
           swatch=["D08","D09"],craft03=["C02","D02","B04","F04"],backfill=["XDeck"])
TRIGGERS.update(storeVI=r"VI[-/]?SI|门店VI|新品牌首店|首店(?:筹备|出图|镜头|十镜|套图|选铺型|设计)|门店选铺型|开放中岛|商场有界铺|独立街铺|R(?:0[1-9]|1[0-8])-[ABC]",
                studio=r"顶奢(?:摄影|视觉|布光)|摄影布光|配搭口令|(?:珠宝|首饰)(?:摄影|商拍)(?:出图|造型|配搭|验收)|[NREWP][1-4](?!\d).*(?:佩戴|配搭|布光)|(?:佩戴|配搭|布光|耳饰|戒指)[NREWP][1-4](?!\d)|摄影L[1-5]",
                swatch=r"粗糙度(?:三档)?比样|材质比样|Principled",
                craft03=r"工艺(?:库|接口)?[- ]?03|挂载工艺库",backfill=r"图槽回填|配图回填|回填(?:缩略图|场景图)")
EXT.update(cad04=["D02","D03","D08"],design05=["C02","C06"],gtm06=["G01","G05","G07","G10"],layout07=["XDeck"])
TRIGGERS.update(cad04=r"CAD(?:04|审计|回读|几何|建模)|STL(?:导出|回读)|四态几何|缩水反算",
                design05=r"设计文法|十维(?:评审|尺)|焦点预算|东方六维|三视图评审|设计05",
                gtm06=r"GTM|营销06|四级线下|直播留档|营销归因|金价波动|推广预算",
                layout07=r"排版07|双版(?:终稿|出册|汇报|提案)|瑞士网格|06双版|母版M(?:0[1-9]|1[0-2])")
TRIGGERS["craft03"]+="|工艺核价|成型决策|热序|肌理词典|链扣公差"
LEGACY = {"01":"A","02":"B","03":"CD","04":"D","05":"E","06":"FG","07":"XDeck"}
V3_PRE_STAGE_SEARCH_RULES = {
    "01": "先查品类行业大盘基准与研发周期参考",
    "02": "先联网查整体市场大局、消费趋势、国外顶奢与国内知名品牌真实在售竞品（六同对比，留来源与日期）",
    "03": "先查文化历史文献/文物纹样演变与多形态参考，不凭空臆造",
    "04": "先搜市面同类基本型竞品实拍图，再联网查商标（14/35/18/26类等）与外观设计专利排雷，无雷再做矩阵拓展与3D建模",
    "05": "先联网查竞品系列组盘逻辑与M1–M4分级渠道配货打法、深圳水贝等产业带最新同类工艺工厂批发工费与实时金价，再算单店底向上销量、成本利润与三方合作",
    "06": "先查头部品牌同级门店陈列、道具工艺与包材材质参考",
    "07": "先查行业最新快闪案例、跨界共创标杆、平台热点与最新广告法/国标宣传红线",
}
V3_CONFIRMATION_CARD_POLICY = {
    "stageEndGateRequired": True,
    "midStageClarifyRequired": True,
    "optionCountRange": [2, 4],
    "recommendedMarker": "★",
    "internalDefaultFullData": True,
    "externalMaskOnlyWhenExplicit": True,
    "reuseExistingVerifiedResearch": True,
    "unknownLabelWhenUnverifiable": "待核实/未知",
}
V3_STAGE_CHECKPOINTS = {
    "01": {
        "stageCode": "01",
        "stageName": "研发目标",
        "title": "确认赛道锚点与立项量化目标后进入 02 市场调研",
        "options": [
            {"id": "A", "label": "★ 18K 轻奢彩宝/培育钻，先查大盘并锁定预算周期", "recommended": True, "tradeoff": "毛利与镶嵌自由度高，控克重稳健"},
            {"id": "B", "label": "古法/硬足金路线（按克+精品工费）", "recommended": False, "tradeoff": "受金价波动影响大，须严控三层工费"},
            {"id": "C", "label": "Ag925 轻珠宝快反路线", "recommended": False, "tradeoff": "起订门槛低但单件毛利额较小"},
        ],
    },
    "02": {
        "stageCode": "02",
        "stageName": "市场调研",
        "title": "确认竞品对标层级与机会收敛后进入 03 研发方向",
        "options": [
            {"id": "A", "label": "★ 国外顶奢 + 国内知名六同实拍混配（复用已有有效调研）", "recommended": True, "tradeoff": "兼顾品牌审美上限与国内渠道落地转化"},
            {"id": "B", "label": "仅对标一线顶奢高珠", "recommended": False, "tradeoff": "品牌格调高但可能脱离主流客单带"},
            {"id": "C", "label": "仅对标国内电商走量爆款", "recommended": False, "tradeoff": "起量快但同质化与侵权风险较高"},
        ],
    },
    "03": {
        "stageCode": "03",
        "stageName": "研发方向",
        "title": "确认文化母题演变与四维定调后进入 04 产品设计",
        "options": [
            {"id": "A", "label": "★ 锁定 1–2 个高辨识度核心母形与克制工艺主线", "recommended": True, "tradeoff": "系列统一性强，便于后续矩阵演化与专利排雷"},
            {"id": "B", "label": "多主题并行探索（2 组备选母题）", "recommended": False, "tradeoff": "增加前期设计工时与筛选成本"},
        ],
    },
    "04": {
        "stageCode": "04",
        "stageName": "产品设计与三维建模",
        "title": "确认基本型、商标专利排雷、3D 理论克重与六面图后进入 05 产品规划",
        "options": [
            {"id": "A", "label": "★ 商业安全壁厚（>=0.80mm）+ 先白模 4 视角拍板再出六面图与结构图", "recommended": True, "tradeoff": "高良率、最省算力，超重优先蜂窝掏底保轮廓"},
            {"id": "B", "label": "一次跑完建模、审计、六面白底图与起版单", "recommended": False, "tradeoff": "节奏快但若形态返工重渲成本高"},
            {"id": "C", "label": "极限轻薄/特殊工艺试版路线", "recommended": False, "tradeoff": "须标 [UNVERIFIED_NEEDS_BENCH_TEST] 待打样验证"},
        ],
    },
    "05": {
        "stageCode": "05",
        "stageName": "产品规划",
        "title": "确认 M1–M4 去重货盘、单店底向上销量与三方合作测算后进入 06 包装建议",
        "options": [
            {"id": "A", "label": "★ 首发 6–12 款按 M1–M4 明确共用与专供，全量内部测算并压测金价 ±15%", "recommended": True, "tradeoff": "控开模与库存资金峰值，清晰区分四层数量口径"},
            {"id": "B", "label": "12 款以上多品类全铺", "recommended": False, "tradeoff": "拓宽陈列面但开模与首铺占资显著上升"},
            {"id": "C", "label": "先做小批量试销与合作方案测算", "recommended": False, "tradeoff": "现金流最稳健，需同步确认免收门槛与回收周期"},
        ],
    },
    "06": {
        "stageCode": "06",
        "stageName": "包装建议",
        "title": "确认 AI 产品视觉包装、基础 VI、陈列与包材成本后进入 07 营销建议",
        "options": [
            {"id": "A", "label": "★ 复用已确认效果图做 AI 佩戴/场景图 + 极简礼盒（<=4%）与标准平立壁柜方案", "recommended": True, "tradeoff": "保高奢质感且不侵蚀毛利，零三维假人/场景"},
            {"id": "B", "label": "精装收藏大盒（<=6%）+ 全套特色定制道具", "recommended": False, "tradeoff": "开箱仪式感更强，包材MOQ与单套成本略升"},
        ],
    },
    "07": {
        "stageCode": "07",
        "stageName": "营销建议",
        "title": "确认长期主线、四阶段节奏与 15–20s 纯音乐展示片后进入 08 整体提案",
        "options": [
            {"id": "A", "label": "★ 每款 15–20s 4K 纯音乐展示片 + 快闪/跨界/新媒体全案（不自动发布）", "recommended": True, "tradeoff": "符合高奢克制听觉与广告法合规，零拟音/旁白风险"},
            {"id": "B", "label": "仅常规内容矩阵与展示片", "recommended": False, "tradeoff": "执行轻量，减少线下快闪预算"},
            {"id": "C", "label": "追加单独委托的 30s 商业广告片", "recommended": False, "tradeoff": "传播力度强，需单列制作预算与授权链"},
        ],
    },
    "08": {
        "stageCode": "08",
        "stageName": "整体提案",
        "title": "确认汇报范围与受众口径后出片交付",
        "options": [
            {"id": "A", "label": "★ 内部全量领导汇报单份七章 PPTX + 同源 PDF（8–12 页高奢画册）", "recommended": True, "tradeoff": "结论优先、大图为主，明细留业务目录不冗余"},
            {"id": "B", "label": "仅出指定阶段独立方案 PPT（--scope stage）", "recommended": False, "tradeoff": "适合专项评审，不反向触发其他阶段"},
            {"id": "C", "label": "生成外发工厂/渠道脱敏合作版（--scope cooperation --audience factory/channel）", "recommended": False, "tradeoff": "严格白名单脱敏，严禁泄露底价与我方利润"},
        ],
    },
}


def match(text, idx):
    if not text:
        return [],[]
    if "婚嫁旅程" in text or "家庭决策" in text:
        return ["A06"],[]
    if "自戴旅程" in text:
        return ["A05"],[]
    if "只画" in text and "定位图" in text:
        return [],["quadrant"]
    hits=[k for k in idx if re.search(r"(?<![A-Z0-9])"+k+r"(?!\d)",text,re.I)]
    ext=[k for k,pattern in TRIGGERS.items() if re.search(pattern,text,re.I)]
    for primary in ("layout07","cad04","design05","gtm06","backfill","storeVI","swatch","craft03","studio"):
        if primary in ext:
            return [],[primary]
    if "store" in ext and "display" in ext:
        ext.remove("display")
    if not hits and not ext and re.search("壁柜|平柜|立柜|陈列|包装盒|手提袋",text) and re.search("效果图|场景图|摄影图",text):
        return ["F05"],[]
    if not hits and not ext:
        exact=[k for k,v in idx.items() if v["title"].casefold() in text.casefold()]
        if exact and not re.search("竞品|竞对|上身图|佩戴图|穿链|白底|微距",text):
            return exact,[]
        for k,v in idx.items():
            if any(t.casefold() in text.casefold() for t in [v["title"],*v["terms"]]):
                hits.append(k)
        if "A03" in hits and not re.search("实采|价格带",text):
            hits=[k for k in hits if k!="A02"]
        if re.search("竞品|竞对",text) or any(k.startswith("F") for k in hits):
            hits=[k for k in hits if k not in ("G03","G02","G04") or re.search("写|稿|文案",text)]
        if "G05" in hits and "G01" in hits and "卖点" not in text:
            hits.remove("G01")
    if not hits and not ext:
        for pattern,key in (("手部|服饰|上身|佩戴","F02"),("包装盒|手提袋|壁柜|平柜|立柜|陈列效果","F05"),
                            ("现实静物|场景静物|实景","F03"),("极简渐变|纯产品棚图","F01"),("转台|结构拆解视频|产品展示视频","F06")):
            if re.search(pattern,text):
                hits.append(key)
                break
    return hits,ext


def route(x):
    idx=data("index")
    text=re.sub(r"\s+","",x.get("request",""))
    mapping=None
    if x.get("legacyType")=="engineeringMaturity":
        value=x["legacyValue"]
        need(set(x)=={"legacyType","legacyValue","object","rev","task"} and re.fullmatch("M[1-7]",value),"旧工程值须显式类型")
        x={k:v for k,v in x.items() if not k.startswith("legacy")}
        x["engineeringMaturity"]="ENG-"+value
        mapping=dict(type="engineeringMaturity",source=value,mapped=x["engineeringMaturity"])
    axis(x)
    need(not re.search("软件|程序开发|课件|汽车|建筑模型|游戏|数据库|非首饰|非珠宝|代发|立即发布|自动上架|付费执行",text),"范围外或外部动作")
    need(text or x.get("task") or x.get("package"),"需明确交付")
    explicit=x.get("task",[])
    explicit=[explicit] if isinstance(explicit,str) else explicit
    selected,ext,excluded,negext=[],[],[],[]
    full_title=next((k for k,v in idx.items() if text.removeprefix("珠宝").removeprefix("首饰")==v["title"]),None)
    if full_title and not explicit:
        explicit=[full_title]
    opts=x.get("package")
    layout_version=x.get("layoutVersion",LAYOUT_V3)
    need(layout_version in (LAYOUT_V3,LAYOUT_LEGACY),"未知项目布局版本")
    if not opts:
        positive=re.sub(r"(?:不要|不做|排除|无需|不含|别做|不用)(?:做|跑|开)?(?:全案|全流程|工厂提案|ODM|快反测款|电商测款|单品棚拍|极速打样起版|前期比稿提案|已有方案出大片)","",text,flags=re.I)
        matched=[k for k,v in PACKAGES.items() if re.search(v,positive,re.I)]
        need(len(matched)<=1,"套餐冲突")
        opts=next(iter(matched),None)
    books=[]
    if opts:
        need(opts in PACKAGES,"未知套餐")
        if opts=="full":
            selected=[k for k in idx if k[0]<="E"]+"F01 F02 F03 F04 F05 F06 G01 G07 XDeck".split()+x.get("channels",[])
            books=["0"+str(i) for i in range(1,7)] if layout_version==LAYOUT_LEGACY else ["proposal"]
        elif opts=="odm":
            selected="B02 B04 B05 B07 C02 C03 C06 D01 D02 D03 G09 XDeck".split()+x.get("applicable",[])
            books=["custom"]
        elif opts=="quick":
            selected="A02 B02 B04 B05 F01 F04 G01 G06 G07".split()
        elif opts=="photo":
            selected=x.get("shots",["F01"])
            need(selected and all(k in idx and k.startswith("F") for k in selected),"商拍须选择 F 卡")
        else:
            groups={"prototype":"CD","pitch":"ABC","shoot":"F"}[opts]
            selected=[k for k in idx if k[0] in groups]
            if opts=="pitch":
                selected+=["D01","D02","D03","XDeck"]
                books=["custom"]
    for token in explicit:
        if token=="strategyPanorama":
            token="strategy"
        if token in EXT:
            ext.append(token)
        elif token.startswith("legacy:") and token[7:] in LEGACY:
            selected.extend(["XDeck"] if token=="legacy:07" else [c for c in idx if c[0] in LEGACY[token[7:]]])
        else:
            selected.append(token)
    negation=False
    for s in re.split(r"[,，。；;、]|以及|并且|同时|(?=不做|不要|不写|排除|无需|不出|别做|不含|不拍|不用)",text):
        if not s:
            continue
        hits,extra=match(s,idx)
        if re.search("不做|不要|不写|排除|无需|不出|别做|不含|不拍|不需要|跳过|禁止|不用",s):
            negation=True
        elif re.match("只|另做|再做|另外|需要|保留|还要",s):
            negation=False
        if negation:
            excluded+=hits
            negext+=extra
            if "财务" in s:
                excluded+=["B04","B05","B06"]
            if "制稿" in s:
                excluded.append("XDeck")
            if "文案" in s:
                excluded.extend(["G01","G02","G03","G04","G05","G06"])
            if "图" in s and not hits:
                excluded.extend(["F01","F02","F03","F04","F05"])
        elif not explicit and not opts:
            selected+=hits
            ext+=extra
    excluded+=x.get("exclusions",[])
    ext=list(dict.fromkeys(k for k in ext if k not in negext and k not in excluded))
    for k in ext:
        selected+=EXT[k]
        if k=="layout07":
            books.append("06")
        if k=="strategy":
            books+=["01","02"]
    need(all(k in idx or k in EXT or k=="XDeck" for k in selected+excluded),"未知任务或排除项")
    removed=sorted(set(selected)&set(excluded))
    selected=list(dict.fromkeys(k for k in selected if k not in excluded))
    if explicit and full_title:
        need(explicit==[full_title],"显式卡名冲突")
    if explicit and text and not excluded and not full_title:
        natural,features=match(text,idx)
        need(set(natural)<=set(selected) and set(features)<=set(ext),"显式任务与请求冲突")
    if not selected and re.search(r"单系列新品研发|新品研发|系列研发|(?:珠宝|首饰)(?:新品|系列)?开发",text):
        return route(dict(x,package="full"))
    if not selected:
        return dict(state="clarify",request=text,choices=["商品或工程","摆位或物料","影像或话术"],cards=[],extensions=[])
    if not explicit and not opts and not re.search("珠宝|首饰|黄金|珠宝柜|门店VI|门店选铺型|首店|VI[-/]?SI|R(?:0[1-9]|1[0-8])-[ABC]|独立街铺|商场有界铺|开放中岛|耳饰|戒指|项链|吊坠|整店|配托|九镜|商业片|按货|柜位|审美锚|XDeck|定位图|制稿|渠道分级|国标|F06|三方合作|合作报价|按件计费|起收件|合作结算|投入回收|反推报价|工厂结算|渠道服务费",text,re.I) and ext and not x.get("jewelry"):
        need(False,"非珠宝扩展请求")
    if not explicit and not opts and not ext and not re.search("珠宝|首饰|黄金|吊坠|项链|钻石|戒指|耳饰|配链|穿链|佩戴图|竞品|整店|柜位|审美锚|商业片|配托|婚嫁旅程|自戴旅程|[A-G]\\d\\d|XDeck",text,re.I) and not x.get("jewelry"):
        need(False,"请限定珠宝对象")
    # 新规范硬顺序（layoutVersion 3.0）：优先声明式读取 index.json 的 requiresV3（先 04 产品设计，再 05 产品规划），保留 2.x 兼容
    if layout_version == LAYOUT_V3:
        edges = {k: list(idx.get(k, {}).get("requiresV3", idx.get(k, {}).get("requires", []))) for k in selected}
        design_anchor = next((c for c in ("D09", "D08", "D02", "D01") if c in selected), None)
        if design_anchor:
            for plan_card in ("B01", "B02", "B04"):
                if plan_card in edges and design_anchor not in edges[plan_card]:
                    edges[plan_card].append(design_anchor)
    else:
        edges = {k: list(idx.get(k, {}).get("requires", [])) for k in selected}
    if "XDeck" in selected:
        edges["XDeck"]=[k for k in selected if k!="XDeck"]
    if "store" in ext and "B07" in edges:
        edges["B07"]+=["E06","G05"]
    if "film" in ext and "F06" in edges:
        edges["F06"]+=["G07"]
    if "strategy" in ext and "B01" in edges:
        edges["B01"]+=["B04","B05","B06"]
    missing={k:[p for p in parents if p not in selected] for k,parents in edges.items()}
    order=topo({k:[p for p in parents if p in selected] for k,parents in edges.items()})
    production={}
    for k in order:
        if k in ("F02","F03","F05","E02","E05","E06","E07","E08"):
            production[k]="商业视觉仅使用 AI 图像生成，复用已确认设计图与六面图锚定，严禁用三维人物或三维场景代替（归口 06-包装建议）"
        elif k in ("D08","D09","F01","F04"):
            production[k]="真实三维模型仅负责产品与工程（结构平面图与正/背/左/右/顶/底六面纯白正交图，归口 04-产品设计）"
        elif k=="F06":
            production[k]="单条 15-20s 4K 16:9 极简多景别产品展示片，仅纯音乐，无人声、无拟音、无静音（归口 07-营销建议）"
    if re.search("纯3[Dd]|纯三维|只用[Bb]lender",text) and set(order)&{"F02","F03","F05"}:
        need(False,"场景与佩戴禁止纯三维假人或三维场景，请改用 AI 商业生成并复用已确认产品效果图或六面图参考")
    stage_map={k:card_to_v3_stage(k) for k in order}
    chapter_map={k:card_to_v3_chapter(k) for k in order}
    editions=["short","full"] if (layout_version==LAYOUT_LEGACY and "06" in books) or "layout07" in ext else []
    from .cooperation import normalize_audience
    audience=normalize_audience(x.get("audience"))
    req_scope=str(x.get("scope") or ("cooperation" if ext==["cooperation"] else "full" if opts=="full" else "stage"))
    separate_stage_decks=bool(x.get("separateStageDecks")) or bool(re.search("分别出|各出独立|单独出两份",text))
    active_stage_codes=sorted({c["code"] for c in chapter_map.values() if c["code"] in V3_PRE_STAGE_SEARCH_RULES})
    pre_stage_search={c:V3_PRE_STAGE_SEARCH_RULES[c] for c in active_stage_codes}
    checkpoint_stage = "08" if ("XDeck" in order and req_scope == "full") else (active_stage_codes[0] if active_stage_codes else ("08" if "XDeck" in order else "01"))
    stage_checkpoint = dict(V3_STAGE_CHECKPOINTS[checkpoint_stage]) if (layout_version == LAYOUT_V3 and checkpoint_stage in V3_STAGE_CHECKPOINTS) else None
    return dict(production=production,state="rescope" if removed and (opts or explicit or ext) else "plan",cards=order,
                layoutVersion=layout_version,workflowOrder="design-before-planning" if layout_version==LAYOUT_V3 else "legacy-2.x",
                designBeforePlanning=layout_version==LAYOUT_V3,planningBeforeDesign=False,
                preStageResearchRequired=layout_version==LAYOUT_V3,preStageSearchChecklist=pre_stage_search,
                confirmationCardPolicy=V3_CONFIRMATION_CARD_POLICY if layout_version==LAYOUT_V3 else None,
                stageCheckpoint=stage_checkpoint,
                audience=audience,scope=req_scope,separateStageDecks=separate_stage_decks,
                stageMap=stage_map,chapterMap=chapter_map,
                proposalChapters=[{"code":c,"title":t,"stageDir":d} for c,t,d in V3_PROPOSAL_CHAPTERS] if layout_version==LAYOUT_V3 and "XDeck" in order else [],
                scenario="三方合作报价与结算" if ext==["cooperation"] else "首店VI-SI" if "storeVI" in ext else "整店货盘与陈列" if "store" in ext else "单系列新品研发",
                editions=editions,legacyMapping=mapping,
                excluded=sorted(set(excluded)),removed=removed,extensions=ext,books=sorted(set(books)),
                requires=edges,needSignedInputs=missing,package=opts,mode=MODES[x["mode"]] if "mode" in x else None,modeNeeded="mode" not in x,
                handoff=[idx[k]["output"] if k in idx else "整体研发提案（七章 PPTX + 同源 PDF）" for k in order])


def load_card(x):
    key=x["card"]
    risk=x.get("risk","")
    if risk.startswith(("CRAFT-","CAD-","DES-","MKT-","LAY-")):
        from .production import lookup
        row=lookup(risk)
        need(key=="XDeck" if row["owner"]=="XDeck" else key in data("index") and key[0] in row["owner"],"非本风险责任卡")
        return dict(L0=key,L1=(ROOT/"references/v2/production.md").read_text() if key=="XDeck" else load_card({"card":key})["L1"],
                    L2=row["inspect"],L3=row,stop="同错两轮，交总控（coordinator）复核" if x.get("failures",0)>=2 else False)
    if risk.startswith(("VI-","VIS-","XDECK-")) or risk=="craft-03":
        if risk=="craft-03":
            need(key in data("index") and key[0] in "BCDF","工艺仅供 B/C/D/F 按需调用")
            return dict(L0=key,L1=load_card({"card":key})["L1"],L2="独立来源、结构版和权限核对",L3={"task":"craft03","card":key})
        row=data("visual-risks")[risk]
        allowed={"VI01":"E","VI02":"F","XDeck":"X"}
        need(key=="XDeck" if row["domain"]=="XDeck" else key in data("index") and key[0]==allowed[row["domain"]],"风险不属于该卡")
        return dict(L0=key,L1=(ROOT/"references/v2/visual.md").read_text() if key=="XDeck" else load_card({"card":key})["L1"],
                    L2=row["inspect"],L3=row,stop="同错两轮，交总控（coordinator）复核" if x.get("failures",0)>=2 else False)
    item=data("index")[key]
    result={"L0":item,"L1":(ROOT/"cards"/(key+".md")).read_text()}
    if x.get("risk") or x.get("failed"):
        deep=data("checks/"+key)
        result["L2"]=deep["procedure"]
        pool=deep["exceptions"]
        risk=x.get("risk","")
        if risk.startswith("CT-"):
            pool=data("checks/channel")
        elif risk.startswith("STR-"):
            need(key in EXT["strategy"],"非战略供稿卡")
            pool=data("checks/strategy")
        exact=[r for r in pool if risk==r["id"]]
        need(exact or not re.fullmatch(r"(?:(?:[A-G]\d\d|CT|STR|AD|POOL)-\d+|[白戴景微]\d\d)",risk),"编号未归属此卡")
        result["L3"]=(exact or sorted(pool,key=lambda r:len(set(risk)&set(r["reject"])),reverse=True))[0]
        result["reason"]=risk or "验货失败"
    if x.get("failures",0)>=2:
        result["stop"]="同错两轮，交总控（coordinator）复核"
    return result


def bridge(tool,argv):
    allowed={p.split("/")[-1]:p for p in parse((ROOT/"pack.json").read_bytes())["companionTools"]}
    need(tool in allowed and isinstance(argv,list) and all(isinstance(a,str) and not a.startswith("--passed") for a in argv),"非领域工具或非法参数")
    return subprocess.run([sys.executable,"-B",str(ROOT/allowed[tool]),*argv],check=False).returncode
