# 门店、影像与汇报册的独立工单

本页只在命中视觉任务时读。VI01 为门店设计，VI02 为摄影与渲染，craft03 为受控扩展，均与原有阶段、卡号和册号分开。宿主仍由 L0 和 A–G 进入。

## 调用与证据

在包根运行 `python3 -I -B scripts/jewelry_v2.py run job.json`。路径相对工单目录，禁止别名、软链和硬链。输入用 UTF-8 JSON，计数用整数，量值小数用字符串。
独交示例可直接生成工单，不能直接签收。

```json
{"request":"商场有界铺只做 R08-B","input":{"tenantId":"sample","projectId":"pilot","object":"counter-1","rev":"r1","variant":"spring","purpose":"操作复核"}}
```

- 显式 task 与自然请求二选一。通用身份为 tenantId、projectId、object、rev。每份授权件另含 path、sha256、actions、validTo，禁 revoked。实件权限须包含 read，改作另需 adapt，展示另需 display，引用另需 reference。
- action 默认 plan。验件改为 inspect，另传 `--vault 复核目录 --pin 独立摘要`。从项目外读取 visual.json，核原始 SHA-256。摘要由交接方独立提供，不能从待验件自取自签。
- 复核件带同身份、domain、author、不同的 reviewer、at、validTo、workHash、inputs、defects。时间须有时区。workHash 取工单输出摘要，inputs 取最终 input 去掉 action 后的规范 JSON 摘要，含每份送审文件，不含复核件。
- 规范编码按键排序，逗号和冒号旁无空白，中文不转义。每条 [风险](visual-risks.json) 以 trigger 记 area、observation、occurrences。逐条写定位及观察，无适用场景说明依据。缺项、撤权、错版、发生缺陷或写“通过”代替观察均退回。
- 用 card 命令传 card 和 risk 加载相应 L3。VI-01 至 VI-26 属 E，VIS-01 至 VIS-26 属 F，XDECK-01 属 XDeck。返工重签受影响对象及后继。候选、实测、商业确认各自留痕。

## VI01 门店

- task 用 storeVI。prototype 选 S10 独立街铺、S11 商场有界铺或 S12 开放中岛。详见 [店型与逐镜表](vi-store.json)。无门不画假门，未获批不挂门楣，无独立橱窗用端头主题位。
- variant 标品类、季节或盒型。purpose 限提案、选材、操作复核。set 选 full 全 54 位、first 首店十镜、detail 深化或 single 单张。单张给 shot 如 R08-B。
- first 必填布尔 tea，无茶歇用 R15-A 换 R16-A。detail 的 extra 只按需补 R03、06、11、12、17、18 各三镜。无寄递设 shipping 为假，保留不适用原因。布置先定 R01、R02、R04、R13。
- inputs 按 brand、floor、goods、service、copy、materials 交授权件。fixed 留位置、件数、光向、人物与佩戴侧。整店可用 storeRef 交空间版输出，按 wave、rev 和柜号 cabinets 核对，禁用经营图替代。
- preparation 启用筹备表和采购优先级。budget 填 approved、committed、reserve 和 orders。订单行填 component、qty、moq、price、fixed、freight、arrive、production、transit、buffer、samples、workingDays。工作日倒排另给实际 calendar。合同含已付款，禁止重扣。
- files 以 task 号关联 preview 与 base 两张同画幅 PNG、layout 可编辑版面记录和 counts 件数表。版面记录含 base 摘要与 layers 中的文字和标识。复核件 shots 同键写三份摘要、counts、view、continuity、notes。notes 逐步记录资产、连续性、功能、真实性、文件。照度、色差、承重等另交实测。

## VI02 摄影与渲染

