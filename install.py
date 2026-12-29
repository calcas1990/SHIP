#!/usr/bin/env python3
"""SHIP 1.0.0 cross-host one-click installer (zero dependencies, Python 3 stdlib only).

Installs the native full-featured editions from this repository bundle:
  - Antigravity: `~/.gemini/config/plugins/ship` (from `editions/antigravity/`)
  - OpenAI Codex: `~/.codex/skills/ship`, `~/.codex/agents/ship-*.toml`, and safe
    incremental merge into `~/.codex/hooks.json` (preserving all existing user hooks).

Supports `--host {antigravity,codex,all}`, `--dry-run`, `--uninstall`, `--home`,
`--skip-verify`, and interactive bilingual selection.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"
CODEX_AGENT_FILES = ("ship-auditor.toml", "ship-researcher.toml", "ship-builder.toml")
PRIVATE_PROFILE_NAMES = ("local-profile.json", ".ship-local-profile.json", "ship-local-profile.json")
CODEX_PRE_TOOL_MATCHER = "Bash|apply_patch|write_file|edit_file"


def is_ship_codex_command(cmd: str) -> bool:
    return "ship_guard.py" in cmd and "--host codex" in cmd


def build_codex_ship_hook_entries() -> dict[str, dict]:
    base_cmd = 'python3 -B "${CODEX_HOME:-$HOME/.codex}/skills/ship/scripts/ship_guard.py" --host codex'
    return {
        "SessionStart": {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} session-start",
                    "timeout": 5,
                }
            ]
        },
        "PreToolUse": {
            "matcher": CODEX_PRE_TOOL_MATCHER,
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} pre-tool",
                    "timeout": 5,
                }
            ],
        },
        "Stop": {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} stop",
                    "timeout": 5,
                }
            ]
        },
    }


def _strip_ship_from_event_list(event_list: list) -> list:
    cleaned = []
    for entry in event_list:
        if not isinstance(entry, dict):
            cleaned.append(entry)
            continue
        inner_hooks = entry.get("hooks")
        if not isinstance(inner_hooks, list):
            cleaned.append(entry)
            continue
        kept_hooks = [
            h for h in inner_hooks
            if not (isinstance(h, dict) and is_ship_codex_command(str(h.get("command", ""))))
        ]
        if kept_hooks:
            new_entry = dict(entry)
            new_entry["hooks"] = kept_hooks
            cleaned.append(new_entry)
    return cleaned


def load_codex_hooks_json(hooks_path: Path) -> dict:
    if not hooks_path.is_file():
        return {"hooks": {}}
    raw = hooks_path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw) if raw.strip() else {"hooks": {}}
    except json.JSONDecodeError as exc:
        raise ValueError(f"现有 hooks.json 不是合法 JSON，已中止以保护原配置：{hooks_path} ({exc})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"现有 hooks.json 顶层不是对象，已中止：{hooks_path}")
    hooks_map = data.get("hooks")
    if hooks_map is None:
        data["hooks"] = {}
    elif not isinstance(hooks_map, dict):
        raise ValueError(f"现有 hooks.json 的 hooks 字段不是对象，已中止：{hooks_path}")
    return data


def merge_codex_hooks(hooks_path: Path, dry_run: bool = False) -> tuple[dict, int]:
    """Safely merge SHIP hooks into Codex hooks.json while preserving every non-SHIP entry."""
    data = load_codex_hooks_json(hooks_path)
    hooks_map = data["hooks"]
    ship_entries = build_codex_ship_hook_entries()
    preserved_count = 0

    for ev_name, ev_list in list(hooks_map.items()):
        if isinstance(ev_list, list):
            stripped = _strip_ship_from_event_list(ev_list)
            hooks_map[ev_name] = stripped
            preserved_count += sum(len(x.get("hooks", [])) for x in stripped if isinstance(x, dict))

    for ev_name, ship_entry in ship_entries.items():
        current_list = hooks_map.get(ev_name)
        if not isinstance(current_list, list):
            current_list = []
        current_list.append(ship_entry)
        hooks_map[ev_name] = current_list

    if not dry_run:
        hooks_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=hooks_path.parent,
            prefix=".hooks-ship-",
            suffix=".json",
            delete=False,
        ) as tmp:
            tmp.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, hooks_path)

    return data, preserved_count


def remove_ship_from_codex_hooks(hooks_path: Path, dry_run: bool = False) -> int:
    if not hooks_path.is_file():
        return 0
    data = load_codex_hooks_json(hooks_path)
    hooks_map = data["hooks"]
    removed = 0
    for ev_name in list(hooks_map.keys()):
        ev_list = hooks_map[ev_name]
        if not isinstance(ev_list, list):
            continue
        before = sum(len(x.get("hooks", [])) for x in ev_list if isinstance(x, dict))
        stripped = _strip_ship_from_event_list(ev_list)
        after = sum(len(x.get("hooks", [])) for x in stripped if isinstance(x, dict))
        removed += max(0, before - after)
        if stripped:
            hooks_map[ev_name] = stripped
        else:
            del hooks_map[ev_name]

    if not dry_run:
        if hooks_map:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=hooks_path.parent,
                prefix=".hooks-ship-",
                suffix=".json",
                delete=False,
            ) as tmp:
                tmp.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
                tmp_path = Path(tmp.name)
            os.replace(tmp_path, hooks_path)
        else:
            hooks_path.unlink(missing_ok=True)
    return removed


def copy_tree_real(src: Path, dst: Path):
    """Copy directory tree materializing real files (no symlinks)."""
    if dst.exists() or dst.is_symlink():
        shutil.rmtree(dst) if dst.is_dir() and not dst.is_symlink() else dst.unlink()
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        src,
        dst,
        symlinks=False,
        ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"),
    )


def install_antigravity(bundle: Path, home: Path, dry_run: bool, lang: str) -> dict:
    src = bundle / "editions/antigravity"
    if not src.is_dir():
        raise FileNotFoundError(f"缺少 Antigravity 满血版目录：{src}")
    dst = home / ".gemini/config/plugins/ship"
    preserved_profiles: list[str] = []

    if dry_run:
        return {"host": "antigravity", "target": str(dst), "dry_run": True, "preserved_profiles": preserved_profiles}

    saved: dict[str, bytes] = {}
    if dst.is_dir():
        for pname in PRIVATE_PROFILE_NAMES:
            pf = dst / pname
            if pf.is_file() and not pf.is_symlink():
                saved[pname] = pf.read_bytes()
                preserved_profiles.append(pname)

    copy_tree_real(src, dst)
    for pname, raw in saved.items():
        (dst / pname).write_bytes(raw)

    return {
        "host": "antigravity",
        "target": str(dst),
        "dry_run": False,
        "preserved_profiles": preserved_profiles,
        "note": (
            "重启/刷新 Antigravity 后自动生效"
            if lang == "zh"
            else "Reload/restart Antigravity to activate the updated plugin"
        ),
    }


def install_codex(bundle: Path, home: Path, dry_run: bool, lang: str) -> dict:
    src = bundle / "editions/codex"
    if not src.is_dir():
        raise FileNotFoundError(f"缺少 Codex 满血版目录：{src}")

    codex_home = home / ".codex"
    skill_dst = codex_home / "skills/ship"
    agents_dst = codex_home / "agents"
    hooks_dst = codex_home / "hooks.json"

    # Validate hooks.json before touching anything even in dry-run mode
    _, preserved_hooks = merge_codex_hooks(hooks_dst, dry_run=dry_run)

    if not dry_run:
        copy_tree_real(src / "skills/ship", skill_dst)
        dst_scripts = skill_dst / "scripts"
        dst_scripts.mkdir(parents=True, exist_ok=True)
        for py_f in sorted((src / "scripts").glob("*.py")):
            shutil.copy2(py_f, dst_scripts / py_f.name)

        agents_dst.mkdir(parents=True, exist_ok=True)
        for ag_name in CODEX_AGENT_FILES:
            ag_src = src / "agents" / ag_name
            if not ag_src.is_file():
                raise FileNotFoundError(f"缺少 Codex 子代理文件：{ag_src}")
            shutil.copy2(ag_src, agents_dst / ag_name)

    return {
        "host": "codex",
        "skill_target": str(skill_dst),
        "agents_target": str(agents_dst),
        "hooks_target": str(hooks_dst),
        "preserved_existing_hook_commands": preserved_hooks,
        "dry_run": dry_run,
        "plugin_dir_hint": str(src),
        "note": (
            "已保留原有其他 Hooks；也可直接将 editions/codex/ 作为 Codex 插件目录挂载（含 .codex-plugin/plugin.json 与 marketplace.json）。"
            if lang == "zh"
            else "Existing non-SHIP hooks preserved. You can also load editions/codex/ directly as a Codex plugin directory."
        ),
    }


def uninstall_host(host: str, home: Path, dry_run: bool) -> list[dict]:
    results = []
    if host in ("antigravity", "all"):
        agy_dst = home / ".gemini/config/plugins/ship"
        existed = agy_dst.exists() or agy_dst.is_symlink()
        if existed and not dry_run:
            shutil.rmtree(agy_dst) if agy_dst.is_dir() and not agy_dst.is_symlink() else agy_dst.unlink()
        results.append({"host": "antigravity", "removed": existed, "target": str(agy_dst), "dry_run": dry_run})

    if host in ("codex", "all"):
        codex_home = home / ".codex"
        skill_dst = codex_home / "skills/ship"
        agents_dst = codex_home / "agents"
        hooks_dst = codex_home / "hooks.json"
        removed_skill = False
        if skill_dst.exists() or skill_dst.is_symlink():
            removed_skill = True
            if not dry_run:
                shutil.rmtree(skill_dst) if skill_dst.is_dir() and not skill_dst.is_symlink() else skill_dst.unlink()
        removed_agents = []
        for ag_name in CODEX_AGENT_FILES:
            af = agents_dst / ag_name
            if af.exists() or af.is_symlink():
                removed_agents.append(ag_name)
                if not dry_run:
                    af.unlink()
        removed_hooks = remove_ship_from_codex_hooks(hooks_dst, dry_run=dry_run)
        results.append({
            "host": "codex",
            "removed_skill": removed_skill,
            "removed_agents": removed_agents,
            "removed_hook_commands": removed_hooks,
            "dry_run": dry_run,
        })
    return results


def prompt_interactive_host(lang: str) -> str:
    if lang == "zh":
        print("\n=== SHIP 1.0.0 一键安装器 ===")
        print("  1) Antigravity 满血原生版（~/.gemini/config/plugins/ship）")
        print("  2) Codex 满血原生版（~/.codex/skills/ship + agents/*.toml + 安全合并 hooks.json）")
        print("  3) 全部安装（推荐 / Antigravity + Codex）")
        choice = input("请选择 [1/2/3，回车默认 3]: ").strip() or "3"
    else:
        print("\n=== SHIP 1.0.0 One-Click Installer ===")
        print("  1) Antigravity native edition (~/.gemini/config/plugins/ship)")
        print("  2) Codex native edition (~/.codex/skills/ship + agents/*.toml + safe hooks.json merge)")
        print("  3) Install both (recommended)")
        choice = input("Select [1/2/3, default 3]: ").strip() or "3"
    mapping = {"1": "antigravity", "2": "codex", "3": "all"}
    if choice not in mapping:
        raise ValueError(f"无效选项：{choice}")
    return mapping[choice]


def verify_installed_targets(bundle: Path, host: str, home: Path) -> tuple[bool, list[str]]:
    notes: list[str] = []
    ok = True

    ver_script = bundle / "scripts/verify_install.py"
    if ver_script.is_file():
        r = subprocess.run(
            [sys.executable, "-B", str(ver_script), "--bundle", str(bundle)],
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0:
            ok = False
            notes.append(f"verify_install failed: {(r.stderr or r.stdout).strip()}")
        else:
            notes.append("bundle verify_install.py PASS")

    if host in ("antigravity", "all"):
        agy_root = home / ".gemini/config/plugins/ship"
        req = (
            agy_root / "plugin.json",
            agy_root / "hooks.json",
            agy_root / "skills/ship/SKILL.md",
            agy_root / "scripts/ship_guard.py",
        )
        if all(p.is_file() for p in req):
            notes.append("antigravity files OK")
        else:
            ok = False
            notes.append("antigravity files incomplete")

    if host in ("codex", "all"):
        cx_root = home / ".codex"
        req = [
            cx_root / "skills/ship/SKILL.md",
            cx_root / "skills/ship/scripts/ship.py",
            cx_root / "skills/ship/scripts/ship_guard.py",
            cx_root / "hooks.json",
            *[cx_root / "agents" / a for a in CODEX_AGENT_FILES],
        ]
        if all(p.is_file() for p in req):
            notes.append("codex files OK")
        else:
            ok = False
            notes.append("codex files incomplete")
    return ok, notes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="SHIP 1.0.0 cross-host one-click installer (Antigravity / Codex / All).",
    )
    parser.add_argument("--host", choices=["antigravity", "codex", "all"], default=None, help="Target host(s) to install")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying host directories")
    parser.add_argument("--uninstall", action="store_true", help="Remove SHIP files and only SHIP entries from Codex hooks.json")
    parser.add_argument("--home", default=None, help="Override target $HOME directory (useful for isolated tests)")
    parser.add_argument("--skip-verify", action="store_true", help="Skip post-install verify_install.py self-check")
    parser.add_argument("--lang", choices=["zh", "en"], default="zh", help="Output language (default: zh)")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    bundle = Path(__file__).resolve().parent
    target_home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()

    host = args.host
    if not host:
        if sys.stdin.isatty():
            try:
                host = prompt_interactive_host(args.lang)
            except ValueError as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 2
        else:
            msg = "非交互模式下必须显式传入 --host {antigravity,codex,all}" if args.lang == "zh" else "Pass --host {antigravity,codex,all} in non-interactive mode"
            print(f"[ERROR] {msg}", file=sys.stderr)
            return 2

    try:
        if args.uninstall:
            actions = uninstall_host(host, target_home, dry_run=args.dry_run)
            payload = {"ok": True, "mode": "uninstall", "host": host, "dry_run": args.dry_run, "actions": actions}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                prefix = "[DRY-RUN]" if args.dry_run else "[OK]"
                label = "已完成 SHIP 卸载清理（保留原有非 SHIP 配置）" if args.lang == "zh" else "SHIP uninstalled (non-SHIP configs preserved)"
                print(f"{prefix} {label}: host={host}")
            return 0

        installed = []
        if host in ("antigravity", "all"):
            installed.append(install_antigravity(bundle, target_home, dry_run=args.dry_run, lang=args.lang))
        if host in ("codex", "all"):
            installed.append(install_codex(bundle, target_home, dry_run=args.dry_run, lang=args.lang))

        verify_ok = True
        verify_notes: list[str] = []
        if not args.dry_run and not args.skip_verify:
            verify_ok, verify_notes = verify_installed_targets(bundle, host, target_home)

        payload = {
            "ok": verify_ok,
            "mode": "install",
            "version": VERSION,
            "host": host,
            "dry_run": args.dry_run,
            "installed": installed,
            "verify_notes": verify_notes,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            prefix = "[DRY-RUN]" if args.dry_run else ("[OK]" if verify_ok else "[FAIL]")
            if args.lang == "zh":
                print(f"{prefix} SHIP {VERSION} 安装{'预览' if args.dry_run else '完成'} (host={host})")
                for item in installed:
                    if item["host"] == "antigravity":
                        print(f"  - Antigravity: {item['target']}")
                    else:
                        print(f"  - Codex 技能: {item['skill_target']}")
                        print(f"  - Codex 子代理: {item['agents_target']} (3 个 .toml)")
                        print(
                            f"  - Codex Hooks: {item['hooks_target']} "
                            f"(已安全增量合并，保留原有 {item['preserved_existing_hook_commands']} 条非 SHIP 钩子)"
                        )
                        print(f"  - 提示: {item['note']}")
                if verify_notes:
                    print(f"  - 自检结果: {', '.join(verify_notes)}")
            else:
                print(f"{prefix} SHIP {VERSION} install {'preview' if args.dry_run else 'complete'} (host={host})")
                for item in installed:
                    if item["host"] == "antigravity":
                        print(f"  - Antigravity: {item['target']}")
                    else:
                        print(f"  - Codex skill: {item['skill_target']}")
                        print(f"  - Codex agents: {item['agents_target']} (3 .toml files)")
                        print(
                            f"  - Codex hooks: {item['hooks_target']} "
                            f"(safely merged; {item['preserved_existing_hook_commands']} non-SHIP hook commands preserved)"
                        )
                        print(f"  - Note: {item['note']}")
                if verify_notes:
                    print(f"  - Self-check: {', '.join(verify_notes)}")
        return 0 if verify_ok else 1
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
