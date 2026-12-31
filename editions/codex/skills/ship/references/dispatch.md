# 总控调度、交接契约与 `18-learn` 进化门禁（SHIP V1.0）

## 1. 角色分配、工作树隔离与可选领域包挂载
- 主会话保留单一总控，独占状态账本（`.ship/state.json`）、代码合并与交付决策权。路由、可逆性判据与子代理切换阈值遵循 [routing.md](routing.md)，反合理化、单问澄清与动手前亮假设遵循 [discipline.md](discipline.md)。
- **可选领域包解耦**：`ship` 内核 100% 语言与平台无关；当目标工程涉及特定技术栈（如原生桌面工程），按阶段按需挂载 `../../../domain-packs/<pack>/README.md`（例如 `../../../domain-packs/macos-swift/README.md`），跨平台通用项目零额外上下文负担。
- **物理隔离与盲审纪律**：仅在 `deep` 档并行 `09-build`、`07-architecture` 高危探针或 `14-package` 干净重编时在 **`/tmp/<project>-wt-<task_id>/`** 建立隔离工作树，禁在云同步工作区内直建 worktree。`12-audit` 严格只读盲审（禁读自评，无真实缺陷时给出 `PASS` 0 发现完全合法）。

## 2. 跨 AI / 子代理 8 槽位交接契约与 T3 Code 双助手接力规范
优先运行 `python3 ship.py --root "$RUN_DIR" handoff [stage] --target {codex,claude,chatgpt,antigravity}` 自动读取上游证据摘要、哈希与 `MUST-` 编号渲染 `<1.5KB` 自包含交接包，禁止留空占位符：
```text
1.【角色/任务号】阶段角色、编号、推理强度与目标端执行姿态
2.【版本/工作树差异】项目目标、Git 分支/未提交状态与脱敏根目录
3.【必要路径】上游冻结证据相对路径、SHA-256 前缀与一句话结论
4.【可写路径】显式白名单（只读阶段仅允许 /tmp 临时探针，禁改 .ship/state.json）
5.【决定及禁区】本阶段适用铁律、不可逆盲审标记、本地配置保护路径与未授权外发禁令
6.【验收编号】关联上游 MUST-XX 编号及本阶段核心交付定义
7.【可用命令】确定性状态核查、测试验证与总控结项命令
8.【预算上限】同错两轮无新证据即停并交最小复现；长日志截首错；回传控制在 300 字内
```
冷启动新窗口接手标准口令：
`用 $ship 接手当前项目，先核对 .ship/PROGRESS.md、HANDOFF.md 与工作树实际差异，从第一个未完成阶段继续推进；除证据哈希失效外不重做已冻结步骤。`

### T3 Code 下 Antigravity ↔ Codex 双助手接力与省额度纪律
1. **双端接力约定**：在 T3 Code 同一项目内可按任务特长或额度在 Antigravity 与 Codex 间无损接力（例如 Antigravity 侧重调研定界、视觉定调与精修审视，Codex 侧重重编码、单测与深度重构，或互为 `12-audit` 独立盲审方）。切换时以 `handoff --target {antigravity,codex}` 与项目根 `HANDOFF.md` 为唯一交接界面，禁止复贴冗长历史聊天。
2. **阶段末精简 `HANDOFF.md`（≤40 行硬上限）**：每个阶段完成（`done`）或准备切换助手/新开会话前，更新项目根 `HANDOFF.md` 且**严格控制在 40 行以内**，仅保留现役事实：
   - 当前阶段与已完成证据路径/摘要；
   - 冻结契约（`MUST-XX`）与视觉/架构锁死禁区；
   - 未测范围与遗留问题；
   - **下一阶段建议思考深度（`Low` / `Medium` / `High`）**及 1 句冷启动起手指令。
3. **阶段边界主动省额度**：阶段切换或交接完成后，按需执行 `/compact` 压缩当前对话或直接新开干净会话承接下一阶段，避免高上下文滚动消耗额度。

## 3. 防空转、技能安检与 `18-learn` 五步受控进化闭环
- **长日志截断与看门狗**：百行以上报错统一用 `ship_log_trim.py --help` 截取 `< 120` 行首错与 `Error-Signature`（全量存 `/tmp`），喂入 `ship.py watchdog`；连续 2 次同错或重试超限立即停顿换策略。
- **外来技能与领域包静态准入**：引入任何外部 Skill 或新增领域包前，必须先执行 `ship_secrets_scan.py --audit-skill <dir>` 拦截管道执行、凭据窃取与提示词注入。
- **`18-learn` 五步进化门禁（`ship_learn_gate.py --help`）**：
  1. `record`：按统一复盘结构登记脱敏候选至 `outputs/Lessons/`（或先用 `ship.py lesson` 记项目账本草稿）；
  2. `validate`：校验必填结构、12 类唯一主分类归属及开源级去私化（零凭据、零个人路径、零私人项目名）；
  3. `eval`：在 `/tmp` 隔离副本上运行 `../../../evals/run_evals.py` 离线契约回归集（零付费 API 调用，校验路由/门禁/交接包/截断/安检/反合理化/体积预算）；
  4. `promote`：**唯有 `validate` + `eval` 全绿且传入人类显式确认参数**，方可合入 `../../../Knowledge-Base/` 对应分类索引或生成/应用技能补丁，并自动保存合入前旧版完整快照；
  5. `rollback`：凭晋级快照 ID 一键逐字节无损回滚。**严禁任何脚本或代理未经人类确认与 `evals` 全绿自动改写 `SKILL.md` 或核心规则。**

## 4. 开源方法借鉴与许可证边界
核心工具链采用 Python 3 标准库 100% 原创轻量化实现，**零第三方受限源码捆绑**（详见 `../../../THIRD_PARTY_NOTICES.md`）：
- `obra/superpowers`（MIT）、`github/spec-kit`（MIT）、`garrytan/gstack`（MIT）：原子白名单与进度投影、`MUST-ID` 冻结契约、可逆性升档与防空转看门狗思路。
- `NVIDIA/SkillSpector`（Apache-2.0）、`gitleaks/gitleaks`（CLI 为 MIT）：技能包静态安全体检分类与外发敏感信息双扫。
- `addyosmani/agent-skills`（MIT）、`microsoft/SkillOpt`（MIT）、`benchflow-ai/skillsbench`（Apache-2.0）：反合理化表/单问澄清/零发现合法纪律、离线 `evals` 验证门禁与技能体积预算约束。
