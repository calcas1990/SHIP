# SHIP · AI 软件研发与交付体系

[English](README.md) | 简体中文

**SHIP 内核 1.0.0** 帮你把一句需求变成可验收的软件。先约定怎样算做完，再把范围明确的任务交给 AI 助手。交付前，你可以对照验收项查看代码差异、测试结果和证据，再决定是否发布。

**[jewelry-rd 2.0.0](domain-packs/jewelry-rd/entry/L0.md)** 是独立迭代的可选领域包，覆盖珠宝研发、门店陈列和上市物料。只做软件项目时，无须启用珠宝入口。

## 快速上手

**先在网页里理清需求。** 把[云端总控](commander/COMMANDER.zh-CN.md)粘贴到 ChatGPT、Gemini 或 Claude，试着说「我想做一个离线 PNG 压缩工具，保留原图。每次只问我一个问题。」选定方案后，把任务卡交给本地助手执行，再带回结果核验。

**直接在本地开发。** 可选 Antigravity、Codex 或两端一起装。升级前先备份原安装和钩子配置。首次安装可执行以下命令。

```sh
git clone https://github.com/calcas1990/SHIP.git
cd SHIP
python3 install.py --host all
```

只装一端时，把 `all` 换成 `antigravity` 或 `codex`。加上 `--dry-run` 可预览改动。两端都提供研究、构建、审计三个子代理，以及会话和工具钩子。Codex 会合并已有钩子。其他接入方式见 [Claude Code](integrations/claude-code/README.md) 和 [Gemini CLI 等开放技能宿主](integrations/open-skill/README.md)。

## 软件项目怎么跑

把目标告诉 `$ship`，总控按工作量和风险选档。也可以从 [18 个阶段](skill-library/README.md)中单独调用一项，例如用 `$ship audit` 对照验收清单审查当前差异。

| 档位 | 需求示例 | 执行与验收 |
|---|---|---|
| Fast | 对齐设置页的导出按钮 | 在一两个文件内做可撤销的修改，针对问题验证 |
| Standard | 增加 CSV 导出，保留原报表 | 明确回归用例，安排独立只读审计 |
| Deep | 从零做一个 CSV 转 SQLite 的命令行工具 | 隔离验证原型，构建、测试，准备干净的发布快照 |

涉及数据结构、权限变更、删除数据或发布时，流程会升级并要求独立复核。对外发布仍须明确授权。

- **保护其他项目。** 参考 [local-profile.example.json](local-profile.example.json)，在 `.ship-local-profile.json` 中填写 `protectedExternalDirs`。守卫识别当前工作区，拦截对其他受保护项目的写入。
- **续接与换端。** 启用钩子后，输入「继续 SHIP」可从 `.ship/PROGRESS.md` 接续。在已有项目状态的仓库根目录运行 `python3 skills/ship/scripts/ship.py --root . handoff --target codex`，即可生成含范围、证据和测试命令的交接包，最多 1,536 字节。
- **停止重复试错。** 连续两次出现同一错误特征时，看门狗会叫停重试，换方案后再继续。
- **开发原生 Mac 应用。** 可选的 [macOS Swift 包](domain-packs/macos-swift/README.md) 提供开发指引和 DMG 只读检查。

内核 1.0.0 的本地模拟基准中，Fast、Standard、Deep 分别耗时 0.69、1.85、24.79 秒，12 项反向检查全部按预期拦截。用时仅代表这组测试场景。

## 珠宝研发 · jewelry-rd 2.0.0

### 先确定这次要交什么

[Gate 0](domain-packs/jewelry-rd/scripts/v2/router.py) 区分三种项目模式，分别是单系列新品研发、整店货盘与陈列、首店视觉与空间识别（VI/SI）。**L0** 先核对象、受众、用途和排除项。例如只要一张佩戴图，文案和其他依赖项须另行确认才会执行。

可在领域包根目录新建 `job.json`，写入 `{"task":"D04"}`，再从该目录运行 `python3 -I -B scripts/jewelry_v2.py route job.json` 预览选卡结果。选卡不授予生产或外发权限。

**8 个入口**由 L0 和 A–G 七群组成。先从 [60 张卡](domain-packs/jewelry-rd/cards)中选取 L1 单卡。命中风险时，再查 L2 作业步骤及 L3 返工指引。全包收录 **596 条去重反例**。

