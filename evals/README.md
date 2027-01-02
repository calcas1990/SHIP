# SHIP 1.1.0（开源发行 `v2.0.0`）· 极简本地离线回归评测集（Offline Evals）

本目录提供 **`0` 在线模型调用、`0` 付费 API 依赖、纯 Python 标准库驱动** 的确定性契约回归评测集，作为 `18-learn` 经验晋级、开源导出校验与技能补丁合入前的硬性门禁（Validation Gating）。

## 评测覆盖矩阵（10 大契约域 · 58 项确定性断言）

| 契约域 | 用例编号 | 数量 | 确定性回归检查内容 |
|---|---|---:|---|
| **路由与可逆性** | `EVAL-ROUTE-01..03` | 3 | `new/release + fast` 硬冲突阻断；可逆局部修改保 `fast` 3 步；不可逆操作自动升档并锁死盲审 |
| **证据与防绕过门禁** | `EVAL-GATE-01..03` | 3 | `03-scope` 禁未澄清项与缺 `MUST-`；`rehash` 禁篡改 `MUST-` 指标；不可逆任务拒收非盲审自评 |
| **跨 AI 交接包** | `EVAL-HANDOFF-01` | 1 | 多端 8 槽位完整、`MUST-` 双向关联且单包体积严格 `≤ 1536B` |
| **截断与看门狗** | `EVAL-TRIM-01`、`EVAL-WD-01` | 2 | 长报错日志截断 `< 120` 行并提取稳定报错指纹；同阶段连续 2 次同错触发看门狗（`exit_code=2`） |
| **安全与静态安检** | `EVAL-SEC-01..02` | 2 | 明文凭据/私有订阅/主目录路径拦截且打码；恶意第三方技能拦截，现役技能与领域包 `0` 风险通过 |
| **执行纪律与解耦** | `EVAL-DISC-01..02` | 2 | 反合理化表/单问澄清/显式亮假设/零发现合法盲审契约齐全；主内核 100% 语言与平台无关 |
| **SSOT 与体积预算** | `EVAL-BUDGET-01` | 1 | `sync_cards.py --check`（18 阶段卡、相对链接、镜像、开源洁净度与技能体积预算门禁）全绿 |
| **开源分发与事务安装** | `EVAL-OSS-01`、`EVAL-DIST-01` | 2 | 多宿主接入清单、`release-manifest.json` 版本矩阵与双宿主事务升级/回滚/卸载契约 |
| **治理策略、并发锁与通用模式** | `EVAL-POLICY-01`、`EVAL-LOCK-01`、`EVAL-GENERIC-01` | 3 | `ship_policy.py` 四态 Fail-Closed 与脱敏防误杀；`ship_lock.py` 并发互斥/交接/围栏；单智能体 `--target generic` 与不可逆禁自审 |
| **珠宝全链路领域包** | `EVAL-JWL-01..37`、`EVAL-JWL-STD-01`、`EVAL-JWL-ROLE-01` | 39 | 6 阶段与 7 柱生产/视觉/媒体锁/BOM/3D/PPT/图表反例闭合、国标单一权威源与日期边界、通用角色与字体单源 |

## 黑盒运行命令

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B evals/run_evals.py --help
PYTHONDONTWRITEBYTECODE=1 python3 -B evals/run_evals.py
PYTHONDONTWRITEBYTECODE=1 python3 -B evals/run_evals.py --json
```

所有动态运行态用例均在 `/tmp/ship-evals-*` 独立临时沙箱内执行并在退出时自动彻底清理，不触碰真实运行记录。
