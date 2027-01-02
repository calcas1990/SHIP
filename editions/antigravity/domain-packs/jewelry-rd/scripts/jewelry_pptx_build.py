#!/usr/bin/env python3
"""SHIP V1.0 jewelry-rd L0 native editable .pptx composer (python-pptx primary engine).
Strictly stdlib-only at module top level: NEVER imports `pptx` unconditionally.
Reads shared layout/canvas/density SSOT directly from `references/ppt-style-presets.json`
(zero shared .py helper modules).

Capabilities & Hard Gates:
  1. Real `python-pptx` + `lxml.etree` import probe in `--check-env` (never trusts find_spec alone);
     exits gracefully with code 3 and structured JSON diagnostics + `uv` command when unavailable.
  2. Mandatory `style-preview.lock.json` SHA-256 verification (checks `approved=true`, `previewHtmlSha256`,
     live upstream `planInputsSha256` drift detection, `approvedBy`, `approvedDate`); provides explicit
     `--skip-preview-lock` bypass (emits warning and forces `deliveryReady=false`).
  3. Dedicated native DrawingML layouts for all 14 jewelry slide types via `compute_slide_layout_spec()`
     with 8 overflow/safe-margin fixes and pure geometric topology hash `geometryTopologyHash` (zero
     branch/role names in hash input).
  4. `final` mode (or `--strict-images`) hard-blocks missing required images (`FINAL_IMAGE_MISSING_BLOCKED`);
     `draft` mode renders restrained whitespace composition frames (`deliveryReady=false`).
"""
import argparse
from datetime import date
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_DIR / "scripts"))
from v2 import backfill
PRESETS_PATH = PACK_DIR / "references/ppt-style-presets.json"

KPI_TOKEN_RE = re.compile(r"(?:[><=±]{0,2}\s*¥?\d[\d,.]*(?:\s*(?:%|g|mm3|mm|颗|款|倍|元|万))?)")
SKU_CODE_RE = re.compile(r"\b(SKU-[A-Za-z0-9_-]+)\b")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

FRIENDLY_VIEW_LABELS = {
    "01-正面": "正面纯白正交视图",
    "02-背面": "背面纯白正交视图",
    "03-左侧面": "左侧面纯白正交视图",
    "04-右侧面": "右侧面纯白正交视图",
    "05-顶面": "顶面纯白正交视图",
    "06-底面": "底面纯白正交视图",
    "01_hero_3q": "主视 3/4 构图留白区",
    "02_front_ortho": "正视正交构图留白区",
    "03_side_profile": "侧视轮廓构图留白区",
    "04_top_down": "俯视比例构图留白区",
    "05_bottom_gallery": "仰视底托结构留白区",
    "06_macro_setting": "微距镶口工艺留白区",
}


def load_presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def validate_v3_leadership_build_policy(plan: dict) -> list[str]:
    """3.0 领导汇报出片策略守卫：
    - scope='full'（默认）：仅允许单份七章可编辑 PPTX 与同源 PDF，禁止额外生成长版、短版、阶段册及重复报告；
    - scope='stage'：仅输出指定阶段独立方案 PPTX，不强制七章、不强制生成 PDF、不反向触发其他阶段。
    """
    if plan.get("layoutVersion") != "3.0" and plan.get("docType") != "jewelry-v3-proposal-plan":
        return []
    errs: list[str] = []
    scope = str(plan.get("scope") or "full")
    if plan.get("extraEditions") or plan.get("duplicateReports"):
        errs.append("[V3_BUILD_EXTRA_EDITION_FORBIDDEN] 领导汇报禁止额外生成长版、短版及重复报告")
    if scope == "full":
        if plan.get("stageDecks"):
            errs.append("[V3_BUILD_EXTRA_EDITION_FORBIDDEN] 完整系列领导汇报禁止默认额外生成阶段册")
        ed = plan.get("edition")
        if isinstance(ed, str) and ed in ("short", "full") or (isinstance(ed, dict) and ed.get("edition") in ("short", "full")):
            errs.append("[V3_BUILD_LONG_SHORT_FORBIDDEN] 新项目仅输出单份领导汇报 PPTX + 同源 PDF，禁止拆分长版/短版")
    return errs


