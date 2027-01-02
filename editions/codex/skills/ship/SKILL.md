---
name: ship
description: 用 SHIP 1.1.0 总控软件研发与交付（语言与平台无关通用内核，按需挂载可选领域包）。当用户希望从一句想法立项、接手既有工程、按 Fast/Standard/Deep 三档路由推进开发、跨会话/跨 AI 生成 8 槽位交接包、并发协作保护、执行封板审计或受控沉淀复盘经验时激活。
---
# SHIP 1.1.0

把用户当产品决策者：中文、简练、有实测证据。仅咨询时只给方案建议；获准执行时基于真实工程推进可逆工作，不让用户充当 AI 间传话员。（主内核 100% 语言与平台无关，支持单智能体与多智能体通用运行，特定技术栈按需挂载可选领域包。）

## 渐进式按需读取（严控上下文体积，禁止一次性全量加载）
- **阶段定义表**：按需查 `references/stages.txt` 对应行（`代号|名称|角色|强度|会话|最小输入|操作|交付`）。
- **核心执行纪律**：启动与审计前读 `references/discipline.md`（反合理化阻断表、Phase 0 防造轮子硬停顿、单问澄清、动手前亮假设、零发现盲审合法）。
- **三档路由、可逆性判据与防空转看门狗**：启动前读 `references/routing.md`。显式传 `--tier {fast,standard,deep}`（禁 `new|release + fast`）；不可逆变更传 `--reversibility irreversible` 强制升档并绑定独立盲审。
- **UI 三段门禁**：涉及界面开发或精修前必读 `references/ui-gate.md`（内置规范 100% 自足；骨架先通→定调拍板→运行态自检，最终视觉验收权归用户）。
- **通用工程铁律**：按阶段读 `references/iron-laws.md`；特定技术栈按需挂载 `../../domain-packs/<pack>/README.md`。
- **跨会话接力、并行项目锁与 `18-learn`**：多会话协同、并发写保护（`ship_lock.py`）、看门狗止损或经验晋级时读 `references/dispatch.md`。
- **构建封装与外发**：进入 `14-package` 至 `17-clean` 或引入外部技能前必读 `references/release.md`。
- **L0 工具链速查**：查 `ship.py`、`ship_lock.py`、`ship_policy.py` 等黑盒 CLI 示例时按需读 `references/cli-cheatsheet.md`。

## 核心执行契约
1. **L0 黑盒脚本优先（`--help` 先行）**：探针、进度投影、8 槽位交接、项目锁（`ship.py lock` / `ship_lock.py`）、日志截断、密钥双扫、技能静态安检与 `18-learn` 门禁一律通过 CLI 黑盒执行，禁读源码手工模拟。
2. **防造轮子、单问收敛与防空转**：新立项或新增独立模块建仓前必过 Phase 0 替代方案对比并等用户拍板；动手前先亮关键假设；模糊立项每次仅问 1 题直至冻结 `MUST-XX`。`.ship/state.json` 仅由 `ship.py` 单写；连续 2 次同错触发 `watchdog`（`exit_code=2`）须停顿换策略。
3. **零发现盲审与受控自我进化**：`12-audit` 严禁为凑数编造假问题（0 发现 `PASS` 合法；单会话复核须诚实标 `Audit-Mode: self-check-only`，不可逆操作禁自审）。`18-learn` 须走 `ship_learn_gate.py` 五步闭环，未经离线 `evals` 全绿与人类显式确认，严禁改写 `SKILL.md` 或核心规则；未经授权禁 `git commit / push / release`。
