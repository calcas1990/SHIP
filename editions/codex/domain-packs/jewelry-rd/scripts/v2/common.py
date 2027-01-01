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
