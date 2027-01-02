"""跨脚本共享的原生图表审计/生成、RFC 2083 PNG 行滤波校验与预设展开工具（单一真源）。
供 jewelry_deck_plan.py、jewelry_pptx_build.py、jewelry_deck_qa.py、jewelry_media_audit.py 共用，
原顶层脚本保留向后兼容重导出，避免跨文件整段复制粘贴。
"""
import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import escape

PACK_DIR = Path(__file__).resolve().parents[2]


def expand_presets_config(cfg: dict) -> dict:
    """将 sharedVisualBase 合并展开到每个 preset 条目中，保持下游读取 preset['palette'/'typography'/'layoutStyle'] 100% 兼容。"""
    base = cfg.get("sharedVisualBase")
    if not isinstance(base, dict):
        return cfg
    out = dict(cfg)
    expanded = []
    for p in cfg.get("presets") or []:
        if isinstance(p, dict):
            item = dict(p)
            for k in ("palette", "typography", "layoutStyle"):
                if k not in item and k in base:
                    item[k] = dict(base[k]) if isinstance(base[k], dict) else base[k]
            expanded.append(item)
        else:
            expanded.append(p)
    out["presets"] = expanded
    return out


# ---------------- RFC 2083 PNG 行滤波与调色板校验（共享真源） ----------------


def paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def unfilter_png_scanline(raw_row: bytearray, prev_row: bytearray, filter_bpp: int) -> bytearray | None:
    """按 RFC 2083 还原单行 PNG 滤波；非法滤波器类型返回 None。"""
    ftype = raw_row[0]
    cur = bytearray(raw_row[1:])
    stride = len(cur)
    if ftype == 0:
        return cur
    if ftype == 1:
        for i in range(filter_bpp, stride):
            cur[i] = (cur[i] + cur[i - filter_bpp]) & 0xFF
        return cur
    if ftype == 2:
        for i in range(stride):
            cur[i] = (cur[i] + prev_row[i]) & 0xFF
        return cur
    if ftype == 3:
        for i in range(stride):
            left = cur[i - filter_bpp] if i >= filter_bpp else 0
            cur[i] = (cur[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        return cur
    if ftype == 4:
        for i in range(stride):
            left = cur[i - filter_bpp] if i >= filter_bpp else 0
            up = prev_row[i]
            ul = prev_row[i - filter_bpp] if i >= filter_bpp else 0
            cur[i] = (cur[i] + paeth_predictor(left, up, ul)) & 0xFF
        return cur
    return None


def check_png_palette_indices(row: bytearray, width: int, bit_depth: int, plte_entries: int) -> tuple[bool, int | None]:
    """校验索引色调色板位深与索引范围，返回 (ok, bad_index_or_None)。"""
    if bit_depth == 8:
        for i in range(width):
            if row[i] >= plte_entries:
                return False, row[i]
        return True, None
    if bit_depth == 4:
        px = 0
        for b in row:
            if px < width:
                v = (b >> 4) & 0x0F
                if v >= plte_entries:
                    return False, v
                px += 1
            if px < width:
                v = b & 0x0F
                if v >= plte_entries:
                    return False, v
                px += 1
        return True, None
    if bit_depth == 2:
        px = 0
        for b in row:
            for shift in (6, 4, 2, 0):
                if px >= width:
                    return True, None
                v = (b >> shift) & 0x03
                if v >= plte_entries:
                    return False, v
                px += 1
        return True, None
    if bit_depth == 1:
        px = 0
        for b in row:
            for shift in (7, 6, 5, 4, 3, 2, 1, 0):
                if px >= width:
                    return True, None
                v = (b >> shift) & 0x01
                if v >= plte_entries:
                    return False, v
                px += 1
        return True, None
    return False, -1


# ---------------- 原生图表审计与生成函数族（共享真源） ----------------


def chart_allowed(item, deck, audience):
    return (
        item.get("permission") == "extract"
        and item.get("fields") == ["label", "values"]
        and "chart" in item.get("allowedPurposes", [])
        and deck in item.get("decks", [])
        and audience in item.get("audiences", [])
        and item.get("privateOriginal") is False
        and item.get("revoked") is False
        and date.fromisoformat(item["expires"]) >= date.today()
    )


def chart_data(data):
    topic, rows = data["topic"], data["rows"]
    units = {"price": ["元"], "weight": ["克"], "gold": ["元/克"], "cost": ["元"], "position": ["元", "%"]}
    if set(data) != {"topic", "rows", "units", "basis", "asOf"} or not data["basis"] or data["units"] != units[topic]:
        return None
    if date.fromisoformat(data["asOf"]) != date.today():
        raise ValueError("CHART_STALE")
    low, high = {"gold": (3, 12), "cost": (1, 7), "position": (3, 8)}.get(topic, (5, 7))
    if not low <= len(rows) <= high:
        return None
    labels = [r["label"] for r in rows]
    if len(set(labels)) != len(rows) or len({r["key"] for r in rows}) != len(rows):
        raise ValueError("CHART_DUPLICATE")
    count = len(rows[0]["values"])
    if count not in {"gold": (1,), "cost": (2,), "position": (2,)}.get(topic, (1, 2)):
        return None
    numbers = []
    for r in rows:
        if (
            set(r) != ({"key", "label", "values", "total"} if topic == "cost" else {"key", "label", "values"})
            or not re.fullmatch(r"[一-鿿A-Za-z0-9][一-鿿A-Za-z0-9-]{0,9}", r["label"])
            or re.search(r"最[佳好高]|第一|绝对|顶级|唯一|国家级|UNKNOWN|TBD", r["label"], re.I)
            or not r["key"]
            or len(r["values"]) != count
            or not isinstance(r["values"], list)
            or any(
                not isinstance(v, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?", v)
                for v in r["values"]
            )
        ):
            return None
        vals = list(map(Decimal, r["values"]))
        if topic == "cost":
            if sum(vals) != Decimal(r["total"]):
                raise ValueError("CHART_COST")
            if min(vals) <= 0 or min(vals) * 10 < sum(vals):
                return None
        elif vals[0] <= 0 or (topic == "position" and vals[1] > 100) or (topic != "position" and vals != sorted(vals)):
            return None
        numbers.append(vals)
    if topic == "gold":
        days = list(map(date.fromisoformat, labels))
        if days[-1] != date.today() or any(b - a != timedelta(days=1) for a, b in zip(days, days[1:])):
            return None
    if topic == "position":
        if any(len(set(axis)) < 2 for axis in zip(*numbers)):
            return None
        for i, (x, y) in enumerate(numbers):
            if any(
                abs(x - u) * 6 < max(v[0] for v in numbers) and abs(y - vv) * 8 < max(v[1] for v in numbers)
                for u, vv in numbers[:i]
            ):
                return None
    kind = {"gold": "line", "cost": "stack", "position": "xy"}.get(
        topic, "column" if len(rows) <= 5 and max(map(len, labels)) <= 6 else "bar"
    )
    return dict(
        data,
        kind=kind,
        box=[0.75, 1.78, 11.83, 4.78],
        style="swiss",
        series={"gold": ["金价"], "cost": ["成本", "毛利额"], "position": labels}.get(
            topic, ["下限", "上限"] if count == 2 else ["实测"]
        ),
    )


def chart_json(path):
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("CHART_DUPLICATE")
        return dict(items)

    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def chart_sources(root, scope, deck):
    if not any(x.get("purpose") == "chart" and deck in x.get("decks", []) for x in scope["inputs"]):
        return []
    (audience,) = {x["audience"] for x in scope["deliverables"] if x.get("deck") == deck}
    found = {}
    for item in scope["inputs"]:
        if item.get("purpose") != "chart" or deck not in item.get("decks", []) or item.get("permission") != "extract":
            continue
        if item.get("revision") != scope["revision"] or not item.get("approvedBy") or not item.get("reviewer"):
            raise ValueError("CHART_REVISION")
        parent = item
        seen = set()
        while True:
            path = root / parent["path"]
            if (
                not chart_allowed(parent, deck, audience)
                or parent["sha256"] in seen
                or path.resolve() != path
                or root not in path.parents
                or path.stat().st_nlink != 1
                or hashlib.sha256(path.read_bytes()).hexdigest() != parent["sha256"]
            ):
                raise ValueError("CHART_RIGHTS")
            seen.add(parent["sha256"])
            if not parent.get("derived"):
                break
            (parent,) = [x for x in scope["inputs"] if x["sha256"] == parent["parentHash"]]
        data = chart_json(root / item["path"])
        topic = data["topic"]
        stage = "02" if topic == "cost" else "01"
        if deck not in (stage, "06") or stage not in scope["modules"] or topic in found:
            raise ValueError("CHART_SCOPE")
        spec = chart_data(data)
        if spec:
            gates = [g for g in scope["gates"] if g["stage"] == stage]
            if not gates or any(
                g["status"] != "PASS"
                or g["revision"] != scope["revision"]
                or g["scopeHash"] != scope["approval"]["scopeHash"]
                or g["author"] == g["reviewer"]
                or item["sha256"] not in g.get("chartHashes", [])
                for g in gates
            ):
                raise ValueError("CHART_EVIDENCE")
            if topic == "cost" and [r["key"] for r in spec["rows"]] != scope["skuIds"]:
                raise ValueError("CHART_SKU")
            if topic == "cost":
                base = scope["scenarioSources"]["1"]
                budget = root / base["path"]
                if (
                    budget.resolve() != budget
                    or root not in budget.parents
                    or hashlib.sha256(budget.read_bytes()).hexdigest() != base["sha256"]
                ):
                    raise ValueError("CHART_BOM_SOURCE")
                run = subprocess.run(
                    [sys.executable, "-B", str(PACK_DIR / "scripts/jewelry_weight_bom.py"), "--input", str(budget), "--json"],
                    capture_output=True,
                )
                bom = json.loads(run.stdout, parse_float=Decimal)
                if run.returncode or not bom["passed"] or bom["bomSourceSha256"] != base["sha256"]:
                    raise ValueError("CHART_BOM")
                for result, row in zip(bom["results"], spec["rows"], strict=True):
                    actual = result["bom"]
                    if (
                        row["key"] != result["skuCode"]
                        or actual["pricingMode"] != "fixed_price"
                        or Decimal(row["total"]) != actual["retailPrice"]
                        or Decimal(row["values"][0]) != actual["bomTotal"]
                    ):
                        raise ValueError("CHART_COST_DRIFT")
            if topic == "gold" and any(
                g["quotes"]["raw"]["tradeDate"] != spec["rows"][-1]["label"]
                or g["quotes"]["raw"]["sampledOn"] != data["asOf"]
                or str(g["quotes"]["raw"]["value"]) != spec["rows"][-1]["values"][0]
                for g in gates
            ):
                raise ValueError("CHART_QUOTE_DRIFT")
            if topic in ("price", "weight"):
                for gate in gates:
                    by_id = {c["id"]: c[topic] for c in gate["competitors"]}
                    if by_id != {r["key"]: r["values"] for r in spec["rows"]}:
                        raise ValueError("CHART_COMPETITOR")
            found[topic] = dict(
                spec,
                deck=deck,
                source=item["id"],
                digest=item["sha256"],
                audience=audience,
                revision=scope["revision"],
            )
    return [found[k] for k in ("price", "weight", "cost", "gold", "position") if k in found]


def chart_parts(spec):
    """Deterministic five-part workbook and explicit DrawingML. No workbook metadata."""
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    sheet = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    drawing = "http://schemas.openxmlformats.org/drawingml/2006/"
    kind, rows = spec["kind"], spec["rows"]
    xy, stack, line = kind == "xy", kind == "stack", kind == "line"
    cells = {}

    def ref(col, start, values, numeric=False):
        letter = chr(65 + col)
        formula = f"Sheet1!${letter}${start}"
        if len(values) > 1:
            formula += f":${letter}${start + len(values) - 1}"
        t = "num" if numeric else "str"
        cache = "<c:formatCode>General</c:formatCode>" if numeric else ""
        cache += f'<c:ptCount val="{len(values)}"/>'
        for i, value in enumerate(values):
            v = escape(value)
            address = f"{letter}{start + i}"
            cells[start + i, col] = (
                f'<c r="{address}" t="n"><v>{v}</v></c>'
                if numeric
                else f'<c r="{address}" t="inlineStr"><is><t>{v}</t></is></c>'
            )
            cache += f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>'
        return f"<c:{t}Ref><c:f>{formula}</c:f><c:{t}Cache>{cache}</c:{t}Cache></c:{t}Ref>"

    def fill(color):
        return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'

    def font(size, color="181818"):
        return (
            f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{size}">{fill(color)}'
            '<a:latin typeface="Helvetica Neue"/><a:ea typeface="PingFang SC"/></a:defRPr></a:pPr></a:p></c:txPr>'
        )

    tag = "scatterChart" if xy else "lineChart" if line else "barChart"
    setup = (
        '<c:scatterStyle val="marker"/>'
        if xy
        else '<c:grouping val="standard"/>'
        if line
        else f'<c:barDir val="{"bar" if kind == "bar" else "col"}"/><c:grouping val="{"stacked" if stack else "clustered"}"/>'
    )
    series = ""
    for i, name in enumerate(spec["series"]):
        col = 2 * i + 1 if xy else i + 1
        color = ("0C0C0C", "666666")[i % 2]
        series += f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx>{ref(col, 1, [name])}</c:tx>'
        if line or xy:
            stroke = "<a:noFill/>" if xy else fill(color)
            series += f'<c:spPr><a:ln w="19050">{stroke}</a:ln></c:spPr><c:marker><c:symbol val="circle"/><c:size val="5"/><c:spPr>{fill(color)}<a:ln>{fill(color)}</a:ln></c:spPr></c:marker>'
        else:
            body = fill("FFFFFF" if i and not stack else color)
            series += f'<c:spPr>{body}<a:ln w="12700">{fill(color)}</a:ln></c:spPr>'
        if xy:
            x, y = rows[i]["values"]
            series += f'<c:xVal>{ref(col - 1, 2, [x], True)}</c:xVal><c:yVal>{ref(col, 2, [y], True)}</c:yVal>'
        else:
            series += f'<c:cat>{ref(0, 2, [r["label"] for r in rows])}</c:cat><c:val>{ref(col, 2, [r["values"][i] for r in rows], True)}</c:val>'
        if line or xy:
            series += '<c:smooth val="0"/>'
        series += "</c:ser>"
    pos = "ctr" if stack else "t" if line or xy else "outEnd"
    labels = (
        f'<c:dLbls>{font(1100, "FFFFFF" if stack else "181818")}<c:dLblPos val="{pos}"/>'
        f'<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="{int(xy)}"/></c:dLbls>'
    )
    gap = "" if line or xy else f'<c:gapWidth val="90"/><c:overlap val="{100 if stack else 0}"/>'
    axes = ""
    for i in range(2):
        axis = "valAx" if i or xy else "catAx"
        side = ("lb" if kind == "bar" else "bl")[i]
        scale = '<c:min val="0"/>' if axis == "valAx" else ""
        axes += (
            f'<c:{axis}><c:axId val="{i + 1}"/><c:scaling><c:orientation val="minMax"/>{scale}</c:scaling>'
            f'<c:delete val="0"/><c:axPos val="{side}"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
            f'<c:tickLblPos val="nextTo"/><c:spPr><a:ln w="6350">{fill("666666")}</a:ln></c:spPr>'
            f'{font(1050)}<c:crossAx val="{2 - i}"/><c:crosses val="autoZero"/></c:{axis}>'
        )
    legend = "" if xy or len(spec["series"]) == 1 else f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>{font(1100)}</c:legend>'
    xml = (
        f'<c:chartSpace xmlns:c="{drawing}chart" xmlns:a="{drawing}main" xmlns:r="{rel}"><c:chart><c:autoTitleDeleted val="1"/>'
        f'<c:plotArea><c:layout/><c:{tag}>{setup}<c:varyColors val="0"/>{series}{labels}{gap}<c:axId val="1"/><c:axId val="2"/></c:{tag}>'
        f'{axes}</c:plotArea>{legend}<c:plotVisOnly val="1"/></c:chart><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
        '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>'
    )
    body = "".join(
        f'<row r="{i}">' + "".join(cells[k] for k in sorted(cells) if k[0] == i) + "</row>"
        for i in sorted({k[0] for k in cells})
    )
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as book:
        def put(path, text):
            book.writestr(zipfile.ZipInfo(path), text.encode())

        put(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        )
        for path, role, target in (
            ("_rels/.rels", "officeDocument", "xl/workbook.xml"),
            ("xl/_rels/workbook.xml.rels", "worksheet", "worksheets/sheet1.xml"),
        ):
            put(path, f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/{role}" Target="{target}"/></Relationships>')
        put("xl/workbook.xml", f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        put("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{sheet}"><sheetData>{body}</sheetData></worksheet>')
    return xml.encode(), stream.getvalue()


def check_chart_parts(spec, xml, book):
    expected, workbook = chart_parts(spec)
    header = b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
    if xml not in (expected, header + expected) or book != workbook or len(book) > 262144:
        raise ValueError("CHART_PAYLOAD")


def audit_charts(z, plan_path, project=None, audience=None, *, title_spacing=None):
    ns = dict(
        a="http://schemas.openxmlformats.org/drawingml/2006/main",
        p="http://schemas.openxmlformats.org/presentationml/2006/main",
        c="http://schemas.openxmlformats.org/drawingml/2006/chart",
        r="http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    )

    def require(ok):
        if not ok:
            raise ValueError("CHART_BINDING")

    def rid(node):
        return node.attrib["{" + ns["r"] + "}id"]

    def read(path):
        raw = z.read(path)
        require(b"<!" not in raw and b"\x00" not in raw)
        return ET.fromstring(raw)

    names = z.namelist()
    plan = chart_json(plan_path) if plan_path else {}
    pages = [(i, x) for i, x in enumerate(plan.get("slides", []), 1) if "chartSpec" in x]
    members = {n for n in names if n.lower().startswith(("ppt/charts/", "ppt/embeddings/"))}
    if not members and not pages:
        return set()
    require(
        pages
        and len(names) == len(set(n.casefold() for n in names))
        and len(names) <= 10000
        and sum(i.file_size for i in z.infolist()) <= 500000000
    )
    for info in z.infolist():
        require(
            info.file_size <= 100000000
            and not info.extra
            and not info.comment
            and not info.flag_bits & 1
            and info.filename == str(PurePosixPath(info.filename))
            and not re.search(r"[%\\:]|^/|\.\.", info.filename)
        )
    root = plan_path.resolve().parents[1]
    require(project is None or project == root)
    control = root / "_archive_and_scripts/control/project-scope.json"
    require(control.resolve() == control and plan["inputHashes"][str(control)] == hashlib.sha256(control.read_bytes()).hexdigest())
    scope = chart_json(control)
    gate = subprocess.run(
        [sys.executable, "-B", str(PACK_DIR / "scripts/jewelry_gate_check.py"), "--scope-root", str(root), "--json"],
        capture_output=True,
    )
    require(gate.returncode == 0 and json.loads(gate.stdout)["passed"])
    require(plan["previewLockGate"].get("lockFileName", "style-preview.lock.json") == "style-preview.lock.json")
    lock = chart_json(plan_path.parent / "style-preview.lock.json")
    require(date.fromisoformat(lock["approvedDate"]) <= date.today())
    if plan["mode"] == "final":
        require(not lock.get("synthetic") and not lock["approvedBy"].startswith("TEST-"))
    deck = {"master-proposal": "06", "market-research": "01", "product-planning": "02"}[plan["deckType"]]
    specs = chart_sources(root, scope, deck)
    require(len(pages) == len(specs))
    for spec in specs:
        (item,) = [x for x in scope["inputs"] if x["id"] == spec["source"]]
        require(plan["inputHashes"][str(root / item["path"])] == spec["digest"] and (audience is None or spec["audience"] == audience))
    result = subprocess.run(
        [sys.executable, "-B", str(PACK_DIR / "scripts/jewelry_pptx_build.py"), "--plan", str(plan_path), "--verify-lock-only", "--json"],
        capture_output=True,
    )
    require(result.returncode == 0 and json.loads(result.stdout)["passed"])
    from jewelry_deck_qa import verify_editorial_charts

    try:
        editorial_charts = verify_editorial_charts(z, plan, root, pages, audience)
    except (ValueError, KeyError, IndexError, AttributeError, TypeError, ArithmeticError, OSError) as exc:
        raise ValueError("CHART_BINDING") from exc
    ct = read("[Content_Types].xml")
    types = {x.get("PartName", x.get("Extension")): x.get("ContentType") for x in ct}
    require(len(types) == len(ct) and types["xlsx"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def rels(path):
        nodes = read(path)
        links = {x.attrib["Id"]: (x.attrib["Type"], x.attrib["Target"]) for x in nodes}
        require(len(links) == len(nodes) and all(set(x.attrib) == {"Id", "Type", "Target"} for x in nodes))
        return links

    order = read("ppt/presentation.xml").findall("p:sldIdLst/p:sldId", ns)
    links = rels("ppt/_rels/presentation.xml.rels")
    require(
        len(order) == len(plan["slides"])
        and all(links[rid(x)] == (ns["r"] + "/slide", f"slides/slide{i}.xml") for i, x in enumerate(order, 1))
    )
    allowed = set()
    used = set()
    edges = set()
    for n, (i, page) in enumerate(pages, 1):
        spec = page["chartSpec"]
        require(
            page["title"]
            == {
                "price": "竞品价格（元）",
                "weight": "竞品克重（克）",
                "cost": "成本与毛利额（元）",
                "gold": "金价走势（元/克）",
                "position": "单价（元）与客群渗透率（%）",
            }[spec["topic"]]
        )
        require(spec in specs and spec["topic"] not in used and page["slideNo"] == i and page["layoutType"] == "native_chart")
        used.add(spec["topic"])
        slide = read(f"ppt/slides/slide{i}.xml")
        require(page["title"] in [x.text for x in slide.findall(".//a:t", ns)])
        require(not any(e.get("hidden") in ("1", "true") or e.get("show") == "0" for e in slide.iter()))
        (frame,) = slide.findall(".//p:graphicFrame", ns)
        data = frame.find("a:graphic/a:graphicData", ns)
        require(len(data) == 1 and data.get("uri") == ns["c"] and data[0].tag == "{" + ns["c"] + "}chart")
        xfrm = frame.find("p:xfrm", ns)
        require(
            not xfrm.attrib
            and [int(xfrm[k].attrib[v]) for k, v in ((0, "x"), (0, "y"), (1, "cx"), (1, "cy"))]
            == [int(v * 914400) for v in spec["box"]]
        )
        require(not slide.findall(".//p:pic", ns) and not slide.findall(".//p:grpSp", ns))
        if not editorial_charts:
            require(len(slide.findall(".//p:sp", ns)) == 3)
        for shape in slide.findall(".//p:sp", ns):
            off = shape.find("p:spPr/a:xfrm/a:off", ns)
            ext = shape.find("p:spPr/a:xfrm/a:ext", ns)
            require(int(off.get("y")) >= 6.56 * 914400 or int(off.get("y")) + int(ext.get("cy")) <= 1.78 * 914400)
        chart = f"ppt/charts/chart{n}.xml"
        book = f"ppt/embeddings/Microsoft_Excel_Sheet{n}.xlsx"
        cr = f"ppt/charts/_rels/chart{n}.xml.rels"
        sr = f"ppt/slides/_rels/slide{i}.xml.rels"
        require(rels(sr)[rid(data[0])] == (ns["r"] + "/chart", "../charts/chart%d.xml" % n))
        require(rels(cr) == {"rId1": (ns["r"] + "/package", "../embeddings/Microsoft_Excel_Sheet%d.xlsx" % n)})
        require(types["/" + chart] == "application/vnd.openxmlformats-officedocument.drawingml.chart+xml" and "/" + book not in types)
        edges.update(((sr, rid(data[0])), (cr, "rId1")))
        check_chart_parts(spec, z.read(chart), z.read(book))
        allowed.update((chart, book, cr))
    require(allowed == members)
    fp = z.fp
    fp.seek(-22, 2)
    require(fp.read(4) == b"PK\x05\x06" and not z.comment)
    offset = 0
    for info in sorted(z.infolist(), key=lambda x: x.header_offset):
        require(info.header_offset == offset and not info.flag_bits & 8 and info.compress_type in (0, 8))
        fp.seek(offset)
        head = fp.read(30)
        size, extra = struct.unpack_from("<HH", head, 26)
        require(
            not extra
            and fp.read(size) == info.filename.encode()
            and head[:4] == b"PK\x03\x04"
            and struct.unpack_from("<III", head, 14) == (info.CRC, info.compress_size, info.file_size)
        )
        offset = fp.tell() + info.compress_size
    require(offset == z.start_dir)
    for name in names:
        if name.endswith(".rels"):
            for link in read(name):
                if re.search(r"charts/|embeddings/|\.xlsx", link.get("Target", ""), re.I) or link.get("Type", "").endswith(("/package", "/chart")):
                    require((name, link.get("Id")) in edges)
        if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
            require(len(read(name).findall(".//c:chart", ns)) == int(any(name == f"ppt/slides/slide{i}.xml" for i, _ in pages)))
    if title_spacing is not None:
        title_spacing.update(editorial_charts)
    return {n for n in allowed if n.endswith(".xlsx")}
