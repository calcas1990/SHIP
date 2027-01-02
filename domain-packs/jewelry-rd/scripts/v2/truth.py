"""总控（coordinator）单写。可信根由调用方独立固定，项目输入不得指定授权库或 pin。"""
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from .common import (
    Block,
    LAYOUT_LEGACY,
    LAYOUT_V3,
    MODES,
    ROOT,
    TIERS,
    V3_STAGE_DIRS,
    axis,
    canonical,
    card_to_v3_stage,
    data,
    detect_project_layout,
    digest,
    distinct,
    need,
    now,
    number,
    parse,
    read,
    required,
    safe,
    stamp,
    topo,
)


def load_roles():
    return data("roles")


def canonical_writer():
    return str(load_roles()["canonicalWriter"])


def _load_private_role_aliases(profile=None, workspace=None):
    scripts_candidates = [
        ROOT.parents[2] / "scripts",
        ROOT.parents[1] / "scripts",
    ]
    for sc in scripts_candidates:
        if (sc / "ship_policy.py").is_file():
            if str(sc) not in sys.path:
                sys.path.insert(0, str(sc))
            break
    try:
        import ship_policy
    except ImportError:
        return {}
    ws = Path(workspace).resolve() if workspace else ROOT.parents[2]
    res = ship_policy.load_policy_result(ws, explicit_profile=profile)
    need(res.is_ok, f"私有配置加载失败：{res.error_code} {res.error_detail}")
    return ship_policy.resolve_role_aliases(res.policy)


def validate(doc, compat_legacy_roles=False, profile=None):
    schema=data("truth.schema")
    cw=canonical_writer()
    legacy_used=False
    doc_to_check=doc
    if compat_legacy_roles and isinstance(doc,dict):
        aliases=_load_private_role_aliases(profile=profile).get(cw,[])
        if doc.get("writer") in aliases and doc.get("schemaVersion") in ("2.0","2.1"):
            doc_to_check=dict(doc,schemaVersion="2.1",writer=cw)
            legacy_used=True
    def check(v,s):
        if "$ref" in s:
            return check(v,schema["$defs"][s["$ref"].split("/")[-1]])
        def fits(rule):
            try:
                check(v,rule)
                return True
            except Block:
                return False
        if "oneOf" in s:
            need(sum(fits(r) for r in s["oneOf"])==1,"类型分支")
        if "not" in s:
            need(not fits(s["not"]),"禁止值")
        if "const" in s:
            need(v==s["const"] and type(v)==type(s["const"]),"固定字段")
        if "enum" in s:
            need(v in s["enum"],"枚举")
        types=s.get("type")
        if types:
            kind={str:"string",list:"array",int:"integer",bool:"boolean",dict:"object",type(None):"null"}.get(type(v))
            need(kind in ([types] if isinstance(types,str) else types),"字段类型")
        if isinstance(v,dict):
            props=s.get("properties",{})
            need(set(s.get("required",[]))<=v.keys(),"缺必填字段")
            need(s.get("additionalProperties",True) or v.keys()<=props.keys(),"未知字段")
            for k in v.keys()&props.keys():
                check(v[k],props[k])
        if isinstance(v,list) and "items" in s:
            need(len(v)>=s.get("minItems",0),"空集合")
            for obj in v:
                check(obj,s["items"])
        if type(v) is int and "minimum" in s:
            need(v>=s["minimum"],"版本下限")
        if isinstance(v,str):
            need(v.strip() and len(v)<=s.get("maxLength",len(v)) and re.fullmatch(s.get("pattern",r"[\s\S]+"),v),"文本或标识")
            if s.get("format")=="date-time":
                stamp(v)
        for clause in s.get("allOf",[]):
            check(v,clause)
        if "if" in s:
            check(v,s.get("then" if fits(s["if"]) else "else",{}))
    check(doc_to_check,schema)
    axis(doc_to_check)
    return legacy_used


