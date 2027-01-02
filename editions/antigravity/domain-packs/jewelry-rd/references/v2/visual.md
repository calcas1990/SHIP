# 门店、影像与汇报册的独立工单

本页仅命中视觉任务时读。VI01 门店、VI02 摄影与渲染、craft03 受控扩展均独立于旧阶段、卡号和册号，仍由 L0 与 A–G 进入。

## 调用与证据

包根执行 `python3 -I -B scripts/jewelry_v2.py run job.json`。路径相对工单目录，禁别名、软链和硬链。输入 UTF-8 JSON，计数整数、量值小数用字符串。独交示例仅出工单，不自动签收。

```json
{"request":"商场有界铺只做 R08-B","input":{"tenantId":"sample","projectId":"pilot","object":"counter-1","rev":"r1","variant":"spring","purpose":"操作复核"}}
```

- 显式 task 与自然请求二选一。通用身份(tenantId/projectId/object/rev)；授权件含 path/sha256/actions/validTo，禁 revoked；实件须含 read，改作需 adapt、展示需 display、引用需 reference。
- action 默认 plan；验件传 inspect + `--vault 复核目录 --pin 独立摘要`（项目外读 visual.json 核原 SHA-256，禁从待验件自取自签）。
- 复核件带同身份、domain、author、不同 reviewer、at、validTo（含时区）、workHash（工单输出摘要）、inputs（去 action 后规范 JSON 摘要，含送审件不含复核件）、defects。规范编码按键排序、冒号逗号旁无空白、中文不转义。逐条按 [风险](visual-risks.json) trigger 记 area/observation/occurrences，不适用须写依据；缺项、撤权、错版、有缺陷或用“通过”代观察均退回。
- `card` 传 card/risk 查 L3：VI-01..26 属 E、VIS-01..26 属 F、XDECK-01 属 XDeck。返工重签受影响对象及后继，候选/实测/商业确认分留痕。

## VI01 门店

- task=`storeVI`；prototype 选 S10(独立街铺)/S11(商场有界铺)/S12(开放中岛)，见 [店型与逐镜表](vi-store.json)。无门不画假门、未批不挂门楣、无橱窗用端头位。
- variant 标品类/季节/盒型；purpose 限提案/选材/操作复核；set 选 full(54位)/first(首店十镜)/detail(深化)/single(单张给 shot 如 R08-B)。
- first 必填布尔 tea（无茶歇以 R15-A 换 R16-A）；detail.extra 按需补 R03/06/11/12/17/18 各三镜；无寄递设 shipping=false 留原因；布置先定 R01/02/04/13。
- inputs 交 brand/floor/goods/service/copy/materials 授权件；fixed 锁位置/件数/光向/人物/佩戴侧；整店用 storeRef 按 wave/rev/cabinets 核对，禁经营图替代。
- preparation 启筹备与采购优先级：budget(approved/committed/reserve/orders)，行含 component/qty/moq/price/fixed/freight/arrive/production/transit/buffer/samples/workingDays；工作日倒排另交 calendar；合同已付款禁重扣。
- files 按 task 关联合同画幅 preview/base PNG、layout(base 摘要+layers 文字标识)、counts；复核 shots 写三摘要/counts/view/continuity/notes（资产/连续性/功能/真实性/文件）；照度/色差/承重另交实测。

## VI02 摄影与渲染

