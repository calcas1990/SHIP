"""轻量级 3.0 中文目录按需初始化与纯标准库 OOXML .xlsx 按需导出（零外部依赖）。"""
import json
import zipfile
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from .common import (
    LAYOUT_LEGACY,
    LAYOUT_V3,
    V3_MARKETING_SUBDIRS,
    V3_PHASE_SUBDIRS,
    V3_PLANNING_SHEETS,
    V3_SKU_SUBDIRS,
    V3_STAGE_DIRS,
    V3_STORAGE_ONLY_STAGES,
    detect_project_layout,
    need,
    sku_folder_name,
)

WORKBOOK_SPECS = {
    "brief": ("01", "产品研发任务书.xlsx"),
    "competitors": ("02", "竞品分析表.xlsx"),
    "prototyping": ("04", "产品打样清单.xlsx"),
    "planning": ("05", "产品规划总表.xlsx"),
    "cooperation": ("05", "三方合作与经营测算表.xlsx"),
    "packaging": ("06", "包装物料及成本清单.xlsx"),
}


def _col_letter(idx: int) -> str:
    out = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        out = chr(65 + rem) + out
    return out


def _is_numeric(val) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    return isinstance(val, (int, float, Decimal))


def _sheet_xml(headers: list[str], rows: list[list]) -> bytes:
    all_rows = [list(headers), *[list(r) for r in rows]]
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]
    for r_idx, row in enumerate(all_rows, 1):
        lines.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row, 1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                continue
            if isinstance(val, dict) and "formula" in val:
                f_str = escape(str(val["formula"]).lstrip("="))
                cached = val.get("value")
                if cached is None:
                    lines.append(f'<c r="{ref}"><f>{f_str}</f></c>')
                elif _is_numeric(cached):
                    s_cached = format(cached, "f") if isinstance(cached, Decimal) else str(cached)
                    lines.append(f'<c r="{ref}"><f>{f_str}</f><v>{escape(s_cached)}</v></c>')
                else:
                    lines.append(f'<c r="{ref}" t="str"><f>{f_str}</f><v>{escape(str(cached))}</v></c>')
            elif isinstance(val, str) and val.startswith("=") and len(val) > 1:
                lines.append(f'<c r="{ref}"><f>{escape(val[1:])}</f></c>')
            elif _is_numeric(val):
                s_val = format(val, "f") if isinstance(val, Decimal) else str(val)
                lines.append(f'<c r="{ref}" t="n"><v>{escape(s_val)}</v></c>')
            else:
                lines.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>'
                )
        lines.append("</row>")
    lines.append("</sheetData></worksheet>")
    return "".join(lines).encode("utf-8")


def write_ooxml_xlsx(target: Path, sheets: list[tuple[str, list[str], list[list]]]) -> Path:
    """用纯 Python 标准库写出合法、可被 Excel/LibreOffice/zipfile+xml 打开的 OOXML .xlsx。"""
    need(bool(sheets), "至少需要 1 张工作表")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns_pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    ns_ct = "http://schemas.openxmlformats.org/package/2006/content-types"

    overrides = [
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    wb_sheets = []
    wb_rels = [
        f'<Relationship Id="rIdStyles" Type="{ns_rel}/styles" Target="styles.xml"/>'
    ]
    sheet_parts = {}
    for idx, (name, headers, rows) in enumerate(sheets, 1):
        safe_name = str(name).strip()[:31] or f"Sheet{idx}"
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_sheets.append(f'<sheet name="{escape(safe_name)}" sheetId="{idx}" r:id="rId{idx}"/>')
        wb_rels.append(
            f'<Relationship Id="rId{idx}" Type="{ns_rel}/worksheet" Target="worksheets/sheet{idx}.xml"/>'
        )
        sheet_parts[f"xl/worksheets/sheet{idx}.xml"] = _sheet_xml(headers, rows)

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{ns_ct}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + "".join(overrides)
        + "</Types>"
    ).encode("utf-8")
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{ns_pkg}">'
        f'<Relationship Id="rId1" Type="{ns_rel}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    ).encode("utf-8")
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{ns_main}" xmlns:r="{ns_rel}"><sheets>'
        + "".join(wb_sheets)
        + "</sheets></workbook>"
    ).encode("utf-8")
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{ns_pkg}">'
        + "".join(wb_rels)
        + "</Relationships>"
    ).encode("utf-8")
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{ns_main}">'
        '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
        "</styleSheet>"
    ).encode("utf-8")

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        for part_name, payload in sheet_parts.items():
            zf.writestr(part_name, payload)
    return target


