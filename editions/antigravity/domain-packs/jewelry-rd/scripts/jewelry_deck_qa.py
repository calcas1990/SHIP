#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 offline PPTX L1 geometry/table/OOXML/compliance QA & optional L2 visual render gate.
100% Python 3 standard library for L1 QA; optional LibreOffice (`soffice`) + `pdftoppm` for L2 rendering
with stale PNG cleanup, page-count reconciliation & unified degradation output contract.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_DIR / "scripts"))
from v2 import backfill
GATES_PATH = PACK_DIR / "references/engineering-gates.json"
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"
BLUEPRINTS_PATH = PACK_DIR / "references/ppt-deck-blueprints.json"

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}

EMU_PER_PT = 12700.0
PLACEHOLDER_RE = re.compile(
    r"(?:\bTBD\b|\bTODO\b|\bXXXX+\b|Lorem\s+ipsum|\[待填\]|\[系列代号\]|\[系列名称\]|¥___|"
    r"\[UNKNOWN(?::[^\]]*)?\]|\[待解锁见备注\]|\[UNVERIFIED_NEEDS_BENCH_TEST\]|"
    r"\[ESTIMATE_NEEDS_FACTORY_QUOTE\]|\[未填(?:写)?\]|\[待确认\]|YYYY-MM-DD|___+)",
    re.IGNORECASE,
)
DRAFT_TOLERATED_MARKER_RE = re.compile(
    r"^(?:\[UNKNOWN(?::[^\]]*)?\]|\[待解锁见备注\]|\[UNVERIFIED_NEEDS_BENCH_TEST\]|\[ESTIMATE_NEEDS_FACTORY_QUOTE\])$",
    re.IGNORECASE,
)
UNFILLED_STATE_FULL_RE = re.compile(r"^(?:未填|未填写|待填|待确认|待补充|待定|暂无|缺失)$")
UNFILLED_STATE_KV_RE = re.compile(r"[:：]\s*(?:未填|未填写|待填|待确认|待补充|待定|暂无|缺失)(?:$|[，。；;\s|])")
NEED_UNLOCK_RE = re.compile(r"\[NEED_UNLOCK(?::[^\]]*)?\]", re.IGNORECASE)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
CJK_GAP_RE = re.compile(r"(?<=[\u4e00-\u9fff])[\s\t·•・]+(?=[\u4e00-\u9fff])")
CLAUSE_SPLIT_RE = re.compile(r"[，。；！？!?;\n]+")
RESEARCH_SLIDE_HINT_RE = re.compile(r"(?:市场调研|市场分析|竞品拆解|社媒词频|痛点统计|客群画像|TAM|SAM|SOM)")


