"""SHIP 1.1.0 unified local-profile loader, Fail-Closed policy engine & frozen-archive SSOT.

Pure Python 3 standard library module shared by `ship_guard.py`, `ship_secrets_scan.py`,
`ship_learn_gate.py`, `ship_lock.py`, and domain tools.

Core guarantees:
- Deterministic search order:
  1. Explicit `--profile` path
  2. Environment variable `SHIP_LOCAL_PROFILE`
  3. Workspace-local candidates (`.ship-local-profile.json`, `local-profile.json`,
     `ship-development/local-profile.json`, `.agents/local-profile.json`)
  4. User-global candidates (`~/.config/ship/ship-local-profile.json`,
     `~/.ship-local-profile.json`, `~/.gemini/config/plugins/ship/ship-local-profile.json`,
     `~/.codex/ship-local-profile.json`)
- Strict 4-state model (NEVER silently swallows corrupt/unreadable profiles):
  - `UNCONFIGURED_DEFAULT`
  - `LOADED_OK`
  - `LOAD_ERROR_EXPLICIT_MISSING`
  - `LOAD_ERROR_CORRUPT_OR_IO`
- Single-source internal frozen manifest (`ship-development/frozen-manifest.json`, omitted on OSS
  export) merged via union with `frozenPaths` in local profile.
- Strict log/report redaction: never emits raw private project names, raw external directory paths,
  or personal `$HOME` paths in logs, errors, or JSON summaries.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VERSION = "1.1.0"
SUPPORTED_SCHEMA_RE = re.compile(r"^\d+\.\d+\.\d+$")

STATE_UNCONFIGURED_DEFAULT = "UNCONFIGURED_DEFAULT"
STATE_LOADED_OK = "LOADED_OK"
STATE_LOAD_ERROR_EXPLICIT_MISSING = "LOAD_ERROR_EXPLICIT_MISSING"
STATE_LOAD_ERROR_CORRUPT_OR_IO = "LOAD_ERROR_CORRUPT_OR_IO"

VALID_LOCK_POLICIES = {"smart", "advisory", "enforce"}

# Common English/technical words that must never be auto-derived from short directory basenames
# into bare full-text keyword regexes (prevents false positives on code constants / English prose).
COMMON_TECH_WORDS = {
    "app", "apps", "api", "apis", "asset", "assets", "audit", "auto", "base", "bench", "beta",
    "blog", "board", "book", "bot", "bots", "brand", "build", "bundle", "cache", "card", "cards",
    "case", "cases", "chat", "check", "clean", "cli", "client", "clip", "cloud", "code", "color",
    "config", "core", "craft", "data", "debug", "deck", "demo", "design", "dev", "docs", "draft",
    "drive", "edit", "editor", "engine", "entry", "eval", "evals", "export", "file", "files",
    "flow", "font", "fonts", "form", "frame", "game", "gate", "glass", "gold", "graph", "grid",
    "guard", "guide", "home", "hook", "hooks", "host", "icon", "icons", "idea", "image", "index",
    "info", "input", "kit", "kits", "lab", "labs", "layer", "layout", "learn", "lens", "lib",
    "light", "line", "link", "list", "live", "local", "lock", "locks", "log", "logo", "logs",
    "mail", "main", "make", "map", "mark", "media", "menu", "mesh", "meta", "mini", "mock",
    "mode", "model", "mono", "motion", "music", "name", "nano", "next", "node", "note", "notes",
    "open", "pack", "packs", "page", "panel", "paper", "path", "photo", "plan", "play", "plugin",
    "plus", "point", "pool", "port", "post", "print", "pro", "prod", "profile", "project",
    "projects", "prompt", "proto", "proxy", "public", "pulse", "push", "quick", "radio", "ratio",
    "read", "ready", "reel", "ref", "refs", "render", "repo", "repos", "report", "review", "ring",
    "root", "route", "rule", "rules", "run", "runs", "safe", "sample", "scale", "scan", "scene",
    "schema", "scope", "score", "screen", "script", "seal", "search", "seed", "sense", "server",
    "setup", "share", "sheet", "shell", "shift", "ship", "shop", "shot", "shots", "show", "sign",
    "site", "size", "sketch", "skill", "skills", "skin", "slide", "slides", "slot", "smart",
    "snap", "sound", "source", "space", "spark", "spec", "specs", "speed", "split", "spot",
    "stage", "start", "state", "static", "stats", "status", "step", "steps", "stock", "stone",
    "stop", "store", "story", "stream", "studio", "style", "suite", "swift", "sync", "system",
    "table", "tag", "tags", "task", "tasks", "taste", "team", "tech", "temp", "template", "test",
    "tests", "text", "theme", "thumb", "tier", "tiers", "time", "timer", "title", "token",
    "tokens", "tool", "tools", "topic", "touch", "trace", "track", "trade", "tray", "tree",
    "trend", "trial", "truth", "type", "unit", "units", "update", "usage", "user", "users",
    "util", "utils", "valid", "value", "vault", "video", "view", "views", "visual", "voice",
    "watch", "wave", "web", "weight", "white", "widget", "window", "wire", "work", "world",
    "write", "xcode",
}

DEFAULT_POLICY: dict[str, Any] = {
    "schemaVersion": "1.1.0",
    "frozenPaths": [],
    "protectedExternalDirs": [],
    "privateProjectKeywords": [],
    "privateProjectIgnoreWords": [],
    "roleAliases": {},
    "lockPolicy": "smart",
    "allowExternalRoots": [
        "/tmp",
        "/private/tmp",
        "/var/folders",
        "/private/var/folders",
    ],
    "lockfiles": [
        "Cargo.lock",
        "pnpm-lock.yaml",
        "package-lock.json",
        "yarn.lock",
        "bun.lock",
        "bun.lockb",
        "Package.resolved",
        "Podfile.lock",
        "poetry.lock",
        "uv.lock",
        "Gemfile.lock",
        "go.sum",
    ],
    "forbiddenInRepoDirs": [
        "DerivedData",
        "build/DerivedData",
    ],
    "envPreferences": {
        "tmpPrefix": "/tmp/ship-",
        "requireGitleaksOnPublish": True,
        "blockHomePathLeak": True,
        "allowPublish": False,
        "lockPolicy": "smart",
    },
}

LIST_STR_KEYS = (
    "frozenPaths",
    "protectedExternalDirs",
    "privateProjectKeywords",
    "privateProjectIgnoreWords",
    "allowExternalRoots",
    "lockfiles",
    "forbiddenInRepoDirs",
)

MAC_HOME_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
LINUX_HOME_RE = re.compile(r"/" + "home" + r"/(?!runner\b|ubuntu\b|debian\b)[A-Za-z0-9._-]+")


@dataclass
class PolicyLoadResult:
    state: str
    policy: dict[str, Any]
    source_label: str
    error_code: str | None = None
    error_detail: str | None = None
    warnings: list[str] = field(default_factory=list)
    frozen_manifest_loaded: bool = False

    @property
    def is_ok(self) -> bool:
        return self.state in (STATE_UNCONFIGURED_DEFAULT, STATE_LOADED_OK)

    def to_safe_summary(self) -> dict[str, Any]:
        pol = self.policy if self.is_ok else {}
        ext_dirs = [
            d for d in pol.get("protectedExternalDirs", [])
            if isinstance(d, str) and d.strip() and "Example-" not in d
        ]
        kws = [k for k in pol.get("privateProjectKeywords", []) if isinstance(k, str) and k.strip()]
        aliases = pol.get("roleAliases", {}) if isinstance(pol.get("roleAliases"), dict) else {}
        return {
            "state": self.state,
            "is_ok": self.is_ok,
            "source_label": self.source_label,
            "schema_version": pol.get("schemaVersion") if self.is_ok else None,
            "frozen_manifest_loaded": self.frozen_manifest_loaded,
            "frozen_paths_count": len(pol.get("frozenPaths", [])),
            "protected_dirs_count": len(ext_dirs),
            "private_keywords_count": len(kws),
            "has_role_aliases": bool(aliases),
            "role_alias_groups": len(aliases),
            "lock_policy": get_lock_policy(pol) if self.is_ok else None,
            "error_code": self.error_code,
            "error_detail": self.error_detail,
            "warnings": list(self.warnings),
        }


def sanitize_path_label(path: Path, workspace: Path | None = None) -> str:
    """Return a redacted display label for a config path without exposing $HOME, usernames, or private dir names."""
    try:
        raw = str(path)
    except Exception:
        return "<profile>"
    home_str = str(Path.home())
    if workspace is not None:
        try:
            rel = path.resolve().relative_to(workspace.resolve()).as_posix()
            return f"<workspace>/{rel}"
        except Exception:
            pass
    if home_str and home_str != "/" and raw.startswith(home_str):
        tail = raw[len(home_str):].lstrip("/")
        if tail.startswith((".config/ship/", ".gemini/", ".codex/")):
            return f"~/{tail}"
        return f"~/<REDACTED_PATH>/{path.name}" if tail else "~"
    if raw.startswith(("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")):
        return f"<tmp>/{path.name}"
    cleaned = MAC_HOME_RE.sub("/Users/<REDACTED_USER>", raw)
    cleaned = LINUX_HOME_RE.sub("/home/<REDACTED_USER>", cleaned)
    return f"<external>/{path.name}" if cleaned.count("/") > 2 else cleaned


def _parse_json_no_duplicates(raw_text: str) -> Any:
    def _no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"DUPLICATE_JSON_KEY:{k}")
            out[k] = v
        return out

    return json.loads(raw_text, object_pairs_hook=_no_dups)


def _check_symlink_boundary(cand: Path, workspace: Path | None) -> tuple[bool, str | None]:
    if not cand.is_symlink():
        return True, None
    try:
        target = cand.resolve(strict=True)
    except OSError:
        return False, "PROFILE_SYMLINK_BROKEN"
    allowed = [
        Path.home().resolve(),
        Path("/tmp").resolve(),
        Path("/private/tmp").resolve(),
        Path("/var/folders").resolve(),
        Path("/private/var/folders").resolve(),
    ]
    if workspace is not None:
        allowed.append(workspace.resolve())
    if any(target == r or r in target.parents for r in allowed):
        return True, None
    return False, "PROFILE_SYMLINK_ESCAPE"


def _validate_policy_object(obj: Any) -> tuple[bool, str | None, str | None]:
    if not isinstance(obj, dict):
        return False, "PROFILE_SCHEMA_INVALID", "配置文件顶层必须为 JSON 对象"

    sv = obj.get("schemaVersion")
    if sv is not None:
        if not isinstance(sv, str) or not SUPPORTED_SCHEMA_RE.match(sv.strip()):
            return False, "PROFILE_SCHEMA_INVALID", "schemaVersion 必须为合法 SemVer 字符串"

    for key in LIST_STR_KEYS:
        if key in obj:
            val = obj[key]
            if not isinstance(val, list) or any(not isinstance(item, str) for item in val):
                return False, "PROFILE_SCHEMA_INVALID", f"字段 {key} 必须为字符串数组"

    if "roleAliases" in obj:
        ra = obj["roleAliases"]
        if not isinstance(ra, dict):
            return False, "PROFILE_SCHEMA_INVALID", "字段 roleAliases 必须为对象映射"
        for k, v in ra.items():
            if not isinstance(k, str) or not k.strip():
                return False, "PROFILE_SCHEMA_INVALID", "roleAliases 键必须为非空字符串"
            if not isinstance(v, list) or any(not isinstance(a, str) or not a.strip() for a in v):
                return False, "PROFILE_SCHEMA_INVALID", "roleAliases 值必须为非空字符串数组"

    if "lockPolicy" in obj:
        lp = obj["lockPolicy"]
        if not isinstance(lp, str) or lp.strip().lower() not in VALID_LOCK_POLICIES:
            return (
                False,
                "PROFILE_SCHEMA_INVALID",
                f"字段 lockPolicy 必须为 {', '.join(sorted(VALID_LOCK_POLICIES))} 之一",
            )

    if "envPreferences" in obj:
        ep = obj["envPreferences"]
        if not isinstance(ep, dict):
            return False, "PROFILE_SCHEMA_INVALID", "字段 envPreferences 必须为对象"
        for bkey in ("requireGitleaksOnPublish", "blockHomePathLeak", "allowPublish"):
            if bkey in ep and not isinstance(ep[bkey], bool):
                return False, "PROFILE_SCHEMA_INVALID", f"envPreferences.{bkey} 必须为布尔值"
        if "tmpPrefix" in ep and (not isinstance(ep["tmpPrefix"], str) or not ep["tmpPrefix"].strip()):
            return False, "PROFILE_SCHEMA_INVALID", "envPreferences.tmpPrefix 必须为非空字符串"
        if "lockPolicy" in ep:
            elp = ep["lockPolicy"]
            if not isinstance(elp, str) or elp.strip().lower() not in VALID_LOCK_POLICIES:
                return (
                    False,
                    "PROFILE_SCHEMA_INVALID",
                    f"envPreferences.lockPolicy 必须为 {', '.join(sorted(VALID_LOCK_POLICIES))} 之一",
                )

    return True, None, None


def deep_merge_policy(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = json.loads(json.dumps(base))
    for key, val in override.items():
        if key == "envPreferences" and isinstance(val, dict):
            merged.setdefault("envPreferences", {}).update(val)
        elif key == "roleAliases" and isinstance(val, dict):
            ra = merged.setdefault("roleAliases", {})
            for rk, rv in val.items():
                existing = ra.get(rk, [])
                ra[rk] = list(dict.fromkeys([*existing, *rv]))
        elif key in LIST_STR_KEYS and isinstance(val, list):
            existing = merged.get(key, [])
            merged[key] = list(dict.fromkeys([*existing, *val]))
        else:
            merged[key] = val
    return merged


def get_lock_policy(policy: dict[str, Any]) -> str:
    top = policy.get("lockPolicy")
    if isinstance(top, str) and top.strip().lower() in VALID_LOCK_POLICIES:
        return top.strip().lower()
    ep = policy.get("envPreferences")
    if isinstance(ep, dict):
        elp = ep.get("lockPolicy")
        if isinstance(elp, str) and elp.strip().lower() in VALID_LOCK_POLICIES:
            return elp.strip().lower()
    return "smart"


def _find_internal_frozen_manifest(workspace: Path | None) -> Path | None:
    cands: list[Path] = []
    if workspace is not None:
        cands.append(workspace / "ship-development/frozen-manifest.json")
    script_parent = Path(__file__).resolve().parent.parent
    cands.append(script_parent / "frozen-manifest.json")
    for p in cands:
        if p.exists() or p.is_symlink():
            return p
    return None


def _load_frozen_manifest(manifest_path: Path, workspace: Path | None) -> tuple[bool, list[str], str | None, str | None]:
    if manifest_path.is_symlink():
        return False, [], "FROZEN_MANIFEST_SYMLINK", "内部冻结清单禁止为符号链接"
    try:
        raw = manifest_path.read_text(encoding="utf-8")
        obj = _parse_json_no_duplicates(raw)
    except ValueError as exc:
        code = "FROZEN_MANIFEST_DUPLICATE_KEY" if "DUPLICATE_JSON_KEY" in str(exc) else "FROZEN_MANIFEST_CORRUPT"
        return False, [], code, f"内部冻结清单解析失败（{sanitize_path_label(manifest_path, workspace)}）"
    except OSError:
        return False, [], "FROZEN_MANIFEST_IO_ERROR", f"内部冻结清单不可读（{sanitize_path_label(manifest_path, workspace)}）"

    if not isinstance(obj, dict):
        return False, [], "FROZEN_MANIFEST_SCHEMA_INVALID", "内部冻结清单顶层必须为 JSON 对象"
    fps = obj.get("frozenPaths")
    if not isinstance(fps, list) or any(not isinstance(x, str) or not x.strip() for x in fps):
        return False, [], "FROZEN_MANIFEST_SCHEMA_INVALID", "内部冻结清单 frozenPaths 必须为非空字符串数组"
    return True, list(dict.fromkeys(fps)), None, None


def candidate_profile_paths(workspace: Path | None) -> list[Path]:
    cands: list[Path] = []
    if workspace is not None:
        ws = workspace.expanduser().resolve()
        cands.extend([
            ws / ".ship-local-profile.json",
            ws / "local-profile.json",
            ws / "ship-development/local-profile.json",
            ws / ".agents/local-profile.json",
        ])
    home = Path.home()
    cands.extend([
        home / ".config/ship/ship-local-profile.json",
        home / ".ship-local-profile.json",
        home / ".gemini/config/plugins/ship/ship-local-profile.json",
        home / ".codex/ship-local-profile.json",
    ])
    return cands


def load_policy_result(
    workspace: Path | None = None,
    explicit_profile: str | Path | None = None,
    allow_global_fallback: bool = True,
) -> PolicyLoadResult:
    """Load SHIP local profile + internal frozen manifest with strict 4-state Fail-Closed semantics."""
    ws = workspace.expanduser().resolve() if workspace is not None else None
    policy = json.loads(json.dumps(DEFAULT_POLICY))
    warnings: list[str] = []
    frozen_loaded = False

    # 1. Internal frozen-manifest.json (single source of truth inside maintenance repo)
    fm_path = _find_internal_frozen_manifest(ws)
    if fm_path is not None:
        ok_fm, fm_paths, fm_code, fm_detail = _load_frozen_manifest(fm_path, ws)
        if not ok_fm:
            return PolicyLoadResult(
                state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
                policy={},
                source_label=sanitize_path_label(fm_path, ws),
                error_code=fm_code,
                error_detail=fm_detail,
                warnings=warnings,
                frozen_manifest_loaded=False,
            )
        policy["frozenPaths"] = list(dict.fromkeys([*policy["frozenPaths"], *fm_paths]))
        frozen_loaded = True

    # 2. Resolve profile target with strict explicit vs ambient distinction
    chosen: Path | None = None
    is_explicit = False

    if explicit_profile is not None and str(explicit_profile).strip():
        chosen = Path(explicit_profile).expanduser()
        is_explicit = True
    else:
        env_prof = os.environ.get("SHIP_LOCAL_PROFILE")
        if env_prof is not None and env_prof.strip():
            chosen = Path(env_prof.strip()).expanduser()
            is_explicit = True

    if is_explicit and chosen is not None:
        label = sanitize_path_label(chosen, ws)
        if not (chosen.exists() or chosen.is_symlink()):
            return PolicyLoadResult(
                state=STATE_LOAD_ERROR_EXPLICIT_MISSING,
                policy={},
                source_label=label,
                error_code="PROFILE_EXPLICIT_MISSING",
                error_detail=f"显式指定的私有配置文件不存在：{label}",
                warnings=warnings,
                frozen_manifest_loaded=frozen_loaded,
            )
    else:
        cands = candidate_profile_paths(ws)
        if not allow_global_fallback and ws is not None:
            cands = cands[:4]
        for cand in cands:
            if cand.exists() or cand.is_symlink():
                chosen = cand
                break

    if chosen is None:
        return PolicyLoadResult(
            state=STATE_UNCONFIGURED_DEFAULT,
            policy=policy,
            source_label="default",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    label = sanitize_path_label(chosen, ws)
    ok_sym, sym_code = _check_symlink_boundary(chosen, ws)
    if not ok_sym:
        return PolicyLoadResult(
            state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
            policy={},
            source_label=label,
            error_code=sym_code,
            error_detail=f"配置文件符号链接无效或越界：{label}",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    if not chosen.is_file():
        return PolicyLoadResult(
            state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
            policy={},
            source_label=label,
            error_code="PROFILE_NOT_REGULAR_FILE",
            error_detail=f"配置文件不是常规文件：{label}",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    try:
        st_mode = stat.S_IMODE(chosen.stat().st_mode)
        if st_mode & 0o077:
            warnings.append(f"[WARN:PROFILE_PERMS] 建议收紧私有配置权限至 0600：{label}")
    except OSError:
        pass

    try:
        raw_text = chosen.read_text(encoding="utf-8")
    except OSError:
        return PolicyLoadResult(
            state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
            policy={},
            source_label=label,
            error_code="PROFILE_IO_ERROR",
            error_detail=f"私有配置文件不可读（权限或 I/O 错误）：{label}",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    try:
        parsed = _parse_json_no_duplicates(raw_text)
    except ValueError as exc:
        if "DUPLICATE_JSON_KEY" in str(exc):
            return PolicyLoadResult(
                state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
                policy={},
                source_label=label,
                error_code="PROFILE_DUPLICATE_KEY",
                error_detail=f"私有配置文件存在重复 JSON 键：{label}",
                warnings=warnings,
                frozen_manifest_loaded=frozen_loaded,
            )
        return PolicyLoadResult(
            state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
            policy={},
            source_label=label,
            error_code="PROFILE_JSON_INVALID",
            error_detail=f"私有配置文件 JSON 语法损坏：{label}",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    ok_schema, err_code, err_detail = _validate_policy_object(parsed)
    if not ok_schema:
        return PolicyLoadResult(
            state=STATE_LOAD_ERROR_CORRUPT_OR_IO,
            policy={},
            source_label=label,
            error_code=err_code,
            error_detail=f"{err_detail}（{label}）",
            warnings=warnings,
            frozen_manifest_loaded=frozen_loaded,
        )

    merged = deep_merge_policy(policy, parsed)
    # Keep top-level lockPolicy and envPreferences.lockPolicy aligned
    eff_lock_policy = get_lock_policy(merged)
    merged["lockPolicy"] = eff_lock_policy
    merged.setdefault("envPreferences", {})["lockPolicy"] = eff_lock_policy

    return PolicyLoadResult(
        state=STATE_LOADED_OK,
        policy=merged,
        source_label=label,
        warnings=warnings,
        frozen_manifest_loaded=frozen_loaded,
    )


def matches_frozen(rel_posix: str, patterns: list[str]) -> str | None:
    norm_rel = rel_posix.strip("/")
    for pat in patterns:
        norm_pat = pat.strip("/")
        if not norm_pat:
            continue
        if fnmatch.fnmatch(norm_rel, norm_pat):
            return pat
        if norm_pat.endswith("/**"):
            prefix = norm_pat[:-3]
            if norm_rel == prefix or norm_rel.startswith(prefix + "/"):
                return pat
    return None


def _is_auto_derivable_keyword(basename: str, ignore_lower: set[str]) -> bool:
    name = basename.strip()
    if not name or "Example-" in name:
        return False
    low = name.lower()
    if low == "ship" or low in ignore_lower or low in COMMON_TECH_WORDS:
        return False
    # Non-ASCII (e.g. CJK proprietary project name)
    if any(ord(ch) > 127 for ch in name):
        return len(name) >= 2
    # Multi-segment compound identifier (hyphen / underscore / space)
    if any(sep in name for sep in ("-", "_", " ")) and len(name) >= 6:
        return True
    # Internal CamelCase / MixedCase (not just simple Capitalized common word)
    has_upper_after_first = any(ch.isupper() for ch in name[1:])
    has_lower = any(ch.islower() for ch in name)
    if has_upper_after_first and has_lower and len(name) >= 6:
        return True
    # Long proprietary ASCII identifier (>=7 chars and not in common English tech vocabulary)
    if len(name) >= 7:
        return True
    return False


def compile_private_matchers(policy: dict[str, Any]) -> tuple[list[tuple[str, re.Pattern[str]]], list[tuple[str, re.Pattern[str]]]]:
    """Build redacted private directory-path matchers and keyword matchers.

    Returns:
        (dir_matchers, keyword_matchers) where each item is `(redacted_rule_id, compiled_regex)`.
    """
    ignore_lower = {
        w.strip().lower()
        for w in (policy.get("privateProjectIgnoreWords") or [])
        if isinstance(w, str) and w.strip()
    }
    dir_matchers: list[tuple[str, re.Pattern[str]]] = []
    kw_matchers: list[tuple[str, re.Pattern[str]]] = []

    raw_dirs = [
        d.strip()
        for d in (policy.get("protectedExternalDirs") or [])
        if isinstance(d, str) and d.strip() and "Example-" not in d
    ]
    seen_kw_lower: set[str] = set()
    derived_kws: list[str] = []

    for idx, raw_dir in enumerate(raw_dirs, 1):
        rule_id = f"PRIV_DIR_#{idx:02d}"
        expanded = Path(raw_dir).expanduser()
        bname = expanded.name.strip()
        if not bname or bname.lower() == "ship":
            continue
        parent_name = expanded.parent.name.strip()
        variants: list[str] = []
        # Full expanded & tilde paths
        for s in (raw_dir.rstrip("/"), str(expanded).rstrip("/"), str(expanded.resolve()).rstrip("/")):
            if s and len(s) >= 4:
                variants.append(re.escape(s) + r"(?:[/\\]|$|[\s\"'`\)\],;:])")
        # Parent/basename path segment match (prevents bare short English word false positives)
        if parent_name and parent_name not in ("/", "~", "."):
            seg = re.escape(f"{parent_name}/{bname}")
            variants.append(r"(?:^|[/\\\s\"'`~(])" + seg + r"(?:[/\\]|$|[\s\"'`\)\],;:])")
            # Also match common project root prefixes + basename as path segment
            variants.append(
                r"(?:Projects|Documents|Repos|Workspace|Desktop)/"
                + re.escape(bname)
                + r"(?:[/\\]|$|[\s\"'`\)\],;:])"
            )
        if variants:
            dir_matchers.append((rule_id, re.compile("|".join(dict.fromkeys(variants)))))

        if _is_auto_derivable_keyword(bname, ignore_lower) and bname.lower() not in seen_kw_lower:
            seen_kw_lower.add(bname.lower())
            derived_kws.append(bname)

    explicit_kws: list[str] = []
    for kw in policy.get("privateProjectKeywords") or []:
        if not isinstance(kw, str):
            continue
        clean = kw.strip()
        if not clean or clean.lower() in ignore_lower or "Example-" in clean:
            continue
        if clean.lower() not in seen_kw_lower:
            seen_kw_lower.add(clean.lower())
            explicit_kws.append(clean)

    all_kws = [*explicit_kws, *derived_kws]
    for idx, kw in enumerate(all_kws, 1):
        rule_id = f"PRIV_KW_#{idx:02d}"
        if any(ord(ch) > 127 for ch in kw):
            pat = re.compile(re.escape(kw))
        else:
            pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(kw) + r"(?![A-Za-z0-9_])", re.IGNORECASE)
        kw_matchers.append((rule_id, pat))

    return dir_matchers, kw_matchers


def scan_private_project_refs(text: str, policy: dict[str, Any]) -> list[dict[str, Any]]:
    """Scan text for private project path segments or proprietary keywords.

    Returns strictly redacted findings (zero plaintext project names or paths).
    """
    if not text:
        return []
    dir_matchers, kw_matchers = compile_private_matchers(policy)
    if not dir_matchers and not kw_matchers:
        return []

    findings: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        matched_line = False
        for rule_id, pat in dir_matchers:
            if pat.search(line):
                findings.append({
                    "rule": "PRIVATE_PROJECT_PATH",
                    "rule_id": rule_id,
                    "severity": "HIGH",
                    "line": lineno,
                    "detail": f"命中受保护外部项目路径段规则（{rule_id}）",
                })
                matched_line = True
                break
        if matched_line:
            continue
        for rule_id, pat in kw_matchers:
            if pat.search(line):
                findings.append({
                    "rule": "PRIVATE_PROJECT_KEYWORD",
                    "rule_id": rule_id,
                    "severity": "HIGH",
                    "line": lineno,
                    "detail": f"命中受保护私有项目专有词规则（{rule_id}）",
                })
                break
    return findings


def redact_private_text(text: str, policy: dict[str, Any] | None = None) -> str:
    """Redact home paths and any configured private project paths/keywords from log snippets."""
    cleaned = text
    home_str = str(Path.home())
    if home_str and home_str != "/":
        cleaned = cleaned.replace(home_str, "<REDACTED_HOME>")
    cleaned = MAC_HOME_RE.sub("/Users/<REDACTED_USER>", cleaned)
    cleaned = LINUX_HOME_RE.sub("/home/<REDACTED_USER>", cleaned)
    if policy:
        dir_matchers, kw_matchers = compile_private_matchers(policy)
        for rule_id, pat in dir_matchers:
            cleaned = pat.sub(f"<REDACTED_{rule_id}>", cleaned)
        for rule_id, pat in kw_matchers:
            cleaned = pat.sub(f"<REDACTED_{rule_id}>", cleaned)
    return cleaned


def resolve_role_aliases(policy: dict[str, Any]) -> dict[str, list[str]]:
    raw = policy.get("roleAliases")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[str]] = {}
    for canonical, aliases in raw.items():
        if isinstance(canonical, str) and isinstance(aliases, list):
            clean = [a.strip() for a in aliases if isinstance(a, str) and a.strip()]
            if clean:
                out[canonical.strip()] = clean
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="SHIP unified local-profile & frozen-manifest policy inspector (redacted).")
    ap.add_argument("--workspace", default=None, help="Target SHIP or project workspace root")
    ap.add_argument("--profile", default=None, help="Explicit local-profile.json path")
    ap.add_argument("--status", action="store_true", help="Inspect policy load status (strictly redacted)")
    ap.add_argument("--json", action="store_true", help="Output JSON summary")
    args = ap.parse_args()

    ws = Path(args.workspace).expanduser().resolve() if args.workspace else Path.cwd().resolve()
    res = load_policy_result(ws, explicit_profile=args.profile)
    summary = res.to_safe_summary()
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        if res.is_ok:
            print(
                f"[OK] policy={summary['state']} source={summary['source_label']} "
                f"frozen={summary['frozen_paths_count']} protected_dirs={summary['protected_dirs_count']} "
                f"keywords={summary['private_keywords_count']} lockPolicy={summary['lock_policy']}"
            )
        else:
            print(
                f"[BLOCKED:{summary['error_code']}] state={summary['state']} {summary['error_detail']}",
                file=sys.stderr,
            )
    return 0 if res.is_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
