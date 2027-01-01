"""CAD 04. Millimetres, directed volume, and auditable measurement intervals."""
from collections import defaultdict
from decimal import Decimal as D
from itertools import product
import math
import struct
from .common import need,required,number,positive,count,parse,digest,evidence,data,distinct,read,safe
from .production import findings


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return tuple(a[i-2]*b[i-1]-a[i-1]*b[i-2] for i in range(3))


def binary(triangles):
    raw=bytearray(b"Production mm".ljust(80,b"\0")+struct.pack("<I",len(triangles)))
    for a,b,c in triangles:
        n=cross(sub(b,a),sub(c,a))
        length=math.sqrt(dot(n,n))
        need(length>0,"退化三角形")
        raw.extend(struct.pack("<12fH",*(v/length for v in n),*a,*b,*c,0))
    return bytes(raw)


def blender_export(obj,depsgraph,mm_per_unit,path):
    """Explicit evaluated part only. Does not change the scene or selection."""
    part=obj.evaluated_get(depsgraph)
    mesh=part.to_mesh()
    try:
        mesh.calc_loop_triangles()
        scale=float(positive(mm_per_unit))
        matrix=part.matrix_world
        det=matrix.to_3x3().determinant()
        need(det!=0,"奇异变换")
        vertices=[tuple(coord*scale for coord in matrix@v.co) for v in mesh.vertices]
        faces=[tuple(vertices[i] for i in t.vertices) for t in mesh.loop_triangles]
        raw=binary([f[::-1] if det<0 else f for f in faces])
        mesh_metrics(raw)
        with safe(path).open("xb") as f:
            f.write(raw)
        need(read(path)==raw,"STL 写出不一致")
        return mesh_metrics(read(path))
    finally:
        part.to_mesh_clear()


def components(items,links):
    todo=set(items)
    groups=[]
    while todo:
        stack=[todo.pop()]
        group=set(stack)
        while stack:
            found=links[stack.pop()]&todo
            stack.extend(found)
            group.update(found)
            todo-=found
        groups.append(group)
    return groups


def intersections(triangles):
    """Sweep x intervals, then test triangle interiors and coincident coplanar faces."""
    bounds=[[(min(a),max(a)) for a in zip(*t)] for t in triangles]
    active=[]
    crossings=overlap=0
    def edges(t):
        return list(zip(t,t[1:]+t[:1]))
    def normal(t):
        return cross(sub(t[1],t[0]),sub(t[2],t[0]))
    def hit(t,u):
        n=normal(u)
        for a,b in edges(t):
            d,e=dot(n,sub(a,u[0])),dot(n,sub(b,u[0]))
            if d*e>=0:
                continue
            p=tuple((e*x-d*y)/(e-d) for x,y in zip(a,b))
            if all(dot(n,cross(sub(v,w),sub(p,w)))>=0 for w,v in edges(u)):
                return True
        return False
    for i in sorted(range(len(bounds)),key=lambda k:bounds[k][0][0]):
        active=[j for j in active if bounds[j][0][1]>=bounds[i][0][0]]
        for j in active:
            if any(a[1]<b[0] or b[1]<a[0] for a,b in zip(bounds[i],bounds[j])):
                continue
            t,u=triangles[i],triangles[j]
            n=normal(t)
            if all(not dot(n,sub(a,t[0])) for a in u):
                for a,b in edges(t)+edges(u):
                    v=cross(n,sub(a,b))
                    xs=[dot(p,v) for p in t]
                    ys=[dot(p,v) for p in u]
                    if max(xs)<=min(ys) or max(ys)<=min(xs):
                        break
                else:
                    overlap+=1
            elif len(set(t)&set(u))<2 and (hit(t,u) or hit(u,t)):
                crossings+=1
        active.append(i)
    return dict(self_pairs=overlap+crossings,coplanar_overlap=overlap,illegal_crossings=crossings)


