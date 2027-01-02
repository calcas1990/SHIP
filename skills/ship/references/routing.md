# SHIP 1.1.0 · 三档复杂度路由、可逆性判据与防空转治理

## 一、日常实战路由准则

1. **显式 `--tier {fast,standard,deep}`**：新任务一律在 `init` 时显式声明 `--tier`（省略仅作历史兼容）；需求模糊时按 [discipline.md](discipline.md) 单问澄清直至冻结 `MUST-XX`。
2. **模式与档位硬冲突拦截（`ship.py` 确定性阻断）**：严禁 `--mode new --tier fast` 与 `--mode release --tier fast`（含 `--only package|seal|publish --tier fast`）。
3. **可逆性判据（双向门 vs 单向门强制升档）**：
   - **双向门（`--reversibility reversible`）**：可 `git revert` 100% 撤回且无外部副作用的局部改动，可留 `fast`/`standard`。
   - **单向门（`--reversibility irreversible` 或 `--irreversible-ops`）**：命中以下四类之一即强制升档（`fast -> standard`，含 `publish` 直达 `deep`；`standard -> deep`），并锁定 `12-audit` 独立盲审（硬阻断 `Audit-Mode: self-check-only`）：
     - `schema`（持久化结构/数据库迁移与不兼容存档变更）
     - `permission`（隐私权限/特权后台服务/系统扩展变更）
     - `data-delete`（删除用户持久化数据/清表/不可恢复清理）
     - `publish`（公开仓库/Release/安装包或官方渠道外发）
4. **Phase 0 造轮子防呆与 UI 三段门禁**：新立项/新增独立模块先按 [discipline.md](discipline.md) 对比 2–3 个现成方案并等用户拍板（常规修 Bug 不阻断）；界面开发与精修严格遵循内置自足的 [ui-gate.md](ui-gate.md)（外部视觉技能仅作可选增强）。
5. **并发项目锁**：多会话或并行工作树操作同一项目时，通过 `ship_lock.py`（或 `ship.py --root <dir> lock`）遵循智能协作保护（另一活跃会话持写锁或已吊销旧令牌复活即硬阻断，普通聊天与只读调研零阻塞）。

## 二、Fast / Standard / Deep 三档路由矩阵

| 维度 | `fast`（轻量快修） | `standard`（常规迭代） | `deep`（新立项 / 架构 / 不可逆与发版） |
|---|---|---|---|
| **体量与可逆性** | ≤2 文件、`git revert` 可撤回、无架构/锁文件/不可逆变更 | 3–10 文件跨组件可逆迭代，或 `fast` 升档的局部不可逆变更 | 0 到 1 新产品；持久化迁移/系统权限/数据删除/对外发布等单向变更 |
| **`fix`** | **3 步**：`intake->debug->verify` | **7 步**：`intake->scope->plan->debug->audit->verify->learn` | **12 步**：`intake->scope->architecture->plan->debug->audit->verify->package->seal->publish->clean->learn` |
| **`feature`** | **3 步**：`intake->build->verify` | **7 步**：`intake->scope->plan->build->audit->verify->learn` | **14 步**：`intake->research->scope->architecture->plan->build->polish->audit->verify->package->seal->publish->clean->learn` |
| **`design`** | **3 步**：`intake->polish->verify` | **7 步**：`intake->scope->ux->polish->audit->verify->learn` | **10 步**：`intake->research->scope->name->brand->ux->polish->audit->verify->learn` |
| **`new`** | *硬拦截* | **10 步**：`intake->research->scope->architecture->plan->build->polish->audit->verify->learn` | **17 步**：除 `debug` 外完整 17 阶段（遇障按需切入 `debug`） |
| **`release`** | *硬拦截* | **7 步（本地封板）**：`intake->audit->verify->package->seal->clean->learn` | **8 步（含授权外发）**：`intake->audit->verify->package->seal->publish->clean->learn` |
| **能力强度** | 编程模型 `Medium/Low` + L0 兜底 | `scope`/`audit` `High`；其余 `Medium` + L0 | `scope`/`architecture`/`debug`(疑难)/`audit`/`seal` `High`；其余 `Medium/Low` + L0 |

## 三、单智能体保底与子代理切换阈值

- **单智能体通用模式（默认保底）**：任何支持 `SKILL.md` 的单会话宿主均可按路由顺序闭环；可逆 `standard` 任务若未开新会话须诚实标 `Audit-Mode: self-check-only`（禁宣称盲审通过）；不可逆任务强制由全新干净会话或人类审计员出具独立盲审证据。
- **原生多子代理（可选增强）**：`fast` 全程主会话 `inline`；`standard` 仅 `12-audit` 切 `ship-auditor`；`deep` 在 4 类正交节点按需派生：`02-research`/`04-name` → `ship-researcher`、`07-architecture` 探针与 `09-build` 并行模块 → `ship-builder`、`12-audit`/`15-seal` 复核 → `ship-auditor`。

## 四、防空转看门狗与版本回溯门禁

- **看门狗（Waste Detector）**：先用 `ship_log_trim.py` 截首错取 `Error-Signature` 再喂入 `ship.py watchdog <stage> --error-sig <sig>`；连续 **2 次**同指纹或累计重试达阈值（默认 `3`）触发 `[WATCHDOG:WASTE_DETECTED]`（退出码 `2`），须停顿换策略并用 `watchdog <stage> --reset --reason "..."` 留痕解除。
- **`rehash` / `reopen` / `18-learn`**：`rehash` 仅限 `MUST-` 不变的勘误刷新；范围或制品实质变更用 `reopen` 递增 `epoch` 级联重验；经验晋级走 `ship_learn_gate.py`（禁自动改写 `SKILL.md`）。