def inspect_v3_pptx_file(
    pptx_path: Path,
    plan: dict | None = None,
    *,
    audience: str | None = None,
    forbidden_values: list[str] | None = None,
) -> dict:
    """对真实生成的 3.0 黑白极简 PPTX 执行零外部依赖静态校验：
    1) 图片真实嵌入（ppt/media + slide rels + <p:pic>）；
    2) 文字与图框边界、无越界、无文本框重叠；
    3) 原生对象可编辑性（<p:txBody> 与 <a:tbl>、数字右对齐、无彩色表头/斑马条/阴影渐变）；
    4) 黑白主题色一致（#FFFFFF 背景）；
    5) 对外受众（factory/channel）正文、表格、备注、隐藏页零泄露校验。
    """
    from v2.cooperation import audit_external_disclosure, normalize_audience
    from v2.editorial import (
        CJK_CHAR_RE,
        detect_numeric_table_columns,
        estimate_textbox_height_in,
        estimate_wrapped_lines,
        is_pure_numeric_cell,
        select_bw_master,
    )

    errors: list[str] = []
    warnings: list[str] = []
    eff_aud = normalize_audience(audience or (plan or {}).get("audience"))
    p = Path(pptx_path)
    if not p.is_file():
        return {"passed": False, "errors": [f"[V3_PPTX_MISSING] 未找到待检文件：{p}"], "warnings": []}

    embedded_media_files: list[str] = []
    pic_count = 0
    table_count = 0
    text_box_count = 0
    all_texts: list[str] = []
    EMU_PER_IN = 914400.0

    with zipfile.ZipFile(p, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            return {"passed": False, "errors": ["[V3_PPTX_INVALID] 缺少 ppt/presentation.xml"], "warnings": []}
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        sz = pres.find("p:sldSz", NS)
        if sz is None or (sz.get("cx"), sz.get("cy")) != ("12192000", "6858000"):
            errors.append("[V3_PPTX_CANVAS] 画布非标准 16:9 (12192000x6858000 EMU)")

        embedded_media_files = sorted(n for n in names if n.startswith("ppt/media/"))
        slide_files = sorted(
            (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda s: int(re.search(r"(\d+)", s).group(1)),
        )
        if not slide_files:
            errors.append("[V3_PPTX_NO_SLIDES] PPTX 无任何幻灯片")

        plan_slides_list = list((plan or {}).get("slides") or [])
        for s_idx, s_name in enumerate(slide_files, 1):
            s_root = ET.fromstring(zf.read(s_name))
            if s_root.get("show") in ("0", "false"):
                errors.append(f"[V3_PPTX_HIDDEN_SLIDE] 第 {s_idx} 页为隐藏页，禁止外发隐藏页")

            # 判定是否为专门的 section_divider（黑底白字纯标题章节过渡页）
            plan_sl = plan_slides_list[s_idx - 1] if s_idx - 1 < len(plan_slides_list) else None
            is_section_divider = bool(
                (isinstance(plan_sl, dict) and select_bw_master(plan_sl) == "section_divider")
                or any(
                    (nv.get("name", "") or "").strip() == "section_divider_title"
                    for nv in s_root.findall(".//p:sp/p:nvSpPr/p:cNvPr", NS)
                )
            )

            bg_clr = s_root.find(".//p:bg//a:srgbClr", NS)
            bg_val = (bg_clr.get("val") or "").upper() if bg_clr is not None else ""
            if is_section_divider:
                if bg_val != "0A0A0A":
                    errors.append(f"[V3_PPTX_SECTION_DIVIDER_BG] 第 {s_idx} 页 section_divider 须使用纯黑背景 #0A0A0A，当前：#{bg_val or 'NONE'}")
            else:
                if bg_val != "FFFFFF":
                    errors.append(f"[V3_PPTX_THEME_BG] 第 {s_idx} 页内容页须保持纯白背景 #FFFFFF，当前：#{bg_val or 'NONE'}")

            # 禁止阴影/渐变装饰
            for forbid_tag in ("a:outerShdw", "a:gradFill", "a:glow", "a:bevelT"):
                if s_root.find(f".//{forbid_tag}", NS) is not None:
                    errors.append(f"[V3_PPTX_FORBIDDEN_EFFECT] 第 {s_idx} 页包含禁用装饰效果：{forbid_tag}")

            # 校验图片关系真实存在
            rel_name = f"ppt/slides/_rels/slide{s_idx}.xml.rels"
            rel_targets: dict[str, str] = {}
            if rel_name in names:
                r_root = ET.fromstring(zf.read(rel_name))
                for rel in r_root.findall("rel:Relationship", NS):
                    rel_targets[rel.get("Id", "")] = rel.get("Target", "")

            for pic in s_root.findall(".//p:pic", NS):
                pic_count += 1
                blip = pic.find(".//a:blip", NS)
                rid = blip.get(f"{{{NS['r']}}}embed") if blip is not None else None
                target = rel_targets.get(rid or "", "")
                resolved = f"ppt/{target.lstrip('../')}" if target else ""
                if not rid or resolved not in names:
                    errors.append(f"[V3_PPTX_BROKEN_IMAGE] 第 {s_idx} 页图片引用断裂：{rid} -> {target}")

            # 文本框边界、实算折行底边与重叠检测
            text_boxes: list[tuple[float, float, float, float]] = []
            text_records_in: list[dict] = []
            footer_top_in: float | None = None
            for sp in s_root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                xf = sp.find("p:spPr/a:xfrm", NS)
                if tx is None or xf is None:
                    continue
                txt = _extract_txbody_text(tx)
                if not txt:
                    continue
                text_box_count += 1
                all_texts.append(txt)
                nv = sp.find("p:nvSpPr/p:cNvPr", NS)
                sp_name = (nv.get("name", "") if nv is not None else "").strip()
                off = xf.find("a:off", NS)
                ext = xf.find("a:ext", NS)
                if off is not None and ext is not None:
                    x1_emu = int(off.get("x", "0"))
                    y1_emu = int(off.get("y", "0"))
                    w_emu = int(ext.get("cx", "0"))
                    h_emu = int(ext.get("cy", "0"))
                    x1 = x1_emu / EMU_PER_PT
                    y1 = y1_emu / EMU_PER_PT
                    w_pt = w_emu / EMU_PER_PT
                    h_pt = h_emu / EMU_PER_PT
                    x2, y2 = x1 + w_pt, y1 + h_pt
                    if x1 < -2 or y1 < -2 or x2 > 962 or y2 > 542:
                        errors.append(f"[V3_PPTX_TEXT_OUT_OF_BOUNDS] 第 {s_idx} 页文本框超出画布边界")
                    box = (x1, y1, x2, y2)
                    for prev in text_boxes:
                        if boxes_overlap_pt(box, prev, tol=6.0):
                            errors.append(f"[V3_PPTX_TEXT_OVERLAP] 第 {s_idx} 页存在文本框重叠遮挡")
                    text_boxes.append(box)

                    # 实算该文本框真实折行底边（英寸）
                    paras_txt: list[str] = []
                    max_sz_pt = 11.5
                    line_spc = 1.50
                    spc_aft_pt = 0.0
                    for p_el in tx.findall("a:p", NS):
                        p_str = "".join(t.text or "" for t in p_el.findall(".//a:t", NS)).strip()
                        if p_str:
                            paras_txt.append(p_str)
                        for rpr_el in p_el.findall(".//a:rPr", NS):
                            if rpr_el.get("sz"):
                                max_sz_pt = max(max_sz_pt, int(rpr_el.get("sz")) / 100.0)
                        ls_el = p_el.find("a:pPr/a:lnSpc/a:spcPct", NS)
                        if ls_el is not None and ls_el.get("val"):
                            line_spc = int(ls_el.get("val")) / 100000.0
                        aft_el = p_el.find("a:pPr/a:spcAft/a:spcPts", NS)
                        if aft_el is not None and aft_el.get("val"):
                            spc_aft_pt = max(spc_aft_pt, int(aft_el.get("val")) / 100.0)
                    # 取真实首字号（避免默认 11.5 高估 8.5pt 页脚）
                    first_rpr = tx.find(".//a:rPr", NS)
                    eff_sz_pt = (int(first_rpr.get("sz")) / 100.0) if (first_rpr is not None and first_rpr.get("sz")) else max_sz_pt
                    x1_in = x1_emu / EMU_PER_IN
                    y1_in = y1_emu / EMU_PER_IN
                    w_in = w_emu / EMU_PER_IN
                    h_in = h_emu / EMU_PER_IN
                    est_h_in = estimate_textbox_height_in(
                        paras_txt, w_in, eff_sz_pt, line_spacing=line_spc, space_after_pt=spc_aft_pt, pad_tb_in=0.02
                    )
                    est_y2_in = y1_in + max(h_in * 0.85, est_h_in)
                    is_footer = sp_name in ("page_num", "page_mid", "page_folio") or (y1_in >= 6.50 and eff_sz_pt <= 9.5)
                    if is_footer:
                        footer_top_in = y1_in if footer_top_in is None else min(footer_top_in, y1_in)
                    else:
                        text_records_in.append({
                            "name": sp_name,
                            "x1": x1_in,
                            "y1": y1_in,
                            "x2": x1_in + w_in,
                            "y2_declared": y1_in + h_in,
                            "y2_est": est_y2_in,
                            "text": txt[:40],
                        })

            if is_section_divider:
                # 章节过渡页仅允许纯标题（禁止顶栏眉标、页脚、正文列表与表格），文字须为 #FFFFFF / #D0D0D0
                if s_root.find(".//a:tbl", NS) is not None:
                    errors.append(f"[V3_PPTX_SECTION_DIVIDER_EXTRA] 第 {s_idx} 页 section_divider 禁止包含表格")
                if len(text_boxes) > 1:
                    errors.append(f"[V3_PPTX_SECTION_DIVIDER_EXTRA] 第 {s_idx} 页 section_divider 仅允许标题（当前含 {len(text_boxes)} 个文本框）")
                for sp in s_root.findall(".//p:sp", NS):
                    nv = sp.find("p:nvSpPr/p:cNvPr", NS)
                    sp_name = (nv.get("name", "") if nv is not None else "").strip()
                    if sp_name.startswith("header_run_") or sp_name in ("page_num", "page_mid", "page_folio"):
                        errors.append(f"[V3_PPTX_SECTION_DIVIDER_CHROME] 第 {s_idx} 页 section_divider 禁止渲染顶栏眉标或页脚：{sp_name}")
                    for rpr_el in sp.findall(".//a:rPr", NS):
                        clr_el = rpr_el.find("a:solidFill/a:srgbClr", NS)
                        c_val = (clr_el.get("val") or "").upper() if clr_el is not None else ""
                        if c_val not in ("FFFFFF", "D0D0D0"):
                            errors.append(f"[V3_PPTX_SECTION_DIVIDER_FG] 第 {s_idx} 页 section_divider 文字颜色须为 #FFFFFF/#D0D0D0，当前：#{c_val or 'NONE'}")

            # 原生表格可编辑性、无彩色表头/斑马条、正文防压表头、表格防撞页脚/截底与整列纯数值对齐校验
            for gf in s_root.findall(".//p:graphicFrame", NS):
                tbl = gf.find(".//a:tbl", NS)
                if tbl is None:
                    continue
                table_count += 1
                tbl_pr = tbl.find("a:tblPr", NS)
                if tbl_pr is not None and (tbl_pr.get("bandRow") == "1" or tbl_pr.get("firstRow") == "1"):
                    errors.append(f"[V3_PPTX_TABLE_STYLE] 第 {s_idx} 页表格启用了禁用的彩色表头或斑马条")

                txf = gf.find("p:xfrm", NS)
                tx_in = ty_in = tw_in = th_in = 0.0
                if txf is not None:
                    toff = txf.find("a:off", NS)
                    text_ext = txf.find("a:ext", NS)
                    if toff is not None and text_ext is not None:
                        tx_in = int(toff.get("x", "0")) / EMU_PER_IN
                        ty_in = int(toff.get("y", "0")) / EMU_PER_IN
                        tw_in = int(text_ext.get("cx", "0")) / EMU_PER_IN
                        th_in = int(text_ext.get("cy", "0")) / EMU_PER_IN

                # 1) 实算正文折行底边与表格 top 碰撞检查
                for rec in text_records_in:
                    horiz_overlap = rec["x1"] < (tx_in + tw_in - 0.05) and rec["x2"] > (tx_in + 0.05)
                    if horiz_overlap and rec["y1"] < ty_in and rec["y2_est"] > (ty_in - 0.08):
                        errors.append(
                            f"[V3_PPTX_TEXT_COLLIDES_TABLE] 第 {s_idx} 页正文「{rec['text']}」实算底边({rec['y2_est']:.2f}in)压住或紧贴表格顶边({ty_in:.2f}in)"
                        )

                # 读取列宽与逐行真实高度
                grid_cols_in = [
                    int(gc.get("w", "0")) / EMU_PER_IN
                    for gc in tbl.findall("a:tblGrid/a:gridCol", NS)
                ]
                trs = tbl.findall("a:tr", NS)
                raw_rows: list[list[str]] = []
                est_table_h_in = 0.0
                for r_i, tr in enumerate(trs):
                    decl_rh_in = int(tr.get("h", "0")) / EMU_PER_IN
                    tcs = tr.findall("a:tc", NS)
                    row_vals: list[str] = []
                    row_est_h_in = 0.0
                    for c_i, tc in enumerate(tcs):
                        c_txt = "".join(t.text or "" for t in tc.findall(".//a:t", NS)).strip()
                        row_vals.append(c_txt)
                        if c_txt:
                            all_texts.append(c_txt)
                        col_w_in = grid_cols_in[c_i] if c_i < len(grid_cols_in) and grid_cols_in[c_i] > 0 else (tw_in / max(1, len(tcs)))
                        rpr_el = tc.find(".//a:rPr", NS)
                        cell_sz_pt = (int(rpr_el.get("sz")) / 100.0) if (rpr_el is not None and rpr_el.get("sz")) else 8.8
                        tc_pr = tc.find("a:tcPr", NS)
                        mar_l_in = int(tc_pr.get("marL", "135000")) / EMU_PER_IN if tc_pr is not None else (10.6 / 72.0)
                        mar_r_in = int(tc_pr.get("marR", "135000")) / EMU_PER_IN if tc_pr is not None else (10.6 / 72.0)
                        mar_t_pt = int(tc_pr.get("marT", "115000")) / EMU_PER_PT if tc_pr is not None else 9.0
                        mar_b_pt = int(tc_pr.get("marB", "115000")) / EMU_PER_PT if tc_pr is not None else 9.0
                        n_lines = estimate_wrapped_lines(c_txt, col_w_in, cell_sz_pt, margin_lr_in=mar_l_in + mar_r_in)
                        need_h_in = (n_lines * cell_sz_pt * 1.35 + mar_t_pt + mar_b_pt + 2.0) / 72.0
                        if need_h_in > row_est_h_in:
                            row_est_h_in = need_h_in
                    raw_rows.append(row_vals)
                    est_table_h_in += max(decl_rh_in, row_est_h_in)

                # 2) 实算表格总底边与页脚/页底越界检查
                real_tbl_bottom_in = ty_in + max(th_in, est_table_h_in)
                safe_bottom_in = (footer_top_in - 0.30) if footer_top_in is not None else 6.65
                if real_tbl_bottom_in > safe_bottom_in or real_tbl_bottom_in > 7.40:
                    errors.append(
                        f"[V3_PPTX_TABLE_OVERFLOW_FOOTER] 第 {s_idx} 页表格实算底边({real_tbl_bottom_in:.2f}in)超出页脚安全区({safe_bottom_in:.2f}in)，请精简行文或拆页"
                    )

                # 3) 整列纯数值右对齐与禁止中文描述格误右对齐检查
                data_rows = raw_rows[1:] if len(raw_rows) > 1 else raw_rows
                n_cols = max((len(r) for r in raw_rows), default=1)
                numeric_cols = detect_numeric_table_columns(data_rows, n_cols)
                for r_i, tr in enumerate(trs):
                    for c_i, tc in enumerate(tr.findall("a:tc", NS)):
                        c_txt = raw_rows[r_i][c_i] if (r_i < len(raw_rows) and c_i < len(raw_rows[r_i])) else ""
                        if not c_txt:
                            continue
                        ppr = tc.find(".//a:pPr", NS)
                        algn = ppr.get("algn") if ppr is not None else "l"
                        if c_i in numeric_cols:
                            if algn != "r":
                                errors.append(f"[V3_PPTX_TABLE_NUM_ALIGN] 第 {s_idx} 页纯数值列单元格未右对齐：{c_txt}")
                        else:
                            if algn == "r" and (CJK_CHAR_RE.search(c_txt) or not is_pure_numeric_cell(c_txt)):
                                errors.append(f"[V3_PPTX_TABLE_TEXT_MISALIGNED_RIGHT] 第 {s_idx} 页含中文/非纯数值单元格禁止右对齐：{c_txt}")

        # 扫描所有备注页（防泄露）
        for n_name in sorted(n for n in names if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml")):
            n_root = ET.fromstring(zf.read(n_name))
            n_txt = "".join(t.text or "" for t in n_root.findall(".//a:t", NS)).strip()
            if n_txt:
                all_texts.append(n_txt)

    # 核对规划要求的图片是否真实嵌入
    if isinstance(plan, dict):
        expected_imgs = sum(
            1
            for sl in (plan.get("slides") or [])
            for ref in (sl.get("imageRefs") or [])
            if isinstance(ref, dict) and ref.get("path") and Path(str(ref["path"])).is_file()
        )
        if expected_imgs > 0 and pic_count < expected_imgs:
            errors.append(f"[V3_PPTX_IMAGE_NOT_EMBEDDED] 规划含 {expected_imgs} 张实图，但 PPTX 仅嵌入 {pic_count} 张")

    # 对外受众零泄露检查
    if eff_aud in ("factory", "channel"):
        errors.extend(audit_external_disclosure(all_texts, eff_aud, forbidden_values=forbidden_values))

    return {
        "passed": len(errors) == 0,
        "pptxPath": str(p),
        "audience": eff_aud,
        "slideCount": len(slide_files),
        "embeddedMediaCount": len(embedded_media_files),
        "embeddedPicCount": pic_count,
        "nativeTableCount": table_count,
        "nativeTextBoxCount": text_box_count,
        "errors": errors,
        "warnings": warnings,
    }


def qa_v3_proposal_chapters(
    plan: dict,
    expected_skus: list[str],
    folder_drawing_skus: list[str] | set[str] | None = None,
    project_root: Path | None = None,
    pptx_path: Path | None = None,
    forbidden_values: list[str] | None = None,
) -> dict:
    """校验新规范 3.0 PPT 规划与实际生成文件：
    - scope='full'（默认）：固定七章顺序、同源 PPTX + PDF、禁长短版/阶段册/重复报告、每款业务目录有独立三维结构平面图、第五章展示代表性结构图、建议 8–12 页；
    - scope='stage'：仅校验委托的指定阶段章节、不强制七章、不强制 PDF、不反向触发其他阶段；
    - scope='cooperation'：仅校验合作报价方案与对外零泄露；
    - 传入 pptx_path 时，直接核验真实文件的图片嵌入、文字边界、可编辑性、黑白主题与对外字段零泄露。
    """
    errors: list[str] = []
    warnings: list[str] = []
    scope = str(plan.get("scope") or "full")
    chapters = plan.get("chapters") or []
    actual_codes = [str(c.get("code") or "") for c in chapters]
    if plan.get("extraEditions") or plan.get("duplicateReports"):
        errors.append("[V3_QA_EXTRA_EDITION_FORBIDDEN] 领导汇报禁止额外生成长版、短版及重复报告")

    pptx_check = None
    if pptx_path is not None:
        pptx_check = inspect_v3_pptx_file(
            pptx_path,
            plan,
            audience=plan.get("audience"),
            forbidden_values=forbidden_values or plan.get("forbiddenValues"),
        )
        errors.extend(pptx_check.get("errors") or [])
        warnings.extend(pptx_check.get("warnings") or [])

    if scope == "cooperation":
        if not str(plan.get("proposalPptx") or "").endswith(".pptx"):
            errors.append("[V3_QA_COOP_PPTX_MISSING] 合作方案须输出有效 .pptx 路径")
        return {
            "passed": len(errors) == 0,
            "scope": "cooperation",
            "audience": plan.get("audience", "internal"),
            "requireSameSourcePdf": False,
            "fullProposalTriggered": False,
            "errors": errors,
            "warnings": warnings,
            "pptxInspection": pptx_check,
        }

    if scope == "stage":
        req_stages = [str(s).strip().zfill(2) for s in (plan.get("stages") or actual_codes) if str(s).strip()]
        if not req_stages:
            errors.append("[V3_QA_STAGE_EMPTY] 单独阶段方案须显式声明 stages")
        elif actual_codes and actual_codes != req_stages:
            errors.append(f"[V3_QA_STAGES_MISMATCH] 单独阶段方案章节须匹配委托阶段 {req_stages}，当前：{actual_codes}")
        if not str(plan.get("proposalPptx") or "").endswith(".pptx"):
            errors.append("[V3_QA_STAGE_PPTX_MISSING] 单独阶段方案须输出有效 .pptx 路径")
        return {
            "passed": len(errors) == 0,
            "scope": "stage",
            "stages": req_stages,
            "audience": plan.get("audience", "internal"),
            "requireSameSourcePdf": False,
            "fullProposalTriggered": False,
            "errors": errors,
            "warnings": warnings,
            "chapters": actual_codes,
            "pptxInspection": pptx_check,
        }

    expected_codes = ["01", "02", "03", "04", "05", "06", "07"]
    if actual_codes != expected_codes:
        errors.append(f"[V3_QA_CHAPTERS_MISMATCH] 提案章节须为固定七章 {expected_codes}，当前：{actual_codes}")
    if plan.get("stageDecks"):
        errors.append("[V3_QA_EXTRA_EDITION_FORBIDDEN] 完整系列领导汇报禁止默认额外生成阶段册")
    ed = plan.get("edition")
    if isinstance(ed, str) and ed in ("short", "full") or (isinstance(ed, dict) and ed.get("edition") in ("short", "full")):
        errors.append("[V3_QA_LONG_SHORT_FORBIDDEN] 完整系列仅输出单份 PPTX 与同源 PDF，禁止拆分为长版/短版")
    ch_design = next((c for c in chapters if str(c.get("code")) == "04"), {})
    expected_set = set(expected_skus)
    missing_folder_skus: list[str] = []
    if project_root is not None:
        dirs_map = ch_design.get("engineeringDrawingDirs") or {}
        for sku in sorted(expected_set):
            rel = dirs_map.get(sku)
            dpath = (Path(project_root) / rel) if rel else None
            if not dpath or not dpath.is_dir() or not any(p.is_file() and p.stat().st_size > 0 for p in dpath.iterdir()):
                missing_folder_skus.append(sku)
    elif folder_drawing_skus is not None:
        missing_folder_skus = sorted(expected_set - set(folder_drawing_skus))
    elif isinstance(ch_design.get("engineeringDrawingDirs"), dict):
        missing_folder_skus = sorted(expected_set - set(ch_design["engineeringDrawingDirs"].keys()))
    if missing_folder_skus:
        errors.append(f"[V3_QA_FOLDER_DRAWING_MISSING] 每款业务目录 03-工程结构图/ 须有独立三维结构平面图，缺失：{', '.join(missing_folder_skus)}")
    rep_skus = list(
        ch_design.get("representativeDrawingSkus")
        or ch_design.get("engineeringDrawingSkus")
        or plan.get("chapter04RepresentativeDrawingSkus")
        or plan.get("chapter04DrawingSkus")
        or plan.get("chapter05RepresentativeDrawingSkus")
        or plan.get("chapter05DrawingSkus")
        or []
    )
    if not rep_skus:
        errors.append("[V3_QA_CH4_REPRESENTATIVE_DRAWING_MISSING] PPT 第四章（产品设计与三维建模）须至少展示 1 款代表性三维结构平面图")
    unknown_rep = sorted(set(rep_skus) - expected_set)
    if unknown_rep:
        errors.append(f"[V3_QA_CH4_UNKNOWN_SKU] PPT 第四章代表性结构图含未知款号：{', '.join(unknown_rep)}")
    if not str(plan.get("proposalPptx") or "").endswith(".pptx") or not str(plan.get("proposalPdf") or "").endswith(".pdf"):
        errors.append("[V3_QA_SAME_SOURCE_MISSING] 整体研发提案须同时输出同源 .pptx 与 .pdf")
    slide_cnt = plan.get("slideCount") if plan.get("slideCount") is not None else (len(plan["slides"]) if isinstance(plan.get("slides"), list) else None)
    if slide_cnt is not None and (int(slide_cnt) < 8 or int(slide_cnt) > 12):
        warnings.append(f"[V3_QA_SLIDE_RANGE_ADVISORY] 当前 {slide_cnt} 页，领导汇报建议 8–12 页（可按实际内容灵活调整）")
    return {
        "passed": len(errors) == 0,
        "scope": "full",
        "audience": plan.get("audience", "internal"),
        "requireSameSourcePdf": True,
        "errors": errors,
        "warnings": warnings,
        "chapters": actual_codes,
        "suggestedSlideRange": [8, 12],
        "representativeDrawingSkus": rep_skus,
        "missingFolderDrawingSkus": missing_folder_skus,
        "pptxInspection": pptx_check,
    }


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def _resolve_deck_type_for_qa(pptx_path: Path, plan: dict | None) -> str | None:
    aliases: dict[str, str] = {}
    fn_to_id: dict[str, str] = {}
    if BLUEPRINTS_PATH.is_file():
        try:
            bp = json.loads(BLUEPRINTS_PATH.read_text(encoding="utf-8"))
            aliases = dict(bp.get("legacyDeckAliases") or {})
            for d in bp.get("decks") or []:
                if isinstance(d, dict) and d.get("filename") and d.get("deckId"):
                    fn_to_id[str(d["filename"])] = str(d["deckId"])
            for lfn, mapped in (bp.get("legacyDeliverableSetMap") or {}).items():
                if isinstance(mapped, list) and len(mapped) == 1:
                    fn_to_id.setdefault(str(lfn), str(mapped[0]))
        except (OSError, ValueError):
            pass
    if isinstance(plan, dict):
        raw_dt = str(plan.get("deckType") or "").strip()
        if raw_dt:
            return aliases.get(raw_dt, raw_dt)
    return fn_to_id.get(pptx_path.name)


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


def _resolve_slide_copy_context(copy_context: str, plan: dict | None, slide_idx: int, slide_text: str) -> str:
    if copy_context != "auto":
        return copy_context
    if not plan:
        return "public_copy"
    raw_dt = str(plan.get("deckType") or "").strip()
    if raw_dt in ("market-research", "product-planning"):
        return "research"
    if raw_dt in ("product-design", "3d-prototyping", "design-3d-proposal"):
        return "internal_review"
    if raw_dt == "master-proposal":
        slides = plan.get("slides") or []
        plan_title = ""
        if 1 <= slide_idx <= len(slides) and isinstance(slides[slide_idx - 1], dict):
            plan_title = str(slides[slide_idx - 1].get("title") or "")
        if RESEARCH_SLIDE_HINT_RE.search(plan_title) or RESEARCH_SLIDE_HINT_RE.search(slide_text[:120]):
            return "research"
        return "public_copy"
    return "public_copy"


def _normalize_compliance_views(raw_text: str) -> tuple[str, str]:
    norm = ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", raw_text))
    compact = CJK_GAP_RE.sub("", norm)
    return norm, compact


def _is_meta_compliance_context(clause: str, start: int, end: int, exempt_cfg: dict) -> bool:
    before = clause[:start]
    after = clause[end:]
    pref_pat = exempt_cfg.get("metaCompliancePrefix", "")
    suff_pat = exempt_cfg.get("metaComplianceSuffix", "")
    if pref_pat and re.search(pref_pat, before):
        return True
    if suff_pat and re.search(suff_pat, after):
        return True
    return False


def _scan_placeholder_markers(
    raw_text: str,
    slide_no: int,
    is_draft_plan: bool,
    location_label: str = "",
) -> tuple[list[str], list[str]]:
    """P1-R04: NFKC-normalized placeholder, [UNKNOWN], unfilled state & formal forbidden marker scanner."""
    errs: list[str] = []
    warns: list[str] = []
    loc = f"（{location_label}）" if location_label else ""
    norm, _ = _normalize_compliance_views(raw_text)
    seen_hits: set[str] = set()

    for m in PLACEHOLDER_RE.finditer(norm):
        hit = m.group(0)
        hkey = hit.upper()
        if hkey in seen_hits:
            continue
        seen_hits.add(hkey)
        if is_draft_plan and DRAFT_TOLERATED_MARKER_RE.match(hit):
            warns.append(f"[DRAFT_UNKNOWN_MARKER_WARN] 第 {slide_no} 页{loc}草稿含未定标志：{hit}")
        else:
            errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未替换占位符/正式禁用标志：{hit}")

    stripped = norm.strip()
    if UNFILLED_STATE_FULL_RE.match(stripped):
        if is_draft_plan:
            warns.append(f"[DRAFT_UNFILLED_STATE_WARN] 第 {slide_no} 页{loc}草稿含未填状态：{stripped}")
        else:
            errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未填状态：{stripped}")
    else:
        m_kv = UNFILLED_STATE_KV_RE.search(norm)
        if m_kv:
            hit_kv = m_kv.group(0).strip()
            if is_draft_plan:
                warns.append(f"[DRAFT_UNFILLED_STATE_WARN] 第 {slide_no} 页{loc}草稿含未填键值：{hit_kv}")
            else:
                errs.append(f"[PLACEHOLDER_REMAINING] 第 {slide_no} 页{loc}残留未填状态：{hit_kv}")
    return errs, warns


def _scan_slide_compliance(
    full_text: str,
    slide_no: int,
    gates: dict,
    slide_ctx: str,
    location_label: str = "",
) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    loc = f"（{location_label}）" if location_label else ""
    exempt_cfg = gates.get("advertisingExemptionPatterns") or {}
    promo_pat = exempt_cfg.get("legitimatePromo", "")
    norm_text, compact_text = _normalize_compliance_views(full_text)

    for m_nu in NEED_UNLOCK_RE.finditer(norm_text):
        if slide_ctx == "public_copy":
            errs.append(f"[PUBLIC_COPY_UNRESOLVED_CLAIM] 第 {slide_no} 页{loc}对外宣发内容残留未解锁标签：{m_nu.group(0)}")
        else:
            warns.append(f"[INTERNAL_COPY_UNRESOLVED_CLAIM_WARN] 第 {slide_no} 页{loc}内部/调研页含待解锁标签：{m_nu.group(0)}")

    # P0-R13: Separate meta-warning and violation dedup sets; judge context per-clause/per-span FIRST!
    emitted_err_keys: set[tuple[str, str]] = set()
    emitted_meta_warn_keys: set[tuple[str, str]] = set()
    terms_sorted = sorted(gates.get("advertisingForbiddenTerms", []), key=len, reverse=True)
    patterns = gates.get("advertisingForbiddenPatterns", [])

    for view_text in (norm_text, compact_text):
        for clause in CLAUSE_SPLIT_RE.split(view_text):
            if not clause.strip():
                continue
            matched_term_spans: list[tuple[int, int]] = []
            for term in terms_sorted:
                t_norm = ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", term))
                for m in re.finditer(re.escape(t_norm), clause):
                    s_i, e_i = m.start(), m.end()
                    if any(ps <= s_i and e_i <= pe for ps, pe in matched_term_spans):
                        continue
                    matched_term_spans.append((s_i, e_i))
                    key = ("term", t_norm)
                    if _is_meta_compliance_context(clause, s_i, e_i, exempt_cfg):
                        if slide_ctx == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] 第 {slide_no} 页{loc}含元合规拒绝表述（字面「{t_norm}」），"
                                "未误杀但建议对外宣发页删去字面违禁词"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM] 第 {slide_no} 页{loc}命中广告法/珠宝合规违禁词：{t_norm}")

            for rule in patterns:
                if isinstance(rule, dict):
                    pat_str = str(rule.get("pattern", ""))
                    cat = str(rule.get("category", "pattern")).strip() or "pattern"
                    label = str(rule.get("label", "广告法高危句式"))
                else:
                    pat_str = str(rule)
                    cat = "pattern"
                    label = "广告法高危句式"
                if not pat_str:
                    continue
                for m in re.finditer(pat_str, clause):
                    matched_txt = m.group(0)
                    key = (f"pat:{cat}", matched_txt)
                    if promo_pat and "秒杀" in matched_txt and re.search(promo_pat, clause) and not re.search(
                        r"秒杀[^，。；\n]{0,6}(?:竞品|大牌|同行|友商|专柜|一线|老牌|其他品牌|传统品牌)", clause
                    ):
                        continue
                    if _is_meta_compliance_context(clause, m.start(), m.end(), exempt_cfg):
                        if slide_ctx == "public_copy" and key not in emitted_meta_warn_keys:
                            emitted_meta_warn_keys.add(key)
                            warns.append(
                                f"[AD_LAW_META_TERM_PUBLIC_WARN] 第 {slide_no} 页{loc}含元合规拒绝表述（字面「{matched_txt}」），"
                                "未误杀但建议对外宣发页规避字面风险"
                            )
                        continue
                    if key not in emitted_err_keys:
                        emitted_err_keys.add(key)
                        errs.append(f"[AD_LAW_FORBIDDEN_TERM:{cat}] 第 {slide_no} 页{loc}命中{label}：{matched_txt}")

    for pat_str in gates.get("aiTellPatterns", []):
        if re.search(pat_str, norm_text):
            warns.append(f"[AI_TELL_DETECTED] 第 {slide_no} 页{loc}疑似命中 AI 模板句式（{pat_str}）")
    return errs, warns


def _make_l1_result(
    errors: list[str],
    warnings: list[str],
    slide_count: int,
    copy_context: str,
    effective_contexts: dict[str, str],
    verified_checks: list[str],
    skipped_checks: list[str],
    pptx_sha256: str | None = None,
    deck_type: str | None = None,
    plan_path: Path | None = None,
    plan_sha256: str | None = None,
    plan_content_sha256: str | None = None,
) -> dict:
    return {
        "passed": len(errors) == 0,
        "pptxSha256": pptx_sha256,
        "deckType": deck_type,
        "planPath": str(plan_path) if plan_path else None,
        "planSha256": plan_sha256,
        "planContentSha256": plan_content_sha256,
        "slideCount": slide_count,
        "copyContextMode": copy_context,
        "slideCopyContexts": effective_contexts,
        "errorCount": len(errors),
        "warningCount": len(warnings),
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
        "errors": errors,
        "warnings": warnings,
    }


def _extract_txbody_text(tx_elem: ET.Element) -> str:
    return "\n".join(
        "".join(t.text or "" for t in p.findall(".//a:t", NS))
        for p in tx_elem.findall("a:p", NS)
    ).strip()


# Only signed, field-limited extracts are eligible. Never infer numbers from prose.
def chart_allowed(item, deck, audience):
    from datetime import date
    return (item.get("permission") == "extract" and item.get("fields") == ["label","values"]
            and "chart" in item.get("allowedPurposes", []) and deck in item.get("decks", [])
            and audience in item.get("audiences", []) and item.get("privateOriginal") is False
            and item.get("revoked") is False and date.fromisoformat(item["expires"]) >= date.today())


def chart_data(data):
    from datetime import date, timedelta
    from decimal import Decimal
    topic,rows = data["topic"],data["rows"]
    units = {"price":["元"],"weight":["克"],"gold":["元/克"],"cost":["元"],"position":["元","%"]}
    if set(data)!={"topic","rows","units","basis","asOf"} or not data["basis"] or data["units"]!=units[topic]:
        return None
    if date.fromisoformat(data["asOf"])!=date.today():
        raise ValueError("CHART_STALE")
    low,high = {"gold":(3,12),"cost":(1,7),"position":(3,8)}.get(topic,(5,7))
    if not low<=len(rows)<=high:
        return None
    labels = [r["label"] for r in rows]
    if len(set(labels))!=len(rows) or len({r["key"] for r in rows})!=len(rows):
        raise ValueError("CHART_DUPLICATE")
    count = len(rows[0]["values"])
    if count not in {"gold":(1,), "cost":(2,), "position":(2,)}.get(topic,(1,2)):
        return None
    numbers = []
    for r in rows:
        if (set(r)!=({"key","label","values","total"} if topic=="cost" else {"key","label","values"})
                or not re.fullmatch(r"[一-鿿A-Za-z0-9][一-鿿A-Za-z0-9-]{0,9}",r["label"])
                or re.search(r"最[佳好高]|第一|绝对|顶级|唯一|国家级|UNKNOWN|TBD",r["label"],re.I)
                or not r["key"] or len(r["values"])!=count or not isinstance(r["values"],list)
                or any(not isinstance(v,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?",v)
                       for v in r["values"])):
            return None
        vals = list(map(Decimal,r["values"]))
        if topic=="cost":
            if sum(vals)!=Decimal(r["total"]):
                raise ValueError("CHART_COST")
            if min(vals)<=0 or min(vals)*10<sum(vals):
                return None
        elif vals[0]<=0 or (topic=="position" and vals[1]>100) or (topic!="position" and vals!=sorted(vals)):
            return None
        numbers.append(vals)
    if topic=="gold":
        days = list(map(date.fromisoformat,labels))
        if days[-1]!=date.today() or any(b-a!=timedelta(days=1) for a,b in zip(days,days[1:])):
            return None
    if topic=="position":
        if any(len(set(axis))<2 for axis in zip(*numbers)):
            return None
        for i,(x,y) in enumerate(numbers):
            if any(abs(x-u)*6<max(v[0] for v in numbers) and abs(y-vv)*8<max(v[1] for v in numbers)
                   for u,vv in numbers[:i]):
                return None
    kind = {"gold":"line","cost":"stack","position":"xy"}.get(topic,
            "column" if len(rows)<=5 and max(map(len,labels))<=6 else "bar")
    return dict(data,kind=kind,box=[.75,1.78,11.83,4.78],style="swiss",
                series={"gold":["金价"],"cost":["成本","毛利额"],"position":labels}.get(topic,
                        ["下限","上限"] if count==2 else ["实测"]))


def chart_json(path):
    def unique(items):
        if len(dict(items))!=len(items):
            raise ValueError("CHART_DUPLICATE")
        return dict(items)
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def chart_sources(root, scope, deck):
    if not any(x.get("purpose")=="chart" and deck in x.get("decks",[]) for x in scope["inputs"]):
        return []
    audience, = {x["audience"] for x in scope["deliverables"] if x.get("deck")==deck}
    found = {}
    for item in scope["inputs"]:
        if item.get("purpose")!="chart" or deck not in item.get("decks",[]) or item.get("permission")!="extract":
            continue
        if item.get("revision")!=scope["revision"] or not item.get("approvedBy") or not item.get("reviewer"):
            raise ValueError("CHART_REVISION")
        parent = item
        seen = set()
        while True:
            path = root/parent["path"]
            if (not chart_allowed(parent,deck,audience) or parent["sha256"] in seen
                    or path.resolve()!=path or root not in path.parents or path.stat().st_nlink!=1
                    or hashlib.sha256(path.read_bytes()).hexdigest()!=parent["sha256"]):
                raise ValueError("CHART_RIGHTS")
            seen.add(parent["sha256"])
            if not parent.get("derived"):
                break
            parent, = [x for x in scope["inputs"] if x["sha256"]==parent["parentHash"]]
        data = chart_json(root/item["path"])
        topic = data["topic"]
        stage = "02" if topic=="cost" else "01"
        if deck not in (stage,"06") or stage not in scope["modules"] or topic in found:
            raise ValueError("CHART_SCOPE")
        spec = chart_data(data)
        if spec:
            gates = [g for g in scope["gates"] if g["stage"]==stage]
            if not gates or any(g["status"]!="PASS" or g["revision"]!=scope["revision"]
                    or g["scopeHash"]!=scope["approval"]["scopeHash"] or g["author"]==g["reviewer"]
                    or item["sha256"] not in g.get("chartHashes",[]) for g in gates):
                raise ValueError("CHART_EVIDENCE")
            if topic=="cost" and [r["key"] for r in spec["rows"]]!=scope["skuIds"]:
                raise ValueError("CHART_SKU")
            if topic=="cost":
                import subprocess,sys
                from decimal import Decimal
                base=scope["scenarioSources"]["1"]
                budget=root/base["path"]
                if budget.resolve()!=budget or root not in budget.parents or hashlib.sha256(budget.read_bytes()).hexdigest()!=base["sha256"]:
                    raise ValueError("CHART_BOM_SOURCE")
                run=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_weight_bom.py"),
                                    "--input",str(budget),"--json"],capture_output=True)
                bom=json.loads(run.stdout,parse_float=Decimal)
                if run.returncode or not bom["passed"] or bom["bomSourceSha256"]!=base["sha256"]:
                    raise ValueError("CHART_BOM")
                for result,row in zip(bom["results"],spec["rows"],strict=True):
                    actual=result["bom"]
                    if (row["key"]!=result["skuCode"] or actual["pricingMode"]!="fixed_price"
                            or Decimal(row["total"])!=actual["retailPrice"]
                            or Decimal(row["values"][0])!=actual["bomTotal"]):
                        raise ValueError("CHART_COST_DRIFT")
            if topic=="gold" and any(g["quotes"]["raw"]["tradeDate"]!=spec["rows"][-1]["label"]
                    or g["quotes"]["raw"]["sampledOn"]!=data["asOf"]
                    or str(g["quotes"]["raw"]["value"])!=spec["rows"][-1]["values"][0] for g in gates):
                raise ValueError("CHART_QUOTE_DRIFT")
            if topic in ("price","weight"):
                for gate in gates:
                    by_id={c["id"]:c[topic] for c in gate["competitors"]}
                    if by_id!={r["key"]:r["values"] for r in spec["rows"]}:
                        raise ValueError("CHART_COMPETITOR")
            found[topic]=dict(spec,deck=deck,source=item["id"],digest=item["sha256"],audience=audience,
                              revision=scope["revision"])
    return [found[k] for k in ("price","weight","cost","gold","position") if k in found]


