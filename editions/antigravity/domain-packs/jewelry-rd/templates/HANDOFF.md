# HANDOFF · [系列代号]（<=40行 / <=1536B）

1.【阶段/角色】完成 `0X-<stage>` -> 下阶段 `0Y-<next>`（强度：L/M/H）
2.【真相源】`COLLECTION_BRIEF.md` (`sha256:xxxxxxxxxxxx`) | 金价日：`YYYY-MM-DD`
3.【冻结证据】`0X-<drawer>/` 冻结纪要 (`sha256:xxxxxxxxxxxx`)；产物：`02-product-planning/bom-budget.json` / `04-3d-cad/<sku>/blend/<sku>_v03_audited.blend` / `04-3d-cad/<sku>/studio_renders/01_hero_3q.png`（6视角） / `04-3d-cad/<sku>/stl/FACTORY_TECH_PACK.json`
4.【可写白名单】仅写 `0Y-<drawer>/`（`01..07` 抽屉）与 `COLLECTION_BRIEF.md` §[N]；`00-reference-readonly/` 与上游冻结段只读
5.【硬门禁禁区】净重 `<=X.XXg` | 毛利 `>=XX%` | 包装 `<=6%` | 外观禁区 `[...]` | 热敏/软石限镶 | 国标印记 | 广告法0禁词
6.【门禁签字与风险】状态 `PASS`（拍板日 `YYYY-MM-DD`）；未测/风险：[待工厂实测或证书解锁项]
7.【验证命令】`python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 0Y`；`python3 -B scripts/jewelry_weight_bom.py --input 04-3d-cad/<sku>/stl/FACTORY_TECH_PACK.json`
8.【起手与预算】按 `domain-packs/jewelry-rd/skills/0Y-.../SKILL.md` 接手推进 `0Y` 不重做已冻结项；同错2轮停；回传<=300字，段末刷新本卡并 `/compact`。
