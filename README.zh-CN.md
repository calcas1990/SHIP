# SHIP `1.0.0` — AI 软件研发与交付总控体系

[English](README.md) | 简体中文

**SHIP `1.0.0`** 让 AI 编程助手像一支有章法的研发团队：对新手默认说大白话、用带推荐的单选题带跑；对极客提供零 Token 消耗的确定性安全护栏、真实退出码门禁与干净单向发版。

---

## 30 秒速选卡（3 种打开方式）

| 方式 | 适合谁 | 立刻开用 / 一键安装 |
|---|---|---|
| **1. 云端总控版（零安装）** | 零基础小白，在 **Gemini / ChatGPT / Claude** 网页版当“产品军师” | 打开 [`commander/COMMANDER.zh-CN.md`](commander/COMMANDER.zh-CN.md) → 复制粘贴或设为 Gem / Project 指令 |
| **2. Antigravity 满血原生版** | Antigravity 用户（3 子代理 + 生命周期 Hooks + `cwd` 智能护栏） | `git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host antigravity` |
| **3. Codex 满血原生版** | Codex 用户（原生技能 + 3 个 `.toml` 子代理 + 安全合并 `hooks.json`） | `git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host codex` |

**一条命令双宿主满血全装**（自动保留你现有的其他 Codex Hooks 与本地 `local-profile.json`）：

```sh
git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host all
```

**也可以直接复制一句话让你的 AI 自己装好：**

> `帮我把 https://github.com/calcas1990/SHIP.git 克隆到 /tmp/SHIP，运行 python3 install.py --host all（务必保留我原有的 Codex hooks），验证安装成功后清理 /tmp/SHIP。`

其他宿主？查看 [`integrations/claude-code`](integrations/claude-code/README.md)（Claude Code）与 [`integrations/open-skill`](integrations/open-skill/README.md)（Gemini CLI / 开放 `SKILL.md` 工具）。

---

## 7 种典型场景实战话术与示意

### 1. 小白双脑模式从零做软件
把 [`commander/COMMANDER.zh-CN.md`](commander/COMMANDER.zh-CN.md) 贴进网页版 AI，直接说：

> `我想做一个离线小工具，拖入 PNG 图片就能自动压缩。用大白话带我做。`

它会给你**4 站进度 + 1 道带推荐的单选题 + 一键复制派工卡**：

```text
第 1 站：定目标 → 第 2 站：拍方案 → 第 3 站：本地造软件 → 第 4 站：验收交付

明白啦！你想做一个完全离线、拖进去就能压缩 PNG 的桌面小工具。
先确认一个最关键的决定：
1. (推荐) 不覆盖原图，在原文件旁边生成“-min.png”新文件
2. 弹窗确认后直接覆盖原图

[直接复制发给本地 AI 的派工卡] → 原样贴给 Antigravity 或 Codex，跑完把结果贴回来让我帮你验货！
```

### 2. 一句话全链路开发新软件（Deep 档，自动推导）
> `启用 $ship 从零开发一个本地 CSV 转 SQLite 的记账 CLI 工具。每次只问我一个关键问题定好验收标准，构建测试全部放进 /tmp，交付前做一次独立盲审。`

### 3. 老项目局部快修 / 改 UI（Fast 档省额度）
> `启用 $ship 修复设置页导出按钮没对齐的问题。只做最小可撤回改动（1～2 个文件），跑对应测试验证通过即可。`

### 4. 老项目加新功能防改崩旧界面（Standard 档 + 独立盲审）
> `启用 $ship 给报表页新增 CSV 导出功能。严禁改坏原有界面和逻辑，补上回归测试，完成后开独立只读盲审复核再交给我。`

### 5. 多 AI 跨工具混打接力（Antigravity ↔ Codex `< 1.5 KB` 交接包）
做到一半想换工具（比如规划完切 Codex 写代码，或切回 Antigravity 盲审），直接生成 8 槽位高密度交接包：

```sh
python3 skills/ship/scripts/ship.py --root . handoff --target codex
```

把这一小段贴进新工具即可接力——自带角色、工作树差异、证据摘要、可写白名单、禁区红线、验收编号、验证命令与重试上限，告别人工搬运长聊天记录。

### 6. 18 个子技能单点拆用
查阅 [`skill-library/README.md`](skill-library/README.md)，随时点名单个技能：
- **竞品与开源查重**：`$ship research 对比最接近的 3 个 Markdown 导出开源方案和许可证风险。`
- **独立盲审挑错**：`$ship audit 严格对照验收标准审查当前改动，不看实现者自评。`
- **界面精修**：`$ship polish 优化间距和空状态，不动既有业务逻辑。`
- **脱敏发版准备**：`$ship publish 在 /tmp 导出干净快照并执行双引擎敏感信息扫描。`

### 7. 对话太长、报错卡死或隔天回来？
- **秒续进度**：新开对话说一句 `继续 SHIP`，Lifecycle Hook 会自动注入 `.ship/PROGRESS.md`（当前卡在哪一站、上次证据摘要、下一步做什么）。
- **防空转熔断**：同一个报错指纹连续出现 2 次，看门狗自动返回 `exit_code=2` 停顿止损，阻止 AI 盲改烧额度。

