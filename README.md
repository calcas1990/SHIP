# SHIP `1.0.0` — AI Software Development & Delivery System

English | [简体中文](README.zh-CN.md)

**SHIP `1.0.0`** turns AI coding agents into a disciplined software delivery team: plain-language guided decisions when you just want things built, and zero-token deterministic safety gates when you care about diffs, exit codes, and clean releases.

---

## 30-Second Quick Start (Pick Your Way)

| Way | Best For | Open / Install |
|---|---|---|
| **1. Cloud Commander (Zero Install)** | Non-coders & "dual-brain" planning in **Gemini / ChatGPT / Claude** web chat | Open [`commander/COMMANDER.md`](commander/COMMANDER.md) → paste into chat or save as a Gem / Project |
| **2. Antigravity Native Full Edition** | Full plugin with 3 subagents, lifecycle hooks & `cwd`-aware guard | `git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host antigravity` |
| **3. Codex Native Full Edition** | Native Codex skill + 3 `.toml` subagents + safe `hooks.json` merge | `git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host codex` |

**Install both Antigravity + Codex in one command** (never overwrites existing Codex hooks or your `local-profile.json`):

```sh
git clone https://github.com/calcas1990/SHIP.git && cd SHIP && python3 install.py --host all
```

**Or just tell your AI to install it in one sentence:**

> `Clone https://github.com/calcas1990/SHIP.git into /tmp/SHIP, run python3 install.py --host all (preserving my existing Codex hooks), verify the install, then clean up /tmp/SHIP.`

Other hosts? See [`integrations/claude-code`](integrations/claude-code/README.md) (Claude Code) and [`integrations/open-skill`](integrations/open-skill/README.md) (Gemini CLI / open `SKILL.md` agents).

---

## 7 Real-World Playbooks (Copy-Paste Prompts)

### 1. Non-Coder "Dual-Brain" Mode (Build From Scratch)
Paste [`commander/COMMANDER.md`](commander/COMMANDER.md) into a web AI chat and say:

> `I want to build a tiny desktop app that compresses dragged PNGs offline. Guide me in plain language.`

What you get back (4-stop bar + **1 recommended choice** + copyable local task card):

```text
Stop 1: Define Goal -> Stop 2: Lock Plan -> Stop 3: Build Locally -> Stop 4: Verify & Ship

Got it! You want an offline drag-and-drop PNG compressor (no uploads, simple window).
Quick question before we lock the plan:
1. (Recommended) Replace nothing by default — save compressed files next to the originals as "-min.png"
2. Overwrite the original PNGs after confirmation

[Copy-Paste Task Card] -> paste straight into Antigravity or Codex, then bring its report back here!
```

### 2. One-Sentence Full Build (Deep Tier — Auto-Routed)
> `Use $ship to build a local CSV-to-SQLite budget CLI from scratch. Clarify one question at a time, lock acceptance checks, isolate builds in /tmp, and run an independent blind review before finishing.`

### 3. Quick Local Fix or UI Tweak (Fast Tier — Saves Tokens)
> `Use $ship to fix the misaligned export button in Settings. Keep changes reversible in 1-2 files and verify with a targeted test.`

### 4. Add a Feature Without Breaking Old UI (Standard Tier + Blind Audit)
> `Use $ship to add CSV export to the reports page. Keep existing screens untouched, add regression tests, and run an independent read-only audit before reporting done.`

### 5. Multi-AI Relay (Antigravity ↔ Codex With `< 1.5 KB` Handoff)
When switching tools mid-project, generate a compact 8-slot handoff packet instead of pasting chat history:

```sh
python3 skills/ship/scripts/ship.py --root . handoff --target codex
```

Paste that short block into the other tool — it carries role, diff state, evidence digests, writable paths, iron laws, acceptance IDs, test commands, and retry limits.

### 6. Use Any of the 18 Stage Skills Standalone
Browse [`skill-library/README.md`](skill-library/README.md) and invoke a single stage directly:
- **Competitor & license check**: `$ship research Check the top 3 open-source markdown exporters and compare licenses.`
- **Independent blind audit**: `$ship audit Review the current diff strictly against our agreed acceptance list.`
- **UI polish**: `$ship polish Refine spacing and empty states without altering existing business logic.`
- **Clean release prep**: `$ship publish Prepare a clean /tmp snapshot and run secret scans before pushing.`

### 7. Long Chat, Stuck Error, or Back Tomorrow?
- **Resume instantly**: Start a fresh chat and type `Continue SHIP` — hooks inject `.ship/PROGRESS.md` automatically (exact step, evidence digest, next action).
- **Stop-loss watchdog**: Two consecutive identical error signatures trip `watchdog` (`exit_code=2`), halting token-burning loops until you switch strategy.