def migrate_roles_doc(doc, legacy_writers=None, profile=None):
    """Explicitly migrate legacy truth.json / authority.json / project-scope.json writer fields to coordinator."""
    need(isinstance(doc,dict),"迁移输入必须为 JSON 对象")
    cw=canonical_writer()
    allowed_legacy=set()
    if legacy_writers:
        for lw in legacy_writers:
            if isinstance(lw,str) and lw.strip():
                allowed_legacy.add(lw.strip())
    if profile or not allowed_legacy:
        aliases=_load_private_role_aliases(profile=profile).get(cw,[])
        allowed_legacy.update(aliases)
    need(allowed_legacy,"migrate-roles 需要显式传入 --legacy-writer 或在本地私有 profile 中配置 roleAliases.coordinator")
    out=json.loads(json.dumps(doc))
    changed_fields=[]
    if "writer" in out and out["writer"] in allowed_legacy:
        out["writer"]=cw
        changed_fields.append("writer")
    if "frozenBy" in out and out["frozenBy"] in allowed_legacy:
        out["frozenBy"]=cw
        changed_fields.append("frozenBy")
    if out.get("schemaVersion")=="2.0" and "writer" in out and out["writer"]==cw:
        out["schemaVersion"]="2.1"
        changed_fields.append("schemaVersion")
    return dict(
        migrated=out,
        changedFields=changed_fields,
        canonicalWriter=cw,
        requiresResign=bool(changed_fields),
        newSha256=digest(out),
        note="请同步更新 authority.json 的签据摘要（decisions[*].hash）与 --pin 后重新验签。" if changed_fields else "无需迁移，字段已符合通用规范。",
    )


def impact(previous,doc,deps):
    old={r["key"]:r for r in previous["deliverables"]}
    facts={f["id"]:f for f in previous["facts"]}
    changed={f["id"] for f in doc["facts"] if facts.pop(f["id"],None)!=f}|set(facts)
    reset=any(doc[k]!=previous[k] for k in ("scopeHash","policyRef","brandRef","styleRef","rightsRef","mode"))
    invalid=set()
    for k in topo({k:v["parents"] for k,v in deps.items()}):
        row=next(r for r in doc["deliverables"] if r["key"]==k)
        if reset or old.get(k)!=row or changed.intersection(deps[k]["facts"]) or invalid.intersection(deps[k]["parents"]):
            invalid.add(k)
    twins={k for k,z in deps.items() if z.get("deck")=="06"}
    if invalid & twins:
        invalid.update(twins)
        for k in topo({k:v["parents"] for k,v in deps.items()}):
            if invalid.intersection(deps[k]["parents"]):
                invalid.add(k)
    return sorted(invalid|set(old).difference(deps))


