"""Canonical inputs and object-scoped evidence. Never follow a supplied symlink."""
import datetime as dt
import hashlib
import json
import os
import re
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODES = {"owner_light":"principal", "enterprise_compliance":"enterprise",
         "principal":"principal", "enterprise":"enterprise"}
TIERS = tuple("CT-M"+str(i) for i in range(1,5))
UNKNOWN = "[UNVERIFIED_NEEDS_BENCH_TEST]"

# 新项目统一中文规范（jewelry-rd 3.0 布局真源，旧项目 2.x 仅只读兼容）
LAYOUT_V3 = "3.0"
LAYOUT_LEGACY = "2.x"
V3_STAGE_DIRS = {
    "00": "00-原始资料",
    "01": "01-研发目标",
    "02": "02-市场调研",
    "03": "03-研发方向",
    "04": "04-产品设计",
    "05": "05-产品规划",
    "06": "06-包装建议",
    "07": "07-营销建议",
    "08": "08-整体提案",
    "99": "99-系统管理",
}
V3_STORAGE_ONLY_STAGES = ("00", "99")
V3_PHASE_SUBDIRS = ("过程", "最终结果")
V3_SKU_SUBDIRS = (
    "01-设计图",
    "02-三维模型",
    "03-工程结构图",
    "04-六面白底图",
    "05-产品展示视频",
    "06-商业效果图",
    "07-模特配搭图",
    "08-静物场景图",
    "09-工厂起版资料",
)
V3_SIX_VIEW_FILES = (
    "01-正面.png",
    "02-背面.png",
    "03-左侧面.png",
    "04-右侧面.png",
    "05-顶面.png",
    "06-底面.png",
)
V3_MARKETING_SUBDIRS = (
    "01-产品价值与内容",
    "02-终端视觉陈列",
    "03-新媒体传播",
    "04-公关与活动",
)
V3_PROPOSAL_CHAPTERS = (
    ("01", "研发目标", "01-研发目标"),
    ("02", "市场研究", "02-市场调研"),
    ("03", "研发方向", "03-研发方向"),
    ("04", "产品设计与三维建模", "04-产品设计"),
    ("05", "产品规划", "05-产品规划"),
    ("06", "包装建议", "06-包装建议"),
    ("07", "营销建议", "07-营销建议"),
)
V3_PLANNING_SHEETS = (
    "渠道规划",
    "产品规划",
    "渠道配货",
    "价格规划",
    "成本利润",
    "销售预测",
    "上市计划",
    "研发任务",
)
V3_OPERATING_ROLES = ("主推款", "辅助款", "促销款")
V3_PRODUCT_ATTRIBUTES = ("高定", "形象", "走量", "引流")
LEGACY_STAGE_MARKERS = (
    "01-market-research",
    "02-product-planning",
    "03-design",
    "04-3d-cad",
    "05-vi-packaging",
    "06-marketing",
    "07-deck",
    "DELIVERABLES",
)


def detect_project_layout(project_root):
    """按项目目录特征判定版本：新项目/空目录默认 3.0 中文结构，旧英文目录/旧 control/truth.json 保持 2.x 只读兼容。"""
    p = Path(project_root)
    if not p.exists():
        return LAYOUT_V3
    v3_markers = tuple(V3_STAGE_DIRS.values())
    if any((p / d).exists() for d in v3_markers):
        return LAYOUT_V3
    if (p / "control" / "truth.json").exists() or any((p / d).exists() for d in LEGACY_STAGE_MARKERS):
        return LAYOUT_LEGACY
    return LAYOUT_V3


def card_to_v3_stage(card):
    """旧卡号到新中文一级目录的显式映射（严禁用数组下标推算；新序：先 04 产品设计，再 05 产品规划）。"""
    if card == "XDeck":
        return V3_STAGE_DIRS["08"]
    if not isinstance(card, str) or len(card) < 2:
        raise Block(f"未知卡号：{card}")
    prefix = card[0].upper()
    if prefix == "A":
        return V3_STAGE_DIRS["02"]
    if prefix == "B":
        return V3_STAGE_DIRS["05"]
    if prefix == "C":
        return V3_STAGE_DIRS["03"]
    if prefix == "D":
        return V3_STAGE_DIRS["04"]
    if prefix == "E":
        return V3_STAGE_DIRS["06"]
    if prefix == "F":
        num = int(card[1:]) if card[1:].isdigit() else 1
        if num in (1, 4):
            return V3_STAGE_DIRS["04"]
        if num in (2, 3, 5):
            return V3_STAGE_DIRS["06"]
        return V3_STAGE_DIRS["07"]
    if prefix == "G":
        return V3_STAGE_DIRS["07"]
    raise Block(f"未映射卡号：{card}")


