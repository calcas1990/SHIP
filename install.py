#!/usr/bin/env python3
"""SHIP 1.1.0 transactional cross-host installer, upgrader & safe uninstaller (Python 3 stdlib only).

Driven dynamically by `release-manifest.json` + SemVer + `pack.json` entrypoints (zero hardcoded
pack version string locks). Provides:
  - 6-step atomic upgrade transaction:
      1. Preflight (bundle release-manifest SHA-256, target anti-symlink guard, hooks.json validity)
      2. Pre-upgrade full backup of managed assets + BACKUP-SHA256SUMS into
         `${SHIP_STATE_DIR:-<home>/.local/state/ship}/backups/<ts>-<host>/`
      3. Staged atomic replacement (eliminates mixed-version residue, refreshes all core scripts)
      4. Deprecated managed entrypoint detection & safe cleanup (preserves user-modified files with warning)
      5. Writes `.ship-install-manifest.json` ownership & SHA-256 ledger
      6. Post-install `verify_install.py --installed` check with automatic byte-exact rollback on failure
  - Safe precise `--uninstall` (with optional `--keep-pack-entries`) using dual verification
    (`.ship-install-manifest.json` + `managed-by: ship`): never touches user custom skills,
    custom agents, non-SHIP hooks, or private profiles, and refuses external symlinks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-[A-Za-z0-9.-]+)?$")
FRONTMATTER_RE = re.compile(r"^---\n([\s\S]*?)\n---\n")

CODEX_AGENT_FILES = ("ship-auditor.toml", "ship-researcher.toml", "ship-builder.toml")
PRIVATE_PROFILE_NAMES = ("local-profile.json", ".ship-local-profile.json", "ship-local-profile.json")
CODEX_PRE_TOOL_MATCHER = "Bash|apply_patch|write_file|edit_file"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_frontmatter(md_text: str) -> dict[str, str]:
    m = FRONTMATTER_RE.match(md_text)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def semver_major(ver: str) -> int:
    m = SEMVER_RE.match(str(ver or "").strip())
    if not m:
        raise ValueError(f"非法 SemVer 版本号：{ver}")
    return int(m.group(1))


def resolve_state_dir(target_home: Path, override: str | None = None, explicit_home_passed: bool = False) -> Path:
    if override:
        base = Path(override).expanduser().resolve()
    elif os.environ.get("SHIP_STATE_DIR", "").strip():
        base = Path(os.environ["SHIP_STATE_DIR"].strip()).expanduser().resolve()
    elif explicit_home_passed:
        base = (target_home / ".local/state/ship").resolve()
    elif os.environ.get("XDG_STATE_HOME", "").strip():
        base = (Path(os.environ["XDG_STATE_HOME"].strip()).expanduser() / "ship").resolve()
    else:
        base = (target_home / ".local/state/ship").resolve()
    return base


def ensure_no_symlink_target(path: Path, boundary: Path) -> None:
    """Refuse to follow or overwrite/delete any symlink at target path or its immediate parent."""
    if path.is_symlink():
        raise ValueError(f"[SYMLINK_REFUSED] 目标路径为符号链接，拒绝覆盖或删除：{path}")
    if path.parent.is_symlink():
        raise ValueError(f"[SYMLINK_REFUSED] 目标父目录为符号链接，拒绝写入或删除：{path.parent}")
    # Also check resolved path stays inside boundary if parent exists
    if path.parent.exists():
        res_parent = path.parent.resolve()
        res_bound = boundary.resolve()
        if res_parent != res_bound and res_bound not in res_parent.parents:
            raise ValueError(f"[SYMLINK_ESCAPE] 目标路径越出宿主根目录边界：{path}")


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
    if hooks_path.is_symlink():
        raise ValueError(f"[SYMLINK_REFUSED] hooks.json 不得为符号链接：{hooks_path}")
    if not hooks_path.is_file():
        return {"hooks": {}}
    raw = hooks_path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw) if raw.strip() else {"hooks": {}}
    except json.JSONDecodeError as exc:
        raise ValueError(f"[HOOKS_JSON_CORRUPT] 现有 hooks.json 不是合法 JSON，已 Fail-Closed 中止以保护原配置：{hooks_path} ({exc})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"[HOOKS_JSON_CORRUPT] 现有 hooks.json 顶层不是对象，已中止：{hooks_path}")
    hooks_map = data.get("hooks")
    if hooks_map is None:
        data["hooks"] = {}
    elif not isinstance(hooks_map, dict):
        raise ValueError(f"[HOOKS_JSON_CORRUPT] 现有 hooks.json 的 hooks 字段不是对象，已中止：{hooks_path}")
    return data


def atomic_write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", delete=False
    ) as tmp:
        tmp.write(text)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, target)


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
        atomic_write_text(hooks_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    return data, preserved_count


def remove_ship_from_codex_hooks(hooks_path: Path, dry_run: bool = False) -> int:
    if not hooks_path.exists() and not hooks_path.is_symlink():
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
            atomic_write_text(hooks_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        else:
            hooks_path.unlink(missing_ok=True)
    return removed


def staged_replace_dir(src: Path, dst: Path, boundary: Path, preserve_files: dict[str, bytes] | None = None) -> None:
    """Copy directory into sibling staging folder then swap cleanly to avoid mixed-version residue."""
    ensure_no_symlink_target(dst, boundary)
    dst.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = dst.parent / f".ship-stage-{dst.name}-{os.getpid()}-{secrets.token_hex(4)}"
    old_dir = dst.parent / f".ship-old-{dst.name}-{os.getpid()}-{secrets.token_hex(4)}"
    try:
        shutil.copytree(
            src,
            stage_dir,
            symlinks=False,
            ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"),
        )
        if preserve_files:
            for pname, raw in preserve_files.items():
                (stage_dir / pname).write_bytes(raw)
        if dst.exists():
            os.replace(dst, old_dir)
        os.replace(stage_dir, dst)
        if old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)
    except Exception:
        if not dst.exists() and old_dir.exists():
            try:
                os.replace(old_dir, dst)
            except OSError:
                pass
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise


def load_release_manifest(bundle: Path) -> dict:
    rm_path = bundle / "release-manifest.json"
    if not rm_path.is_file() or rm_path.is_symlink():
        raise FileNotFoundError(f"[PREFLIGHT_FAILED] 源包缺少合法的 release-manifest.json：{rm_path}")
    rm = json.loads(rm_path.read_text(encoding="utf-8"))
    if not isinstance(rm, dict) or not isinstance(rm.get("components"), dict) or not isinstance(rm.get("files"), dict):
        raise ValueError("[PREFLIGHT_FAILED] release-manifest.json 结构损坏")
    semver_major(str(rm.get("releaseVersion") or ""))
    semver_major(str(rm["components"].get("core") or ""))
    return rm


def manifest_file_map(raw_section) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(raw_section, dict):
        for rel, digest in raw_section.items():
            if isinstance(digest, str):
                out[str(rel)] = digest
    elif isinstance(raw_section, list):
        for row in raw_section:
            if isinstance(row, dict) and isinstance(row.get("path"), str) and isinstance(row.get("sha256"), str):
                out[row["path"]] = row["sha256"]
    return out


def preflight_source_edition(bundle: Path, rm: dict, host: str) -> None:
    ed_keys = ["editions/antigravity", "editions/codex"] if host == "all" else [f"editions/{host}"]
    for ek in ed_keys:
        fmap = manifest_file_map((rm.get("files") or {}).get(ek))
        if not fmap:
            raise ValueError(f"[PREFLIGHT_FAILED] release-manifest.json 缺少 files.{ek}")
        ed_dir = bundle / ek
        if not ed_dir.is_dir():
            raise FileNotFoundError(f"[PREFLIGHT_FAILED] 源包缺少目录：{ed_dir}")
        for rel, exp_h in fmap.items():
            fp = ed_dir / rel
            if fp.is_symlink() or not fp.is_file():
                raise ValueError(f"[PREFLIGHT_FAILED] 源包文件缺失或为软链：{ek}/{rel}")
            if sha256_file(fp) != exp_h:
                raise ValueError(f"[PREFLIGHT_FAILED] 源包文件摘要损坏：{ek}/{rel}")


def render_jewelry_entry(key: str, pack_dir: Path, pack_version: str = "2.0.0") -> str:
    labels = dict(
        L0="珠宝研发范围、交付、套餐及制稿",
        A="市场与风险",
        B="商品与经营",
        C="母题与审美",
        D="设计与工程",
        E="包装与陈列",
        F="影像",
        G="宣发与商务",
    )
    name = "jewelry-rd" if key == "L0" else "jewelry-rd-" + key.lower()
    base = pack_dir.as_posix()
    lines = [
        "---",
        f"name: {name}",
        f'description: "仅在珠宝或首饰任务使用。{labels[key]}"',
        "managed-by: ship",
        f'pack-version: "{pack_version}"',
        "---",
        "",
        f"# {labels[key]}",
        "",
        f"加载 {base}/entry/{key}.md。",
        f"先核 {base}/entry/L0.md 的范围和排除项。",
        f"路由命令为 python3 -I -B {base}/scripts/jewelry_v2.py route job.json。",
        "软件、课件和其他领域不触发。只取获选单卡，不连跑前置，不自动发布。",
    ]
    if key == "L0":
        lines.extend([
            "",
            f"总纲 {base}/README.md。以下旧工具仅作兼容调用，不增加宿主技能。",
            "负向排除包括软件、非首饰模型、课件、自动发布及越权代办。",
            "先反查交付物、排除项与同版签据。有争议的范围退回重签。",
            "七群编号依次为 A 市场、B 商品、C 母题、D 工程、E 陈列、F 影像、G 宣发。",
            "按需查 references/v2/production.md 的工艺、CAD、设计、营销与单份七章提案复验（旧 06 双版仅只读兼容）。",
            "门店 VI-SI、摄影配搭、材质比样及图槽回填按需读取 references/v2/visual.md。",
            "行业标准权威表为 references/standards-registry.json，通用角色表为 references/v2/roles.json。",
            "阶段参考入口为 skills/01-market-research/SKILL.md 至 skills/07-deck-composer/SKILL.md。",
            "内部参考为 project-layout.md、ppt-deck-blueprints.json。",
            "影像按 3d-video-turntable-spec.md 与 high-fidelity-media-lock.md 验件。",
            "核价和审图用 jewelry_weight_bom.py、blender_jewelry_audit.py。",
            "纯音乐展示片和媒体验收用 blender_video_reel.py、jewelry_media_audit.py。",
            "制稿用 jewelry_deck_plan.py、jewelry_pptx_build.py、jewelry_deck_qa.py。",
            "保留 jewelry_gate_check.py 的独立验收，计算结果不授予生产权。",
        ])
    return "\n".join(lines) + "\n"


def render_pack_entry_card(pack_name: str, pack_meta: dict, host_pack_dir: Path, entry_key: str = "L0") -> str:
    """Data-driven <=40-line real SKILL.md entry card with managed-by: ship metadata."""
    p = host_pack_dir.as_posix()
    pver = str(pack_meta.get("version") or ("2.0.0" if pack_name == "jewelry-rd" else "1.0.0"))
    major = semver_major(pver)
    entrypoints = pack_meta.get("entrypoints") or []

    if pack_name == "jewelry-rd" and (major >= 2 or not pack_meta):
        return render_jewelry_entry(entry_key, host_pack_dir, pver)

    summary = str(pack_meta.get("summary", f"SHIP optional domain pack {pack_name}")).replace('"', "'")
    skill_name = pack_name if entry_key == "L0" else f"{pack_name}-{entry_key.lower()}"
    source_entry = next((e for e in entrypoints if Path(str(e)).stem == entry_key), "README.md")
    lines = [
        "---",
        f"name: {skill_name}",
        f'description: "{summary}"',
        "managed-by: ship",
        f'pack-version: "{pver}"',
        "---",
        "",
        f"# SHIP `{skill_name}` · 领域包入口",
        "",
        f"- **入口文档**：`{p}/{source_entry}`",
        f"- **总纲文档**：`{p}/README.md`",
        f"- **元数据清单**：`{p}/pack.json`",
    ]
    return "\n".join(lines) + "\n"


def plan_pack_entrypoints(bundle: Path, host: str, home: Path, pack_entries: list[str]) -> list[dict]:
    """Resolve all planned entrypoint cards dynamically from pack.json (no fixed version equality checks)."""
    seen: list[str] = []
    for raw in pack_entries:
        for item in raw.split(","):
            pname = item.strip()
            if pname and pname not in seen:
                seen.append(pname)

    planned: list[dict] = []
    for pname in seen:
        src_pack = bundle / "domain-packs" / pname
        pack_json = src_pack / "pack.json"
        if not pack_json.is_file():
            raise FileNotFoundError(f"未找到指定领域包或其 pack.json：{pname}")
        pack_meta = json.loads(pack_json.read_text(encoding="utf-8"))
        pver = str(pack_meta.get("version") or "1.0.0")
        major = semver_major(pver)
        raw_eps = pack_meta.get("entrypoints") or []
        keys = [Path(str(e)).stem for e in raw_eps] if (major >= 2 and raw_eps) else ["L0"]

        host_targets: list[tuple[str, Path, Path, Path]] = []
        if host in ("antigravity", "all"):
            host_targets.append((
                "antigravity",
                home / ".gemini/config/skills",
                home / ".gemini/config/plugins/ship/domain-packs" / pname,
                home / ".gemini",
            ))
        if host in ("codex", "all"):
            host_targets.append((
                "codex",
                home / ".codex/skills",
                home / ".codex/domain-packs" / pname,
                home / ".codex",
            ))

        for hname, skills_root, host_pack_dir, boundary in host_targets:
            for key in keys:
                skill_slug = pname if key == "L0" else f"{pname}-{key.lower()}"
                target_file = skills_root / skill_slug / "SKILL.md"
                content = render_pack_entry_card(pname, pack_meta, host_pack_dir, entry_key=key)
                if len(content.splitlines()) > 40 or len(content.encode("utf-8")) > 9500:
                    raise ValueError(f"领域包入口卡超过预算（<=40行/<=9500B）：{pname}/{key}")
                planned.append({
                    "host": hname,
                    "pack": pname,
                    "pack_version": pver,
                    "key": key,
                    "skill_name": skill_slug,
                    "entry_target": target_file,
                    "host_pack_dir": host_pack_dir,
                    "boundary": boundary,
                    "content": content,
                    "lines": len(content.splitlines()),
                })
    return planned


def _is_ship_managed_skill_file(skill_md: Path) -> bool:
    if skill_md.is_symlink() or not skill_md.is_file():
        return False
    fm = parse_frontmatter(skill_md.read_text(encoding="utf-8", errors="replace"))
    return fm.get("managed-by") == "ship"


def _load_existing_install_manifest(host: str, home: Path) -> dict | None:
    if host == "antigravity":
        mp = home / ".gemini/config/plugins/ship/.ship-install-manifest.json"
    else:
        mp = home / ".codex/skills/ship/.ship-install-manifest.json"
    if mp.is_file() and not mp.is_symlink():
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _collect_backup_targets(
    host: str,
    home: Path,
    rm: dict,
    planned_eps: list[dict],
) -> list[tuple[str, Path, bool]]:
    """Collect (logical_id, abs_path, is_dir) for every path that may be touched during install/upgrade."""
    items: list[tuple[str, Path, bool]] = []
    seen_paths: set[Path] = set()

    def _add(logical_id: str, p: Path, is_dir: bool):
        if p not in seen_paths:
            seen_paths.add(p)
            items.append((logical_id, p, is_dir))

    if host in ("antigravity", "all"):
        _add("antigravity_plugin", home / ".gemini/config/plugins/ship", True)
        old_m = _load_existing_install_manifest("antigravity", home)
        if old_m:
            for ep_str in (old_m.get("managedEntrypoints") or {}).keys():
                _add(f"agy_old_ep_{Path(ep_str).parent.name}", Path(ep_str).parent, True)
        for dep in rm.get("deprecatedEntries") or []:
            _add(f"agy_dep_ep_{dep}", home / ".gemini/config/skills" / str(dep), True)

    if host in ("codex", "all"):
        cx = home / ".codex"
        _add("codex_skill_ship", cx / "skills/ship", True)
        _add("codex_hooks_json", cx / "hooks.json", False)
        for ag in CODEX_AGENT_FILES:
            _add(f"codex_agent_{ag}", cx / "agents" / ag, False)
        for pname in (rm.get("components") or {}).keys():
            if pname not in ("core", "installer", "localProfileSchema", "truthSchema", "tokens"):
                _add(f"codex_pack_{pname}", cx / "domain-packs" / pname, True)
        old_m = _load_existing_install_manifest("codex", home)
        if old_m:
            for ep_str in (old_m.get("managedEntrypoints") or {}).keys():
                _add(f"cx_old_ep_{Path(ep_str).parent.name}", Path(ep_str).parent, True)
        for dep in rm.get("deprecatedEntries") or []:
            _add(f"cx_dep_ep_{dep}", cx / "skills" / str(dep), True)

    for pe in planned_eps:
        ep_dir = pe["entry_target"].parent
        _add(f"ep_{pe['host']}_{pe['skill_name']}", ep_dir, True)

    return items


def create_pre_upgrade_backup(
    backup_root: Path,
    targets: list[tuple[str, Path, bool]],
) -> dict:
    """Create full pre-upgrade backup + BACKUP-SHA256SUMS + backup-meta.json."""
    backup_root.mkdir(parents=True, exist_ok=True)
    files_dir = backup_root / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    checksum_lines: list[str] = []
    meta_records: list[dict] = []

    for lid, target_p, is_dir in targets:
        existed = target_p.exists() and not target_p.is_symlink()
        rec = {
            "id": lid,
            "target": str(target_p),
            "is_dir": is_dir,
            "existed": existed,
            "backup_rel": None,
        }
        if existed:
            dst_b = files_dir / lid
            if is_dir:
                shutil.copytree(
                    target_p,
                    dst_b,
                    symlinks=False,
                    ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"),
                )
                for fp in sorted(dst_b.rglob("*")):
                    if fp.is_file():
                        rel = fp.relative_to(backup_root).as_posix()
                        checksum_lines.append(f"{sha256_file(fp)}  {rel}")
            else:
                dst_b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target_p, dst_b)
                rel = dst_b.relative_to(backup_root).as_posix()
                checksum_lines.append(f"{sha256_file(dst_b)}  {rel}")
            rec["backup_rel"] = dst_b.relative_to(backup_root).as_posix()
        meta_records.append(rec)

    sums_path = backup_root / "BACKUP-SHA256SUMS"
    sums_path.write_text("\n".join(checksum_lines) + ("\n" if checksum_lines else ""), encoding="utf-8")
    meta = {
        "schemaVersion": "1.0.0",
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "backupRoot": str(backup_root),
        "checksumCount": len(checksum_lines),
        "records": meta_records,
    }
    (backup_root / "backup-meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def verify_backup_checksums(backup_root: Path) -> None:
    sums_path = backup_root / "BACKUP-SHA256SUMS"
    if not sums_path.is_file():
        raise RuntimeError(f"备份校验清单缺失：{sums_path}")
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        exp_hash, rel = line.split("  ", 1)
        fp = backup_root / rel
        if not fp.is_file() or sha256_file(fp) != exp_hash:
            raise RuntimeError(f"备份文件完整性损坏：{rel}")


def rollback_from_backup(backup_root: Path) -> dict:
    """Verify BACKUP-SHA256SUMS, restore all pre-upgrade targets byte-for-byte, and verify restored hashes."""
    verify_backup_checksums(backup_root)
    meta = json.loads((backup_root / "backup-meta.json").read_text(encoding="utf-8"))
    restored = 0
    removed_new = 0

    for rec in meta["records"]:
        target_p = Path(rec["target"])
        is_dir = bool(rec["is_dir"])
        if rec["existed"]:
            src_b = backup_root / rec["backup_rel"]
            if target_p.exists() or target_p.is_symlink():
                if target_p.is_dir() and not target_p.is_symlink():
                    shutil.rmtree(target_p)
                else:
                    target_p.unlink()
            target_p.parent.mkdir(parents=True, exist_ok=True)
            if is_dir:
                shutil.copytree(src_b, target_p, symlinks=False)
                # Verify byte-exact match
                for fp in sorted(src_b.rglob("*")):
                    if fp.is_file():
                        rel = fp.relative_to(src_b)
                        if sha256_file(target_p / rel) != sha256_file(fp):
                            raise RuntimeError(f"回滚校验失败：{target_p / rel}")
            else:
                shutil.copy2(src_b, target_p)
                if sha256_file(target_p) != sha256_file(src_b):
                    raise RuntimeError(f"回滚校验失败：{target_p}")
            restored += 1
        else:
            if target_p.exists() and not target_p.is_symlink():
                if is_dir and target_p.is_dir():
                    shutil.rmtree(target_p)
                elif target_p.is_file():
                    target_p.unlink()
                removed_new += 1

    return {"rolled_back": True, "restored_targets": restored, "removed_new_targets": removed_new}


def _cleanup_deprecated_entrypoints(
    host: str,
    home: Path,
    old_manifest: dict | None,
    rm: dict,
    new_ep_paths: set[str],
    dry_run: bool,
) -> tuple[list[str], list[str]]:
    """Safely remove deprecated SHIP-managed entrypoints; preserve user-modified ones with warning."""
    removed: list[str] = []
    warnings: list[str] = []
    skills_root = home / (".gemini/config/skills" if host == "antigravity" else ".codex/skills")
    boundary = home / (".gemini" if host == "antigravity" else ".codex")

    candidates: dict[str, dict] = {}
    new_ep_resolved = {str(Path(p).resolve()) for p in new_ep_paths}
    if old_manifest:
        for ep_str, ep_info in (old_manifest.get("managedEntrypoints") or {}).items():
            try:
                norm_key = str(Path(ep_str).resolve()) if not Path(ep_str).is_symlink() else str(Path(ep_str))
            except OSError:
                norm_key = str(ep_str)
            if norm_key not in new_ep_resolved:
                candidates[norm_key] = ep_info if isinstance(ep_info, dict) else {}
    for dep_name in rm.get("deprecatedEntries") or []:
        dep_path = skills_root / str(dep_name) / "SKILL.md"
        try:
            norm_key = str(dep_path.resolve()) if not dep_path.is_symlink() else str(dep_path)
        except OSError:
            norm_key = str(dep_path)
        if norm_key not in new_ep_resolved and norm_key not in candidates:
            candidates[norm_key] = {}

    for ep_str, ep_info in sorted(candidates.items()):
        ep_p = Path(ep_str)
        if not ep_p.exists() and not ep_p.is_symlink():
            continue
        if ep_p.is_symlink() or ep_p.parent.is_symlink():
            warnings.append(f"[DEPRECATED_SKIP_SYMLINK] 跳过符号链接废弃入口：{ep_p}")
            continue
        try:
            ensure_no_symlink_target(ep_p, boundary)
        except ValueError:
            warnings.append(f"[DEPRECATED_SKIP_ESCAPE] 跳过越界废弃入口：{ep_p}")
            continue
        if not _is_ship_managed_skill_file(ep_p):
            warnings.append(f"[DEPRECATED_PRESERVED_UNMANAGED] 保留无 managed-by: ship 标记的旧入口：{ep_p.parent.name}")
            continue
        expected_sha = ep_info.get("sha256")
        if expected_sha and sha256_file(ep_p) != expected_sha:
            warnings.append(
                f"[DEPRECATED_PRESERVED_USER_MODIFIED] 旧受管入口 {ep_p.parent.name} 已被用户手工修改，已安全保留请手动核查"
            )
            continue
        if not dry_run:
            ep_p.unlink()
            try:
                if ep_p.parent.is_dir() and not any(ep_p.parent.iterdir()):
                    ep_p.parent.rmdir()
            except OSError:
                pass
        removed.append(ep_str)
    return removed, warnings


def _collect_managed_files_hashes(base_dir: Path, root_for_rel: Path, exclude: set[str] | None = None) -> dict[str, str]:
    excl = exclude or set()
    out: dict[str, str] = {}
    if not base_dir.is_dir():
        return out
    for fp in sorted(base_dir.rglob("*")):
        if not fp.is_file() or fp.is_symlink() or fp.name == ".DS_Store" or "__pycache__" in fp.parts:
            continue
        rel = fp.relative_to(root_for_rel).as_posix()
        if rel in excl or fp.name in PRIVATE_PROFILE_NAMES:
            continue
        out[rel] = sha256_file(fp)
    return out


def install_antigravity(
    bundle: Path,
    home: Path,
    rm: dict,
    planned_eps: list[dict],
    old_manifest: dict | None,
    dry_run: bool,
    lang: str,
) -> dict:
    src = bundle / "editions/antigravity"
    if not src.is_dir():
        raise FileNotFoundError(f"缺少 Antigravity 满血版目录：{src}")
    boundary = home / ".gemini"
    dst = boundary / "config/plugins/ship"
    ensure_no_symlink_target(dst, boundary)

    agy_eps = [pe for pe in planned_eps if pe["host"] == "antigravity"]
    for pe in agy_eps:
        ensure_no_symlink_target(pe["entry_target"], boundary)

    preserved_profiles: list[str] = []
    if dry_run:
        return {
            "host": "antigravity",
            "target": str(dst),
            "dry_run": True,
            "preserved_profiles": preserved_profiles,
            "entrypoints": [str(pe["entry_target"]) for pe in agy_eps],
        }

    saved: dict[str, bytes] = {}
    if dst.is_dir():
        for pname in PRIVATE_PROFILE_NAMES:
            pf = dst / pname
            if pf.is_file() and not pf.is_symlink():
                saved[pname] = pf.read_bytes()
                preserved_profiles.append(pname)

    staged_replace_dir(src, dst, boundary, preserve_files=saved)

    if os.environ.get("SHIP_INSTALL_INJECT_FAIL") == "mid_copy":
        raise RuntimeError("[INJECTED_FAILURE] 模拟安装中途写入故障")

    # Write managed entrypoints
    written_eps: dict[str, dict] = {}
    for pe in agy_eps:
        ef = pe["entry_target"]
        ensure_no_symlink_target(ef, boundary)
        atomic_write_text(ef, pe["content"])
        written_eps[str(ef)] = {
            "pack": pe["pack"],
            "packVersion": pe["pack_version"],
            "skillName": pe["skill_name"],
            "sha256": sha256_file(ef),
        }

    removed_dep, dep_warnings = _cleanup_deprecated_entrypoints(
        "antigravity", home, old_manifest, rm, set(written_eps.keys()), dry_run=False
    )

    managed_files = _collect_managed_files_hashes(dst, dst, exclude={".ship-install-manifest.json"})
    install_manifest = {
        "schemaVersion": "1.0.0",
        "managedBy": "ship",
        "host": "antigravity",
        "installerVersion": VERSION,
        "releaseVersion": rm["releaseVersion"],
        "components": rm["components"],
        "installedAt": datetime.now(timezone.utc).isoformat(),
        "managedPacks": sorted(
            p.name for p in (dst / "domain-packs").iterdir() if p.is_dir() and (p / "pack.json").is_file()
        ) if (dst / "domain-packs").is_dir() else [],
        "managedFiles": managed_files,
        "managedEntrypoints": written_eps,
    }
    atomic_write_text(dst / ".ship-install-manifest.json", json.dumps(install_manifest, ensure_ascii=False, indent=2) + "\n")

    return {
        "host": "antigravity",
        "target": str(dst),
        "dry_run": False,
        "preserved_profiles": preserved_profiles,
        "entrypoints": list(written_eps.keys()),
        "removed_deprecated_entrypoints": removed_dep,
        "warnings": dep_warnings,
        "note": (
            "重启/刷新 Antigravity 后自动生效"
            if lang == "zh"
            else "Reload/restart Antigravity to activate the updated plugin"
        ),
    }


def install_codex(
    bundle: Path,
    home: Path,
    rm: dict,
    planned_eps: list[dict],
    old_manifest: dict | None,
    dry_run: bool,
    lang: str,
) -> dict:
    src = bundle / "editions/codex"
    if not src.is_dir():
        raise FileNotFoundError(f"缺少 Codex 满血版目录：{src}")

    codex_home = home / ".codex"
    skill_dst = codex_home / "skills/ship"
    packs_dst = codex_home / "domain-packs"
    agents_dst = codex_home / "agents"
    hooks_dst = codex_home / "hooks.json"

    ensure_no_symlink_target(skill_dst, codex_home)
    ensure_no_symlink_target(hooks_dst, codex_home)
    for ag_name in CODEX_AGENT_FILES:
        ensure_no_symlink_target(agents_dst / ag_name, codex_home)

    cx_eps = [pe for pe in planned_eps if pe["host"] == "codex"]
    for pe in cx_eps:
        ensure_no_symlink_target(pe["entry_target"], codex_home)

    # Validate hooks.json BEFORE touching anything (Fail-Closed even on --dry-run)
    _, preserved_hooks = merge_codex_hooks(hooks_dst, dry_run=dry_run)

    src_packs = src / "domain-packs"
    pack_names = sorted(
        p.name for p in src_packs.iterdir()
        if p.is_dir() and not p.name.startswith(".") and (p / "pack.json").is_file()
    ) if src_packs.is_dir() else []
    for pname in pack_names:
        ensure_no_symlink_target(packs_dst / pname, codex_home)

    if dry_run:
        return {
            "host": "codex",
            "skill_target": str(skill_dst),
            "domain_packs_target": str(packs_dst),
            "domain_packs": pack_names,
            "agents_target": str(agents_dst),
            "hooks_target": str(hooks_dst),
            "preserved_existing_hook_commands": preserved_hooks,
            "entrypoints": [str(pe["entry_target"]) for pe in cx_eps],
            "dry_run": True,
        }

    # Build a clean staged ship skill tree containing refreshed scripts/*.py
    with tempfile.TemporaryDirectory(prefix="ship-codex-stage-") as td:
        staged_skill = Path(td) / "ship"
        shutil.copytree(
            src / "skills/ship",
            staged_skill,
            symlinks=False,
            ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"),
        )
        dst_scripts = staged_skill / "scripts"
        dst_scripts.mkdir(parents=True, exist_ok=True)
        for py_f in sorted((src / "scripts").glob("*.py")):
            shutil.copy2(py_f, dst_scripts / py_f.name)
        staged_replace_dir(staged_skill, skill_dst, codex_home)

    if os.environ.get("SHIP_INSTALL_INJECT_FAIL") == "mid_copy":
        raise RuntimeError("[INJECTED_FAILURE] 模拟 Codex 安装中途写入故障")

    if pack_names:
        packs_dst.mkdir(parents=True, exist_ok=True)
        for pname in pack_names:
            staged_replace_dir(src_packs / pname, packs_dst / pname, codex_home)

    agents_dst.mkdir(parents=True, exist_ok=True)
    for ag_name in CODEX_AGENT_FILES:
        ag_src = src / "agents" / ag_name
        if not ag_src.is_file():
            raise FileNotFoundError(f"缺少 Codex 子代理文件：{ag_src}")
        atomic_write_text(agents_dst / ag_name, ag_src.read_text(encoding="utf-8"))

    written_eps: dict[str, dict] = {}
    for pe in cx_eps:
        ef = pe["entry_target"]
        ensure_no_symlink_target(ef, codex_home)
        atomic_write_text(ef, pe["content"])
        written_eps[str(ef)] = {
            "pack": pe["pack"],
            "packVersion": pe["pack_version"],
            "skillName": pe["skill_name"],
            "sha256": sha256_file(ef),
        }

    removed_dep, dep_warnings = _cleanup_deprecated_entrypoints(
        "codex", home, old_manifest, rm, set(written_eps.keys()), dry_run=False
    )

    # Record managed files hashes relative to ~/.codex
    managed_files: dict[str, str] = {}
    managed_files.update(_collect_managed_files_hashes(skill_dst, codex_home, exclude={"skills/ship/.ship-install-manifest.json"}))
    for pname in pack_names:
        managed_files.update(_collect_managed_files_hashes(packs_dst / pname, codex_home))
    for ag_name in CODEX_AGENT_FILES:
        ag_p = agents_dst / ag_name
        if ag_p.is_file():
            managed_files[f"agents/{ag_name}"] = sha256_file(ag_p)

    install_manifest = {
        "schemaVersion": "1.0.0",
        "managedBy": "ship",
        "host": "codex",
        "installerVersion": VERSION,
        "releaseVersion": rm["releaseVersion"],
        "components": rm["components"],
        "installedAt": datetime.now(timezone.utc).isoformat(),
        "managedPacks": pack_names,
        "managedAgents": list(CODEX_AGENT_FILES),
        "managedFiles": managed_files,
        "managedEntrypoints": written_eps,
    }
    atomic_write_text(skill_dst / ".ship-install-manifest.json", json.dumps(install_manifest, ensure_ascii=False, indent=2) + "\n")

    return {
        "host": "codex",
        "skill_target": str(skill_dst),
        "domain_packs_target": str(packs_dst),
        "domain_packs": pack_names,
        "agents_target": str(agents_dst),
        "hooks_target": str(hooks_dst),
        "preserved_existing_hook_commands": preserved_hooks,
        "entrypoints": list(written_eps.keys()),
        "removed_deprecated_entrypoints": removed_dep,
        "warnings": dep_warnings,
        "dry_run": False,
        "note": (
            "已保留原有其他 Hooks；也可直接将 editions/codex/ 作为 Codex 插件目录挂载。"
            if lang == "zh"
            else "Existing non-SHIP hooks preserved. You can also load editions/codex/ directly as a Codex plugin directory."
        ),
    }


def _safe_remove_managed_entrypoints(
    host: str,
    home: Path,
    manifest: dict | None,
    dry_run: bool,
) -> tuple[list[str], list[str]]:
    """Remove only SHIP-managed entrypoints (dual verified via manifest + managed-by: ship; refuses symlinks)."""
    removed: list[str] = []
    warnings: list[str] = []
    skills_root = home / (".gemini/config/skills" if host == "antigravity" else ".codex/skills")
    boundary = home / (".gemini" if host == "antigravity" else ".codex")

    ep_paths: list[Path] = []
    if manifest and isinstance(manifest.get("managedEntrypoints"), dict):
        ep_paths.extend(Path(p) for p in manifest["managedEntrypoints"].keys())
    elif skills_root.is_dir():
        # Legacy fallback: only consider skills explicitly stamped with `managed-by: ship`
        for sd in sorted(skills_root.iterdir()):
            if sd.is_dir() and not sd.is_symlink():
                sm = sd / "SKILL.md"
                if _is_ship_managed_skill_file(sm):
                    ep_paths.append(sm)

    seen: set[Path] = set()
    for ep_p in ep_paths:
        if ep_p in seen:
            continue
        seen.add(ep_p)
        if not ep_p.exists() and not ep_p.is_symlink():
            continue
        ensure_no_symlink_target(ep_p, boundary)
        if not _is_ship_managed_skill_file(ep_p):
            warnings.append(f"[UNINSTALL_PRESERVED_UNMANAGED] 跳过非 SHIP 受管技能：{ep_p.parent.name}")
            continue
        if not dry_run:
            ep_p.unlink()
            try:
                if ep_p.parent.is_dir() and not any(ep_p.parent.iterdir()):
                    ep_p.parent.rmdir()
            except OSError:
                pass
        removed.append(str(ep_p))
    return removed, warnings


def uninstall_host(host: str, home: Path, dry_run: bool, keep_pack_entries: bool = False) -> list[dict]:
    results = []
    if host in ("antigravity", "all"):
        boundary = home / ".gemini"
        agy_dst = boundary / "config/plugins/ship"
        old_m = _load_existing_install_manifest("antigravity", home)
        if agy_dst.is_symlink():
            raise ValueError(f"[SYMLINK_REFUSED] 拒绝删除符号链接：{agy_dst}")

        removed_eps: list[str] = []
        ep_warns: list[str] = []
        if not keep_pack_entries:
            removed_eps, ep_warns = _safe_remove_managed_entrypoints("antigravity", home, old_m, dry_run=dry_run)

        existed = agy_dst.exists()
        preserved_profiles: list[str] = []
        if existed and not dry_run:
            saved_profiles: dict[str, bytes] = {}
            if agy_dst.is_dir():
                for pname in PRIVATE_PROFILE_NAMES:
                    pf = agy_dst / pname
                    if pf.is_file() and not pf.is_symlink():
                        saved_profiles[pname] = pf.read_bytes()
                        preserved_profiles.append(pname)
                shutil.rmtree(agy_dst)
                if saved_profiles:
                    agy_dst.mkdir(parents=True, exist_ok=True)
                    for pname, raw in saved_profiles.items():
                        (agy_dst / pname).write_bytes(raw)
            else:
                agy_dst.unlink()
        results.append({
            "host": "antigravity",
            "removed": existed,
            "target": str(agy_dst),
            "removed_entrypoints": removed_eps,
            "kept_pack_entries": keep_pack_entries,
            "preserved_profiles": preserved_profiles,
            "warnings": ep_warns,
            "dry_run": dry_run,
        })

    if host in ("codex", "all"):
        codex_home = home / ".codex"
        skill_dst = codex_home / "skills/ship"
        packs_dst = codex_home / "domain-packs"
        agents_dst = codex_home / "agents"
        hooks_dst = codex_home / "hooks.json"

        # Fail-Closed check on hooks.json FIRST before deleting anything
        if hooks_dst.exists() or hooks_dst.is_symlink():
            load_codex_hooks_json(hooks_dst)

        old_m = _load_existing_install_manifest("codex", home)
        if skill_dst.is_symlink():
            raise ValueError(f"[SYMLINK_REFUSED] 拒绝删除符号链接：{skill_dst}")

        removed_eps = []
        ep_warns = []
        if not keep_pack_entries:
            removed_eps, ep_warns = _safe_remove_managed_entrypoints("codex", home, old_m, dry_run=dry_run)

        removed_skill = False
        if skill_dst.exists():
            removed_skill = True
            if not dry_run:
                shutil.rmtree(skill_dst) if skill_dst.is_dir() else skill_dst.unlink()

        removed_packs: list[str] = []
        managed_packs = list(old_m.get("managedPacks") or []) if old_m else []
        for pname in managed_packs:
            pdir = packs_dst / pname
            if pdir.is_symlink():
                raise ValueError(f"[SYMLINK_REFUSED] 拒绝删除符号链接领域包：{pdir}")
            if pdir.is_dir():
                removed_packs.append(pname)
                if not dry_run:
                    shutil.rmtree(pdir)

        removed_agents = []
        for ag_name in CODEX_AGENT_FILES:
            af = agents_dst / ag_name
            if af.is_symlink():
                raise ValueError(f"[SYMLINK_REFUSED] 拒绝删除符号链接子代理：{af}")
            if af.exists():
                removed_agents.append(ag_name)
                if not dry_run:
                    af.unlink()

        removed_hooks = remove_ship_from_codex_hooks(hooks_dst, dry_run=dry_run)
        results.append({
            "host": "codex",
            "removed_skill": removed_skill,
            "removed_packs": removed_packs,
            "removed_agents": removed_agents,
            "removed_entrypoints": removed_eps,
            "kept_pack_entries": keep_pack_entries,
            "removed_hook_commands": removed_hooks,
            "warnings": ep_warns,
            "dry_run": dry_run,
        })
    return results


def prompt_interactive_host(lang: str) -> str:
    if lang == "zh":
        print(f"\n=== SHIP 安装器 v{VERSION} ===")
        print("  1) Antigravity 满血原生版（~/.gemini/config/plugins/ship）")
        print("  2) Codex 满血原生版（~/.codex/skills/ship + agents/*.toml + 安全合并 hooks.json）")
        print("  3) 全部安装（推荐 / Antigravity + Codex）")
        choice = input("请选择 [1/2/3，回车默认 3]: ").strip() or "3"
    else:
        print(f"\n=== SHIP Installer v{VERSION} ===")
        print("  1) Antigravity native edition (~/.gemini/config/plugins/ship)")
        print("  2) Codex native edition (~/.codex/skills/ship + agents/*.toml + safe hooks.json merge)")
        print("  3) Install both (recommended)")
        choice = input("Select [1/2/3, default 3]: ").strip() or "3"
    mapping = {"1": "antigravity", "2": "codex", "3": "all"}
    if choice not in mapping:
        raise ValueError(f"无效选项：{choice}")
    return mapping[choice]


def verify_installed_targets(bundle: Path, host: str, home: Path) -> tuple[bool, list[str]]:
    if os.environ.get("SHIP_INSTALL_INJECT_FAIL") == "post_verify":
        return False, ["[INJECTED_FAILURE] 模拟安装后验真失败以触发事务回滚"]

    ver_script = bundle / "scripts/verify_install.py"
    if not ver_script.is_file():
        return False, ["缺少 scripts/verify_install.py"]
    r = subprocess.run(
        [
            sys.executable, "-B", str(ver_script),
            "--installed",
            "--host", host,
            "--home", str(home),
            "--bundle", str(bundle),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        detail = (r.stdout or r.stderr).strip()
        return False, [f"verify_install --installed failed: {detail[:400]}"]
    return True, ["verify_install --installed PASS (SHA-256 + entrypoints + hooks + zero mixed versions)"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description=f"SHIP transactional cross-host installer v{VERSION} (Antigravity / Codex / All).",
    )
    parser.add_argument("--host", choices=["antigravity", "codex", "all"], default=None, help="Target host(s)")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying host directories")
    parser.add_argument("--uninstall", action="store_true", help="Safely remove SHIP-managed files, entrypoints & hooks")
    parser.add_argument("--keep-pack-entries", action="store_true", help="With --uninstall: preserve managed domain-pack entry cards")
    parser.add_argument("--home", default=None, help="Override target $HOME directory (for isolated simulation/tests)")
    parser.add_argument("--state-dir", default=None, help="Override backup state dir (default: ~/.local/state/ship)")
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
    explicit_home = args.home is not None
    target_home = Path(args.home).expanduser().resolve() if explicit_home else Path.home().resolve()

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
            actions = uninstall_host(host, target_home, dry_run=args.dry_run, keep_pack_entries=args.keep_pack_entries)
            payload = {
                "ok": True,
                "mode": "uninstall",
                "installerVersion": VERSION,
                "host": host,
                "dry_run": args.dry_run,
                "keep_pack_entries": args.keep_pack_entries,
                "actions": actions,
            }
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                prefix = "[DRY-RUN]" if args.dry_run else "[OK]"
                label = "已完成 SHIP 精准安全卸载（保留用户自定义技能与非 SHIP 配置）" if args.lang == "zh" else "SHIP safely uninstalled (user skills & non-SHIP configs preserved)"
                print(f"{prefix} {label}: host={host}")
            return 0

        # Step 1: Preflight source release-manifest & planned entrypoints
        rm = load_release_manifest(bundle)
        preflight_source_edition(bundle, rm, host)
        planned_eps = plan_pack_entrypoints(bundle, host, target_home, args.install_pack_entry)

        # Target symlink & hooks.json preflight before creating backups or touching anything
        if host in ("antigravity", "all"):
            ensure_no_symlink_target(target_home / ".gemini/config/plugins/ship", target_home / ".gemini")
            for pe in [x for x in planned_eps if x["host"] == "antigravity"]:
                ensure_no_symlink_target(pe["entry_target"], target_home / ".gemini")
        if host in ("codex", "all"):
            cx = target_home / ".codex"
            ensure_no_symlink_target(cx / "skills/ship", cx)
            ensure_no_symlink_target(cx / "hooks.json", cx)
            load_codex_hooks_json(cx / "hooks.json")
            for ag in CODEX_AGENT_FILES:
                ensure_no_symlink_target(cx / "agents" / ag, cx)
            for pe in [x for x in planned_eps if x["host"] == "codex"]:
                ensure_no_symlink_target(pe["entry_target"], cx)

        old_agy_manifest = _load_existing_install_manifest("antigravity", target_home) if host in ("antigravity", "all") else None
        old_cx_manifest = _load_existing_install_manifest("codex", target_home) if host in ("codex", "all") else None

        # Step 2: Pre-upgrade full backup with BACKUP-SHA256SUMS (skipped only on --dry-run)
        backup_dir: Path | None = None
        if not args.dry_run:
            state_dir = resolve_state_dir(target_home, override=args.state_dir, explicit_home_passed=explicit_home)
            ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
            backup_dir = state_dir / "backups" / f"{ts_slug}-{host}"
            b_targets = _collect_backup_targets(host, target_home, rm, planned_eps)
            create_pre_upgrade_backup(backup_dir, b_targets)

        installed = []
        rollback_info: dict | None = None
        try:
            # Steps 3–5: Staged atomic replace, deprecated entry cleanup, install-manifest write
            if host in ("antigravity", "all"):
                installed.append(
                    install_antigravity(bundle, target_home, rm, planned_eps, old_agy_manifest, dry_run=args.dry_run, lang=args.lang)
                )
            if host in ("codex", "all"):
                installed.append(
                    install_codex(bundle, target_home, rm, planned_eps, old_cx_manifest, dry_run=args.dry_run, lang=args.lang)
                )

            # Step 6: Post-install installed-host verification; auto-rollback on any failure
            verify_ok = True
            verify_notes: list[str] = []
            if not args.dry_run and not args.skip_verify:
                verify_ok, verify_notes = verify_installed_targets(bundle, host, target_home)
                if not verify_ok:
                    raise RuntimeError("; ".join(verify_notes))
        except Exception as exc:
            if backup_dir is not None and backup_dir.is_dir():
                rollback_info = rollback_from_backup(backup_dir)
            err_payload = {
                "ok": False,
                "mode": "install",
                "error": str(exc),
                "backup_dir": str(backup_dir) if backup_dir else None,
                "rollback": rollback_info,
            }
            if args.json:
                print(json.dumps(err_payload, ensure_ascii=False, indent=2))
            else:
                print(f"[ERROR] 安装失败并已自动回滚：{exc}", file=sys.stderr)
                if rollback_info:
                    print(f"  [ROLLBACK] {rollback_info}", file=sys.stderr)
            return 1

        pack_entry_summary = [
            {
                "host": pe["host"],
                "pack": pe["pack"],
                "pack_version": pe["pack_version"],
                "entry_target": str(pe["entry_target"]),
                "lines": pe["lines"],
                "dry_run": args.dry_run,
            }
            for pe in planned_eps
        ]
        all_warnings: list[str] = []
        for item in installed:
            all_warnings.extend(item.get("warnings") or [])

        payload = {
            "ok": True,
            "mode": "install",
            "installerVersion": VERSION,
            "releaseVersion": rm["releaseVersion"],
            "components": rm["components"],
            "host": host,
            "dry_run": args.dry_run,
            "backup_dir": str(backup_dir) if backup_dir else None,
            "installed": installed,
            "pack_entries": pack_entry_summary,
            "warnings": all_warnings,
            "verify_notes": verify_notes,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            prefix = "[DRY-RUN]" if args.dry_run else "[OK]"
            print(
                f"{prefix} SHIP release v{rm['releaseVersion']} (core {rm['components']['core']}) "
                f"安装{'预览' if args.dry_run else '完成'} (host={host})"
            )
            if backup_dir:
                print(f"  - 升级前备份: {backup_dir}")
            for w in all_warnings:
                print(f"  - [WARN] {w}")
            if verify_notes:
                print(f"  - 自检结果: {', '.join(verify_notes)}")
        return 0
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
