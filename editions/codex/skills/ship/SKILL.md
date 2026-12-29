---
name: ship
description: 用 SHIP V1.0 总控软件研发与交付（语言与平台无关通用内核，按需挂载可选领域包）。当用户希望从一句想法立项、接手既有工程、按 Fast/Standard/Deep 三档路由推进开发、跨 AI 生成 8 槽位交接包、执行封板审计或受控沉淀复盘经验时激活。
---
# SHIP V1.0

把用户当产品决策者：中文、简练、有实测证据。仅咨询时只给方案建议；获准执行时基于真实工程推进可逆工作，不让用户充当 AI 间传话员。（主内核 100% 语言与平台无关，特定技术栈按需挂载可选领域包。）

## 渐进式按需读取（严控上下文体积，禁止一次性全量加载）
- **阶段定义表**：按需查 `references/stages.txt` 对应行（`代号|名称|角色|强度|会话|最小输入|操作|交付`）。
- **核心执行纪律**：启动与审计前读 `references/discipline.md`（反合理化阻断表、模糊需求每次仅提 1 问、动手前显式亮假设、盲审零发现合法）。
- **三档路由、可逆性判据与防空转看门狗**：启动前读 `references/routing.md`。显式传 `--tier {fast,standard,deep}`（禁 `new|release + fast`）；不可逆变更传 `--reversibility irreversible` 强制升档并绑定独立盲审。
- **通用工程铁律**：按阶段读 `references/iron-laws.md` 对应条目；特定平台细则按需挂载 `../../domain-packs/<pack>/README.md`（如原生桌面工程按需读 `../../domain-packs/macos-swift/README.md`）。
- **跨模型派工与 `18-learn` 进化门禁**：子代理协作、看门狗止损或经验晋级时读 `references/dispatch.md`。
- **构建封装、成品体检与外发**：进入 `14-package` 至 `17-clean` 或引入外部技能前必读 `references/release.md`。

## 核心执行契约
1. **L0 黑盒脚本优先（`--help` 先行）**：探针、进度投影、8 槽位交接、日志截断、密钥双扫、外来技能静态安检、成品体检及 `18-learn` 门禁一律通过 CLI 黑盒执行，禁读脚本源码手工模拟。
2. **显式假设、单问收敛与防空转**：动手前先亮关键假设，遇契约冲突即停下追问；模糊立项每次仅问 1 个最关键问题直至冻结 `MUST-XX`。`.ship/state.json` 仅由 `ship.py` 单写；连续 2 次同报错指纹触发 `watchdog`（`exit_code=2`）必须停顿换策略。
3. **零发现盲审与受控自我进化**：`12-audit` 独立盲审严禁为凑数编造假问题（0 发现 `PASS` 完全合法）。`18-learn` 必须走 `ship_learn_gate.py` 五步闭环，未经离线 `evals` 全绿与人类显式确认，严禁改写 `SKILL.md` 或核心规则；未经当次授权严禁 `git commit / push / release`。

## L0 状态机与工具链黑盒 CLI（`P` 为 `scripts/ship.py`，`S` 为 `../../scripts`）
```sh
# 1. 状态账本、可逆性路由、防空转看门狗与 8 槽位交接
python3 "$P" --help
python3 "$P" --root "$RUN_DIR" preflight --out evidence/01-intake.md
python3 "$P" --root "$RUN_DIR" init "项目目标" --mode feature --tier standard --reversibility reversible
python3 "$P" --root "$RUN_DIR" status
python3 "$P" --root "$RUN_DIR" handoff --target codex
python3 "$P" --root "$RUN_DIR" watchdog build --log /tmp/build.log
python3 "$P" --root "$RUN_DIR" done intake evidence/01-intake.md "完成环境探针与边界核定" --model "主力模型" --effort M
python3 "$P" --root "$RUN_DIR" rehash scope --reason "修正表格排版空白，MUST条目未变"
python3 "$P" --root "$RUN_DIR" reopen scope "新增 MUST-03 离线导入要求"

# 2. 配套 L0 专职工具与 18-learn 进化门禁（按需黑盒调用 --help）
python3 "$S/ship_log_trim.py" --help
python3 "$S/ship_secrets_scan.py" --help
python3 "$S/ship_dmg_verify.py" --help
python3 "$S/ship_learn_gate.py" --help
python3 "$S/verify_install.py" --help
```
