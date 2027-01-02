# 总控调度、跨会话无损接力、并发保护与 `18-learn`（SHIP 1.1.0）

## 1. 角色分配、工作树隔离与可选领域包
- 主会话保留单一总控，独占状态账本（`.ship/state.json`）、代码合并与交付决策权。路由与可逆性遵循 [routing.md](routing.md)，执行纪律遵循 [discipline.md](discipline.md)。
- **可选领域包解耦**：`ship` 内核 100% 语言与平台无关；命中特定领域时按需挂载 `../../../domain-packs/<pack>/README.md`，通用项目零额外负担。
- **物理隔离与盲审纪律**：仅在 `deep` 档并行 `09-build`、`07-architecture` 探针或 `14-package` 重编时在 `/tmp/ship-work/<project_id>/<session_id>/` 或隔离工作树执行，禁在云同步目录直建 worktree。`12-audit` 严守只读盲审（0 发现 `PASS` 合法；单会话复核须标 `Audit-Mode: self-check-only`，不可逆任务禁自审）。

## 2. 跨会话 / 多工具无损接力与 Project Lock 规范
优先运行 `python3 ship.py --root "$RUN_DIR" handoff [stage] --target {generic,codex,claude,chatgpt,antigravity}` 渲染 `<1.5KB` 8 槽位交接包（默认 `--target generic`）：
```text
1.【角色/任务号】阶段角色、编号、能力强度与执行姿态
2.【版本/工作树差异】项目目标、Git 分支/未提交状态与脱敏根目录
3.【必要路径】上游冻结证据相对路径、SHA-256 前缀与一句话结论
4.【可写路径】显式白名单（只读阶段限 /tmp 探针，禁改 .ship/state.json）
5.【决定及禁区】适用铁律、不可逆盲审标记、受保护目录与未授权外发禁令
6.【验收编号】关联上游 MUST-XX 编号及本阶段核心交付定义
7.【可用命令】确定性状态核查、测试验证与总控结项命令
8.【预算上限】同错两轮停顿交最小复现；长日志截首错；回传 ≤300 字
```
冷启动接手口令：`用 $ship 接手当前项目，先核对 .ship/PROGRESS.md、HANDOFF.md 与工作树差异，从首个未完成阶段续推；证据未失效不重做已冻结步骤。`

### 跨会话无损接力、并发写锁与省额度纪律
1. **平台无关接力与并发保护**：任何 IDE、CLI 或多模型窗口间切换，统一以 `handoff --target generic` + 根 `HANDOFF.md`（≤40 行）为交接面，不依赖特定聊天工具。活跃写会话移交前跑 `ship_lock.py handoff --root "$RUN_DIR" --token <tok>` 签发一次性票据，新会话凭 `acquire --claim-handoff <code>` 换发新令牌与围栏号；异常崩溃由 `recover --confirm-stale --reason "..."` 留痕接管并吊销旧令牌（旧会话复活写入触发 `[RULE_LOCK_FENCED]` 硬阻断）。
2. **`HANDOFF.md` ≤40 行铁律**：每阶段末仅保留现役事实——当前进度与证据路径、冻结 `MUST-XX` 与锁死禁区、未测项、下阶段建议思考深度（`Low`/`Medium`/`High`）及冷启动起手句。
3. **阶段边界省额度**：阶段切换或交接后按需 `/compact` 或新开干净会话，避免长上下文滚动耗额。

## 3. 防空转、技能安检与 `18-learn` 五步受控进化
- **截断与看门狗**：长日志用 `ship_log_trim.py` 存 `/tmp` 并取 `<120` 行首错与 `Error-Signature`，喂入 `ship.py watchdog`；连错 2 次或超重试阈值即停。
- **外部技能准入**：引入第三方 Skill 或领域包前先跑 `ship_secrets_scan.py --audit-skill <dir>`。
- **`18-learn` 五步门禁（`ship_learn_gate.py --help`）**：`record`（脱敏登记至 `outputs/Lessons/`）→ `validate`（结构、12 分类与去私化校验）→ `eval`（`/tmp` 副本跑离线 `evals/run_evals.py`）→ `promote`（须 `eval` 全绿 + 人类显式确认方合入 `Knowledge-Base/` 或产出补丁，并保存旧版快照）→ `rollback`（一键逐字节恢复）。**严禁未经人类确认与 `evals` 全绿自动改写 `SKILL.md` 或核心规则。**

## 4. 开源方法借鉴与许可证边界
核心工具链纯 Python 3 标准库原创实现，**零受限源码捆绑**（详见 `../../../THIRD_PARTY_NOTICES.md`）：借鉴 `obra/superpowers`、`github/spec-kit`、`garrytan/gstack`（MIT，原子白名单/MUST 契约/看门狗）、`NVIDIA/SkillSpector`（Apache-2.0）、`gitleaks`（MIT）、`addyosmani/agent-skills`、`microsoft/SkillOpt`（MIT）与 `benchflow-ai/skillsbench`（Apache-2.0）。
