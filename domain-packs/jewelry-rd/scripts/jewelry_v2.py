#!/usr/bin/env python3
"""珠宝 2.0.0 目录、独交计算、真源与八工具桥。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from v2.common import axis, canonical, digest, need, parse, read, safe
from v2.router import bridge, load_card, route


def execute(job,root,vault=None,pin=None):
    plan=route(job)
    need(plan["state"]=="plan","范围未决或需重签")
    tasks=list(plan["extensions"]) or plan["cards"]
    need(len(tasks)==1 and not plan["package"],"逐键派单，套餐先审范围")
    task=tasks[0]
    payload=job["input"]
    axis(payload)
    if task=="cad04":
        from v2.cad import audit
        out=audit(payload,root,vault,pin)
    elif task=="layout07":
        from v2.editorial import editorial
        out=editorial(payload,root)
    elif task in ("design05","gtm06") or (task=="craft03" and ("recipe" in payload or "operation" in payload)):
        from v2.production import craft,design,gtm
        out={"design05":design,"gtm06":gtm,"craft03":craft}[task](payload,root)
    elif task in ("storeVI","studio","swatch","craft03","backfill"):
        from v2.visual import store_vi,studio,swatch,craft
        from v2.backfill import feed
        import re
        text=job.get("request","")
        if task=="storeVI":
            payload=dict(payload)
            for token,value in (("独立街铺","S10"),("商场有界铺","S11"),("开放中岛","S12")):
                if token in text:
                    need(payload.setdefault("prototype",value)==value,"店型冲突")
            choices=re.findall(r"R(?:0[1-9]|1[0-8])-[ABC]",text.upper())
            if choices:
                need(len(choices)==1 and payload.setdefault("set","single")=="single" and payload.setdefault("shot",choices[0])==choices[0],"单镜头范围冲突")
            if not choices and re.search("全套|完整提案|54镜|54张",text):
                need(payload.setdefault("set","full")=="full","门店范围冲突")
            if not choices and re.search("深化|采购细节|施工细节",text):
                need(payload.setdefault("set","detail")=="detail","门店范围冲突")
            if "首店" in text and not choices:
                payload.setdefault("set","first")
            if "无茶歇" in text or "没有茶歇" in text:
                need(payload.setdefault("tea",False) is False,"接待范围冲突")
            elif "有茶歇" in text:
                need(payload.setdefault("tea",True) is True,"接待范围冲突")
            if "筹备" in text:
                payload["preparation"]=True
        if task=="studio":
            pose=payload["slots"]["品类景别与动作"]["镜头编号"]
            need(all(p==pose for p in re.findall(r"(?<![A-Z])[NREWP][1-4](?!\d)",text.upper())),"配搭口令冲突")
        out=({"storeVI":store_vi,"studio":studio}[task](payload,root,vault,pin) if task in ("storeVI","studio")
             else {"craft03":craft,"backfill":feed,"swatch":swatch}[task](payload,root))
    elif task=="channel":
        from v2.channel import diagnose
        out=diagnose(payload)
    elif task in ("store","display"):
        from v2.store import plan as store, display
        out=(store if task=="store" else display)(payload)
    elif task=="strategy":
        from v2.strategy import analyze
        if "masterRef" in payload:
            from v2.common import evidence
            need("master" not in payload,"不可同时指定两份主数据")
            payload=dict(payload,master=parse(evidence(root,payload["masterRef"],["read"],payload)))
        out=analyze(payload)
    elif task=="film":
        from v2.motion import film
        out=film(payload,root)
    elif task in ("deck","XDeck","quadrant"):
        from v2.deck import compose,quadrant
        out=(quadrant if task=="quadrant" else compose)(payload,root)
    elif task in ("anchor","standards"):
        from v2.cards import anchor,standards
        out=(anchor if task=="anchor" else standards)(payload)
    else:
        from v2.cards import run
        out=run(task,payload,root,vault,pin)
    if job.get("inspection"):
        from v2.production import inspect_register
        domain={"craft03":"craft","cad04":"cad","design05":"design","gtm06":"gtm","layout07":"layout"}[task]
        out["inspection"]=inspect_register(payload,root,vault,pin,domain,out)
    return dict(plan=plan,task=task,inputHash=digest(payload),output=out,outputHash=digest(out),status="review",approved=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["route","card","run","truth","recheck","bridge"])
    parser.add_argument("input",help="工作单 JSON 或原脚本文件名")
    parser.add_argument("--vault",type=Path)
    parser.add_argument("--pin")
    parser.add_argument("--project",type=Path)
    if len(sys.argv)>1 and sys.argv[1]=="bridge":
        need(len(sys.argv)>=3,"缺工具名")
        return bridge(sys.argv[2],sys.argv[3:])
    args=parser.parse_args()
    f=safe(args.input)
    job=parse(read(f))
    if args.command in ("truth","recheck"):
        from v2.truth import commit
        need(args.project and args.vault and args.pin,"需独立授权根、摘要与项目")
        result=commit(job,args.project,args.vault,args.pin,args.command=="recheck")
    elif args.command=="run":
        result=execute(job,f.parent,args.vault,args.pin)
    else:
        result=(route if args.command=="route" else load_card)(job)
    print(canonical(result).decode())
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError) as e:
        print(json.dumps(dict(status="blocked",reason=str(e),approved=False),ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
