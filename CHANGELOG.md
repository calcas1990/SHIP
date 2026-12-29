# Changelog

All notable changes to **SHIP** are documented in this file.

## [1.0.0] - 2026-12-29

### Added
- **Language- & Platform-Agnostic Core (`skills/ship`)**: 18-stage progressive software delivery workflow (`01-intake` through `18-learn`) with compact anti-rationalization discipline, one-question-at-a-time scope clarification, surface-assumptions contract, and valid zero-findings (`PASS`) blind auditing.
- **3-Tier Complexity & Reversibility Router (`ship.py`)**: Explicit `fast`, `standard`, and `deep` routes, mode/tier conflict blocking, automatic tier escalation + mandatory blind audit for irreversible operations (`schema`, `permission`, `data-delete`, `publish`), `< 1.5 KB` 8-slot cross-AI `handoff` builder (`codex`, `claude`, `chatgpt`), `.ship/PROGRESS.md` cold-start projection, and Waste-Detector `watchdog`.
- **L0 Zero-Token Companion Toolchain (`scripts/`)**:
  - `ship_guard.py`: Config-driven lifecycle safety hooks (`SessionStart`, `PreToolUse`, `Stop`) driven by `local-profile.json`.
  - `ship_log_trim.py`: Multi-toolchain long log trimmer (`< 120` lines) & deterministic `Error-Signature` extractor.
  - `ship_secrets_scan.py`: One-way `/tmp` clean snapshot exporter, `gitleaks` dual history/worktree scanner (fail-closed in `publish` mode), regex credential/path fallback, and `--audit-skill` static security inspector.
  - `ship_learn_gate.py` & `evals/run_evals.py`: Human-gated 5-step `18-learn` self-evolution loop (`record -> validate -> eval -> promote -> rollback`) backed by offline deterministic contract evaluations and skill size budget gates (`sync_cards.py`).
  - `verify_install.py`: Multi-host manifest validator and `/tmp` sandboxed installation simulator.
- **Optional Domain Extension Pack (`domain-packs/macos-swift`)**: Decoupled Apple native desktop engineering guide (3-tier `liquid / frosted / solid` material degradation, `/tmp` high-risk system boundary probes, pure `arm64` zero-hardlink packaging) paired with read-only `ship_dmg_verify.py`.
- **Multi-Host Native Editions, Cloud Commander & One-Click Installer**:
  - `editions/antigravity/`: Full native Antigravity plugin bundle (`plugin.json`, `.agents/`, `agents/ship-{auditor,researcher,builder}.md`, `hooks.json`, `skills/ship/`, `scripts/`).
  - `editions/codex/`: Full native OpenAI Codex plugin bundle (`.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `agents/ship-{auditor,researcher,builder}.toml`, `hooks/hooks.json` using `${PLUGIN_ROOT}` and `ship_guard.py --host codex`, real-copied `skills/ship/` and `scripts/` — zero conflicting root `plugin.json`, zero symlinks).
  - `commander/`: Zero-install web commander prompts (`COMMANDER.md` & `COMMANDER.zh-CN.md`) for Gemini / ChatGPT / Claude web sessions with 4-stop plain-language guidance, single recommended-choice questions, copyable dispatch cards, and acceptance checklists.
  - `install.py`: Cross-host stdlib installer (`--host antigravity|codex|all`, `--dry-run`, `--uninstall`) featuring safe incremental `hooks.json` merging (preserves existing user hooks, idempotent re-runs) and automatic `verify_install.py` self-checks.
  - `ship_guard.py`: Automatic `cwd` allow-listing for `protectedExternalDirs` plus strict `--host codex` `PreToolUse` / `SessionStart` / `Stop` hook protocol adaptation (never emits unsupported `ask`/`force_ask` fields).
  - Natural-language auto-routing & plain-language adaptive output in `skills/ship/references/discipline.md`, plus full-scenario bilingual READMEs.
- **Additional Host Compatibility Guides (`integrations/`)**: Ready-to-use configurations for Claude Code (`.claude/agents/` & `CLAUDE.snippet.md`) and Open `SKILL.md` / Gemini CLI hosts.
