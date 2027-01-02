# 珠宝 2.0.0 生产接口

单系列新品研发、整店货盘与陈列、首店 VI-SI 共用 L0 和 A–G。沿用独交、排除项、同版补件与双治理。这里的 03–07 指专业规范，独立于旧步骤、七群卡号和汇报册号。按命中任务取一份数据。

用 scripts/jewelry_v2.py route job.json 预览范围，run 按 task 执行 input。单卡失败用 card 传 card 和 risk。以 tenantId、projectId、object、rev 标识同一工作对象。所有证据引用均按同版相对路径、摘要、权限和有效期回读。不得拿计算结果代替打样、第三方复核或客户授权。

| 任务 | 使用方 | L3 责任 |
|---|---|---|
| craft03 | B04、C02、D02、F04 | craft.json，工艺路线与 CRAFT-01 至 60 |
| cad04 | D02、D03、D08 | cad.json，几何 CAD-01 至 42，审计 A01–A17 与 H01–H08 |
| design05 | C02、C06 | design.json，文法与 DES-01 至 36 |
| gtm06 | G01、G05、G07、G10 | gtm.json，MKT-01 至 36 |
| layout07 | XDeck | tokens.json 与 layout.json，LAY-01 至 24，配图仍归 XDECK-01 |

findings 每项交 id、observation、proof。复核从实际凭据定位观察，按 reject 和 repair 返给责任卡。禁止跨域借用。连续两轮同错转总控。自动检查只回答已测量的项，未提供检查结果不能当成合格。

## 工艺

- 查工艺用 operation 为 lookup、codes 如 Q09、T01、AS01，sections 可选 heat、holes、clasps、settings、tolerance。六族按成形、连接、装饰和后续工步查 families 原分组。工厂私有参数仍走明确授权的 mount，不能混用实测与经验。
- 试算用 recipe，交 form、load、service、batch、material、feature、envelope、massCap、route 与 steps。实体按 netMm3，壳按 areaMm2 与 meanWallMm，另验 wallMin、factoryMin。density 为克每立方厘米，accessoryG 单列。链扣验最小通孔、最大链尾和余量。
- batch 记录 opening、input、delivered、recovered、closing 克重及 accepted 良品数。费用按批录 tool、labor、consumables、inspection、rework、minimum，另录 price 每克和 stonesPerItem。损耗和佣金均不重复计入。
- 本域和营销共用 standard 的生产或进口 batchDate、销售 saleDate、category。未知批次先追证。改材质、工艺、热序或价格先撤回 B04、D、成图与汇报。

## 分件

cad04 输入 engineeringMaturity、route、profile 和 parts。冻结配置按零件号列指标、unit、op、limit 与责任。每件给 id、stl 和 ledger 证据。明细账 F 成品、B 毛坯、P 输出、M 实测，W 蜡样仅随实测。导出调用 v2.cad.blender_export，传评估依赖图、毫米换算及全新目标。导出后回读，禁止改场景或套用渲染模。

M.samples 给 location、instrument、unit、values、aggregation 和 u。上下界各记一行。剖面、石档、热序或实测未覆盖时停在 REVIEW。人工结论按 cad.schema.json，用独立签据目录和外部钉扎摘要核八项责任人。工程成熟度只收 ENG-M1–ENG-M7。几何审计 A01 不触发市场卡。

## 设计与上市

- 取 design.json 的 card 填 C-design-0.1。用 grammar、extension、eastern、palette 从 1 起选择。主佩戴面 projection.frame 扣 holes、background、skin、shadow、plainChain 后，visible 按主色、辅色顺序记像素。高光归原材，双面分算。按 03 核 T 和 AS。
- 草图三案、背面、佩戴、近远距与剖面均需证据。三视图另附 sketchJob 及 previous_review 摘要。reviews 独立引用包含 cardHash、stage、reviewer、observations、scores。先否决再查证，十维分别计分。不得以总分抵销低项。
- gtm.json 的 card 保留 G 输入输出格式。另给柜位波次、channelTier、series、standard，平台口径附 policy，按需读 PR、trust、KOS、CRM、calendar、gold。按试验和对照各自前后期净单复算。超容量候补，逾线停扩。直播记录限定运营者核验、审核、纠错。营销线索另看同意与删除期限。只输出复核状态，禁止代发。

