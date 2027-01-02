#!/usr/bin/env python3
"""珠宝 2.0.0 目录、独交计算、真源与八工具桥。"""
import argparse
import subprocess
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from v2.common import axis, build_v3_delivery_plan, canonical, digest, need, parse, read, safe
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
    elif task=="cooperation":
        from v2.cooperation import compute_three_party_economics, evaluate_sku_unit_economics, filter_disclosure
        out=compute_three_party_economics(payload)
        if "unitEconomics" in payload:
            out["unitEconomics"]=evaluate_sku_unit_economics(payload["unitEconomics"])
        aud=job.get("audience") or payload.get("audience")
        if aud:
            out=filter_disclosure(out,aud,bilateral_disclosure=payload.get("bilateralDisclosure"))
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
    parser.add_argument(
        "command",
        choices=[
            "route","card","run","truth","recheck","bridge","migrate-roles","delivery-plan",
            "init-project","init-layout","export-xlsx","v3-deck-plan","v3-deck-build","v3-deck-qa","cooperation",
        ],
    )
    parser.add_argument("input",nargs="?",default=None,help="工作单 JSON 或原脚本文件名")
    parser.add_argument("--input",dest="input_opt",default=None,help="输入文件路径（可用于 migrate-roles / export-xlsx / v3-deck-* / cooperation）")
    parser.add_argument("--out",type=Path,default=None,help="输出文件路径（migrate-roles / v3-deck-build 可选）")
    parser.add_argument("--out-dir",type=Path,default=None,help="输出目录（v3-deck-plan 可选）")
    parser.add_argument("--stages",default=None,help="按需阶段编号，逗号分隔如 02,04 或 full")
    parser.add_argument("--scope",choices=["full","stage","cooperation"],default=None,help="3.0 提案范围：full（默认七章+同源PDF）、stage（仅指定阶段）或 cooperation（仅合作报价）")
    parser.add_argument("--audience",default=None,help="目标受众：internal（内部领导）/ factory（工厂）/ channel（品牌或渠道）/ executor（项目执行人）")
    parser.add_argument("--separate-stage-decks",action="store_true",help="指定多阶段（如 02,04）时各出独立 PPTX 规划")
    parser.add_argument("--workbooks",default=None,help="按需导出的标准 Excel 键，逗号分隔如 planning,competitors")
    parser.add_argument("--pptx",type=Path,default=None,help="待检 .pptx 路径（v3-deck-qa 可选）")
    parser.add_argument("--export-pdf",action="store_true",help="同源导出 PDF（v3-deck-build）")
    parser.add_argument("--no-pdf",action="store_true",help="跳过同源 PDF 导出（v3-deck-build）")
    parser.add_argument("--profile",type=Path,default=None,help="本地私有 local-profile.json 路径（仅用于私有 roleAliases 兼容或迁移）")
    parser.add_argument("--legacy-writer",action="append",default=[],help="显式指定历史旧 writer 名称（仅用于 migrate-roles）")
    parser.add_argument("--compat-legacy-roles",action="store_true",help="仅限 recheck 只读复验历史项目时按本地私有 roleAliases 兼容旧角色名")
    parser.add_argument("--vault",type=Path)
    parser.add_argument("--pin")
    parser.add_argument("--project",type=Path)
    if len(sys.argv)>1 and sys.argv[1]=="bridge":
        need(len(sys.argv)>=3,"缺工具名")
        return bridge(sys.argv[2],sys.argv[3:])
    args=parser.parse_args()
    in_arg=args.input_opt or args.input
    if args.command in ("init-project","init-layout"):
        from v2.workspace_tools import init_v3_layout
        need(args.project,"init-project 需要 --project <目录>")
        job=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8")) if in_arg else {}
        stages=args.stages or job.get("stages")
        result=init_v3_layout(args.project,stages=stages,skus=job.get("skus"),marketing_modules=job.get("marketingModules"))
        print(canonical(result).decode())
        return 0
    if args.command=="export-xlsx":
        from v2.workspace_tools import export_standard_xlsx
        need(args.project,"export-xlsx 需要 --project <目录>")
        job=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8")) if in_arg else {}
        wbs=args.workbooks or job.get("workbooks")
        result=export_standard_xlsx(args.project,workbooks=wbs,data=job)
        print(canonical(result).decode())
        return 0 if result.get("passed") else 1
    if args.command=="cooperation":
        from v2.cooperation import compute_three_party_economics,evaluate_sku_unit_economics,filter_disclosure
        need(in_arg,"cooperation 需要输入 JSON 规格文件")
        job=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8"))
        out=compute_three_party_economics(job)
        if "unitEconomics" in job:
            out["unitEconomics"]=evaluate_sku_unit_economics(job["unitEconomics"])
        aud=args.audience or job.get("audience")
        if aud:
            out=filter_disclosure(out,aud,bilateral_disclosure=job.get("bilateralDisclosure"))
        print(canonical(out).decode())
        return 0
    if args.command=="v3-deck-plan":
        from jewelry_deck_plan import build_v3_proposal_plan
        need(in_arg,"v3-deck-plan 需要输入 JSON 规格文件")
        job=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8"))
        eff_scope=args.scope or str(job.get("scope") or "full")
        eff_stages=[s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else job.get("stages")
        eff_audience=args.audience or job.get("audience") or "internal"
        eff_sep=bool(args.separate_stage_decks or job.get("separateStageDecks"))
        result=build_v3_proposal_plan(
            job["seriesName"],
            job.get("skus",[]),
            channel_plan=job.get("channelPlan"),
            representative_skus=job.get("representativeSkus"),
            scope=eff_scope,
            stages=eff_stages,
            audience=eff_audience,
            cooperation=job.get("cooperation"),
            separate_stage_decks=eff_sep,
            slides_override=job.get("slides"),
            bilateral_disclosure=job.get("bilateralDisclosure"),
            include_section_dividers=bool(job.get("includeSectionDividers")),
            project_root=args.project.expanduser().resolve() if args.project else job.get("projectRoot"),
            kpis=job.get("kpis"),
            marketing_timeline=job.get("marketingTimeline"),
        )
        if args.out_dir:
            od=args.out_dir.expanduser().resolve()
            od.mkdir(parents=True,exist_ok=True)
            pf=od/"v3-proposal-plan.json"
            pf.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            result["planFile"]=str(pf)
        print(canonical(result).decode())
        return 0
    if args.command=="v3-deck-build":
        from jewelry_pptx_build import build_v3_stdlib_pptx,export_same_source_pdf,validate_v3_leadership_build_policy
        need(in_arg and args.out,"v3-deck-build 需要输入规划 JSON 与 --out <目标.pptx>")
        plan=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8"))
        errs=validate_v3_leadership_build_policy(plan)
        need(not errs,"; ".join(errs))
        out_p=args.out.expanduser().resolve()
        res=build_v3_stdlib_pptx(plan,out_p)
        scope=str(plan.get("scope") or "full")
        want_pdf=(scope=="full" and not args.no_pdf) or bool(args.export_pdf)
        res["pdfExport"]=export_same_source_pdf(out_p) if want_pdf else {"exported":False,"status":"NOT_REQUIRED_FOR_STAGE"}
        res["scope"]=scope
        res["requireSameSourcePdf"]=bool(plan.get("requireSameSourcePdf",scope=="full"))
        print(canonical(res).decode())
        return 0
    if args.command=="v3-deck-qa":
        from jewelry_deck_qa import qa_v3_proposal_chapters
        need(in_arg,"v3-deck-qa 需要输入规划 JSON")
        plan=json.loads(Path(in_arg).expanduser().resolve().read_text(encoding="utf-8"))
        rep=qa_v3_proposal_chapters(
            plan,
            list(plan.get("requiredFolderDrawingSkus") or []),
            project_root=args.project.expanduser().resolve() if args.project else None,
            pptx_path=args.pptx.expanduser().resolve() if args.pptx else None,
        )
        print(canonical(rep).decode())
        return 0 if rep.get("passed") else 1
    need(in_arg,"缺少输入文件路径")
    f=safe(in_arg)
    job=parse(read(f))
    if args.command=="migrate-roles":
        from v2.truth import migrate_roles_doc
        res=migrate_roles_doc(job,legacy_writers=args.legacy_writer,profile=args.profile)
        if args.out:
            out_p=args.out.expanduser().resolve()
            out_p.parent.mkdir(parents=True,exist_ok=True)
            out_p.write_text(json.dumps(res["migrated"],ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            res["outPath"]=str(out_p)
        print(canonical(res).decode())
        return 0
    if args.command in ("truth","recheck"):
        from v2.truth import commit
        need(args.project and args.vault and args.pin,"需独立授权根、摘要与项目")
        result=commit(
            job,args.project,args.vault,args.pin,
            delivery=(args.command=="recheck"),
            compat_legacy_roles=args.compat_legacy_roles,
            profile=args.profile,
        )
    elif args.command=="delivery-plan":
        result=build_v3_delivery_plan(job["seriesName"],job.get("skus",[]),scope=job.get("scope","full"))
    elif args.command=="run":
        result=execute(job,f.parent,args.vault,args.pin)
    else:
        result=(route if args.command=="route" else load_card)(job)
    print(canonical(result).decode())
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError,subprocess.SubprocessError) as e:
        print(json.dumps(dict(status="blocked",reason=str(e),approved=False),ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
