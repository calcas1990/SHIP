"""F06 九镜。只排镜和检查签约实件，不合成受限素材。"""
import json
import struct
from decimal import Decimal
from collections import Counter
from jewelry_media_audit import _is_valid_image_bytes, _is_valid_stl
import shutil
import subprocess
from fractions import Fraction
from .common import axis, count, data, digest, distinct, evidence, need, number, parse, positive, required

LAYERS=("body","mechanism","stones","surface","logo")
AUDIO={"composition","master","performance","sample","effects"}


def model_volume(raw):
    """同版二进制 STL，检查每条有向边和封闭面体积，额外读取 D09 干涉报告。"""
    need(len(raw)>=84,"D09 STL 不完整")
    size=struct.unpack_from("<I",raw,80)[0]
    need(size>0 and len(raw)==84+50*size,"D09 三角片表")
    edges=Counter()
    volume=Decimal(0)
    for pos in range(84,len(raw),50):
        a,b,c=[tuple(Decimal.from_float(v) for v in struct.unpack_from("<3f",raw,pos+offset)) for offset in (12,24,36)]
        distinct([a,b,c],"D09 退化三角形")
        edges.update(((a,b),(b,c),(c,a)))
        volume+=sum(a[i]*(b[(i+1)%3]*c[(i+2)%3]-c[(i+1)%3]*b[(i+2)%3]) for i in range(3))
    need(all(v==edges[(b,a)]==1 for (a,b),v in edges.items()) and volume>0,"D09 破面、方向或非流形")
    return volume/6


