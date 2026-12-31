# 珠宝循证工艺与参数溯源规范（Evidence Grounding）

本规范服务 [jewelry-rd 领域包](../README.md)（重点挂接 `01`、`03`、`04` 阶段与 `jewelry_gate_check.py`），确保一切黄金工艺、硬度（HV）、壁厚、微镶极限与 CAD 公差宣称均**有据可查、边界透明、绝不编造标准号或条款**。

## 1. 三份 JSON 底库单一职责（防双真相源漂移）

| 底库文件 | 唯一职责 | 严禁越界 |
|---|---|---|
| [jewelry-materials.json](jewelry-materials.json) | 贵金属密度、默认损耗、基础防氧化标志；宝石莫氏硬度、IOR、耐热/露爪开关 | 不写细分黄金工艺 HV 或标准解读 |
| [engineering-gates.json](engineering-gates.json) | L0 脚本商业量产一票否决硬门禁阈值、包装公差、毛利底线、广告法违禁词 | 不写高定超极限特例或 PBR 参考 |
| [craft-standards-matrix.json](craft-standards-matrix.json) | 权威国标/行标/团标目录、5 大黄金品类、8 大表面工艺（含 Blender PBR 参考）、3 层微镶极限与 6 项公开 CAD 公差 | 通过 `metalRef` / `gateRef` 外键引用前两表，不重复抄录密度与默认门禁 |

## 2. 查证优先级与防编造铁律

1. **L1 本地底库优先（默认零外网开销）**：涉及黄金品类硬度、标准全称、8 大表面工艺、微镶分层与常规铸造公差，先查 [craft-standards-matrix.json](craft-standards-matrix.json)。
2. **L2 开工实时锁价与按需外网检索**：每次新项目启动阶段 01/02 前，先获取本机当前系统日期并强制联网拉取当日（或最近交易日）三类行情附来源链接写入 `COLLECTION_BRIEF.md`：① **大盘原料实时价**（上海黄金交易所 `Au9999` / `Pt9995` / `Ag9999` 与 `USD/CNY` 汇率，`Au750` 按 `Au9999 × 0.75` 换算，专供 BOM）；② **品牌零售挂牌价**（主流头部珠宝品牌当日足金零售挂牌价，专供竞品对标，严禁混入 BOM）；③ **配石/玉石/水贝工费公开区间**（统一标注 `[ESTIMATE_NEEDS_FACTORY_QUOTE]` 待工厂复核）。严禁凭模型记忆编造金价，离线无网须停下请老板提供当日基准价后再算 BOM；其余新型工艺或标准修订按需检索并记来源日期。
3. **未获全文禁止臆测**：凡标准仅核验到公开摘要（底库标注 `public_scope_only`，如 `QB/T 5793-2024`、`T/CGA 019-2021`、`T/SZS 4033-2022` 的付费全文细则），**严禁凭记忆编造条款编号或测试载荷**；落地验收细节一律交由工厂试版或质检报告闭环。
4. **实证纠偏留痕**：`T/SZS 4033-2022` 为《无氰电铸硬金饰品》（非 5G 熔炼金）；`QB/T 5793-2024` 未设定全品类统一强制壁厚；单靠机器喷砂不可宣称古法金（`T/CGA 019-2021`）。

## 3. `evidence_refs` 标准引用格式

- **Markdown 文档（`COLLECTION_BRIEF.md` / 阶段报告）**：
  - 列表/行内块格式：`evidence_refs: [GOLD-18K-ALLOY, PAVE-TIER-L2-COMMERCIAL, CAD-POLISH-ALLOWANCE]`
  - 或行内标签：`[REF:STD-QBT-5793-2024]`
- **JSON 起版单（`FACTORY_TECH_PACK.json`）**：
  - 顶层可选字符串数组：`"evidenceRefs": ["GOLD-18K-ALLOY", "CAD-MIN-WALL-080", "CAD-POLISH-ALLOWANCE"]`
- **三类合法引用取值**：
  1. `craft-standards-matrix.json` 中真实存在的唯一 `id`（伪造或拼写错误将被 `jewelry_gate_check.py` 以 `EVIDENCE_REF_UNKNOWN` 硬阻断）；
  2. `WEB:<机构或报告名/YYYY-MM-DD>`（外网实证检索记录）；
  3. `BENCH:<工厂试版或质检单号>`（已完成的实物试版/质检签字记录）。

## 4. `[UNVERIFIED_NEEDS_BENCH_TEST]` 强制标注与试版阻断机制

- **必须显式标注 `[UNVERIFIED_NEEDS_BENCH_TEST]` 的 3 类高风险情形**：
  1. 突破 `engineering-gates.json` 商业默认门禁：如微镶厘石 `< 0.80mm`（L1 极限 `0.50–0.60mm`）、壁厚 `< 0.80mm`（如电铸空心薄壁 `0.15–0.30mm`）、微钉 `< 0.55mm` 或钻座隔离壁 `< 0.20mm`；
  2. 引用了 `craft-standards-matrix.json` 中 `requires_bench_test: true` 的工艺条目（`GOLD-ELECTROFORM-3D5D`、`STD-TSZS-4033-2022`、`SURF-FILIGREE`、`SURF-ENAMEL`、`PAVE-TIER-L1-EXTREME`）；
  3. 涉及未公开全文的标准细则条款或热敏异形镶口结构。
- **阶段流转与解冻闭环**：
  - **缺标直接阻断**：未标注 `[UNVERIFIED_NEEDS_BENCH_TEST]` 且无有效 `BENCH:` 试版号，将被 `jewelry_gate_check.py` 报 `BENCH_TEST_TAG_MISSING`（`exit 1`）硬阻断；
  - **设计草案放行、量产开模前解冻**：阶段 03 允许带 `[UNVERIFIED_NEEDS_BENCH_TEST]` 提交老板与工厂评审；进入工厂开胶模/批量生产前，**必须经老板与起版师实测蜡模/银版签字**，将标注替换为 `BENCH:<试版单号>` 方可正式放行。

## 5. L0 确定性校验命令（分层渐进，向后兼容）

```sh
# 默认分层门禁：自动阻断伪造ID、极限工艺缺试版标与极限工艺缺引用；常规缺引用报 WARN
python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 03 --tech-pack FACTORY_TECH_PACK.json
# 阶段 03/04 严格溯源模式：强制要求存在至少 1 条合法 evidence_refs
python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 03 --evidence-doc 03-product-design.md --require-evidence-refs
# 阶段 01/02 金价时效门禁（默认超 7 天报 PRICE_STALE_WARN；--strict-price-date 升格阻断，已锁版下游自动豁免）
python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 01 --max-price-age-days 7 --strict-price-date
```
