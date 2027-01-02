# SHIP · AI Software Development & Delivery System

English | [简体中文](README.zh-CN.md)

**SHIP v2.0.0** ships a language- and platform-agnostic software engineering core (**core 1.1.0**) alongside independent optional domain packs (**macos-swift 1.0.0**, **jewelry-rd 2.0.0**). Agree on acceptance criteria, run bounded tasks in single-agent or multi-agent mode, protect parallel local sessions with Project Lock, and verify diffs, test results and hashes before shipping.

## Component Version Matrix (`release-manifest.json`)

| Component | Version | Scope & Highlights |
|---|---|---|
| **SHIP Release Tag** | `v2.0.0` | Unified open-source distribution backed by `release-manifest.json` + full-tree SHA-256 |
| **SHIP Core (`skills/ship` + `scripts/`)** | `1.1.0` | 18-stage workflow, `--target generic`, single-agent honest audit degradation, `ship_policy.py` Fail-Closed loader, `ship_lock.py` cooperative Project Lock |
| **Installer & Verifier (`install.py`, `verify_install.py`)** | `1.1.0` | Manifest-driven atomic upgrade with pre-upgrade backup, auto-rollback, mixed-version detection and safe precise uninstall |
| **Domain Pack `macos-swift`** | `1.0.0` | Optional Apple native desktop guide & read-only `ship_dmg_verify.py` (zero personal skill lock-in) |
| **Domain Pack `jewelry-rd`** | `2.0.0` | Optional physical jewelry R&D pipeline (8 entrypoints, 60 cards, 596 counterexamples, `mono` default XDeck, `standards-registry.json`, universal roles `roles.json`, `truth.schema.json 2.1`) |

## Quick Start

**In a web chat**, paste [Cloud Commander](commander/COMMANDER.md) into any frontier web chat. Ask for one question at a time, lock the acceptance checklist, copy the dispatch card to a local coding agent and review its real test output.

**On your machine**, install Antigravity, Codex or both using the transactional installer (automatic pre-upgrade backup + post-install SHA-256 verification + auto-rollback on failure):

```sh
git clone https://github.com/calcas1990/SHIP.git
cd SHIP
python3 install.py --host all
```

Replace `all` with `antigravity` or `codex` for one host, or add `--dry-run` to preview. Codex safely merges SHIP hooks while preserving existing user hooks. See also [Claude Code](integrations/claude-code/README.md) and [Open `SKILL.md` / Gemini CLI](integrations/open-skill/README.md).

## Software Delivery Workflow (Core 1.1.0)

Describe the outcome to `$ship`. It routes by scope and reversibility, and works seamlessly in **single-agent mode** (no orchestrator or multi-bot setup required) or optional native subagent mode. You can also invoke any of the [18 stages](skill-library/README.md) directly.

| Tier | Example request | What SHIP does |
|---|---|---|
| Fast | Align the export button in Settings. | Reversible 1–2 file fix with focused verification. |
| Standard | Add CSV export without changing existing reports. | Locks `MUST-` checks, enforces `12-audit` (`Audit-Mode: self-check-only` honestly flagged when single-session; independent blind audit when multi-session). |
| Deep | Build a CSV-to-SQLite CLI from scratch. | Runs Phase 0 build-vs-buy check, `/tmp` prototypes, full verification and clean release snapshot. |

Schema changes, permission changes, data deletion and publishing trigger automatic escalation and **hard-block `Audit-Mode: self-check-only`**, requiring an independent clean-session or human blind audit. Publishing always requires explicit authorization.