def film(x,root):
    axis(x)
    need(x["engineeringMaturity"] in {"ENG-M5","ENG-M6","ENG-M7"},"D08/D09 缺工程对象")
    sources={s["id"]:s for s in x["sources"]}
    need(len(sources)==len(x["sources"]),"重复素材")
    def asset(key,actions):
        src=sources[key]
        need(x["audience"] in src["audiences"] and x["region"] in src["regions"],"F06 媒体范围")
        return evidence(root,src,actions,x)
    model=asset("model",["read","adapt"])
    proof=parse(asset("geometry",["read"]))
    photo=asset("physical",["read","display"])
    need(_is_valid_stl(root/sources["model"]["path"]) and model_volume(model)==positive(proof["volume"]),"D09 同版体积不符")
    need(_is_valid_image_bytes(photo) and proof["photo"]==digest(photo)
         and proof["model"]==digest(model) and proof["object"]==x["object"] and proof["rev"]==x["rev"],"实物或同版模型缺失")
    need(proof["nonManifold"]==0 and proof["intersections"]==0 and proof["openEdges"]==0 and
         proof["solver"] and positive(proof["volume"])>0,"D09 几何不合格")
    mass=positive(proof["volume"])*positive(proof["density"])/1000
    weighed=positive(proof["grams"])
    need(abs(mass-weighed)<=number(proof["tolerance"])*weighed,"D09 独立称重复核")
    layers=x["layers"]
    need(set(layers)==set(LAYERS) and layers["body"] and layers["surface"] and layers["logo"],"D08 分层缺件")
    distinct(part for parts in layers.values() for part in parts)
    need(set(proof["parts"])=={p for ps in layers.values() for p in ps},"D08 分件不符")
    need(len(set(x["anchors"]))>=2 and x["boundary"] in layers["surface"],"形态锚点")
    need(x["width"]==3840 and x["height"]==2160 and x["width"]*9==x["height"]*16 and x["duration"]==30,"F06 横版规格")
    fps=count(x["fps"],1)
    need(fps in (24,25,30,50,60),"时间基")
    lights=x["lights"]
    need(lights["background"] in ("white","grey","charcoal") and positive(lights["softKey"])
         and lights["flags"] and lights["whiteBalance"] and lights["viewTransform"],"棚拍分灯与黑旗")
    tasks=data("shots")
    need(len(tasks)==len(x["shots"])==9,"F06 九镜")
    start=0
    schedule=[]
    for i,(s,instructions) in enumerate(zip(x["shots"],tasks),1):
        duration=(6 if i==5 else 3)
        end=start+duration*fps
        need(s["shot"]==f"S{i:02d}" and s["start"]==start and s["end"]==end,"镜头断帧或错序")
        need(set(s["visible"])<=set(proof["parts"]) and s["visible"] and s["lens"] and positive(s["crop"])<=positive(s["available"]),"视角或放大越权")
        if s.get("rotation"):
            need(layers["mechanism"] and number(s["rotation"])<=number(proof["limit"]) and proof["axis"],"虚构开合")
        if i in (1,5):
            need(x["boundary"] in s["visible"],"片头与英雄镜缺同源边界")
        if i==5:
            need(set(x["anchors"])<=set(s["visible"]),"英雄镜遮挡")
        if i in (6,7,8) and x["version"]=="single":
            instructions=[{6:"背面",7:"微距回扣",8:"单件定格"}[i],"保持同版同尺度","接续光向"]
        elif i in (6,7):
            asset(s["variant"],["read","display","adapt"])
            need(s["variant"]!="model" and sources[s["variant"]]["sha256"]!=digest(model),"缩放冒新款")
        schedule.append(dict(id=s["shot"],start=start,endExclusive=end,last=end-1,action=instructions,
                             sampleIn=start*48000//fps,sampleOut=end*48000//fps))
        start=end
    actions=["read","display"]+(["paid"] if x["paid"] else [])
    asset("logo",actions)
    if x["music"]:
        need(set(x["rights"])==AUDIO,"配乐权利链不全")
        for role in AUDIO:
            grant=x["rights"][role]
            if isinstance(grant,dict):
                need(role in ("sample","effects") and grant.get("notUsedRef"),"缺音乐许可")
                asset(grant["notUsedRef"],["read"])
            else:
                asset(grant,actions+["sync","adapt","distribute"])
    result=dict(shots=schedule,frames=start,seconds=30,grams=mass,source=digest(x),deliveryReady=False,
                audio=dict(rate=48000,samples=1440000,bars=10,bpm=80) if x["music"] else None)
    if x.get("master"):
        for gate in ("animatic","material","preview"):
            approval=parse(asset(gate,["read"]))
            need(approval["model"]==digest(model) and approval["shots"]==digest(x["shots"])
                 and approval["reviewer"] and not approval["unresolved"],"试制闸口未闭合")
        raw=asset(x["master"],actions)
        probe=shutil.which("ffprobe")
        need(probe,"无实件探测能力")
        probe_result=subprocess.run([probe,"-v","error","-protocol_whitelist","file","-count_frames","-show_streams",
                                     "-show_format","-of","json",str(root/sources[x["master"]]["path"])],
                                    capture_output=True,check=True,timeout=120)
        metadata=json.loads(probe_result.stdout)
        streams=metadata["streams"]
        need(len(streams)==1+int(x["music"]) and [s["codec_type"] for s in streams]==(["video","audio"] if x["music"] else ["video"]),"多余或缺失轨")
        v=streams[0]
        need(Fraction(v["avg_frame_rate"])==Fraction(v["r_frame_rate"])==fps and int(v["nb_read_frames"])==start
             and Fraction(v["duration"])==30 and v["width"]==x["width"] and v["height"]==x["height"]
             and v["sample_aspect_ratio"]=="1:1" and v["field_order"]=="progressive"
             and v["color_space"]==x["colorSpace"],"主片帧数、画幅、颜色或时长")
        if x["music"]:
            need(int(streams[1]["sample_rate"])==48000 and Fraction(streams[1]["duration"])==30,"音轨时长或采样")
        frame_probe=subprocess.run([probe,"-v","error","-protocol_whitelist","file","-select_streams","v:0",
                                    "-show_entries","frame=best_effort_timestamp","-of","json",
                                    str(root/sources[x["master"]]["path"])],capture_output=True,check=True,timeout=120)
        pts=[int(row["best_effort_timestamp"]) for row in json.loads(frame_probe.stdout)["frames"]]
        need(len(pts)==start and all((p-pts[0])*Fraction(v["time_base"])==Fraction(i,fps) for i,p in enumerate(pts)),
             "可变帧率或时间戳断裂")
        reviews=parse(asset("review",["read"]))
        need(reviews["master"]==digest(raw) and set(reviews["frames"])=={f for s in schedule for f in (s["start"],s["last"])}
             and reviews["device"] and not reviews["defects"],"切点与实机回看")
        result.update(master=digest(raw),probe=digest(probe_result.stdout),timecodes=digest(pts),review=digest(reviews),pending="终签")
    return result