def audit(doc,old,vault,pin,delivery=False,compat_legacy_roles=False,profile=None):
    need(not compat_legacy_roles or delivery,"--compat-legacy-roles 仅限历史项目只读复验（recheck），禁止用于新项目签收")
    legacy_used=validate(doc,compat_legacy_roles=compat_legacy_roles,profile=profile)
    cw=canonical_writer()
    allowed_writers={cw}
    if compat_legacy_roles:
        aliases=_load_private_role_aliases(profile=profile).get(cw,[])
        allowed_writers.update(aliases)
    root=safe(vault)
    raw=read(root/"authority.json")
    need(digest(raw)==pin,"授权根摘要")
    auth=parse(raw)
    def bound(record):
        need(all(record[k]==doc[k] for k in ("tenantId","projectId")),"跨租户或项目")
    bound(auth)
    if auth["writer"]!=cw and auth["writer"] in allowed_writers:
        legacy_used=True
    need((delivery or auth["writerUid"]==os.geteuid()) and auth["writer"] in allowed_writers,"无单写权限")
    need(auth.get("activeRevision")==doc["revision"],"授权已换版")
    receipt=auth["decisions"][doc["receiptRef"]]
    need(receipt["hash"]==digest(doc) and receipt["mode"]==doc["mode"] and receipt["scopeHash"]==doc["scopeHash"]
         and receipt["decision"]=="approve" and doc["receiptRef"] not in auth["revoked"],"签据错版或撤销")
    signed=stamp(receipt["signedAt"])
    need(signed<=now()<stamp(receipt["validTo"]),"签据时效")
    need(receipt["owner"]==auth["principal"],"委托方签者")
    if doc["mode"]=="enterprise":
        need(receipt.get("reviewer") in auth["reviewers"] and receipt["reviewer"]!=receipt["owner"] and receipt["reviewer"] not in allowed_writers,"独立复核")
    if old:
        need(old["tenantId"]==doc["tenantId"] and old["projectId"]==doc["projectId"] and
             doc["previousHash"]==digest(old) and doc["revision"]==old["revision"]+1,"旧基线")
        need(old["mode"]!="enterprise" or doc["mode"]=="enterprise","失败降档")
        refresh=old["scopeHash"]!=doc["scopeHash"] or old["mode"]!=doc["mode"]
        need(doc["scopeRev"]==old["scopeRev"]+int(refresh),"范围版本")
        need(doc["receiptRef"]!=old["receiptRef"],"变更须重签")
    elif not delivery:
        need(doc["revision"]==1,"须新建初版")
    def ref(r,kind=None):
        key=r["id"]
        need(set(r)=={"id","rev","sha256"} and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,127}",key),"引用越界")
        need(key not in auth["revoked"] and key not in auth.get("suspended",[]),"撤权或暂停 "+key)
        raw=read(root/key)
        need(digest(raw)==r["sha256"],"实件变动 "+key)
        if not kind:
            return raw
        obj=parse(raw)
        bound(obj)
        need(obj["rev"]==r["rev"] and obj["kind"]==kind,"引用错版或错类")
        return obj
    objects={key:ref(doc[key+"Ref"],key) for key in ("scope","policy","brand","style","rights","claims","changes")}
    scope,policy,brand,style,rights,claims,changes=objects.values()
    need(doc["scopeHash"]==doc["scopeRef"]["sha256"] and str(doc["scopeRev"])==scope["rev"]
         and policy["rev"]==doc["policyRev"] and MODES[scope["mode"]]==doc["mode"],"范围或模式不符")
    need(MODES[policy["minimum"]]=="principal" or doc["mode"]=="enterprise","未达到合规下限")
    required(brand,"vi costCap processes permissions")
    need(isinstance(brand["banned"],list) and style["anchor"] and style["brand"]==brand["rev"],"白标主语法")
    need(stamp(scope["validTo"])>now() and stamp(brand["validTo"])>now(),"范围或白标到期")
    need(set(scope["audiences"])<=set(brand["audiences"]) and
         (MODES[brand["minimum"]]=="principal" or doc["mode"]=="enterprise"),"白标受众或最低模式")
    need(brand["vi"]==style["vi"] and brand["version"]=="2.0","VI 或协议错版")
    if "strategyRef" in scope:
        strategy=ref(scope["strategyRef"],"strategy")
        need(strategy["brandRef"]==doc["brandRef"] and strategy["scopeRev"]==doc["scopeRev"],"战略范围跨版")
        from .strategy import analyze
        need(strategy["input"]["tenantId"]==doc["tenantId"] and strategy["input"]["brand"]["brandId"]==brand["brandId"],"战略委托错位")
        need(digest(analyze(strategy["input"]))==strategy["outputHash"],"战略推导失配")
    profiles={}
    for entry in scope.get("channelProfiles",[]):
        record=ref(entry,"channelProfile")
        required(record,"subject outlet zone wave validTo")
        need(record["subject"] not in profiles and stamp(record["validTo"])>now(),"柜位重复或到期")
        from .channel import classify
        profiles[record["subject"]]=classify(record["observations"])["tier"]
    aliases=set()
    subjects=distinct(s["id"] for s in doc["subjects"])
    for s in doc["subjects"]:
        identity=ref(s["identityRef"],"identity")
        need(identity["subject"]==s["id"] and s["rev"]==identity["rev"] and not identity["retired"],"身份或退役")
        for name in [s["id"],*identity["aliases"]]:
            need(name.casefold() not in aliases,"别名冲突")
            aliases.add(name.casefold())
    facts={f["id"]:f for f in doc["facts"]}
    need(len(facts)==len(doc["facts"]),"重复事实")
    primary=set()
    for f in facts.values():
        src=ref(f["sourceRef"],"source")
        required(src,"locator collectedBy conditions")
        need(f["subjectId"] in subjects and all(src[k]==f[k] for k in ("subjectId","field","unit","basis","value","observedAt")),"事实错款、值或单位")
        need(stamp(f["observedAt"])<=signed and (stamp(f["validTo"])>now() if f["validTo"] else src.get("timelessReason")),"未来或过期事实")
        subject=next(s for s in doc["subjects"] if s["id"]==f["subjectId"])
        if f["field"] in ("channelTier","engineeringMaturity"):
            need(f["unit"]=="1" and src.get("objectRev")==subject["rev"],"双轴对象版本")
            value=f["value"]
            if f["field"]=="channelTier":
                need(subject["kind"] in ("job","brief") and f["subjectId"] in profiles and value in (*TIERS,None)
                     and (value is None or profiles[f["subjectId"]]==value),"CT-18 柜位轴或证据")
            else:
                need(subject["kind"] in ("sku","variant","part") and (value is None or re.fullmatch(r"ENG-M[1-7]",str(value))),"CT-18 工程轴")
            need(value is not None or f["confidence"]=="unknown","缺口必须登记")
        if f["field"]=="cost":
            need(number(f["value"])<=number(brand["costCap"]) and src["currency"]==brand["currency"],"白标成本口径")
        if f["field"]=="process":
            need(f["value"] in brand["processes"] and src["facility"]==brand["facility"],"白标工艺或厂区")
        if f["confidence"]=="verified":
            key=(f["subjectId"],f["field"],f["basis"])
            need(key not in primary,"多主值")
            primary.add(key)
        else:
            need(src.get("reason"),"未知或不适用缺依据")
    rows={r["key"]:r for r in doc["deliverables"]}
    deps=scope["requires"]
    need(len(rows)==len(doc["deliverables"]) and set(rows)==set(deps)==set(scope["keys"]),"交付集合")
    need(not set(scope["exclusions"])&{r["card"] for r in rows.values()} and not scope["waivers"],"范围排除或硬门豁免")
    for sub in scope["substitutes"]:
        need(sub["card"] not in scope["cards"] and sub["precision"]==scope["precision"] and ref(sub["proof"]),"替代越界")
    distinct(tuple(r[k] for k in ("subjectId","role","audience","channel","purpose")) for r in rows.values())
    order=topo({k:v["parents"] for k,v in deps.items()})
    invalid=impact(old,doc,deps) if old else sorted(rows)
    if not delivery:
        need(changes["baseHash"]==doc["previousHash"] and sorted(changes["affected"])==invalid and changes["reason"],"变更回流范围")
    editions=[]
    for key in order:
        r=rows[key]
        need(set(deps[key]["actions"]) and "read" in deps[key]["actions"],"缺读取权要求")
        if r["card"]=="XDeck" and deps[key].get("native"):
            need({"display","extract"}<=set(deps[key]["actions"]),"原生图必须具备提取权")
        if r["audience"] not in policy.get("internal",["inside"]):
            need("display" in deps[key]["actions"] and receipt.get("audience",{}).get(key)==r["audience"],"受众签据不足")
        required(deps[key],"actions")
        need(r["subjectId"] in subjects and r["card"] in scope["cards"] and
             r["audience"] in scope["audiences"] and r["channel"] in scope["channels"],"交付越界")
        spec=ref(r["specRef"],"spec")
        gate=ref(r["gateRef"],"gate")
        need(spec["key"]==gate["key"]==key and spec["facts"]==deps[key]["facts"] and
             spec["subject"]==r["subjectId"] and spec["purpose"]==r["purpose"],"规格或门禁错件")
        if r["status"]!="accepted":
            need(not delivery,"未验收件")
            continue
        if old and key in invalid and any(v["key"]==key and v["gateRef"]==r["gateRef"] for v in old["deliverables"]):
            raise Block("失效件未复验 "+key)
        inputs={i["id"]:digest(ref(i)) for i in r["inputRefs"]}
        need(len(inputs)==len(r["inputRefs"]) and spec["inputs"]==inputs,"输入缺失或重复")
        for fid in deps[key]["facts"]:
            f=facts[fid]
            need(f["confidence"]=="verified" and f["subjectId"]==r["subjectId"] and f["sourceRef"]["sha256"] in inputs.values(),"未核或借证")
        for parent in deps[key]["parents"]:
            p=rows[parent]
            need(p["status"]=="accepted" and p["artifactRef"]["sha256"] in inputs.values(),"父件失效 "+parent)
        artifact=ref(r["artifactRef"])
        need(receipt["artifacts"][key]==gate["artifact"]==digest(artifact),"签据未绑定交付物")
        card=r["card"]
        subject_rev=next(s["rev"] for s in doc["subjects"] if s["id"]==r["subjectId"])
        context=dict(tenantId=doc["tenantId"],projectId=doc["projectId"],object=r["subjectId"],rev=subject_rev)
        if card=="F06" or artifact[4:8]==b"ftyp":
            from jewelry_media_audit import audit_video
            sound=spec["sound"]
            need(sound in inputs,"成片缺同版音单")
            order_sheet=parse(read(root/sound))
            if order_sheet.get("audioMode")=="pure-instrumental":
                need(order_sheet.get("voice",False) is False and "voice" not in order_sheet.get("stems",{})
                     and "foley" not in order_sheet.get("stems",{}) and set(order_sheet.get("stems",{}))=={"bgm"},
                     "新规范展示片仅允许纯音乐，禁止人声、旁白与拟音")
            for stem in order_sheet["stems"].values():
                for obj in (stem,stem["license"]):
                    need(inputs.get(obj["path"])==obj["sha256"],"分轨或授权未锁入真源")
            rc,report=audit_video(root/r["artifactRef"]["id"],expected_duration=None,require_ffprobe=True,
                                  sound_path=root/sound,sound_hash=inputs[sound],sound_context=context)
            need(not rc and report["mix"]["voice"] is spec.get("voice",False),"成片规格或混音不合")
        if card in ("F01","F02","F03","F04","F05") or (artifact.startswith(b"\x89PNG") and card in ("D08","D09","E01","E02","E05","E06","E07","E08") and r["purpose"] not in ("engineering","reference","diagnostic")):
            from .visual import IMAGE_SOURCE_TYPES,delivery_pixels,fusion,validate_ai_commercial_reference
            delivery_pixels(artifact,r["artifactRef"]["id"])
            role={"F02":"wearing","F03":"scene","F05":"display"}.get(card,"display" if card.startswith("E") else None)
            if role:
                record=spec.get("commercialVisual") or spec.get("fusion")
                need(isinstance(record,dict),"缺商业视觉参考或融合记录")
                if record.get("layoutVersion")=="3.0" or record.get("imageSourceType") in IMAGE_SOURCE_TYPES:
                    validate_ai_commercial_reference(record,root=root,ctx=context,role=role)
                else:
                    need(all(inputs.get(record[k]["path"])==record[k]["sha256"] for k in ("model","plate","anchor")),"合成素材未锁入真源")
                    fusion(root,context,record,artifact,role)
        if r["card"]=="XDeck":
            from .backfill import audit_delivery
            audit_delivery(root,root/r["artifactRef"]["id"],spec["deckProof"],deps[key]["deck"],
                           doc["projectId"],r["audience"],set(auth["revoked"])|set(auth.get("suspended",[])))
            if deps[key]["deck"]=="06":
                proof=spec["deckProof"]
                from .backfill import member
                plan=json.loads(read(member(member(root,proof["folder"]),proof["plan"])))
                need("edition" in plan and plan["edition"]["scope"]==doc["scopeHash"] and
                     plan["edition"]["truthHash"] in inputs.values(),"06 双版未锁本项目同范围真值")
                editions.append(plan)
        need(gate["checks"] and set(gate["checks"])==set(policy["checks"][r["card"]]),"门禁覆盖")
        for rule,check in gate["checks"].items():
            proof=parse(ref(check["proof"]))
            bound(proof)
            need(proof["artifact"]==digest(artifact) and proof["rule"]==rule and
                 proof["actual"]==policy["checks"][r["card"]][rule] and proof["actor"] in (auth["reviewers"] if doc["mode"]=="enterprise" else [auth["principal"],*auth["reviewers"]])
                 and stamp(proof["at"])<=signed,"门禁实证失败 "+rule)
        checked=set()
        def permission(k,trail):
            need(k not in trail and k not in auth["revoked"] and k not in auth.get("suspended",[]),"祖先撤权或成环")
            if k in checked:
                return
            grant=rights["grants"][k]
            for parent in grant.get("parents",[]):
                ref(parent)
                permission(parent["id"],trail+[k])
            checked.add(k)
            need(r["audience"] in grant["audiences"] and stamp(grant["validTo"])>now() and
                 set(deps[key]["actions"])<=set(grant["actions"])&set(brand["permissions"]),"授权交集不足")
        for k in [*inputs,r["artifactRef"]["id"]]:
            permission(k,[])
        for claim in claims["rows"][key]:
            need(claim["fact"] in deps[key]["facts"] and claim["text"].encode() in artifact,"主张未绑定")
        banned=set(brand["banned"])|set(policy.get("banned",[]))
        need(not any(term.casefold().encode() in artifact.lower() for term in banned),"白标禁词")
    if editions:
        from .editorial import pair,reconcile
        pair(editions)
        need(all(p["edition"]["facts"]==digest(reconcile(doc,p["sourceSkuOrder"])) for p in editions),"06 主账漂移")
    out=dict(order=order,invalidated=invalid,mode=doc["mode"],sha256=digest(doc))
    if legacy_used:
        out["legacyCompatUsed"]=True
    return out