def record_json(value):
    """Draft 2020-12 number tokens with no decimal-to-binary conversion."""
    import json
    if isinstance(value,D):
        need(value.is_finite(),"非有限测量")
        return format(value,"f")
    if isinstance(value,list):
        return "["+",".join(record_json(v) for v in value)+"]"
    if isinstance(value,dict):
        return "{"+",".join(json.dumps(k)+":"+record_json(value[k]) for k in sorted(value))+"}"
    return json.dumps(value,ensure_ascii=False,allow_nan=False)


def mesh_metrics(raw):
    need(len(raw)>84 and len(raw)==84+50*struct.unpack_from("<I",raw,80)[0],"STL 截断或计数")
    triangles=[]
    incidence=defaultdict(list)
    stars=defaultdict(set)
    edges=defaultdict(set)
    seen=set()
    volumes=[]
    for i,row in enumerate(struct.iter_unpack("<12fH",raw[84:])):
        need(all(math.isfinite(v) for v in row),"CAD 非有限坐标")
        tri=tuple(tuple(D(str(v)) for v in row[j:j+3]) for j in (3,6,9))
        a,b,c=tri
        normal=cross(sub(b,a),sub(c,a))
        need(dot(normal,normal)>0,"A03 退化面")
        need(frozenset(tri) not in seen,"A04 重面")
        seen.add(frozenset(tri))
        triangles.append(tri)
        volumes.append(dot(a,normal))
        for u,v in zip(tri,tri[1:]+tri[:1]):
            stars[u].add(i)
            incidence[tuple(sorted((u,v)))].append((i,u<v))
    for pair in incidence.values():
        need(len(pair)==2 and pair[0][1]!=pair[1][1],"A03 开口、多邻或绕序")
        a,b=pair[0][0],pair[1][0]
        edges[a].add(b)
        edges[b].add(a)
    need(all(len(components(faces,edges))==1 for faces in stars.values()),"A03 蝶形顶点")
    contacts=intersections(triangles)
    need(not contacts["self_pairs"],"A04 重叠或非法相交")
    groups=components(range(len(triangles)),edges)
    signed=[sum(volumes[j] for j in g)/6 for g in groups]
    total=sum(volumes)
    need(total>0,"A05 非正有向体积")
    center=[sum(sum(v[i] for v in t)*w for t,w in zip(triangles,volumes))/(4*total) for i in range(3)]
    return dict(**contacts,volume_mm3=total/6,file_bytes=len(raw),bodies=len(groups),shellVolumes=signed,
                bbox=[max(x)-min(x) for x in zip(*stars)],center=center,sha256=digest(raw))


def flood(shape,occupied,outlets,pitch,radius):
    need(len(shape)==3 and math.prod(count(s,1) for s in shape)<=2000000,"体素范围")
    domain=set(product(*(range(n) for n in shape)))
    solid={tuple(v) for v in occupied}
    need(solid<=domain,"体素越界")
    space=domain-solid
    def neighbors(p):
        for i in range(3):
            for step in (-1,1):
                yield p[:i]+(p[i]+step,)+p[i+1:]
    def fill(free):
        reached={p for p in free if any(x in (0,n-1) for x,n in zip(p,shape))}
        todo=list(reached)
        while todo:
            for p in neighbors(todo.pop()):
                if p in free and p not in reached:
                    reached.add(p)
                    todo.append(p)
        return reached
    hidden=space-fill(space)
    steps=math.ceil(number(radius)/positive(pitch))
    need(steps<=max(shape),"通规半径")
    open_set=space
    for _ in range(steps):
        open_set={p for p in open_set if all(n in open_set or n not in domain for n in neighbors(p))}
    reached=fill(open_set)
    return dict(sealed_count=len(components(hidden,{p:set(neighbors(p)) for p in hidden})),
                trapped_volume_mm3=len(hidden)*positive(pitch)**3,
                reachable_outlets=sum(tuple(p) in reached for p in outlets))


def predicted(x):
    target=positive(x["F"])
    delta=number(x["delta"],None)
    k=positive(x["K"])
    p=positive(x["P"])
    low,high=map(positive,x["rangeK"])
    need(low<=k<=high and target>delta and x["owner"],"A16 工艺倍率或责任")
    u=number(x["deltaU"])
    return dict(scale_residual_mm=abs(p-(target-delta)/k),final_low_mm=p*low+delta-u,final_high_mm=p*high+delta+u)