def chart_parts(spec):
    """Deterministic five-part workbook and explicit DrawingML. No workbook metadata."""
    import io, zipfile
    from xml.sax.saxutils import escape
    rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg="http://schemas.openxmlformats.org/package/2006/relationships"
    sheet="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    drawing="http://schemas.openxmlformats.org/drawingml/2006/"
    kind, rows = spec["kind"],spec["rows"]
    xy, stack, line = kind=="xy",kind=="stack",kind=="line"
    cells = {}
    def ref(col, start, values, numeric=False):
        letter=chr(65+col)
        formula=f"Sheet1!${letter}${start}"
        if len(values)>1:
            formula+=f":${letter}${start+len(values)-1}"
        t="num" if numeric else "str"
        cache="<c:formatCode>General</c:formatCode>" if numeric else ""
        cache+=f'<c:ptCount val="{len(values)}"/>'
        for i,value in enumerate(values):
            v=escape(value)
            address=f"{letter}{start+i}"
            cells[start+i,col]=(f'<c r="{address}" t="n"><v>{v}</v></c>' if numeric else
                                f'<c r="{address}" t="inlineStr"><is><t>{v}</t></is></c>')
            cache+=f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>'
        return f"<c:{t}Ref><c:f>{formula}</c:f><c:{t}Cache>{cache}</c:{t}Cache></c:{t}Ref>"

    def fill(color):
        return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    def font(size,color="181818"):
        return (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{size}">{fill(color)}'
                '<a:latin typeface="Helvetica Neue"/><a:ea typeface="PingFang SC"/></a:defRPr></a:pPr></a:p></c:txPr>')
    tag="scatterChart" if xy else "lineChart" if line else "barChart"
    setup=('<c:scatterStyle val="marker"/>' if xy else '<c:grouping val="standard"/>' if line else
           f'<c:barDir val="{"bar" if kind=="bar" else "col"}"/><c:grouping val="{"stacked" if stack else "clustered"}"/>')
    series=""
    for i,name in enumerate(spec["series"]):
        col=2*i+1 if xy else i+1
        color=("0C0C0C","666666")[i%2]
        series+=f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx>{ref(col,1,[name])}</c:tx>'
        if line or xy:
            stroke="<a:noFill/>" if xy else fill(color)
            series+=f'<c:spPr><a:ln w="19050">{stroke}</a:ln></c:spPr><c:marker><c:symbol val="circle"/><c:size val="5"/><c:spPr>{fill(color)}<a:ln>{fill(color)}</a:ln></c:spPr></c:marker>'
        else:
            body=fill("FFFFFF" if i and not stack else color)
            series+=f'<c:spPr>{body}<a:ln w="12700">{fill(color)}</a:ln></c:spPr>'
        if xy:
            x,y=rows[i]["values"]
            series+=f'<c:xVal>{ref(col-1,2,[x],True)}</c:xVal><c:yVal>{ref(col,2,[y],True)}</c:yVal>'
        else:
            series+=f'<c:cat>{ref(0,2,[r["label"] for r in rows])}</c:cat><c:val>{ref(col,2,[r["values"][i] for r in rows],True)}</c:val>'
        if line or xy:
            series+='<c:smooth val="0"/>'
        series+="</c:ser>"
    pos="ctr" if stack else "t" if line or xy else "outEnd"
    labels=(f'<c:dLbls>{font(1100,"FFFFFF" if stack else "181818")}<c:dLblPos val="{pos}"/>'
            f'<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="{int(xy)}"/></c:dLbls>')
    gap="" if line or xy else f'<c:gapWidth val="90"/><c:overlap val="{100 if stack else 0}"/>'
    axes=""
    for i in range(2):
        axis="valAx" if i or xy else "catAx"
        side=("lb" if kind=="bar" else "bl")[i]
        scale='<c:min val="0"/>' if axis=="valAx" else ""
        axes+=(f'<c:{axis}><c:axId val="{i+1}"/><c:scaling><c:orientation val="minMax"/>{scale}</c:scaling>'
               f'<c:delete val="0"/><c:axPos val="{side}"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
               f'<c:tickLblPos val="nextTo"/><c:spPr><a:ln w="6350">{fill("666666")}</a:ln></c:spPr>'
               f'{font(1050)}<c:crossAx val="{2-i}"/><c:crosses val="autoZero"/></c:{axis}>')
    legend="" if xy or len(spec["series"])==1 else f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>{font(1100)}</c:legend>'
    xml=(f'<c:chartSpace xmlns:c="{drawing}chart" xmlns:a="{drawing}main" xmlns:r="{rel}"><c:chart><c:autoTitleDeleted val="1"/>'
         f'<c:plotArea><c:layout/><c:{tag}>{setup}<c:varyColors val="0"/>{series}{labels}{gap}<c:axId val="1"/><c:axId val="2"/></c:{tag}>'
         f'{axes}</c:plotArea>{legend}<c:plotVisOnly val="1"/></c:chart><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
         '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>')
    body="".join(f'<row r="{i}">'+''.join(cells[k] for k in sorted(cells) if k[0]==i)+'</row>' for i in sorted({k[0] for k in cells}))
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as book:
        def put(path,text):
            book.writestr(zipfile.ZipInfo(path),text.encode())
        put("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        for path,role,target in (("_rels/.rels","officeDocument","xl/workbook.xml"),("xl/_rels/workbook.xml.rels","worksheet","worksheets/sheet1.xml")):
            put(path,f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/{role}" Target="{target}"/></Relationships>')
        put("xl/workbook.xml",f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        put("xl/worksheets/sheet1.xml",f'<worksheet xmlns="{sheet}"><sheetData>{body}</sheetData></worksheet>')
    return xml.encode(), stream.getvalue()


def check_chart_parts(spec,xml,book):
    # Positive byte allowlist includes references, caches, workbook headers and ZIP trailer.
    expected,workbook=chart_parts(spec)
    header=b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
    if xml not in (expected,header+expected) or book!=workbook or len(book)>262144:
        raise ValueError("CHART_PAYLOAD")


def verify_editorial_charts(z, plan, root, pages, audience):
    """Only a locked, independently rebuilt 06 edition can use the M09 shape grammar."""
    from v2 import editorial
    if ("edition" not in plan and not any("editorial" in page for _,page in pages)
            and not (plan["deckType"]=="master-proposal" and (root/editorial.TRUTH).exists())):
        return {}
    def require(ok):
        if not ok:
            raise ValueError("CHART_BINDING")
    brief=root/"COLLECTION_BRIEF.md"
    require(plan["deckType"]=="master-proposal" and plan["sourceBrief"]==str(brief)
            and plan["mode"] in ("draft","final") and "edition" in plan)
    # A review draft cannot claim a final signature. Check its real inputs and
    # embedded pictures too; backfill.recheck alone deliberately skips draft slots.
    backfill.recheck(plan,project=root,audience=audience)
    inventory,files=backfill.contract(root,"06",plan["sourceSkuOrder"],audience=audience)
    require(inventory==plan["backfill"] and all(
        plan["inputHashes"].get(str(f))==hashlib.sha256(f.read_bytes()).hexdigest() for f in [brief,*files]))
    # Recompile both editions from live truth, claims, tokens and chart evidence,
    # then match the binding, exact slide list, canvas, fonts, ink and geometry.
    editorial.verify_plan(plan,root,z)
    slots={item["asset"]:item for item in inventory["slots"]}
    placed=set()
    for n,slide in enumerate(plan["slides"],1):
        for index,ref in enumerate(slide["imageRefs"]):
            slot=slots[ref["sourceId"]]
            require(ref==backfill.ref(root,slot) and slot["asset"] not in placed)
            placed.add(slot["asset"])
            require(plan["assetHashes"].get(ref["path"])==slot["sha256"])
            backfill.verify_page(z,n,index,slot)
    require(placed==slots.keys())
    spacing={}
    for n,page in pages:
        require(page["editorial"]["master"]=="M09")
        doc=ET.fromstring(z.read(f"ppt/slides/slide{n}.xml"))
        require(len(doc.findall("p:cSld",NS))==len(doc.findall(".//p:spTree",NS))==1)
        tree=doc.find("p:cSld/p:spTree",NS)
        require([node.tag for node in tree]==[backfill.P+t for t in ("nvGrpSpPr","grpSpPr","sp","graphicFrame")])
        title=tree[2]
        require(not len(tree[1]) and len(doc.findall(".//p:sp",NS))==1
                and title.find("p:nvSpPr/p:cNvSpPr",NS).get("txBox")=="1"
                and [t.text for t in doc.findall(".//a:t",NS)]==[page["title"]])
        body=title.find("p:txBody/a:bodyPr",NS)
        require(body.attrib==dict(wrap="square",lIns="0",rIns="0",tIns="0",bIns="0",anchor="t"))
        require([node.tag for node in title.find("p:spPr",NS)]==
                [backfill.A+t for t in ("xfrm","prstGeom","noFill")])
        tx=title.find("p:txBody",NS)
        require([el.tag for el in tx.iter()]==[backfill.P+"txBody"]+[backfill.A+t for t in
                ("bodyPr","noAutofit","lstStyle","p","pPr","lnSpc","spcPts","spcBef","spcPts","spcAft","spcPts",
                 "r","rPr","solidFill","srgbClr","latin","ea","t")])
        box=page["editorial"]["boxes"][0]
        style=editorial.tokens()["typography"]["styles"][box["style"]]
        xf=title.find("p:spPr/a:xfrm",NS)
        require([el.tag for el in xf]==[backfill.A+"off",backfill.A+"ext"]
                and [int(xf[k].get(a)) for k,a in ((0,"x"),(0,"y"),(1,"cx"),(1,"cy"))]
                    ==[v*6350 for v in box["box"]])
        require([e.tag for e in title]==[backfill.P+t for t in ("nvSpPr","spPr","txBody")]
                and title.find("p:spPr/a:prstGeom",NS).get("prst")=="rect"
                and tx.find("a:p/a:r/a:t",NS).text==box["text"])
        paragraph=tx.find("a:p/a:pPr",NS)
        require(style["pt"]*style["lineRatio"]==style["linePt"] and box["box"][3]==style["linePt"]*2
                and paragraph.attrib=={"algn":"l"} and not body.find("a:noAutofit",NS).attrib
                and [node.tag for node in paragraph]==[backfill.A+k for k in ("lnSpc","spcBef","spcAft")]
                and all(not node.attrib and len(node)==1 and node[0].tag==backfill.A+"spcPts"
                        and node[0].attrib=={"val":str(value)}
                        for node,value in zip(paragraph,(style["linePt"]*100,0,0)))
                and tx.find(".//a:rPr",NS).attrib==dict(sz=str(style["pt"]*100),b="0",spc="0"))
        color=title.find("p:txBody/a:p/a:r/a:rPr/a:solidFill/a:srgbClr",NS)
        require(not len(color) and not any(e.tag.startswith(backfill.A+"alpha") for e in doc.iter()))
        require(not any(doc.findall(".//"+tag,NS) for tag in
                        ("p:cxnSp","p:contentPart","p:timing","a:blip","a:fld","a:br","a:hyperlink")))
        # Only this verified page has a single, zero-inset title. Use its actual
        # OOXML line spacing, after matching it to the recompiled layout above.
        spacing[f"ppt/slides/slide{n}.xml"]=int(paragraph[0][0].get("val"))/(style["pt"]*100)
    return spacing


def audit_charts(z, plan_path, project=None, audience=None, *, title_spacing=None):
    from pathlib import PurePosixPath
    ns=dict(a="http://schemas.openxmlformats.org/drawingml/2006/main",
            p="http://schemas.openxmlformats.org/presentationml/2006/main",
            c="http://schemas.openxmlformats.org/drawingml/2006/chart",
            r="http://schemas.openxmlformats.org/officeDocument/2006/relationships")
    def require(ok):
        if not ok:
            raise ValueError("CHART_BINDING")
    def rid(node):
        return node.attrib["{"+ns["r"]+"}id"]
    def read(path):
        raw=z.read(path)
        require(b"<!" not in raw and b"\x00" not in raw)
        return ET.fromstring(raw)
    names=z.namelist()
    plan=chart_json(plan_path) if plan_path else {}
    pages=[(i,x) for i,x in enumerate(plan.get("slides",[]),1) if "chartSpec" in x]
    members={n for n in names if n.lower().startswith(("ppt/charts/","ppt/embeddings/"))}
    if not members and not pages:
        return set()
    require(pages and len(names)==len(set(n.casefold() for n in names)) and len(names)<=10000
            and sum(i.file_size for i in z.infolist())<=500000000)
    for info in z.infolist():
        require(info.file_size<=100000000 and not info.extra and not info.comment and not info.flag_bits&1
                and info.filename==str(PurePosixPath(info.filename)) and not re.search(r"[%\\:]|^/|\.\.",info.filename))
    root=plan_path.resolve().parents[1]
    require(project is None or project==root)
    control=root/"_archive_and_scripts/control/project-scope.json"
    require(control.resolve()==control and plan["inputHashes"][str(control)]==hashlib.sha256(control.read_bytes()).hexdigest())
    scope=chart_json(control)
    gate=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_gate_check.py"),
                         "--scope-root",str(root),"--json"],capture_output=True)
    require(gate.returncode==0 and json.loads(gate.stdout)["passed"])
    require(plan["previewLockGate"].get("lockFileName","style-preview.lock.json")=="style-preview.lock.json")
    lock=chart_json(plan_path.parent/"style-preview.lock.json")
    from datetime import date
    require(date.fromisoformat(lock["approvedDate"])<=date.today())
    if plan["mode"]=="final":
        require(not lock.get("synthetic") and not lock["approvedBy"].startswith("TEST-"))
    deck={"master-proposal":"06","market-research":"01","product-planning":"02"}[plan["deckType"]]
    specs=chart_sources(root,scope,deck)
    require(len(pages)==len(specs))
    for spec in specs:
        item,=[x for x in scope["inputs"] if x["id"]==spec["source"]]
        require(plan["inputHashes"][str(root/item["path"])]==spec["digest"]
                and (audience is None or spec["audience"]==audience))
    result=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_pptx_build.py"),
                           "--plan",str(plan_path),"--verify-lock-only","--json"],capture_output=True)
    require(result.returncode==0 and json.loads(result.stdout)["passed"])
    try:
        editorial_charts=verify_editorial_charts(z,plan,root,pages,audience)
    except (ValueError,KeyError,IndexError,AttributeError,TypeError,ArithmeticError,OSError) as exc:
        raise ValueError("CHART_BINDING") from exc
    ct=read("[Content_Types].xml")
    types={x.get("PartName",x.get("Extension")):x.get("ContentType") for x in ct}
    require(len(types)==len(ct) and types["xlsx"]=="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    def rels(path):
        nodes=read(path)
        links={x.attrib["Id"]:(x.attrib["Type"],x.attrib["Target"]) for x in nodes}
        require(len(links)==len(nodes) and all(set(x.attrib)=={"Id","Type","Target"} for x in nodes))
        return links
    order=read("ppt/presentation.xml").findall("p:sldIdLst/p:sldId",ns)
    links=rels("ppt/_rels/presentation.xml.rels")
    require(len(order)==len(plan["slides"]) and all(links[rid(x)]==(ns["r"]+"/slide",f"slides/slide{i}.xml")
                                                 for i,x in enumerate(order,1)))
    allowed=set()
    used=set()
    edges=set()
    for n,(i,page) in enumerate(pages,1):
        spec=page["chartSpec"]
        require(page["title"]=={"price":"竞品价格（元）","weight":"竞品克重（克）","cost":"成本与毛利额（元）",
                                 "gold":"金价走势（元/克）","position":"单价（元）与客群渗透率（%）"}[spec["topic"]])
        require(spec in specs and spec["topic"] not in used and page["slideNo"]==i and page["layoutType"]=="native_chart")
        used.add(spec["topic"])
        slide=read(f"ppt/slides/slide{i}.xml")
        require(page["title"] in [x.text for x in slide.findall(".//a:t",ns)])
        require(not any(e.get("hidden") in ("1","true") or e.get("show")=="0" for e in slide.iter()))
        frame,=slide.findall(".//p:graphicFrame",ns)
        data=frame.find("a:graphic/a:graphicData",ns)
        require(len(data)==1 and data.get("uri")==ns["c"] and data[0].tag=="{"+ns["c"]+"}chart")
        xfrm=frame.find("p:xfrm",ns)
        require(not xfrm.attrib and [int(xfrm[k].attrib[v]) for k,v in ((0,"x"),(0,"y"),(1,"cx"),(1,"cy"))]
                ==[int(v*914400) for v in spec["box"]])
        require(not slide.findall(".//p:pic",ns) and not slide.findall(".//p:grpSp",ns))
        if not editorial_charts:
            require(len(slide.findall(".//p:sp",ns))==3)
        for shape in slide.findall(".//p:sp",ns):
            off=shape.find("p:spPr/a:xfrm/a:off",ns)
            ext=shape.find("p:spPr/a:xfrm/a:ext",ns)
            require(int(off.get("y"))>=6.56*914400 or int(off.get("y"))+int(ext.get("cy"))<=1.78*914400)
        chart=f"ppt/charts/chart{n}.xml"
        book=f"ppt/embeddings/Microsoft_Excel_Sheet{n}.xlsx"
        cr=f"ppt/charts/_rels/chart{n}.xml.rels"
        sr=f"ppt/slides/_rels/slide{i}.xml.rels"
        require(rels(sr)[rid(data[0])]==(ns["r"]+"/chart","../charts/chart%d.xml"%n))
        require(rels(cr)=={"rId1":(ns["r"]+"/package","../embeddings/Microsoft_Excel_Sheet%d.xlsx"%n)})
        require(types["/"+chart]=="application/vnd.openxmlformats-officedocument.drawingml.chart+xml" and "/"+book not in types)
        edges.update(((sr,rid(data[0])),(cr,"rId1")))
        check_chart_parts(spec,z.read(chart),z.read(book))
        allowed.update((chart,book,cr))
    require(allowed==members)
    # Reject trailing data and local-header gaps, including hidden extra records.
    import struct
    fp=z.fp
    fp.seek(-22,2)
    require(fp.read(4)==b"PK\x05\x06" and not z.comment)
    offset=0
    for info in sorted(z.infolist(),key=lambda x:x.header_offset):
        require(info.header_offset==offset and not info.flag_bits&8 and info.compress_type in (0,8))
        fp.seek(offset)
        head=fp.read(30)
        size,extra=struct.unpack_from("<HH",head,26)
        require(not extra and fp.read(size)==info.filename.encode() and head[:4]==b"PK\x03\x04"
                and struct.unpack_from("<III",head,14)==(info.CRC,info.compress_size,info.file_size))
        offset=fp.tell()+info.compress_size
    require(offset==z.start_dir)
    for name in names:
        if name.endswith(".rels"):
            for link in read(name):
                if re.search(r"charts/|embeddings/|\.xlsx",link.get("Target",""),re.I) or link.get("Type","").endswith(("/package","/chart")):
                    require((name,link.get("Id")) in edges)
        if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
            require(len(read(name).findall(".//c:chart",ns))==int(any(name==f"ppt/slides/slide{i}.xml" for i,_ in pages)))
    if title_spacing is not None:
        title_spacing.update(editorial_charts)
    return {n for n in allowed if n.endswith(".xlsx")}


def audit_package_members(zf, plan_path=None):
    seen = set()
    if len(zf.infolist()) > 10000 or sum(x.file_size for x in zf.infolist()) > 500000000:
        raise ValueError("PACKAGE_SIZE")
    title_spacing={}
    approved_books=audit_charts(zf,plan_path,title_spacing=title_spacing)
    for item in zf.infolist():
        name = item.filename
        if name in seen or name.startswith("/") or ".." in name.split("/") or chr(92) in name:
            raise ValueError("DUPLICATE_OR_UNSAFE_MEMBER")
        seen.add(name)
        if item.comment or zf.comment or name.startswith(("customXml/","ppt/comments/","ppt/tags/","ppt/oleObjects/")):
            raise ValueError("PRIVATE_METADATA")
        if name in approved_books:
            continue
        if item.flag_bits & 1 or item.file_size > 100000000 or name.startswith(("ppt/embeddings/","ppt/activeX/")):
            raise ValueError("NESTED_MEDIA")
        raw = zf.read(item)
        if raw.startswith((b"PK\x03\x04",b"%PDF",b"BLENDER")) or name.endswith((".bin",".xls",".xlsx")):
            raise ValueError("NESTED_MEDIA")
        if name.startswith("ppt/media/"):
            if not raw.startswith(b"\x89PNG\r\n\x1a\n") or not name.lower().endswith(".png"):
                raise ValueError("UNVERIFIED_MEDIA")
            idx = 8
            while idx < len(raw):
                if idx+12>len(raw) or raw[idx+4:idx+8] not in (b"IHDR",b"PLTE",b"IDAT",b"IEND",b"pHYs",b"sRGB",b"gAMA",b"cHRM",b"tRNS"):
                    raise ValueError("MEDIA_METADATA")
                idx += 12+int.from_bytes(raw[idx:idx+4],"big")
            if idx != len(raw) or raw[-8:-4]!=b"IEND":
                raise ValueError("MEDIA_TRAILER")
        elif not name.endswith((".xml",".rels","/")):
            raise ValueError("UNVERIFIED_PART")
        if name.endswith(".rels"):
            for rel in ET.fromstring(raw):
                if rel.get("TargetMode") == "External" or re.match(r"(?i)([a-z]+:|//)",rel.get("Target","")):
                    raise ValueError("EXTERNAL_RELATION")
        if name.endswith(".xml"):
            node = ET.fromstring(raw)
            if node.get("show","1").lower() in ("false","0","off") or any(
                    re.search(r"(?i)data:[^,]{0,100};base64,|[a-z0-9+/]{1024,}|00-reference-readonly|/Users/",v)
                    for e in node.iter() for v in [e.text or "",*e.attrib.values()]):
                raise ValueError("PRIVATE_PRESENTATION_DATA")
        if name.endswith(".xml") and (b' show="0"' in raw or b"/Users/" in raw or b"_archive_and_scripts/control/" in raw):
            raise ValueError("PRIVATE_PRESENTATION_DATA")
    return title_spacing


def run_l1_static_qa(pptx_path: Path, plan_path: Path | None, copy_context: str = "auto") -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    verified_layouts = None
    plan: dict | None = None
    plan_sha256: str | None = None
    plan_content_sha256: str | None = None
    if plan_path and plan_path.is_file():
        plan_bytes = plan_path.read_bytes()
        plan_sha256 = hashlib.sha256(plan_bytes).hexdigest()
        plan = json.loads(plan_bytes.decode("utf-8"))
        if isinstance(plan, dict):
            raw_pc = str(plan.get("planContentSha256") or "").strip().lower()
            plan_content_sha256 = raw_pc or None
    deck_type = _resolve_deck_type_for_qa(pptx_path, plan)

    if not pptx_path.is_file():
        return _make_l1_result(
            [f"[PPTX_MISSING] 文件不存在：{pptx_path}"],
            [],
            0,
            copy_context,
            {},
            [],
            ["l1_ooxml_static_qa"],
            pptx_sha256=None,
            deck_type=deck_type,
            plan_path=plan_path,
            plan_sha256=plan_sha256,
            plan_content_sha256=plan_content_sha256,
        )

    import io
    raw_pptx_bytes = pptx_path.read_bytes()
    pptx_sha256 = hashlib.sha256(raw_pptx_bytes).hexdigest()
    gates = json.loads(GATES_PATH.read_text(encoding="utf-8"))
    presets = load_presets()
    dlim = presets.get("densityLimits") or {}
    geom = presets.get("layoutGeometry") or {}
    max_tbl_cols = int(dlim.get("maxTableCols", 8))
    max_tbl_rows = int(dlim.get("maxTableRows", 7))
    slack = float(geom.get("textOverflowSlackRatio", 1.12))

    allowed_hex: set[str] | None = None
    if plan and isinstance(plan.get("style", {}).get("palette"), dict):
        palette = plan["style"]["palette"]
        if "edition" in plan:
            from v2.editorial import palette as editorial_palette,tokens
            name=plan.get("slides",[{}])[0].get("editorial",{}).get("skin")
            palette=editorial_palette(name) if name in tokens()["colors"]["skins"] else {}
        elif plan["style"].get("layoutStyle", {}).get("presentation") == "swiss":
            from v2.editorial import palette as editorial_palette,tokens
            palette = editorial_palette(tokens()["colors"]["defaultSkin"])
        if plan["style"]["palette"]!=palette:
            errors.append("[PALETTE_DRIFT] 演示色板与制稿单不符")
        allowed_hex = {v.lstrip("#").upper() for v in palette.values()} | {"FFFFFF", "000000"}

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_pptx_bytes), "r")
    except (zipfile.BadZipFile, OSError):
        return _make_l1_result(
            ["[PPTX_CORRUPT] 非合法 OOXML ZIP 文件"],
            [],
            0,
            copy_context,
            {},
            [],
            ["l1_ooxml_static_qa"],
            pptx_sha256=pptx_sha256,
            deck_type=deck_type,
            plan_path=plan_path,
            plan_sha256=plan_sha256,
            plan_content_sha256=plan_content_sha256,
        )

    effective_contexts: dict[str, str] = {}
    verified_checks = [
        "ooxml_zip_integrity",
        "ooxml_content_types_and_rels",
        "shape_text_compliance_and_overflow",
        "native_table_compliance_and_density",
        "image_rels_and_aspect_ratio",
    ]
    with zf:
        names = set(zf.namelist())
        try:
            title_spacing = audit_package_members(zf,plan_path)
            if plan and (plan.get("mode")=="final" or plan.get("buildState") or plan.get("sourceBrief") or plan.get("backfill")):
                try:
                    backfill.recheck(plan,zf)
                    if plan.get("mode")=="final":
                        from jewelry_pptx_build import verify_preview_lock
                        lock=verify_preview_lock(plan,plan_path)
                        if not lock["passed"]:
                            raise ValueError(str(lock["errors"]))
                        verified_checks.append("XDECK-01")
                except (KeyError,ValueError,OSError,TypeError,AttributeError,ArithmeticError,IndexError) as exc:
                    errors.append("[XDECK-01] "+str(exc))
        except (ValueError,ET.ParseError,zipfile.BadZipFile,RuntimeError,KeyError,OSError,TypeError,AttributeError,IndexError,ArithmeticError) as exc:
            errors.append(f"[PACKAGE_POLICY] {exc}")
            return _make_l1_result(errors,warnings,0,copy_context,{},[],["l1_ooxml_static_qa"],pptx_sha256=pptx_sha256,deck_type=deck_type,plan_path=plan_path,plan_sha256=plan_sha256,plan_content_sha256=plan_content_sha256)

        # 0. Package-level OOXML structure verification
        if "[Content_Types].xml" not in names:
            errors.append("[OOXML_CONTENT_TYPES_MISSING] 缺少 [Content_Types].xml")
        else:
            try:
                ET.fromstring(zf.read("[Content_Types].xml"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_CONTENT_TYPES_INVALID] [Content_Types].xml XML 解析失败：{exc}")

        if "_rels/.rels" not in names:
            errors.append("[OOXML_PACKAGE_RELS_MISSING] 缺少 _rels/.rels")
        else:
            try:
                ET.fromstring(zf.read("_rels/.rels"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_PACKAGE_RELS_INVALID] _rels/.rels XML 解析失败：{exc}")

        pres_root = None
        if "ppt/presentation.xml" not in names:
            errors.append("[OOXML_INVALID] 缺少 ppt/presentation.xml")
        else:
            try:
                pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            except ET.ParseError as exc:
                errors.append(f"[OOXML_INVALID] ppt/presentation.xml 解析失败：{exc}")

        pres_rels_map: dict[str, str] = {}
        if "ppt/_rels/presentation.xml.rels" not in names:
            errors.append("[OOXML_PRES_RELS_MISSING] 缺少 ppt/_rels/presentation.xml.rels")
        else:
            try:
                pr_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
                for rel in pr_root.findall("rel:Relationship", NS):
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "")
                    if rid and tgt:
                        pres_rels_map[rid] = tgt
            except ET.ParseError as exc:
                errors.append(f"[OOXML_PRES_RELS_INVALID] ppt/_rels/presentation.xml.rels 解析失败：{exc}")

        if pres_root is not None and pres_rels_map:
            for sld_id in pres_root.findall(".//p:sldId", NS):
                rid = sld_id.attrib.get(f"{{{NS['r']}}}id", "")
                if not rid or rid not in pres_rels_map:
                    errors.append(f"[OOXML_SLIDE_REL_BROKEN] presentation.xml 中 p:sldId 引用 {rid or 'EMPTY'} 缺失关系映射")
                else:
                    tgt = pres_rels_map[rid].lstrip("/")
                    if not tgt.startswith("ppt/"):
                        tgt = f"ppt/{tgt}"
                    if tgt not in names:
                        errors.append(f"[OOXML_SLIDE_TARGET_MISSING] presentation.xml 指向不存在的幻灯片：{tgt}")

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

        plan_slides = (plan.get("slides") or []) if isinstance(plan, dict) else []
        plan_is_final = bool(isinstance(plan, dict) and plan.get("mode") == "final")
        plan_is_draft = bool(isinstance(plan, dict) and plan.get("mode") == "draft")

        used_media = set()
        for s_idx, s_name in enumerate(slide_entries, 1):
            try:
                root = ET.fromstring(zf.read(s_name))
            except ET.ParseError as exc:
                errors.append(f"[SLIDE_XML_INVALID] 第 {s_idx} 页 XML 解析失败：{exc}")
                continue

            rels_name = f"ppt/slides/_rels/{Path(s_name).name}.rels"
            rel_map: dict[str, str] = {}
            image_ids = set()
            if rels_name in names:
                try:
                    rel_root = ET.fromstring(zf.read(rels_name))
                    for rel in rel_root.findall("rel:Relationship", NS):
                        rid = rel.attrib.get("Id", "")
                        tgt = rel.attrib.get("Target", "")
                        if rid and tgt:
                            if rid in rel_map:
                                errors.append(f"[IMAGE_REL_DUPLICATE] {rid}")
                            if rel.get("Type","").endswith("/image") and rel.get("TargetMode","Internal") == "Internal":
                                image_ids.add(rid)
                            rel_map[rid] = tgt
                except ET.ParseError as exc:
                    errors.append(f"[SLIDE_RELS_XML_INVALID] 第 {s_idx} 页关系 XML 解析失败：{exc}")

            if s_idx<=len(plan_slides) and plan_slides[s_idx-1].get("chartSpec"):
                for row in plan_slides[s_idx-1]["chartSpec"]["rows"]:
                    issues,cautions=_scan_slide_compliance(row["label"],s_idx,gates,"public_copy","图表")
                    errors.extend(issues)
                    warnings.extend(cautions)
            elif root.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"):
                errors.append("[CHART_UNPLANNED]")
            if allowed_hex and s_idx<=len(plan_slides) and plan["style"].get("layoutStyle",{}).get("presentation")=="swiss":
                dark=plan_slides[s_idx-1].get("layoutType") in ("section_divider","full_bleed_hero")
                bg=root.find("p:cSld/p:bg/p:bgPr/a:solidFill/a:srgbClr",NS)
                expected="000000" if dark else palette.get("bg","")[1:]
                foreign=any(c.tag.rsplit("}",1)[-1]!="srgbClr" or len(c) or c.get("val") not in allowed_hex
                            for fill in root.findall(".//a:solidFill",NS) for c in fill)
                if bg is None or bg.get("val")!=expected or foreign or any(c.get("val") not in allowed_hex for c in root.findall(".//a:srgbClr",NS)):
                    errors.append(f"[PALETTE_DRIFT] 第 {s_idx} 页画布或元素颜色越界")
            # Collect full slide text (shapes + native tables) for context resolution
            slide_texts: list[str] = []
            for sp in root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                if tx is not None:
                    ft = _extract_txbody_text(tx)
                    if ft:
                        slide_texts.append(ft)
            for gf in root.findall(".//p:graphicFrame", NS):
                for tc in gf.findall(".//a:tbl//a:tc", NS):
                    tx = tc.find("a:txBody", NS)
                    if tx is not None:
                        ft = _extract_txbody_text(tx)
                        if ft:
                            slide_texts.append(ft)

            slide_ctx = _resolve_slide_copy_context(copy_context, plan, s_idx, "\n".join(slide_texts))
            effective_contexts[f"slide{s_idx}"] = slide_ctx

            # 1. Text shapes: placeholders, compliance, EA font, palette, overflow, collision
            text_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
            for sp in root.findall(".//p:sp", NS):
                tx = sp.find("p:txBody", NS)
                if tx is None:
                    continue
                full_text = _extract_txbody_text(tx)
                if not full_text:
                    continue

                p_errs, p_warns = _scan_placeholder_markers(full_text, s_idx, is_draft_plan=plan_is_draft)
                errors.extend(p_errs)
                warnings.extend(p_warns)

                c_errs, c_warns = _scan_slide_compliance(full_text, s_idx, gates, slide_ctx)
                errors.extend(c_errs)
                warnings.extend(c_warns)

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

                xfrm = sp.find("p:spPr/a:xfrm", NS)
                if xfrm is not None:
                    off = xfrm.find("a:off", NS)
                    ext = xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        x_pt = int(off.attrib.get("x", "0")) / EMU_PER_PT
                        y_pt = int(off.attrib.get("y", "0")) / EMU_PER_PT
                        w_pt = int(ext.attrib.get("cx", "0")) / EMU_PER_PT
                        h_pt = int(ext.attrib.get("cy", "0")) / EMU_PER_PT
                        if ((plan or {}).get("style",{}).get("layoutStyle",{}).get("presentation") == "swiss"
                                and (x_pt < .73*72 or y_pt < .63*72 or x_pt+w_pt > 12.603*72 or y_pt+h_pt > 6.97*72)):
                            errors.append(f"[SAFE_MARGIN_VIOLATION] 第 {s_idx} 页文字越界")
                        if s_name in title_spacing:
                            est_h = estimate_text_height_pt(full_text, w_pt, max_font_pt, title_spacing[s_name])
                        else:
                            est_h = estimate_text_height_pt(full_text, w_pt, max_font_pt)
                        if h_pt > 0 and est_h > h_pt * slack:
                            errors.append(
                                f"[TEXT_OVERFLOW_RISK] 第 {s_idx} 页文本框估算高 {round(est_h, 1)}pt 超过框高 {round(h_pt, 1)}pt"
                            )
                        if w_pt * h_pt < 960.0 * 540.0 * 0.70 and w_pt > 1.0 and h_pt > 1.0:
                            text_boxes.append((full_text[:16], (x_pt, y_pt, x_pt + w_pt, y_pt + h_pt)))

            # 2. Native tables (p:graphicFrame / a:tbl): placeholders, ad-law, NEED_UNLOCK, EA font, density & cell overflow
            for gf in root.findall(".//p:graphicFrame", NS):
                tbl = gf.find(".//a:tbl", NS)
                if tbl is None:
                    continue
                grid_cols = tbl.findall("a:tblGrid/a:gridCol", NS)
                trs = tbl.findall("a:tr", NS)
                n_cols = len(grid_cols) if grid_cols else max((len(tr.findall("a:tc", NS)) for tr in trs), default=0)
                n_data_rows = max(0, len(trs) - 1)
                if n_cols > max_tbl_cols or n_data_rows > max_tbl_rows:
                    errors.append(
                        f"[TABLE_DENSITY_EXCEEDED] 第 {s_idx} 页原生表格 {n_cols}列×{n_data_rows}数据行 超上限 ({max_tbl_cols}×{max_tbl_rows})"
                    )

                gf_xfrm = gf.find("p:xfrm", NS)
                if gf_xfrm is not None:
                    off = gf_xfrm.find("a:off", NS)
                    ext = gf_xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        tx_pt = int(off.attrib.get("x", "0")) / EMU_PER_PT
                        ty_pt = int(off.attrib.get("y", "0")) / EMU_PER_PT
                        tw_pt = int(ext.attrib.get("cx", "0")) / EMU_PER_PT
                        th_pt = int(ext.attrib.get("cy", "0")) / EMU_PER_PT
                        if tw_pt > 1.0 and th_pt > 1.0:
                            text_boxes.append(("<table:a:tbl>", (tx_pt, ty_pt, tx_pt + tw_pt, ty_pt + th_pt)))

                col_widths_pt = [
                    int(gc.attrib.get("w", "0")) / EMU_PER_PT for gc in grid_cols
                ]
                for r_idx, tr in enumerate(trs, 1):
                    row_h_pt = int(tr.attrib.get("h", "0")) / EMU_PER_PT
                    for c_idx, tc in enumerate(tr.findall("a:tc", NS), 1):
                        tx = tc.find("a:txBody", NS)
                        if tx is None:
                            continue
                        cell_txt = _extract_txbody_text(tx)
                        if not cell_txt:
                            continue
                        loc_lbl = f"表格R{r_idx}C{c_idx}"
                        p_errs, p_warns = _scan_placeholder_markers(
                            cell_txt, s_idx, is_draft_plan=plan_is_draft, location_label=loc_lbl
                        )
                        errors.extend(p_errs)
                        warnings.extend(p_warns)

                        c_errs, c_warns = _scan_slide_compliance(cell_txt, s_idx, gates, slide_ctx, location_label=loc_lbl)
                        errors.extend(c_errs)
                        warnings.extend(c_warns)

                        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", cell_txt))
                        ea_found = False
                        cell_font_pt = 11.0
                        for rpr in tx.findall(".//a:rPr", NS):
                            if rpr.find("a:ea", NS) is not None:
                                ea_found = True
                            sz = rpr.attrib.get("sz")
                            if sz and sz.isdigit():
                                cell_font_pt = max(cell_font_pt, int(sz) / 100.0)
                            if allowed_hex is not None:
                                for clr in rpr.findall(".//a:srgbClr", NS):
                                    val = clr.attrib.get("val", "").upper()
                                    if val and val not in allowed_hex:
                                        warnings.append(f"[PALETTE_DRIFT_WARN] 第 {s_idx} 页（{loc_lbl}）文本色 #{val} 不在锁定色板内")
                        if has_cjk and not ea_found:
                            warnings.append(f"[EA_FONT_MISSING_WARN] 第 {s_idx} 页（{loc_lbl}）中文未声明 <a:ea> 东亚字体")

                        if row_h_pt > 0 and (c_idx - 1) < len(col_widths_pt) and col_widths_pt[c_idx - 1] > 10.0:
                            est_ch = estimate_text_height_pt(cell_txt, col_widths_pt[c_idx - 1], cell_font_pt, line_spacing=1.25)
                            if est_ch > row_h_pt * 1.35:
                                errors.append(
                                    f"[TABLE_CELL_OVERFLOW_RISK] 第 {s_idx} 页（{loc_lbl}）估算高 {round(est_ch, 1)}pt 超过行高 {round(row_h_pt, 1)}pt"
                                )

            for i in range(len(text_boxes)):
                for j in range(i + 1, len(text_boxes)):
                    if boxes_overlap_pt(text_boxes[i][1], text_boxes[j][1]):
                        errors.append(
                            f"[TEXT_BOX_COLLISION] 第 {s_idx} 页元素发生几何重叠：{text_boxes[i][0]!r} <-> {text_boxes[j][0]!r}"
                        )

            # 3. Pictures: reference integrity, aspect ratio & role-count reconciliation
            embedded_targets: list[str] = []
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
                embedded_targets.append(target)
                used_media.add(target)
                wh = probe_image_bytes_wh(img_bytes)
                ext = pic.find("p:spPr/a:xfrm/a:ext", NS)
                off = pic.find("p:spPr/a:xfrm/a:off", NS)
                expected = plan_slides[s_idx-1] if s_idx <= len(plan_slides) else {}
                if expected.get("layoutType") == "full_bleed_hero":
                    if off is None or ext is None or any(abs(int(node.get(key,"0"))/914400-val)>.00001
                            for node,key,val in ((off,"x",0),(off,"y",0),(ext,"cx",13.333),(ext,"cy",7.5))):
                        errors.append(f"[HERO_TRANSFORM] 第 {s_idx} 页非全幅")
                if off is not None and ext is not None:
                    x, y = (int(off.get(k, "0"))/914400 for k in ("x","y"))
                    w, h = (int(ext.get(k, "0"))/914400 for k in ("cx","cy"))
                    if x < .73 or y < .63 or x+w > 12.603 or y+h > 6.97:
                        valid = False
                        if (plan_path and s_idx <= len(plan_slides)
                                and (expected.get("layoutType")=="full_bleed_hero" or
                                     (expected.get("layoutType")=="editorial_M03" and "XDECK-01" in verified_checks
                                      and "edition" in plan and expected["editorial"]["master"]=="M03"
                                      and (int(off.get("x")),int(off.get("y")),int(ext.get("cx")),int(ext.get("cy")))==(0,0,12192000,6858000)))
                                and len(root.findall(".//p:pic", NS)) == 1
                                and rid in image_ids and re.fullmatch(r"ppt/media/[^/]+",target)
                                and not pic.find("p:spPr/a:xfrm",NS).attrib):
                            if verified_layouts is None:
                                check = subprocess.run([sys.executable, "-B", str(PACK_DIR/"scripts/jewelry_pptx_build.py"),
                                    "--plan", str(plan_path), "--dry-run-layouts", "--json"], capture_output=True, text=True)
                                verified_layouts = json.loads(check.stdout)["slides"] if check.returncode == 0 else []
                            if s_idx <= len(verified_layouts):
                                actual = verified_layouts[s_idx-1]["primitives"][0]["placement"]
                                crop = pic.find("p:blipFill/a:srcRect", NS)
                                crop_ok = all(abs(int(crop.get(k[0],"0") if crop is not None else 0)/100000-v)<.00002
                                              for k,v in actual["crop"].items())
                                valid = (crop_ok and all(abs(v-actual[k]) < .00001 for v,k in zip((x,y,w,h),("left","top","width","height")))
                                         and hashlib.sha256(img_bytes).hexdigest() == plan["assetHashes"].get(actual["path"]))
                        if not valid:
                            errors.append(f"[SAFE_MARGIN_VIOLATION] 第 {s_idx} 页越界图片未通过锁版复核")
                elif (plan or {}).get("style",{}).get("layoutStyle",{}).get("presentation") == "swiss":
                    errors.append(f"[IMAGE_TRANSFORM_MISSING] 第 {s_idx} 页缺图片坐标")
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

            # Reconcile embedded image count / unique roles against plan
            if 1 <= s_idx <= len(plan_slides) and isinstance(plan_slides[s_idx - 1], dict):
                psl = plan_slides[s_idx - 1]
                lt = str(psl.get("layoutType") or "")
                expected_existing = sum(1 for ref in (psl.get("imageRefs") or []) if isinstance(ref, dict) and ref.get("exists"))
                if expected_existing > 0 and len(embedded_targets) < expected_existing:
                    errors.append(
                        f"[IMAGE_ROLE_COUNT_MISMATCH] 第 {s_idx} 页（{lt}）预期嵌图 {expected_existing} 张，实际仅嵌入 {len(embedded_targets)} 张"
                    )
                if plan_is_final:
                    refs = [r for r in psl.get("imageRefs",[]) if r.get("exists")]
                    expected = [plan.get("assetHashes",{}).get(r["path"]) for r in refs]
                    if expected != [hashlib.sha256(zf.read(name)).hexdigest() for name in embedded_targets]:
                        errors.append(f"[MEDIA_SLOT_DRIFT] 第{s_idx}页图序或内容不符")
                    unique_media = len(set(embedded_targets))
                    if lt == "six_angle_grid" and unique_media < 6:
                        errors.append(
                            f"[IMAGE_ROLE_COUNT_MISMATCH] final 模式第 {s_idx} 页六视角棚拍须嵌入 6 张不同视角实图，当前仅 {unique_media} 张"
                        )
                    elif lt in ("macro_gallery_pair","gallery_pair_continued") and unique_media < (1 if len(refs)==1 and (refs[0].get("sourceId") or refs[0].get("assetTier")=="T08") else 2):
                        errors.append(
                            f"[IMAGE_ROLE_COUNT_MISMATCH] final 模式第 {s_idx} 页底托/微距双拼须嵌入 2 张不同实图，当前仅 {unique_media} 张"
                        )

        if {n for n in names if n.startswith("ppt/media/") and not n.endswith("/")} != used_media:
            errors.append("[ORPHAN_MEDIA] 图片集合与页面引用不一致")
        if plan_is_final:
            notes = {n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide[0-9]+.xml",n)}
            if notes != {f"ppt/notesSlides/notesSlide{i}.xml" for i in range(1,len(plan_slides)+1)}:
                errors.append("[NOTES_SET] 备注页不完整")
            for i, slide in enumerate(plan_slides,1):
                member = f"ppt/notesSlides/notesSlide{i}.xml"
                if member not in notes:
                    continue
                text = "".join(e.text or "" for e in ET.fromstring(zf.read(member)).findall(".//a:t",NS))
                expected = f"Source: {slide.get('notesSource', 'COLLECTION_BRIEF.md')} | Layout: {slide.get('layoutType','')} | Slide {i}/{len(plan_slides)}"
                expected += str(slide.get("notesSummary") or "").strip()
                if text != expected.replace("\n",""):
                    errors.append(f"[NOTE_DRIFT] 第{i}页备注未锁定")
    return _make_l1_result(
        errors,
        warnings,
        len(slide_entries),
        copy_context,
        effective_contexts,
        verified_checks,
        [],
        pptx_sha256=pptx_sha256,
        deck_type=deck_type,
        plan_path=plan_path,
        plan_sha256=plan_sha256,
        plan_content_sha256=plan_content_sha256,
    )


def _verify_rendered_png(png_path: Path) -> tuple[bool, str]:
    """Verify rendered PNG is non-empty, has valid PNG signature, positive IHDR dimensions, and IEND chunk."""
    try:
        data = png_path.read_bytes()
    except OSError as exc:
        return False, f"{png_path.name}: 读取失败 ({exc})"
    if len(data) <= 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return False, f"{png_path.name}: 非合法 PNG 文件或为空 ({len(data)}B)"
    wh = probe_image_bytes_wh(data)
    if not wh or wh[0] <= 0 or wh[1] <= 0:
        return False, f"{png_path.name}: IHDR 尺寸非法"
    if b"IEND" not in data[-24:]:
        return False, f"{png_path.name}: 缺少 IEND 结束块（文件疑似截断）"
    return True, ""


def _slide_png_sort_key(p: Path) -> tuple[int, str]:
    m = re.search(r"slide-(\d+)\.png$", p.name)
    return (int(m.group(1)) if m else 10**9, p.name)


def run_l2_visual_render(pptx_path: Path, out_dir: Path, tools: dict, expected_slides: int = 0) -> dict:
    if not (tools["soffice"] and tools["pdftoppm"]):
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        return {
            "visualQaStatus": "DEGRADED_STATIC_ONLY",
            "renderedPages": [],
            "cleanedStalePngCount": 0,
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    # P1-R09: Strictly clean stale slide-*.png & previous PDF; NEVER ignore cleanup failure!
    cleaned_stale = 0
    cleanup_errors: list[str] = []
    for stale in list(out_dir.glob("slide-*.png")):
        try:
            stale.unlink()
            cleaned_stale += 1
        except OSError as exc:
            cleanup_errors.append(f"{stale.name}: {exc}")
    pdf_file = out_dir / f"{pptx_path.stem}.pdf"
    if pdf_file.is_file():
        try:
            pdf_file.unlink()
        except OSError as exc:
            cleanup_errors.append(f"{pdf_file.name}: {exc}")

    remaining_stale = [p.name for p in out_dir.glob("slide-*.png")]
    if pdf_file.exists():
        remaining_stale.append(pdf_file.name)
    if cleanup_errors or remaining_stale:
        return {
            "visualQaStatus": "STALE_CLEANUP_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "cleanupErrors": cleanup_errors or [f"残留旧产物未清除：{', '.join(remaining_stale[:6])}"],
            "detail": f"旧截图或旧 PDF 清理失败，禁止继续认定视觉转图结果有效：{'; '.join((cleanup_errors or remaining_stale)[:4])}",
        }

    # macOS headless fallback may emit missing CJK glyphs despite a successful PDF export.
    import tempfile
    with tempfile.TemporaryDirectory(dir=out_dir) as profile:
        env = os.environ.copy()
        if sys.platform == "darwin":
            env.update(SAL_USE_VCLPLUGIN="osx", LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8")
        p_pdf = subprocess.run(
            [tools["soffice"], "-env:UserInstallation="+Path(profile).resolve().as_uri(),
             "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
            capture_output=True, text=True, check=False, env=env,
        )
    if p_pdf.returncode != 0 or not pdf_file.is_file():
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "detail": (p_pdf.stderr or p_pdf.stdout).strip()[:240],
        }
    prefix = out_dir / "slide"
    p_png = subprocess.run(
        [tools["pdftoppm"], "-png", "-scale-to-x", "1920", "-scale-to-y", "1080", str(pdf_file), str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    png_paths = sorted(out_dir.glob("slide-*.png"), key=_slide_png_sort_key)
    pngs = [str(p) for p in png_paths]
    if p_png.returncode != 0 or not pngs:
        return {
            "visualQaStatus": "RENDER_FAILED",
            "renderedPages": [],
            "cleanedStalePngCount": cleaned_stale,
            "detail": (p_png.stderr or p_png.stdout).strip()[:240],
        }

    corrupt_details: list[str] = []
    for pp in png_paths:
        ok_png, reason = _verify_rendered_png(pp)
        if not ok_png:
            corrupt_details.append(reason)
    if corrupt_details:
        return {
            "visualQaStatus": "RENDER_ARTIFACT_CORRUPT",
            "renderedPages": pngs,
            "cleanedStalePngCount": cleaned_stale,
            "corruptPages": corrupt_details,
            "detail": f"转出 PNG 完整性校验失败：{'; '.join(corrupt_details[:4])}",
        }

    if expected_slides > 0 and len(pngs) != expected_slides:
        return {
            "visualQaStatus": "RENDER_PAGE_COUNT_MISMATCH",
            "renderedPages": pngs,
            "cleanedStalePngCount": cleaned_stale,
            "detail": f"转图页数 {len(pngs)} 与 L1 幻灯片数 {expected_slides} 不一致",
        }
    return {
        "visualQaStatus": "RENDERED",
        "renderedPages": pngs,
        "renderedPageHashes": [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in pngs],
        "cleanedStalePngCount": cleaned_stale,
        "missingVisualTools": [],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_deck_qa.py",
        description=(
            "SHIP jewelry-rd L0 珠宝汇报 PPT 离线 L1 质检（OOXML 包/关系、文本形状与原生表格 a:tbl 占位符/广告法/密度/溢出、"
            "图片角色与比例对账）及可选 L2 转图视觉自检（转图前自动清理旧 PNG 防污染，统一降级输出字段）。"
        ),
    )
    parser.add_argument("--pptx", type=Path, default=None, help="待检 .pptx 文件路径（--v3-proposal 仅校规划时可省略）")
    parser.add_argument("--plan", type=Path, default=None, help="可选：对应 deck-plan.json 或 v3-proposal-plan.json")
    parser.add_argument("--v3-proposal", action="store_true", help="按新规范 3.0（full 七章或 stage 阶段方案）执行轻量化检查")
    parser.add_argument("--project-root", type=Path, default=None, help="可选：配合 --v3-proposal 校验逐款 03-工程结构图/ 落盘")
    parser.add_argument("--cache-file", type=Path, default=None, help="可选：按内容哈希复用已通过质检结果，避免重复扫描与转图")
    parser.add_argument(
        "--copy-context",
        choices=["auto", "public_copy", "internal_review", "research"],
        default="auto",
        help="合规审查语境（默认 auto：按 --plan deckType 适配，无 --plan 时默认 public_copy）",
    )
    parser.add_argument("--visual-render", action="store_true", help="启用可选 L2 转图（缺失工具优雅降级并清理旧 PNG）")
    parser.add_argument("--require-visual-render", action="store_true", help="强制要求 L2 转图工具在场（缺失返回 exit 3）")
    parser.add_argument("--out-dir", type=Path, default=None, help="L2 转图输出目录（默认同级 qa-renders/）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 质检报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    plan_path = args.plan.expanduser().resolve() if args.plan else None
    plan_obj = json.loads(plan_path.read_text(encoding="utf-8")) if (plan_path and plan_path.is_file()) else None

    if args.v3_proposal or (isinstance(plan_obj, dict) and plan_obj.get("docType") == "jewelry-v3-proposal-plan"):
        if not isinstance(plan_obj, dict):
            print("[ERROR] --v3-proposal 模式需要提供有效的 --plan JSON", file=sys.stderr)
            return 2
        expected_skus = list(plan_obj.get("requiredFolderDrawingSkus") or [])
        v3_rep = qa_v3_proposal_chapters(
            plan_obj,
            expected_skus,
            project_root=args.project_root.expanduser().resolve() if args.project_root else None,
            pptx_path=args.pptx.expanduser().resolve() if args.pptx else None,
        )
        pptx_check = None
        if args.pptx:
            pptx_p = args.pptx.expanduser().resolve()
            if not pptx_p.is_file():
                v3_rep["passed"] = False
                v3_rep["errors"].append(f"[V3_QA_PPTX_MISSING] PPTX 文件不存在：{pptx_p}")
            else:
                pptx_sha = hashlib.sha256(pptx_p.read_bytes()).hexdigest()
                plan_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest() if plan_path else ""
                cache_hit = False
                if args.cache_file and args.cache_file.is_file():
                    try:
                        cached = json.loads(args.cache_file.read_text(encoding="utf-8"))
                        if cached.get("passed") and cached.get("pptxSha256") == pptx_sha and cached.get("planSha256") == plan_sha:
                            pptx_check = dict(cached["pptxCheck"], cacheReused=True)
                            cache_hit = True
                    except (OSError, ValueError):
                        pass
                if not cache_hit:
                    try:
                        with zipfile.ZipFile(pptx_p) as zf:
                            slide_files = [n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
                            pptx_check = {
                                "validOoxml": True,
                                "slideCount": len(slide_files),
                                "pptxSha256": pptx_sha,
                                "cacheReused": False,
                            }
                            if not slide_files:
                                v3_rep["passed"] = False
                                v3_rep["errors"].append("[V3_QA_PPTX_EMPTY] PPTX 未包含有效幻灯片")
                    except zipfile.BadZipFile:
                        v3_rep["passed"] = False
                        v3_rep["errors"].append(f"[V3_QA_PPTX_CORRUPT] PPTX 不是合法 OOXML 压缩包：{pptx_p}")
                        pptx_check = {"validOoxml": False}
                if v3_rep["passed"] and args.cache_file and pptx_check and pptx_check.get("validOoxml"):
                    args.cache_file.parent.mkdir(parents=True, exist_ok=True)
                    args.cache_file.write_text(
                        json.dumps({"passed": True, "pptxSha256": pptx_sha, "planSha256": plan_sha, "pptxCheck": pptx_check}, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
        v3_rep["pptxCheck"] = pptx_check
        if args.json:
            print(json.dumps(v3_rep, ensure_ascii=False, indent=2))
        else:
            tag = "[OK]" if v3_rep["passed"] else "[BLOCKED]"
            print(f"{tag} 3.0 提案 QA：scope={v3_rep['scope']} | chapters={len(v3_rep['chapters'])} | errors={len(v3_rep['errors'])}")
            for e in v3_rep["errors"]:
                print(f"  [FAIL] {e}", file=sys.stderr)
        return 0 if v3_rep["passed"] else 1

    if not args.pptx:
        print("[ERROR] 传统 2.x QA 模式需要传入 --pptx", file=sys.stderr)
        return 2
    pptx_path = args.pptx.expanduser().resolve()

    l1 = run_l1_static_qa(pptx_path, plan_path, copy_context=args.copy_context)
    tools = find_visual_tools()
    if any("[PACKAGE_POLICY]" in e for e in l1["errors"]):
        l2 = {"visualQaStatus":"BLOCKED","renderedPages":[]}
    elif args.visual_render or args.require_visual_render:
        render_dir = args.out_dir.expanduser().resolve() if args.out_dir else (pptx_path.parent / "qa-renders")
        l2 = run_l2_visual_render(pptx_path, render_dir, tools, expected_slides=l1["slideCount"])
    else:
        missing = [k for k in ("soffice", "pdftoppm") if not tools[k]]
        l2 = {
            "visualQaStatus": "DEGRADED_STATIC_ONLY" if missing else "READY_OPTIONAL",
            "renderedPages": [],
            "cleanedStalePngCount": 0,
            "missingVisualTools": missing,
            "installHint": "brew install --cask libreoffice && brew install poppler" if missing else "",
            "playwrightCliAvailable": tools["playwrightCli"] is not None,
            "powerpointAppDetected": tools["powerpointApp"],
        }

    verified = list(l1["verifiedChecks"])
    skipped = list(l1["skippedChecks"])
    vstat = l2["visualQaStatus"]
    if vstat == "RENDERED":
        verified.append("l2_visual_render")
        degraded = False
    elif vstat == "DEGRADED_STATIC_ONLY":
        skipped.append("l2_visual_render")
        degraded = True
    elif vstat == "READY_OPTIONAL":
        skipped.append("l2_visual_render_optional")
        degraded = False
    else:
        skipped.append("l2_visual_render")
        degraded = True

    l2_ok = vstat in ("RENDERED", "DEGRADED_STATIC_ONLY", "READY_OPTIONAL")
    overall_passed = bool(l1["passed"] and l2_ok)
    if args.require_visual_render and vstat != "RENDERED":
        overall_passed = False
    delivery_ready = bool(overall_passed and vstat == "RENDERED" and plan_path and "XDECK-01" in verified and json.loads(plan_path.read_text()).get("buildState") == "FINAL_APPROVED")

    paired=bool(plan_path and plan_path.is_file() and "edition" in json.loads(plan_path.read_text()))
    report = {
        "schemaVersion": "1.0.0",
        "docType": "jewelry-deck-qa-report",
        "pptx": str(pptx_path),
        **l1,
        **l2,
        "passed": overall_passed,
        "degraded": degraded,
        "deliveryReady": delivery_ready and not paired,
        **({"editionReady":delivery_ready,"requiresPair":True} if paired else {}),
        "verifiedChecks": verified,
        "skippedChecks": skipped,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        tag = "[OK]" if overall_passed else "[BLOCKED]"
        print(
            f"{tag} jewelry-rd PPT L1 质检：slides={l1['slideCount']}, "
            f"errors={l1['errorCount']}, warnings={l1['warningCount']}, "
            f"visual={vstat}, degraded={degraded}, deliveryReady={delivery_ready}"
        )
        for w in l1["warnings"]:
            print(f"  [WARN] {w}")
        for e in l1["errors"]:
            print(f"  [FAIL] {e}", file=sys.stderr)
        if not l2_ok and l2.get("detail"):
            print(f"  [FAIL] [{vstat}] {l2['detail']}", file=sys.stderr)

    if args.require_visual_render and vstat == "DEGRADED_STATIC_ONLY":
        return 3
    if args.require_visual_render and vstat != "RENDERED":
        return 1
    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