def _normalize_stage_codes(stages) -> list[str]:
    if stages is None:
        return []
    if isinstance(stages, str):
        raw = [s.strip() for s in stages.split(",") if s.strip()]
    else:
        raw = [str(s).strip() for s in stages if str(s).strip()]
    if "full" in raw or "all" in raw:
        return list(V3_STAGE_DIRS.keys())
    out = []
    for item in raw:
        code = item.zfill(2) if item.isdigit() else item
        need(code in V3_STAGE_DIRS, f"未知阶段编号：{item}（可选：{', '.join(V3_STAGE_DIRS)}）")
        if code not in out:
            out.append(code)
    return out


def init_v3_layout(
    project_root: Path,
    stages=None,
    skus: list[dict] | None = None,
    marketing_modules: list[str] | None = None,
) -> dict:
    """按实际委托阶段按需初始化 3.0 中文项目目录；旧 2.x 项目保持只读兼容，绝不原位迁移或写回。"""
    root = Path(project_root).expanduser().resolve()
    if root.exists() and detect_project_layout(root) == LAYOUT_LEGACY:
        return {
            "passed": True,
            "layoutVersion": LAYOUT_LEGACY,
            "readOnlyLegacy": True,
            "created": [],
            "warnings": ["[LEGACY_READONLY] 检测到旧 2.x 项目目录，保持只读兼容，未执行目录初始化或写回。"],
        }

    codes = _normalize_stage_codes(stages)
    need(bool(codes), "请通过 stages 显式指定要初始化的阶段（如 02,04 或 full），不默认全建无用目录")
    root.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    def _mk(p: Path):
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
            created.append(str(p.relative_to(root)))

    for code in codes:
        top = root / V3_STAGE_DIRS[code]
        _mk(top)
        if code in V3_STORAGE_ONLY_STAGES:
            continue
        for phase in V3_PHASE_SUBDIRS:
            _mk(top / phase)
        if code == "04" and skus:
            final_dir = top / "最终结果"
            _mk(final_dir / "00-系列整体")
            seen = set()
            idx = 0
            for item in skus:
                sku_code = str(item.get("sku") or item.get("id") or "").strip()
                if not sku_code or sku_code in seen:
                    continue
                seen.add(sku_code)
                idx += 1
                sku_name = str(item.get("name") or sku_code).strip()
                sku_dir = final_dir / sku_folder_name(idx, sku_code, sku_name)
                _mk(sku_dir)
                for sub in V3_SKU_SUBDIRS:
                    _mk(sku_dir / sub)
        if code == "07":
            final_dir = top / "最终结果"
            subs = marketing_modules if marketing_modules else list(V3_MARKETING_SUBDIRS)
            for sub in subs:
                need(sub in V3_MARKETING_SUBDIRS, f"未知 07 营销子目录：{sub}")
                _mk(final_dir / sub)

    return {
        "passed": True,
        "layoutVersion": LAYOUT_V3,
        "readOnlyLegacy": False,
        "projectRoot": str(root),
        "stages": codes,
        "createdCount": len(created),
        "created": created,
    }


def init_design_exploration_manifest(project_root: Path, data: dict | None = None) -> dict:
    """初始化 04-产品设计/过程/design-exploration-manifest.json，结构化登记竞品去背横排、14/35/18/26 类排雷、矢量线稿与每类 AI >=10 款探索。"""
    root = Path(project_root).expanduser().resolve()
    if root.exists() and detect_project_layout(root) == LAYOUT_LEGACY:
        return {
            "passed": False,
            "layoutVersion": LAYOUT_LEGACY,
            "readOnlyLegacy": True,
            "errors": ["[LEGACY_READONLY] 旧 2.x 项目保持只读兼容，不写入 3.0 设计前置清单"],
        }
    payload = data if isinstance(data, dict) else {}
    target = root / V3_STAGE_DIRS["04"] / "过程" / "design-exploration-manifest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "jewelry-v3-design-exploration-v1",
        "seriesName": str(payload.get("seriesName") or ""),
        "competitorCutoutBoard": payload.get("competitorCutoutBoard") or {
            "path": "",
            "sampledDate": "",
            "competitorCount": 0,
            "notes": "市面同类基本型实拍抠图透明背景统一尺度横排对比",
        },
        "ipClearance": payload.get("ipClearance") or {
            "trademarkClasses": ["14", "35", "18", "26"],
            "designPatentChecked": True,
            "checkedDate": "",
            "conclusion": "",
            "evidenceRefs": [],
        },
        "vectorLineArt": payload.get("vectorLineArt") or {
            "basicFormPath": "",
            "auxiliaryGraphicsPaths": [],
            "goldenRatioGridNotes": "",
        },
        "aiExplorationCategories": list(payload.get("aiExplorationCategories") or []),
    }
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "passed": True,
        "layoutVersion": LAYOUT_V3,
        "manifestPath": str(target),
        "relativePath": str(target.relative_to(root)),
        "manifest": manifest,
    }