DRAWERS=("01-market-research","02-product-planning","03-design","04-3d-cad","05-vi-packaging","06-marketing","07-deck")


def legacy_projection(doc,scope,layout_version=LAYOUT_V3):
    def module(k):
        if k=="XDeck":
            return "07"
        if k.startswith("D") and int(k[1:])>=8:
            return "04"
        return "0"+str(dict(A=1,B=2,C=3,D=3,E=5,F=6,G=6)[k[0]])
    legacy=[]
    for row in doc["deliverables"]:
        k=row["card"]
        item=dict(id=row["key"],module=module(k),stageDir=card_to_v3_stage(k),audience=row["audience"],channel=row["channel"],purpose=row["purpose"],
                  videoRequired=k in ("F06","F07"),turntableRequired=False if layout_version==LAYOUT_V3 else k=="F06",
                  wearingRequired=k=="F02",displayRequired=k in ("E05","E06","E07"),sceneRequired=k=="F03")
        if k=="XDeck":
            item["deck"]=scope["requires"][row["key"]]["deck"]
        legacy.append(item)
    maturity={r["object"]:r["engineeringMaturity"].removeprefix("ENG-") for r in scope.get("engineering",[])}
    return dict(layoutVersion=layout_version,scopeRev=doc["scopeRev"],revision=doc["revision"],previousHash=doc["previousHash"],
                source=digest(doc),readOnly=True,modules=sorted({r["module"] for r in legacy}),preset="自由选",
                engineeringMaturity=maturity,deliverables=legacy,inputs=scope["substitutes"],
                skuIds=[r["id"] for r in doc["subjects"] if r["kind"]=="sku"],
                selected=scope["cards"],accepted=[r["key"] for r in doc["deliverables"] if r["status"]=="accepted"])


