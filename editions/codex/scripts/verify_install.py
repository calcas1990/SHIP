#!/usr/bin/env python3
"""SHIP 1.1.0 manifest-driven multi-host bundle & installed-host verifier.

Supports two verification modes (pure Python 3 standard library):
  1. `--bundle <dir>` (default):
     - Validates open-source facade, `release-manifest.json` full-tree SHA-256 across
       `root`, `editions/antigravity`, and `editions/codex`
     - Validates SemVer & `entrypoints` dynamically across all `domain-packs/*`
     - Enforces zero broken relative Markdown links, zero symlinks, zero private/nickname leaks
     - Optional `--simulate-dir /tmp/...` runs 4-host mounting & CLI smoke checks
  2. `--installed --host {antigravity,codex,all} [--home <dir>] [--bundle <dir>]`:
     - Verifies live installed host assets against `.ship-install-manifest.json` (and optional
       source bundle `release-manifest.json`), checking per-file SHA-256, core script versions,
       managed entrypoint cards (`managed-by: ship`, <=40 lines, zero symlinks), Codex `hooks.json`,
       zero broken Markdown links, and `MIXED_VERSION_DETECTED` protection.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

VERSION = "1.1.0"

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")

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
    "release-manifest.json",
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
    "frozen-manifest.json",
    "local-profile.json",
    ".ship-local-profile.json",
    ".ship",
)

HOME_PATH_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
FORBIDDEN_VER_RE = re.compile(r"\b[Vv]" + "1" + r"\." + "5\b")
PRIVATE_NICKNAME_RE = re.compile("\u7b97\u7b97")
FRONTMATTER_RE = re.compile(r"^---\n([\s\S]*?)\n---\n")
SCRIPT_VERSION_RE = re.compile(r'^VERSION\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)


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


def check_relative_markdown_links(root: Path, boundary_root: Path | None = None) -> list[str]:
    """Verify zero broken relative Markdown links inside `root`."""
    errors: list[str] = []
    bound = (boundary_root or root).resolve()
    for md_file in sorted(root.rglob("*.md")):
        if md_file.is_symlink() or "__pycache__" in md_file.parts:
            continue
        rel = md_file.relative_to(root).as_posix()
        in_fence = False
        for lineno, line in enumerate(md_file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if FENCE_RE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for m in MD_LINK_RE.finditer(line):
                raw = m.group(1).strip()
                if not raw or raw.startswith(("#", "http://", "https://", "mailto:", "file://", "customization://", "conversation://")):
                    continue
                clean = raw.split("#", 1)[0].split("?", 1)[0].strip()
                if not clean:
                    continue
                resolved = (md_file.parent / clean).resolve()
                if not resolved.exists():
                    errors.append(f"[BROKEN_LINK] {rel}:{lineno} -> {raw}")
                elif resolved != bound and bound not in resolved.parents:
                    errors.append(f"[OUT_OF_BOUNDS_LINK] {rel}:{lineno} -> {raw}")
    return errors


def manifest_file_map(raw_section) -> dict[str, tuple[str, int | None]]:
    """Normalize release-manifest files section (list of {path, sha256, bytes} or dict {path: sha256})."""
    out: dict[str, tuple[str, int | None]] = {}
    if isinstance(raw_section, dict):
        for rel, digest in raw_section.items():
            if isinstance(digest, str):
                out[str(rel)] = (digest, None)
    elif isinstance(raw_section, list):
        for row in raw_section:
            if isinstance(row, dict) and isinstance(row.get("path"), str) and isinstance(row.get("sha256"), str):
                sz = row.get("bytes")
                out[row["path"]] = (row["sha256"], int(sz) if isinstance(sz, int) else None)
    return out


def _verify_manifest_file_map(base_dir: Path, expected_raw, label: str) -> list[str]:
    errors: list[str] = []
    expected_map = manifest_file_map(expected_raw)
    for rel, (exp_hash, exp_bytes) in sorted(expected_map.items()):
        fp = base_dir / rel
        if fp.is_symlink():
            errors.append(f"[MANIFEST_SYMLINK] {label}/{rel} 不得为符号链接")
            continue
        if not fp.is_file():
            errors.append(f"[MANIFEST_FILE_MISSING] {label}/{rel} 缺失")
            continue
        if exp_bytes is not None and fp.stat().st_size != exp_bytes:
            errors.append(f"[MANIFEST_SIZE_MISMATCH] {label}/{rel} 字节数不匹配（疑似篡改或版本漂移）")
            continue
        actual = sha256_file(fp)
        if actual != exp_hash:
            errors.append(f"[MANIFEST_HASH_MISMATCH] {label}/{rel} 摘要不匹配（疑似篡改或版本漂移）")
    return errors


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
        if p.name in ("local-profile.json", ".ship-local-profile.json", "SHIP-Setup.command", "frozen-manifest.json"):
            errors.append(f"[FORBIDDEN_PRIVATE_FILE] 导出包混入私有或内部文件：{rel}")

    # 2. Check open-source facade files
    for req in REQUIRED_FACADE_FILES:
        if not (bundle / req).is_file():
            errors.append(f"[FACADE_MISSING] 缺少开源仓标配文件：{req}")

    if (bundle / "LICENSE").is_file():
        lic_txt = (bundle / "LICENSE").read_text(encoding="utf-8")
        if "MIT License" not in lic_txt:
            errors.append("[LICENSE_INVALID] LICENSE 未声明 MIT License")

    # 3. Validate release-manifest.json (single source of versions and SHA-256 hashes)
    rm_path = bundle / "release-manifest.json"
    release_manifest: dict | None = None
    core_ver = ""
    rel_ver = ""
    if rm_path.is_file():
        try:
            release_manifest = json.loads(rm_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[RELEASE_MANIFEST_INVALID] release-manifest.json 语法错误：{exc}")
    if isinstance(release_manifest, dict):
        rel_ver = str(release_manifest.get("releaseVersion") or "")
        comps = release_manifest.get("components") or {}
        core_ver = str(comps.get("core") or "")
        if not SEMVER_RE.match(rel_ver):
            errors.append(f"[RELEASE_MANIFEST_VERSION] releaseVersion 非法 SemVer：{rel_ver}")
        if not SEMVER_RE.match(core_ver):
            errors.append(f"[RELEASE_MANIFEST_CORE_VERSION] components.core 非法 SemVer：{core_ver}")
        details["releaseVersion"] = rel_ver
        details["components"] = comps

        files_sec = release_manifest.get("files") or {}
        for sec_key, sub_dir in (
            ("root", bundle),
            ("editions/antigravity", bundle / "editions/antigravity"),
            ("editions/codex", bundle / "editions/codex"),
        ):
            fmap_raw = files_sec.get(sec_key)
            if not manifest_file_map(fmap_raw):
                errors.append(f"[RELEASE_MANIFEST_FILES_MISSING] release-manifest.json 缺少 files.{sec_key}")
            elif sub_dir.is_dir():
                errors.extend(_verify_manifest_file_map(sub_dir, fmap_raw, sec_key))
    else:
        errors.append("[RELEASE_MANIFEST_MISSING] 缺少合法的 release-manifest.json")

    for r_name in ("README.md", "README.zh-CN.md"):
        rp = bundle / r_name
        if rp.is_file():
            rt = rp.read_text(encoding="utf-8")
            for kw in ("Fast", "Standard", "Deep", "local-profile"):
                if kw not in rt:
                    errors.append(f"[README_INCOMPLETE] {r_name} 缺少关键说明锚点：{kw}")
            if core_ver and core_ver not in rt:
                errors.append(f"[README_VERSION_DRIFT] {r_name} 未同步内核版本 {core_ver}")

    # 4. Check decoupled skill `skills/ship/`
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

    # 5. Dynamically validate every optional domain pack via SemVer + manifest alignment (no hardcoded version literals)
    packs_dir = bundle / "domain-packs"
    comps_map = (release_manifest or {}).get("components") or {}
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
            pver = str(dp_meta.get("version") or "")
            if dp_meta.get("name") != dp_dir.name or not SEMVER_RE.match(pver) or dp_meta.get("kind") != "domain-pack":
                errors.append(f"[DOMAIN_PACK_META_INVALID] {dp_dir.name}/pack.json 名称、SemVer 或 kind 非法")
            if dp_dir.name in comps_map and comps_map[dp_dir.name] != pver:
                errors.append(
                    f"[MIXED_VERSION_DETECTED] {dp_dir.name}/pack.json 版本 ({pver}) 与 release-manifest.json ({comps_map[dp_dir.name]}) 不一致"
                )
            for ep in dp_meta.get("entrypoints") or []:
                if not (dp_dir / str(ep)).is_file():
                    errors.append(f"[DOMAIN_PACK_ENTRYPOINT_MISSING] {dp_dir.name} 缺少声明入口：{ep}")

    # 6. Check Antigravity plugin.json & .agents/
    pjson_path = bundle / "plugin.json"
    if pjson_path.is_file():
        pjson = json.loads(pjson_path.read_text(encoding="utf-8"))
        unknown_keys = set(pjson.keys()) - ALLOWED_ANTIGRAVITY_PLUGIN_KEYS
        if unknown_keys:
            errors.append(f"[ANTIGRAVITY_PLUGIN_UNKNOWN_KEYS] plugin.json 含非法顶层字段：{sorted(unknown_keys)}")
        pj_ver = str(pjson.get("version") or "")
        if pjson.get("name") != "ship" or not SEMVER_RE.match(pj_ver):
            errors.append("[ANTIGRAVITY_PLUGIN_META] plugin.json name 须为 'ship' 且 version 为合法 SemVer")
        if core_ver and pj_ver != core_ver:
            errors.append(f"[MIXED_VERSION_DETECTED] plugin.json ({pj_ver}) 与 core ({core_ver}) 不一致")

    skills_json_path = bundle / ".agents/skills.json"
    if not skills_json_path.is_file():
        errors.append("[ANTIGRAVITY_WORKSPACE_MISSING] 缺少 .agents/skills.json")
    else:
        sj = json.loads(skills_json_path.read_text(encoding="utf-8"))
        entries = sj.get("entries") or []
        if not entries or entries[0].get("path") != "skills" or entries[0].get("include_only") != ["ship"]:
            errors.append(f"[ANTIGRAVITY_SKILLS_JSON_INVALID] .agents/skills.json 未正确指向 skills/ship：{sj}")

    # 7. Check multi-host manifest (`integrations/host-manifest.json`)
    hm_path = bundle / "integrations/host-manifest.json"
    if not hm_path.is_file():
        errors.append("[HOST_MANIFEST_MISSING] 缺少 integrations/host-manifest.json")
    else:
        hm = json.loads(hm_path.read_text(encoding="utf-8"))
        hm_ver = str(hm.get("version") or "")
        if hm.get("name") != "ship" or not SEMVER_RE.match(hm_ver):
            errors.append("[HOST_MANIFEST_META] host-manifest.json 名称或 SemVer 异常")
        if core_ver and hm_ver != core_ver:
            errors.append(f"[MIXED_VERSION_DETECTED] host-manifest.json ({hm_ver}) 与 core ({core_ver}) 不一致")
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
    for ag_name in AGY_AGENT_NAMES:
        cc_ag = bundle / "integrations/claude-code/agents" / ag_name
        if not cc_ag.is_file():
            errors.append(f"[CLAUDE_AGENT_MISSING] 缺少 Claude Code 子代理文件：{ag_name}")
        else:
            fm_cc = parse_frontmatter(cc_ag.read_text(encoding="utf-8"))
            if not fm_cc.get("name") or not fm_cc.get("tools"):
                errors.append(f"[CLAUDE_AGENT_FRONTMATTER] {ag_name} 缺少 name 或 tools 声明")

    # 8. Check dual native editions (`editions/antigravity/` & `editions/codex/`)
    agy_ed = bundle / "editions/antigravity"
    for req_rel in (
        "plugin.json",
        "hooks.json",
        "release-manifest.json",
        ".agents/skills.json",
        ".agents/hooks.json",
        "skills/ship/SKILL.md",
        "scripts/ship_policy.py",
        "scripts/ship_lock.py",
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
        if not str(apj.get("author") or "").strip() or not apj.get("repository") or not apj.get("homepage"):
            errors.append("[EDITION_ANTIGRAVITY_PLUGIN_META] editions/antigravity/plugin.json 缺少非空 author/repository/homepage")

    codex_ed = bundle / "editions/codex"
    if (codex_ed / "plugin.json").exists():
        errors.append("[EDITION_CODEX_CONFLICT_PLUGIN_JSON] editions/codex 根目录严禁放置冲突的 plugin.json")
    for req_rel in (
        ".codex-plugin/plugin.json",
        ".agents/plugins/marketplace.json",
        "hooks/hooks.json",
        "release-manifest.json",
        "skills/ship/SKILL.md",
        "scripts/ship_policy.py",
        "scripts/ship_lock.py",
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

    # 9. Zero broken Markdown links across root and both self-contained editions
    errors.extend(check_relative_markdown_links(bundle, boundary_root=bundle))
    if agy_ed.is_dir():
        errors.extend(check_relative_markdown_links(agy_ed, boundary_root=agy_ed))
    if codex_ed.is_dir():
        errors.extend(check_relative_markdown_links(codex_ed, boundary_root=codex_ed))

    # 10. Full-bundle text hygiene check (zero home path, zero current username, zero forbidden phantom version or private nickname)
    cur_user = os.environ.get("USER", "").strip()
    text_exts = {".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".gitignore"}
    dual_layout_script_names = {
        "sync_cards.py",
        "ship_learn_gate.py",
        "verify_install.py",
        "run_evals.py",
        "ship_policy.py",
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
            errors.append(f"[HYGIENE_FORBIDDEN_VERSION] 检出非规划虚构版本号：{rel}")
        if PRIVATE_NICKNAME_RE.search(txt):
            errors.append(f"[HYGIENE_PRIVATE_NICKNAME] 检出禁止回流的私人角色昵称：{rel}")
        is_dual_engine = (
            f.name in dual_layout_script_names
            and (rel.startswith("scripts/") or rel.startswith("evals/") or "/scripts/" in rel)
        )
        if not is_dual_engine and "ship-mac" in txt:
            errors.append(f"[LEGACY_ID_RESIDUE] 导出包文件仍残留内部标识 'ship-mac'：{rel}")

    return errors, details


def _check_script_version_consistency(scripts_dir: Path, expected_core_ver: str, label: str) -> list[str]:
    errs: list[str] = []
    for fname in ("ship_policy.py", "ship_lock.py", "ship_guard.py", "ship_secrets_scan.py", "ship_learn_gate.py"):
        fp = scripts_dir / fname
        if not fp.is_file():
            errs.append(f"[INSTALLED_SCRIPT_MISSING] {label} 缺少核心脚本：{fname}")
            continue
        m = SCRIPT_VERSION_RE.search(fp.read_text(encoding="utf-8", errors="replace"))
        if m and expected_core_ver and m.group(1) != expected_core_ver:
            errs.append(
                f"[MIXED_VERSION_DETECTED] {label}/{fname} 版本为 {m.group(1)}，与目标内核 {expected_core_ver} 不一致"
            )
    return errs


def verify_installed_host(
    host: str,
    home: Path,
    bundle: Path | None = None,
) -> tuple[list[str], dict]:
    """Verify real installed host assets, per-file SHA-256, entrypoints, hooks.json & zero mixed versions."""
    errors: list[str] = []
    checked_hosts: dict[str, dict] = {}

    source_rm: dict | None = None
    if bundle is not None and (bundle / "release-manifest.json").is_file():
        try:
            source_rm = json.loads((bundle / "release-manifest.json").read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[SOURCE_MANIFEST_INVALID] 源包 release-manifest.json 读取失败：{exc}")

    targets = ["antigravity", "codex"] if host == "all" else [host]

    for hname in targets:
        h_errs: list[str] = []
        if hname == "antigravity":
            root_dir = home / ".gemini/config/plugins/ship"
            manifest_path = root_dir / ".ship-install-manifest.json"
            if not root_dir.is_dir() or root_dir.is_symlink():
                h_errs.append(f"[INSTALLED_MISSING] Antigravity 插件目录缺失或为符号链接：{root_dir}")
                errors.extend(h_errs)
                checked_hosts[hname] = {"passed": False, "errors": h_errs}
                continue
            if not manifest_path.is_file() or manifest_path.is_symlink():
                h_errs.append("[INSTALL_MANIFEST_MISSING] 缺少 .ship-install-manifest.json（疑似旧版安装或新旧混装）")
                errors.extend(h_errs)
                checked_hosts[hname] = {"passed": False, "errors": h_errs}
                continue
            im = json.loads(manifest_path.read_text(encoding="utf-8"))
            comps = im.get("components") or {}
            core_ver = str(comps.get("core") or "")

            # Cross-check against source release-manifest if provided
            if source_rm is not None:
                if im.get("releaseVersion") != source_rm.get("releaseVersion") or comps != source_rm.get("components"):
                    h_errs.append(
                        f"[MIXED_VERSION_DETECTED] Antigravity 已装组件版本 {comps} 与源包 {source_rm.get('components')} 不一致"
                    )
                ed_files = (source_rm.get("files") or {}).get("editions/antigravity") or {}
                h_errs.extend(_verify_manifest_file_map(root_dir, ed_files, "antigravity"))
            else:
                for rel, exp_h in sorted((im.get("managedFiles") or {}).items()):
                    fp = root_dir / rel
                    if not fp.is_file() or fp.is_symlink():
                        h_errs.append(f"[INSTALLED_FILE_MISSING] antigravity/{rel}")
                    elif sha256_file(fp) != exp_h:
                        h_errs.append(f"[INSTALLED_HASH_MISMATCH] antigravity/{rel} 文件已变动或篡改")

            # Verify plugin.json + core scripts versions
            pj = root_dir / "plugin.json"
            if pj.is_file():
                pj_obj = json.loads(pj.read_text(encoding="utf-8"))
                if core_ver and pj_obj.get("version") != core_ver:
                    h_errs.append(f"[MIXED_VERSION_DETECTED] antigravity plugin.json ({pj_obj.get('version')}) != core ({core_ver})")
            h_errs.extend(_check_script_version_consistency(root_dir / "scripts", core_ver, "antigravity/scripts"))
            h_errs.extend(check_relative_markdown_links(root_dir, boundary_root=root_dir))

            # Verify managed entrypoint cards
            for ep_path_str, ep_info in sorted((im.get("managedEntrypoints") or {}).items()):
                ep_p = Path(ep_path_str)
                if ep_p.is_symlink() or not ep_p.is_file():
                    h_errs.append(f"[ENTRYPOINT_INVALID] Antigravity 入口缺失或为软链：{ep_p.name}")
                    continue
                txt = ep_p.read_text(encoding="utf-8")
                fm = parse_frontmatter(txt)
                if fm.get("managed-by") != "ship":
                    h_errs.append(f"[ENTRYPOINT_UNMANAGED] Antigravity 入口缺少 managed-by: ship：{ep_p.parent.name}")
                if len(txt.splitlines()) > 40:
                    h_errs.append(f"[ENTRYPOINT_BUDGET] Antigravity 入口超过 40 行：{ep_p.parent.name}")
                if isinstance(ep_info, dict) and ep_info.get("sha256") and sha256_file(ep_p) != ep_info["sha256"]:
                    h_errs.append(f"[ENTRYPOINT_HASH_MISMATCH] Antigravity 入口摘要不匹配：{ep_p.parent.name}")

            checked_hosts[hname] = {
                "passed": len(h_errs) == 0,
                "releaseVersion": im.get("releaseVersion"),
                "components": comps,
                "entrypoints": len(im.get("managedEntrypoints") or {}),
                "errors": h_errs,
            }
            errors.extend(h_errs)

        elif hname == "codex":
            cx_home = home / ".codex"
            skill_dir = cx_home / "skills/ship"
            manifest_path = skill_dir / ".ship-install-manifest.json"
            if not skill_dir.is_dir() or skill_dir.is_symlink():
                h_errs.append(f"[INSTALLED_MISSING] Codex 技能目录缺失或为符号链接：{skill_dir}")
                errors.extend(h_errs)
                checked_hosts[hname] = {"passed": False, "errors": h_errs}
                continue
            if not manifest_path.is_file() or manifest_path.is_symlink():
                h_errs.append("[INSTALL_MANIFEST_MISSING] Codex 缺少 .ship-install-manifest.json（疑似旧版混装）")
                errors.extend(h_errs)
                checked_hosts[hname] = {"passed": False, "errors": h_errs}
                continue
            im = json.loads(manifest_path.read_text(encoding="utf-8"))
            comps = im.get("components") or {}
            core_ver = str(comps.get("core") or "")

            if source_rm is not None:
                if im.get("releaseVersion") != source_rm.get("releaseVersion") or comps != source_rm.get("components"):
                    h_errs.append(
                        f"[MIXED_VERSION_DETECTED] Codex 已装组件版本 {comps} 与源包 {source_rm.get('components')} 不一致"
                    )
                # Map editions/codex paths into live ~/.codex layout
                ed_files = manifest_file_map((source_rm.get("files") or {}).get("editions/codex"))
                for rel, (exp_h, _exp_sz) in sorted(ed_files.items()):
                    if rel.startswith("skills/ship/"):
                        live_p = cx_home / rel
                    elif rel.startswith("scripts/") and rel.endswith(".py"):
                        live_p = skill_dir / "scripts" / Path(rel).name
                    elif rel.startswith("domain-packs/"):
                        live_p = cx_home / rel
                    elif rel.startswith("agents/") and rel.endswith(".toml"):
                        live_p = cx_home / rel
                    else:
                        continue
                    if live_p.is_symlink() or not live_p.is_file():
                        h_errs.append(f"[INSTALLED_FILE_MISSING] codex/{rel}")
                    elif sha256_file(live_p) != exp_h:
                        h_errs.append(f"[INSTALLED_HASH_MISMATCH] codex/{rel} 摘要不匹配（疑似篡改或混装）")
            else:
                for rel, exp_h in sorted((im.get("managedFiles") or {}).items()):
                    fp = cx_home / rel
                    if not fp.is_file() or fp.is_symlink():
                        h_errs.append(f"[INSTALLED_FILE_MISSING] codex/{rel}")
                    elif sha256_file(fp) != exp_h:
                        h_errs.append(f"[INSTALLED_HASH_MISMATCH] codex/{rel} 文件已变动或篡改")

            # Verify core scripts version + agents TOML + hooks.json + domain-packs links
            h_errs.extend(_check_script_version_consistency(skill_dir / "scripts", core_ver, "codex/skills/ship/scripts"))
            for ag_name in CODEX_AGENT_NAMES:
                ag_p = cx_home / "agents" / ag_name
                if not ag_p.is_file() or ag_p.is_symlink():
                    h_errs.append(f"[CODEX_AGENT_MISSING] 缺少子代理：{ag_name}")
                else:
                    try:
                        tomllib.loads(ag_p.read_text(encoding="utf-8"))
                    except Exception as exc:
                        h_errs.append(f"[CODEX_AGENT_INVALID] {ag_name} TOML 语法错误：{exc}")

            hooks_p = cx_home / "hooks.json"
            if not hooks_p.is_file() or hooks_p.is_symlink():
                h_errs.append("[CODEX_HOOKS_MISSING] 缺少 ~/.codex/hooks.json")
            else:
                try:
                    h_obj = json.loads(hooks_p.read_text(encoding="utf-8"))
                    hmap = h_obj.get("hooks") if isinstance(h_obj, dict) else None
                    if not isinstance(hmap, dict):
                        h_errs.append("[CODEX_HOOKS_INVALID] hooks.json 缺少 hooks 对象")
                    else:
                        for ev in ("SessionStart", "PreToolUse", "Stop"):
                            ev_list = hmap.get(ev) or []
                            has_ship = any(
                                isinstance(ent, dict)
                                and any(
                                    isinstance(hk, dict)
                                    and "ship_guard.py" in str(hk.get("command", ""))
                                    and "--host codex" in str(hk.get("command", ""))
                                    for hk in (ent.get("hooks") or [])
                                )
                                for ent in ev_list
                            )
                            if not has_ship:
                                h_errs.append(f"[CODEX_HOOK_EVENT_MISSING] hooks.json 缺少 SHIP {ev} 钩子")
                except Exception as exc:
                    h_errs.append(f"[CODEX_HOOKS_CORRUPT] hooks.json JSON 损坏：{exc}")

            if (cx_home / "domain-packs").is_dir():
                h_errs.extend(check_relative_markdown_links(cx_home / "domain-packs", boundary_root=cx_home))
                for pname in im.get("managedPacks") or []:
                    pj = cx_home / "domain-packs" / pname / "pack.json"
                    if pj.is_file():
                        pmeta = json.loads(pj.read_text(encoding="utf-8"))
                        if pname in comps and pmeta.get("version") != comps[pname]:
                            h_errs.append(
                                f"[MIXED_VERSION_DETECTED] codex domain-pack {pname} ({pmeta.get('version')}) != manifest ({comps[pname]})"
                            )

            for ep_path_str, ep_info in sorted((im.get("managedEntrypoints") or {}).items()):
                ep_p = Path(ep_path_str)
                if ep_p.is_symlink() or not ep_p.is_file():
                    h_errs.append(f"[ENTRYPOINT_INVALID] Codex 入口缺失或为软链：{ep_p.name}")
                    continue
                txt = ep_p.read_text(encoding="utf-8")
                fm = parse_frontmatter(txt)
                if fm.get("managed-by") != "ship":
                    h_errs.append(f"[ENTRYPOINT_UNMANAGED] Codex 入口缺少 managed-by: ship：{ep_p.parent.name}")
                if len(txt.splitlines()) > 40:
                    h_errs.append(f"[ENTRYPOINT_BUDGET] Codex 入口超过 40 行：{ep_p.parent.name}")
                if isinstance(ep_info, dict) and ep_info.get("sha256") and sha256_file(ep_p) != ep_info["sha256"]:
                    h_errs.append(f"[ENTRYPOINT_HASH_MISMATCH] Codex 入口摘要不匹配：{ep_p.parent.name}")

            checked_hosts[hname] = {
                "passed": len(h_errs) == 0,
                "releaseVersion": im.get("releaseVersion"),
                "components": comps,
                "entrypoints": len(im.get("managedEntrypoints") or {}),
                "errors": h_errs,
            }
            errors.extend(h_errs)

    return errors, {"hosts": checked_hosts}


def simulate_four_hosts(bundle: Path, sim_root: Path) -> tuple[list[str], dict[str, str]]:
    """Simulate mounting and running SHIP across all 4 target host directory structures inside /tmp."""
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
        agy_ws = resolved_sim / "antigravity-workspace"
        agy_ws.mkdir(parents=True)
        shutil.copytree(bundle / ".agents", agy_ws / ".agents")
        shutil.copytree(bundle / "skills", agy_ws / "skills")
        shutil.copytree(bundle / "scripts", agy_ws / "scripts")
        sim_state = resolved_sim / "state"
        env_sim = {**os.environ, "SHIP_STATE_DIR": str(sim_state), "PYTHONDONTWRITEBYTECODE": "1"}

        r_init = subprocess.run(
            [sys.executable, "-B", str(agy_ws / "skills/ship/scripts/ship.py"), "--root", str(agy_ws), "init", "Antigravity 挂载验证", "--mode", "fix", "--tier", "fast"],
            cwd=agy_ws, env=env_sim, capture_output=True, text=True, check=False,
        )
        if r_init.returncode != 0:
            errors.append(f"[SIM_ANTIGRAVITY_INIT] ship.py init 失败：{r_init.stderr}")
        else:
            hook_payload = json.dumps({"workspacePaths": [str(agy_ws)]})
            r_hook = subprocess.run(
                [sys.executable, "-B", str(agy_ws / "scripts/ship_guard.py"), "session-start"],
                cwd=agy_ws, env=env_sim, input=hook_payload, capture_output=True, text=True, check=False,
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
            cwd=codex_proj, env=env_sim, capture_output=True, text=True, check=False,
        )
        r_cx_ho = subprocess.run(
            [sys.executable, "-B", str(codex_skill / "scripts/ship.py"), "--root", str(codex_proj), "handoff", "--target", "generic"],
            cwd=codex_proj, env=env_sim, capture_output=True, text=True, check=False,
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
            cwd=claude_ws, env=env_sim, capture_output=True, text=True, check=False,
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
            cwd=gem_ws, env=env_sim, capture_output=True, text=True, check=False,
        )
        r_gm_list = subprocess.run(
            [sys.executable, "-B", str(gem_ws / ".gemini/skills/ship/scripts/ship.py"), "--root", str(gem_ws), "list"],
            cwd=gem_ws, env=env_sim, capture_output=True, text=True, check=False,
        )
        if r_gm_help.returncode != 0 or r_gm_list.returncode != 0 or len(r_gm_list.stdout.strip().splitlines()) != 18:
            errors.append(f"[SIM_OPEN_SKILL_FAILED] Open SKILL.md / Gemini CLI 挂载运行异常：{r_gm_list.stderr}")
        else:
            host_results["open-skill"] = ".gemini/skills/ship 开放 SKILL.md 标准挂载与 18 阶段目录自检通过"

        # 5. One-click installer (`install.py --host all`) + `--installed` verification sandbox
        inst_home = resolved_sim / "installer-home"
        inst_home.mkdir()
        r_inst = subprocess.run(
            [sys.executable, "-B", str(bundle / "install.py"), "--host", "all", "--home", str(inst_home), "--state-dir", str(sim_state)],
            cwd=bundle, env=env_sim, capture_output=True, text=True, check=False,
        )
        if r_inst.returncode != 0:
            errors.append(f"[SIM_INSTALLER_FAILED] install.py --host all 失败：{r_inst.stderr} {r_inst.stdout}")
        else:
            inst_errs, _ = verify_installed_host("all", inst_home, bundle=bundle)
            if inst_errs:
                errors.extend(inst_errs)
    finally:
        if resolved_sim.exists():
            shutil.rmtree(resolved_sim, ignore_errors=True)

    return errors, host_results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_install.py",
        description="SHIP 1.1.0 发行清单、SHA-256 与多宿主安装态验真器。",
    )
    parser.add_argument("--bundle", default=None, help="待校验的 SHIP 导出包根目录（默认当前脚本上级目录）")
    parser.add_argument("--installed", action="store_true", help="校验宿主机真实已安装目录的 SHA-256、入口卡、hooks 与混装检测")
    parser.add_argument("--host", choices=["antigravity", "codex", "all"], default="all", help="配合 --installed 指定宿主（默认 all）")
    parser.add_argument("--home", default=None, help="配合 --installed 覆写目标 $HOME 目录（用于隔离测试）")
    parser.add_argument("--simulate-dir", default=None, help="可选：在指定的 /tmp 子目录内执行 4 类宿主真实挂载与 CLI 模拟验证（完成后自动清理）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式结构化报告")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    default_bundle = Path(__file__).resolve().parents[1]
    bundle = Path(args.bundle).expanduser().resolve() if args.bundle else (
        default_bundle if (default_bundle / "release-manifest.json").is_file() else None
    )

    if args.installed:
        target_home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()
        errs, inst_details = verify_installed_host(args.host, target_home, bundle=bundle)
        passed = len(errs) == 0
        report = {
            "passed": passed,
            "mode": "installed",
            "version": VERSION,
            "host": args.host,
            "details": inst_details,
            "errors": errs,
        }
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        elif passed:
            print(f"[OK] SHIP 已安装宿主校验通过（host={args.host}，0 混装 / 0 断链 / SHA-256 全匹配）")
        else:
            print(f"[BLOCKED] SHIP 已安装宿主校验未通过（共 {len(errs)} 项问题）：", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        return 0 if passed else 1

    eff_bundle = bundle or default_bundle
    errs, details = validate_static_bundle(eff_bundle)
    sim_results: dict[str, str] = {}
    if not errs and args.simulate_dir:
        sim_errs, sim_results = simulate_four_hosts(eff_bundle, Path(args.simulate_dir).expanduser())
        errs.extend(sim_errs)

    passed = len(errs) == 0
    report = {
        "passed": passed,
        "mode": "bundle",
        "version": VERSION,
        "releaseVersion": details.get("releaseVersion"),
        "components": details.get("components"),
        "bundle": eff_bundle.name,
        "hosts_checked": details.get("hosts_checked", []),
        "simulated_hosts": sim_results,
        "errors": errs,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if passed:
            sim_note = f"，4 宿主沙箱安装模拟全绿 ({', '.join(sim_results.keys())})" if sim_results else ""
            print(f"[OK] SHIP 开源包多宿主清单与洁净度校验通过：{eff_bundle.name}{sim_note}")
        else:
            print(f"[BLOCKED] SHIP 开源包校验未通过（共 {len(errs)} 项问题）：", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