def _load_existing_json(root: Path, rel_candidates: tuple[str, ...]) -> dict:
    for rel in rel_candidates:
        p = root / rel
        if p.is_file():
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    return obj
            except (OSError, ValueError):
                continue
    return {}


def _build_brief_sheets(data: dict) -> list[tuple[str, list[str], list[list]]]:
    task = data.get("brief") or data
    rows = [
        ["系列名称", task.get("seriesName", "")],
        ["研发背景", task.get("background", "")],
        ["目标客群", task.get("targetAudience", "")],
        ["销售目标", task.get("salesTarget", "")],
        ["毛利率底线", task.get("marginFloor", "")],
        ["开发预算上限", task.get("budgetCap", "")],
        ["上市时间窗", task.get("launchWindow", "")],
    ]
    return [("产品研发任务书", ["项目", "内容"], rows)]


def _build_competitor_sheets(data: dict) -> list[tuple[str, list[str], list[list]]]:
    items = data.get("competitors") or []
    headers = ["品牌", "款名", "品类", "材质成色", "克重(g)", "主石", "零售价(元)", "渠道", "核心卖点", "采样日期"]
    rows = [
        [
            it.get("brand", ""),
            it.get("name", ""),
            it.get("category", ""),
            it.get("material", ""),
            it.get("weightG", ""),
            it.get("mainStone", ""),
            it.get("priceCny", ""),
            it.get("channel", ""),
            it.get("sellingPoint", ""),
            it.get("sampledAt", ""),
        ]
        for it in items
    ]
    return [("竞品分析表", headers, rows)]


def _build_planning_sheets(root: Path, data: dict) -> list[tuple[str, list[str], list[list]]]:
    """生成固定 8 张工作表的《产品规划总表.xlsx》，通过 planning_ssot 单一事实源适配器统一读数。"""
    from .planning_ssot import normalize_planning_snapshot

    snap = normalize_planning_snapshot(data, project_root=root)
    skus = snap["skus"]

    # 1. 渠道规划
    tier_rows = [
        [
            tier_code,
            info.get("label", ""),
            info.get("uniqueSkuCount", len(info.get("skus") or [])),
            info.get("initialLaunchUnits", 0),
            info.get("appointmentCount", 0),
            info.get("pricingMode", ""),
        ]
        for tier_code, info in snap["tiers"].items()
    ]
    # 2. 产品规划
    prod_rows = [
        [
            s.get("sku", ""),
            s.get("name", ""),
            s.get("category", ""),
            s.get("operatingRole", ""),
            s.get("productAttribute", ""),
            s.get("material", ""),
            s.get("targetWeightG", ""),
            s.get("retailPrice", ""),
            s.get("exclusiveTier", ""),
        ]
        for s in skus
    ]
    # 3. 渠道配货
    alloc_rows = [
        [
            row.get("tier", ""),
            row.get("sku", ""),
            row.get("mode", "sale"),
            row.get("stores", ""),
            row.get("perStore", ""),
            row.get("reserve", ""),
            row.get("netProduction", ""),
        ]
        for row in snap["allocations"]
    ]
    # 4. 价格规划
    price_rows = [
        [
            s.get("sku", ""),
            s.get("name", ""),
            s.get("priceTier", ""),
            s.get("pricingMode", ""),
            s.get("retailPrice", ""),
        ]
        for s in skus
    ]
    # 5. 成本利润
    cost_rows = [
        [
            c.get("sku", ""),
            c.get("name", ""),
            c.get("bomTotal", ""),
            c.get("retailPrice", ""),
            c.get("grossMarginPct", ""),
            c.get("stressGoldPlus15MarginPct", ""),
            c.get("stressGoldMinus15MarginPct", ""),
        ]
        for c in skus
    ]
    # 6. 销售预测（显式分列四层数量口径，严禁混用或等同）
    forecast_rows = [
        [
            f.get("wave", ""),
            f.get("tier", ""),
            f.get("factoryShipments", "未知"),
            f.get("channelPurchases", "未知"),
            f.get("storeAllocation", "未知"),
            f.get("consumerRetailSales", f.get("forecastUnits", "未知")),
            f.get("forecastRevenueCny", ""),
            f.get("bepUnits", ""),
        ]
        for f in snap["salesForecast"]
    ]
    # 7. 上市计划
    launch_rows = [
        [
            l.get("wave", ""),
            l.get("skus", ""),
            l.get("launchDate", ""),
            l.get("firstBatchUnits", ""),
            l.get("packagingLeadDays", ""),
        ]
        for l in snap["launchPlan"]
    ]
    # 8. 研发任务
    rd_rows = [
        [
            s.get("sku", ""),
            s.get("name", ""),
            s.get("targetWeightG", ""),
            s.get("costCapCny", ""),
            s.get("dueDate", ""),
            s.get("owner", ""),
        ]
        for s in skus
    ]

    sheet_defs = [
        (V3_PLANNING_SHEETS[0], ["渠道层级", "定位", "入选款数", "首铺现货件数", "预约款数", "定价模式"], tier_rows),
        (V3_PLANNING_SHEETS[1], ["款号", "品名", "品类", "经营角色", "产品属性", "材质", "目标克重(g)", "建议零售价(元)", "专供渠道"], prod_rows),
        (V3_PLANNING_SHEETS[2], ["渠道层级", "款号", "配货模式", "首铺门店数", "单店配货", "独立备货", "首批净生产数"], alloc_rows),
        (V3_PLANNING_SHEETS[3], ["款号", "品名", "价格档位", "定价模式", "建议零售价(元)"], price_rows),
        (V3_PLANNING_SHEETS[4], ["款号", "品名", "单件BOM成本(元)", "建议零售价(元)", "基准毛利率(%)", "金价+15%毛利(%)", "金价-15%毛利(%)"], cost_rows),
        (V3_PLANNING_SHEETS[5], ["波次", "渠道层级", "工厂出货量(件)", "渠道采购量(件)", "门店铺货量(件)", "消费者实际购买量(件)", "预计销售额(元)", "盈亏平衡点(件)"], forecast_rows),
        (V3_PLANNING_SHEETS[6], ["波次", "入选款号", "上市日期", "首批生产量", "包材周期(天)"], launch_rows),
        (V3_PLANNING_SHEETS[7], ["款号", "品名", "克重上限(g)", "成本上限(元)", "交付节点", "负责人"], rd_rows),
    ]
    return sheet_defs


