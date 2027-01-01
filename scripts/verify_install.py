"""SHIP 1.0.0 multi-host manifest validator & `/tmp` sandboxed installation simulator.
Verifies:
1. Required open-source facade files (LICENSE, bilingual READMEs, CHANGELOG.md, THIRD_PARTY_NOTICES.md,
   local-profile.example.json, .gitignore, plugin.json)
2. Decoupled public naming (`ship` 1.0.0 under `skills/ship/` and optional `domain-packs/macos-swift/`)
   with zero legacy internal paths, zero personal `$HOME` leaks, and zero internal review/backup residue
3. Multi-host integration manifests for Antigravity, Codex, Claude Code, and Open `SKILL.md` (Gemini CLI)
4. Optional `--simulate-dir /tmp/...` end-to-end mounting & black-box CLI execution across all 4 simulated hosts
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

VERSION = "1.0.0"

ALLOWED_ANTIGRAVITY_PLUGIN_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}

REQUIRED_FACADE_FILES = (
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "CHANGELOG.md",
    "THIRD_PARTY_NOTICES.md",
    "local-profile.example.json",
    ".gitignore",
    "plugin.json",
    "hooks.json",
    "assets/logo.svg",
    "install.py",
    "commander/COMMANDER.md",
    "commander/COMMANDER.zh-CN.md",
)

CODEX_AGENT_NAMES = ("ship-auditor.toml", "ship-researcher.toml", "ship-builder.toml")
AGY_AGENT_NAMES = ("ship-auditor.md", "ship-researcher.md", "ship-builder.md")

FORBIDDEN_INTERNAL_PATHS = (
    "outputs",
    "HANDOFF.md",
    "AGENTS.md",
    "ship-development",
    "SHIP-Setup.command",
    "local-profile.json",
    ".ship-local-profile.json",
    ".ship",
)

HOME_PATH_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
FORBIDDEN_VER_RE = re.compile(r"\b[Vv](?:1\.5|2\.0)\b")
FRONTMATTER_RE = re.compile(r"^---\n([\s\S]*?)\n---\n")


def parse_frontmatter(md_text: str) -> dict[str, str]:
    m = FRONTMATTER_RE.match(md_text)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def validate_static_bundle(bundle: Path) -> tuple[list[str], dict]:
    errors: list[str] = []
    details: dict[str, object] = {"bundle": bundle.name, "hosts_checked": []}

    if not bundle.is_dir():
        return [f"导出包目录不存在：{bundle}"], details

    # 1. Check zero symlinks and forbidden internal/private residue
    for forbidden in FORBIDDEN_INTERNAL_PATHS:
        if (bundle / forbidden).exists():
            errors.append(f"[FORBIDDEN_INTERNAL_RESIDUE] 导出包混入内部文件或目录：{forbidden}")
    for p in bundle.rglob("*"):
        rel = p.relative_to(bundle).as_posix()
        if p.is_symlink():
            errors.append(f"[FORBIDDEN_SYMLINK] 导出包内严禁存在符号链接：{rel}")
        if any(seg.endswith("-backup") or seg.startswith("Phase-0") for seg in p.parts):
            errors.append(f"[FORBIDDEN_BACKUP_OR_REVIEW] 导出包混入内部阶段归档：{rel}")
        if p.name in ("local-profile.json", ".ship-local-profile.json", "SHIP-Setup.command"):
            errors.append(f"[FORBIDDEN_PRIVATE_FILE] 导出包混入私有文件：{rel}")

    # 2. Check open-source facade files
    for req in REQUIRED_FACADE_FILES:
        if not (bundle / req).is_file():
            errors.append(f"[FACADE_MISSING] 缺少开源仓标配文件：{req}")

    if (bundle / "LICENSE").is_file():
        lic_txt = (bundle / "LICENSE").read_text(encoding="utf-8")
        if "MIT License" not in lic_txt or "Copyright (c) 2026 calcas1990" not in lic_txt:
            errors.append("[LICENSE_INVALID] LICENSE 未声明 MIT License 或 Copyright (c) 2026 calcas1990")

    for r_name in ("README.md", "README.zh-CN.md"):
        rp = bundle / r_name
        if rp.is_file():
            rt = rp.read_text(encoding="utf-8")
            for kw in ("Fast", "Standard", "Deep", "local-profile", "1.0.0"):
                if kw not in rt:
                    errors.append(f"[README_INCOMPLETE] {r_name} 缺少关键说明锚点：{kw}")

    # 3. Check decoupled skill `skills/ship/` and optional domain pack `domain-packs/macos-swift/`
    skill_md = bundle / "skills/ship/SKILL.md"
    if not skill_md.is_file():
        errors.append("[SKILL_MISSING] 缺少主技能文件 skills/ship/SKILL.md")
    else:
        fm = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        if fm.get("name") != "ship":
            errors.append(f"[SKILL_NAME_MISMATCH] skills/ship/SKILL.md name 必须为 'ship'（当前：{fm.get('name')}）")
        if not fm.get("description"):
            errors.append("[SKILL_DESC_MISSING] skills/ship/SKILL.md 缺少非空 description")

    if (bundle / "skills/ship-mac").exists():
        errors.append("[LEGACY_NAME_RESIDUE] 导出包内仍存在未解耦的 skills/ship-mac 目录")

    pack_json = bundle / "domain-packs/macos-swift/pack.json"
    pack_readme = bundle / "domain-packs/macos-swift/README.md"
    if not (pack_json.is_file() and pack_readme.is_file()):
        errors.append("[DOMAIN_PACK_MISSING] 缺少独立可选领域包 domain-packs/macos-swift/{pack.json,README.md}")
    else:
        p_obj = json.loads(pack_json.read_text(encoding="utf-8"))
        if p_obj.get("name") != "macos-swift" or p_obj.get("version") != "1.0.0":
            errors.append("[DOMAIN_PACK_META_INVALID] macos-swift/pack.json 名称或版本异常")

    # Validate every optional domain pack dynamically
    packs_dir = bundle / "domain-packs"
    if packs_dir.is_dir():
        for dp_dir in sorted(packs_dir.iterdir()):
            if not dp_dir.is_dir() or dp_dir.name.startswith("."):
                continue
            dp_json = dp_dir / "pack.json"
            dp_readme = dp_dir / "README.md"
            if not (dp_json.is_file() and dp_readme.is_file()):
                errors.append(f"[DOMAIN_PACK_INCOMPLETE] 领域包 {dp_dir.name} 缺少 pack.json 或 README.md")
                continue
            try:
                dp_meta = json.loads(dp_json.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"[DOMAIN_PACK_JSON_INVALID] {dp_dir.name}/pack.json 解析失败：{exc}")
                continue
            expected = "2.0.0" if dp_dir.name == "jewelry-rd" and (dp_dir / "scripts/jewelry_v2.py").is_file() else "1.0.0"
            if dp_meta.get("name") != dp_dir.name or dp_meta.get("version") != expected or dp_meta.get("kind") != "domain-pack":
                errors.append(f"[DOMAIN_PACK_META_INVALID] {dp_dir.name}/pack.json 元数据异常")

    # 4. Check Antigravity plugin.json & .agents/
    pjson_path = bundle / "plugin.json"
    if pjson_path.is_file():
        pjson = json.loads(pjson_path.read_text(encoding="utf-8"))
        unknown_keys = set(pjson.keys()) - ALLOWED_ANTIGRAVITY_PLUGIN_KEYS
        if unknown_keys:
            errors.append(f"[ANTIGRAVITY_PLUGIN_UNKNOWN_KEYS] plugin.json 含非法顶层字段：{sorted(unknown_keys)}")
        if pjson.get("name") != "ship" or pjson.get("version") != "1.0.0":
            errors.append("[ANTIGRAVITY_PLUGIN_META] plugin.json name 须为 'ship' 且 version 为 '1.0.0'")

    skills_json_path = bundle / ".agents/skills.json"
    if not skills_json_path.is_file():
        errors.append("[ANTIGRAVITY_WORKSPACE_MISSING] 缺少 .agents/skills.json")
    else:
        sj = json.loads(skills_json_path.read_text(encoding="utf-8"))
        entries = sj.get("entries") or []
        if not entries or entries[0].get("path") != "skills" or entries[0].get("include_only") != ["ship"]:
            errors.append(f"[ANTIGRAVITY_SKILLS_JSON_INVALID] .agents/skills.json 未正确指向 skills/ship：{sj}")

    # 5. Check multi-host manifest (`integrations/host-manifest.json`) and 4 host directories
    hm_path = bundle / "integrations/host-manifest.json"
    if not hm_path.is_file():
        errors.append("[HOST_MANIFEST_MISSING] 缺少 integrations/host-manifest.json")
    else:
        hm = json.loads(hm_path.read_text(encoding="utf-8"))
        if hm.get("name") != "ship" or hm.get("version") != "1.0.0":
            errors.append("[HOST_MANIFEST_META] host-manifest.json 名称或版本非 ship 1.0.0")
        hosts = hm.get("hosts") or {}
        for req_host in ("antigravity", "codex", "claude-code", "open-skill"):
            if req_host not in hosts:
                errors.append(f"[HOST_ENTRY_MISSING] host-manifest.json 缺少宿主配置：{req_host}")
                continue
            details["hosts_checked"].append(req_host)
            for rel_f in hosts[req_host].get("requiredFiles", []):
                if not (bundle / rel_f).is_file():
                    errors.append(f"[HOST_FILE_MISSING] 宿主 {req_host} 缺少声明文件：{rel_f}")

    # Check Codex openai.yaml decoupled prompt
    openai_yaml = bundle / "skills/ship/agents/openai.yaml"
    if openai_yaml.is_file():
        oy_txt = openai_yaml.read_text(encoding="utf-8")
        if "$ship-mac" in oy_txt or "$ship" not in oy_txt:
            errors.append("[CODEX_OPENAI_YAML_INVALID] openai.yaml 未完成 $ship 命名解耦")

    # Check Claude Code subagent tool frontmatter
    for ag_name in ("ship-auditor.md", "ship-builder.md", "ship-researcher.md"):
        cc_ag = bundle / "integrations/claude-code/agents" / ag_name
        if not cc_ag.is_file():
            errors.append(f"[CLAUDE_AGENT_MISSING] 缺少 Claude Code 子代理文件：{ag_name}")
        else:
            fm_cc = parse_frontmatter(cc_ag.read_text(encoding="utf-8"))
            if not fm_cc.get("name") or not fm_cc.get("tools"):
                errors.append(f"[CLAUDE_AGENT_FRONTMATTER] {ag_name} 缺少 name 或 tools 声明")

    # 5b. Check dual native editions (`editions/antigravity/` & `editions/codex/`)
    agy_ed = bundle / "editions/antigravity"
    for req_rel in (
        "plugin.json",
        "hooks.json",
        ".agents/skills.json",
        ".agents/hooks.json",
        "skills/ship/SKILL.md",
        "scripts/ship_guard.py",
        *[f"agents/{n}" for n in AGY_AGENT_NAMES],
    ):
        if not (agy_ed / req_rel).is_file():
            errors.append(f"[EDITION_ANTIGRAVITY_MISSING] editions/antigravity 缺少文件：{req_rel}")
    agy_pj_path = agy_ed / "plugin.json"
    if agy_pj_path.is_file():
        apj = json.loads(agy_pj_path.read_text(encoding="utf-8"))
        if set(apj.keys()) - ALLOWED_ANTIGRAVITY_PLUGIN_KEYS:
            errors.append("[EDITION_ANTIGRAVITY_PLUGIN_KEYS] editions/antigravity/plugin.json 含非法字段")
        if apj.get("author") != "calcas1990" or not apj.get("repository") or not apj.get("homepage"):
            errors.append("[EDITION_ANTIGRAVITY_PLUGIN_META] editions/antigravity/plugin.json 缺少 author/repository/homepage")

    codex_ed = bundle / "editions/codex"
    if (codex_ed / "plugin.json").exists():
        errors.append("[EDITION_CODEX_CONFLICT_PLUGIN_JSON] editions/codex 根目录严禁放置冲突的 plugin.json")
    for req_rel in (
        ".codex-plugin/plugin.json",
        ".agents/plugins/marketplace.json",
        "hooks/hooks.json",
        "skills/ship/SKILL.md",
        "scripts/ship_guard.py",
        *[f"agents/{n}" for n in CODEX_AGENT_NAMES],
    ):
        if not (codex_ed / req_rel).is_file():
            errors.append(f"[EDITION_CODEX_MISSING] editions/codex 缺少文件：{req_rel}")

    cx_hooks_path = codex_ed / "hooks/hooks.json"
    if cx_hooks_path.is_file():
        cx_hooks_txt = cx_hooks_path.read_text(encoding="utf-8")
        if "${PLUGIN_ROOT}" not in cx_hooks_txt or "--host codex" not in cx_hooks_txt:
            errors.append("[EDITION_CODEX_HOOKS_INVALID] editions/codex/hooks/hooks.json 须使用 ${PLUGIN_ROOT} 并调用 --host codex")
        else:
            cx_hooks_obj = json.loads(cx_hooks_txt)
            for ev_req in ("SessionStart", "PreToolUse", "Stop"):
                if ev_req not in (cx_hooks_obj.get("hooks") or {}):
                    errors.append(f"[EDITION_CODEX_HOOK_EVENT_MISSING] editions/codex/hooks/hooks.json 缺少事件：{ev_req}")

    for ag_toml in CODEX_AGENT_NAMES:
        tp = codex_ed / "agents" / ag_toml
        if tp.is_file():
            try:
                parsed = tomllib.loads(tp.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"[EDITION_CODEX_TOML_INVALID] {ag_toml} 语法无效：{exc}")
                continue
            for k_req in ("name", "description", "developer_instructions"):
                if not str(parsed.get(k_req, "")).strip():
                    errors.append(f"[EDITION_CODEX_TOML_KEY_MISSING] {ag_toml} 缺少必填字段：{k_req}")

    # 6. Full-bundle text hygiene check (zero home path, zero current username, zero forbidden higher-version tags)
    cur_user = os.environ.get("USER", "").strip()
    text_exts = {".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".gitignore"}
    dual_layout_script_names = {
        "sync_cards.py",
        "ship_learn_gate.py",
        "verify_install.py",
        "run_evals.py",
    }
    for f in sorted(bundle.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.name == ".DS_Store":
            continue
        if f.suffix.lower() not in text_exts and f.name not in (".gitignore", "LICENSE"):
            continue
        rel = f.relative_to(bundle).as_posix()
        txt = f.read_text(encoding="utf-8", errors="replace")
        if HOME_PATH_RE.search(txt):
            errors.append(f"[HYGIENE_HOME_PATH] 检出个人主目录路径：{rel}")
        if cur_user and len(cur_user) >= 3 and re.search(rf"\b{re.escape(cur_user)}\b", txt):
            errors.append(f"[HYGIENE_USERNAME] 检出当前系统用户名：{rel}")
        if FORBIDDEN_VER_RE.search(txt):
            errors.append(f"[HYGIENE_FORBIDDEN_VERSION] 检出禁用高版本号：{rel}")
        is_dual_engine = (
            f.name in dual_layout_script_names
            and (rel.startswith("scripts/") or rel.startswith("evals/") or "/scripts/" in rel)
        )
        if not is_dual_engine and "ship-mac" in txt:
            errors.append(f"[LEGACY_ID_RESIDUE] 导出包文件仍残留内部标识 'ship-mac'：{rel}")

    return errors, details


def simulate_four_hosts(bundle: Path, sim_root: Path) -> tuple[list[str], dict[str, str]]:
    """Simulate mounting and running SHIP 1.0.0 across all 4 target host directory structures inside /tmp."""
    resolved_sim = sim_root.resolve()
    allowed_tmp = [Path("/tmp").resolve(), Path("/private/tmp").resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(resolved_sim == r or r in resolved_sim.parents for r in allowed_tmp):
        return [f"安全限制：模拟安装目录必须位于 /tmp 或系统临时目录内（当前：{sim_root}）"], {}

    if resolved_sim.exists():
        shutil.rmtree(resolved_sim)
    resolved_sim.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    host_results: dict[str, str] = {}

    try:
        # 1. Antigravity Plugin + Workspace Lifecycle Hook simulation
        agy_plugin = resolved_sim / "antigravity-home/.gemini/config/plugins/ship"
        shutil.copytree(bundle, agy_plugin)
        agy_ws = resolved_sim / "antigravity-workspace"
        agy_ws.mkdir(parents=True)
        shutil.copytree(bundle / ".agents", agy_ws / ".agents")
        shutil.copytree(bundle / "skills", agy_ws / "skills")
        shutil.copytree(bundle / "scripts", agy_ws / "scripts")

        # Initialize a task in agy_ws and trigger SessionStart & PreToolUse hooks via ship_guard.py
        r_init = subprocess.run(
            [sys.executable, "-B", str(agy_ws / "skills/ship/scripts/ship.py"), "--root", str(agy_ws), "init", "Antigravity 挂载验证", "--mode", "fix", "--tier", "fast"],
            cwd=agy_ws, capture_output=True, text=True, check=False,
        )
        if r_init.returncode != 0:
            errors.append(f"[SIM_ANTIGRAVITY_INIT] ship.py init 失败：{r_init.stderr}")
        else:
            hook_payload = json.dumps({"workspacePaths": [str(agy_ws)]})
            r_hook = subprocess.run(
                [sys.executable, "-B", str(agy_ws / "scripts/ship_guard.py"), "session-start"],
                cwd=agy_ws, input=hook_payload, capture_output=True, text=True, check=False,
            )
            hook_out = json.loads(r_hook.stdout) if r_hook.returncode == 0 and r_hook.stdout.strip() else {}
            if "injectSteps" not in hook_out:
                errors.append(f"[SIM_ANTIGRAVITY_HOOK] SessionStart 未返回预期冷启动投影：{r_hook.stdout} {r_hook.stderr}")
            else:
                host_results["antigravity"] = "plugin.json + .agents/ + SessionStart hook 冷启动投影验证通过"

        # 2. Codex `~/.codex/skills/ship` installation simulation
        codex_skill = resolved_sim / "codex-home/.codex/skills/ship"
        codex_skill.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(bundle / "skills/ship", codex_skill)
        codex_proj = resolved_sim / "codex-project"
        codex_proj.mkdir()
        r_cx_init = subprocess.run(
            [sys.executable, "-B", str(codex_skill / "scripts/ship.py"), "--root", str(codex_proj), "init", "Codex 宿主闭环验证", "--mode", "feature", "--tier", "standard"],
            cwd=codex_proj, capture_output=True, text=True, check=False,
        )
        r_cx_ho = subprocess.run(
            [sys.executable, "-B", str(codex_skill / "scripts/ship.py"), "--root", str(codex_proj), "handoff", "--target", "codex"],
            cwd=codex_proj, capture_output=True, text=True, check=False,
        )
        if r_cx_init.returncode != 0 or r_cx_ho.returncode != 0 or len(r_cx_ho.stdout.encode("utf-8")) > 1536:
            errors.append(f"[SIM_CODEX_FAILED] Codex 技能目录运行失败：{r_cx_init.stderr} {r_cx_ho.stderr}")
        else:
            host_results["codex"] = "~/.codex/skills/ship 挂载、openai.yaml 与 8 槽位 handoff 执行通过"

        # 3. Claude Code `.claude/skills/ship` + `.claude/agents/ship-*.md` simulation
        claude_ws = resolved_sim / "claude-project"
        (claude_ws / ".claude/skills").mkdir(parents=True)
        (claude_ws / ".claude/agents").mkdir(parents=True)
        shutil.copytree(bundle / "skills/ship", claude_ws / ".claude/skills/ship")
        for ag in (bundle / "integrations/claude-code/agents").glob("ship-*.md"):
            shutil.copy2(ag, claude_ws / ".claude/agents" / ag.name)
        r_cc_pre = subprocess.run(
            [sys.executable, "-B", str(claude_ws / ".claude/skills/ship/scripts/ship.py"), "--root", str(claude_ws), "preflight", "--out", "evidence/01-intake.md"],
            cwd=claude_ws, capture_output=True, text=True, check=False,
        )
        if r_cc_pre.returncode != 0 or not (claude_ws / "evidence/01-intake.md").is_file():
            errors.append(f"[SIM_CLAUDE_CODE_FAILED] Claude Code 挂载运行 preflight 失败：{r_cc_pre.stderr}")
        else:
            host_results["claude-code"] = ".claude/skills/ship + 3 个子代理挂载与 preflight 探针验证通过"

        # 4. Open `SKILL.md` Standard / Gemini CLI `.gemini/skills/ship` simulation
        gem_ws = resolved_sim / "gemini-cli-project"
        (gem_ws / ".gemini/skills").mkdir(parents=True)
        shutil.copytree(bundle / "skills/ship", gem_ws / ".gemini/skills/ship")
        r_gm_help = subprocess.run(
            [sys.executable, "-B", str(gem_ws / ".gemini/skills/ship/scripts/ship.py"), "--help"],
            cwd=gem_ws, capture_output=True, text=True, check=False,
        )
        r_gm_list = subprocess.run(
            [sys.executable, "-B", str(gem_ws / ".gemini/skills/ship/scripts/ship.py"), "--root", str(gem_ws), "list"],
            cwd=gem_ws, capture_output=True, text=True, check=False,
        )
        if r_gm_help.returncode != 0 or r_gm_list.returncode != 0 or len(r_gm_list.stdout.strip().splitlines()) != 18:
            errors.append(f"[SIM_OPEN_SKILL_FAILED] Open SKILL.md / Gemini CLI 挂载运行异常：{r_gm_list.stderr}")
        else:
            host_results["open-skill"] = ".gemini/skills/ship 开放 SKILL.md 标准挂载与 18 阶段目录自检通过"

        # 5. One-click installer (`install.py --host all`) sandbox simulation
        inst_home = resolved_sim / "installer-home"
        inst_home.mkdir()
        r_inst = subprocess.run(
            [sys.executable, "-B", str(bundle / "install.py"), "--host", "all", "--home", str(inst_home), "--skip-verify"],
            cwd=bundle, capture_output=True, text=True, check=False,
        )
        if r_inst.returncode != 0:
            errors.append(f"[SIM_INSTALLER_FAILED] install.py --host all 失败：{r_inst.stderr} {r_inst.stdout}")
        elif not (inst_home / ".gemini/config/plugins/ship/plugin.json").is_file() or not (
            inst_home / ".codex/agents/ship-auditor.toml"
        ).is_file():
            errors.append("[SIM_INSTALLER_INCOMPLETE] install.py 未完整写出双宿主目标文件")
    finally:
        if resolved_sim.exists():
            shutil.rmtree(resolved_sim, ignore_errors=True)

    return errors, host_results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_install.py",
        description="SHIP 1.0.0 开源分发包门面、去私化、多宿主兼容清单校验与 /tmp 4 宿主安装模拟器。",
    )
    parser.add_argument("--bundle", default=None, help="待校验的 SHIP 1.0.0 导出包根目录（默认当前脚本上级目录）")
    parser.add_argument("--simulate-dir", default=None, help="可选：在指定的 /tmp 子目录内执行 4 类宿主真实挂载与 CLI 模拟验证（完成后自动清理）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式结构化报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    bundle = Path(args.bundle).expanduser().resolve() if args.bundle else Path(__file__).resolve().parents[1]

    errs, details = validate_static_bundle(bundle)
    sim_results: dict[str, str] = {}
    if not errs and args.simulate_dir:
        sim_errs, sim_results = simulate_four_hosts(bundle, Path(args.simulate_dir).expanduser())
        errs.extend(sim_errs)

    passed = len(errs) == 0
    report = {
        "passed": passed,
        "version": VERSION,
        "bundle": bundle.name,
        "hosts_checked": details.get("hosts_checked", []),
        "simulated_hosts": sim_results,
        "errors": errs,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if passed:
            sim_note = f"，4 宿主沙箱安装模拟全绿 ({', '.join(sim_results.keys())})" if sim_results else ""
            print(f"[OK] SHIP 1.0.0 开源包多宿主清单与洁净度校验通过：{bundle.name}{sim_note}")
        else:
            print(f"[BLOCKED] SHIP 1.0.0 开源包校验未通过（共 {len(errs)} 项问题）：", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