---

## Architecture & Configuration

### Edition Comparison

| Capability | Antigravity Full (`editions/antigravity/`) | Codex Full (`editions/codex/`) | Cloud Commander (`commander/`) |
|---|---|---|---|
| **Setup** | `install.py --host antigravity` | `install.py --host codex` | Paste/upload in web chat |
| **Plugin Manifest** | Root `plugin.json` + `.agents/` | `.codex-plugin/plugin.json` + `marketplace.json` | None required |
| **Subagents (3 orthogonal roles)** | `agents/ship-{auditor,researcher,builder}.md` | `agents/ship-{auditor,researcher,builder}.toml` | Guided manual switch |
| **Lifecycle Guard Hooks** | `hooks.json` (`SessionStart`/`PreToolUse`/`Stop`) | `hooks/hooks.json` (`${PLUGIN_ROOT}`, `--host codex`) | Owner audit checklist |
| **Plain-language auto-routing** | Yes (zero CLI flags required) | Yes (zero CLI flags required) | Yes (default) |
| **Local L0 stdlib scripts** | Yes (`scripts/*.py`) | Yes (`scripts/*.py`) | Via local AI tool |

### Three-Tier Routing & One-Way-Door Escalation
- **`Fast` (3 stages)**: Reversible 1–2 file tweaks (`intake -> build|debug|polish -> verify`). Blocks `new` and `release`.
- **`Standard` (7–10 stages)**: Multi-file features with one-question clarification and mandatory read-only blind audit (**0-findings `PASS` is explicitly valid**).
- **`Deep` (8–17 stages)**: Greenfield builds, `/tmp` PoC probes, packaging, sealing, and clean snapshot publishing.
- **Irreversible escalation**: `schema`, `permission`, `data-delete`, or `publish` automatically escalate tier and lock independent blind review.

### L0 Safety Guard & `local-profile.json` (`cwd` Auto-Allow)
Copy [`local-profile.example.json`](local-profile.example.json) to `.ship-local-profile.json` (gitignored) or a global profile (`~/.config/ship/ship-local-profile.json`). Put all your local projects into `protectedExternalDirs`: **`ship_guard.py` automatically allows whichever workspace matches the current `cwd`**, while continuing to hard-block writes to every other protected project directory.

In `--host codex` mode, `ship_guard.py` strictly speaks Codex's `PreToolUse` / `SessionStart` / `Stop` JSON schema (`permissionDecision: "deny"` + exit code `2`) and never emits unsupported `ask`/`force_ask` fields — lockfile edits emit a clear `systemMessage` warning by default (or deny if `envPreferences.codexLockfilePolicy` is `"deny"`).

### Optional Domain Extension Packs
The core (`skills/ship`) is 100% language- and platform-agnostic; domain packs stay decoupled and never trigger on unrelated tasks:
- **macOS Native Desktop ([`domain-packs/macos-swift`](domain-packs/macos-swift/README.md))**: Apple desktop engineering guide paired with read-only `scripts/ship_dmg_verify.py` (gracefully skips on non-macOS hosts).
- **[Jewelry R&D 2.0.0](domain-packs/jewelry-rd/entry/L0.md)** offers 8 entry points (L0 and A–G), 60 cards and 596 unique counterexamples. L3 covers store identity, imagery, craft, CAD, design, marketing and layout.
  Poster-style XDeck builds short and full editions from one source with separate approvals. The coordinator writes the record. Visual, modeling and promotion roles return revision-matched changes and evidence. For rollback, verify hashes and restore the previous pack, entries and roles together after approval. Enable the pack explicitly.
  ```sh
  python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
  ```

### Verified Benchmark Highlights (`1.0.0`)
- Synthetic end-to-end suite in isolated `/tmp`: **Fast `0.69s`** (3 steps), **Standard `1.85s`** (irreversible auto-escalation, 7 steps), **Deep `24.79s`** (17 steps incl. dual blind audits, DMG check, and `publish` Gitleaks dual-scan).
- Cross-AI handoff size across 17 snapshots: **`1,409–1,476 B`** (strictly `<= 1,536 B`).
- Deterministic safety gates: **`12/12`** negative blocks verified; **zero telemetry**, **zero third-party Python dependencies**, **zero paid API calls**.

### Quick Self-Check & Uninstall

```sh
python3 -B scripts/verify_install.py --simulate-dir /tmp/ship-install-check
python3 -B evals/run_evals.py
python3 install.py --host all --uninstall   # removes only SHIP files & SHIP hook entries
```

Licensed under the [MIT License](LICENSE). See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`CHANGELOG.md`](CHANGELOG.md).
