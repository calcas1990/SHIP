# SHIP V1.0 · 开放 `SKILL.md` 通用宿主接入指南（兼容 Gemini CLI 等）

SHIP `1.0.0` 导出的 `skills/ship/` 目录严格遵循开放 Agent Skills（`SKILL.md`）规范：
- 顶层 `SKILL.md` 具备标准 YAML Frontmatter（`name: ship` 与目录名严格一致，含精炼触发 `description`）；
- 采用渐进式按需披露（Progressive Disclosure）：仅在需要时按相对路径读取 `references/*.md` 或通过 `--help` 黑盒执行 `scripts/ship.py`；
- 100% 基于 Python 3 标准库，**零第三方 Python 依赖包、零外部网络遥测**。

## 1. Gemini CLI 接入步骤

```sh
# 方式 A：工作区级技能挂载
mkdir -p .gemini/skills
cp -R /path/to/ship-1.0.0/skills/ship .gemini/skills/ship

# 方式 B：用户全局技能挂载
mkdir -p ~/.gemini/skills
cp -R /path/to/ship-1.0.0/skills/ship ~/.gemini/skills/ship
```

如需在 `GEMINI.md` 中声明工作流默认偏好，可按需粘贴 [GEMINI.snippet.md](GEMINI.snippet.md)。

## 2. 其他支持开放 `SKILL.md` 标准的 Agent 宿主

1. 将导出包内的 `skills/ship/` 目录复制或软链至宿主的技能发现目录（确保文件夹名称保持为 `ship`）；
2. 若需完整使用 L0 配套安全与质量工具（`ship_log_trim.py`、`ship_secrets_scan.py`、`ship_dmg_verify.py`、`ship_learn_gate.py`）与可选领域扩展包（`domain-packs/macos-swift/`），保留整份导出包目录并通过 `--help` 黑盒调用对应脚本即可。
3. 宿主兼容元数据详见 [manifest.json](manifest.json)。
