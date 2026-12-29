# SHIP V1.0 · Codex 宿主接入指南

本目录提供 SHIP `1.0.0` 在 OpenAI Codex CLI / Codex 应用中的标准技能接入配置。

## 1. 挂载方式（导出的 `ship` 1.0.0 开源包）

在导出的开源公开包（对外统一命名为 `ship`）中，主技能包位于 `skills/ship/`（内置 `agents/openai.yaml` 与 `SKILL.md`）：

- **全局安装（当前用户所有工程可用）**：
  ```sh
  mkdir -p ~/.codex/skills
  cp -R /path/to/ship-1.0.0/skills/ship ~/.codex/skills/ship
  ```
- **单工作区挂载（推荐与 `scripts/` L0 工具链同仓协同）**：
  将 `skills/ship` 与顶层 `scripts/`、`domain-packs/` 放入项目或固定工具目录，并在对话中使用 `$ship` 触发。

## 2. 配套文件

- [AGENTS.snippet.md](AGENTS.snippet.md)：可按需追加至工作区 `AGENTS.md` 或全局 `~/.codex/AGENTS.md` 的极简研发纪律片段。
- [manifest.json](manifest.json)：供安装校验器核验的 Codex 宿主兼容清单。