- task=`studio`，按 [4.3 空卡及示例](vis-studio.json) 填 slots（类型 A1–A5/B/C:库键；主镜 N/R/E/W/P 1–4 或静物视角；人物 L4、静物填 support+两项“不适用”；L1–L5 仅指光型）。
- director 选 DIR-01..09 或受控 directorRef+choice（私有表同身份、schemaVersion=`director/1`、directors 别名映射，禁随包交付）。
- material/camera 选库键；references 交授权各角 PNG，dimensions 交实测毫米（缺参照或尺寸仅概念稿）；fill 限一项局部用途；targets 按画幅给 pixels（多比例斜杠串）、blocked 百分比框、safe 四边百分比，禁补像素冒原生分辨率。
- task=`swatch` 填 material、finish(polished/matte)、setup(锁光屏机位)、samples 三行(roughness/setup/image)与 reference 实拍。裸金属 Metallic 从 1 试、拉丝须给各向异性方向；仅比扩散/暗线/转角，不推成色；另定三档交 trialValues/trialBasis。
- outputs 按画幅交 sRGB PNG；主题图另交 withoutTheme 关层图（复核记摘要与 firstWithoutTheme）。F 卡 visualProfile=`VI02` 验候选同件；复核 frames 记 hash/profile/usage/displayPixels。实物轮记 observedFacts/scale：平行量线交 productMm/referencePx/referenceMm/actualPx/referenceHash，曲面交同角 projectedPx，偏差 >5% 退回复查透视。
- 盲看轮记 blindWidth=320、seconds=2、first、主题 association/symbols；occupancy.layers 以 0–199 半格填 prop/effect/symbol/contrast 与 props/effects/occlusion：并集上限 20%、高反差上限 5%、关键遮挡 0、实体与效果各 ≤1。
- 用途轮核 box 在各原生画幅像素位置及遮字裁边；细节轮记 zoom=100、focusAreas、points(top/bottom/left/right/joint 边内邻底坐标对)、brokenSegments；交付轮复核用途/版本/图件/权限。
- sRGB 实图算 L*：多数点差 12–25、陪衬 5%–15%、主题 3%–8% 起；连续 <8 且缩图断线须换底或挪光。人工判主次/结构/细节/材质/接触，软件仅复算可测项。

## XDECK-01 回填

- task=`backfill`，填 book(01–06)/phase(draft/final)/audience。骨架留槽名/状态/责任人；冻结范围 visualHash 绑项目根 visual-inventory.json（旧项目独立行写 `visualHash=<摘要>`）；仅无涉图定性范围可无图，正式交付仍需独立批范围。
- 清单 version=`visual/1`，必填 projectId/revision/audience/owner/reviewer/objects/assets/spec。对象含 kind(product/competitor/prop/vi/photo)/object/revision/books/stage(research/concept/design/render/vi/photo)/sourceHash/owner/limits/slots。
- slots(thumb/scene) 指素材 SHA-256；spec 按册+槽索引、limits 按槽索引（width/height 像素、minEdge 邻亮均值绝对差下限，两套经核取严、未核禁猜）。设 minIdentityPixels，派生 feature 填 landmark/sourceBox/targetBox 核不透明细节；换角另核同角原层，难比先退回。
- 素材记同对象/版次/项目及 id/path/sha256/role/tier/books/owner/reviewer/permission/audiences/actions/expires/revoked/privateOriginal；派生以 parentHash 溯改作权 source；终稿须可解码 PNG，冻结 inputs 登 subject/decks/backfill；可设 displayWidthEmu/displayHeightEmu 限页最小尺寸；额外对象用 `prop@stand01` 等字母数字代号。
- deck 将 backfill 规范摘要写入 plan.backfill 逐槽核 object/role/source；真源 XDeck.deckProof 绑授权库独立 folder 及 plan/planSha256/qa/qaSha256/audience/pageHashes，交付重读原生件重渲。回填或改版即废旧签版和 QA，重跑供稿→计划→五锁→构建→L1/L2→交付复验；孤立附件、仅改标题、撤权、未重签均阻断，质/文关联须独立核稿。

## 工艺资料接口

craft03 仅向 B/C/D/F 供引，缺席不影响本卡；传 card/recordId/mount（同身份、source、permission、schemaVersion=`craft-03/1`），文件含 cards 与 records(id/source/locator/cards/procedure/unit/limits 上下界)。拒远程、跨域、错版和越权，不改原卡索引。

## 商业视觉与图片生成规范

- **生成原则**：模特/服装/场景/商业环境须用 AI 生成，禁三维建模替代；严格还原已确认产品结构、比例、材质与工艺；禁明显 AI 感、塑料感、虚假光影、过度修饰及道具堆砌；不固定风格、参考品牌、手法或提示词模板；同系列参考集中搜索一次并复用，减少重复无效测试。核心原则：产品决定视觉表达，保持独立审美与原创力。
- **配搭与静物**：真人配搭（F02/06）具真实商拍质感、默认不露脸、自然精致时尚偶像气质与社媒网感，依产品自主判断造型/环境/景别，保真实肤质光影并严守尺寸比例与垂坠关系；静物场景（F03/06）每系列首次前先联网搜匹配国际顶奢官方广告及商拍案例原创转化，不预设风格/背景/色系/道具，简约克制、同系列统一且各款独立构图。详见[媒体审计规范](../high-fidelity-media-lock.md)。