def _build_prototyping_sheets(data: dict) -> list[tuple[str, list[str], list[list]]]:
    skus = data.get("skus") or data.get("prototyping") or []
    headers = ["序号", "款号", "品名", "材质成色", "目标净重(g)", "主副石规格", "工艺要求", "打样数量", "状态"]
    rows = [
        [
            idx,
            s.get("sku") or s.get("skuCode") or "",
            s.get("name", ""),
            s.get("material", ""),
            s.get("targetWeightG") or s.get("weightG") or "",
            s.get("stones", ""),
            s.get("craft", ""),
            s.get("sampleQty", 1),
            s.get("status", "待起版"),
        ]
        for idx, s in enumerate(skus, 1)
    ]
    return [("产品打样清单", headers, rows)]


def _build_packaging_sheets(root: Path, data: dict) -> list[tuple[str, list[str], list[list]]]:
    pkg_json = _load_existing_json(
        root,
        (
            f"{V3_STAGE_DIRS['06']}/过程/packaging-spec.json",
            "05-vi-packaging/packaging/packaging-spec.json",
        ),
    )
    items = data.get("packagingItems") or pkg_json.get("items") or []
    headers = ["物料名称", "适用渠道", "材质规格", "印后工艺", "起订量", "单价(元)", "占零售价比例(%)"]
    rows = [
        [
            it.get("name", ""),
            it.get("tier", ""),
            it.get("material", ""),
            it.get("finish", ""),
            it.get("moq", ""),
            it.get("unitCostCny", ""),
            it.get("costRatioPct", ""),
        ]
        for it in items
    ]
    return [("包装物料及成本清单", headers, rows)]


