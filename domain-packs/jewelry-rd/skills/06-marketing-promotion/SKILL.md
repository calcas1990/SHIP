---
name: jewelry-marketing-promotion
description: "SHIP jewelry-rd 阶段 6：珠宝系列发售主叙事、详情页文案、小红书/抖音/视频号/公众号内容矩阵、珠宝定价心理与中国广告法合规审校。仅用于珠宝营销内容生产；严禁用于软件 Release Notes、GitHub 发版推送或编造无证宣称。"
---

# 06 · 推广宣传（Marketing & Promotion）

本技能归属 [jewelry-rd 领域包](../../README.md)，承接前 5 阶段冻结的真实产品参数、6 视角棚拍图与包装体系，提交总控冻结 [COLLECTION_BRIEF.md](../../templates/COLLECTION_BRIEF.md) 的 §8。

## 触发边界与防误触发隔离
- **正向触发**：珠宝系列上新主叙事、电商详情页/画册结构文案、小红书图文与抖音/视频号短视频脚本及 2 周排期、高端珠宝定价心理（整价/锚定/开箱仪式感/真实限量）、中国广告法与材质合规审校。
- **负向排除**：软件更新日志、GitHub Release/代码推送（归口 SHIP 软件 `16-publish`）、虚构检测证书或投资保值承诺。
- **决策前置**：起草发售文案前先按 [decision-checkpoints.md](../../references/decision-checkpoints.md) §06 确认输入状态、主战场平台、叙事声调与缺证处置（已全给或授权直通则 Fast-Pass 回显）。
- **可选本机联动**：若需 15s/30s 逐格九宫格广告分镜且本机已安装 `jewelry-tvc-storyboard`，获授权后按需联动。

## 五步推广与审校骨架
1. **输入三情境诊断**：先判别素材状态——A（空白需求，按 `COLLECTION_BRIEF.md` 从零立论）、B（已有品牌真实声调草稿，保留语感仅修结构/补证据/去 AI 腔）、C（局部改标题或段落，最小精准修改）。
2. **分解锁定与三问过关**：拆分标题、导语、卖点块、工艺证据与 CTA，逐条过三问——① 能否在脑海形成画面（材质光线/佩戴场景）；② 能否被证伪（拒绝空洞形容词）；③ 换竞品名字是否依然成立（竞品替换测试）。
3. **珠宝定价与消费心理应用**：高端定位采用整价流畅效应（如 `¥3,800` 优于 `¥3,799`）、Good-Better-Best 三档价格锚定、强化开箱峰终定律（Peak-End）与刻字/选链长轻定制（宜家效应），仅在真实编号限量时使用稀缺性。
4. **中文社媒内容矩阵与公关媒体资料包**：承接阶段 5 **中英文名称及释义**与**终端平柜摆位 / 立柜分层 / 橱窗陈列**叙事，建立 3–5 内容支柱并将阶段 4 渲染素材原子化分发至小红书/抖音/视频号/公众号 2 周排期，同时输出**公关活动执行方案与媒体资料包（Press Kit）**。
5. **去 AI 味强制审校**：清零「它不只是 X，更是 Y」「无须 X，无惧 Y，无需 Z」「重新定义」等模板腔与空洞抒情，以可触摸的工艺毫米数、切面光感与佩戴体验替代形容词。

## 珠宝硬门禁（一票否决项，对照 [engineering-gates.json](../../references/engineering-gates.json)）
1. **中国广告法与平台合规强拦截（脚本静态扫描）**：
   - 严禁绝对化用词与排他句式（国家级、最高级、最佳、全网第一、市场上没有同类、全方位领先、独一无二、行业首创、全网独家、无可替代、永不褪色、永久保值）；
   - 严禁竞品拉踩贬损（吊打/秒杀/碾压/完胜竞品或大牌、嘲讽大牌/专柜/同行“智商税”）；严禁金融升值/投资承诺（稳赚、买就升值）与伪科学医疗/玄学功效（防辐射、治失眠、招财改命）；
   - 培育钻、合成/处理宝石与电镀工艺**必须如实明示**，严禁模糊伪装为天然矿产或纯金；
   - 商业带货/挂链/合作达人内容须注明「广告」并按平台规则报备（蒲公英/星图/互选）。
2. **声明证据化与解锁路径（防虚构）**：凡出现克重、克拉、色级净度（D-E/VVS）、证书机构（NGTC/GIA/IGI）或工时数据，必须与 `COLLECTION_BRIEF.md` 及 `FACTORY_TECH_PACK.json` 100% 一致；无证据支持的宣称一律拒写并输出 `[NEED_UNLOCK: 需提供对应证书/实测报告解锁]`。
3. **能力契约视觉锁版与 360° 硬禁令**：AI 推广视觉严守 [high-fidelity-media-lock.md](../../references/high-fidelity-media-lock.md) 能力契约（不硬绑定单一商业模型或付费 API）：固定机位场景图须过带 Hard Mask 的局部重绘（流式 RGBA Alpha 防消失 + 局部块保真）、佩戴图须带 `03_anatomy_scale_proxy.png` 过 `<=25%` 比例与人工核对、氛围微动仅允许首尾帧 + `<=3` 参考图；**严禁使用 AI 视频模型生成珠宝 360° 翻转旋转**（须用阶段 4 Blender 真 3D 轨道视频），人工网页生图统一落盘 `<job-id>/` 任务包经 `--scan-jobs` 审核。
4. **人工终审门禁**：未经人类最终审定与当次授权，严禁自动对外发布任何社媒或广告投放。

## 验证与交接
- 运行：`python3 -B scripts/jewelry_gate_check.py --brief COLLECTION_BRIEF.md --stage 06 --copy 06-marketing-promotion.md --copy-context public_copy`（正式对外文案阻断任何残留 `[NEED_UNLOCK]`）与 `python3 -B scripts/jewelry_media_audit.py --project-root <collection-project-root> --formal-deliverables --brief COLLECTION_BRIEF.md --scan-jobs <collection-project-root> --json`（一键核验目录卫生、四大正式交付包、任务包状态机与 3A/3B 产物）。
- 正式底稿落盘 `06-marketing/06-marketing-promotion.md`（附固定 5 段汇报摘要），分类资产落盘 `06-marketing/{copy_and_pr,wearing_shots,scene_shots,videos}/`，终稿归集至 `DELIVERABLES/03-给品牌与宣发包/` 与 `DELIVERABLES/04-视觉与视频资产包/`（见 [project-layout.md](../../references/project-layout.md)）。
- 交摘要由总控刷新 [HANDOFF.md](../../templates/HANDOFF.md)，逐渠道签主张，逐件验图、片与授权，按范围结项。
- S6及包装推广双过可由 [07-deck-composer](../07-deck-composer/SKILL.md) 出05合册 vi-packaging-marketing，全案另出06九章总案。

人物佩戴、手部服饰、现实静物、VI 壁柜立柜平柜、包装盒和手提袋效果图须摄影级 AI 生成，与同款同版 3D 1:1 产品锚层融合。实拍参考、工程底图和内部诊断分开存放。产品展示、转台、拆解与 30 秒广告成片必备克制极简纯音乐或东方器乐 BGM，加动作同步金属与阻尼 Foley。默认关闭旁白，开启另交干净稿和低沉温润语音轨。无声仅限中间件。
