#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 offline PPTX L1 geometry/overflow/compliance QA & optional L2 visual render gate.
100% Python 3 standard library for L1 QA; optional LibreOffice (`soffice`) + `pdftoppm` for L2 rendering
with graceful degradation (`DEGRADED_STATIC_ONLY`).
"""
import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
GATES_PATH = PACK_DIR / "references/engineering-gates.json"

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

EMU_PER_PT = 12700.0
PLACEHOLDER_RE = re.compile(
    r"(?:\bTBD\b|\bTODO\b|\bXXXX+\b|Lorem\s+ipsum|\[待填\]|\[系列代号\]|\[系列名称\]|¥___)",
    re.IGNORECASE,
)


def probe_image_bytes_wh(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 4 < len(data):
            if data[idx] != 0xFF:
                break
            marker = data[idx + 1]
            idx += 2
            if marker in (0xC0, 0xC1, 0xC2):
                if idx + 7 < len(data):
                    h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                    return (w, h)
                break
            if marker in (0xD8, 0xD9):
                continue
            idx += struct.unpack(">H", data[idx : idx + 2])[0]
    return None


def find_visual_tools() -> dict:
    if os.environ.get("JEWELRY_FORCE_NO_SOFFICE") == "1":
        soffice = None
        pdftoppm = None
    else:
        soffice = shutil.which("soffice") or (
            "/Applications/LibreOffice.app/Contents/MacOS/soffice"
            if Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").is_file()
            else None
        )
        pdftoppm = shutil.which("pdftoppm")
    return {
        "soffice": soffice,
        "pdftoppm": pdftoppm,
        "playwrightCli": shutil.which("playwright-cli"),
        "powerpointApp": Path("/Applications/Microsoft PowerPoint.app").exists(),
    }


def estimate_text_height_pt(text: str, box_w_pt: float, font_pt: float, line_spacing: float = 1.4) -> float:
    if not text.strip() or box_w_pt <= 1.0:
        return 0.0
    usable_w = max(font_pt, box_w_pt - 10.0)
    total_lines = 0
    for para in text.splitlines():
        if not para.strip():
            total_lines += 1
            continue
        cjk_n = len(re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", para))
        other_n = max(0, len(para) - cjk_n)
        est_w = cjk_n * font_pt * 1.02 + other_n * font_pt * 0.56
        total_lines += max(1, math.ceil(est_w / usable_w))
    return total_lines * font_pt * line_spacing


def boxes_overlap_pt(a: tuple[float, float, float, float], b: tuple[float, float, float, float], tol: float = 4.0) -> bool:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix = min(ax2, bx2) - max(ax1, bx1)
    iy = min(ay2, by2) - max(ay1, by1)
    return ix > tol and iy > tol


def run_l1_static_qa(pptx_path: Path, plan_path: Path | None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    if not pptx_path.is_file():
        return {"passed": False, "slideCount": 0, "errors": [f"[PPTX_MISSING] 文件不存在：{pptx_path}"], "warnings": []}

    plan = json.loads(plan_path.read_text(encoding="utf-8")) if (plan_path and plan_path.is_file()) else None
    gates = json.loads(GATES_PATH.read_text(encoding="utf-8"))
    allowed_hex: set[str] | None = None
    if plan and isinstance(plan.get("style", {}).get("palette"), dict):
        allowed_hex = {v.lstrip("#").upper() for v in plan["style"]["palette"].values()} | {"FFFFFF", "000000"}

    try:
        zf = zipfile.ZipFile(pptx_path, "r")
    except zipfile.BadZipFile:
        return {"passed": False, "slideCount": 0, "errors": ["[PPTX_CORRUPT] 非合法 OOXML ZIP 文件"], "warnings": []}

    with zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            errors.append("[OOXML_INVALID] 缺少 ppt/presentation.xml")

        slide_entries = sorted(
            [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.search(r"slide(\d+)\.xml$", s).group(1)),
        )
        if not slide_entries:
            errors.append("[SLIDES_EMPTY] PPTX 中未包含任何幻灯片 XML")
        if plan and int(plan.get("slideCount", 0)) != len(slide_entries):
            errors.append(
                f"[SLIDE_COUNT_MISMATCH] 实际页数 {len(slide_entries)} 与大纲预期 {plan.get('slideCount')} 不一致"
            )

        for s_idx, s_name in enumerate(slide_entries, 1):
            try:
                root = ET.fromstring(zf.read(s_name))
            except ET.ParseError as exc:
                errors.append(f"[SLIDE_XML_INVALID] 第 {s_idx} 页 XML 解析失败：{exc}")
                continue

            # Load slide relationships for media verification
            rels_name = f"ppt/slides/_rels/{Path(s_name).name}.rels"
            rel_map: dict[str, str] = {}
            if rels_name in names:
                rel_root = ET.fromstring(zf.read(rels_name))
                for rel in rel_root.findall("rel:Relationship", NS):
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "")
                    if rid and tgt:
                        rel_map[rid] = tgt

            # 1. Text shapes: placeholders, compliance, EA font, overflow, collision
            text_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
            for sp in root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                if tx is None:
                    continue
                t_nodes = tx.findall(".//a:t", NS)
                full_text = "\n".join(
                    "".join(t.text or "" for t in p.findall(".//a:t", NS))
                    for p in tx.findall("a:p", NS)
                ).strip()
                if not full_text:
                    continue

                if PLACEHOLDER_RE.search(full_text):
                    hit = PLACEHOLDER_RE.search(full_text).group(0)
                    errors.append(f"[PLACEHOLDER_REMAINING] 第 {s_idx} 页残留未替换占位符：{hit}")

                for term in gates.get("advertisingForbiddenTerms", []):
                    if term in full_text:
                        errors.append(f"[AD_LAW_FORBIDDEN_TERM] 第 {s_idx} 页命中广告法/珠宝合规违禁词：{term}")

                for rule in gates.get("advertisingForbiddenPatterns", []):
                    if isinstance(rule, dict):
                        pat_str = str(rule.get("pattern", ""))
                        cat = str(rule.get("category", "pattern")).strip() or "pattern"
                        label = str(rule.get("label", "广告法高危句式"))
                    else:
                        pat_str = str(rule)
                        cat = "pattern"
                        label = "广告法高危句式"
                    if pat_str:
                        m = re.search(pat_str, full_text)
                        if m:
                            errors.append(
                                f"[AD_LAW_FORBIDDEN_TERM:{cat}] 第 {s_idx} 页命中{label}：{m.group(0)}"
                            )

                for pat_str in gates.get("aiTellPatterns", []):
                    if re.search(pat_str, full_text):
                        warnings.append(f"[AI_TELL_DETECTED] 第 {s_idx} 页疑似命中 AI 模板句式（{pat_str}）")

                # Check EA font on CJK runs & palette adherence
                has_cjk = bool(re.search(r"[\u4e00-\u9fff]", full_text))
                ea_found = False
                max_font_pt = 14.0
                for rpr in tx.findall(".//a:rPr", NS):
                    if rpr.find("a:ea", NS) is not None:
                        ea_found = True
                    sz = rpr.attrib.get("sz")
                    if sz and sz.isdigit():
                        max_font_pt = max(max_font_pt, int(sz) / 100.0)
                    if allowed_hex is not None:
                        for clr in rpr.findall(".//a:srgbClr", NS):
                            val = clr.attrib.get("val", "").upper()
                            if val and val not in allowed_hex:
                                warnings.append(f"[PALETTE_DRIFT_WARN] 第 {s_idx} 页文本色 #{val} 不在锁定色板内")
                if has_cjk and not ea_found:
                    warnings.append(f"[EA_FONT_MISSING_WARN] 第 {s_idx} 页中文文本未显式声明 <a:ea> 东亚字体")

                # Geometry overflow & collision
                xfrm = sp.find("p:spPr/a:xfrm", NS)
                if xfrm is not None:
                    off = xfrm.find("a:off", NS)
                    ext = xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        x_pt = int(off.attrib.get("x", "0")) / EMU_PER_PT
                        y_pt = int(off.attrib.get("y", "0")) / EMU_PER_PT
                        w_pt = int(ext.attrib.get("cx", "0")) / EMU_PER_PT
                        h_pt = int(ext.attrib.get("cy", "0")) / EMU_PER_PT
                        est_h = estimate_text_height_pt(full_text, w_pt, max_font_pt)
                        if h_pt > 0 and est_h > h_pt * 1.12:
                            errors.append(
                                f"[TEXT_OVERFLOW_RISK] 第 {s_idx} 页文本框估算高 {round(est_h, 1)}pt 超过框高 {round(h_pt, 1)}pt"
                            )
                        # Ignore huge container background shapes covering >70% canvas
                        if w_pt * h_pt < 960.0 * 540.0 * 0.70 and w_pt > 1.0 and h_pt > 1.0:
                            text_boxes.append((full_text[:16], (x_pt, y_pt, x_pt + w_pt, y_pt + h_pt)))

            for i in range(len(text_boxes)):
                for j in range(i + 1, len(text_boxes)):
                    if boxes_overlap_pt(text_boxes[i][1], text_boxes[j][1]):
                        errors.append(
                            f"[TEXT_BOX_COLLISION] 第 {s_idx} 页文本框发生几何重叠：{text_boxes[i][0]!r} <-> {text_boxes[j][0]!r}"
                        )

            # 2. Pictures: reference integrity & aspect ratio distortion check
            for pic in root.findall(".//p:pic", NS):
                blip = pic.find(".//a:blip", NS)
                rid = blip.attrib.get(f"{{{NS['r']}}}embed", "") if blip is not None else ""
                if not rid or rid not in rel_map:
                    errors.append(f"[IMAGE_REL_MISSING] 第 {s_idx} 页图片引用 {rid or 'UNKNOWN'} 缺失关系映射")
                    continue
                target = rel_map[rid].replace("../", "ppt/")
                if not target.startswith("ppt/"):
                    target = f"ppt/slides/{target}"
                if target not in names:
                    errors.append(f"[IMAGE_MEDIA_MISSING] 第 {s_idx} 页引用图片不存在于归档：{target}")
                    continue
                img_bytes = zf.read(target)
                if not img_bytes:
                    errors.append(f"[IMAGE_MEDIA_EMPTY] 第 {s_idx} 页图片载荷为空：{target}")
                    continue
                wh = probe_image_bytes_wh(img_bytes)
                ext = pic.find("p:spPr/a:xfrm/a:ext", NS)
                if wh and wh[1] > 0 and ext is not None:
                    cx = int(ext.attrib.get("cx", "0"))
                    cy = int(ext.attrib.get("cy", "0"))
                    if cx > 0 and cy > 0:
                        eff_w, eff_h = float(wh[0]), float(wh[1])
                        src_rect = pic.find("p:blipFill/a:srcRect", NS)
                        if src_rect is not None:
                            cl = int(src_rect.attrib.get("l", "0")) / 100000.0
                            cr = int(src_rect.attrib.get("r", "0")) / 100000.0
                            ct = int(src_rect.attrib.get("t", "0")) / 100000.0
                            cb = int(src_rect.attrib.get("b", "0")) / 100000.0
                            eff_w = max(1.0, eff_w * max(0.01, 1.0 - cl - cr))
                            eff_h = max(1.0, eff_h * max(0.01, 1.0 - ct - cb))
                        nat_ratio = eff_w / eff_h
                        box_ratio = cx / cy
                        drift = abs(box_ratio - nat_ratio) / nat_ratio
                        if drift > 0.03:
                            errors.append(
                                f"[IMAGE_ASPECT_DISTORTED] 第 {s_idx} 页图片 {Path(target).name} 纵横比畸变 {round(drift * 100, 1)}%（上限 3%）"
                            )

    return {
        "passed": len(errors) == 0,
        "slideCount": len(slide_entries),
        "errorCount": len(errors),
        "warningCount": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def run_l2_visual_render(pptx_path: Path, out_dir: Path, tools: dict) -> dict:
    if not (tools["soffice"] and tools["pdftoppm"]):
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        return {
            "visualQaStatus": "DEGRADED_STATIC_ONLY",
            "renderedPages": [],
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    p_pdf = subprocess.run(
        [tools["soffice"], "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    pdf_file = out_dir / f"{pptx_path.stem}.pdf"
    if p_pdf.returncode != 0 or not pdf_file.is_file():
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "detail": (p_pdf.stderr or p_pdf.stdout).strip()[:240],
        }
    prefix = out_dir / "slide"
    p_png = subprocess.run(
        [tools["pdftoppm"], "-png", "-r", "150", str(pdf_file), str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    pngs = sorted(str(p) for p in out_dir.glob("slide-*.png"))
    if p_png.returncode != 0 or not pngs:
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "detail": (p_png.stderr or p_png.stdout).strip()[:240],
        }
    return {
        "visualQaStatus": "RENDERED",
        "renderedPages": pngs,
        "missingVisualTools": [],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_deck_qa.py",
        description=(
            "SHIP jewelry-rd L0 珠宝汇报 PPT 离线 L1 质检（OOXML/占位符/色板/东亚字体/溢出/碰撞/图片比例/广告法）"
            "与可选 L2 LibreOffice+pdftoppm 转图视觉自检（无转图工具优雅降级）。"
        ),
    )
    parser.add_argument("--pptx", type=Path, required=True, help="待检 .pptx 文件路径")
    parser.add_argument("--plan", type=Path, default=None, help="可选：对应 deck-plan.json（核验页数与色板白名单）")
    parser.add_argument("--visual-render", action="store_true", help="启用可选 L2 转图（缺失工具优雅降级）")
    parser.add_argument("--require-visual-render", action="store_true", help="强制要求 L2 转图工具在场（缺失返回 exit 3）")
    parser.add_argument("--out-dir", type=Path, default=None, help="L2 转图输出目录（默认同级 qa-renders/）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 质检报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    pptx_path = args.pptx.expanduser().resolve()
    plan_path = args.plan.expanduser().resolve() if args.plan else None

    l1 = run_l1_static_qa(pptx_path, plan_path)
    tools = find_visual_tools()
    if args.visual_render or args.require_visual_render:
        render_dir = args.out_dir.expanduser().resolve() if args.out_dir else (pptx_path.parent / "qa-renders")
        l2 = run_l2_visual_render(pptx_path, render_dir, tools)
    else:
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        l2 = {
            "visualQaStatus": "DEGRADED_STATIC_ONLY" if missing else "READY_OPTIONAL",
            "renderedPages": [],
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler" if missing else "",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    report = {
        "schemaVersion": "1.0.0",
        "pptx": str(pptx_path),
        **l1,
        **l2,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if l1["passed"] else "[BLOCKED]"
        print(
            f"{tag} jewelry-rd PPT L1 质检：slides={l1['slideCount']}, "
            f"errors={l1['errorCount']}, warnings={l1['warningCount']}, visual={l2['visualQaStatus']}"
        )
        for w in l1["warnings"]:
            print(f"  [WARN] {w}")
        for e in l1["errors"]:
            print(f"  [FAIL] {e}", file=sys.stderr)

    if args.require_visual_render and l2["visualQaStatus"] != "RENDERED":
        return 3
    return 0 if l1["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