- **Fail-Closed privacy & workspace guard (`ship_policy.py`)**: Copy [local-profile.example.json](local-profile.example.json) (schema `1.1.0`, backwards compatible with `1.0.0`) to `~/.config/ship/ship-local-profile.json` or `.ship-local-profile.json`. Missing explicit profiles or corrupt JSON fail closed; logs emit only redacted rule IDs (`PRIV_DIR_#01`, `PRIV_KW_#01`).
- **Cooperative Project Lock (`ship_lock.py`)**: Protects concurrent local sessions across repositories, Git worktrees, Monorepo `--scope` subpaths, symlinks and pending directories (`status`, `list`, `acquire`, `heartbeat`, `release`, `handoff`, `recover`). Smart default mode hard-blocks concurrent writes when another session holds an active write lock or pending handoff, hard-fences revoked tokens (`[RULE_LOCK_FENCED]`), keeps read-only work unblocked, and supports `lockPolicy: "enforce"` for strict acquire-before-write. Runtime state stays isolated in `~/.local/state/ship/` and `/tmp/ship-work/`. *(Single-host cooperative boundary: does not intercept unhooked external GUI writes and is not a cross-machine cloud-sync lock.)*
- **Cross-session handoffs**: Run `python3 skills/ship/scripts/ship.py --root . handoff --target generic` to emit a `<1.5 KB` 8-slot handoff packet (also supports `codex`, `claude`, `chatgpt`, `antigravity`).
- **Break retry loops**: Two consecutive identical error signatures trip the watchdog (`exit 2`); switch strategy before retrying.
- **Optional macOS pack**: See [macOS Swift pack](domain-packs/macos-swift/README.md) for native desktop guidance and `ship_dmg_verify.py`.

## Jewelry R&D · `jewelry-rd 2.0.0`

### Deliverable-First Routing & Universal Roles

[Gate 0](domain-packs/jewelry-rd/scripts/v2/router.py) unifies three project modes — new collection R&D, store-wide assortment/display, and first-store VI/SI — behind **8 entry points** ([L0](domain-packs/jewelry-rd/entry/L0.md) + [A–G](domain-packs/jewelry-rd/entry/A.md)), **[60 work cards](domain-packs/jewelry-rd/cards)** and **596 unique counterexamples**.

Role authority is defined solely in [roles.json](domain-packs/jewelry-rd/references/v2/roles.json) (`coordinator`, `visual`, `modeling`, `promotion`) and [truth.schema.json](domain-packs/jewelry-rd/references/v2/truth.schema.json) (`2.1`, writer `coordinator`). Only `coordinator` writes authoritative records. Legacy v2.0 project records can be migrated explicitly via `python3 -B scripts/jewelry_v2.py migrate-roles` (or read-only checked with `--compat-legacy-roles` using local private `roleAliases`).

### Authoritative Standards, Editorial Mono XDeck & Media Gates

- **Single-source industry standards**: [standards-registry.json](domain-packs/jewelry-rd/references/standards-registry.json) tracks 22+ jewelry standards and 3 certification bodies (GIA / IGI / NGTC) with verified effective dates and transition cutoffs (e.g., `GB 28480-2026` effective `2027-04-01` without fabricated post-effective stock grace periods; `GB 11887-2026` effective `2027-11-01` with legacy compliant stock sell-through until `2028-11-01`).
- **Default monochrome editorial XDeck (`tokens.json 1.0.0 / stable`)**: Decks 01–06 default to pure black-and-white `mono` (`ivory`, `obsidian`, `gallery` explicitly selectable; brand VI colors never override slide canvas). Font profiles (`D`, `D-macOS`, `D-Windows`) come solely from `tokens.json`; `--check-fonts` blocks missing fonts rather than silently substituting.
- **Fusion & audio gates**: Wearing, still-life, display and packaging visuals require photographic AI fused 1:1 with same-revision 3D anchors (`photo-ai-3d`); final product/commercial videos require licensed BGM + synchronized Foley audio (silent output restricted to `--intermediate`).
- See the [visual guide](domain-packs/jewelry-rd/references/v2/visual.md) and [production guide](domain-packs/jewelry-rd/references/v2/production.md).

## Install, Verify, Upgrade & Safe Uninstall

Install SHIP core + all 8 `jewelry-rd` entrypoints on both hosts:

```sh
python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
```

Verify the bundle or live host installation (full SHA-256, entrypoints, hooks, 0 broken links, mixed-version detection):

```sh
python3 -B scripts/verify_install.py --bundle .
python3 -B scripts/verify_install.py --installed --host all --bundle .
python3 -B evals/run_evals.py
```

Uninstall cleanly (removes only SHIP-managed assets and entrypoints; preserves custom user skills, custom agents, non-SHIP hooks and private profiles; add `--keep-pack-entries` to keep domain-pack entry cards):

```sh
python3 install.py --host all --uninstall
```

[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Changelog](CHANGELOG.md)
