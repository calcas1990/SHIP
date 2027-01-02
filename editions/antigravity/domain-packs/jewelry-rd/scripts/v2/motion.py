"""F06 产品展示片：默认 15–20s 4K 16:9 极简多景别纯音乐；30s 商业广告片仅在显式委托时制作。"""
import json
import struct
from decimal import Decimal
from collections import Counter
from pathlib import Path
from jewelry_media_audit import _is_valid_image_bytes, _is_valid_stl
import shutil
import subprocess
from fractions import Fraction
from .common import axis, count, data, digest, distinct, evidence, need, number, parse, positive, required

LAYERS=("body","mechanism","stones","surface","logo")
AUDIO={"composition","master","performance","sample","effects"}
PURE_MUSIC_AUDIO={"composition","master","performance","sample"}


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
    commercial_30 = bool(x.get("commercialAd", False) or x.get("commissioned30sAd", False))
    legacy_compat = bool(x.get("legacyAudioCompat", False))
    # 默认 3.0 产品展示片：15–20s、4K 16:9、30fps、极简多景别、仅纯音乐（严禁人声/旁白/拟音）
    if not commercial_30 and not legacy_compat:
        dur = number(x.get("duration", x.get("durationSec", 15)))
        need(15 <= dur <= 20, f"F06 产品展示片默认时长须在 15–20 秒区间，当前：{dur}s")
        fps = count(x.get("fps", 30), 1)
        need(fps == 30, "F06 产品展示片默认采用 30fps")
        need(x.get("width", 3840) == 3840 and x.get("height", 2160) == 2160, "F06 产品展示片须为 4K 16:9 (3840x2160)")
        audit_pure_music_record({
            "durationSec": dur,
            "fps": fps,
            "width": x.get("width", 3840),
            "height": x.get("height", 2160),
            "intermediate": bool(x.get("intermediate", False)),
            "silent": bool(x.get("silent", False)),
            "voice": bool(x.get("voice", False)),
            "hasVoice": bool(x.get("hasVoice", False)),
            "foley": bool(x.get("foley", False)),
            "hasFoley": bool(x.get("hasFoley", False)),
            "style": x.get("style", "minimal-instrumental"),
            "stems": x.get("stems") if isinstance(x.get("stems"), dict) else None,
            "cues": x.get("cues"),
        })
        shots_in = x.get("shots") or [
            {"id": "S01", "view": "全貌"},
            {"id": "S02", "view": "斜侧"},
            {"id": "S03", "view": "局部微距"},
            {"id": "S04", "view": "完整定格"},
        ]
        total_frames = int(dur * fps)
        return dict(
            card="F06",
            mode="product-showcase",
            cameraScript=x.get("cameraScript", "minimal-multi-shot"),
            shots=shots_in,
            frames=total_frames,
            seconds=dur,
            resolution="3840x2160",
            fps=fps,
            source=digest(x),
            deliveryReady=False,
            audio=dict(
                rate=48000,
                samples=int(dur * 48000),
                audioMode="pure-instrumental",
                required=["bgm"],
                voice=False,
                foley=False,
                intermediate=False,
            ),
        )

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
    need(x.get("music") is True or x.get("music") is False and not x.get("master") and x.get("intermediate") is True,"成片必须配纯音乐")
    if x["music"]:
        need(type(x.get("voice",False)) is bool,"旁白开关")
        req_audio = AUDIO if legacy_compat else PURE_MUSIC_AUDIO
        need(req_audio <= set(x["rights"]), "配乐权利链不全")
        for role in req_audio:
            grant=x["rights"][role]
            if isinstance(grant,dict):
                need(role=="sample" and grant.get("notUsedRef"),"缺音乐许可")
                asset(grant["notUsedRef"],["read"])
            else:
                asset(grant,actions+["sync","adapt","distribute"])
        sheet=parse(asset("sound",["read"]))
        need(sheet.get("voice",False) is x.get("voice",False) and all(sheet[k]==x[k] for k in ("tenantId","projectId","object","rev")) and
             sheet["stems"]["bgm"]==sources[x["rights"]["master"]],"声音与素材不符")
        if legacy_compat:
            need(sheet["stems"]["foley"]==sources[x["rights"]["effects"]],"旧兼容模式拟音不符")
        else:
            need(not sheet.get("voice",False) and "foley" not in sheet["stems"] and "voice" not in sheet["stems"],"新规范成片严禁人声、旁白与拟音")
        if sheet.get("voice"):
            asset("voice",actions+["sync","adapt","distribute"])
            need(sheet["stems"]["voice"]==sources["voice"],"旁白素材错版")
        sound_order(sheet,root)
        if legacy_compat:
            need(all(c["frame"]<start for c in sheet["cues"]),"动作帧越界")
    result=dict(shots=schedule,frames=start,seconds=30,grams=mass,source=digest(x),deliveryReady=False,
                audio=dict(rate=48000,samples=1440000,required=["bgm","foley"] if legacy_compat else ["bgm"],voice=x.get("voice",False),intermediate=not x["music"]))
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
        need([s["codec_type"] for s in streams]==["video","audio"],"多余或缺失轨")
        v=streams[0]
        need(Fraction(v["avg_frame_rate"])==Fraction(v["r_frame_rate"])==fps and int(v["nb_read_frames"])==start
             and Fraction(v["duration"])==30 and v["width"]==x["width"] and v["height"]==x["height"]
             and v["sample_aspect_ratio"]=="1:1" and v["field_order"]=="progressive"
             and v["color_space"]==x["colorSpace"],"主片帧数、画幅、颜色或时长")
        result["mix"]=check_mix(root/sources[x["master"]]["path"],streams,30,fps,sheet,root)
        need(Fraction(streams[1]["duration"])==30,"音轨时长")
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