def compare(value,u,op,limit):
    lo,hi=value-u,value+u
    yes,no={"GE":(lo>=limit,hi<limit),"GT":(lo>limit,hi<=limit),"LE":(hi<=limit,lo>limit),
            "LT":(hi<limit,lo>=limit),"EQ":(lo==hi==limit,not lo<=limit<=hi)}[op]
    return "PASS" if yes else "FAIL" if no else "REVIEW"


def channel(spec):
    radius=positive(spec["radius"])
    length=positive(spec["rigid"])
    width=positive(spec["width"])
    if spec["gauge"]=="rectangleInCircle":
        width=(width**2+positive(spec["height"])**2).sqrt()
    else:
        need(spec["gauge"]=="matching","通规形状不符")
    gap=(positive(spec["throat"])-width)/2-number(spec["error"])-positive(spec["slide"])
    need(length<=2*radius and gap>=0,"暗穿孔径或弯道不足")
    sag=radius-(radius**2-(length/2)**2).sqrt()
    need(sag<=gap,"刚性链尾过弯卡死")
    return dict(channel_margin_mm=gap-sag)


def derived(m,part):
    body=mesh_metrics(m)
    need(part["units"]=="mm" and len(part["extent"])==3,"A02 单位")
    target=count(part["bodies"],1)
    result=dict(missing_count=0,stale_count=0,duplicate_id_count=0,invalid_count=0,boundary_edges=0,
                multi_edges=0,bowtie_verts=0,degenerate_faces=0,loose_count=0,duplicate_faces=0,
                file_bytes=len(m),volume_mm3=body["volume_mm3"],body_delta=abs(body["bodies"]-target),
                unwanted_shells=max(0,body["bodies"]-target),
                bbox_delta_mm=max(abs(a-positive(b)) for a,b in zip(body["bbox"],part["extent"])))
    for name in ("self_pairs","coplanar_overlap","illegal_crossings"):
        result[name]=body[name]
    if target==body["bodies"]==1:
        result["reversed_shells"]=0
    if "reference" in part:
        ref=part["reference"]
        required(ref,"parent forward reverse normals")
        result["chord_max_mm"]=max(number(z) for z in [*ref["forward"],*ref["reverse"]])
        angles=[]
        for a,b in ref["normals"]:
            a,b=[tuple(number(v,None) for v in u) for u in (a,b)]
            norm=(dot(a,a)*dot(b,b)).sqrt()
            need(norm>0,"A06 参考法向量")
            angles.append(D(str(math.degrees(math.acos(max(-1,min(1,float(dot(a,b)/norm))))))))
        result["angle_max_deg"]=max(angles)
    if "datum" in part:
        frame=part["datum"]
        result["gauge_error_mm"]=abs(positive(frame["actual"])-positive(frame["known"]))
        result["axis_error_deg"]=max(abs(number(v,None)) for v in frame["axisDeviation"])
    if "marks" in part:
        marks=part["marks"]
        result.update(radius_min_mm=min(positive(m["radius"]) for m in marks),
                      glyph_width_mm=min(positive(m["width"]) for m in marks),
                      cut_depth_mm=max(positive(m["depth"]) for m in marks),
                      forbidden_hits=sum(count(m["forbiddenContacts"]) for m in marks))
    if "inlay" in part:
        material=part["inlay"]
        required(material,"sheet insertion")
        result["pin_end_gap_mm"]=positive(material["depth"])-positive(material["pin"])
        result["glue_gap_mm"]=positive(material["pocket"])-positive(material["insert"])
        need(min(result["pin_end_gap_mm"],result["glue_gap_mm"])>=0,"A17 无法装入")
    if "density" in part:
        volume=body["volume_mm3"]
        if "scalePB" in part:
            need(len(part["scalePB"])==3 and part["state"]=="P","三轴倍率只能用于 P")
            volume*=math.prod(positive(k) for k in part["scalePB"])
        mass=volume*positive(part["density"])/1000
        if "changesG" in part:
            a=part["changesG"]
            need(not a.get("included") and not (part["state"]=="F" and (a["setting"] or a["finish"])),"重复扣料")
            mass+=sum(number(a[k])*sign for k,sign in zip(("setting","finish","solder","plate","extra"),(-1,-1,1,1,1)))
            need(mass>0,"出货金重")
        result["metal_mass_g"]=mass
        if "measuredG" in part:
            result["mass_delta_g"]=abs(mass-positive(part["measuredG"]))
        if "suspension" in part:
            parts=[(mass,body["center"])]+[(positive(a["mass"]),[number(v,None) for v in a["center"]]) for a in part["accessories"]]
            total=sum(a for a,b in parts)
            center=[sum(a*b[i] for a,b in parts)/total for i in range(3)]
            x,y,h=sub([number(v,None) for v in part["suspension"]],center)
            r=(x*x+y*y).sqrt()
            need(h>0,"A14 支点不在上方")
            result.update(height_mm=h,tilt_deg=D(str(math.degrees(math.atan2(r,h)))),moment_Nmm=total*D("0.00980665")*r)
    if "shrink" in part:
        result.update(predicted(part["shrink"]))
    if "voxels" in part:
        result.update(flood(**part["voxels"]))
    if "fit" in part:
        f=part["fit"]
        base=positive(f["bore"])-positive(f["pin"])-2*(number(f["borePlate"])+number(f["pinPlate"]))
        u=sum(number(f[k]) for k in ("boreTolerance","pinTolerance","formError","plateError"))
        need(f["basis"] in ("diameter","radial"),"A09 间隙口径")
        div=2 if f["basis"]=="radial" else 1
        result.update(clearance_low_mm=(base-u)/div,clearance_high_mm=(base+u)/div)
    if "channel" in part:
        result.update(channel(part["channel"]))
    if "sections" in part:
        sections=part["sections"]
        need(sections,"缺切后剖面")
        for key in ("wall_min_mm","neck_min_mm","area_min_mm2","web_min_mm","bead_root_mm","residual_rail_mm",
                    "prong_stock_mm","bed_min_mm","partition_min_mm","lip_overlap_mm"):
            if key in sections:
                result[key]=min(positive(r["before"])-number(r["cut"])-number(r["finish"]) for r in sections[key])
                need(result[key]>0,"切穿 "+key)
    if "stone" in part:
        stone=part["stone"]
        required(stone,"measuredId owner seatCut prongWidth")
        result["seat_cut_ratio"]=number(stone["seatCut"])/positive(stone["prongWidth"])
        for k in ("culet","crown","girdle"):
            result[k+"_gap_mm"]=positive(stone[k+"Pocket"])-positive(stone[k+"Max"])
    if "trajectory" in part:
        moves=part["trajectory"]
        distances=[number(a["minGap"],None) for a in moves]
        lower=[v-number(a["translation"])-number(a["angleRad"])*number(a["radius"]) for a,v in zip(moves,distances)]
        result.update(sweep_min_mm=min(lower),clash_count=sum(z<0 for z in distances))
    return result


