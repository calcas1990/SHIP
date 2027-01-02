# Changelog

All notable changes to **SHIP** are documented in this file.

## [2.0.0] - 2027-01-02

Unified open-source release (**Tag `v2.0.0`**) governed by single-source `release-manifest.json`:
- **SHIP Core**: `1.1.0` | **Installer / Verifier**: `1.1.0` | **`macos-swift`**: `1.0.0` | **`jewelry-rd`**: `2.0.0` | **`truth.schema.json`**: `2.1` | **`local-profile` Schema**: `1.1.0` | **`tokens.json`**: `1.0.0 / stable`

### Core Governance, De-Privatization & Parallel Protection (`core 1.1.0`)
- **Unified Fail-Closed Policy & Frozen Archive SSOT (`scripts/ship_policy.py`)**: Replaced duplicated profile loaders across `ship_guard.py`, `ship_secrets_scan.py`, and `ship_learn_gate.py` with a strict 4-state Fail-Closed engine (`UNCONFIGURED_DEFAULT`, `LOADED_OK`, `LOAD_ERROR_EXPLICIT_MISSING`, `LOAD_ERROR_CORRUPT_OR_IO`), redacted rule IDs (`PRIV_DIR_#xx` / `PRIV_KW_#xx`), and path-segment + safe-keyword matching that eliminates English word false positives.
- **Cooperative Local Project Lock & Runtime Isolation (`scripts/ship_lock.py`)**: Added 7-command stdlib lock manager (`status`, `list`, `acquire`, `heartbeat`, `release`, `handoff`, `recover`) with `fcntl.flock` + `O_EXCL` atomic commits, 128-bit lease tokens, monotonic `fencing_epoch`, PID start-time probing, Git worktree shared-repo indexing, Monorepo `--scope` concurrency, smart default write protection + `[RULE_LOCK_FENCED]` hard-fencing, and runtime isolation under `~/.local/state/ship/` and `/tmp/ship-work/`.
- **Platform- & Host-Agnostic Execution (`ship.py`, `dispatch.md`, `ui-gate.md`, `routing.md`, `stages.txt`)**: Added `--target generic` default handoff mode, removed hardcoded vendor model names and host/chat platform lock-ins, made external design/audit skills strictly optional enhancements, and enforced honest single-agent `Audit-Mode: self-check-only` degradation (hard-blocked on irreversible operations).
- **Documentation Budget Compression**: Losslessly compressed core workflow docs and `visual.md` so every single skill/reference file and the aggregate core bundle stay `<= 85%` of budget without raising limits.
- **Transactional Multi-Host Installer & Verifier (`install.py 1.1.0`, `verify_install.py 1.1.0`)**: Replaced fixed version-string locks with `release-manifest.json` + SemVer + SHA-256 verification, pre-upgrade backups (`BACKUP-SHA256SUMS`), staged atomic replacement, deprecated entrypoint cleanup (preserving user-modified files), automatic rollback on failure, `--installed` mixed-version detection (`MIXED_VERSION_DETECTED`), and dual-verified precise uninstall (`--keep-pack-entries` supported).

### Jewelry R&D Pack Full 2.0.0 Consolidation (`jewelry-rd 2.0.0`)
- **Preserved all 74 post-2.0.0 field-hardening fixes**: Default pure monochrome editorial `mono` skin for decks 01–06 (explicit `ivory`/`obsidian`/`gallery` preserved, brand VI colors decoupled from slide canvas), `photo-ai-3d` 1:1 3D-anchor fusion gate, licensed BGM + synchronized Foley audio gate for video deliverables, unified 3-mode entry, 60 work cards and 596 unique counterexamples.
- **Single-Source Standards Registry (`references/standards-registry.json`)**: Consolidated 22+ national/industry/group/international standards and 3 certification bodies (GIA/IGI/NGTC), updated `v2/cards.py` to read from the registry and corrected `GB 28480-2026` transition semantics (`legacyStockSellUntil: null`, no fabricated post-effective stock grace period) while keeping `GB 11887-2026` legacy compliant stock cutoff at `2028-11-01`.
- **Single-Source Typography & Font Probing (`tokens.json 1.0.0 / stable`, `editorial.py`, `jewelry_pptx_build.py`)**: Aligned `defaultSet` to `"D"`, registered `D` / `D-macOS` / `D-Windows`, explicitly tagged unverified Office specs as `spec-only-unverified-in-office`, removed hardcoded font tuples in `editorial.py`, and added `--check-fonts` pre-render checks that block missing fonts instead of silently substituting.
- **Universal Role Governance (`references/v2/roles.json`, `truth.schema.json 2.1`)**: Removed all personal nicknames across schemas, code, 60 work cards, docs and public fixtures; standardized on `coordinator` / `visual` / `modeling` / `promotion` and added explicit `jewelry_v2.py migrate-roles` migration + local-profile-only `--compat-legacy-roles` read-only auditing.

## [1.0.0] - 2026-12-29

### Added
- **Language- & Platform-Agnostic Core (`skills/ship`)**: 18-stage progressive software delivery workflow (`01-intake` through `18-learn`) with compact anti-rationalization discipline, one-question-at-a-time scope clarification, surface-assumptions contract, and valid zero-findings (`PASS`) blind auditing.
- **3-Tier Complexity & Reversibility Router (`ship.py`)**: Explicit `fast`, `standard`, and `deep` routes, mode/tier conflict blocking, automatic tier escalation + mandatory blind audit for irreversible operations (`schema`, `permission`, `data-delete`, `publish`), `< 1.5 KB` 8-slot cross-AI `handoff` builder, `.ship/PROGRESS.md` cold-start projection, and Waste-Detector `watchdog`.
- **L0 Zero-Token Companion Toolchain (`scripts/`)**: `ship_guard.py`, `ship_log_trim.py`, `ship_secrets_scan.py`, `ship_learn_gate.py`, `sync_cards.py`, `verify_install.py`, and offline `evals/run_evals.py`.
- **Optional Domain Extension Packs**: Decoupled `domain-packs/macos-swift` (`1.0.0`, paired with `ship_dmg_verify.py`) and initial `domain-packs/jewelry-rd`.
- **Multi-Host Native Editions & Cloud Commander**: `editions/antigravity/`, `editions/codex/`, `commander/`, `install.py`, and `integrations/` for Claude Code & Open `SKILL.md`.
