# SHIP · AI Software Development & Delivery System

English | [简体中文](README.zh-CN.md)

**SHIP core 1.0.0** takes a software project from a plain-language brief to a verified release. Agree on acceptance criteria, give agents a bounded task, then review the diff, test results and evidence before you ship.

The optional **[jewelry-rd 2.0.0](domain-packs/jewelry-rd/entry/L0.md)** pack has its own version and workflow. It covers jewelry development, retail and launch materials. You can use SHIP for software projects without enabling its jewelry entry points.

## Quick start

**In a web chat**, paste [Cloud Commander](commander/COMMANDER.md) into ChatGPT, Gemini or Claude. Try “Help me build an offline PNG compressor. Ask one question at a time and keep the originals.” Choose a plan, copy the task card to a local agent and bring back its report for review.

**On your machine**, choose Antigravity, Codex or both. Back up existing installations and hooks before upgrading. For a first install, run the following commands.

```sh
git clone https://github.com/calcas1990/SHIP.git
cd SHIP
python3 install.py --host all
```

Replace `all` with `antigravity` or `codex` for one host. Add `--dry-run` to preview changes. Both editions include a researcher, builder and auditor, plus session and tool hooks. Codex merges SHIP hooks with existing entries. See also [Claude Code](integrations/claude-code/README.md) and [Gemini CLI and other skill hosts](integrations/open-skill/README.md).

## Choose a software workflow

Describe the outcome to `$ship`. It selects a tier based on scope and risk. You can also call any of the [18 stages](skill-library/README.md) directly, for example `$ship audit` to review a diff against agreed checks.

| Tier | Example request | What SHIP does |
|---|---|---|
| Fast | Align the export button in Settings. | Makes a reversible change in one or two files and runs a focused check. |
| Standard | Add CSV export without changing existing reports. | Defines regression checks and requires an independent read-only audit. |
| Deep | Build a CSV-to-SQLite CLI from scratch. | Isolates prototypes, builds and tests the tool, then prepares a clean release snapshot. |

Schema changes, permission changes, data deletion and publishing trigger escalation and independent review. Publishing requires explicit authorization.

- **Protect other projects.** Start with [local-profile.example.json](local-profile.example.json). Set `protectedExternalDirs` in `.ship-local-profile.json`. The guard recognizes the active workspace and blocks writes to other protected projects.
- **Resume or switch hosts.** With hooks enabled, “Continue SHIP” resumes from `.ship/PROGRESS.md`. For a handoff, run `python3 skills/ship/scripts/ship.py --root . handoff --target codex` from a checkout with project state. The packet carries scope, evidence and test commands in at most 1,536 bytes.
- **Break retry loops.** Two consecutive failures with the same signature trip the watchdog. Change the approach before retrying.
- **Build for macOS.** The optional [macOS Swift pack](domain-packs/macos-swift/README.md) includes guidance for native apps and a read-only DMG check.

In the 1.0.0 synthetic benchmark, Fast, Standard and Deep took 0.69 s, 1.85 s and 24.79 s respectively. All 12 negative checks blocked as expected. These timings measure the local test scenarios.

## Jewelry R&D · jewelry-rd 2.0.0

### Start with the deliverable

[Gate 0](domain-packs/jewelry-rd/scripts/v2/router.py) distinguishes three project types — a new collection, store-wide assortment and display, or a first store’s visual and spatial identity (VI/SI). **L0** checks the object, audience, intended use and exclusions. Requesting a single image leaves copywriting and other dependencies out of scope unless separately approved.

To preview routing, save `{"task":"D04"}` as a new `job.json` in the pack directory. From that directory, run `python3 -I -B scripts/jewelry_v2.py route job.json`. A route grants no production or distribution rights.

The **8 entry points** comprise L0 and seven groups. Start with one of [60 cards](domain-packs/jewelry-rd/cards) at L1. A matching risk brings in the L2 procedure and L3 rework guidance from a library of **596 unique counterexamples**.