def compute_bw_minimal_layout_spec(sl: dict, theme: dict | None = None, *, total_slides: int | None = None) -> dict:
    """纯白瑞士极简高奢画册统一版面计算器：全套纯白 #FFFFFF、65%–75% 留白、顶部 4 点极细眉标、左右分栏大标与短事实、巨数三栏、底部 3 栏微脚标。"""
    from v2.editorial import (
        bw_minimal_theme,
        estimate_table_layout,
        estimate_textbox_height_in,
        resolve_bw_overflow,
        select_bw_master,
    )

    th = theme or bw_minimal_theme()
    sl_clean, _ = resolve_bw_overflow(sl, trim_table=False)
    master = select_bw_master(sl_clean)

    # 除 section_divider（纯黑 #0A0A0A 章节过渡页）外，全套纯白画布 #FFFFFF，零卡片框、零背景色块
    surface = "dark" if master == "section_divider" else "light"
    bg_hex = str(
        th["palette"].get("sectionDividerBg", "#0A0A0A") if master == "section_divider" else th["palette"]["bg"]
    ).lstrip("#").upper()

    cw = float(th["canvasIn"]["width"])        # 13.3333
    ch = float(th["canvasIn"]["height"])       # 7.5
    ml = float(th["grid"]["marginLeftIn"])     # 0.72
    mr = float(th["grid"]["marginRightIn"])    # 0.72
    mt = float(th["grid"]["marginTopIn"])      # 0.42
    usable_w = round(cw - ml - mr, 4)          # 11.8933
    footer_h = 0.20
    footer_y = 6.95                            # 底部极细 3 栏微脚标
    content_bottom = 6.48                      # 距脚标留足安全白边

    fs = th["fontSizesPt"]
    run_pt = float(fs.get("running", 8.5))
    cover_pt = float(fs.get("cover", 46.0))
    subtitle_pt = float(fs.get("subtitle", 12.5))
    title_pt = float(fs.get("title", 40.0))
    tbl_title_pt = float(fs.get("tableTitle", 38.0))
    body_pt = float(fs.get("body", 12.5))
    kpi_pt = float(fs.get("kpi", 68.0))
    kpi_lbl_pt = float(fs.get("kpiLabel", 11.5))
    kpi_sub_pt = float(fs.get("kpiSub", 10.0))
    num_pt = float(fs.get("challengeNum", 48.0))
    tbl_hdr_pt = float(fs.get("tableHeader", 8.8))
    tbl_pt = float(fs.get("table", 9.5))

    title_txt = str(sl_clean.get("title") or "").strip()
    subtitle_txt = str(sl_clean.get("subtitle") or "").strip()
    bullets = [str(b).strip() for b in (sl_clean.get("bullets") or []) if str(b).strip()]
    imgs = [r for r in (sl_clean.get("imageRefs") or []) if isinstance(r, dict) and r.get("path")]
    table_obj = sl_clean.get("table") if isinstance(sl_clean.get("table"), dict) else None
    slide_no = int(sl_clean.get("slideNo", 1))
    slide_no_str = f"{slide_no:02d}"
    total_str = f"{int(total_slides):02d}" if total_slides else ""
    default_folio = f"{slide_no_str} / {total_str}" if total_str else slide_no_str

    # 顶部 4 点式极细眉标：左全大写英文模块名（粗黑）、中左中文子模块名（浅灰）、右侧章节编号与名（浅灰）、最右上可选 brandLogoPath
    raw_kicker = str(sl_clean.get("kicker") or "").strip()
    kicker_parts = [p.strip() for p in re.split(r"\s*[·|]\s*", raw_kicker) if p.strip()] if raw_kicker else []
    hdr_en = str(sl_clean.get("headerEn") or (kicker_parts[0] if len(kicker_parts) >= 1 else "COLLECTION PROPOSAL")).strip()
    hdr_zh = str(sl_clean.get("headerZh") or (kicker_parts[1] if len(kicker_parts) >= 2 else "")).strip()
    hdr_ch = str(sl_clean.get("headerChapter") or (kicker_parts[2] if len(kicker_parts) >= 3 else "")).strip()
    brand_logo_path = str(sl_clean.get("brandLogoPath") or "").strip()
    has_logo = bool(brand_logo_path and Path(brand_logo_path).is_file())

    # 底部极细 3 栏微脚标：左（系列名 · 提案主题）、中右（核心工艺 · 材质锚点）、最右（02 / 07）
    raw_footer = str(sl_clean.get("footer") or "").strip()
    foot_parts = [p.strip() for p in re.split(r"\s*\|\s*", raw_footer) if p.strip()] if "|" in raw_footer else []
    if not foot_parts and raw_footer:
        foot_parts = [raw_footer]
    footer_left = str(sl_clean.get("footerLeft") or (foot_parts[0] if len(foot_parts) >= 1 else "系列提案")).strip()
    footer_mid = str(sl_clean.get("footerMid") or (foot_parts[1] if len(foot_parts) >= 2 else "")).strip()
    footer_folio = str(sl_clean.get("footerFolio") or (foot_parts[2] if len(foot_parts) >= 3 else default_folio)).strip()

    prims: list[dict] = []

    def _add_running_header():
        # 左对齐：8.5pt 加粗 #111111 全大写英文模块名
        prims.append(_textbox(
            "header_run_left", ml, mt, 2.35, 0.20, hdr_en,
            run_pt, "title", bold=True, align="left", line_spacing=1.15, tracking_spc=80,
        ))
        # 中左 x=3.20 in：8.5pt 浅灰 #8C8C8C 中文子模块名
        if hdr_zh:
            prims.append(_textbox(
                "header_run_mid", 3.20, mt, 2.60, 0.20, hdr_zh,
                run_pt, "eyebrow", bold=False, align="left", line_spacing=1.15, tracking_spc=20,
            ))
        # 右侧：8.5pt 浅灰 #8C8C8C 章节编号与名（有 logo 时留出右上角 0.42 in 槽位）
        if hdr_ch:
            ch_x = 9.95 if has_logo else 10.50
            ch_w = 2.05 if has_logo else round(ml + usable_w - ch_x, 4)
            prims.append(_textbox(
                "header_run_right", ch_x, mt, ch_w, 0.20, hdr_ch,
                run_pt, "eyebrow", bold=False, align="right", line_spacing=1.15, tracking_spc=20,
            ))
        # 可选通用品牌标槽位（未传入时不画任何占位框）
        if has_logo:
            prims.append(_image_slot("brand_logo", {"path": brand_logo_path, "mode": "contain"}, 12.19, 0.28, 0.42, 0.42, mode="contain"))

    def _add_footer():
        # 底部极细 3 栏微脚标 y=6.95 in
        prims.append(_textbox(
            "page_num", ml, footer_y, 4.40, footer_h, footer_left,
            run_pt, "footer", bold=False, align="left", line_spacing=1.15, tracking_spc=30,
        ))
        if footer_mid:
            prims.append(_textbox(
                "page_mid", 8.20, footer_y, 3.00, footer_h, footer_mid,
                run_pt, "footer", bold=False, align="right", line_spacing=1.15, tracking_spc=20,
            ))
        prims.append(_textbox(
            "page_folio", 11.40, footer_y, round(ml + usable_w - 11.40, 4), footer_h, footer_folio,
            run_pt, "folio", bold=False, align="right", line_spacing=1.15, tracking_spc=40,
        ))

    def _add_split_header(t_pt: float, lead_override: str | None = None) -> float:
        """上部左右分栏标题区（y=1.25 in）：左 38–42pt 中文大金句 + 右 12.5pt 1–2 行极简短事实。返回下缘 y。"""
        y_top = 1.25
        left_w = 6.45
        right_x = 7.55
        right_w = round(ml + usable_w - right_x, 4)   # 5.0633 in
        th_in = max(0.68, estimate_textbox_height_in([title_txt], left_w, t_pt, line_spacing=1.16, pad_tb_in=0.05))
        prims.append(_textbox(
            "header_title", ml, y_top, left_w, th_in, title_txt,
            t_pt, "title", bold=False, align="left", is_title=True, line_spacing=1.16, tracking_spc=0,
        ))
        lead_txt = lead_override if lead_override is not None else (subtitle_txt or (bullets[0] if bullets else ""))
        rh_in = 0.0
        if lead_txt:
            rh_in = max(0.32, estimate_textbox_height_in(lead_txt.splitlines(), right_w, subtitle_pt, line_spacing=1.60, pad_tb_in=0.04))
            prims.append(_textbox(
                "summary_bullets", right_x, round(y_top + 0.14, 4), right_w, rh_in, lead_txt,
                subtitle_pt, "body", bold=False, align="left", line_spacing=1.60, tracking_spc=10,
            ))
        return round(y_top + max(th_in, rh_in + 0.14), 4)

    def _append_table_prim(tx: float, ty: float, tw: float, max_h: float, tbl: dict):
        headers = list(tbl.get("headers") or [])
        rows = list(tbl.get("rows") or [])
        t_layout = estimate_table_layout(
            headers, rows, tw, max_h,
            font_size_pt=tbl_pt,
            header_font_size_pt=tbl_hdr_pt,
            line_spacing=1.35,
        )
        prims.append({
            "kind": "table",
            "role": "data_table",
            "left": round(tx, 4),
            "top": round(ty, 4),
            "width": round(tw, 4),
            "height": round(t_layout["totalHeightIn"], 4),
            "table": tbl,
            "fontSizePt": t_layout["bodyFontPt"],
            "headerFontSizePt": t_layout["headerFontPt"],
            "tableLayout": t_layout,
        })

    if master == "section_divider":
        # 黑底白字纯标题章节过渡页：纯黑 #0A0A0A、90%+ 大留白、无顶栏眉标/无页脚/无正文/无表格
        # 严格右半黄金位锚定（无论是否传入 brandLogoPath，都绝不居中）
        sd_title_pt = float(fs.get("sectionDividerTitle", 27.0))
        sd_sub_pt = float(fs.get("sectionDividerSub", 25.0))
        sd_solo_pt = float(fs.get("sectionDividerSolo", 28.0))
        sub_en = str(sl_clean.get("titleEn") or sl_clean.get("subtitleEn") or subtitle_txt).strip()
        if has_logo:
            # 样张左侧可选品牌微标槽位（未传入时不画任何占位框，左侧保持纯黑大留白）
            prims.append(_image_slot(
                "brand_logo", {"path": brand_logo_path, "mode": "contain"},
                1.95, 3.20, 1.60, 1.10, mode="contain",
            ))
        tx, ty, tw, th_box, t_align = 7.25, 3.45, 4.25, 0.65, "left"

        if sub_en:
            runs = [
                {"text": title_txt, "sizePt": sd_title_pt, "colorKey": "sectionDividerTitle", "bold": True, "trackingSpc": 10},
                {"text": f" {sub_en}", "sizePt": sd_sub_pt, "colorKey": "sectionDividerSub", "bold": False, "trackingSpc": 0},
            ]
            tb = _textbox(
                "section_divider_title", tx, ty, tw, th_box, f"{title_txt} {sub_en}",
                sd_title_pt, "sectionDividerTitle", bold=True, align=t_align, is_title=True, line_spacing=1.15, tracking_spc=10,
            )
            tb["runs"] = runs
            prims.append(tb)
        else:
            prims.append(_textbox(
                "section_divider_title", tx, ty, tw, th_box, title_txt,
                sd_solo_pt, "sectionDividerTitle", bold=True, align=t_align, is_title=True, line_spacing=1.15, tracking_spc=20,
            ))

    elif master == "text_cover":
        _add_running_header()
        # 纯白极简高奢封面：纯白画布 + 顶部 4 点极细眉标 + 居中偏左 46pt 纯黑主标 + 极简副标 + 底部 3 栏微脚标
        title_w = 7.40
        top_y = 2.40
        th_in = max(0.85, estimate_textbox_height_in([title_txt], title_w, cover_pt, line_spacing=1.18, pad_tb_in=0.06))
        prims.append(_textbox(
            "cover_title", ml, top_y, title_w, th_in, title_txt,
            cover_pt, "title", bold=False, align="left", is_title=True, line_spacing=1.18, tracking_spc=10,
        ))
        sub_text = subtitle_txt or ("\n".join(bullets[:2]) if bullets else "")
        if sub_text:
            sh_in = max(0.36, estimate_textbox_height_in(sub_text.splitlines(), 6.80, subtitle_pt, line_spacing=1.65, pad_tb_in=0.04))
            prims.append(_textbox(
                "cover_subtitle", ml, round(top_y + th_in + 0.42, 4), 6.80, sh_in, sub_text,
                subtitle_pt, "textSecondary", bold=False, align="left", line_spacing=1.65, tracking_spc=20,
            ))
        _add_footer()

    elif master == "kpi_metrics":
        _add_running_header()
        # 1:1 复刻标准样张巨数三栏：统一顶底栏 + 上部左右分栏标题区 + 中部 3 列 68pt 巨数 + 11.5pt 加粗黑短标签 + 10pt 浅灰短解读
        hdr_bottom = _add_split_header(title_pt, lead_override=subtitle_txt or "\n".join(bullets[:2]) if not sl_clean.get("kpis") else subtitle_txt)
        kpis = list(sl_clean.get("kpis") or [])
        if not kpis and bullets:
            for b in bullets[:3]:
                parts_k = [x.strip() for x in re.split(r"[｜|]", b)]
                kpis.append({
                    "value": parts_k[0] if len(parts_k) >= 1 else "",
                    "label": parts_k[1] if len(parts_k) >= 2 else "",
                    "sub": parts_k[2] if len(parts_k) >= 3 else "",
                })
        shown_k = kpis[:3]
        n = max(1, len(shown_k))
        gap = 0.45
        col_w = round((usable_w - gap * (n - 1)) / n, 4)
        y_num = round(max(3.35, hdr_bottom + 0.85), 4)
        for i, item in enumerate(shown_k):
            cx = round(ml + i * (col_w + gap), 4)
            val_s = str(item.get("value") or "").strip()
            lbl_s = str(item.get("label") or "").strip()
            sub_s = str(item.get("sub") or item.get("detail") or "").strip()
            prims.append(_textbox(
                f"kpi_val_{i+1}", cx, y_num, col_w, 1.18, val_s,
                kpi_pt, "title", bold=False, align="left", line_spacing=1.05, tracking_spc=-20,
            ))
            if lbl_s:
                prims.append(_textbox(
                    f"kpi_lbl_{i+1}", cx, round(y_num + 1.43, 4), col_w, 0.28, lbl_s,
                    kpi_lbl_pt, "title", bold=True, align="left", line_spacing=1.25, tracking_spc=10,
                ))
            if sub_s:
                prims.append(_textbox(
                    f"kpi_sub_{i+1}", cx, round(y_num + 1.80, 4), col_w, 0.34, sub_s,
                    kpi_sub_pt, "textSecondary", bold=False, align="left", line_spacing=1.45, tracking_spc=10,
                ))
        _add_footer()

    elif master == "single_hero" and imgs:
        _add_running_header()
        # 纯白大图图文页：统一顶底栏 + 左侧大主标与极简短要点 + 右侧大面积无框高质感产品图
        left_w = 5.15
        img_x = 6.50
        img_w = round(ml + usable_w - img_x, 4)   # 6.11 in
        img_top = 1.25
        img_h = round(content_bottom - img_top, 4)  # 5.23 in
        prims.append(_image_slot("hero_image", imgs[0], img_x, img_top, img_w, img_h, mode=str(imgs[0].get("mode") or "cover")))

        th_in = max(0.75, estimate_textbox_height_in([title_txt], left_w, tbl_title_pt, line_spacing=1.16, pad_tb_in=0.05))
        prims.append(_textbox(
            "header_title", ml, 1.25, left_w, th_in, title_txt,
            tbl_title_pt, "title", bold=False, align="left", is_title=True, line_spacing=1.16, tracking_spc=0,
        ))
        body_list = bullets[:2] if bullets else ([subtitle_txt] if subtitle_txt else [])
        if body_list:
            bh_in = estimate_textbox_height_in(body_list, left_w, body_pt, line_spacing=1.62, space_after_pt=10.0, pad_tb_in=0.05)
            body_y = round(max(1.25 + th_in + 0.55, 3.25), 4)
            if bullets:
                prims.append(_bullets_box(
                    "hero_body", ml, body_y, left_w, round(min(content_bottom - body_y, max(0.45, bh_in)), 4),
                    bullets[:2], size_pt=body_pt, color_key="body", line_spacing=1.62, space_after_pt=10.0, tracking_spc=10,
                ))
            else:
                prims.append(_textbox(
                    "hero_body", ml, body_y, left_w, round(min(content_bottom - body_y, max(0.40, bh_in)), 4),
                    subtitle_txt, body_pt, "body", bold=False, align="left", line_spacing=1.62, tracking_spc=10,
                ))
        _add_footer()

    elif master in ("dual_compare", "series_selection") and imgs:
        _add_running_header()
        # 纯白多图画廊页：统一顶底栏 + 左大标右短句 + 中间 2–4 张无框大图水平陈列 + 图下极简两行微标
        hdr_bottom = _add_split_header(tbl_title_pt, lead_override=subtitle_txt or (bullets[0] if len(bullets) == 1 else ""))
        shown = imgs[:2] if master == "dual_compare" else imgs[:4]
        n = len(shown)
        gap = 0.45 if n == 3 else (0.55 if n == 2 else 0.34)
        col_w = round((usable_w - gap * (n - 1)) / n, 4)
        img_top = round(max(2.78, hdr_bottom + 0.48), 4)
        img_h = round(min(2.75, content_bottom - img_top - 0.88), 4)
        for i, ref in enumerate(shown):
            cx = round(ml + i * (col_w + gap), 4)
            prims.append(_image_slot(f"gallery_img_{i+1}", ref, cx, img_top, col_w, img_h, mode=str(ref.get("mode") or "cover")))
            raw_cap = str(ref.get("caption") or (bullets[i] if (len(bullets) >= n and i < len(bullets)) else "")).strip()
            cap_sub = str(ref.get("subcaption") or "").strip()
            if not cap_sub and ("｜" in raw_cap or "|" in raw_cap):
                parts_c = re.split(r"[｜|]", raw_cap, maxsplit=1)
                raw_cap, cap_sub = parts_c[0].strip(), parts_c[1].strip()
            if raw_cap:
                prims.append(_textbox(
                    f"gallery_cap_{i+1}", cx, round(img_top + img_h + 0.22, 4), col_w, 0.26, raw_cap,
                    11.0, "title", bold=True, align="left", line_spacing=1.25, tracking_spc=10,
                ))
            if cap_sub:
                sh = max(0.28, estimate_textbox_height_in([cap_sub], col_w, 9.5, line_spacing=1.45, pad_tb_in=0.02))
                prims.append(_textbox(
                    f"gallery_sub_{i+1}", cx, round(img_top + img_h + 0.52, 4), col_w, round(min(0.55, sh), 4), cap_sub,
                    9.5, "textSecondary", bold=False, align="left", line_spacing=1.45, tracking_spc=10,
                ))
        _add_footer()

    elif master == "toc":
        _add_running_header()
        # 纯白目录页：统一顶底栏 + 左上大标 + 右侧细底线目录表
        hdr_bottom = _add_split_header(tbl_title_pt, lead_override=subtitle_txt)
        toc_items = list(sl_clean.get("tocItems") or bullets)
        tx = ml
        tw = usable_w
        ty = round(max(2.85, hdr_bottom + 0.45), 4)
        n_items = min(8, max(1, len(toc_items)))
        step = min(0.46, round((content_bottom - ty) / n_items, 4))
        for idx_t, raw_item in enumerate(toc_items[:8], 1):
            label_s = str(raw_item).strip()
            num_s = f"{idx_t:02d}"
            if "｜" in label_s or "|" in label_s:
                parts_t = re.split(r"[｜|]", label_s, maxsplit=1)
                label_s, num_s = parts_t[0].strip(), parts_t[1].strip()
            ry = round(ty + (idx_t - 1) * step, 4)
            prims.append(_textbox(
                f"toc_label_{idx_t}", tx, ry, round(tw * 0.80, 4), 0.24, label_s,
                11.0, "title", bold=False, align="left", line_spacing=1.15, tracking_spc=15,
            ))
            prims.append(_textbox(
                f"toc_num_{idx_t}", round(tx + tw * 0.82, 4), ry, round(tw * 0.18, 4), 0.24, num_s,
                11.0, "textSecondary", bold=False, align="right", line_spacing=1.15, tracking_spc=20,
            ))
            prims.append({
                "kind": "rule",
                "role": f"toc_rule_{idx_t}",
                "left": tx,
                "top": round(ry + 0.30, 4),
                "width": tw,
                "height": 0.006,
                "colorKey": "hairline",
                "linePt": 0.4,
            })
        _add_footer()

    elif master == "timeline":
        _add_running_header()
        # 纯白水平时间轴页：统一顶底栏 + 左大标右短句 + 极细水平线与实心黑圆点阶段轴
        hdr_bottom = _add_split_header(tbl_title_pt, lead_override=subtitle_txt)
        milestones = list(sl_clean.get("milestones") or bullets)[:5]
        n = max(1, len(milestones))
        col_w = round(usable_w / n, 4)
        line_y = round(max(4.05, hdr_bottom + 1.25), 4)
        dot_d = 0.20
        first_cx = round(ml + 0.10, 4)
        last_cx = round(ml + (n - 1) * col_w + 0.10, 4)
        if n >= 2:
            prims.append({
                "kind": "rule",
                "role": "timeline_axis",
                "left": first_cx,
                "top": round(line_y + dot_d / 2.0 - 0.005, 4),
                "width": round(last_cx - first_cx, 4),
                "height": 0.010,
                "colorKey": "headerRule",
                "linePt": 0.6,
            })
        for idx_m, raw_m in enumerate(milestones):
            mx = round(ml + idx_m * col_w, 4)
            stage_lbl = f"STAGE {idx_m + 1}"
            stage_desc = str(raw_m).strip()
            if "｜" in stage_desc or "|" in stage_desc:
                parts_m = re.split(r"[｜|]", stage_desc, maxsplit=1)
                stage_lbl, stage_desc = parts_m[0].strip(), parts_m[1].strip()
            prims.append(_textbox(
                f"tl_label_{idx_m+1}", mx, round(line_y - 0.48, 4), round(col_w - 0.25, 4), 0.28, stage_lbl,
                11.5, "title", bold=True, align="left", line_spacing=1.15, tracking_spc=20,
            ))
            prims.append({
                "kind": "dot",
                "role": f"tl_dot_{idx_m+1}",
                "left": mx,
                "top": line_y,
                "width": dot_d,
                "height": dot_d,
                "colorKey": "title",
            })
            dh = max(0.45, estimate_textbox_height_in([stage_desc], round(col_w - 0.35, 4), 10.0, line_spacing=1.50, pad_tb_in=0.03))
            prims.append(_textbox(
                f"tl_desc_{idx_m+1}", mx, round(line_y + dot_d + 0.28, 4), round(col_w - 0.35, 4), round(min(1.65, dh), 4), stage_desc,
                10.0, "textSecondary", bold=False, align="left", line_spacing=1.50, tracking_spc=10,
            ))
        _add_footer()

    elif master in ("channel_economics", "cooperation_proposal"):
        _add_running_header()
        # 纯白极简规格表页：统一顶底栏 + 左大标右 1–2 行短事实 + 0.42 in 紧凑成组留白 + 强层级瑞士规格表
        hdr_bottom = _add_split_header(tbl_title_pt, lead_override=subtitle_txt or (bullets[0] if bullets else ""))
        y_cur = round(hdr_bottom + 0.42, 4)

        if imgs and master == "cooperation_proposal":
            img_w = round(usable_w * 0.38, 4)
            gap = 0.48
            tbl_x = round(ml + img_w + gap, 4)
            tbl_w = round(usable_w - img_w - gap, 4)
            prims.append(_image_slot("coop_image", imgs[0], ml, y_cur, img_w, round(content_bottom - y_cur, 4), mode="cover"))
            if table_obj and (table_obj.get("headers") or table_obj.get("rows")):
                _append_table_prim(tbl_x, y_cur, tbl_w, round(max(1.2, content_bottom - y_cur), 4), table_obj)
        else:
            if table_obj and (table_obj.get("headers") or table_obj.get("rows")):
                _append_table_prim(ml, y_cur, usable_w, round(max(1.2, content_bottom - y_cur), 4), table_obj)
        _add_footer()

    else:  # decision_page / process（纯白决策/编号要点页：呼应巨数三栏气质的 48pt 纯黑大编号 01/02/03）
        _add_running_header()
        hdr_bottom = _add_split_header(tbl_title_pt, lead_override=subtitle_txt)
        items = bullets[:5]
        if items and not table_obj:
            n = len(items)
            gap = 0.55 if n <= 3 else 0.36
            col_w = round((usable_w - gap * (n - 1)) / n, 4)
            y_cols = round(max(3.30, hdr_bottom + 0.80), 4)
            for idx_b, raw_item in enumerate(items, 1):
                cx = round(ml + (idx_b - 1) * (col_w + gap), 4)
                prims.append(_textbox(
                    f"decision_idx_{idx_b}", cx, y_cols, col_w, 0.92, f"{idx_b:02d}",
                    num_pt, "title", bold=False, align="left", line_spacing=1.05, tracking_spc=-10,
                ))
                item_head, item_desc = "", raw_item
                if "｜" in raw_item or "：" in raw_item:
                    sep = "｜" if "｜" in raw_item else "："
                    parts_i = raw_item.split(sep, 1)
                    if len(parts_i[0].strip()) <= 16:
                        item_head, item_desc = parts_i[0].strip(), parts_i[1].strip()
                cy = round(y_cols + 1.15, 4)
                if item_head:
                    hh = max(0.28, estimate_textbox_height_in([item_head], col_w, kpi_lbl_pt, line_spacing=1.25, pad_tb_in=0.02))
                    prims.append(_textbox(
                        f"decision_head_{idx_b}", cx, cy, col_w, hh, item_head,
                        kpi_lbl_pt, "title", bold=True, align="left", line_spacing=1.25, tracking_spc=10,
                    ))
                    cy = round(cy + hh + 0.10, 4)
                dh = max(0.40, estimate_textbox_height_in([item_desc], col_w, kpi_sub_pt, line_spacing=1.48, pad_tb_in=0.03))
                prims.append(_textbox(
                    f"decision_item_{idx_b}", cx, cy, col_w, round(min(content_bottom - cy, dh), 4), item_desc,
                    kpi_sub_pt, "textSecondary", bold=False, align="left", line_spacing=1.48, tracking_spc=10,
                ))
        elif table_obj and (table_obj.get("headers") or table_obj.get("rows")):
            y_tbl = round(hdr_bottom + 0.48, 4)
            _append_table_prim(ml, y_tbl, usable_w, round(max(1.2, content_bottom - y_tbl), 4), table_obj)
        _add_footer()

    fp = compute_pure_geometry_topology_hash(prims)
    return {
        "slideNo": sl_clean.get("slideNo", 1),
        "layoutType": master,
        "surface": surface,
        "bgHex": bg_hex,
        "rendererBranch": f"bw_minimal_{master}",
        "primitiveCount": len(prims),
        "geometryTopologyHash": fp,
        "layoutFingerprint": fp,
        "primitives": prims,
        "theme": th,
    }