## 领导汇报提案（3.0 新项目默认）与旧项目双版兼容

新项目（layoutVersion 3.0）完整系列默认仅输出一份面向领导汇报的可编辑 PPTX 及同源 PDF（固定七大章节，建议 8–12 页按内容灵活调整；结论优先、大图为主、文字精简，避免大量数据与冗长分析；产品设计章展示系列全貌、主推款、设计亮点及代表性结构图，每款独立三维结构平面图仍须落盘逐款 `03-工程结构图/` 但不要求全部塞进 PPT；详细成本、商品规划、工程参数、市场调研与营销明细保留在对应业务文件夹；禁止额外生成长版、短版、阶段册及重复报告）。以下双版规程仅适用于存量 2.x 历史项目只读兼容：

先核对目标机激活字体。fontSet 默认 D，用 Noto Sans CJK SC 和 JetBrains Mono。macOS 可在首版前明确选 D-macOS，用 PingFang SC 和 Menlo。换字族重签两版，逐页回读字族、数值列右齐并重渲，不接受替换字体造成的页哈希漂移。

1. 冻结 control/truth.json 和 visual-inventory.json，在 07-deck/editorial.json 提交 truthHash、revision、projectId、tenantId、可选 skin、assets、figures、claims 与 short、full 页序。两版同一批已核图槽。每页给 master、chapter、group、basis、title，按母版交 body、table、chart 或 photos。每张图交 asset 和 protect 像素框。封面、行动页可以无图。
2. claims 以 basis 为键绑定页内容摘要和受众。用花括号引用 skuCount、weight、price、margin、engineeringMaturity。数值从逐款同版事实反算，不直填。完整版保留九章及 A–G 依据。外发另核可见主张、提取权、图片和备注。不同受众不可混用授权。
3. layout07 先传 skuIds、audience。独立裁剪试算传 operation 为 crop 及 source、box、focus、protect。实际嵌入只用上游已签画幅，图不合先回填，禁止绕过 XDECK-01。W 和 W_core 分报，留白过高或文字连播转人工复看。
4. 原 06 计划以 --edition short 和 --edition full 分别调用。项目下一层 review-short 与 review-full 分放计划、预览锁、独立终签和 QA。两份成品与 01–05 同放汇报出口，六册七件。每版复验素材、输入、正文、预览及签据。构建后重新查图页、原生表图、字号与网格，执行强制 L2。任一版换图、真值更新或授权撤销，双版退回重建重签。

## 证据回读与暂停

- 走独立复核时在任务外层置 inspection 为 true。用 --vault 指向项目之外的复核区，--pin 传独立固定的 production-review.json 摘要。签据含同一身份、author、reviewer、at、validTo、domain、job 和 work，后两项为输入与待审结果的规范摘要。records 按逐条 reject 正文的规范摘要索引，逐项交 area、observation、proof、occurrences。缺证、换件、错域或非零触发均退回。通过只表明复核记录完整。
- CAD 按 recordsJSON 输出可用 Draft 2020-12 验证的数值记录，计算过程用定点数。人工分件证据由独立的 cad-review.json 钉扎，键是现场签据摘要，值为 H 项责任岗位。分件证据须绑定 STL、剖面账、配置、版本和阶段。交叉相交检测不代替近切、支撑、排液、石位及夹具实物复核。
- 06 两版文件名分别为 06-short.pptx、06-full.pptx。预算见 tokens.json。M03 用事先签过的 16:9 实件，须避让标题并通过实际对比检查。母版数字区须引事实字段，逐款表保留 SKU 原次序。图表只取既有经核来源。
- 终签各附 layoutReview，以版别绑定的规范摘要为 binding。author 与 reviewer 分离。records 按 ruleIndex 的 key 交 page、observation、proof 和 occurrences。每版 QA 的 editionReady 只表示单件到齐。总控按同一范围核准两件并复验，任一项变化重签两版。对外用途填 external 和 externalAudience，逐页重审，父件权限须含 distribute，不复用内部发布单。

PPT 默认黑白极简高奢画册，纯白或纯黑画布、高对比字、极细线、高留白。06 双版共读 07-deck/editorial.json 的 skin，未填用 tokens.json 的 mono，显式可选 ivory、obsidian、gallery。实物包装与陈列道具色只作内容参考，禁止反向覆盖画布、文字和表头。
