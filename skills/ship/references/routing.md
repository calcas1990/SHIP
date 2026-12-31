# SHIP V1.0· 三档复杂度路由、可逆性判据与防空转治理

## 一、日常实战路由准则（显式 `--tier`、单问收敛与可逆性判据）

1. **日常调度必须显式传 `--tier {fast,standard,deep}`**：
   - 未传 `--tier` 的调用仅用于向后兼容 Phase 00 旧版脚本与历史回归单测；所有新发起的实战开发、修复、精修与发版任务均须在 `init` 时显式声明 `--tier`。
   - 需求模糊时遵循 [discipline.md](discipline.md) **单问澄清机制**（每次仅提 1 个最关键决策问题），收敛冻结 `MUST-XX` 后推进。
2. **模式与档位硬冲突拦截（由 `ship.py` 确定性阻断）**：
   - **严禁 `--mode new --tier fast`**：从零立项必须经过调研/立项与架构风险评估，最低使用 `standard` 或 `deep`。
   - **严禁 `--mode release --tier fast`**（含 `--only package|seal|publish --tier fast`）：构建封装、封板与发布必须保留审计和候选验收，严禁用快修档绕过交付门禁。
3. **可逆性判据（双向门 vs 单向门强制升档）**：
   - **双向门（`--reversibility reversible`）**：纯代码逻辑、局部样式或文案改动，可通过 `git revert` 100% 无损撤回且不产生外部副作用的局部修改，允许留在 `fast` 或 `standard` 档位快速闭环。
   - **单向门（`--reversibility irreversible` 或 `--irreversible-ops <类别>`）**：凡涉及以下四类不可逆操作，`ship.py init` 自动执行**强制升档**并锁定 **`12-audit` 独立盲审门禁**（要求 `12-audit` 证据必须由独立盲审上下文出具）：
     1. **持久化结构变更（`schema`）**：本地数据库表结构迁移、磁盘存档格式不兼容升级；
     2. **系统权限变更（`permission`）**：隐私权限申请、权限声明变更、特权后台服务或系统扩展接入；
     3. **数据删除或破坏性清理（`data-delete`）**：删除用户持久化数据、清空数据表、不可恢复缓存/文件批量清理；
     4. **对外发布或公证外发（`publish`）**：公开发布仓库/Release、官方渠道签名公证提交、安装包外发（命中此项直接强制升档至 `deep`）。
   - **升档阶梯**：`fast` 命中不可逆操作时强制升档至 `standard`（若含 `publish` 直达 `deep`）；`standard` 命中不可逆操作时强制升档至 `deep`。

4. **Phase 0 造轮子防呆门禁（仅新立项 / 新增独立模块触发）**：
   - 凡属「新立项（`--mode new`）」或「新增独立业务模块」，建仓写代码前必须触发硬停顿：对比 **2～3 个开源或成熟替代方案**（含许可证、维护状态与真实取舍），**等用户明确拍板「自研 / 复用二开 / 直接用现成」** 后方可推进。
   - **常规修 Bug 或局部改动不阻断**，直接按 `fast` / `standard` 路由快速闭环。
5. **UI 三段门禁与本机技能联动（详见 [ui-gate.md](ui-gate.md)）**：
   - ① `09-build` 先用极简占位界面跑通核心逻辑与数据流，核心未通前冻结样式美化；② 动 UI 前必读 `personal-design-taste` 出 1 页视觉定调卡并等用户拍板；③ `11-polish` 全平台必调 `personal-design-taste` + `ui-refinement`，Apple 原生叠加 `apple-design` + `macos-craft-auditor`（涉玻璃材质再加 `apple-liquid-glass`），最终视觉验收权归用户。

## 二、Fast / Standard / Deep 三档路由矩阵