def build_v3_stdlib_pptx(plan: dict, out_path: Path) -> dict:
    """纯标准库构建 3.0 黑白极简可编辑 OOXML .pptx（香奈儿官网级小字大留白版式）：
    与 compute_bw_minimal_layout_spec 共用同一套实算版面引擎，真实嵌入图片并写关系、绘制原生可编辑表格
    （非均等列宽、宽松内边距、wrap="square"、整列纯数值右对齐、0.5pt #E5E5E5 极细行底线、无彩色表头/斑马条）。
    """
    import zipfile
    from xml.sax.saxutils import escape
    from v2.editorial import bw_minimal_theme, detect_numeric_table_columns, estimate_table_layout

    slides = plan.get("slides") or []
    if not slides:
        raise ValueError("3.0 提案规划缺少 slides 内容")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    theme = bw_minimal_theme()
    pal = dict(theme["palette"])
    if isinstance((plan.get("style") or {}).get("palette"), dict):
        # 仅吸收合法色值，同时保证新增的 4 级灰阶键完整
        for k, v in plan["style"]["palette"].items():
            if isinstance(v, str) and v.startswith("#"):
                pal[k] = v
    zh_font = str((theme["fonts"] or {}).get("zhPrimary") or "PingFang SC")
    en_font = str((theme["fonts"] or {}).get("enPrimary") or "Helvetica Neue")

    p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    ct_ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    EMU = 914400

    def _emu(val: float) -> int:
        return int(round(float(val) * EMU))

    def _hex(key: str, default: str = "333333") -> str:
        raw = str(pal.get(key) or default).lstrip("#").upper()
        return raw if len(raw) == 6 else default

    def _rpr(sz_pt: float, color_hex: str, bold: bool = False, spc: int = 0) -> str:
        b_attr = ' b="1"' if bold else ' b="0"'
        spc_attr = f' spc="{int(spc)}"' if spc else ""
        return (
            f'<a:rPr lang="zh-CN" sz="{int(round(sz_pt * 100))}"{b_attr}{spc_attr}>'
            f'<a:solidFill><a:srgbClr val="{color_hex}"/></a:solidFill>'
            f'<a:latin typeface="{escape(en_font)}"/><a:ea typeface="{escape(zh_font)}"/>'
            '</a:rPr>'
        )

    def _rels(rows: list[tuple[str, str]]) -> bytes:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{pkg_rel}">'
            + "".join(f'<Relationship Id="rId{i}" Type="{r_ns}/{k}" Target="{t}"/>' for i, (k, t) in enumerate(rows, 1))
            + "</Relationships>"
        ).encode("utf-8")

    ns_attr = f'xmlns:p="{p_ns}" xmlns:a="{a_ns}" xmlns:r="{r_ns}"'
    overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
    ]
    pres_rels: list[tuple[str, str]] = [("slideMaster", "slideMasters/slideMaster1.xml")]
    sld_ids: list[str] = []
    parts: dict[str, bytes] = {}
    media_exts: set[str] = set()
    media_counter = 0
    embedded_images = 0
    native_tables = 0
    slide_masters_used: list[str] = []

    for idx, sl in enumerate(slides, 1):
        overrides.append(
            f'<Override PartName="/ppt/slides/slide{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        pres_rels.append(("slide", f"slides/slide{idx}.xml"))
        sld_ids.append(f'<p:sldId id="{255 + idx}" r:id="rId{idx + 1}"/>')

        spec = compute_bw_minimal_layout_spec(sl, theme, total_slides=len(slides))
        slide_masters_used.append(spec["layoutType"])
        s_rels: list[tuple[str, str]] = [("slideLayout", "../slideLayouts/slideLayout1.xml")]
        shapes_xml: list[str] = []
        shape_id = 2

        for prim in spec["primitives"]:
            kind = prim["kind"]
            x, y, w, h = _emu(prim["left"]), _emu(prim["top"]), _emu(prim["width"]), _emu(prim["height"])

            if kind == "rule":
                c_hex = _hex(prim.get("colorKey", "hairline"), "E6E6E6")
                shapes_xml.append(
                    f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Rule_{shape_id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{max(6350, h)}"/></a:xfrm>'
                    f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
                    f'<a:solidFill><a:srgbClr val="{c_hex}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>'
                )
                shape_id += 1

            elif kind == "dot":
                c_hex = _hex(prim.get("colorKey", "title"), "0A0A0A")
                shapes_xml.append(
                    f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Dot_{shape_id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
                    f'<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
                    f'<a:solidFill><a:srgbClr val="{c_hex}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>'
                )
                shape_id += 1

            elif kind == "textbox":
                c_hex = _hex(prim.get("colorKey", "body"), "333333")
                algn = {"left": "l", "center": "ctr", "right": "r"}.get(str(prim.get("align", "left")), "l")
                sz_pt = float(prim.get("sizePt", 11.5))
                bold = bool(prim.get("bold", False))
                spc = int(prim.get("trackingSpc", 0) or 0)
                ls_pct = int(round(float(prim.get("lineSpacing", 1.55)) * 100000))
                runs_spec = prim.get("runs")
                if isinstance(runs_spec, list) and runs_spec:
                    run_xml = []
                    for r_item in runs_spec:
                        r_txt = str(r_item.get("text") or "")
                        if not r_txt:
                            continue
                        r_hex = _hex(str(r_item.get("colorKey") or prim.get("colorKey", "body")), c_hex)
                        r_sz = float(r_item.get("sizePt", sz_pt))
                        r_bold = bool(r_item.get("bold", bold))
                        r_spc = int(r_item.get("trackingSpc", spc) or 0)
                        run_xml.append(f'<a:r>{_rpr(r_sz, r_hex, r_bold, r_spc)}<a:t>{escape(r_txt)}</a:t></a:r>')
                    paras = [
                        f'<a:p><a:pPr algn="{algn}"><a:lnSpc><a:spcPct val="{ls_pct}"/></a:lnSpc></a:pPr>{"".join(run_xml)}</a:p>'
                    ]
                else:
                    paras = []
                    for line in str(prim.get("text") or "").splitlines() or [" "]:
                        paras.append(
                            f'<a:p><a:pPr algn="{algn}"><a:lnSpc><a:spcPct val="{ls_pct}"/></a:lnSpc></a:pPr>'
                            f'<a:r>{_rpr(sz_pt, c_hex, bold, spc)}<a:t>{escape(line)}</a:t></a:r></a:p>'
                        )
                shapes_xml.append(
                    f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{escape(str(prim.get("role", "Text")))}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
                    f'<p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" tIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>{"".join(paras)}</p:txBody></p:sp>'
                )
                shape_id += 1

            elif kind == "bullets":
                c_hex = _hex(prim.get("colorKey", "body"), "555555")
                sz_pt = float(prim.get("sizePt", 9.0))
                spc = int(prim.get("trackingSpc", 0) or 0)
                ls_pct = int(round(float(prim.get("lineSpacing", 1.65)) * 100000))
                spc_aft = int(round(float(prim.get("spaceAfterPt", 6.0)) * 100))
                paras = []
                bullets_list = list(prim.get("bullets") or [])
                for b_idx, b in enumerate(bullets_list):
                    aft_xml = f'<a:spcAft><a:spcPts val="{spc_aft}"/></a:spcAft>' if b_idx < len(bullets_list) - 1 else ""
                    paras.append(
                        f'<a:p><a:pPr algn="l"><a:lnSpc><a:spcPct val="{ls_pct}"/></a:lnSpc>{aft_xml}</a:pPr>'
                        f'<a:r>{_rpr(sz_pt, c_hex, False, spc)}<a:t>{escape(str(b))}</a:t></a:r></a:p>'
                    )
                if not paras:
                    paras.append(f'<a:p><a:r>{_rpr(sz_pt, c_hex, False, spc)}<a:t> </a:t></a:r></a:p>')
                shapes_xml.append(
                    f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{escape(str(prim.get("role", "Bullets")))}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                    f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
                    f'<p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" tIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>{"".join(paras)}</p:txBody></p:sp>'
                )
                shape_id += 1

            elif kind == "image_slot":
                pl = prim.get("placement") or {}
                if pl.get("action") == "place_image" and pl.get("path") and Path(pl["path"]).is_file():
                    img_p = Path(pl["path"])
                    ext = img_p.suffix.lower().lstrip(".") or "png"
                    if ext == "jpg":
                        ext = "jpeg"
                    media_exts.add(ext)
                    media_counter += 1
                    media_name = f"image{media_counter}.{ext}"
                    parts[f"ppt/media/{media_name}"] = img_p.read_bytes()
                    s_rels.append(("image", f"../media/{media_name}"))
                    r_id = f"rId{len(s_rels)}"
                    ix, iy, iw, ih = _emu(pl["left"]), _emu(pl["top"]), _emu(pl["width"]), _emu(pl["height"])
                    crop = pl.get("crop") or {}
                    src_attrs = ""
                    if any(crop.values()):
                        src_attrs = (
                            f' l="{int(round(float(crop.get("left", 0)) * 100000))}"'
                            f' t="{int(round(float(crop.get("top", 0)) * 100000))}"'
                            f' r="{int(round(float(crop.get("right", 0)) * 100000))}"'
                            f' b="{int(round(float(crop.get("bottom", 0)) * 100000))}"'
                        )
                    shapes_xml.append(
                        f'<p:pic><p:nvPicPr><p:cNvPr id="{shape_id}" name="Image_{media_counter}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                        f'<p:blipFill><a:blip r:embed="{r_id}"/><a:srcRect{src_attrs}/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                        f'<p:spPr><a:xfrm><a:off x="{ix}" y="{iy}"/><a:ext cx="{iw}" cy="{ih}"/></a:xfrm>'
                        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
                    )
                    embedded_images += 1
                    shape_id += 1
                else:
                    # 缺图时以极细灰线留白框占位，注明待补，绝不静默丢弃
                    lbl = escape(str(pl.get("label") or "待补实拍或设计图"))
                    line_hex = _hex("hairline", "E5E5E5")
                    sec_hex = _hex("textSecondary", "767676")
                    shapes_xml.append(
                        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Placeholder_{shape_id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
                        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
                        f'<a:ln w="6350"><a:solidFill><a:srgbClr val="{line_hex}"/></a:solidFill></a:ln></p:spPr>'
                        f'<p:txBody><a:bodyPr wrap="square" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/>'
                        f'<a:r>{_rpr(9.5, sec_hex, False)}<a:t>{lbl}</a:t></a:r></a:p></p:txBody></p:sp>'
                    )
                    shape_id += 1

            elif kind == "table":
                tbl = prim.get("table") or {}
                headers = list(tbl.get("headers") or [])
                rows = list(tbl.get("rows") or [])
                n_cols = max(1, len(headers) or (len(rows[0]) if rows else 1))
                all_rows = ([headers] if headers else []) + rows

                t_layout = prim.get("tableLayout") or estimate_table_layout(
                    headers, rows, float(prim["width"]), float(prim["height"]),
                    font_size_pt=float(prim.get("fontSizePt", 9.0)),
                    header_font_size_pt=float(prim.get("headerFontSizePt", 8.8)),
                    line_spacing=1.32,
                )
                col_widths_emu = [_emu(cw_in) for cw_in in t_layout["colWidthsIn"]]
                if len(col_widths_emu) == n_cols:
                    col_widths_emu[-1] = max(1, w - sum(col_widths_emu[:-1]))
                else:
                    col_widths_emu = [w // n_cols] * n_cols
                    col_widths_emu[-1] = w - sum(col_widths_emu[:-1])

                row_heights_emu = [max(329184, _emu(rh_in)) for rh_in in t_layout["rowHeightsIn"]]
                if len(row_heights_emu) != len(all_rows):
                    row_heights_emu = [max(365760, h // max(1, len(all_rows)))] * len(all_rows)
                total_tbl_h_emu = sum(row_heights_emu)

                mar_lr = max(114300, int(t_layout.get("marLrEmu", 127000)))
                mar_tb = max(88900, int(t_layout.get("marTbEmu", 107950)))
                body_sz = float(t_layout.get("bodyFontPt", 9.0))
                hdr_sz = float(t_layout.get("headerFontPt", 8.8))
                tbl_ls_pct = int(round(float(t_layout.get("lineSpacing", 1.32)) * 100000))

                hdr_line_hex = _hex("headerRule", "111111")
                row_line_hex = _hex("hairline", "E3E3E3")
                foot_line_hex = _hex("footerRule", "BFBFBF")
                hl_bg_hex = _hex("tableHighlightBg", "F4F4F4")
                hdr_hex = _hex("tableHeader", "111111")
                first_col_hex = _hex("tableFirstCol", "111111")
                num_col_hex = _hex("title", "111111")
                cell_hex = _hex("tableText", "4A4A4A")
                grid_xml = "".join(f'<a:gridCol w="{cw_e}"/>' for cw_e in col_widths_emu)

                # 按整列判定纯数值列：仅整列数据行均为纯数值型时整列（含表头）右对齐，含中文描述一律整列左对齐
                numeric_cols = detect_numeric_table_columns(rows, n_cols)
                explicit_hl = set(int(i) for i in (tbl.get("highlightRows") or []))
                hl_keywords = ("本系列", "合计", "总计", "推荐")
                tr_xml_list = []
                last_r_idx = len(all_rows) - 1
                for r_idx, row_vals in enumerate(all_rows):
                    is_hdr = bool(headers) and r_idx == 0
                    data_idx = (r_idx - 1) if headers else r_idx
                    first_cell = str(row_vals[0]).strip() if row_vals else ""
                    is_hl = (not is_hdr) and (
                        (data_idx in explicit_hl)
                        or any(kw in first_cell for kw in hl_keywords)
                    )
                    cur_sz = hdr_sz if is_hdr else body_sz
                    cur_spc = 40 if is_hdr else 10
                    # 表头下方 1.25pt 纯黑实线 #111111；表底行 0.75pt 深灰收口线 #BFBFBF；行间 0.5pt #E3E3E3
                    if is_hdr:
                        b_w, b_hex = "15875", hdr_line_hex
                    elif r_idx == last_r_idx:
                        b_w, b_hex = "9525", foot_line_hex
                    else:
                        b_w, b_hex = "6350", row_line_hex
                    fill_xml = f'<a:solidFill><a:srgbClr val="{hl_bg_hex}"/></a:solidFill>' if is_hl else '<a:noFill/>'
                    tcs = []
                    for c_idx in range(n_cols):
                        val_s = str(row_vals[c_idx]) if c_idx < len(row_vals) else ""
                        algn = "r" if c_idx in numeric_cols else "l"
                        # 三级视觉权重：表头纯黑粗 / 重点行纯黑粗 / 首列纯黑粗 / 纯数值列纯黑常规 / 中间说明列深灰常规
                        if is_hdr:
                            cur_hex, cur_bold = hdr_hex, True
                        elif is_hl:
                            cur_hex, cur_bold = "000000", True
                        elif c_idx == 0:
                            cur_hex, cur_bold = first_col_hex, True
                        elif c_idx in numeric_cols:
                            cur_hex, cur_bold = num_col_hex, False
                        else:
                            cur_hex, cur_bold = cell_hex, False
                        # 首列贴齐左网格轴、末列贴齐右网格轴（高亮行保留微量左右留白使灰底舒展）
                        c_mar_l = (63500 if is_hl else 0) if c_idx == 0 else mar_lr
                        c_mar_r = (63500 if is_hl else 0) if c_idx == n_cols - 1 else mar_lr
                        tc_pr = (
                            f'<a:tcPr marL="{c_mar_l}" marR="{c_mar_r}" marT="{mar_tb}" marB="{mar_tb}" anchor="ctr">'
                            '<a:lnL><a:noFill/></a:lnL><a:lnR><a:noFill/></a:lnR><a:lnT><a:noFill/></a:lnT>'
                            f'<a:lnB w="{b_w}"><a:solidFill><a:srgbClr val="{b_hex}"/></a:solidFill></a:lnB>'
                            f'{fill_xml}</a:tcPr>'
                        )
                        tcs.append(
                            f'<a:tc><a:txBody><a:bodyPr wrap="square"/><a:lstStyle/>'
                            f'<a:p><a:pPr algn="{algn}"><a:lnSpc><a:spcPct val="{tbl_ls_pct}"/></a:lnSpc></a:pPr>'
                            f'<a:r>{_rpr(cur_sz, cur_hex, cur_bold, cur_spc)}<a:t>{escape(val_s)}</a:t></a:r>'
                            f'</a:p></a:txBody>{tc_pr}</a:tc>'
                        )
                    tr_xml_list.append(f'<a:tr h="{row_heights_emu[r_idx]}">{"".join(tcs)}</a:tr>')
                shapes_xml.append(
                    f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="Table_{shape_id}"/>'
                    '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
                    f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{total_tbl_h_emu}"/></p:xfrm>'
                    '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
                    f'<a:tbl><a:tblPr firstRow="0" bandRow="0" bandCol="0"/><a:tblGrid>{grid_xml}</a:tblGrid>{"".join(tr_xml_list)}</a:tbl>'
                    '</a:graphicData></a:graphic></p:graphicFrame>'
                )
                native_tables += 1
                shape_id += 1

        bg_hex = str(spec.get("bgHex") or _hex("bg", "FFFFFF")).lstrip("#").upper()
        slide_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld {ns_attr}><p:cSld>'
            f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg_hex}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            + "".join(shapes_xml)
            + "</p:spTree></p:cSld></p:sld>"
        ).encode("utf-8")
        parts[f"ppt/slides/slide{idx}.xml"] = slide_xml
        parts[f"ppt/slides/_rels/slide{idx}.xml.rels"] = _rels(s_rels)

    ext_defaults = [
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
    ]
    for ext in sorted(media_exts):
        ct = "image/png" if ext == "png" else "image/jpeg" if ext in ("jpeg", "jpg") else f"image/{ext}"
        ext_defaults.append(f'<Default Extension="{ext}" ContentType="{ct}"/>')
    parts["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{ct_ns}">'
        + "".join(ext_defaults)
        + "".join(overrides)
        + "</Types>"
    ).encode("utf-8")
    parts["_rels/.rels"] = _rels([("officeDocument", "ppt/presentation.xml")])
    parts["ppt/_rels/presentation.xml.rels"] = _rels(pres_rels)
    parts["ppt/presentation.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation {ns_attr}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f'<p:sldIdLst>{"".join(sld_ids)}</p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    ).encode("utf-8")
    parts["ppt/slideLayouts/slideLayout1.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldLayout {ns_attr}><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        "</p:spTree></p:cSld></p:sldLayout>"
    ).encode("utf-8")
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = _rels([("slideMaster", "../slideMasters/slideMaster1.xml")])
    parts["ppt/slideMasters/slideMaster1.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldMaster {ns_attr}><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>'
    ).encode("utf-8")
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _rels([("slideLayout", "../slideLayouts/slideLayout1.xml")])

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for k, v in parts.items():
            zf.writestr(k, v)
    return {
        "passed": True,
        "outputPath": str(out_path),
        "slideCount": len(slides),
        "embeddedImages": embedded_images,
        "nativeTables": native_tables,
        "mastersUsed": slide_masters_used,
        "theme": "bw-minimal-v3",
        "bytes": out_path.stat().st_size,
        "pptxSha256": sha256_file(out_path),
        "engine": "stdlib-ooxml-bw-minimal-v3",
    }


def export_same_source_pdf(pptx_path: Path, pdf_path: Path | None = None) -> dict:
    """由已生成 PPTX 通过 LibreOffice (soffice) 导出同源 PDF；无 soffice 时优雅降级返回状态。"""
    import subprocess
    import tempfile

    soffice = shutil.which("soffice") or (
        "/Applications/LibreOffice.app/Contents/MacOS/soffice"
        if Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").is_file()
        else None
    )
    target_pdf = pdf_path or pptx_path.with_suffix(".pdf")
    if not soffice or os.environ.get("JEWELRY_FORCE_NO_SOFFICE") == "1":
        return {"exported": False, "status": "DEGRADED_NO_SOFFICE", "pdfPath": str(target_pdf)}
    target_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target_pdf.parent) as profile:
        env = os.environ.copy()
        if sys.platform == "darwin":
            env.update(SAL_USE_VCLPLUGIN="osx", LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8")
        proc = subprocess.run(
            [soffice, "-env:UserInstallation=" + Path(profile).resolve().as_uri(),
             "--headless", "--convert-to", "pdf", "--outdir", str(target_pdf.parent), str(pptx_path)],
            capture_output=True, text=True, check=False, env=env,
        )
    generated = target_pdf.parent / f"{pptx_path.stem}.pdf"
    if proc.returncode != 0 or not generated.is_file():
        return {"exported": False, "status": "PDF_EXPORT_FAILED", "detail": (proc.stderr or proc.stdout).strip()[:200]}
    if generated.resolve() != target_pdf.resolve():
        generated.replace(target_pdf)
    return {"exported": True, "status": "EXPORTED", "pdfPath": str(target_pdf), "pdfSha256": sha256_file(target_pdf)}


def detect_runtime_env(plan_path: str = "deck-plan.json", out_path: str = "collection-deck.pptx") -> dict:
    """Real import verification for python-pptx / lxml / Pillow (no blind find_spec trust)."""
    forced_missing = os.environ.get("JEWELRY_FORCE_NO_PPTX") == "1"
    import_errors: dict[str, str] = {}

    def _real_import(mod_name: str, check_attr: str | None = None) -> bool:
        if forced_missing:
            return False
        try:
            mod = __import__(mod_name, fromlist=[check_attr] if check_attr else [])
            if check_attr and not hasattr(mod, check_attr):
                import_errors[mod_name] = f"missing attribute {check_attr}"
                return False
            return True
        except Exception as exc:
            import_errors[mod_name] = f"{type(exc).__name__}: {exc}"
            return False

    has_pptx = _real_import("pptx", "Presentation")
    has_lxml = _real_import("lxml.etree", "Element")
    has_pil = _real_import("PIL.Image", "open")
    uv_bin = shutil.which("uv")
    script_rel = "scripts/jewelry_pptx_build.py"
    rec_cmd = (
        f"uv run --python 3.12 --with python-pptx python3 -B {script_rel} --plan {plan_path} --out {out_path}"
        if uv_bin
        else f"python3 -m pip install python-pptx && python3 -B {script_rel} --plan {plan_path} --out {out_path}"
    )
    missing = [name for name, ok in (("python-pptx", has_pptx), ("lxml", has_lxml), ("Pillow", has_pil)) if not ok]
    for module,attr in (("xlsxwriter","Workbook"),("typing_extensions","Self"),("pptx.chart.data","XyChartData")):
        if not _real_import(module,attr):
            missing.append(module)
    ready = not missing
    return {
        "passed": ready,
        "degraded": not ready,
        "deliveryReady": ready,
        "verifiedChecks": ["runtime_real_import_probe"] if ready else [],
        "skippedChecks": [] if ready else ["native_pptx_render"],
        "status": "READY" if ready else "RUNTIME_MISSING",
        "pythonExecutable": sys.executable,
        "pythonVersion": sys.version.split()[0],
        "pythonPptxAvailable": has_pptx,
        "lxmlAvailable": has_lxml,
        "pillowAvailable": has_pil,
        "importErrors": import_errors,
        "uvAvailable": uv_bin is not None,
        "missing": missing,
        "recommendedCommand": rec_cmd,
    }


def probe_image_wh(img_path: Path) -> tuple[int, int] | None:
    if not img_path.is_file():
        return None
    data = img_path.read_bytes()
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


def friendly_whitespace_label(raw_path: str) -> str:
    stem = Path(raw_path).stem.lower() if raw_path else ""
    for key, label in FRIENDLY_VIEW_LABELS.items():
        if key in stem:
            return label
    return "系列主视觉留白构图区"


def compute_plan_content_sha256(plan: dict, asset_hashes: dict[str, str] | None = None) -> str:
    """Canonical SHA-256 digest over deck plan visible content, layout, status, style & referenced media digests."""
    ah = {
        str(k): str(v).lower()
        for k, v in (asset_hashes if asset_hashes is not None else (plan.get("assetHashes") or {})).items()
    }
    norm_slides = []
    for sl in plan.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        norm_imgs = []
        for ref in sl.get("imageRefs") or []:
            if not isinstance(ref, dict):
                continue
            rpath = str(ref.get("path") or "")
            norm_imgs.append({
                "role": str(ref.get("role") or ""),
                "path": rpath,
                "exists": bool(ref.get("exists")),
                "assetTier": str(ref.get("assetTier") or ""),
                "sourceId": str(ref.get("sourceId") or ""),
                "sha256": ah.get(rpath, ""),
            })
        norm_slides.append({
            "slideNo": sl.get("slideNo"),
            "layoutType": sl.get("layoutType"),
            "chapterCode": sl.get("chapterCode"),
            "kicker": sl.get("kicker"),
            "title": sl.get("title"),
            "subtitle": sl.get("subtitle"),
            "bullets": sl.get("bullets"),
            "columnTitles": sl.get("columnTitles"),
            "kpis": sl.get("kpis"),
            "table": sl.get("table"),
            **({"chartSpec": sl["chartSpec"]} if "chartSpec" in sl else {}),
            "checkStatus": sl.get("checkStatus"),
            "notesSource": sl.get("notesSource"),
            "notesSummary": sl.get("notesSummary"),
            "imageRefs": norm_imgs,
            **({"editorial":sl["editorial"]} if "editorial" in sl else {}),
        })
    style = plan.get("style") or {}
    payload = {
        "deckType": plan.get("deckType"),
        "mode": plan.get("mode"),
        "buildState": plan.get("buildState"),
        "prototypeVariant": plan.get("prototypeVariant"),
        "collectionTitle": (plan.get("collectionMeta") or {}).get("collectionTitle"),
        "sourceSkuOrder": plan.get("sourceSkuOrder") or [],
        "style": {
            "routingLevel": style.get("routingLevel"),
            "basePresetId": style.get("basePresetId"),
            "palette": style.get("palette"),
            "typography": style.get("typography"),
            "layoutStyle": style.get("layoutStyle"),
        },
        "slides": norm_slides,
        **({"edition":plan["edition"]} if "edition" in plan else {}),
        **({"backfill":plan["backfill"]} if "backfill" in plan else {}),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_preview_lock(plan: dict, plan_path: Path, lock_path_arg: Path | None = None) -> dict:
    """Five-layer live recomputation preview lock verifier (P0-R05 / Decision 3A):
    Recomputes live style-preview.html SHA-256, live referenced media asset SHA-256s, live upstream inputHashes,
    and canonical live planContentSha256 (NEVER trusts historical self-reported digest fields inside deck-plan.json).
    """
    errors: list[str] = []
    warnings: list[str] = []
    try:
        backfill.recheck(plan)
    except (KeyError,ValueError,OSError,TypeError,AttributeError,ArithmeticError,IndexError) as exc:
        errors.append("[XDECK-01] "+str(exc))
    gate = plan.get("previewLockGate") or {}
    lock_file = (
        lock_path_arg.expanduser().resolve()
        if lock_path_arg
        else (plan_path.parent / str(gate.get("lockFileName") or "style-preview.lock.json"))
    )

    if not lock_file.is_file():
        errors.append(f"[PREVIEW_LOCK_MISSING] 缺少风格样张锁版回执：{lock_file}（请先审核 style-preview.html 并签署回执，或草稿调试传 --skip-preview-lock）")
        return {"passed": False, "lockPath": str(lock_file), "errors": errors, "warnings": warnings}

    try:
        lock = json.loads(lock_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"[PREVIEW_LOCK_INVALID] 锁版回执 JSON 解析失败：{exc}")
        return {"passed": False, "lockPath": str(lock_file), "errors": errors, "warnings": warnings}

    if not isinstance(lock, dict) or lock.get("approved") is not True:
        errors.append("[PREVIEW_LOCK_NOT_APPROVED] style-preview.lock.json 中 approved 必须为 true")

    approver = str(lock.get("approvedBy") or "").strip()
    if not approver or approver.upper() in ("TBD", "TODO", "N/A", "待签"):
        errors.append("[PREVIEW_LOCK_APPROVER_MISSING] style-preview.lock.json 缺少真实 approvedBy 签字人")

    adate = str(lock.get("approvedDate") or "").strip()
    try:
        if date.fromisoformat(adate)>date.today():
            raise ValueError("未来签署")
    except ValueError:
        errors.append(f"[PREVIEW_LOCK_DATE_INVALID] style-preview.lock.json 缺少合法 ISO approvedDate：{adate!r}")

    # 1. Verify style-preview.html live SHA-256 against both plan and lock receipt
    expected_html_sha = str(gate.get("previewHtmlSha256") or "").strip().lower()
    lock_html_sha = str(lock.get("previewHtmlSha256") or "").strip().lower()
    preview_html_path = Path(str((plan.get("artifacts") or {}).get("previewHtml") or (plan_path.parent / "style-preview.html")))
    if not preview_html_path.is_file():
        errors.append(f"[PREVIEW_HTML_MISSING] 缺少 style-preview.html：{preview_html_path}")
    else:
        live_html_sha = sha256_file(preview_html_path).lower()
        if not SHA256_HEX_RE.match(lock_html_sha) or lock_html_sha != live_html_sha:
            errors.append(
                f"[PREVIEW_LOCK_HASH_MISMATCH] style-preview.html 实时 SHA-256 ({live_html_sha[:12]}) 与锁版回执 ({lock_html_sha[:12]}) 不一致"
            )
        if not SHA256_HEX_RE.match(expected_html_sha) or expected_html_sha != live_html_sha:
            errors.append(
                f"[PREVIEW_LOCK_HASH_MISMATCH] style-preview.html 与 deck-plan.json 登记哈希 ({expected_html_sha[:12]}) 缺失或不一致"
            )

    # 2. Require non-empty inputHashes manifest & valid lock digests (blocks empty-manifest bypass)
    recorded_hashes = plan.get("inputHashes")
    recorded_asset_hashes = plan.get("assetHashes") if isinstance(plan.get("assetHashes"), dict) else {}
    if not isinstance(recorded_hashes, dict) or not recorded_hashes:
        errors.append("[PREVIEW_LOCK_MANIFEST_MISSING] deck-plan.json 缺少非空 inputHashes 摘要清单，无法核验真锁版")
        recorded_hashes = {}

    lock_inputs_sha = str(lock.get("planInputsSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(lock_inputs_sha):
        errors.append("[PREVIEW_LOCK_UPSTREAM_DRIFT] style-preview.lock.json 缺少合法 64 位 planInputsSha256 摘要")

    lock_content_sha = str(lock.get("planContentSha256") or "").strip().lower()
    if not SHA256_HEX_RE.match(lock_content_sha):
        errors.append("[PREVIEW_LOCK_CONTENT_DIGEST_MISSING] style-preview.lock.json 缺少合法 64 位 planContentSha256 计划正文摘要")

    # 3. Live recompute ALL referenced media assets + detect untracked or swapped images (e.g., transparent PNG swap)
    live_asset_hashes: dict[str, str] = {}
    untracked_assets: list[str] = []
    drifted_assets: list[str] = []
    referenced_paths: set[str] = set()
    for sl in plan.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        for ref in sl.get("imageRefs") or []:
            if not isinstance(ref, dict):
                continue
            rpath = str(ref.get("path") or "").strip()
            if not rpath:
                continue
            fp = Path(rpath)
            if ref.get("exists") or fp.is_file():
                referenced_paths.add(rpath)
                if not fp.is_file():
                    drifted_assets.append(f"{fp.name}(缺失)")
                    continue
                cur_sha = sha256_file(fp).lower()
                live_asset_hashes[rpath] = cur_sha
                reg_sha = str(recorded_asset_hashes.get(rpath) or recorded_hashes.get(rpath) or "").strip().lower()
                if not reg_sha:
                    untracked_assets.append(fp.name)
                elif reg_sha != cur_sha:
                    drifted_assets.append(f"{fp.name}(已替换/篡改)")

    for rpath, reg_sha in recorded_asset_hashes.items():
        if rpath in referenced_paths:
            continue
        fp = Path(str(rpath))
        if not fp.is_file():
            drifted_assets.append(f"{fp.name}(登记资产缺失)")
        else:
            cur_sha = sha256_file(fp).lower()
            live_asset_hashes[str(rpath)] = cur_sha
            if cur_sha != str(reg_sha).strip().lower():
                drifted_assets.append(f"{fp.name}(登记资产已篡改)")

    if untracked_assets:
        errors.append(
            f"[PREVIEW_LOCK_UNTRACKED_ASSET] 计划中存在未纳入锁版摘要清单的媒体资产（疑似换图）：{', '.join(sorted(set(untracked_assets))[:6])}"
        )
    if drifted_assets:
        errors.append(
            f"[PREVIEW_LOCK_ASSET_DRIFT] 引用媒体资产自锁版后已被替换或缺失，旧锁版自动失效：{', '.join(drifted_assets[:6])}"
        )

    # 4. Live recompute ALL upstream inputHashes & verify live planInputsSha256 against lock receipt
    if recorded_hashes:
        live_input_hashes: dict[str, str] = {}
        drifted_inputs: list[str] = []
        for fstr, old_sha in recorded_hashes.items():
            fp = Path(str(fstr))
            if not fp.is_file():
                drifted_inputs.append(f"{fp.name}(缺失)")
                live_input_hashes[str(fstr)] = ""
            else:
                cur_sha = sha256_file(fp).lower()
                live_input_hashes[str(fstr)] = cur_sha
                if cur_sha != str(old_sha).strip().lower():
                    drifted_inputs.append(f"{fp.name}(已变更)")
        if drifted_inputs:
            errors.append(
                f"[PREVIEW_LOCK_UPSTREAM_DRIFT] 上游输入文件自大纲生成后已变更，旧锁版自动失效：{', '.join(drifted_inputs[:6])}"
            )
        live_inputs_sha = sha256_bytes(json.dumps(live_input_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8")).lower()
        if SHA256_HEX_RE.match(lock_inputs_sha) and live_inputs_sha != lock_inputs_sha:
            errors.append(
                f"[PREVIEW_LOCK_UPSTREAM_DRIFT] 实时重算 planInputsSha256 ({live_inputs_sha[:12]}) 与锁版回执 ({lock_inputs_sha[:12]}) 不一致，请重新锁版"
            )

    # 5. Live recompute canonical planContentSha256 (blocks title/body/table/layout/style tampering inside deck-plan.json)
    live_content_sha = compute_plan_content_sha256(plan, live_asset_hashes).lower()
    if SHA256_HEX_RE.match(lock_content_sha) and live_content_sha != lock_content_sha:
        errors.append(
            f"[PREVIEW_LOCK_CONTENT_DRIFT] 规范化计划正文实时摘要 ({live_content_sha[:12]}) 与锁版回执 ({lock_content_sha[:12]}) 不一致（疑似篡改标题/正文/表格/版式/素材）"
        )
    gate_content_sha = str(gate.get("planContentSha256") or "").strip().lower()
    if gate_content_sha and live_content_sha != gate_content_sha:
        errors.append(
            f"[PREVIEW_LOCK_CONTENT_DRIFT] deck-plan.json 实时正文摘要 ({live_content_sha[:12]}) 与内嵌 previewLockGate ({gate_content_sha[:12]}) 不一致"
        )

    return {
        "passed": len(errors) == 0,
        "lockPath": str(lock_file),
        "approvedBy": approver,
        "approvedDate": adate,
        "liveContentSha256": live_content_sha,
        "errors": errors,
        "warnings": warnings,
    }


def compute_image_placement(
    img_ref: dict | None,
    left: float,
    top: float,
    box_w: float,
    box_h: float,
    mode: str = "contain",
) -> dict:
    raw_path = str((img_ref or {}).get("path", "")).strip()
    img_p = Path(raw_path) if raw_path else None
    if img_p is None or not img_p.is_file():
        return {
            "action": "whitespace_frame",
            "mode": mode,
            "role": (img_ref or {}).get("role", ""),
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "label": friendly_whitespace_label(raw_path),
            "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
            "aspectDriftPct": 0.0,
        }

    wh = probe_image_wh(img_p)
    if not wh or wh[0] <= 0 or wh[1] <= 0:
        return {
            "action": "whitespace_frame",
            "mode": mode,
            "role": (img_ref or {}).get("role", ""),
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "label": friendly_whitespace_label(raw_path),
            "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
            "aspectDriftPct": 0.0,
        }

    iw, ih = float(wh[0]), float(wh[1])
    nat_ratio = iw / ih
    box_ratio = box_w / box_h

    if mode == "cover":
        crop = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
        if nat_ratio > box_ratio:
            trim = (1.0 - (box_ratio / nat_ratio)) / 2.0
            crop["left"] = round(trim, 6)
            crop["right"] = round(trim, 6)
        elif nat_ratio < box_ratio:
            trim = (1.0 - (nat_ratio / box_ratio)) / 2.0
            crop["top"] = round(trim, 6)
            crop["bottom"] = round(trim, 6)
        eff_w = iw * (1.0 - crop["left"] - crop["right"])
        eff_h = ih * (1.0 - crop["top"] - crop["bottom"])
        eff_ratio = eff_w / eff_h if eff_h > 0 else box_ratio
        drift_pct = round(abs(box_ratio - eff_ratio) / eff_ratio * 100.0, 4)
        return {
            "action": "place_image",
            "mode": "cover",
            "role": (img_ref or {}).get("role", ""),
            "path": str(img_p),
            "left": round(left, 4),
            "top": round(top, 4),
            "width": round(box_w, 4),
            "height": round(box_h, 4),
            "crop": crop,
            "aspectDriftPct": drift_pct,
        }

    scale = min(box_w / iw, box_h / ih)
    draw_w, draw_h = iw * scale, ih * scale
    dx = left + (box_w - draw_w) / 2.0
    dy = top + (box_h - draw_h) / 2.0
    placed_ratio = draw_w / draw_h if draw_h > 0 else nat_ratio
    drift_pct = round(abs(placed_ratio - nat_ratio) / nat_ratio * 100.0, 4)
    return {
        "action": "place_image",
        "mode": "contain",
        "role": (img_ref or {}).get("role", ""),
        "path": str(img_p),
        "left": round(dx, 4),
        "top": round(dy, 4),
        "width": round(draw_w, 4),
        "height": round(draw_h, 4),
        "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
        "aspectDriftPct": drift_pct,
    }


def estimate_text_height_pt(text: str, box_w_pt: float, font_pt: float, line_spacing: float = 1.4, space_after_pt: float = 0.0, tracking: float = 0.0) -> float:
    if not text.strip() or box_w_pt <= 1.0:
        return 0.0
    usable_w = max(font_pt, box_w_pt - 10.0)
    paras = text.splitlines()
    total_h = 0.0
    for idx, para in enumerate(paras):
        if not para.strip():
            total_h += font_pt * line_spacing
            continue
        cjk_n = len(re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", para))
        other_n = max(0, len(para) - cjk_n)
        est_w = cjk_n * font_pt * 1.02 + other_n * font_pt * 0.56 + max(0,len(para)-1)*tracking
        lines = max(1, math.ceil(est_w / usable_w))
        total_h += lines * font_pt * line_spacing
        if idx < len(paras) - 1:
            total_h += space_after_pt
    return total_h


def _extract_kpis_for_slide(sl: dict) -> list[dict]:
    explicit = sl.get("kpis")
    if isinstance(explicit, list) and explicit:
        return [
            {
                "value": str(item.get("value", "[UNKNOWN]"))[:14],
                "label": str(item.get("label", "核心指标"))[:18],
                "note": str(item.get("note", ""))[:24],
            }
            for item in explicit[:4]
        ]

    cards: list[dict] = []
    bullets = sl.get("bullets") or []
    for idx, b in enumerate(bullets[:3], 1):
        m = KPI_TOKEN_RE.search(b)
        val = m.group(0).strip() if (m and m.group(0).strip()) else "[UNKNOWN]"
        parts = re.split(r"[：:|]", b, maxsplit=1)
        label = parts[0].strip()[:14] if parts else f"指标 {idx:02d}"
        note = (parts[1].strip() if len(parts) > 1 else b)[:22]
        cards.append({"value": val[:14], "label": label, "note": note})
    while len(cards) < 3:
        n = len(cards) + 1
        cards.append({"value": "[UNKNOWN]", "label": f"指标 {n:02d}", "note": "待补实测数据"})
    return cards[:4]


def _rect(role: str, left: float, top: float, width: float, height: float, fill_key: str, line_key: str | None = "hairline", line_pt: float = 0.5) -> dict:
    return {
        "kind": "rect",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "fillKey": fill_key,
        "lineKey": line_key,
        "linePt": line_pt,
    }


def _textbox(
    role: str,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    size_pt: float,
    color_key: str,
    bold: bool = False,
    align: str = "left",
    is_title: bool = False,
    line_spacing: float = 1.38,
    tracking_spc: int = 0,
) -> dict:
    return {
        "kind": "textbox",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "text": text,
        "sizePt": size_pt,
        "colorKey": color_key,
        "bold": bold,
        "align": align,
        "isTitle": is_title,
        "lineSpacing": line_spacing,
        "trackingSpc": int(tracking_spc),
    }


def _bullets_box(
    role: str,
    left: float,
    top: float,
    width: float,
    height: float,
    bullets: list[str],
    size_pt: float = 9.0,
    color_key: str = "body",
    line_spacing: float = 1.65,
    space_after_pt: float = 6.0,
    tracking_spc: int = 0,
) -> dict:
    return {
        "kind": "bullets",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "bullets": bullets,
        "sizePt": size_pt,
        "colorKey": color_key,
        "lineSpacing": line_spacing,
        "spaceAfterPt": space_after_pt,
        "trackingSpc": int(tracking_spc),
    }


def _image_slot(role: str, img_ref: dict | None, left: float, top: float, width: float, height: float, mode: str = "contain") -> dict:
    return {
        "kind": "image_slot",
        "role": role,
        "left": round(left, 4),
        "top": round(top, 4),
        "width": round(width, 4),
        "height": round(height, 4),
        "placement": compute_image_placement(img_ref, left, top, width, height, mode=mode),
    }


def compute_pure_geometry_topology_hash(primitives: list[dict]) -> str:
    """Pure geometric topology hash: strictly EXCLUDES rendererBranch and role names!"""
    geom_tuples = sorted(
        (
            str(p["kind"]),
            round(float(p["left"]), 2),
            round(float(p["top"]), 2),
            round(float(p["width"]), 2),
            round(float(p["height"]), 2),
        )
        for p in primitives
        if p.get("role") not in ("header_kicker", "header_title", "header_run_left", "header_run_mid", "header_run_right", "brand_logo", "page_num", "page_mid", "page_folio")
    )
    payload = json.dumps(geom_tuples, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def compute_slide_layout_spec(sl: dict, pal: dict, layout_style: dict, presets_cfg: dict | None = None) -> dict:
    """SSOT-driven DrawingML slide geometry builder with 8 overflow & safe-margin fixes."""
    if "editorial" in sl:
        from v2.editorial import primitives
        return primitives(sl)
    if sl.get("bwMaster") or (isinstance(layout_style, dict) and layout_style.get("bwMinimal")):
        return compute_bw_minimal_layout_spec(sl)
    cfg = presets_cfg or load_presets()
    canvas = cfg["canvas"]
    margin = canvas["safeMarginIn"]
    geom = cfg.get("layoutGeometry") or {}

    left_m = float(margin["left"])       # 0.75
    right_m = float(margin["right"])     # 0.75
    top_m = float(margin["top"])         # 0.65
    bottom_m = float(margin["bottom"])   # 0.55
    usable_w = round(float(canvas["widthIn"]) - left_m - right_m, 4)   # 11.833
    safe_bottom = round(float(canvas["heightIn"]) - bottom_m, 4)       # 6.95

    kicker_top = float(geom.get("headerKickerTopIn", top_m))
    kicker_h = float(geom.get("headerKickerHeightIn", 0.28))
    title_top = float(geom.get("headerTitleTopIn", 0.96))
    title_h = float(geom.get("headerTitleHeightIn", 0.64))
    content_top = float(geom.get("contentTopIn", 1.74))
    content_bottom = float(geom.get("contentBottomMaxIn", 6.64))
    page_num_top = float(geom.get("pageNumTopIn", 6.68))
    page_num_h = float(geom.get("pageNumHeightIn", 0.26))

    lt = str(sl.get("layoutType", ""))
    hairline_pt = float(layout_style.get("hairlinePt", 0.5))
    prims: list[dict] = []
    bullets = list(sl.get("bullets") or [])

    branch = lt
    dark = lt in ("section_divider", "full_bleed_hero")
    def text(role, x, y, w, h, value, size=13, align="left", color="textPrimary", spacing=1.4, tracking=0, bold=False):
        if value:
            prims.append(dict(_textbox(role, x, y, w, h, str(value), size, color, bold=bold,
                           align=align, line_spacing=spacing), tracking=tracking))

    def rule(x, y, width, height=0.5/72):
        prims.append(_rect("rule", x, y, width, height, "hairline", None))

    def editorial_rows(items, start, end):
        # Keep source order. Only separate explicit labels and self-contained measurements.
        step = min(1.55, (end-start)/max(1,len(items)))
        unit = (usable_w+.20)/12
        for i, item in enumerate(items):
            y = start+i*step
            rule(left_m, y, usable_w)
            text("number", left_m, y+.21, unit-.20, .34, f"{i+1:02d}", 10, tracking=1.5)
            label, sep, body = item.partition("：")
            if not sep or not body or len(label)>16 or "（" in label.split("）")[-1]:
                label, body = "", item
            if not label and lt == "three_column_pillars":
                for prefix in ("几何审计尚未闭环", "待运行", "当前最小壁厚登记值", "戒臂底宽/厚"):
                    if body.startswith(prefix) and len(body) > len(prefix):
                        label, body = prefix, body[len(prefix):].strip()
                        break
            match = re.search(r" (GB(?:/T)? [0-9]+|[0-9]{4}-[0-9]{2}-[0-9]{2} 预售|[0-9.]+mm|¥[0-9]+/g \([0-9-]+\))$", body)
            value = ""
            if match and not body[:match.start()].endswith(("/", "与", "及")):
                body, value = body[:match.start()], match.group(1)
            # Keep the keyword, conclusion and trailing data aligned to the twelve-column grid.
            col = (5 if lt == "three_column_pillars" else 4) if label else 1
            if label:
                text("keyword", left_m+unit, y+.18, unit*(col-1)-.20, step-.2, label, 13)
            text("body", left_m+unit*col, y+.18, unit*((9 if value else 12)-col)-.20, step-.2, body, 14)
            text("value", left_m+unit*9, y+.18, unit*3-.20, step-.2, value, 14, "right")

    kicker = sl.get("kicker", "")
    title = sl.get("title", "")
    if lt in ("cover_centered", "cover_asymmetric"):
        english = kicker.split(" · ")[0]
        text("cover_title", left_m, 1.27 if len(english)>36 else 1.64, usable_w, 3.26 if len(english)>36 else 2.82, english, 72, "center", spacing=1.05, tracking=-1, bold=True)
        subtitle_y = 5.10 if len(english)>36 else 4.60
        text("cover_subtitle", left_m, subtitle_y, usable_w, .78, title, 20, "center", spacing=1.2, tracking=.5)
        text("positioning", left_m, subtitle_y+.84, usable_w, .69, sl.get("subtitle"), 13, "center", "textSecondary")
        for i, label in enumerate(bullets[:2]):
            text("cover_meta", left_m+i*6.02, top_m, 5.81, .60, label, 10, "right" if i else "left", spacing=1.15, tracking=1.5)
        text("footer", left_m, page_num_top, 5, .26, "COLLECTION", 10, spacing=1.15, tracking=1.5)
    elif lt == "section_divider":
        number = re.search(r"\d+", kicker)
        text("section_number", 8.8, 2.72, 3.78, 1.58, (number[0] if number else ""), 68, "right", spacing=1.05, tracking=-.5)
        text("section_kicker", left_m, 2.28, 7.8, .36, kicker, 10, spacing=1.15, tracking=1.5)
        text("section_title", left_m, 2.82, 7.8, 1.15, title, 24, spacing=1.2)
        text("section_subtitle", left_m, 4.1, 7.8, 1.95, "  ".join(filter(None,[sl.get("subtitle"),*bullets])))
    elif lt in ("hero_image","full_bleed_hero"):
        ref = sl["imageRefs"][0]
        if dark:
            prims.append(_image_slot("full_bleed_hero", ref, 0, 0, float(canvas["widthIn"]), float(canvas["heightIn"]), "cover"))
        else:
            prims.append(_image_slot("hero", ref, left_m, 1.32, usable_w, 5.18))
        text("hero_title", left_m, top_m, usable_w, .62, title, 24, spacing=1.2)
    else:
        text("header_kicker", left_m, kicker_top, usable_w, kicker_h, kicker, 10, spacing=1.15, tracking=1.5)
        text("header_title", left_m, title_top, usable_w, title_h, title, 24, spacing=1.2)
        has_table_data = isinstance(sl.get("table"), dict) and bool(
            (sl["table"].get("headers") or []) or (sl["table"].get("rows") or [])
        )
        if lt=="native_chart":
            prims.append(dict(kind="chart",left=.75,top=1.78,width=11.83,height=4.78,chartSpec=sl["chartSpec"]))
        elif has_table_data:
            # P0-R03: NEVER drop table rendering regardless of adjacent layoutType rewriting
            branch = "comparison_table"
            tbl_data = sl["table"]
            rows = tbl_data.get("rows") or []
            headers = tbl_data.get("headers") or []
            n_cols = max(1, len(headers))
            col_w_pt = (usable_w / n_cols) * 72.0
            min_row_h = float(geom.get("tableMinRowHeightIn", 0.46))
            max_tbl_h = float(geom.get("tableMaxHeightIn", 4.05))
            row_pitch = {1: .75, 2: .75, 3: .70}.get(len(rows), .58)
            min_row_h = max(min_row_h, min(row_pitch, max_tbl_h / (1 + len(rows))))
            est_h = min_row_h
            for row in rows:
                max_cell_h = min_row_h
                for c in row[:n_cols]:
                    ch = (estimate_text_height_pt(str(c), col_w_pt, 11, 1.25) + 8.0) / 72.0
                    max_cell_h = max(max_cell_h, ch)
                est_h += max_cell_h
            tbl_h = round(min(max_tbl_h, max(min_row_h * 2, est_h)), 4)
            prims.append({
                "kind": "table",
                "role": "data_table",
                "left": left_m,
                "top": content_top,
                "width": usable_w,
                "height": tbl_h,
                "table": tbl_data,
            })
            if bullets:
                note_top = round(content_top + tbl_h + float(geom.get("tableNotesGapIn", 0.20)), 4)
                note_h = round(max(0.60, content_bottom - note_top), 4)
                if 1 <= len(rows) <= 3 and len(bullets) <= 3 and note_h >= .8*len(bullets):
                    editorial_rows(bullets, note_top, min(content_bottom, note_top+.97*len(bullets)))
                elif note_top + note_h <= safe_bottom:
                    prims.append(_bullets_box("table_notes", left_m, note_top, usable_w, note_h, bullets, size_pt=12.5))
        elif lt == "contents":
            step = (usable_w + .20) / 4
            for i, label in enumerate(bullets):
                x, y = left_m + i*step, 2.0+i*.48
                if i:
                    rule(x-.10, 1.95, .5/72, 4.25)
                text("index", x, y, step-.20, .70, "ABCD"[i]+str(i+1), 24, spacing=1.2)
                text("topic", x, y+.83, step-.20, 2.14, label)
        elif lt in ("six_angle_grid", "macro_gallery_pair", "gallery_pair_continued"):
            imgs = sl.get("imageRefs") or []
            count = 6 if lt == "six_angle_grid" else (len(imgs) if len(imgs) in (1,3) else 2)
            cols, gap = min(count,3), 32/144
            width = (usable_w+gap)/cols-gap
            step = (4.05+gap)/(count//cols)
            for i in range(count):
                x,y = left_m+(i%cols)*(width+gap), content_top+(i//cols)*step
                ref = imgs[i] if i < len(imgs) else None
                prims.append(_image_slot(f"view_{i}", ref, x, y, width, step-gap-.34))
                text("caption", x, y+step-gap-.30, width, .30, (ref or {}).get("role","").replace("_"," ").upper(), 10, "center", spacing=1.15)
            text("notes", left_m, 5.95, usable_w, .68, "   ".join(bullets), 12.5)
        elif lt in ("two_column_cards","three_column_pillars"):
            topics = [v for v in sl.get("columnTitles") or [] if not v.startswith(("结构维度","核心维度","支柱"))]
            text("topics", left_m, content_top, usable_w, .42, "    /    ".join(topics), 13, color="textSecondary")
            editorial_rows(bullets, 2.27 if topics else 1.90, content_bottom)
        elif lt == "compliance_checklist" and not sl.get("kpis"):
            editorial_rows(bullets, 1.90, 6.10)
            text("status", 9.5, 6.14, 3, .44, sl.get("checkStatus"), 13, "right")
        elif lt in ("executive_summary","vi_palette_board","timeline_roadmap","compliance_checklist","closing_signoff","kpi_metrics"):
            kpis = sl.get("kpis") or []
            rows = [("  ".join(filter(None,[k.get("label"), k.get("note")])), k.get("value")) for k in kpis]
            if len(rows) + len(bullets) > 4:
                rows.append(("   ".join(bullets), ""))
            else:
                rows += [(b,"") for b in bullets]
            if lt=="vi_palette_board":
                rows.append(("  ".join([*dict.fromkeys(pal.values()), *layout_style.get("viFonts", [])]), ""))
            if lt=="compliance_checklist":
                text("status", 9.5, 6.04, 3, .44, sl.get("checkStatus"), 13, "right")
            height = {"closing_signoff":3.35,"timeline_roadmap":4.35,"compliance_checklist":3.92,"executive_summary":4.65}.get(lt,4.5)
            step = height/max(1,len(rows))
            for i,(body,value) in enumerate(rows):
                y = 1.90+i*step
                rule(left_m, y, usable_w)
                text("number", left_m, y+.15, .70, .36, f"{i+1:02d}", 10, tracking=1.5)
                x = 2.76 if lt=="timeline_roadmap" else 1.76
                text("body", x, y+.12, (8.6 if value else 12.58)-x, step-.14, body, 14 if len(body) < 70 else 13)
                text("value", 8.82, y+.12, 3.76, step-.14, value, 14, "right")
            if lt=="closing_signoff":
                for i,label in enumerate(("产品 / 研发负责人","工艺 / 起版确认","最终决策拍板")):
                    x = left_m+4.01*i
                    rule(x, 5.95, 3.81)
                    text("signature", x, 6.08, 3.81, .42, label+"    签字与日期", 10)
        else:
            branch = "fallback_generic_list"
            prims.append(_bullets_box("generic_bullets", left_m, content_top, usable_w, 4.2, bullets))
    text("page_num", 11.72, page_num_top, .86, page_num_h, f"{sl.get('slideNo',1):02d}", 10, "right", spacing=1.15, tracking=1.5)
    topo_hash = compute_pure_geometry_topology_hash(prims)
    return {
        "slideNo": sl.get("slideNo", 1),
        "layoutType": lt,
        "rendererBranch": branch,
        "primitiveCount": len(prims),
        "geometryTopologyHash": topo_hash,
        "layoutFingerprint": topo_hash,
        "primitives": prims,
    }


def authorized_hero(sl: dict, style: dict, locked: bool) -> dict | None:
    refs = sl.get("imageRefs") or []
    review = style.get("heroReview") or {}
    ed_ver = "1.0.0"
    try:
        from v2.editorial import editorial_version
        ed_ver = editorial_version()
    except Exception:
        pass
    if (locked and style.get("editorial") == ed_ver and sl["layoutType"]=="editorial_M03" and
            sl.get("editorial",{}).get("master")=="M03" and len(refs)==1):
        return refs[0]
    if not isinstance(review, dict) or not locked or sl["layoutType"] != "full_bleed_hero" or len(refs) != 1:
        return None
    ref = refs[0]
    path = Path(ref.get("path", ""))
    if (not ref.get("exists") or not path.is_file() or not ref.get("role")
            or review.get("slideNo") != sl["slideNo"] or review.get("role") != ref["role"]
            or review.get("background") not in ("native-dark", "transparent-png")
            or review.get("textSafe") is not True or not str(review.get("reviewer") or "").strip()
            or review.get("sha256") != sha256_file(path)):
        return None
    return ref


def validate_layout_primitives(slide_spec: dict, presets_cfg: dict | None = None, *, hero=None) -> list[str]:
    """Pure-stdlib geometry guard: checks safe margins, text overflow, table limits, overlap & anti-slop."""
    cfg = presets_cfg or load_presets()
    canvas = cfg["canvas"]
    margin = canvas["safeMarginIn"]
    geom = cfg.get("layoutGeometry") or {}
    dlim = cfg.get("densityLimits") or {}

    cw = float(canvas["widthIn"])
    ch = float(canvas["heightIn"])
    min_x = float(margin["left"]) - 0.02
    min_y = float(margin["top"]) - 0.02
    max_x = cw - float(margin["right"]) + 0.02
    max_y = ch - float(margin["bottom"]) + 0.02
    tol = float(geom.get("overlapToleranceIn", 0.055))
    slack = float(geom.get("textOverflowSlackRatio", 1.12))
    max_cols = int(dlim.get("maxTableCols", 8))
    max_rows = int(dlim.get("maxTableRows", 7))

    violations: list[str] = []
    sno = slide_spec["slideNo"]
    tboxes: list[tuple[str, tuple[float, float, float, float]]] = []

    for p in slide_spec["primitives"]:
        x, y, w, h = float(p["left"]), float(p["top"]), float(p["width"]), float(p["height"])
        role = p.get("role", p["kind"])
        if x < -1e-3 or y < -1e-3 or x + w > cw + 0.01 or y + h > ch + 0.01:
            violations.append(f"[OUT_OF_BOUNDS] S{sno} {role} 越出 16:9 画布: ({x},{y},{w},{h})")
        elif x < min_x or y < min_y or x + w > max_x or y + h > max_y:
            if (hero and slide_spec.get("layoutType")=="editorial_M03" and p["kind"]=="image_slot"
                    and p["placement"]==dict(action="place_image",left=0,top=0,width=1920/144,height=7.5,
                                            path=hero["path"],crop={})
                    and sum(q["kind"]=="image_slot" for q in slide_spec["primitives"])==1):
                continue
            if (hero and slide_spec.get("layoutType") == "full_bleed_hero"
                    and sum(q["kind"] == "image_slot" for q in slide_spec["primitives"]) == 1
                    and p == _image_slot("full_bleed_hero", hero, 0, 0, cw, ch, "cover")
                    and p["placement"]["action"] == "place_image"):
                continue
            violations.append(f"[SAFE_MARGIN_VIOLATION] S{sno} {role} 越出安全边距: ({x},{y},{round(x+w,3)},{round(y+h,3)})")

        if p["kind"] == "rect" and h <= 0.08 and w >= 0.3 and 1.45 <= y <= 1.72 and p.get("fillKey") == "accent":
            violations.append(f"[ANTI_SLOP_TITLE_UNDERLINE] S{sno} {role} 疑似标题下彩色装饰横线")

        if p["kind"] == "textbox":
            tboxes.append((role, (x, y, x + w, y + h)))
            est_h = estimate_text_height_pt(str(p.get("text", "")), w * 72.0, float(p.get("sizePt", 13.0)), float(p.get("lineSpacing", 1.38)), tracking=p.get("tracking",0))
            if h > 0 and est_h > (h * 72.0) * slack:
                violations.append(f"[TEXT_OVERFLOW_RISK] S{sno} {role} 估算文本高 {round(est_h,1)}pt > 框高 {round(h*72.0,1)}pt")
        elif p["kind"] == "bullets":
            tboxes.append((role, (x, y, x + w, y + h)))
            joined = "\n".join(f"—  {b}" for b in (p.get("bullets") or []))
            est_h = estimate_text_height_pt(joined, w * 72.0, float(p.get("sizePt", 13.0)), 1.40, space_after_pt=6.0)
            if h > 0 and est_h > (h * 72.0) * slack:
                violations.append(f"[TEXT_OVERFLOW_RISK] S{sno} {role} 列表估算高 {round(est_h,1)}pt > 框高 {round(h*72.0,1)}pt")
        elif p["kind"] == "chart":
            tboxes.append((role,(x,y,x+w,y+h)))
        elif p["kind"] == "table":
            tboxes.append((role, (x, y, x + w, y + h)))
            tbl = p.get("table") or {}
            cols = len(tbl.get("headers") or [])
            rows = len(tbl.get("rows") or [])
            if cols > max_cols or rows > max_rows:
                violations.append(f"[TABLE_DENSITY_EXCEEDED] S{sno} {role} 表格 {cols}列×{rows}行 超上限 ({max_cols}×{max_rows})")

    for i in range(len(tboxes)):
        for j in range(i + 1, len(tboxes)):
            ax1, ay1, ax2, ay2 = tboxes[i][1]
            bx1, by1, bx2, by2 = tboxes[j][1]
            if (min(ax2, bx2) - max(ax1, bx1)) > tol and (min(ay2, by2) - max(ay1, by1)) > tol:
                violations.append(f"[TEXTBOX_OVERLAP] S{sno} {tboxes[i][0]} <-> {tboxes[j][0]} 发生重叠")
    return violations


def hex_to_rgb_tuple(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def collect_plan_image_gaps(plan: dict, presets_cfg: dict) -> list[str]:
    """Return list of missing required image slots (whitespace_frame) across all slides."""
    pal = plan["style"]["palette"]
    layout_style = plan["style"].get("layoutStyle", {})
    missing: list[str] = []
    for sl in plan.get("slides", []):
        spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
        for p in spec["primitives"]:
            if p["kind"] == "image_slot" and p["placement"]["action"] == "whitespace_frame":
                missing.append(f"S{sl['slideNo']}:{p['role']}")
    return missing


def verify_table_sku_integrity(plan: dict, slide_specs: list[dict]) -> list[str]:
    """P0-R03 hard guard: verify every slide carrying table data renders a table primitive with exact row/SKU parity
    (set, count, and order) against both source slide tables and top-level sourceSkuOrder.
    """
    violations: list[str] = []
    slides = list(plan.get("slides") or [])
    if len(slides) != len(slide_specs):
        violations.append(
            f"[TABLE_SKU_INTEGRITY_MISMATCH] 源幻灯片数 ({len(slides)}) 与布局渲染指令数 ({len(slide_specs)}) 不一致"
        )
        return violations

    src_table_skus: list[str] = []
    rendered_table_skus: list[str] = []

    for sl, spec in zip(slides, slide_specs):
        sno = sl.get("slideNo", spec.get("slideNo", 0))
        src_tbl = sl.get("table")
        has_src_tbl = isinstance(src_tbl, dict) and bool((src_tbl.get("headers") or []) or (src_tbl.get("rows") or []))
        tbl_prims = [p for p in (spec.get("primitives") or []) if p.get("kind") == "table"]

        if has_src_tbl:
            src_rows = list(src_tbl.get("rows") or [])
            for row in src_rows:
                if row:
                    m_s = SKU_CODE_RE.search(str(row[0]))
                    if m_s:
                        src_table_skus.append(m_s.group(1))
            if len(tbl_prims) != 1:
                violations.append(
                    f"[TABLE_SKU_INTEGRITY_MISMATCH] S{sno} 携带表格数据但实际绘制表格原语数为 {len(tbl_prims)}（发生续表丢表）"
                )
                continue
            ren_rows = list(((tbl_prims[0].get("table") or {}).get("rows")) or [])
            if len(ren_rows) != len(src_rows):
                violations.append(
                    f"[TABLE_SKU_INTEGRITY_MISMATCH] S{sno} 源表格行数 ({len(src_rows)}) 与绘制表格行数 ({len(ren_rows)}) 不一致"
                )
            for row in ren_rows:
                if row:
                    m_r = SKU_CODE_RE.search(str(row[0]))
                    if m_r:
                        rendered_table_skus.append(m_r.group(1))
        elif tbl_prims:
            for tp in tbl_prims:
                for row in list(((tp.get("table") or {}).get("rows")) or []):
                    if row:
                        m_r = SKU_CODE_RE.search(str(row[0]))
                        if m_r:
                            rendered_table_skus.append(m_r.group(1))

    if src_table_skus != rendered_table_skus:
        violations.append(
            f"[TABLE_SKU_INTEGRITY_MISMATCH] 源表格 SKU 序列 ({len(src_table_skus)} 条) 与实际绘制表格 SKU 序列 ({len(rendered_table_skus)} 条) 集合/数量/顺序失配"
        )

    expected_sku_order = plan.get("sourceSkuOrder")
    if isinstance(expected_sku_order, list) and expected_sku_order:
        exp_list = [str(x) for x in expected_sku_order]
        if rendered_table_skus != exp_list:
            missing_skus = [s for s in exp_list if s not in rendered_table_skus]
            extra_skus = [s for s in rendered_table_skus if s not in exp_list]
            violations.append(
                f"[TABLE_SKU_INTEGRITY_MISMATCH] 实际绘制表格 SKU ({len(rendered_table_skus)} 条) 与 sourceSkuOrder ({len(exp_list)} 条) 失配"
                f"（缺失={missing_skus[:6]}，多余={extra_skus[:6]}，顺序一致={rendered_table_skus == exp_list}）"
            )
    return violations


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


def build_native_pptx(plan: dict, out_path: Path, presets_cfg: dict, chart_plan=None) -> dict:
    if plan.get("mode")=="final":
        if not chart_plan or json.loads(Path(chart_plan).read_text())!=plan:
            raise ValueError("XDECK-01 须以当前实件计划构建")
        backfill.recheck(plan)
    fixed_titles = {}
    if "edition" in plan and any("chartSpec" in sl for sl in plan["slides"]):
        from v2 import editorial
        if not chart_plan or json.loads(Path(chart_plan).read_text()) != plan:
            raise ValueError("CHART_BINDING")
        path = Path(chart_plan).resolve()
        root = path.parents[1]
        if (plan["deckType"] != "master-proposal" or plan["sourceBrief"] != str(root/"COLLECTION_BRIEF.md")
                or not verify_preview_lock(plan, path)["passed"]):
            raise ValueError("CHART_BINDING")
        inventory, _ = backfill.contract(root, "06", plan["sourceSkuOrder"])
        if inventory != plan["backfill"]:
            raise ValueError("CHART_BINDING")
        editorial.verify_plan(plan, root)
        styles = editorial.tokens()["typography"]["styles"]
        for sl in plan["slides"]:
            if "chartSpec" in sl:
                title, chart = sl["editorial"]["boxes"]
                style = styles[title["style"]]
                if (sl["editorial"]["master"] != "M09" or title["kind"] != "textbox"
                        or chart["kind"] != "chart" or style["pt"] * style["lineRatio"] != style["linePt"]
                        or title["box"][3] != 2 * style["linePt"]):
                    raise ValueError("CHART_BINDING")
                fixed_titles[sl["slideNo"]] = style["linePt"]
    from pptx import Presentation  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE  # type: ignore
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore
    from pptx.oxml.xmlchemy import OxmlElement  # type: ignore
    from pptx.util import Inches, Pt  # type: ignore

    canvas = presets_cfg["canvas"]
    pal = plan["style"]["palette"]
    typo = presets_cfg["presets"][0]["typography"]
    layout_style = plan["style"].get("layoutStyle", {})
    zh_title = (typo.get("zhTitle") or ["PingFang SC"])[0]
    zh_body = (typo.get("zhBody") or ["PingFang SC"])[0]
    en_title = (typo.get("enTitle") or ["Georgia"])[0]
    en_body = (typo.get("enBody") or ["Calibri"])[0]

    prs = Presentation()
    # Do not ship the blank template's device-specific printer data or preview.
    for rid, rel in list(prs.part.rels.items()):
        if rel.reltype.endswith("/printerSettings"):
            prs.part.drop_rel(rid)
    for rel in list(prs.part.package.iter_rels()):
        if rel.reltype.endswith("/thumbnail"):
            prs.part.package.drop_rel(rel.rId)
    prs.slide_width = Inches(float(canvas["widthIn"]))
    prs.slide_height = Inches(float(canvas["heightIn"]))
    if "edition" in plan:
        prs.slide_width=12192000
        prs.slide_height=6858000
        from v2.editorial import font_pair, require_fonts_installed
        font_set = plan["slides"][0]["editorial"]["fontSet"]
        require_fonts_installed(font_set)
        zh_title,en_title=font_pair(font_set)
        zh_body,en_body=zh_title,en_title
    blank_layout = prs.slide_layouts[6]
    align_map = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}

    def rgb(key: str) -> RGBColor:
        return RGBColor(*hex_to_rgb_tuple(pal[key]))

    def set_run_dual_font(run, ea_name: str, latin_name: str):
        run.font.name = latin_name
        rpr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:latin"):
            old = rpr.find(qn(tag))
            if old is not None:
                rpr.remove(old)
        ea = OxmlElement("a:ea")
        ea.set("typeface", ea_name)
        latin = OxmlElement("a:latin")
        latin.set("typeface", latin_name)
        rpr.append(latin)
        rpr.append(ea)

    def render_textbox(slide, spec: dict, fixed_line_pt=None):
        tb = slide.shapes.add_textbox(Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"]))
        tf = tb.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align_map.get(spec.get("align", "left"), PP_ALIGN.LEFT)
        if fixed_line_pt is None:
            p.line_spacing = float(spec.get("lineSpacing", 1.38))
        else:
            # A percentage is relative to the renderer's font metrics, not the locked point size.
            from pptx.enum.text import MSO_AUTO_SIZE
            tf.auto_size = MSO_AUTO_SIZE.NONE
            tf.vertical_anchor = MSO_ANCHOR.TOP
            p.line_spacing = Pt(fixed_line_pt)
            p.space_before = p.space_after = Pt(0)
        run = p.add_run()
        run.text = str(spec.get("text", ""))
        run.font.size = Pt(float(spec["sizePt"]))
        run.font.bold = bool(spec.get("bold", False))
        run.font.color.rgb = rgb(spec["colorKey"])
        run._r.get_or_add_rPr().set("spc", str(round(spec.get("tracking",0)*100)))
        is_t = "edition" not in plan and spec.get("sizePt") in (20, 24)
        # Impress needs the family fallback for named Medium faces.
        zh = f"{zh_title} Medium;{zh_title}" if is_t else zh_body
        en = f"{en_title} Medium;{en_title}" if is_t else en_body
        set_run_dual_font(run, zh, en)

    def render_bullets(slide, spec: dict):
        tb = slide.shapes.add_textbox(Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"]))
        tf = tb.text_frame
        tf.word_wrap = True
        for idx, item in enumerate(spec.get("bullets") or []):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.LEFT
            p.line_spacing = 1.40
            p.space_after = Pt(6)
            run = p.add_run()
            run.text = f"—  {item}"
            run.font.size = Pt(float(spec.get("sizePt", 13.0)))
            run.font.bold = False
            run.font.color.rgb = rgb(spec.get("colorKey", "textSecondary"))
            set_run_dual_font(run, zh_body, en_body)

    def render_rect(slide, spec: dict):
        rect = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"])
        )
        style = rect._element.find(qn("p:style"))
        if style is not None:
            rect._element.remove(style)
        rect.fill.solid()
        rect.fill.fore_color.rgb = rgb(spec["fillKey"])
        if spec.get("lineKey") and float(spec.get("linePt", 0.0)) > 0:
            rect.line.color.rgb = rgb(spec["lineKey"])
            rect.line.width = Pt(float(spec["linePt"]))
        else:
            rect.line.fill.background()

    whitespace_frames = 0

    def render_image_slot(slide, spec: dict):
        nonlocal whitespace_frames
        pl = spec["placement"]
        if pl["action"] == "whitespace_frame":
            whitespace_frames += 1
            render_textbox(slide, {
                "left": pl["left"] + 0.12,
                "top": pl["top"] + pl["height"] / 2.0 - 0.22,
                "width": max(0.5, pl["width"] - 0.24),
                "height": 0.44,
                "text": pl["label"],
                "sizePt": 10.5,
                "colorKey": "textSecondary",
                "align": "center",
                "lineSpacing": 1.2,
            })
            return
        pic = slide.shapes.add_picture(
            pl["path"],
            Inches(pl["left"]),
            Inches(pl["top"]),
            width=Inches(pl["width"]),
            height=Inches(pl["height"]),
        )
        crop = pl["crop"]
        if any(crop.values()):
            pic.crop_left = crop["left"]
            pic.crop_right = crop["right"]
            pic.crop_top = crop["top"]
            pic.crop_bottom = crop["bottom"]
        if layout_style.get("imageBorderOnLight"):
            pic.line.color.rgb = rgb("hairline")
            pic.line.width = Pt(0.5)

    def render_table(slide, spec: dict):
        tbl_data = spec["table"]
        headers = tbl_data.get("headers", [])
        rows = tbl_data.get("rows", [])
        n_rows, n_cols = 1 + len(rows), max(1, len(headers))
        shape = slide.shapes.add_table(
            n_rows, n_cols, Inches(spec["left"]), Inches(spec["top"]), Inches(spec["width"]), Inches(spec["height"])
        )
        tbl = shape.table
        props = tbl._tbl.tblPr
        for element in list(props):
            if element.tag == qn("a:tableStyleId"):
                props.remove(element)
        tbl.first_row = tbl.horz_banding = tbl.vert_banding = False
        for cell in tbl.iter_cells():
            if 1 <= len(rows) <= 3:
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.background()
            cell.text_frame.paragraphs[0].line_spacing = 1.25
            props = cell._tc.get_or_add_tcPr()
            for edge in ("B","T","R","L"):
                line = OxmlElement("a:ln"+edge)
                if edge == "B":
                    line.set("w","6350")
                    fill = OxmlElement("a:solidFill")
                    color = OxmlElement("a:srgbClr")
                    color.set("val",pal["hairline"][1:])
                    fill.append(color)
                    line.append(fill)
                else:
                    line.append(OxmlElement("a:noFill"))
                props.insert(0,line)
        from v2.editorial import detect_numeric_table_columns
        numeric_cols = detect_numeric_table_columns(rows, n_cols)
        for c_idx, h_txt in enumerate(headers):
            cell = tbl.cell(0, c_idx)
            p = cell.text_frame.paragraphs[0]
            if c_idx in numeric_cols:
                p.alignment = PP_ALIGN.RIGHT
            r = p.add_run()
            r.text = str(h_txt)
            r.font.size = Pt(18 if "edition" in plan else 9.5)
            r.font.bold = bool("edition" in plan)
            r.font.color.rgb = rgb("textPrimary" if "edition" in plan else "textSecondary")
            set_run_dual_font(r, zh_body, en_body)
        for r_idx, row in enumerate(rows, 1):
            for c_idx, val in enumerate(row[:n_cols]):
                cell = tbl.cell(r_idx, c_idx)
                p = cell.text_frame.paragraphs[0]
                val_s = str(val)
                if c_idx in numeric_cols:
                    p.alignment = PP_ALIGN.RIGHT
                r = p.add_run()
                r.text = val_s
                r.font.size = Pt(18 if "edition" in plan else 10.0)
                r.font.color.rgb = rgb("textSecondary")
                set_run_dual_font(r, zh_body, en_body)

    total = len(plan["slides"])
    for sl in plan["slides"]:
        slide = prs.slides.add_slide(blank_layout)
        bg_fill = slide.background.fill
        bg_fill.solid()
        pal = dict(plan["style"]["palette"])
        if sl["layoutType"] in ("section_divider","full_bleed_hero"):
            pal.update(bg="#000000", textPrimary="#FFFFFF", textSecondary="#D9D9D9")
        bg_fill.fore_color.rgb = rgb("bg")

        spec = compute_slide_layout_spec(sl, plan["style"]["palette"], layout_style, presets_cfg=presets_cfg)
        for p in spec["primitives"]:
            k = p["kind"]
            if k == "rect":
                render_rect(slide, p)
            elif k == "textbox":
                render_textbox(slide, p, fixed_titles.get(sl.get("slideNo")))
            elif k == "bullets":
                render_bullets(slide, p)
            elif k == "image_slot":
                render_image_slot(slide, p)
            elif k == "chart":
                from pptx.chart.data import CategoryChartData, XyChartData
                from pptx.enum.chart import XL_CHART_TYPE
                from pptx.oxml import parse_xml
                spec_data=p["chartSpec"]
                kind=spec_data["kind"]
                types={"bar":"BAR_CLUSTERED","column":"COLUMN_CLUSTERED","stack":"COLUMN_STACKED",
                       "line":"LINE_MARKERS","xy":"XY_SCATTER"}
                data=XyChartData() if kind=="xy" else CategoryChartData()
                if kind=="xy":
                    for r in spec_data["rows"]:
                        data.add_series(r["label"]).add_data_point(*map(float,r["values"]))
                else:
                    data.categories=[r["label"] for r in spec_data["rows"]]
                    for i,name in enumerate(spec_data["series"]):
                        data.add_series(name,[float(r["values"][i]) for r in spec_data["rows"]])
                frame=slide.shapes.add_chart(getattr(XL_CHART_TYPE,types[kind]),
                          *(Inches(v) for v in spec_data["box"]),data)
                part=frame.chart.part
                xml,book=chart_parts(spec_data)
                part.chart_workbook.update_from_xlsx_blob(book)
                part._element=parse_xml(xml)
            elif k == "rule":
                render_rect(slide, {**p, "fillKey": p.get("colorKey", "hairline"), "lineKey": None})
            elif k == "table":
                render_table(slide, p)
            else:
                raise ValueError("UNKNOWN_PRIMITIVE")

        notes = slide.notes_slide.notes_text_frame
        base_note = f"Source: {sl.get('notesSource', 'COLLECTION_BRIEF.md')} | Layout: {sl['layoutType']} | Slide {sl['slideNo']}/{total}"
        extra_note = str(sl.get("notesSummary") or "").strip()
        notes.text = f"{base_note}\n{extra_note}" if extra_note else base_note

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if plan.get("mode")=="final" or any("chartSpec" in sl for sl in plan["slides"]):
        import tempfile, subprocess
        with tempfile.TemporaryDirectory(dir=out_path.parent) as tmp:
            candidate=Path(tmp)/out_path.name
            prs.save(str(candidate))
            if not chart_plan:
                raise ValueError("CHART_PLAN_REQUIRED")
            result=subprocess.run([sys.executable,"-B",str(PACK_DIR/"scripts/jewelry_deck_qa.py"),
                                   "--plan",str(chart_plan),"--pptx",str(candidate),"--json"],capture_output=True)
            if result.returncode or not json.loads(result.stdout)["passed"]:
                if "edition" in plan and result.stdout:
                    problems=json.loads(result.stdout).get("errors",[])
                    raise ValueError("XDECK-01 双版嵌入复验失败 "+str(problems[:3]))
                raise ValueError("CHART_PREFLIGHT_FAILED" if any("chartSpec" in sl for sl in plan["slides"]) else "XDECK-01 嵌入复验失败")
            candidate.replace(out_path)
    else:
        prs.save(str(out_path))
    return {
        "passed": True,
        "status": "BUILT",
        "outputPath": str(out_path),
        "slideCount": total,
        "whitespaceFrameCount": whitespace_frames,
        "bytes": out_path.stat().st_size,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jewelry_pptx_build.py",
        description=(
            "SHIP jewelry-rd L0 原生可编辑 .pptx 构建器（python-pptx 主引擎，顶层纯标准库）。"
            "强制校验 style-preview.lock.json SHA-256 与上游输入新鲜度（支持 --skip-preview-lock 显式跳过但置 deliveryReady=false）；"
            "final 模式缺图硬阻断；内置纯几何拓扑哈希 geometryTopologyHash 与 8 类溢出防线；缺失 python-pptx 优雅返回 exit 3。"
        ),
    )
    parser.add_argument("--plan", type=Path, default=None, help="deck-plan.json 路径")
    parser.add_argument("--out", type=Path, default=None, help="目标输出 .pptx 路径")
    parser.add_argument("--preview-lock", type=Path, default=None, help="style-preview.lock.json 路径（默认同目录 style-preview.lock.json）")
    parser.add_argument("--skip-preview-lock", action="store_true", help="显式跳过样张锁版核验（输出告警并强制置 deliveryReady=false）")
    parser.add_argument("--strict-images", action="store_true", help="强制阻断缺失必选图片槽位（final 模式默认开启）")
    parser.add_argument("--check-env", action="store_true", help="只读真实导入探测 python-pptx/lxml/Pillow/uv 与本机字体环境")
    parser.add_argument("--check-fonts", nargs="?", const="", default=None, help="检查本机已安装字体是否满足 tokens.json 指定字族（默认 D；缺字直接报错绝不静默替换）")
    parser.add_argument("--dry-run-placements", action="store_true", help="纯标准库预演全部图文落位")
    parser.add_argument("--dry-run-layouts", action="store_true", help="纯标准库预演全部页面差异化 DrawingML 版式、纯几何拓扑哈希与防溢出自检")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--export-pdf", action="store_true", help="同源导出 PDF（3.0 full 默认尝试导出；3.0 stage 默认不强制）")
    parser.add_argument("--no-pdf", action="store_true", help="跳过同源 PDF 导出")
    parser.add_argument("--verify-lock-only",action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    presets_cfg = load_presets()
    plan_arg = str(args.plan) if args.plan else "deck-plan.json"
    out_arg = str(args.out) if args.out else "collection-deck.pptx"
    env_info = detect_runtime_env(plan_arg, out_arg)

    if args.check_fonts is not None:
        from v2.editorial import check_fonts
        req_profile = args.check_fonts.strip() or None
        if not req_profile and args.plan and args.plan.is_file():
            try:
                pl_obj = json.loads(args.plan.read_text(encoding="utf-8"))
                req_profile = (pl_obj.get("slides") or [{}])[0].get("editorial", {}).get("fontSet")
            except Exception:
                req_profile = None
        frep = check_fonts(req_profile)
        if args.json:
            print(json.dumps(frep, ensure_ascii=False, indent=2))
        elif frep["passed"]:
            print(f"[OK] 本机字体校验通过：fontSet={frep['requestedProfile']}（可用字族：{', '.join(frep['readyProfiles'])}）")
        else:
            print(f"[BLOCKED] {frep['error']}", file=sys.stderr)
        return 0 if frep["passed"] else 1

    if args.check_env:
        try:
            from v2.editorial import check_fonts
            env_info["fontAvailability"] = check_fonts()
        except Exception:
            pass
        if args.json:
            print(json.dumps(env_info, ensure_ascii=False, indent=2))
        else:
            print(f"[{env_info['status']}] python={env_info['pythonVersion']} | python-pptx={env_info['pythonPptxAvailable']} | lxml={env_info['lxmlAvailable']} | uv={env_info['uvAvailable']}")
            if not env_info["pythonPptxAvailable"]:
                print(f"  [HINT] {env_info['recommendedCommand']}")
        return 0

    if args.verify_lock_only:
        if not args.plan:
            return 2
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        result = verify_preview_lock(plan,args.plan.resolve(),args.preview_lock)
        print(json.dumps(result,ensure_ascii=False))
        return 0 if result["passed"] else 1
    if args.dry_run_placements:
        if not args.plan:
            print("[ERROR] --dry-run-placements 需要传入 --plan", file=sys.stderr)
            return 2
        plan_path = args.plan.expanduser().resolve()
        if not plan_path.is_file():
            print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
            return 2
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        pal = plan["style"]["palette"]
        layout_style = plan["style"].get("layoutStyle", {})
        placements = []
        locked = (any(s["layoutType"] == "full_bleed_hero" for s in plan["slides"])
                  and not args.skip_preview_lock and verify_preview_lock(plan, plan_path, args.preview_lock)["passed"])
        for sl in plan.get("slides", []):
            if sl["layoutType"] == "full_bleed_hero" and not authorized_hero(sl, layout_style, locked):
                sl = dict(sl, layoutType="hero_image")
            spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
            for p in spec["primitives"]:
                if p["kind"] == "image_slot":
                    placements.append({"slideNo": sl["slideNo"], "role": p["role"], **p["placement"]})
        missing_imgs = [p for p in placements if p["action"] == "whitespace_frame"]
        strict_img = bool(args.strict_images or plan.get("mode") == "final")
        errors = [f"[FINAL_IMAGE_MISSING_BLOCKED] final 模式禁止缺图静默留白框：{p['slideNo']}:{p['role']}" for p in missing_imgs] if strict_img else []
        passed = len(errors) == 0
        rep = {
            "passed": passed,
            "degraded": bool(missing_imgs) and not strict_img,
            "deliveryReady": False,
            "verifiedChecks": ["image_placement_aspect_guard"],
            "skippedChecks": ["native_pptx_render"],
            "placementCount": len(placements),
            "whitespaceFrameCount": len(missing_imgs),
            "placements": placements,
            "errors": errors,
        }
        print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else f"[{'OK' if passed else 'BLOCKED'}] 预演图文落位 {len(placements)} 处（留白 {len(missing_imgs)}）")
        return 0 if passed else 1

    if args.dry_run_layouts:
        if not args.plan:
            print("[ERROR] --dry-run-layouts 需要传入 --plan", file=sys.stderr)
            return 2
        plan_path = args.plan.expanduser().resolve()
        if not plan_path.is_file():
            print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
            return 2
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        pal = plan["style"]["palette"]
        layout_style = plan["style"].get("layoutStyle", {})
        slide_specs = []
        all_violations: list[str] = []
        locked = False
        if any(sl["layoutType"] in ("full_bleed_hero","editorial_M03") for sl in plan["slides"]) and not args.skip_preview_lock:
            locked = verify_preview_lock(plan, plan_path, args.preview_lock)["passed"]
        fallback_cnt = 0
        for sl in plan.get("slides", []):
            spec = compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg)
            if sl["layoutType"] == "full_bleed_hero" and not locked:
                all_violations.append(f"[HERO_LOCK_REQUIRED] S{sl['slideNo']} 未锁版，仅预览安全白底")
                spec = compute_slide_layout_spec(dict(sl, layoutType="hero_image"), pal, layout_style, presets_cfg)
            if spec["rendererBranch"] == "fallback_generic_list":
                fallback_cnt += 1
            vios = validate_layout_primitives(spec, presets_cfg, hero=authorized_hero(sl, layout_style, locked))
            all_violations.extend(vios)
            slide_specs.append({
                "slideNo": spec["slideNo"],
                "layoutType": spec["layoutType"],
                "rendererBranch": spec["rendererBranch"],
                "primitiveCount": spec["primitiveCount"],
                "geometryTopologyHash": spec["geometryTopologyHash"],
                "layoutFingerprint": spec["layoutFingerprint"],
                "violations": vios,
                "primitives": spec["primitives"],
            })
        sku_vios = verify_table_sku_integrity(plan, slide_specs)
        all_violations.extend(sku_vios)
        unique_branches = sorted({s["rendererBranch"] for s in slide_specs})
        passed = (len(all_violations) == 0) and (fallback_cnt == 0)
        rep = {
            "passed": passed,
            "degraded": False,
            "deliveryReady": False,
            "verifiedChecks": [
                "layout_geometry_bounds",
                "safe_margin_guard",
                "text_overflow_estimate",
                "textbox_overlap_guard",
                "pure_geometry_topology_hash",
                "table_sku_integrity",
            ],
            "skippedChecks": ["native_pptx_render"],
            "slideCount": len(slide_specs),
            "uniqueLayoutBranches": unique_branches,
            "fallbackGenericCount": fallback_cnt,
            "geometryViolationCount": len(all_violations),
            "geometryViolations": all_violations,
            "tableSkuIntegrityViolations": sku_vios,
            "slides": slide_specs,
        }
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            tag = "[OK]" if passed else "[BLOCKED]"
            print(
                f"{tag} 版式几何预演完成：slides={len(slide_specs)}, branches={len(unique_branches)}, "
                f"fallback={fallback_cnt}, geometryViolations={len(all_violations)}"
            )
            for v in all_violations:
                print(f"  - {v}", file=sys.stderr)
        return 0 if passed else 1

    if not args.plan or not args.out:
        print("[ERROR] 构建模式需同时传入 --plan 与 --out（或使用 --check-env，见 --help）", file=sys.stderr)
        return 2

    plan_path = args.plan.expanduser().resolve()
    if not plan_path.is_file():
        print(f"[ERROR] 未找到大纲规划文件：{plan_path}", file=sys.stderr)
        return 2

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("docType") == "jewelry-v3-proposal-plan":
        v3_errs = validate_v3_leadership_build_policy(plan)
        if v3_errs:
            fail_v3 = {"passed": False, "deliveryReady": False, "errors": v3_errs}
            print(json.dumps(fail_v3, ensure_ascii=False, indent=2) if args.json else "; ".join(v3_errs), file=sys.stderr)
            return 1
        out_path = args.out.expanduser().resolve()
        res = build_v3_stdlib_pptx(plan, out_path)
        scope = str(plan.get("scope") or "full")
        want_pdf = (scope == "full" and not args.no_pdf) or bool(args.export_pdf)
        pdf_res = export_same_source_pdf(out_path) if want_pdf else {"exported": False, "status": "NOT_REQUIRED_FOR_STAGE"}
        out_rep = {
            **res,
            "scope": scope,
            "stages": plan.get("stages"),
            "requireSameSourcePdf": bool(plan.get("requireSameSourcePdf", scope == "full")),
            "pdfExport": pdf_res,
        }
        if args.json:
            print(json.dumps(out_rep, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] 3.0 可编辑 PPTX 生成完成：{res['outputPath']} ({res['slideCount']} slides, scope={scope}, pdf={pdf_res['status']})")
        return 0

    verified_checks: list[str] = []
    skipped_checks: list[str] = []
    warnings: list[str] = []
    errors: list[str] = []
    errors.extend(validate_v3_leadership_build_policy(plan))

    # Gate 1: style-preview.lock.json SHA-256 verification (Decision 2A)
    lock_verified = False
    if plan["style"].get("layoutStyle",{}).get("presentation") != "swiss":
        errors.append("[PREVIEW_LOCK_STYLE_DRIFT] 请重新规划并签锁")
    if args.skip_preview_lock and (plan.get("mode") == "final" or any("chartSpec" in x for x in plan["slides"])):
        errors.append("[PREVIEW_LOCK_MISSING] 正式版不可跳过锁版")
    if args.skip_preview_lock:
        skipped_checks.append("preview_lock_sha256")
        warnings.append("[PREVIEW_LOCK_SKIPPED_WARN] 已启用 --skip-preview-lock 显式跳过样张锁版校验，本次构建不可作为正式交付（deliveryReady=false）")
    else:
        lock_res = verify_preview_lock(plan, plan_path, lock_path_arg=args.preview_lock)
        warnings.extend(lock_res.get("warnings") or [])
        if not lock_res["passed"]:
            errors.extend(lock_res["errors"])
        else:
            lock_verified = True
            verified_checks.append("preview_lock_sha256")

    # Gate 2: final-mode strict missing-image blocker (zero silent whitespace frame in final mode)
    strict_img = bool(args.strict_images or plan.get("mode") == "final")
    img_gaps = collect_plan_image_gaps(plan, presets_cfg)
    if strict_img and img_gaps:
        errors.append(
            f"[FINAL_IMAGE_MISSING_BLOCKED] final 模式禁止缺图静默画留白框放行，缺失槽位：{', '.join(img_gaps[:8])}"
        )
    else:
        verified_checks.append("image_availability_gate")

    # Gate 3 (P0-R03): Hard table/SKU continuation integrity check before rendering
    pal = plan["style"]["palette"]
    layout_style = plan["style"].get("layoutStyle", {})
    if any("PAGE_REVIEW_REQUIRED" in str(w) for w in plan.get("warnings", [])) and plan.get("mode") == "final":
        errors.append("[PAGE_REVIEW_REQUIRED] 超出蓝图建议上限，请先提交逐页差额单独审批")
    pre_specs = [compute_slide_layout_spec(sl, pal, layout_style, presets_cfg=presets_cfg) for sl in plan.get("slides", [])]
    for sl, spec in zip(plan["slides"], pre_specs):
        errors.extend(validate_layout_primitives(spec, presets_cfg, hero=authorized_hero(sl, layout_style, lock_verified)))
    sku_integrity_errs = verify_table_sku_integrity(plan, pre_specs)
    if sku_integrity_errs:
        errors.extend(sku_integrity_errs)
    else:
        verified_checks.append("table_sku_integrity")

    if errors:
        fail_rep = {
            "passed": False,
            "degraded": bool(args.skip_preview_lock),
            "deliveryReady": False,
            "verifiedChecks": verified_checks,
            "skippedChecks": skipped_checks + ["native_pptx_render"],
            "previewLockVerified": lock_verified,
            "errors": errors,
            "warnings": warnings,
        }
        if args.json:
            print(json.dumps(fail_rep, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED] 构建前置门禁拦截（errors={len(errors)}）", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
        return 1

    if not env_info["pythonPptxAvailable"]:
        fallback_artifacts = [v for v in (plan.get("artifacts") or {}).values() if v]
        diag = {
            "passed": False,
            "degraded": True,
            "deliveryReady": False,
            "verifiedChecks": verified_checks,
            "skippedChecks": skipped_checks + ["native_pptx_render"],
            "previewLockVerified": lock_verified,
            **{k: v for k, v in env_info.items() if k not in ("passed", "degraded", "deliveryReady", "verifiedChecks", "skippedChecks")},
            "fallbackArtifacts": fallback_artifacts,
            "warnings": warnings,
            "message": "当前 Python 环境未安装 python-pptx，已优雅降级并保留 deck-plan.json 与 style-preview.html；请使用 recommendedCommand 一键出片。",
        }
        if args.json:
            print(json.dumps(diag, ensure_ascii=False, indent=2))
        else:
            print(f"[DEGRADED:RUNTIME_MISSING] {diag['message']}", file=sys.stderr)
            print(f"  [CMD] {diag['recommendedCommand']}", file=sys.stderr)
        return 3

    out_path = args.out.expanduser().resolve()
    try:
        res = build_native_pptx(plan, out_path, presets_cfg, plan_path)
    except ValueError as exc:
        print(json.dumps(dict(passed=False,deliveryReady=False,errors=[str(exc)]),ensure_ascii=False))
        return 1
    verified_checks.append("native_pptx_render")
    degraded = bool(args.skip_preview_lock or res.get("whitespaceFrameCount", 0) > 0 or plan.get("mode") == "draft")
    delivery_ready = bool(plan.get("buildState") == "FINAL_APPROVED" and res["passed"] and not degraded and lock_verified
                          and plan.get("mode") == "final" and not (plan.get("backfill") or {}).get("slots"))
    out_rep = {
        **res,
        "degraded": degraded,
        "deliveryReady": delivery_ready,
        "previewLockVerified": lock_verified,
        "verifiedChecks": verified_checks,
        "skippedChecks": skipped_checks,
        "warnings": warnings,
        "errors": [],
    }
    if args.json:
        print(json.dumps(out_rep, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 原生可编辑 PPTX 生成完成：{res['outputPath']} ({res['slideCount']} slides, {res['bytes']} bytes, deliveryReady={delivery_ready})")
        for w in warnings:
            print(f"  [WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
