## SHIP V1.0 研发工作流约定（Gemini CLI / 通用宿主 `GEMINI.md` 片段）

- 处理多步骤功能开发、缺陷修复或发版封板任务时，按需加载 `ship` 技能（`SKILL.md`），遵循 `Fast / Standard / Deep` 三档路由与可逆性升档判据。
- 所有状态推进、8 槽位跨模型交接包、长日志截断与外发前敏感信息双扫优先通过 SHIP L0 Python 标准库脚本（`--help`）黑盒执行。
