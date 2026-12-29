# SHIP V1.0 · 经验证研发经验知识库（Knowledge-Base 总索引）

本目录按 12 个正交工程主题沉淀经真实项目验证、100% 开源级去私化的可复用研发经验。**严禁手工编造未经验证的虚假案例，严禁绕过 `18-learn` 验证门禁直接写入。**

## 一、12 类经验库分类索引

| 分类目录 | 收录主题边界 | 关联 SHIP 阶段 | 已晋级条目数 |
|---|---|---|---|
| [01-Product-Research](01-Product-Research/README.md) | 痛点收敛、竞品三分法验真、单问澄清与 `MUST-` 契约冻结 | `01-intake` `02-research` `03-scope` | `0` |
| [02-Brand-Design](02-Brand-Design/README.md) | 命名排重、矢量字标与多尺寸应用图标母版只读保护 | `04-name` `05-brand` | `0` |
| [03-UI-UX](03-UI-UX/README.md) | 状态闭环原型、材质多档降级、无障碍适配与视觉防回退锁死 | `06-ux` `11-polish` | `0` |
| [04-Architecture](04-Architecture/README.md) | 模块边界、高危系统能力 `/tmp` 离线 PoC 探针与数据迁移回退 | `07-architecture` | `0` |
| [05-Components](05-Components/README.md) | 跨项目可复用无状态组件、协议封装与最小接口契约 | `08-plan` `09-build` | `0` |
| [06-Debugging](06-Debugging/README.md) | 最小复现构造、并发/内存/权限疑难根因定位与回归测试防复发 | `10-debug` | `0` |
| [07-Testing](07-Testing/README.md) | `/tmp` 隔离测试夹具、合成数据构造与发布候选验收矩阵 | `09-build` `13-verify` | `0` |
| [08-Delivery](08-Delivery/README.md) | 纯净目标架构、零本地硬链、路径前缀脱敏、无损封装与双摘要封板 | `14-package` `15-seal` `17-clean` | `0` |
| [09-AI-Orchestration](09-AI-Orchestration/README.md) | 主会话与子代理切换阈值、8 槽位交接包与独立只读盲审纪律 | 全阶段调度、`12-audit` | `0` |
| [10-Cost-Optimization](10-Cost-Optimization/README.md) | 推理档位分级、长日志首错截断、防空转看门狗与技能体积控制 | 全阶段成本治理 | `0` |
| [11-Open-Source](11-Open-Source/README.md) | 上游许可证传染性排查、单向白名单快照与 `gitleaks` 双扫脱敏 | `02-research` `16-publish` | `0` |
| [12-Decisions](12-Decisions/README.md) | 关键架构取舍（ADR）、不可逆升档判据与技术栈选型复盘 | `03-scope` `07-architecture` `15-seal` | `0` |

## 二、准入与回滚硬性治理规范

1. **统一单条模板**：所有候选条目均须遵循 [标准单条记录模板](_TEMPLATE.md) 的元数据与四段式结构，归入唯一主分类，不跨目录重复抄录。
2. **开源级去私化红线**：严禁包含任何明文 API Key/Token/私钥、私有代理订阅链接、宿主机个人主目录绝对路径、系统用户名或未公开私人项目名称。
3. **五步受控门禁（`ship_learn_gate.py`）**：
```sh
python3 scripts/ship_learn_gate.py --help
# record -> validate -> eval (离线回归全绿) -> promote (必须传入人类显式确认) -> rollback (一键无损回滚)
```