def card_to_v3_chapter(card):
    """旧卡号到整体提案固定七章的独立映射。"""
    stage = card_to_v3_stage(card)
    for code, title, st in V3_PROPOSAL_CHAPTERS:
        if st == stage:
            return {"code": code, "title": title, "stageDir": st}
    return {"code": "00", "title": "整体提案", "stageDir": V3_STAGE_DIRS["08"]}


def sku_folder_name(index, sku, name):
    """逐款目录命名：序号-款号-产品名称（序号不作为款号）。"""
    return f"{int(index):02d}-{str(sku).strip()}-{str(name).strip()}"


def build_v3_delivery_plan(series_name, skus, scope="full"):
    """按唯一款号去重计算新规范交付计划；单项委托不触发全案、建模、视频或汇报册。"""
    need(isinstance(series_name, str) and series_name.strip(), "系列名不能为空")
    unique_skus = []
    seen = set()
    for item in skus or []:
        code = str(item.get("sku") or item.get("skuCode") or item.get("id") or "").strip()
        need(code, "款号不能为空")
        if code in seen:
            continue
        seen.add(code)
        unique_skus.append(dict(item, sku=code, name=str(item.get("name") or code).strip()))
    n = len(unique_skus)
    if scope != "full":
        return {
            "layoutVersion": LAYOUT_V3,
            "seriesName": series_name,
            "scope": scope,
            "uniqueSkuCount": n,
            "fullProposalTriggered": False,
            "modelingTriggered": False,
            "videoTriggered": False,
            "proposalDeckTriggered": False,
            "skus": [s["sku"] for s in unique_skus],
        }
    sku_entries = []
    for idx, s in enumerate(unique_skus, 1):
        folder = sku_folder_name(idx, s["sku"], s["name"])
        base = f"{V3_STAGE_DIRS['04']}/最终结果/{folder}"
        sku_entries.append({
            "index": idx,
            "sku": s["sku"],
            "name": s["name"],
            "folder": base,
            "modelFiles": [f"{base}/02-三维模型/最终可编辑模型.blend", f"{base}/02-三维模型/毫米工程模型.stl"],
            "engineeringDrawingDir": f"{base}/03-工程结构图",
            "sixViewFiles": [f"{base}/04-六面白底图/{fn}" for fn in V3_SIX_VIEW_FILES],
            "videoFile": f"{base}/05-产品展示视频/{s['sku']}-产品展示.mp4",
            "marketingVideoStage": V3_STAGE_DIRS["07"],
            "videoSpec": {
                "durationSec": 15,
                "maxDurationSec": 20,
                "fps": 30,
                "aspect": "16:9",
                "resolution": "3840x2160",
                "audioMode": "pure-instrumental",
                "allowVoice": False,
                "allowFoley": False,
                "allowSilent": False,
            },
            "aiCommercialDirs": {
                "commercial": f"{base}/06-商业效果图",
                "wearing": f"{base}/07-模特配搭图",
                "stillLife": f"{base}/08-静物场景图",
                "packagingStage": V3_STAGE_DIRS["06"],
            },
            "factoryPackDir": f"{base}/09-工厂起版资料",
        })
    proposal_base = f"{V3_STAGE_DIRS['08']}/最终结果/{series_name}整体研发提案"
    return {
        "layoutVersion": LAYOUT_V3,
        "seriesName": series_name,
        "scope": "full",
        "workflowOrder": "design-before-planning",
        "uniqueSkuCount": n,
        "fullProposalTriggered": True,
        "counts": {
            "models": n,
            "engineeringDrawingSets": n,
            "sixViewWhiteRenders": 6 * n,
            "productVideos": n,
            "proposalPptx": 1,
            "proposalPdf": 1,
        },
        "chapters": [{"code": c, "title": t, "stageDir": d} for c, t, d in V3_PROPOSAL_CHAPTERS],
        "proposalPptx": f"{proposal_base}.pptx",
        "proposalPdf": f"{proposal_base}.pdf",
        "marketingOutputs": [f"{V3_STAGE_DIRS['07']}/最终结果/{sub}" for sub in V3_MARKETING_SUBDIRS],
        "planningWorkbook": f"{V3_STAGE_DIRS['05']}/最终结果/产品规划总表.xlsx",
        "planningSheets": list(V3_PLANNING_SHEETS),
        "skuDeliverables": sku_entries,
    }


