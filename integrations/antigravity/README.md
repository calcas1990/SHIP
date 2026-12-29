# SHIP 1.0.0 · Antigravity 原生插件与工作区接入指南

本开源包同时支持 Google Antigravity 的 **全局插件（Plugin Bundle）** 与 **工作区级（Workspace `.agents/`）** 两种零配置接入方式。

## 方式 A：作为 Antigravity 原生插件安装（推荐，跨项目复用）

```sh
mkdir -p ~/.gemini/config/plugins
cp -R /path/to/ship ~/.gemini/config/plugins/ship
```

包根目录已内置合法的 [`plugin.json`](../../plugin.json)、[`skills/ship/SKILL.md`](../../skills/ship/SKILL.md)、3 个正交子代理（`agents/ship-{auditor,builder,researcher}.md`）与 [`hooks.json`](../../hooks.json)。

## 方式 B：作为单项目工作区挂载（随业务代码库协同）

将 `.agents/`、`skills/` 与 `scripts/` 放入业务项目根目录，Antigravity 将通过 `.agents/skills.json` 与 `.agents/hooks.json` 自动加载技能与安全门禁。本机私有保护目录请复制 [`local-profile.example.json`](../../local-profile.example.json) 为 `.ship-local-profile.json`（已被 `.gitignore` 排除）。
