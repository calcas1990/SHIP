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
    packs_dst = codex_home / "domain-packs"
    agents_dst = codex_home / "agents"
    hooks_dst = codex_home / "hooks.json"

    # Validate hooks.json before touching anything even in dry-run mode
    _, preserved_hooks = merge_codex_hooks(hooks_dst, dry_run=dry_run)

    src_packs = src / "domain-packs"
    pack_names = sorted(
        p.name for p in src_packs.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    ) if src_packs.is_dir() else []

    if not dry_run:
        copy_tree_real(src / "skills/ship", skill_dst)
        dst_scripts = skill_dst / "scripts"
        dst_scripts.mkdir(parents=True, exist_ok=True)
        for py_f in sorted((src / "scripts").glob("*.py")):
            shutil.copy2(py_f, dst_scripts / py_f.name)

        if pack_names:
            packs_dst.mkdir(parents=True, exist_ok=True)
            for pname in pack_names:
                copy_tree_real(src_packs / pname, packs_dst / pname)

        agents_dst.mkdir(parents=True, exist_ok=True)
        for ag_name in CODEX_AGENT_FILES:
            ag_src = src / "agents" / ag_name
            if not ag_src.is_file():
                raise FileNotFoundError(f"缺少 Codex 子代理文件：{ag_src}")
            shutil.copy2(ag_src, agents_dst / ag_name)

    return {
        "host": "codex",
        "skill_target": str(skill_dst),
        "domain_packs_target": str(packs_dst),
        "domain_packs": pack_names,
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


def render_jewelry_entry(key, pack_dir):
    labels = dict(L0="珠宝研发范围、交付、套餐及制稿", A="市场与风险", B="商品与经营",
                  C="母题与审美", D="设计与工程", E="包装与陈列", F="影像", G="宣发与商务")
    name = "jewelry-rd" if key == "L0" else "jewelry-rd-" + key.lower()
    base = pack_dir.as_posix()
    lines = ["---", f"name: {name}", f'description: "仅在珠宝或首饰任务使用。{labels[key]}"', "---", "",
             f"# {labels[key]}", "", f"加载 {base}/entry/{key}.md。",
             f"先核 {base}/entry/L0.md 的范围和排除项。",
             f"路由命令为 python3 -I -B {base}/scripts/jewelry_v2.py route job.json。",
             "软件、课件和其他领域不触发。只取获选单卡，不连跑前置，不自动发布。"]
    if key == "L0":
        lines.extend([
            "", f"总纲 {base}/README.md。以下旧工具仅作兼容调用，不增加宿主技能。",
            "负向排除包括软件、非首饰模型、课件、自动发布及越权代办。",
            "先反查交付物、排除项与同版签据。有争议的范围退回重签。",
            "七群编号依次为 A 市场、B 商品、C 母题、D 工程、E 陈列、F 影像、G 宣发。",
            "按需查 references/v2/production.md 的工艺、CAD、设计、营销和 06 双版校验。",
            "门店 VI-SI、摄影配搭、材质比样及图槽回填仅从现有卡按需读取 references/v2/visual.md。",
            "旧阶段入口为 skills/01-market-research/SKILL.md 至 skills/07-deck-composer/SKILL.md。",
            "内部参考为 project-layout.md、ppt-deck-blueprints.json。",
            "影像按 3d-video-turntable-spec.md 与 high-fidelity-media-lock.md 验件。",
            "核价和审图用 jewelry_weight_bom.py、blender_jewelry_audit.py。",
            "转台和媒体验收用 blender_video_reel.py、jewelry_media_audit.py。",
            "制稿用 jewelry_deck_plan.py、jewelry_pptx_build.py、jewelry_deck_qa.py。",
            "保留 jewelry_gate_check.py 的独立验收，计算结果不授予生产权。",
        ])
    return "\n".join(lines)+"\n"


def render_pack_entry_card(pack_name: str, pack_meta: dict, host_pack_dir: Path) -> str:
    """Render a compact <=40-line real SKILL.md entry card pointing to the host's real domain-pack path."""
    p = host_pack_dir.as_posix()
    if pack_name == "jewelry-rd" and pack_meta.get("version") == "2.0.0":
        return render_jewelry_entry("L0", host_pack_dir)
    if pack_name == "jewelry-rd":
        lines = [
            "---",
            "name: jewelry-rd",
            'description: "SHIP V1.0 珠宝全链路研发领域包入口（市场调研→产品规划→产品设计→Blender MCP 3D预检起版→系列VI与包装→推广宣传 + 横向汇报PPT自动选版出片）。仅用于实体珠宝/首饰系列研发、克重BOM核算、宝石镶嵌结构设计、Blender珠宝起版、系列VI/包装、合规推广与珠宝汇报PPT；严禁用于软件/SaaS/App/代码仓库开发、UI原型或发版推送。"',
            "---",
            "",
            "# SHIP `jewelry-rd` · 珠宝全链路研发总入口",
            "",
            f"本技能为 SHIP `jewelry-rd` 领域包的渐进式按需路由入口，**仅在珠宝/首饰研发任务中激活**；总纲见 `{p}/README.md`。",
            "",
            "## 触发边界与防误触发隔离",
            "- **正向触发**：珠宝/首饰市场调研、SKU 与克重/BOM/毛利规划、视觉哲学与宝石镶嵌工程三视图、Blender MCP 珠宝白模/审计/分层渲染与起版单、系列 VI 与包装公差/国标印记、发售叙事与广告法审校、6 类正式珠宝汇报 PPT（兼容旧 4 份）自动选版与原生 `.pptx` 出片。",
            "- **负向排除**：软件/App/Web/SaaS 研发、代码仓库重构、UI/UX 组件或 `16-publish` 代码发版（归口 `$ship` 软件内核）；普通游戏/建筑/家具 3D 建模；软件/非珠宝通用汇报 PPT。",
            "- **既有技能分工（零冲突）**：本包负责 `01→06` 全链路研发与 `07` 珠宝汇报原生 `.pptx` 出片；批量 VI 应用图、通用 Beautify、动效网页演示与视频分镜分别归口 `jewelry-vi-workflow`、`ppt-master`、`frontend-slides` 与 `jewelry-tvc-storyboard`。",
            "",
            "## 六阶段与横向出片按需加载入口（禁止一次性全量读取）",
            f"1. 市场调研：`{p}/skills/01-market-research/SKILL.md`",
            f"2. 产品规划：`{p}/skills/02-product-planning/SKILL.md`",
            f"3. 产品设计：`{p}/skills/03-product-design/SKILL.md`",
            f"4. 3D 建模与起版：`{p}/skills/04-3d-prototyping/SKILL.md`",
            f"5. 系列 VI 与包装：`{p}/skills/05-collection-vi-packaging/SKILL.md`",
            f"6. 推广宣传：`{p}/skills/06-marketing-promotion/SKILL.md`",
            f"7. 汇报 PPT 出片（横向，6 类正式珠宝 PPT 蓝图选版与原生出片）：`{p}/skills/07-deck-composer/SKILL.md`",
            "",
            "## 单一真相源模板与 L0 确定性脚本（`--help` 先行）",
            f"- **模板**：`{p}/templates/COLLECTION_BRIEF.md`、`HANDOFF.md`、`FACTORY_TECH_PACK.json`",
            f"- **参考表**：`{p}/references/jewelry-materials.json`、`engineering-gates.json`、`craft-standards-matrix.json`、`evidence-grounding.md`、`decision-checkpoints.md`、`blender-mcp-discipline.md`、`factory-cad-boundary.md`、`3d-video-turntable-spec.md`、`high-fidelity-media-lock.md`、`ppt-deck-blueprints.json`、`ppt-style-presets.json`、`ppt-layout-specs.md`、`project-layout.md`",
            "- **L0 脚本（纯标准库离线可诊断）**：",
            f"  - `python3 -B {p}/scripts/jewelry_gate_check.py --help`",
            f"  - `python3 -B {p}/scripts/jewelry_weight_bom.py --help`",
            f"  - `python3 -B {p}/scripts/blender_jewelry_audit.py --help`",
            f"  - `python3 -B {p}/scripts/blender_video_reel.py --help` ｜ `python3 -B {p}/scripts/jewelry_media_audit.py --help`",
            f"  - `python3 -B {p}/scripts/jewelry_deck_plan.py --help`",
            f"  - `python3 -B {p}/scripts/jewelry_pptx_build.py --check-env --json`",
            f"  - `python3 -B {p}/scripts/jewelry_deck_qa.py --help`",
        ]
        return "\n".join(lines) + "\n"

    summary = str(pack_meta.get("summary", f"SHIP optional domain pack {pack_name}")).replace('"', "'")
    lines = [
        "---",
        f"name: {pack_name}",
        f'description: "{summary}"',
        "---",
        "",
        f"# SHIP `{pack_name}` · 领域包总入口",
        "",
        f"- **总纲文档**：`{p}/README.md`",
        f"- **元数据清单**：`{p}/pack.json`",
    ]
    return "\n".join(lines) + "\n"


def install_pack_entry_cards(bundle: Path, host: str, home: Path, pack_entries: list[str], dry_run: bool) -> list[dict]:
    """Opt-in installer for host-level lightweight domain-pack SKILL.md entry cards (default off)."""
    results: list[dict] = []
    if not pack_entries:
        return results

    seen: list[str] = []
    for raw in pack_entries:
        for item in raw.split(","):
            pname = item.strip()
            if pname and pname not in seen:
                seen.append(pname)

    for pname in seen:
        src_pack = bundle / "domain-packs" / pname
        pack_json = src_pack / "pack.json"
        if not pack_json.is_file():
            raise FileNotFoundError(f"未找到指定领域包或其 pack.json：{pname}")
        pack_meta = json.loads(pack_json.read_text(encoding="utf-8"))

        targets: list[tuple[str, Path, Path]] = []
        if host in ("antigravity", "all"):
            targets.append((
                "antigravity",
                home / ".gemini/config/skills" / pname / "SKILL.md",
                home / ".gemini/config/plugins/ship/domain-packs" / pname,
            ))
        if host in ("codex", "all"):
            targets.append((
                "codex",
                home / ".codex/skills" / pname / "SKILL.md",
                home / ".codex/domain-packs" / pname,
            ))

        for hname, entry_file, host_pack_dir in targets:
            multi = pname == "jewelry-rd" and pack_meta.get("version") == "2.0.0"
            keys = ("L0", *"ABCDEFG") if multi else ("L0",)
            if multi and pack_meta.get("entrypoints") != [f"entry/{k}.md" for k in keys]:
                raise ValueError("珠宝入口清单不符")
            for key in keys:
                target = entry_file if key == "L0" else entry_file.parent.parent / (pname+"-"+key.lower()) / "SKILL.md"
                content = render_jewelry_entry(key,host_pack_dir) if multi else render_pack_entry_card(pname,pack_meta,host_pack_dir)
                if len(content.splitlines()) > 40 or (multi and len(content.encode()) > 9500):
                    raise ValueError(f"领域包入口卡超过预算 {pname} {key}")
                if not dry_run:
                    if multi and (target.parent.is_symlink() or target.is_symlink() or (target.exists() and target.stat().st_nlink != 1)):
                        raise ValueError("入口目标含软链")
                    if not multi and target.is_symlink():
                        target.unlink()
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_text(content,encoding="utf-8")
                results.append({"host":hname,"pack":pname,"entry_target":str(target),
                                "host_pack_dir":str(host_pack_dir),"lines":len(content.splitlines()),"dry_run":dry_run})
    return results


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


def verify_installed_targets(bundle: Path, host: str, home: Path, pack_entries: list[dict] | None = None) -> tuple[bool, list[str]]:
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
        src_packs = bundle / "editions/codex/domain-packs"
        if src_packs.is_dir():
            for pdir in sorted(src_packs.iterdir()):
                if pdir.is_dir() and not pdir.name.startswith(".") and (pdir / "pack.json").is_file():
                    req.append(cx_root / "domain-packs" / pdir.name / "pack.json")
                    req.append(cx_root / "domain-packs" / pdir.name / "README.md")
        if all(p.is_file() for p in req):
            notes.append("codex files OK")
        else:
            ok = False
            notes.append("codex files incomplete")

    if pack_entries:
        entry_ok = True
        for pe in pack_entries:
            ef = Path(pe["entry_target"])
            if not ef.is_file() or ef.is_symlink() or len(ef.read_text(encoding="utf-8").splitlines()) > 40:
                entry_ok = False
        if entry_ok:
            notes.append(f"pack entry cards OK ({len(pack_entries)})")
        else:
            ok = False
            notes.append("pack entry cards incomplete")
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
    parser.add_argument(
        "--install-pack-entry",
        action="append",
        default=[],
        metavar="PACK",
        help="Optional (off by default): generate/update <=40-line host skill entry SKILL.md for a domain pack (e.g. jewelry-rd)",
    )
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
        pack_entry_results = install_pack_entry_cards(
            bundle, host, target_home, args.install_pack_entry, dry_run=args.dry_run
        )

        verify_ok = True
        verify_notes: list[str] = []
        if not args.dry_run and not args.skip_verify:
            verify_ok, verify_notes = verify_installed_targets(bundle, host, target_home, pack_entries=pack_entry_results)

        payload = {
            "ok": verify_ok,
            "mode": "install",
            "version": VERSION,
            "host": host,
            "dry_run": args.dry_run,
            "installed": installed,
            "pack_entries": pack_entry_results,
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
                        if item.get("domain_packs"):
                            print(f"  - Codex 领域包: {item['domain_packs_target']} ({', '.join(item['domain_packs'])})")
                        print(f"  - Codex 子代理: {item['agents_target']} (3 个 .toml)")
                        print(
                            f"  - Codex Hooks: {item['hooks_target']} "
                            f"(已安全增量合并，保留原有 {item['preserved_existing_hook_commands']} 条非 SHIP 钩子)"
                        )
                        print(f"  - 提示: {item['note']}")
                for pe in pack_entry_results:
                    print(f"  - 领域包入口卡 ({pe['host']}/{pe['pack']}): {pe['entry_target']} ({pe['lines']} 行)")
                if verify_notes:
                    print(f"  - 自检结果: {', '.join(verify_notes)}")
            else:
                print(f"{prefix} SHIP {VERSION} install {'preview' if args.dry_run else 'complete'} (host={host})")
                for item in installed:
                    if item["host"] == "antigravity":
                        print(f"  - Antigravity: {item['target']}")
                    else:
                        print(f"  - Codex skill: {item['skill_target']}")
                        if item.get("domain_packs"):
                            print(f"  - Codex domain packs: {item['domain_packs_target']} ({', '.join(item['domain_packs'])})")
                        print(f"  - Codex agents: {item['agents_target']} (3 .toml files)")
                        print(
                            f"  - Codex hooks: {item['hooks_target']} "
                            f"(safely merged; {item['preserved_existing_hook_commands']} non-SHIP hook commands preserved)"
                        )
                        print(f"  - Note: {item['note']}")
                for pe in pack_entry_results:
                    print(f"  - Pack entry card ({pe['host']}/{pe['pack']}): {pe['entry_target']} ({pe['lines']} lines)")
                if verify_notes:
                    print(f"  - Self-check: {', '.join(verify_notes)}")
        return 0 if verify_ok else 1
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