def commit(doc,project,vault,pin,delivery=False,compat_legacy_roles=False,profile=None,layout_version=None):
    root=safe(project)
    authority=safe(vault)
    need(root!=authority and root not in authority.parents and authority not in root.parents,"授权根必须独立")
    need(root.is_dir() and root.stat().st_uid==os.geteuid() and not root.stat().st_mode&0o022,"私有项目")
    fd=os.open(root,os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        detected=detect_project_layout(root)
        eff_layout=layout_version or (LAYOUT_LEGACY if detected==LAYOUT_LEGACY else LAYOUT_V3)
        # 已有旧项目（control/truth.json）默认只读兼容，绝不原位迁移
        if (root/"control"/"truth.json").exists():
            eff_layout=LAYOUT_LEGACY
        control=root/"control" if eff_layout==LAYOUT_LEGACY else root/V3_STAGE_DIRS["99"]
        current=safe(control/"truth.json")
        old=parse(read(current)) if current.exists() else None
        if delivery:
            need(old==doc,"旧版禁止交付")
            res=audit(doc,None,authority,pin,True,compat_legacy_roles=compat_legacy_roles,profile=profile)
            res["layoutVersion"]=eff_layout
            res["readOnlyVerified"]=True
            return res
        need(old or not any(root.iterdir()),"禁止在既有项目初始化")
        if old:
            need(read(control/digest(old)/"truth.json")==canonical(old),"旧控制指针异常")
        result=audit(doc,old,authority,pin)
        if not old:
            control.mkdir(mode=0o700)
        stage=Path(tempfile.mkdtemp(prefix="revision-",dir=control))
        rows=doc["deliverables"]
        scope=parse(read(authority/doc["scopeRef"]["id"]))
        axis(scope.get("engineering",[]))
        projection=legacy_projection(doc,scope,layout_version=eff_layout)
        handoff="\n".join(f"{k} {v}" for k,v in zip(("项目","版本","模式","范围","真源","对象数","交付数","待处理"),
                 (doc["projectId"],doc["revision"],doc["mode"],doc["scopeRev"],digest(doc),len(doc["subjects"]),len(rows),len(rows)-len(projection["accepted"]))))
        need(len(handoff.encode())<=1536 and len(handoff.splitlines())<=40,"交接预算")
        if eff_layout==LAYOUT_LEGACY:
            files={"truth.json":canonical(doc),"project-scope.json":canonical(projection),
                   "HANDOFF.md":handoff.encode(),"COLLECTION_BRIEF.md":("# 已签范围\n"+handoff).encode()}
            files["_archive_and_scripts/control/project-scope.json"]=canonical(projection)
            for r,legacy in zip(rows,projection["deliverables"]):
                files[DRAWERS[int(legacy["module"])-1]+"/"+r["key"]+".json"]=canonical(r)
        else:
            files={"truth.json":canonical(doc),"project-scope.json":canonical(projection),
                   "HANDOFF.md":handoff.encode(),"COLLECTION_BRIEF.md":("# 已签范围\n"+handoff).encode()}
            for r in rows:
                stage_dir=card_to_v3_stage(r["card"])
                phase="最终结果" if r["status"]=="accepted" else "过程"
                files[f"{stage_dir}/{phase}/{r['key']}.json"]=canonical(r)
        for rel,raw in files.items():
            path=stage/rel
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(raw)
            path.chmod(0o400)
            need(read(path)==raw,"投影回读")
        audit(doc,old,authority,pin)
        need((parse(read(current)) if current.exists() else None)==old,"并发变更")
        for directory in sorted(stage.rglob("*"),reverse=True):
            if directory.is_dir():
                directory.chmod(0o500)
        stage.chmod(0o500)
        stage.rename(control/digest(doc))
        with tempfile.NamedTemporaryFile(dir=control,delete=False) as f:
            f.write(canonical(doc))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(f.name,0o400)
        os.replace(f.name,current)
        need(read(current)==canonical(doc),"控制指针回读")
        result["layoutVersion"]=eff_layout
        result["controlDir"]=control.name
        return result
    finally:
        os.close(fd)


def reconcile_cooperation_facts(cooperation_spec, audience="internal"):
    """真源侧调用统一三方结算引擎复算并按受众过滤披露，禁止重复维护第二套计算公式。"""
    from .cooperation import compute_three_party_economics, filter_disclosure
    calc = compute_three_party_economics(cooperation_spec)
    return filter_disclosure(
        calc,
        audience,
        bilateral_disclosure=cooperation_spec.get("bilateralDisclosure"),
    )