| Group | What to ask for |
|---|---|
| [A · Market and risk](domain-packs/jewelry-rd/entry/A.md) | Market samples, buying decisions, patent and quote evidence |
| [B · Merchandising](domain-packs/jewelry-rd/entry/B.md) | Product positioning, assortment roles, costs and contribution |
| [C · Design language](domain-packs/jewelry-rd/entry/C.md) | Motifs, proportions, finishes and sample approval criteria |
| [D · Engineering](domain-packs/jewelry-rd/entry/D.md) | Design drawings, model checks, prototypes and sample revisions |
| [E · Packaging and display](domain-packs/jewelry-rd/entry/E.md) | Fit checks, supports, counters and window displays |
| [F · Imagery](domain-packs/jewelry-rd/entry/F.md) | Still life, on-body shots, retail visuals and films |
| [G · Marketing and sales](domain-packs/jewelry-rd/entry/G.md) | Claim checks, channel copy, sales scripts and proposals |

### Seven L3 specialties

These numbers identify technical standards across groups. They are independent of report numbers. See the [visual guide](domain-packs/jewelry-rd/references/v2/visual.md) and [production guide](domain-packs/jewelry-rd/references/v2/production.md).

| Specialty | Task | What gets checked |
|---|---|---|
| 01 · Store VI/SI | `storeVI` | A 54-shot plan, including a 10-shot first-store set |
| 02 · Lighting and styling | `studio`, `swatch` | Camera angle, material response, styling and scale |
| 03 · Gold fabrication | `craft03` | Process sequence, wall thickness, weight and batch loss |
| 04 · CAD model audit | `cad04` | Part geometry, STL files and measurements against tolerances |
| 05 · Design aesthetics | `design05` | Form, color balance and independent sketch reviews |
| 06 · Go-to-market | `gtm06` | Channel fit, claims and incremental orders against a control |
| 07 · Poster layout | `layout07` | Type, grid, cropping and whitespace |

### XDeck across all six reports

[XDeck](domain-packs/jewelry-rd/skills/07-deck-composer/SKILL.md) produces seven files. Report **06** has a **15–25-page brief** and a **full edition covering nine chapters and A–G**. Both use the same frozen facts, SKU order, approved image slots and native charts. Each needs its own preview lock, QA and independent sign-off. External use requires a separate rights check. The external brief excludes margins and cost charts.

**XDECK-01** tracks each image slot and owner from draft to final. `backfill` reconciles slots with source objects. Missing, low-resolution, unauthorized or unplaced images go back to the contributor. Renew all five locks, rebuild and repeat L1, L2 and delivery checks. A changed image, revised fact or revoked permission invalidates both editions of 06. Clear the issue and sign both again.

### Who can change the record?

The pack defines the procedures. Four roles exchange only the details needed for each task. **Only the coordinator writes the authoritative record.** Visual, modeling and promotion specialists return proposed changes and evidence for the same revision. Include the task, revision, allowed actions, signed values and units, evidence paths and hashes, exclusions, target slot and where to send failures (40 lines and 1,536 bytes maximum).

[Governance](domain-packs/jewelry-rd/references/v2/truth.schema.json) pairs `owner_light` with `principal` and `enterprise_compliance` with `enterprise`. A failed check cannot be cleared by switching to a lighter policy. Calculations still need independent approval.

## Install the pack or roll back

Before changing either host, save a verified backup of the existing pack, entry points, role configuration and hooks. Record which files were absent. From the repository root, install SHIP and all eight jewelry entries on both hosts in one step.

```sh
python3 install.py --host all --install-pack-entry jewelry-rd --lang zh
```

Run `python3 -B scripts/verify_install.py` to check the distribution. Run the core evaluations separately with `python3 -B evals/run_evals.py`. For a trial installation, add `--home` followed by a new, empty directory to the installer command.

To roll back, pause both hosts and compare current and backup hashes with your records. Stop on a mismatch. After approval, restore the matching set together, remove only confirmed additions and verify both hosts before resuming. `python3 install.py --host all --uninstall` removes core components but leaves jewelry entries behind.

[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Changelog](CHANGELOG.md)