class Block(ValueError):
    pass


def need(ok, issue):
    if not ok:
        raise Block(issue)


def required(obj, names):
    for key in names.split():
        value = obj.get(key)
        need(value is not None and value not in ([], {}, "") and str(value).strip(), "缺少 "+key)
    return obj


def distinct(seq, reason="重复键"):
    seq = list(seq)
    need(len(seq)==len(set(seq)), reason)
    return seq


def number(x, minimum=0):
    need(type(x) in (int,str,D) and re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?",str(x)), "定点数格式")
    n = D(x)
    need(n.is_finite() and (minimum is None or n >= minimum), "数值超界")
    return n


def positive(x):
    x=number(x)
    need(x>0, "必须为正")
    return x


def count(x, low=0):
    need(type(x) is int and x>=low, "计数无效")
    return x


def canonical(x):
    return json.dumps(x, ensure_ascii=False, separators=(",",":"), sort_keys=True,
                      allow_nan=False,default=lambda v: format(v,"f") if isinstance(v,D) else invalid(v)).encode()


def digest(x):
    return hashlib.sha256(x if isinstance(x,bytes) else canonical(x)).hexdigest()


def invalid(value):
    raise Block("禁止非定点数或非法类型")


def parse(raw):
    def pairs(entries):
        distinct(k for k,v in entries)
        return dict(entries)
    return json.loads(raw,object_pairs_hook=pairs,parse_float=invalid,parse_constant=invalid)


def data(name):
    need(re.fullmatch(r"(?:(?:checks/)?[A-Za-z0-9.]+|vi-store|vis-studio|visual-risks)",name), "无效索引")
    return parse((ROOT/"references"/"v2"/(name+".json")).read_bytes())


def safe(path):
    p=Path(path).absolute()
    need(".." not in p.parts and all(not x.is_symlink() for x in [*reversed(p.parents),p]),"路径越界或软链")
    return p


def read(path):
    p=safe(path)
    need(p.is_file() and p.stat().st_nlink==1, "证据须为独立普通文件")
    with os.fdopen(os.open(p,os.O_RDONLY | os.O_NOFOLLOW),"rb") as f:
        raw=f.read()
    need(raw,"空证据")
    return raw


def stamp(x):
    need(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)",x),"日期格式或时区")
    return dt.datetime.fromisoformat(x.replace("Z","+00:00"))


def now():
    return dt.datetime.now(dt.timezone.utc)


def axis(x):
    if isinstance(x,dict):
        for k,v in x.items():
            if k=="engineeringMaturity":
                need(re.fullmatch(r"ENG-M[1-7]",str(v)) and x.get("object") and x.get("rev"),"CT-18 工程轴或对象版")
            elif k=="channelTier":
                need(v in TIERS and x.get("outlet") and x.get("zone") and x.get("wave"),"CT-18 柜位波次")
            axis(v)
    elif isinstance(x,list):
        for v in x:
            axis(v)
    elif isinstance(x,str):
        need(not re.search(r"(?<![A-Za-z0-9-])M[1-7](?![A-Za-z0-9])",x,re.I),"CT-18 裸码")


def evidence(root, obj, actions=("read",), context=None):
    required(obj,"path sha256 tenantId projectId object rev actions validTo")
    need(context and all(obj[k]==context[k] for k in ("tenantId","projectId","object","rev")),"越租户或错版")
    need(isinstance(obj["actions"],list) and set(actions)<=set(obj["actions"]) and not obj.get("revoked")
         and now()<stamp(obj["validTo"]), "撤权、过期或授权不足")
    p=Path(obj["path"])
    need(not p.is_absolute() and ".." not in p.parts,"证据越界")
    raw=read(safe(root)/p)
    need(digest(raw)==obj["sha256"],"实件摘要不合")
    return raw


def topo(edges):
    seen,stack,order=set(),[],[]
    def visit(k):
        need(k in edges,"缺父件 "+k)
        need(k not in stack,"依赖环 "+"/".join(stack+[k]))
        if k not in seen:
            stack.append(k)
            for parent in edges[k]:
                visit(parent)
            stack.pop()
            seen.add(k)
            order.append(k)
    for k in edges:
        visit(k)
    return order
