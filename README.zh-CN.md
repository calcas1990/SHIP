# SHIP · AI 软件研发与交付体系

[English](README.md) | 简体中文

**SHIP v2.0.0** 包含语言与平台无关的软件研发通用内核（**core 1.1.0**）及独立可选领域扩展包（**macos-swift 1.0.0**、**jewelry-rd 2.0.0**）。支持单智能体或多智能体通用运行、跨会话无损接力、本地并发协作写锁（Project Lock）及全量 SHA-256 安装验真。

## 组件版本矩阵（单一真源 `release-manifest.json`）

| 组件 | 版本 | 核心能力与定位 |
|---|---|---|
| **SHIP 开源总发布版本** | `v2.0.0` | 由 `release-manifest.json` 统一登记全量文件 SHA-256 与组件矩阵 |
| **SHIP 通用内核（`skills/ship` + `scripts/`）** | `1.1.0` | 18 阶段工作流、`--target generic`、单智能体 `Audit-Mode` 诚实降级、`ship_policy.py` Fail-Closed 策略引擎、`ship_lock.py` 协作式项目锁 |
| **安装与验真器（`install.py` / `verify_install.py`）** | `1.1.0` | 事务式升级前备份 + 安装后逐文件 SHA-256 验真 + 失败自动回滚 + 混装检测 + 精准安全卸载 |
| **领域包 `macos-swift`** | `1.0.0` | 可选 Apple 原生桌面工程指南与只读 `ship_dmg_verify.py`（无个人技能强绑定） |
| **领域包 `jewelry-rd`** | `2.0.0` | 可选珠宝全链路研发包（8 入口、60 工作卡、596 反例、默认黑白极简 `mono` 画册、`standards-registry.json`、`roles.json`、`truth.schema.json 2.1`） |

## 快速上手

**网页对话零安装起步**：将[云端总控](commander/COMMANDER.zh-CN.md)粘贴至任意前沿大模型网页对话，每次单问收敛方案，复制任务卡交给本地编程助手执行，再带回实测输出验收。

**本机双宿主事务式一键安装**（自动升级前备份、安全增量合并 Codex Hooks、安装后全量 SHA-256 验真，失败自动完整回滚）：

```sh
git clone https://github.com/calcas1990/SHIP.git
cd SHIP
python3 install.py --host all
```

单端安装可将 `all` 改为 `antigravity` 或 `codex`；加 `--dry-run` 可零副作用预览。其他宿主见 [Claude Code](integrations/claude-code/README.md) 与 [Open `SKILL.md` / Gemini CLI](integrations/open-skill/README.md)。

## 软件研发内核（core 1.1.0）

向 `$ship` 描述目标，总控按复杂度与可逆性自动选档，**不依赖特定聊天平台或外部编排器**（单智能体默认可完整跑通，原生多子代理按需增强），也可直接调用 [18 个阶段](skill-library/README.md) 中的任一阶段。

| 档位 | 典型需求 | 执行与门禁 |
|---|---|---|
| Fast | 对齐设置页导出按钮 | 1–2 文件可撤销快修与针对性验证 |
| Standard | 新增 CSV 导出且不破坏原报表 | 冻结 `MUST-` 验收项并执行 `12-audit`（单会话诚实标 `Audit-Mode: self-check-only`，独立会话出具盲审） |
| Deep | 从零开发 CSV 转 SQLite CLI | Phase 0 防造轮子对比、`/tmp` 探针、完整验收与干净发布快照 |

命中持久化结构变更、系统权限变更、数据删除或对外发布时强制升档，并**硬阻断 `Audit-Mode: self-check-only`**，强制要求独立干净会话或人类审阅者盲审；对外发布须明确授权。