def _build_cooperation_sheets(data: dict) -> list[tuple[str, list[str], list[list]]]:
    """构建输入与公式严格分离的可编辑三方合作工作簿（参数 / 工费三层口径 / 产品成本 / 渠道批次 / 合作结算 / 投入回收）。
    全链 100% 活公式联动（禁止静态写死），先算工厂实际利润与打版回收周期，再反推我方合理收费上限，并显式标注「待核实」。
    """
    from .cooperation import compute_three_party_economics, evaluate_sku_unit_economics

    coop_in = data.get("cooperation") or data
    already_computed = bool(
        isinstance(coop_in, dict)
        and (coop_in.get("calculationOrder") or coop_in.get("feeEvidence") or coop_in.get("feasibilityAssessment"))
    )
    if already_computed:
        econ = coop_in
    elif isinstance(coop_in, dict) and ("settlement" in coop_in or "ourSide" in coop_in or "factorySide" in coop_in):
        econ = compute_three_party_economics(coop_in)
    else:
        econ = {}
    if isinstance(data.get("skuEconomics"), dict) and "skus" in data["skuEconomics"]:
        unit_res = data["skuEconomics"]
    elif isinstance(coop_in, dict) and "unitEconomics" in coop_in:
        unit_res = evaluate_sku_unit_economics(coop_in["unitEconomics"])
    else:
        unit_res = {}
    settlement = econ.get("settlement") or {}
    our = econ.get("ourSide") or {}
    fac = econ.get("factorySide") or {}
    rq = econ.get("reverseQuote") or {}
    terms = (coop_in.get("settlement") or {}).get("terms") or coop_in.get("terms") or {}
    fac_in = coop_in.get("factorySide") or {}
    our_in = coop_in.get("ourSide") or {}
    rq_in = coop_in.get("reverseQuote") or {}

    quote_label = econ.get("verificationLabel") or (unit_res.get("portfolio") or {}).get("verificationLabel") or "待核实"
    vol_layers = econ.get("volumeLayers") or {}
    fee_ev = (econ.get("feeEvidence") or {}).get("items") or {}
    rd_bd = our.get("rdCostBreakdown") or {}
    expected_net_units = rq.get("expectedNetUnits") or fac.get("shippedUnits") or settlement.get("cumulativeNetUnits") or 0
    monthly_units = fac_in.get("monthlySalesUnits") or fac_in.get("expectedMonthlyUnits") or (econ.get("bottomUpSales") or {}).get("totalMonthlyConsumerUnits") or 0
    fac_min_retained = rq_in.get("factoryMinRetainedContribution", fac_in.get("minRetainedContribution", 0))
    our_target_contrib = rq_in.get("targetContribution", our_in.get("targetContribution", 0))

    def _ev_label(k: str) -> str:
        item = fee_ev.get(k) or {}
        return item.get("label") or "未知"

    # 1. 参数表（纯输入单元格 + 依据状态与四层数量口径，缺依据显式标「未知」）
    param_rows = [
        ["免收门槛(N)", settlement.get("freeUnits", terms.get("freeUnits", 0)), "件", f"依据：{_ev_label('freeThreshold')}"],
        ["起收单价(设计费)", settlement.get("unitRate", terms.get("unitRate", 0)) or 0, "元/件", f"依据：{_ev_label('designFee')}"],
        ["我方研发固定投入(人员工时+外部支出)", our.get("fixedCost", 0), "元", rd_bd.get("costLabel") or "未知"],
        ["已确认渠道服务费", our.get("confirmedChannelFee", 0), "元", f"依据：{_ev_label('channelServiceFee')}"],
        ["工厂单件出厂结算收入", fac.get("supplyNetPrice", 0), "元/件", f"工费依据：{_ev_label('laborFee')}"],
        ["工厂单件生产成本", fac.get("unitProductionTotalCost", 0), "元/件", f"工费依据：{_ev_label('laborFee')}"],
        ["工厂打版开模投入", fac.get("moldAndSamplingCost", 0), "元", f"依据：{_ev_label('moldFee')}"],
        ["预计月销量(底向上)", monthly_units, "件/月", "单店底向上推算" if econ.get("bottomUpSales") else "输入"],
        ["工厂最低合理留存", fac_min_retained, "元", "输入"],
        ["我方目标贡献", our_target_contrib, "元", "输入"],
        ["预计累计净销量", expected_net_units, "件", "输入"],
        ["报价核实状态", quote_label, "标记", "系统判定"],
        ["四层口径-工厂出货量", vol_layers.get("factoryShipments", "未知"), "件", "严禁与零售销量混用"],
        ["四层口径-渠道采购量", vol_layers.get("channelPurchases", "未知"), "件", "严禁与零售销量混用"],
        ["四层口径-门店铺货量", vol_layers.get("storeAllocation", "未知"), "件", "严禁与零售销量混用"],
        ["四层口径-消费者实际购买量", vol_layers.get("consumerRetailSales", "未知"), "件", "底向上/实销口径"],
        ["我方人员工时成本小计", rd_bd.get("knownStaffTotal", "未知"), "元", rd_bd.get("costLabel") or "未知"],
        ["我方外部支出小计", rd_bd.get("knownExternalTotal", "未知"), "元", rd_bd.get("costLabel") or "未知"],
        ["我方变动成本总额", our.get("variableCost", 0), "元", "单件变动成本×累计净售"],
        ["其他已确认收入", our.get("otherConfirmedRevenue", 0), "元", "已确认其他收入"],
        ["按件计费模式", settlement.get("pricingMode", terms.get("pricingMode", "uniform")), "模式", "uniform/marginal_tiers/per_sku"],
    ]

    # 2. 工费三层口径表（按克/按件/特艺附加费 + 生产成本/出厂工费/零售工费严格分离 + 活公式）
    labor_rows = []
    labor_items = list(coop_in.get("laborItems") or [])
    if not labor_items and fac.get("laborBreakdown"):
        labor_items.append({"sku": fac_in.get("sku") or "SERIES-MAIN", "laborBreakdown": fac["laborBreakdown"]})
    if not labor_items:
        for s in unit_res.get("skus") or []:
            if s.get("laborBreakdown"):
                labor_items.append({"sku": s["sku"], "laborBreakdown": s["laborBreakdown"]})
    for idx, item in enumerate(labor_items, 2):
        lb = item["laborBreakdown"]
        tp = lb["tiers"]["productionCost"]
        te = lb["tiers"]["exFactoryLabor"]
        tr = lb["tiers"]["retailLabor"]
        mr = lb.get("marketResearch") or {}
        labor_rows.append([
            item.get("sku", f"SKU-{idx-1}"),
            lb["weightG"],
            tp["perGram"]["mid"],
            tp["perPiece"]["mid"],
            tp["specialCraftSurcharge"]["mid"],
            {"formula": f"B{idx}*C{idx}+D{idx}+E{idx}", "value": tp["midTotal"]},
            te["perGram"]["mid"],
            te["perPiece"]["mid"],
            te["specialCraftSurcharge"]["mid"],
            {"formula": f"B{idx}*G{idx}+H{idx}+I{idx}", "value": te["midTotal"]},
            {"formula": f"J{idx}-F{idx}", "value": lb["factoryProcessingMarginMid"]},
            tr["perGram"]["mid"],
            tr["perPiece"]["mid"],
            tr["specialCraftSurcharge"]["mid"],
            {"formula": f"B{idx}*L{idx}+M{idx}+N{idx}", "value": tr["midTotal"]},
            {"formula": f"O{idx}-J{idx}", "value": lb["channelLaborMarkupMid"]},
            lb["verificationLabel"],
            f"{mr.get('market', '')} {mr.get('craftCategory', '')} {mr.get('source', '')} {mr.get('researchedAt', '')}".strip(),
        ])

    # 3. 产品成本表（输入 + 活公式百分数口径 + 报价状态）
    cost_rows = []
    for idx, s in enumerate(unit_res.get("skus") or [], 2):
        cost_rows.append([
            s["sku"],
            s["qty"],
            s["netRetailPrice"],
            s["unitCostBase"],
            {"formula": f"IF(C{idx}>0,ROUND((C{idx}-D{idx})/C{idx}*100,2),0)", "value": s["grossMarginBasePct"]},
            s["allowableGoldWeightG"],
            s["actualWeightG"],
            {"formula": f"F{idx}-G{idx}", "value": s["weightHeadroomG"]},
            s.get("verificationLabel", quote_label),
        ])

    # 4. 渠道批次表
    batch_rows = []
    for st in ((data.get("channelPlan") or {}).get("scopes") or {}).get("firstBatch", {}).get("stores") or []:
        batch_rows.append([
            st.get("storeId", ""),
            st.get("channelTier", ""),
            st.get("procurementMode", ""),
            st.get("capitalBearer", ""),
            st.get("firstBatchUnits", 0),
            st.get("firstBatchCapital", 0),
        ])

    # 5. 合作结算表（适配 uniform / marginal_tiers / per_sku 活公式联动）
    pricing_mode = str(settlement.get("pricingMode") or terms.get("pricingMode") or "uniform")
    tiers_cfg = list(terms.get("tiers") or settlement.get("tiers") or [])

    def _tier_excel_formula(cell_ref: str) -> str:
        parts: list[str] = []
        prev_cap = 0
        for idx_t, t in enumerate(tiers_cfg):
            rate = str(t.get("rate", 0))
            cap = t.get("upTo")
            if cap is None or idx_t == len(tiers_cfg) - 1 and cap is None:
                parts.append(f"MAX(0,{cell_ref}-{prev_cap})*{rate}")
                break
            cap_i = int(cap)
            parts.append(f"MAX(0,MIN({cell_ref},{cap_i})-{prev_cap})*{rate}")
            prev_cap = cap_i
            if idx_t == len(tiers_cfg) - 1:
                parts.append(f"MAX(0,{cell_ref}-{prev_cap})*{rate}")
        return "+".join(parts) if parts else f"{cell_ref}*参数!$B$3"

    mode_note = {
        "uniform": "均一单价(联动参数!B3)",
        "marginal_tiers": "超额累进阶梯公式",
        "per_sku": "分款按单序汇总(按期增量累计)",
    }.get(pricing_mode, pricing_mode)

    settle_rows = []
    for idx, p in enumerate(settlement.get("periods") or [], 2):
        cum_formula = f"B{idx}-C{idx}" if idx == 2 else f"D{idx-1}+B{idx}-C{idx}"
        bill_formula = f"MAX(0,D{idx}-参数!$B$2)"
        if pricing_mode == "marginal_tiers":
            acc_formula = _tier_excel_formula(f"E{idx}")
            delta_cell = {"formula": f"F{idx}" if idx == 2 else f"F{idx}-F{idx-1}", "value": p["periodFeeDelta"]}
        elif pricing_mode == "per_sku":
            acc_formula = f"SUM($G$2:G{idx})"
            delta_cell = p["periodFeeDelta"]
        else:
            acc_formula = f"E{idx}*参数!$B$3"
            delta_cell = {"formula": f"F{idx}" if idx == 2 else f"F{idx}-F{idx-1}", "value": p["periodFeeDelta"]}
        adj_v = p.get("approvedAdjustment", 0)
        rec_base = f"G{idx}-H{idx}" if idx == 2 else f"I{idx-1}+G{idx}-H{idx}"
        rec_formula = f"{rec_base}+{adj_v}" if adj_v else rec_base
        settle_rows.append([
            p["period"],
            p["soldUnits"],
            p["validReturnedUnits"],
            {"formula": cum_formula, "value": p["cumulativeNetUnits"]},
            {"formula": bill_formula, "value": p["cumulativeBillableUnits"]},
            {"formula": acc_formula, "value": p["cumulativeAccruedFee"]},
            delta_cell,
            p["periodCashReceived"],
            {"formula": rec_formula, "value": p["endingReceivableBalance"]},
            mode_note,
        ])

    # 6. 投入回收表（强顺序活公式：B2-B5 先算工厂真实利润与扣费后打版回收周期，B6-B9 先判免收门槛再反推区间，B10-B16 补扣变动成本并纳入其他已确认收入）
    last_r = max(2, len(settle_rows) + 1)
    rq_status_label = {
        "FEASIBLE": "可行",
        "NOT_TRIGGERED": "不可行-未达免收门槛",
        "FACTORY_INFEASIBLE": "不可行-工厂无承受空间",
        "NO_INTERSECTION": "不可行-区间不相交",
    }.get(str(rq.get("status") or ""), str(rq.get("status") or "待核实"))
    payback_units_formula = (
        "IF(参数!B8<=0,0,IF(B2<=0,0,IF(B2*参数!B2>=参数!B8,ROUNDUP(参数!B8/B2,0),"
        "IF(B2-参数!B3>0,参数!B2+ROUNDUP((参数!B8-B2*参数!B2)/(B2-参数!B3),0),0))))"
    )
    roi_rows = [
        ["工厂扣费前单件贡献", {"formula": "参数!B6-参数!B7", "value": fac.get("freePeriodUnitContribution", 0)}, "元/件"],
        ["工厂打版回收件数(扣费后)", {"formula": payback_units_formula, "value": fac.get("paybackUnits", 0) or 0}, "件"],
        ["工厂预计打版回收周期", {"formula": "IF(AND(B3>0,参数!B9>0),ROUND(B3/参数!B9,2),0)", "value": fac.get("paybackMonths", 0) or 0}, "月"],
        ["工厂扣费前总利润", {"formula": "IF(ISNUMBER(参数!B14),B2*参数!B14-参数!B8,B2*参数!B12-参数!B8)", "value": fac.get("totalPreFeeContribution", 0)}, "元"],
        ["预计计费件数", {"formula": "MAX(0,参数!B12-参数!B2)", "value": rq.get("expectedBillableUnits", 0)}, "件"],
        ["我方合理收费上限(基于工厂真实利润)", {"formula": "IF(AND(B6>0,B5>参数!B10),ROUND((B5-参数!B10)/B6,2),0)", "value": rq.get("factoryMaxUnitFee", 0) or 0}, "元/件"],
        ["我方最低可接受单价", {"formula": "IF(B6>0,ROUND(MAX(0,参数!B4+参数!B20+参数!B11-参数!B5-参数!B21)/B6,2),0)", "value": rq.get("minAcceptableUnitFee", 0) or 0}, "元/件"],
        ["工厂承受空间与可行性判定", {"formula": 'IF(B6<=0,"不可行-未达免收门槛",IF(B5<=参数!B10,"不可行-工厂无承受空间",IF(B8<=B7,"可行","不可行-区间不相交")))', "value": rq_status_label}, "判定"],
        ["工厂累计应计费", {"formula": f"合作结算!F{last_r}" if settle_rows else "0", "value": our.get("factoryAccruedFee", 0)}, "元"],
        ["已确认渠道服务费", {"formula": "参数!B5", "value": our.get("confirmedChannelFee", 0)}, "元"],
        ["项目累计应计收入", {"formula": "B10+B11+参数!B21", "value": our.get("totalAccruedRevenue", 0)}, "元"],
        ["我方总投入(固定+变动)", {"formula": "参数!B4+参数!B20", "value": our.get("totalCost", 0)}, "元"],
        ["项目贡献", {"formula": "B12-B13", "value": our.get("projectContribution", 0)}, "元"],
        ["无渠道费基准贡献", {"formula": "B10+参数!B21-B13", "value": (our.get("baselineWithoutChannelFee") or {}).get("projectContribution", 0)}, "元"],
        ["报价核实状态", {"formula": "参数!B13", "value": quote_label}, "标记"],
    ]

    return [
        ("参数", ["参数项", "数值", "单位", "来源"], param_rows),
        (
            "工费三层口径",
            [
                "款号", "净重(g)",
                "生产按克(元/g)", "生产按件(元)", "生产特艺附加(元)", "生产工费合计(元)",
                "出厂按克(元/g)", "出厂按件(元)", "出厂特艺附加(元)", "出厂工费合计(元)", "工厂加工毛差(元)",
                "零售按克(元/g)", "零售按件(元)", "零售特艺附加(元)", "零售工费合计(元)", "渠道工费加价(元)",
                "报价状态", "调研来源与日期",
            ],
            labor_rows,
        ),
        ("产品成本", ["款号", "数量", "净售价(元)", "基准成本(元)", "毛利率(%)", "允许金重(g)", "实际金重(g)", "克重余量(g)", "报价状态"], cost_rows),
        ("渠道批次", ["门店", "渠道层级", "采购模式", "资金承担方", "首批件数", "首批资金(元)"], batch_rows),
        ("合作结算", ["周期", "当期售出", "有效退货", "累计净售", "累计计费件", "累计应计费(元)", "本期变动(元)", "本期到账(元)", "期末应收(元)", "计费口径说明"], settle_rows),
        ("投入回收", ["指标", "数值", "单位"], roi_rows),
    ]


