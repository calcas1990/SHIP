# SHIP V1.0· 极简本地离线回归评测集（Offline Evals）

本目录提供 **`0` 在线模型调用、`0` 付费 API 依赖、纯 Python 标准库驱动** 的确定性契约回归评测集，作为 `18-learn` 经验晋级与技能补丁合入前的硬性门禁（Validation Gating）。

## 评测覆盖矩阵（7 大契约域 · 14 项核心断言）

| 契约域 | 用例编号 | 确定性回归检查内容 |
|---|---|---|
| **路由与可逆性** | `EVAL-ROUTE-01..03` | `new/release + fast` 硬冲突阻断；可逆局部修改保 `fast` 3 步；不可逆操作自动升档并锁死盲审 |
| **证据与防绕过门禁** | `EVAL-GATE-01..03` | `03-scope` 禁未澄清项与缺 `MUST-`；`rehash` 禁篡改 `MUST-` 指标；不可逆任务拒收非盲审自评 |
| **跨 AI 交接包** | `EVAL-HANDOFF-01` | `codex / claude / chatgpt` 三端 8 槽位完整、`MUST-` 双向关联且单包体积严格 `≤ 1536B` |
| **截断与看门狗** | `EVAL-TRIM-01`、`EVAL-WD-01` | 长报错日志截断 `< 120` 行并提取稳定报错指纹；同阶段连续 2 次同错触发看门狗（`exit_code=2`） |
| **安全与静态安检** | `EVAL-SEC-01..02` | 明文凭据/私有订阅/主目录路径拦截且打码；恶意第三方技能拦截，现役技能与领域包 `0` 风险通过 |
| **执行纪律与解耦** | `EVAL-DISC-01..02` | 反合理化表/单问澄清/显式亮假设/零发现合法盲审契约齐全；`ship` 主内核 100% 语言与平台无关 |
| **SSOT 与体积预算** | `EVAL-BUDGET-01` | `sync_cards.py --check`（18 阶段卡、相对链接、镜像、开源洁净度与技能体积预算门禁）全绿 |

## 黑盒运行命令

```sh
python3 -B evals/run_evals.py --help
python3 -B evals/run_evals.py
python3 -B evals/run_evals.py --json
```

所有动态运行态用例均在 `/tmp/ship-evals-*` 独立临时沙箱内执行并在退出时自动彻底清理，不触碰真实运行记录。