- **Fail-Closed 隐私与工作区守卫（`ship_policy.py`）**：复制 [local-profile.example.json](local-profile.example.json)（Schema `1.1.0`，向后兼容 `1.0.0`）为 `~/.config/ship/ship-local-profile.json` 或 `.ship-local-profile.json`。显式配置缺失或 JSON 损坏一律 Fail-Closed 阻断；日志仅输出脱敏规则编号（`PRIV_DIR_#01` / `PRIV_KW_#01`），严禁打印私有项目名明文。
- **协作式并发项目锁（`ship_lock.py`）**：提供 `status / list / acquire / heartbeat / release / handoff / recover` 七命令，统一归一化目录软链、大小写别名、多 Git worktree（同仓共享索引与 `git stash` 提醒）、Monorepo `--scope` 子路径及未建目录。默认智能协作保护模式下：另一活跃会话持写锁或未认领 `HANDOFF_PENDING` 硬阻断并发写入；已被 `recover` 吊销的旧令牌复活硬阻断（`[RULE_LOCK_FENCED]`）；普通聊天与只读调研零阻塞；支持配置 `lockPolicy: "enforce"` 开启全量写入前强制先取锁。锁与备份全入 `~/.local/state/ship/`，临时沙箱全入 `/tmp/ship-work/`。*（单机协作边界：不拦截绕过 SHIP 的外部 GUI 直写，非内核强制锁，不提供跨机云盘分布式锁。）*
- **跨会话无损接力**：运行 `python3 skills/ship/scripts/ship.py --root . handoff --target generic` 生成 `<=1536 B` 的 8 槽位交接包（同时兼容 `codex` / `claude` / `chatgpt` / `antigravity`）。
- **防空转看门狗**：连续 2 次命中同一错误指纹触发停顿（退出码 `2`），须换策略再重试。
- **可选 macOS 领域包**：见 [macOS Swift 包](domain-packs/macos-swift/README.md) 与只读 `ship_dmg_verify.py`。

## 珠宝研发领域包 · `jewelry-rd 2.0.0`

### 交付物路由与通用角色契约

[Gate 0](domain-packs/jewelry-rd/scripts/v2/router.py) 统一承接单系列新品研发、整店货盘陈列、首店 VI/SI 三类项目，通过 **8 个入口**（[L0](domain-packs/jewelry-rd/entry/L0.md) 与 [A–G](domain-packs/jewelry-rd/entry/A.md)）、**[60 张工作卡](domain-packs/jewelry-rd/cards)** 与 **596 条去重反例**按需加载。

角色权责由 [roles.json](domain-packs/jewelry-rd/references/v2/roles.json)（`coordinator` 总控、`visual` 视觉、`modeling` 建模、`promotion` 宣发）与 [truth.schema.json](domain-packs/jewelry-rd/references/v2/truth.schema.json)（`2.1`）唯一定义；仅 `coordinator` 独占真源单写权。历史 2.0 项目可通过 `python3 -B scripts/jewelry_v2.py migrate-roles` 显式迁移至通用角色（或在本地私有配置提供 `roleAliases` 时以 `--compat-legacy-roles` 只读核查）。

### 单一国标权威源、黑白极简画册与媒体硬门禁

- **行业标准权威源**：[standards-registry.json](domain-packs/jewelry-rd/references/standards-registry.json) 收录 22+ 项珠宝国标/行标/团标/国际标准及 3 家检测机构（GIA / IGI / NGTC），按目标上市日精确区分现行与换版预警（如 `GB 28480-2026` 2027-04-01 实施且不虚构实施后旧库存宽限期；`GB 11887-2026` 2027-11-01 实施，实施前合规库存可售至 2028-11-01）。
- **默认黑白极简画册与字体单源（`tokens.json 1.0.0 / stable`）**：01–06 册默认纯黑白 `mono`（显式可选 `ivory` / `obsidian` / `gallery`，品牌 VI 色绝不反向覆盖 PPT 画布）；允许字族（`D`、`D-macOS`、`D-Windows`）全由 `tokens.json` 单源驱动，`--check-fonts` 缺字直接报错并提示可用字族，绝不静默替换字体。
- **融合与音频门禁**：人物佩戴、静物、陈列与包装效果图强制摄影级 AI + 同版 3D 1:1 锚层融合（`photo-ai-3d`）；产品展示与商业片成片必备已授权 BGM + 同步 Foley 拟音（无声仅限 `--intermediate`）。
- 详细接口见[视觉工单](domain-packs/jewelry-rd/references/v2/visual.md)与[生产接口](domain-packs/jewelry-rd/references/v2/production.md)。

## 安装、验真、升级与精准安全卸载

同时安装 SHIP 内核与双端 8 个 `jewelry-rd` 入口：

```sh
python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
```

核验开源包完整性或本机真实安装态（逐文件 SHA-256、入口卡、Hooks、0 断链与新旧混装拦截）：

```sh
python3 -B scripts/verify_install.py --bundle .
python3 -B scripts/verify_install.py --installed --host all --bundle .
python3 -B evals/run_evals.py
```

精准安全卸载（按 `.ship-install-manifest.json` + `managed-by: ship` 双重验权，仅清理 SHIP 受管文件与入口，绝不误删用户自定义技能、非 SHIP Hooks 与私有配置；加 `--keep-pack-entries` 可保留领域包入口）：

```sh
python3 install.py --host all --uninstall
```

[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md) · [更新记录](CHANGELOG.md)