def audit_pure_music_record(record):
    """新规范单条产品展示片校验：15-20s、30fps、16:9 4K、仅纯音乐，严禁人声、旁白、拟音与静音。"""
    need(isinstance(record, dict), "视频记录必须为 JSON 对象")
    dur = number(record.get("durationSec", 15))
    commissioned_30 = bool(record.get("commissioned30sAd", False))
    if commissioned_30:
        need(dur == 30, "单独委托广告片时长须为 30 秒")
    else:
        need(15 <= dur <= 20, f"新规范产品展示片时长须在 15-20 秒区间，当前：{dur}s")
    need(count(record.get("fps", 30), 1) == 30, "建议并默认采用 30fps")
    need(record.get("width", 3840) == 3840 and record.get("height", 2160) == 2160, "产品展示片须为 16:9 4K (3840x2160)")
    need(record.get("intermediate", False) is False and record.get("silent", False) is False, "禁止交付静音正式展示片")
    need(record.get("voice", False) is False and not record.get("hasVoice", False), "新规范产品展示片严禁人声、吟唱或旁白")
    need(record.get("foley", False) is False and not record.get("hasFoley", False), "新规范产品展示片严禁拟音或环境音")
    stems = record.get("stems")
    if isinstance(stems, dict):
        need("voice" not in stems and "foley" not in stems and set(stems) == {"bgm"}, "音轨仅允许纯音乐 bgm，严禁人声或拟音分轨")
    if record.get("cues"):
        need(False, "新规范纯音乐展示片不得包含拟音动作 cues")
    style = record.get("style", "minimal-instrumental")
    need(style in ("minimal-instrumental", "eastern-instrumental"), "音轨仅限克制极简纯音乐或东方器乐")
    return dict(passed=True, audioMode="pure-instrumental", durationSec=str(dur), resolution="3840x2160", fps=30)


def sound_order(order,root):
    """分轨是已做增益和淡入淡出的同起点干净交付件。新规范默认纯音乐（仅 bgm，无人声、无拟音）；旧项目显式声明 legacyAudioCompat 时只读兼容。"""
    need(order.get("intermediate",False) is False,"无声中间件不得交付")
    need(order["style"] in ("minimal-instrumental","eastern-instrumental"),"仅克制极简纯音乐或东方器乐")
    voice=order.get("voice",False)
    need(type(voice) is bool,"旁白开关")
    legacy_mode = bool(order.get("legacyAudioCompat", False)) or order.get("audioMode") == "legacy-nine-shot"
    if not legacy_mode:
        need(voice is False, "新规范产品展示片严禁人声或旁白")
        need(set(order["stems"]) == {"bgm"}, "新规范产品展示片仅允许纯音乐 bgm，严禁拟音或人声分轨")
        need(not order.get("cues"), "新规范纯音乐展示片不得包含拟音 cues")
        roles = {"bgm"}
    else:
        roles={"bgm","foley"} | ({"voice"} if voice else set())
        need(set(order["stems"])==roles,"缺 BGM、拟音、旁白或混入未启用轨")
        if voice:
            need(order["tone"]=="低沉温润" and isinstance(order["script"],str) and order["script"].strip(),"缺干净旁白稿或音色规范")
    distinct(s["sha256"] for s in order["stems"].values())
    paths={}
    for role,s in order["stems"].items():
        evidence(root,s,["read","sync","adapt","distribute"],order)
        grant=parse(evidence(root,s["license"],["read"],order))
        need(grant["source"]==s["sha256"] and grant["role"]==role and grant["holder"]
             and {"sync","adapt","distribute"}<=set(grant["rights"]),"分轨授权未绑定")
        paths[role]=root/s["path"]
    if legacy_mode:
        need({c["kind"] for c in order["cues"]}=={"metal","damping"},"金属与阻尼拟音缺项")
        distinct(count(c["frame"]) for c in order["cues"])
    return paths