| 群组 | 适合交付的内容 |
|---|---|
| [A · 市场与风险](domain-packs/jewelry-rd/entry/A.md) | 市场样本、消费决策、专利与报价证据 |
| [B · 商品与经营](domain-packs/jewelry-rd/entry/B.md) | 商品定位、货盘角色、成本与贡献 |
| [C · 母题与审美](domain-packs/jewelry-rd/entry/C.md) | 母题、比例、表面工艺与签板依据 |
| [D · 设计与工程](domain-packs/jewelry-rd/entry/D.md) | 设计图、白模核查、起版与返样 |
| [E · 包装与陈列](domain-packs/jewelry-rd/entry/E.md) | 包装实配、货托、柜台与橱窗 |
| [F · 影像](domain-packs/jewelry-rd/entry/F.md) | 静物、佩戴、终端画面与商业片 |
| [G · 宣发与商务](domain-packs/jewelry-rd/entry/G.md) | 主张核验、渠道文案、导购话术与提案 |

### L3 七柱能力矩阵

七柱是跨群使用的专业规范，编号与汇报册号相互独立。具体输入见[视觉工单](domain-packs/jewelry-rd/references/v2/visual.md)和[生产接口](domain-packs/jewelry-rd/references/v2/production.md)。

| 专业方向 | 任务 | 核查要点 |
|---|---|---|
| 01 · 门店 VI/SI | `storeVI` | 全套 54 镜，可选首店十镜 |
| 02 · 光影配搭 | `studio`、`swatch` | 机位、材质光感、佩戴搭配与比例 |
| 03 · 黄金工艺 | `craft03` | 工序、壁厚、克重与批次损耗 |
| 04 · CAD 建模审计 | `cad04` | 分件几何、STL、实测值与公差 |
| 05 · 设计审美 | `design05` | 造型语法、配色占比与草图独立复核 |
| 06 · GTM 上市推广 | `gtm06` | 渠道适配、宣传口径与对照组净单增量 |
| 07 · 海报排版 | `layout07` | 字体、网格、裁切与留白 |

### XDeck 横跨六册，交付七件

[XDeck](domain-packs/jewelry-rd/skills/07-deck-composer/SKILL.md) 的 **06 总提案**分为 **15–25 页精简版**和**保留九章及 A–G 依据的完整版**。两版共用冻结事实、款号顺序、已核图槽和原生图表，各自锁定预览、质检并独立终签。外发另核权限，外发精简版不得披露毛利或成本图。

**XDECK-01 配图回填**从骨架阶段登记图槽和责任人，终稿用 `backfill` 按上游对象逐槽核对。缺图、低清、授权失效或图片未上页都要退回供稿，重签五锁，重新构建并复跑 L1、L2 和交付复验。06 任一版换图、事实更新或撤权，两版同时失效，须解决问题后共同重建重签。

### 四岗位如何交接

专业流程留在技能包，岗位只接收必要信息。**总控是唯一可写入正式记录的岗位**。视觉、建模、宣发按同一版次回传修改建议和证据。交接只带任务、版次、允许动作、已签值与单位、证据路径与摘要、禁区、目标槽和失败退回位置，最多 40 行且不超过 1,536 字节。

[双治理](domain-packs/jewelry-rd/references/v2/truth.schema.json)按模式绑定权限，`owner_light` 对应 `principal`，`enterprise_compliance` 对应 `enterprise`。检查失败后不得降档绕过，计算结果仍须独立签核。

## 双端安装珠宝入口与回退

变更前备份两端既有领域包、入口、岗位配置和钩子，核验摘要并记录原本不存在的文件。在仓库根目录执行以下命令，可一次安装 SHIP 并为两端各启用八个珠宝入口。

```sh
python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
```

用 `python3 -B scripts/verify_install.py` 检查发行目录。内核评测可单独运行 `python3 -B evals/run_evals.py`。试装时可在安装命令后加 `--home` 并指定一个全新空目录。

回退前暂停两端，对照清单核验现状和备份摘要，不符即停。获准后成套恢复对应版本，只移除已确认的新增项，两端复验后再启用。`python3 install.py --host all --uninstall` 会卸载内核组件，珠宝入口仍会保留。

[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md) · [更新记录](CHANGELOG.md)