def audit(x,root,vault=None,pin=None):
    required(x,"object rev parts profile engineeringMaturity")
    d=data("cad")
    schema=data("cad.schema")
    profile=parse(evidence(root,x["profile"],["read","measure"],x))
    need(profile["route"]==x["route"] and profile["id"],"A01 配置错路")
    ids=distinct(p["id"] for p in x["parts"])
    need(sorted(ids)==sorted(profile["parts"]),"A01 分件缺漏")
    issues=findings(x,root,"cad")
    records=[]
    distinct(p["stl"]["path"] for p in x["parts"])
    distinct(p["ledger"]["path"] for p in x["parts"])
    for part in x["parts"]:
        raw=evidence(root,part["stl"],context=x)
        artifact=digest(raw)
        book=parse(evidence(root,part["ledger"],context=x))
        need(book["artifact"]==artifact and book["rev"]==x["rev"] and book["part"]==part["id"],"A01 台账串版")
        required(book,"F B P M")
        need(book["stage"] in ("P","B","W","F"),"四态账中 M 是实测记录")
        params=profile["parts"][part["id"]]
        base=book[book["stage"]] if book["stage"]!="W" else book["M"]["W"]
        measured=book["M"].get("parameters",{})
        need(not set(base)&measured.keys(),"实测不可覆盖冻结几何")
        calc=derived(raw,dict({**base,**measured},state=book["stage"]))
        fixed=dict(part=part["id"],feature=book["feature"],rev=x["rev"],artifact_id=artifact,
                   stage=book["stage"],profile_id=profile["id"],evidence=[artifact,part["ledger"]["sha256"],x["profile"]["sha256"]])
        for key,rule in d["auto"].items():
            for metric in rule["metrics"]:
                sample=book["M"].get("samples",{}).get(metric)
                limits=params.get(metric)
                if not limits or (metric not in calc and not sample):
                    records.append(dict(fixed,rule=key,mode="AUTO",status="REVIEW",reason=metric+" 缺实测或限值"))
                    continue
                u=D(0)
                if sample:
                    required(sample,"location instrument unit values aggregation")
                    values=[number(v,None) for v in sample["values"]]
                    actual={"min":min,"max":max,"sum":sum,"direct":lambda a:a[0] if len(a)==1 else None}[sample["aggregation"]](values)
                    need(actual is not None and (metric not in calc or calc[metric]==actual),"实测与回读不合")
                    u=number(sample["u"])
                value=calc[metric] if metric in calc else actual
                distinct(z["op"] for z in limits)
                for bound in limits:
                    unit=bound["unit"]
                    suffix=metric.rsplit("_",1)[-1]
                    expected="byte" if metric=="file_bytes" else suffix if suffix in ("mm","mm2","mm3","deg","Nmm","ratio","g") else "count"
                    need(unit==expected,"量纲与指标不一致")
                    need(unit in schema["$defs"]["test"]["properties"]["unit"]["enum"] and
                         (not sample or sample["unit"]==unit),"量纲不符")
                    if unit in ("count","byte"):
                        need(value>=0 and int(value)==value and not u,"整数计数禁止误差")
                    op,limit=bound["op"],number(bound["limit"],None)
                    if unit=="count" and metric!="reachable_outlets":
                        need(limit==0 and op=="EQ","异常计数须为零")
                    status=compare(value,u,op,limit)
                    if status=="PASS" and (not sample and metric not in
                        ("missing_count","stale_count","duplicate_id_count","file_bytes","invalid_count",
                         "boundary_edges","multi_edges","bowtie_verts","degenerate_faces","loose_count","duplicate_faces")):
                        status="REVIEW"
                    test=dict(metric=metric,value=value,u=u,op=op,limit=limit,unit=unit)
                    records.append(dict(fixed,rule=key,mode="AUTO",status=status,reason=rule["inspect"],test=test))
        for key,(role,reason) in d["human"].items():
            rec=dict(fixed,rule=key,mode="HUMAN",status="REVIEW",reason=role+" "+reason)
            note=part.get("reviews",{}).get(key)
            if note:
                need(vault and pin,"H 独立签据根")
                src=safe(vault)/"cad-review.json"
                registry=read(src)
                need(digest(registry)==pin and not src.is_relative_to(safe(root)) and
                     not safe(root).is_relative_to(safe(vault)),"H 外部钉扎")
                body=evidence(root,note,["read","review"],x)
                sig=parse(body)
                need(parse(registry).get(digest(body))==role and sig["role"]==role and sig["rule"]==key and
                     sig["reviewer"]!=x["modeler"] and sig["binding"]==digest(fixed) and
                     sig["decision"] in ("PASS","FAIL","NA") and sig["reason"],"H 独立审查不合")
                rec.update(reviewer=sig["reviewer"],status=sig["decision"],reason=sig["reason"],
                           evidence=fixed["evidence"]+[digest(body)])
            records.append(rec)
    failed=[r for r in records if r["status"]=="FAIL"]
    need(not failed and not issues,"CAD 退回 "+str((failed+issues)[:1]))
    return dict(records=records,recordsJSON=record_json(records),schema="cad.schema.json",readyForReview=all(r["status"] in ("PASS","NA") for r in records),
                engineeringMaturity=x["engineeringMaturity"],revision=digest(x),approved=False)