---

## 极客架构与配置说明

### 三种形态能力对照表

| 能力维度 | Antigravity 满血版（`editions/antigravity/`） | Codex 满血版（`editions/codex/`） | 云端总控版（`commander/`） |
|---|---|---|---|
| **部署方式** | `install.py --host antigravity` | `install.py --host codex` | 网页粘贴 / 上传即用 |
| **原生插件清单** | 顶层 `plugin.json` + `.agents/` | `.codex-plugin/plugin.json` + `marketplace.json` | 免安装 |
| **3 个正交子代理** | `agents/ship-{auditor,researcher,builder}.md` | `agents/ship-{auditor,researcher,builder}.toml` | 人工引导切换对话 |
| **Lifecycle Hooks** | `hooks.json`（`SessionStart`/`PreToolUse`/`Stop`） | `hooks/hooks.json`（`${PLUGIN_ROOT}`，`--host codex`） | 甲方验收 5 条清单 |
| **大白话自动路由** | 支持（免填 CLI 参数） | 支持（免填 CLI 参数） | 默认启用 |
| **本地 L0 零依赖脚本** | 内置（`scripts/*.py`） | 内置（`scripts/*.py`） | 交给本地 AI 执行 |

### 三档路由与不可逆单向门自动升档
- **`Fast` 档（3 步）**：`git revert` 可无损撤回的 1～2 文件微调（`intake -> build|debug|polish -> verify`）；禁止 `new` 与 `release`。
- **`Standard` 档（7～10 步）**：跨模块迭代 + 单问澄清 + 强制独立只读盲审（明确规定 **`PASS` 0 发现完全合法**）。
- **`Deep` 档（8～17 步）**：从零立项、`/tmp` PoC 探针、封装、双摘要封板与干净快照外发。
- **不可逆操作自动升档**：涉及数据库结构迁移（`schema`）、系统权限（`permission`）、删数据（`data-delete`）或公开外发（`publish`）时自动升档并锁定独立盲审。

### L0 护栏与 `local-profile.json`（`cwd` 自动放行）
复制 [`local-profile.example.json`](local-profile.example.json) 为项目级 `.ship-local-profile.json`（已被 `.gitignore` 排除）或全局 `~/.config/ship/ship-local-profile.json`。你可以放心把本机**所有重要项目**写进 `protectedExternalDirs`：**`ship_guard.py` 会自动放行当前工作区（`cwd`）本身**，同时继续硬拦对其他受保护项目目录的误改。

在 `--host codex` 模式下，严格输出 Codex 协议 JSON（`permissionDecision: "deny"` + exit code `2`），**绝不返回会导致 Codex 报错的 `ask`/`force_ask` 字段**；锁文件改动默认输出清晰 `systemMessage` 告警（也可通过 `envPreferences.codexLockfilePolicy: "deny"` 改为硬阻断）。

### 可选领域扩展包
主内核（`skills/ship`）100% 语言与平台无关，领域包按需解耦挂载，严禁跨领域误触发：
- **macOS 原生桌面（[`domain-packs/macos-swift`](domain-packs/macos-swift/README.md)）**：Apple 桌面端工程规范与只读体检工具 `scripts/ship_dmg_verify.py`（非 macOS 环境自动优雅跳过）。
- **实体珠宝全链路研发（[`domain-packs/jewelry-rd`](domain-packs/jewelry-rd/README.md)）**：覆盖 6 阶段珠宝研发（`01-市场调研` 至 `06-推广宣传`）+ 横向汇报 PPT 萃取出片（`07-deck-composer`）、Blender 3D 预检起版与 15 秒转台视频规范，以及纯标准库 L0 确定性审计脚本（克重 BOM 核算、工艺与广告法门禁、高保真视觉与渲染审计、可编辑 PPTX 编排/构建/质检）。需要时按以下命令显式挂载宿主入口卡：
  ```sh
  python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
  ```

### Phase 05 实测基准亮点（`1.0.0`）
- `/tmp` 隔离端到端演练：**Fast `0.69s`**（3 步）、**Standard `1.85s`**（不可逆自动升档，7 步）、**Deep `24.79s`**（17 步，含双盲审阻断/0 发现放行、DMG 体检与 `publish` Gitleaks 双扫）。
- 17 组跨 AI 8 槽位交接包体积：**`1,409–1,476 B`**（严格 `<= 1,536 B`）。
- 确定性安全门禁：**`12/12`** 负向拦截全绿；**零遥测、零第三方 Python 库依赖、零隐式付费 API 调用**。

### 自检与无损卸载

```sh
python3 -B scripts/verify_install.py --simulate-dir /tmp/ship-install-check
python3 -B evals/run_evals.py
python3 install.py --host all --uninstall   # 仅清理 SHIP 文件与 SHIP Hook 条目，保留原有配置
```

基于 [MIT License](LICENSE) 开源。参考来源与外部可选 CLI 边界见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`CHANGELOG.md`](CHANGELOG.md)。
