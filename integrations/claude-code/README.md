# SHIP V1.0 · Claude Code 宿主接入指南

本目录提供 SHIP `1.0.0` 在 Anthropic Claude Code 中的技能（`.claude/skills/`）、独立子代理（`.claude/agents/`）及可选安全钩子配置模板。

## 1. 挂载方式（导出的 `ship` 1.0.0 开源包）

```sh
# 在目标业务工程根目录（或全局 ~/.claude/）挂载技能与 3 个专职子代理：
mkdir -p .claude/skills .claude/agents
cp -R /path/to/ship-1.0.0/skills/ship .claude/skills/ship
cp /path/to/ship-1.0.0/integrations/claude-code/agents/ship-*.md .claude/agents/
```

> 若希望保留 `ship.py` 与 `scripts/` 的相对路径直接联动，也可直接软链或将 `scripts/`、`domain-packs/` 置于同一工具目录并通过环境变量引用。

## 2. 配套文件

- [agents/ship-auditor.md](agents/ship-auditor.md)：只读独立盲审子代理（工具集限制为 `Read, Grep, Glob, Bash`，遵循零发现 `PASS` 合法纪律）。
- [agents/ship-builder.md](agents/ship-builder.md)：`/tmp` 高危边界探针与白名单隔离构建子代理。
- [agents/ship-researcher.md](agents/ship-researcher.md)：竞品/开源三分法调研与传染性许可证排查子代理。
- [CLAUDE.snippet.md](CLAUDE.snippet.md)：可追加到 `CLAUDE.md` 的极简总控约定。
- [settings.example.json](settings.example.json) 与 [manifest.json](manifest.json)：可选配置示例与安装校验清单。