def export_standard_xlsx(project_root: Path, workbooks, data: dict | None = None) -> dict:
    """按实际委托按需导出标准业务 Excel（纯标准库生成，不默认全量生成，旧 2.x 项目只读拒绝写回）。"""
    root = Path(project_root).expanduser().resolve()
    if root.exists() and detect_project_layout(root) == LAYOUT_LEGACY:
        return {
            "passed": False,
            "layoutVersion": LAYOUT_LEGACY,
            "readOnlyLegacy": True,
            "exported": [],
            "errors": ["[LEGACY_READONLY] 检测到旧 2.x 项目目录，保持只读兼容，禁止写回 3.0 Excel。"],
        }

    if isinstance(workbooks, str):
        req = [w.strip() for w in workbooks.split(",") if w.strip()]
    else:
        req = [str(w).strip() for w in (workbooks or []) if str(w).strip()]
    need(bool(req), f"请显式指定要导出的工作簿（可选：{', '.join(WORKBOOK_SPECS)}），不默认全量生成")
    payload = data or {}
    exported = []
    for key in req:
        need(key in WORKBOOK_SPECS, f"未知工作簿类型：{key}（可选：{', '.join(WORKBOOK_SPECS)}）")
        stage_code, filename = WORKBOOK_SPECS[key]
        out_path = root / V3_STAGE_DIRS[stage_code] / "最终结果" / filename
        if key == "brief":
            sheets = _build_brief_sheets(payload)
        elif key == "competitors":
            sheets = _build_competitor_sheets(payload)
        elif key == "planning":
            sheets = _build_planning_sheets(root, payload)
        elif key == "cooperation":
            sheets = _build_cooperation_sheets(payload)
        elif key == "prototyping":
            sheets = _build_prototyping_sheets(payload)
        else:
            sheets = _build_packaging_sheets(root, payload)
        write_ooxml_xlsx(out_path, sheets)
        exported.append({
            "workbook": key,
            "path": str(out_path),
            "relativePath": str(out_path.relative_to(root)),
            "sheetNames": [s[0] for s in sheets],
            "sheetCount": len(sheets),
            "bytes": out_path.stat().st_size,
        })

    return {
        "passed": True,
        "layoutVersion": LAYOUT_V3,
        "projectRoot": str(root),
        "exportedCount": len(exported),
        "exported": exported,
    }
