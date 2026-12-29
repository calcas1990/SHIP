## SHIP V1.0 研发工作流约定（Codex 接入片段）

- 启动研发、修复或发版任务时，优先激活 `$ship` 技能，显式指定 `--tier {fast,standard,deep}` 与 `--reversibility {reversible,irreversible}`。
- 动手前显式列出关键假设；需求存在实质歧义时每次仅提出 1 个最关键问题收敛冻结 `MUST-XX`。
- 状态账本 `.ship/state.json` 仅通过 `ship.py` CLI 黑盒单写；构建缓存、长日志与探针一律放入 `/tmp`；未经当次明确授权禁止执行 `git commit / push / release`。
