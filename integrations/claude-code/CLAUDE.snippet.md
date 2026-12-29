## SHIP V1.0 研发工作流约定（Claude Code 接入片段）

- 研发任务按 `Fast`（3 步可逆快修）、`Standard`（7 步常规迭代 + 独立盲审）、`Deep`（新立项 / 不可逆变更 / 封板交付）三档路由推进。
- `12-audit` 阶段委派 `.claude/agents/ship-auditor.md` 在全新独立上下文只读盲审（禁读自评，`MUST-XX` 全达标且无真实缺陷时输出 `PASS` 0 发现完全合法）。
- 状态账本由 `ship.py` 单写，编译测试缓存全入 `/tmp`，未经明确授权禁止 `git commit / push / release`。