def pcm(path,seconds):
    import array
    import sys
    tool=shutil.which("ffmpeg")
    need(tool,"无音频解码能力")
    cmd=[tool,"-nostdin","-v","error","-xerror","-protocol_whitelist","file","-i",str(path),
         "-map","0:a:0","-t",str(seconds+1),"-ac","2","-ar","12000","-f","s16le","-"]
    raw=subprocess.run(cmd,capture_output=True,timeout=90,check=True).stdout
    buf=array.array("h",raw)
    if sys.byteorder!="little":
        buf.byteswap()
    length=round(seconds*12000)*2
    need(abs(len(buf)-length)<=1200 and max(map(abs,buf),default=0)>100,"缺轨、短轨或静音")
    return buf[:length]


def check_mix(path,streams,seconds,fps,order,root):
    import math
    import re
    from .common import read
    paths=sound_order(order,root)
    need(order["master"]==digest(read(path)),"音单与成片不符")
    need([s["codec_type"] for s in streams]==["video","audio"],"仅收单画面与完整混音")
    video,audio=streams
    need(int(audio["sample_rate"])==48000 and abs(float(audio["duration"])-seconds)<=.05 and
         abs(float(audio["start_time"])-float(video["start_time"]))<=.04,"音轨规格或起止不同步")
    mix=pcm(path,seconds)
    stems={k:pcm(v,seconds) for k,v in paths.items()}
    need(len(set(map(len,stems.values())))==1,"分轨未对齐")
    distinct((digest(track.tobytes()) for track in stems.values()),"不同分轨复用同一段声音")
    # 每 0.5 秒比较实混与交付分轨之和，局部拟音还要明显高于编码残差。
    def energy(buf):
        return sum(n*n for n in buf)
    residual=[m-sum(samples) for m,*samples in zip(mix,*stems.values())]
    error_power=energy(residual)
    for i in range(0,len(residual),12000):
        err=energy(residual[i:i+12000])
        need(err<=.08*energy(mix[i:i+12000])+12000*25,"混音与绑定分轨不符")
    for k,track in stems.items():
        need(energy(track)>2*error_power,"分轨无法从编码误差中辨识 "+k)
        if k=="bgm":
            for i in range(0,len(track)-36000+1,12000):
                need(energy(track[i:i+36000])>36000*32**2,"配乐明显中断")
    if "foley" in stems:
        foley=stems["foley"]
        for cue in order.get("cues",[]):
            i=round(cue["frame"]/fps*12000)*2
            need(cue["action"].strip() and i<len(foley),"动作时间码越界")
            lo,hi=max(0,i-1200),i+1200
            burst=energy(foley[lo:hi])
            need(burst>max(2400*80**2,2*energy(foley[max(0,lo-2400):lo]),4*energy(residual[lo:hi])),
                 "拟音瞬态未对齐动作")
    cmd=[shutil.which("ffmpeg"),"-nostdin","-v","info","-xerror","-protocol_whitelist","file","-i",str(path),
         "-map","0:a:0","-af","ebur128=peak=true","-f","null","-"]
    log=subprocess.run(cmd,capture_output=True,check=True,timeout=90).stderr.decode(errors="replace").split("Summary:")[-1]
    loud=float(re.findall(r"I:\s+(-?[\d.]+) LUFS",log)[-1])
    peak=float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS",log)[-1])
    need(math.isfinite(loud) and -30<=loud<=-12 and -60<peak<=-1,"响度超界或削波")
    return dict(lufs=str(loud),truePeak=str(peak),frames=[c["frame"] for c in order.get("cues",[])],voice=order.get("voice",False),
                audioMode="legacy-nine-shot" if "foley" in stems else "pure-instrumental")