| 维度 | `fast`（轻量快修档） | `standard`（常规迭代档） | `deep`（新立项 / 架构重构 / 不可逆与发版档） |
|---|---|---|---|
| **触发体量与可逆性** | ≤ 2 个文件改动；`git revert` 100% 可撤回；无架构、锁文件或不可逆变更 | 3～10 个文件改动；`git revert` 可撤回的跨组件迭代，或由 `fast` 升档的局部不可逆变更 | 从 0 到 1 新产品；涉及持久化迁移/系统权限/数据删除/对外发布等单向不可逆变更 |
| **`fix` 阶段序列** | **3 步**：`intake -> debug -> verify` | **7 步**：`intake -> scope -> plan -> debug -> audit -> verify -> learn` | **12 步**：`intake -> scope -> architecture -> plan -> debug -> audit -> verify -> package -> seal -> publish -> clean -> learn` |
| **`feature` 阶段序列** | **3 步**：`intake -> build -> verify` | **7 步**：`intake -> scope -> plan -> build -> audit -> verify -> learn` | **14 步**：`intake -> research -> scope -> architecture -> plan -> build -> polish -> audit -> verify -> package -> seal -> publish -> clean -> learn` |
| **`design` 阶段序列** | **3 步**：`intake -> polish -> verify` | **7 步**：`intake -> scope -> ux -> polish -> audit -> verify -> learn` | **10 步**：`intake -> research -> scope -> name -> brand -> ux -> polish -> audit -> verify -> learn` |
| **`new` 阶段序列** | *硬拦截禁止* | **10 步**：`intake -> research -> scope -> architecture -> plan -> build -> polish -> audit -> verify -> learn` | **17 步**：除 `debug` 外完整 17 阶段生命周期（遇障按需切入 `debug`） |
| **`release` 阶段序列** | *硬拦截禁止* | **7 步（本地封板）**：`intake -> audit -> verify -> package -> seal -> clean -> learn` | **8 步（含授权外发）**：`intake -> audit -> verify -> package -> seal -> publish -> clean -> learn` |
| **推荐推理强度** | 主力编程模型 `Medium / Low`，L0 脚本兜底，零高推理空转 | `scope`、`audit` 用 `High`（强推理）；其余阶段用 `Medium`；基线与门禁用 L0 脚本 | `scope`、`architecture`、`debug`(疑难)、`audit`、`seal` 用 `High`；`research/name` 联网 `Medium`；其余 `Medium / Low` + L0 |

## 三、`inline` 主会话 vs `subagent-driven` 切换硬阈值

基于「上下文交接税 vs 角色/噪音隔离收益」决定是否派生独立子代理或跨 AI 交接：

- **`fast` 档**：全程主会话 `inline` 闭环，不派生子代理、不拆多窗口（0 交接税）。
- **`standard` 档**：主研发链路留在主会话 `inline`；**唯独 `12-audit` 必须切换独立只读上下文**（调用 `ship-auditor` 或跨模型盲审，遵循零发现合法纪律）。
- **`deep` 档**：总控常驻主会话单写状态账本；在 4 类正交节点切换独立子代理：`02-research`/`04-name` → `ship-researcher`；`07-architecture` `/tmp` 探针 → `ship-builder`；`09-build` 多正交模块并行 → `ship-builder`；`12-audit`/`15-seal` 前复核 → `ship-auditor`。

## 四、防空转看门狗（Waste Detector）熔断规则

1. **长日志先截断取指纹**：构建或测试失败时，用 `ship_log_trim.py` 将全量原日志存 `/tmp`，仅提取 `< 120` 行首错上下文与规范化 `Error-Signature`。
2. **双阈值停顿警告**：通过 `ship.py watchdog <stage> --error-sig <sig>` 登记失败尝试：连续 **2 次**相同报错指纹无进展，或单阶段累计失败重试达阈值（默认 `3`），输出 `[WATCHDOG:WASTE_DETECTED]`（退出码 `2`）。
3. **强制切换策略**：触发后立即停止原方向重复试错，回退 `/tmp` 最小复现探针、核查上游契约假设或携带 `handoff` 新开干净会话；策略调整后用 `watchdog <stage> --reset --reason "..."` 留痕解除。

## 五、`rehash`（勘误刷新）、`reopen`（级联重开）与 `18-learn` 进化门禁

- **`rehash <stage> --reason "<原因>"`**：仅适用于未改变任何 `MUST-` 验收编号与核心条目的排版勘误；篡改或增删 `MUST-` 立即拒绝。
- **`reopen <stage> "<原因>"`**：需求范围、`MUST-` 验收条件或底层制品实质变更时使用，递增 `epoch` 并级联重验下游。
- **`18-learn` 受控闭环**：经验入库或技能补丁必须走 `ship_learn_gate.py`（`record -> validate -> eval -> promote -> rollback`），禁止自动改写 `SKILL.md`。