- task 用 studio。按 [4.3 空卡及四个示例](vis-studio.json) 的 slots 填齐。类型用 A1–A5 或 B、C 加冒号和库中键名。主镜为 N/R/E/W/P 各 1–4 或静物视角。人物用 L4，静物要 support 和两项“不适用”。L1–L5 在此仅指光型。
- 选 director 为 DIR-01 至 DIR-09，或用受控 directorRef 配 choice。私有表以同身份、schemaVersion 为 director/1、directors 为别名到白标键的映射。不得随包交付私有表。
- material、camera 选库中键。references 按授权参考名交各角度 PNG，dimensions 交实测毫米值。缺参照或尺寸仅出概念稿。fill 只许一项局部用途。targets 按画幅给 pixels，多个比例用斜杠串联，另传实际 blocked 百分比矩形、safe 四边百分比。禁止补像素冒充原生分辨率。
- task 用 swatch 时填 material、finish 为 polished 或 matte，setup 锁定光屏与机位。samples 三行填 roughness、setup、image，另给 reference 实拍。裸金属可从 Metallic 1 起试，拉丝各向异性须给方向。只比较扩散、暗线和转角，不从比样推成色。另定三档交 trialValues 和 trialBasis。
- outputs 按画幅交带 sRGB 标记的 PNG。主题图另交 withoutTheme 同机位关层图，复核件写关层摘要和 firstWithoutTheme。F 卡测量以 visualProfile 选 VI02，候选图与目标画幅验同件。逐张交图，复核件 frames 同键记 hash、profile、usage、displayPixels。实物轮记录 observedFacts 和 scale。平行量线用 productMm、referencePx、referenceMm、actualPx 和 referenceHash，曲面用同角度 projectedPx。偏差超过 5% 退回复查透视。
- 盲看轮记 blindWidth 320、seconds 2、first、主题的 association 和 symbols。occupancy.layers 用 0–199 半格索引填 prop、effect、symbol、contrast，另填 props、effects、occlusion。并集上限 20%，高反差上限 5%，关键遮挡为零，实体及效果各最多一项。
- 用途轮核 box 在各原生画幅的像素位置，逐张复查文字遮挡和裁边。细节轮记 zoom 100、focusAreas。points 按 top、bottom、left、right、joint 填边内及邻底像素坐标对，brokenSegments 登记缩图断线段。交付轮复核用途、版本、图件和权限。
- sRGB 下按实图计算 L*。多数点差值 12–25、陪衬 5%–15%、主题 3%–8% 为起点。连续低于 8 且缩图断线须换底或挪光。人工观察负责确认主次、结构、细节、材质与接触关系，软件只复算可测部分。

## XDECK-01 回填

- task 用 backfill，填 book 01–06、phase 为 draft 或 final、audience。骨架保留槽名、状态和责任人。冻结范围的 visualHash 绑定项目根 visual-inventory.json，旧项目提案在需求书独立一行写 visualHash=文件摘要。只有无涉图对象的定性范围可无图。正式交付仍需原独立范围批准。
- 清单 version 为 visual/1，必填 projectId、revision、audience、owner、reviewer、objects、assets、spec。每个对象含 kind、object、revision、books、stage、sourceHash、owner、limits、slots。kind 可用 product、competitor、prop、vi、photo。stage 分 research、concept、design、render、vi、photo。
- slots 的 thumb 和适用 scene 指向素材 SHA-256。spec 以册号和槽名索引，limits 以槽名索引，width、height 以像素计，minEdge 为相邻亮度码值平均绝对差下限。两套经核规格取严，未核不得猜数。各给 minIdentityPixels 下限，派生件的 feature 要写 landmark、sourceBox 与 targetBox，按左上及宽高对照未改动的不透明细节像素。不同角度要另行核定同角度的原始图层，无法比对先退回。
- 素材逐件写同对象、版次与项目及 id、path、sha256、role、tier、books、owner、reviewer、permission、audiences、actions、expires、revoked、privateOriginal。派生件以 parentHash 回溯至有改作权的 source。终稿用可解码 PNG，冻结 inputs 同步登记 subject、decks 和用途 backfill。可按核准的 displayWidthEmu、displayHeightEmu 限制页面最小尺寸。额外对象可在需求书写 prop@stand01 等标识，代号用拉丁字母或数字。
- deck 供稿将回填输出的 backfill 规范摘要写入 plan.backfill，逐槽核 object、role 和 source。真源 XDeck 规格的 deckProof 绑定授权库内独立 folder 及 plan、planSha256、qa、qaSha256、audience、pageHashes。交付时重读原生件并重新渲染。
- 回填或改版后作废旧签版和 QA，依次重跑供稿、计划、五锁、构建、L1、L2、交付复验。回读实际页面、关系和图片摘要。孤立附件、仅改标题、撤权和未重新签版均阻断。图像质量与内容关联须有独立核稿，不能从文件存在推断。

## 工艺资料接口

craft03 仅向 B/C/D/F 提供引用，缺席不影响本卡。传 card、recordId 和 mount 授权件。挂载与文件均须声明同身份、source、permission、schemaVersion 为 craft-03/1。文件含 cards 和 records，每项给 id、source、locator、cards、procedure、unit、limits 上下界。拒绝远程取件、跨域、错版和权限不足，不改写原卡索引。
