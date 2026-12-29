# Third-Party Notices & Open-Source Reference Boundaries (SHIP `1.0.0`)

## 1. Zero Restricted Code Bundling Statement

1. **100% Original Python 3 Standard Library Implementation**: All scripts (`ship.py`, `ship_guard.py`, `sync_cards.py`, `ship_secrets_scan.py`, `ship_log_trim.py`, `ship_dmg_verify.py`, `ship_learn_gate.py`, `verify_install.py`, and `evals/run_evals.py`), workflow documents, optional domain packs, and multi-host manifests in **SHIP `1.0.0`** are original lightweight implementations built exclusively on the Python 3 standard library. **No third-party source code is copied, ported, or bundled.**
2. **Process-Level Loose Coupling for Optional System Tools**: External command-line utilities (such as `gitleaks` or platform codesigning tools) are invoked purely via standard OS subprocesses when independently installed by the user on the host machine. No third-party binaries are distributed with this package.

## 2. Conceptual Inspirations, Research Benchmarks & Optional External Tools

| Project / Paper | Upstream URL | Upstream License | Boundary in SHIP `1.0.0` |
|---|---|---|---|
| **obra/superpowers** | https://github.com/obra/superpowers | MIT License | **Workflow inspiration only**: Atomic task writable whitelists, `/tmp` isolated worktrees, progress view projection, and verification-before-completion discipline. Zero upstream prompt or code reuse. |
| **GitHub Spec Kit** | https://github.com/github/spec-kit | MIT License | **Specification freezing inspiration only**: Verifiable `MUST-ID` acceptance contracts and `[NEEDS CLARIFICATION]` blockers in `03-scope`. Zero upstream templates or code included. |
| **garrytan/gstack** | https://github.com/garrytan/gstack | MIT License | **Engineering governance inspiration only**: Two-way vs one-way door reversibility routing, consecutive identical-error Waste-Detector watchdog, and `--help` black-box CLI invocation paradigm. |
| **NVIDIA/SkillSpector** | https://github.com/NVIDIA/SkillSpector | Apache License 2.0 | **Security taxonomy reference only**: Risk categories for third-party skill static auditing (remote pipe exec, silent exfiltration, credential harvesting, prompt injection, zero-width stealth), implemented from scratch in `ship_secrets_scan.py --audit-skill`. |
| **addyosmani/agent-skills** | https://github.com/addyosmani/agent-skills | MIT License | **Execution discipline structure inspiration**: Anti-Rationalization Table, One-Question-at-a-Time scope clarification, Surface Assumptions, and Zero-Findings Valid Audit (`PASS`), authored originally in `references/discipline.md`. |
| **microsoft/SkillOpt** | https://github.com/microsoft/SkillOpt | MIT License | **Validation gating inspiration**: Offline evaluation gating and human-approved promotion with snapshot rollback (`ship_learn_gate.py` + `evals/`), implemented offline with zero paid LLM dependencies. |
| **SkillsBench** (`benchflow-ai/skillsbench`) | https://github.com/benchflow-ai/skillsbench (arXiv:2602.12670) | Apache License 2.0 | **Empirical research takeaway only**: Enforces compact skill/reference line & byte budgets in `sync_cards.py` and blocks unverified self-rewriting of `SKILL.md`. |
| **Gitleaks (CLI)** | https://github.com/gitleaks/gitleaks | MIT License | **Optional external CLI subprocess**: Invoked when installed locally for `gitleaks git` + `gitleaks detect --no-git` dual scanning (mandatory fail-closed in `--mode publish`). Explicitly excludes `gitleaks-action`; no binary bundled. |
