---
name: jewelry-collection-vi-packaging
description: "SHIP jewelry-rd 阶段 5：珠宝系列视觉哲学与 VI 规范、首饰包装套件结构公差、防氧化内衬、印刷印后工艺与国标印记标签合规。仅用于珠宝品牌与包装交付；严禁用于软件 App Icon/Dock 图标、Web 设计系统或单纯视频分镜。"
---

# 05 · 系列 VI 与包装（Collection VI & Packaging）

本技能归属 [jewelry-rd 领域包](../../README.md)，承接阶段 4 实测外廓尺寸与主视觉渲染，提交总控冻结 [COLLECTION_BRIEF.md](../../templates/COLLECTION_BRIEF.md) 的 §7。

## 触发边界与防误触发隔离
- **正向触发**：珠宝系列视觉哲学宣言、主辅色板（HEX/RGB/CMYK/Pantone）与中英文字体规范、首饰盒/内衬/手提袋/绒布袋/保养卡/质保卡结构与印后工艺、国标贵金属印记与挂牌合规。
- **负向排除**：软件 App Icon / 16–1024px Dock 图标（归口 SHIP 软件 `05-brand`）、Web 前端 `DESIGN.md`、软件 UI 组件配色。
- **决策前置**：定色板与包装结构前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §05 确认包装成本上限、印后工艺与是否联动批量出图（已全给或授权直通则 Fast-Pass 回显）。
- **可选本机联动**：若本机已安装 `personal-design-taste` 或 `jewelry-vi-workflow`（批量应用图与双语提案 PPT），获用户授权后可联动调用；未安装时按本卡独立闭环。

## 四步 VI 与包装骨架
1. **系列中英文命名释义与视觉哲学**：确立系列**中英文名称及释义**与母形一致的视觉哲学宣言，遵循“90% 材质触感与负空间留白、10% 极简识别字”的高级珠宝克制原则，禁止满版堆叠花纹与促销感元素。
2. **色板、字体与终端陈列效果图**：明确主色/中性色/金属强调色的屏幕值（HEX/RGB）与印刷值（CMYK + Pantone 专色号）、中英文主字体与兜底字体，并同步产出**终端平柜摆位 / 立柜分层 / 橱窗效果图**。
3. **包装套件结构与印后工艺表**：基于阶段 4 `FACTORY_TECH_PACK.json` 实测最大外廓尺寸设计外盒、内衬托、丝带/手提袋、擦银布/防氧化袋、保养卡与质保卡，逐项写清纸张克重、灰板厚度、刀版出血与印后工艺。
4. **国标印记与挂牌/合格证规范**：起草可直接打样的钢印内容、挂牌与质保卡合规文案，并回写包装单套成本复核总 BOM。

## 珠宝硬门禁（一票否决项，对照 [engineering-gates.json](../../references/engineering-gates.json)）
1. **包装结构公差红线**：内衬槽位须比阶段 4 最大外廓预留 `+2.0mm` 至 `+5.0mm` 空间，盒盖内净高须满足 `最大冠高 + 4.0mm`（严禁合盖压损主石或链扣）。
2. **防氧化材质红线**：凡含 `Ag925`、`Au750-RG`、`Au585` 等易氧化/易硫化材质（见 [jewelry-materials.json](../../references/jewelry-materials.json)），严禁使用含硫胶水或普通染色绒布，必须配置**无硫防氧化超纤绒内衬 + 独立密封 PE 抗氧化袋**。
3. **印后工艺可制造红线**：烫金/烫银阳文字高 `>= 2.2mm`、线条粗细 `>= 0.25mm`（防糊版断线），印刷刀版统一留 `3.0mm` 出血。
4. **国标印记与标签合规（一票否决）**：严格对齐 [standards-registry.json](../../references/standards-registry.json)（现行 GB 11887-2012 含第1号修改单、GB 28480-2012、GB/T 16552-2017；按上市日同步核验 GB 28480-2026 2027-04-01 与 GB 11887-2026 2027-11-01 换版节点，实施前不提前替代），挂牌/合格证必须逐项实填「厂家代号、纯度印记（如 `Au750`/`足金999`/`S925`/`Pt950`）、主石规范名称（培育/合成/处理须明示；素金无石款填 `NOT_APPLICABLE` 或 `无主石/素金`）、执行标准、检验合格」，严禁带「待确认/暂无/TBD」冻结。
5. **包装成本回算红线**：单套全配包装成本变更交总控重开02复算 `jewelry_weight_bom.py`，占零售价比例 `<= 6%`（或 `COLLECTION_BRIEF.md` 约定上限）且不击穿总毛利底线。
6. **AI 应用图视觉比例红线**：佩戴、开箱与陈列 AI 应用图实物视觉比例误差须 `<= 25%`（完整 Hard Mask 极性、人体毫米基线与 `jewelry_media_audit.py` 复算见 [high-fidelity-media-lock.md](../../references/high-fidelity-media-lock.md)），超限打回重绘并将旧图移入 `_archive_and_scripts/`。

## 验证与交接
- 运行：`python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 05 --packaging-spec 05-vi-packaging/packaging/packaging-spec.json`（终端陈列/开箱图落盘 `05-vi-packaging/display/<job-id>/` 零 API 任务包并跑 `jewelry_media_audit.py --scan-jobs <root>` 核验比例误差 `<= 25%`）。
- 正式底稿落盘 `05-vi-packaging/05-vi-packaging.md`（附固定 5 段汇报摘要）与 `05-vi-packaging/packaging/packaging-spec.json`，分类资产落盘 `05-vi-packaging/{vi_system,packaging,display}/`，打回重绘旧图移入 `_archive_and_scripts/`，终稿归集至 `DELIVERABLES/03-给品牌与宣发包/`（见 [project-layout.md](../../references/project-layout.md)）。
- 经决策者拍板 VI 规范、包装结构与合规挂牌后，交摘要由总控刷新 [HANDOFF.md](../../templates/HANDOFF.md) 移交 [06-marketing-promotion](../06-marketing-promotion/SKILL.md)。
- S5同版规格、净空、印样及成本必签，仅内预览。S6推广核证且§7色字齐才由 [07-deck-composer](../07-deck-composer/SKILL.md) 出05合册 vi-packaging-marketing。

人物佩戴、手部服饰、现实静物、VI 壁柜立柜平柜、包装盒和手提袋效果图须摄影级 AI 生成，与同款同版 3D 1:1 产品锚层融合。实拍参考、工程底图和内部诊断分开存放。
