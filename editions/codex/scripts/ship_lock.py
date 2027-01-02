#!/usr/bin/env python3
"""SHIP 1.1.0 lightweight local cross-process/cross-session Project Lock & runtime isolation.

Pure Python 3 standard library module (no background daemon, no third-party dependencies).
Provides cooperative write protection across local CLI / IDE / agent sessions on macOS/Linux:
  - 7-command CLI: status | list | acquire | heartbeat | release | handoff | recover
  - Deterministic project identity normalization (realpath + inode, Git worktrees + shared
    repo_common_id index, nested repos, Monorepo --scope isolation, non-Git anchors, pending dirs)
  - Two-layer atomic locking: short OS fcntl.flock + O_CREAT|O_EXCL temp file + fsync + os.replace
  - 128-bit lease_token, monotonic fencing_epoch, PID + start_time liveness probing
  - Anti-hijack recovery: lease expiry only marks STALE_CANDIDATE; explicit `recover --confirm-stale`
    increments fencing_epoch and revokes old tokens so revived legacy sessions are hard-fenced
    (`[RULE_LOCK_FENCED]`)
  - Runtime isolation under `${SHIP_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/ship}/`
    and per-session scratch sandboxes under `/tmp/ship-work/<project_id>/<session_id>/`

Explicit protection boundary (never overstated):
  Cooperative single-host protection for SHIP-integrated sessions/hooks. Does NOT intercept
  unhooked external GUI/Finder writes, is NOT an OS kernel mandatory lock, and does NOT provide
  cross-machine distributed locking over cloud-sync folders.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION = "1.1.0"
DEFAULT_TTL_SECONDS = 900
DEFAULT_HANDOFF_TTL_SECONDS = 1800
DEFAULT_READ_TTL_SECONDS = 600
MAX_REVOKED_HISTORY = 128

MAC_HOME_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
LINUX_HOME_RE = re.compile(r"/" + "home" + r"/(?!runner\b|ubuntu\b|debian\b)[A-Za-z0-9._-]+")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_epoch() -> float:
    return time.time()


def parse_iso(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts).timestamp()
    except ValueError:
        return None


def redact_path(path_str: str) -> str:
    home_str = str(Path.home())
    cleaned = str(path_str)
    if home_str and home_str != "/" and cleaned.startswith(home_str):
        tail = cleaned[len(home_str):].lstrip("/")
        cleaned = f"~/{tail}" if tail else "~"
    cleaned = MAC_HOME_RE.sub("/Users/<REDACTED_USER>", cleaned)
    cleaned = LINUX_HOME_RE.sub("/home/<REDACTED_USER>", cleaned)
    return cleaned


def get_state_dir(override: str | Path | None = None) -> Path:
    if override:
        base = Path(override).expanduser().resolve()
    elif os.environ.get("SHIP_STATE_DIR", "").strip():
        base = Path(os.environ["SHIP_STATE_DIR"].strip()).expanduser().resolve()
    elif os.environ.get("XDG_STATE_HOME", "").strip():
        base = (Path(os.environ["XDG_STATE_HOME"].strip()).expanduser() / "ship").resolve()
    else:
        base = (Path.home() / ".local/state/ship").resolve()
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    for sub in ("locks", "repos", "backups"):
        sub_p = base / sub
        sub_p.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(sub_p, 0o700)
        except OSError:
            pass
    return base


def get_work_root() -> Path:
    env_root = os.environ.get("SHIP_WORK_ROOT", "").strip()
    if env_root:
        p = Path(env_root).expanduser().resolve()
    else:
        p = Path("/tmp/ship-work")
    p.mkdir(parents=True, exist_ok=True)
    return p


def sanitize_session_slug(raw: str | None) -> str:
    val = (raw or "").strip()
    if not val:
        val = (
            os.environ.get("SHIP_SESSION_ID")
            or os.environ.get("ORCA_SESSION_ID")
            or f"pid-{os.getpid()}"
        )
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", val).strip("-")
    return (slug[:48] or f"pid-{os.getpid()}")


def get_sandbox_dir(project_id: str, session_id: str | None = None) -> Path:
    slug = sanitize_session_slug(session_id)
    target = get_work_root() / project_id / slug
    target.mkdir(parents=True, exist_ok=True)
    return target


def isolated_work_path(root: str | Path, filename: str, session_id: str | None = None) -> Path:
    """Return a per-project + per-session isolated scratch path under /tmp/ship-work/."""
    ident = resolve_project_identity(root)
    sb = get_sandbox_dir(ident["project_id"], session_id=session_id)
    clean_name = Path(filename).name
    return sb / clean_name


def normalize_scope(raw_scope: str | None) -> str:
    if raw_scope is None:
        return "*"
    s = str(raw_scope).strip().replace("\\", "/")
    if not s or s in ("*", ".", "./"):
        return "*"
    while s.startswith("./"):
        s = s[2:]
    s = s.strip("/")
    parts = Path(s).parts
    if any(part in ("..", "") for part in parts) or s.startswith("/"):
        raise ValueError(f"非法 scope（须为项目内相对子路径或 *）：{raw_scope}")
    return "/".join(parts)


def scopes_overlap(s1: str, s2: str) -> bool:
    a = normalize_scope(s1)
    b = normalize_scope(s2)
    if a == "*" or b == "*" or a == b:
        return True
    return a.startswith(b + "/") or b.startswith(a + "/")


def _run_git(cwd: Path, args: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return proc.returncode, proc.stdout.strip()
    except Exception:
        return 127, ""


def _inode_hash(prefix: str, target: Path) -> str:
    st = os.stat(target)
    raw = f"{prefix}:{st.st_dev}:{st.st_ino}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _find_non_git_anchor(start: Path) -> Path | None:
    cur = start
    while True:
        if (cur / ".ship/state.json").is_file() or (cur / "control/truth.json").is_file():
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent


def _probe_git_repo(dir_path: Path) -> dict[str, Any] | None:
    rc_top, top = _run_git(dir_path, ["rev-parse", "--show-toplevel"])
    if rc_top != 0 or not top:
        return None
    wt_root = Path(os.path.realpath(top))
    rc_cmn, cmn = _run_git(wt_root, ["rev-parse", "--git-common-dir"])
    rc_gd, gd = _run_git(wt_root, ["rev-parse", "--git-dir"])
    rc_br, br = _run_git(wt_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    if rc_cmn == 0 and cmn:
        cmn_p = Path(cmn)
        if not cmn_p.is_absolute():
            cmn_p = wt_root / cmn_p
        common_real = Path(os.path.realpath(cmn_p))
    else:
        common_real = wt_root / ".git"
    if rc_gd == 0 and gd:
        gd_p = Path(gd)
        if not gd_p.is_absolute():
            gd_p = wt_root / gd_p
        git_dir_real = Path(os.path.realpath(gd_p))
    else:
        git_dir_real = common_real
    is_linked = git_dir_real != common_real
    return {
        "worktree_root": wt_root,
        "git_common_dir": common_real,
        "git_dir": git_dir_real,
        "repo_common_id": _inode_hash("git-common", common_real),
        "branch": br if rc_br == 0 and br else "HEAD",
        "is_linked_worktree": is_linked,
    }


def resolve_project_identity(raw_path: str | Path) -> dict[str, Any]:
    """Deterministically normalize a project path across symlinks, case aliases, worktrees & pending dirs."""
    p = Path(raw_path).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p

    # Case 1: path does not yet exist on disk (new uncreated project dir)
    if not p.exists():
        # Walk up to nearest existing parent
        tail_parts: list[str] = []
        cur = p
        while not cur.exists():
            if cur.parent == cur:
                break
            tail_parts.append(cur.name)
            cur = cur.parent
        existing_real = Path(os.path.realpath(cur))
        tail_parts.reverse()
        norm_tail = "/".join(part.casefold() if sys.platform == "darwin" else part for part in tail_parts)
        st = os.stat(existing_real)
        key = f"pending:{st.st_dev}:{st.st_ino}:{norm_tail}"
        pid = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        canonical_path = existing_real.joinpath(*tail_parts)
        return {
            "project_id": pid,
            "kind": "pending_dir",
            "canonical_root": str(canonical_path),
            "canonical_root_label": redact_path(str(canonical_path)),
            "exists": False,
            "repo_common_id": None,
            "parent_repo_id": None,
            "branch": None,
            "is_linked_worktree": False,
        }

    # Case 2: existing path (if file, anchor to parent directory)
    real_p = Path(os.path.realpath(p))
    base_dir = real_p if real_p.is_dir() else real_p.parent

    # Check Git repository / worktree
    git_info = _probe_git_repo(base_dir)
    if git_info is not None:
        wt_root = git_info["worktree_root"]
        pid = _inode_hash("worktree", wt_root)
        # Check for enclosing parent Git repository (nested repo / submodule boundary)
        parent_repo_id = None
        if wt_root.parent != wt_root:
            parent_git = _probe_git_repo(wt_root.parent)
            if parent_git is not None and parent_git["repo_common_id"] != git_info["repo_common_id"]:
                parent_repo_id = parent_git["repo_common_id"]
        return {
            "project_id": pid,
            "kind": "git_worktree" if git_info["is_linked_worktree"] else "git",
            "canonical_root": str(wt_root),
            "canonical_root_label": redact_path(str(wt_root)),
            "exists": True,
            "repo_common_id": git_info["repo_common_id"],
            "parent_repo_id": parent_repo_id,
            "branch": git_info["branch"],
            "is_linked_worktree": git_info["is_linked_worktree"],
        }

    # Case 3: non-Git project with .ship/state.json or control/truth.json anchor
    anchor = _find_non_git_anchor(base_dir)
    if anchor is not None:
        return {
            "project_id": _inode_hash("anchor", anchor),
            "kind": "non_git_anchor",
            "canonical_root": str(anchor),
            "canonical_root_label": redact_path(str(anchor)),
            "exists": True,
            "repo_common_id": None,
            "parent_repo_id": None,
            "branch": None,
            "is_linked_worktree": False,
        }

    # Case 4: plain non-Git directory
    return {
        "project_id": _inode_hash("dir", base_dir),
        "kind": "non_git_dir",
        "canonical_root": str(base_dir),
        "canonical_root_label": redact_path(str(base_dir)),
        "exists": True,
        "repo_common_id": None,
        "parent_repo_id": None,
        "branch": None,
        "is_linked_worktree": False,
    }


def get_pid_start_time(pid: int) -> str | None:
    if pid <= 0:
        return None
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return " ".join(proc.stdout.strip().split())
    except Exception:
        pass
    return None


def is_pid_alive(pid: int | None, expected_start_time: str | None = None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Process exists, owned by another user
        pass
    except OSError:
        return False
    if expected_start_time:
        actual = get_pid_start_time(pid)
        if actual and actual != expected_start_time:
            return False
    return True


def _atomic_write_json(target: Path, data: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    for _ in range(16):
        tmp_name = f".{target.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp"
        tmp_path = target.parent / tmp_name
        try:
            fd = os.open(str(tmp_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_path, target)
        return
    raise RuntimeError(f"无法创建唯一临时锁文件：{target.name}")


def _append_event(events_path: Path, event: dict[str, Any]) -> None:
    events_path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    fd = os.open(str(events_path), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try:
        os.write(fd, line)
        os.fsync(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _project_flock(state_dir: Path, project_id: str):
    flock_path = state_dir / "locks" / f"{project_id}.flock"
    flock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(flock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


@contextlib.contextmanager
def _repo_flock(state_dir: Path, repo_common_id: str):
    flock_path = state_dir / "repos" / f"{repo_common_id}.flock"
    flock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(flock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _default_lock_doc(ident: dict[str, Any]) -> dict[str, Any]:
    return {
        "schemaVersion": "1.0.0",
        "project_id": ident["project_id"],
        "kind": ident["kind"],
        "canonical_root_label": ident["canonical_root_label"],
        "repo_common_id": ident["repo_common_id"],
        "parent_repo_id": ident["parent_repo_id"],
        "branch": ident["branch"],
        "fencing_epoch": 0,
        "writers": {},
        "readers": {},
        "revoked_tokens": [],
        "updated_at": utc_now(),
    }


def _read_lock_doc(lock_path: Path, ident: dict[str, Any]) -> dict[str, Any]:
    if not lock_path.is_file():
        return _default_lock_doc(ident)
    raw = json.loads(lock_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"锁文件格式损坏：{lock_path.name}")
    raw.setdefault("writers", {})
    raw.setdefault("readers", {})
    raw.setdefault("revoked_tokens", [])
    raw.setdefault("fencing_epoch", 0)
    raw["branch"] = ident.get("branch")
    raw["canonical_root_label"] = ident.get("canonical_root_label")
    return raw


def _refresh_liveness(doc: dict[str, Any], now_ts: float | None = None) -> bool:
    """Evaluate lease expiry & reader cleanup in-memory; NEVER silently steals or drops write locks."""
    t_now = now_ts if now_ts is not None else utc_epoch()
    changed = False

    # Prune expired read observers (readers never block writers)
    readers = doc.get("readers", {})
    expired_readers = []
    for tok, rinfo in readers.items():
        last_hb = parse_iso(rinfo.get("last_heartbeat_at") or rinfo.get("acquired_at")) or 0.0
        ttl = int(rinfo.get("ttl_seconds") or DEFAULT_READ_TTL_SECONDS)
        if t_now - last_hb > ttl:
            expired_readers.append(tok)
    for tok in expired_readers:
        readers.pop(tok, None)
        changed = True

    # Evaluate write leases: expiry transitions to STALE_CANDIDATE (NEVER auto-releases)
    for scope_key, w in doc.get("writers", {}).items():
        status = w.get("status", "ACTIVE")
        w["pid_alive"] = is_pid_alive(w.get("host_pid"), w.get("host_pid_start_time"))
        if status == "HANDOFF_PENDING":
            hoff = w.get("handoff") or {}
            exp_ts = parse_iso(hoff.get("expires_at"))
            if exp_ts is not None and t_now > exp_ts:
                w["status"] = "STALE_CANDIDATE"
                w["stale_reason"] = "handoff_expired"
                w["overdue_seconds"] = round(t_now - exp_ts, 1)
                changed = True
            else:
                w["overdue_seconds"] = 0.0
            continue

        last_hb = parse_iso(w.get("last_heartbeat_at") or w.get("acquired_at")) or 0.0
        ttl = int(w.get("ttl_seconds") or DEFAULT_TTL_SECONDS)
        overdue = t_now - last_hb - ttl
        if overdue > 0:
            if w.get("status") != "STALE_CANDIDATE":
                w["status"] = "STALE_CANDIDATE"
                w["stale_reason"] = "lease_ttl_expired"
                changed = True
            w["overdue_seconds"] = round(overdue, 1)
        else:
            w["overdue_seconds"] = 0.0
    return changed


def _update_repo_index(state_dir: Path, ident: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any] | None:
    rcid = ident.get("repo_common_id")
    if not rcid:
        return None
    repo_path = state_dir / "repos" / f"{rcid}.json"
    with _repo_flock(state_dir, rcid):
        if repo_path.is_file():
            try:
                repo_doc = json.loads(repo_path.read_text(encoding="utf-8"))
            except Exception:
                repo_doc = {"repo_common_id": rcid, "worktrees": {}}
        else:
            repo_doc = {"repo_common_id": rcid, "worktrees": {}}
        wts = repo_doc.setdefault("worktrees", {})
        active_writers = [
            {
                "scope": w["scope"],
                "owner_id": w["owner_id"],
                "status": w["status"],
                "stage": w.get("stage"),
            }
            for w in doc.get("writers", {}).values()
        ]
        if active_writers or doc.get("readers"):
            wts[ident["project_id"]] = {
                "project_id": ident["project_id"],
                "root_label": ident["canonical_root_label"],
                "branch": ident.get("branch"),
                "is_linked_worktree": ident.get("is_linked_worktree", False),
                "writers": active_writers,
                "reader_count": len(doc.get("readers", {})),
                "updated_at": utc_now(),
            }
        else:
            wts.pop(ident["project_id"], None)
        repo_doc["updated_at"] = utc_now()
        _atomic_write_json(repo_path, repo_doc)
        return repo_doc


def _read_same_repo_siblings(state_dir: Path, ident: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    rcid = ident.get("repo_common_id")
    if not rcid:
        return [], []
    repo_path = state_dir / "repos" / f"{rcid}.json"
    if not repo_path.is_file():
        return [], []
    try:
        repo_doc = json.loads(repo_path.read_text(encoding="utf-8"))
    except Exception:
        return [], []
    siblings = []
    warnings = []
    cur_branch = ident.get("branch")
    for pid, info in (repo_doc.get("worktrees") or {}).items():
        if pid == ident["project_id"]:
            continue
        siblings.append(info)
        if cur_branch and cur_branch != "HEAD" and info.get("branch") == cur_branch:
            warnings.append(
                f"同 Git 仓库另一 worktree ({pid}) 位于相同分支 {cur_branch}，共享 git stash，禁止裸 git stash pop/drop/clear"
            )
    if siblings and not warnings:
        warnings.append(
            f"检测到同 Git 仓库另有 {len(siblings)} 个活跃 worktree，共享 git stash 与远端推送权限，勿执行裸 git stash pop/drop/clear"
        )
    return siblings, warnings


def _public_writer_view(w: dict[str, Any], include_token: bool = False) -> dict[str, Any]:
    view = {
        "owner_id": w.get("owner_id"),
        "host_app": w.get("host_app"),
        "host_pid": w.get("host_pid"),
        "pid_alive": w.get("pid_alive"),
        "mode": w.get("mode", "write"),
        "scope": w.get("scope", "*"),
        "stage": w.get("stage"),
        "note": w.get("note"),
        "status": w.get("status"),
        "fencing_epoch": w.get("fencing_epoch"),
        "acquired_at": w.get("acquired_at"),
        "last_heartbeat_at": w.get("last_heartbeat_at"),
        "ttl_seconds": w.get("ttl_seconds"),
        "overdue_seconds": w.get("overdue_seconds", 0.0),
    }
    if w.get("status") == "HANDOFF_PENDING" and w.get("handoff"):
        view["handoff_to"] = w["handoff"].get("to")
        view["handoff_expires_at"] = w["handoff"].get("expires_at")
    if include_token:
        view["lease_token"] = w.get("lease_token")
    return view


def _derive_overall_state(doc: dict[str, Any]) -> str:
    writers = list(doc.get("writers", {}).values())
    if not writers:
        return "READ_ONLY" if doc.get("readers") else "UNLOCKED"
    statuses = {w.get("status") for w in writers}
    if "ACTIVE" in statuses:
        return "ACTIVE_WRITE"
    if "HANDOFF_PENDING" in statuses:
        return "HANDOFF_PENDING"
    if "STALE_CANDIDATE" in statuses:
        return "STALE_CANDIDATE"
    return "ACTIVE_WRITE"


def _dirty_git_hint(ident: dict[str, Any]) -> str | None:
    if ident["kind"] not in ("git", "git_worktree") or not ident.get("exists"):
        return None
    rc, out = _run_git(Path(ident["canonical_root"]), ["status", "--porcelain"])
    if rc == 0:
        lines = [ln for ln in out.splitlines() if ln.strip()]
        return f"工作区含 {len(lines)} 项未提交改动" if lines else "工作区干净"
    return None


def _is_token_revoked(doc: dict[str, Any], token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    for entry in doc.get("revoked_tokens", []):
        if entry.get("token") == token:
            return entry
    return None


def op_status(root: str | Path, state_dir: Path | None = None) -> dict[str, Any]:
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"
    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        changed = _refresh_liveness(doc)
        if changed and lock_path.is_file():
            _atomic_write_json(lock_path, doc)
    siblings, repo_warns = _read_same_repo_siblings(sdir, ident)
    return {
        "ok": True,
        "action": "status",
        "state": _derive_overall_state(doc),
        "project_id": ident["project_id"],
        "kind": ident["kind"],
        "canonical_root_label": ident["canonical_root_label"],
        "repo_common_id": ident["repo_common_id"],
        "parent_repo_id": ident["parent_repo_id"],
        "branch": ident["branch"],
        "fencing_epoch": doc["fencing_epoch"],
        "writers": [_public_writer_view(w) for w in doc["writers"].values()],
        "readers": [
            {
                "owner_id": r.get("owner_id"),
                "host_app": r.get("host_app"),
                "scope": r.get("scope"),
                "acquired_at": r.get("acquired_at"),
            }
            for r in doc["readers"].values()
        ],
        "revoked_tokens_count": len(doc.get("revoked_tokens", [])),
        "same_repo_worktrees": siblings,
        "warnings": repo_warns,
        "protection_boundary": "single-host cooperative lock (not OS mandatory lock, not cloud-sync distributed lock)",
    }


def op_list(state_dir: Path | None = None) -> dict[str, Any]:
    sdir = get_state_dir(state_dir)
    locks_dir = sdir / "locks"
    items: list[dict[str, Any]] = []
    for lp in sorted(locks_dir.glob("*.json")):
        pid = lp.stem
        try:
            with _project_flock(sdir, pid):
                doc = json.loads(lp.read_text(encoding="utf-8"))
                changed = _refresh_liveness(doc)
                if changed:
                    _atomic_write_json(lp, doc)
            st = _derive_overall_state(doc)
            if st != "UNLOCKED":
                items.append({
                    "project_id": pid,
                    "state": st,
                    "kind": doc.get("kind"),
                    "canonical_root_label": doc.get("canonical_root_label"),
                    "branch": doc.get("branch"),
                    "fencing_epoch": doc.get("fencing_epoch", 0),
                    "writers": [_public_writer_view(w) for w in doc.get("writers", {}).values()],
                    "reader_count": len(doc.get("readers", {})),
                })
        except Exception:
            continue

    work_root = get_work_root()
    sandboxes: list[dict[str, Any]] = []
    if work_root.is_dir():
        for pdir in sorted(work_root.iterdir()):
            if not pdir.is_dir():
                continue
            for sdir_sub in sorted(pdir.iterdir()):
                if sdir_sub.is_dir():
                    sandboxes.append({
                        "project_id": pdir.name,
                        "session_id": sdir_sub.name,
                        "path": str(sdir_sub),
                    })
    return {
        "ok": True,
        "action": "list",
        "active_locks": items,
        "count": len(items),
        "sandboxes": sandboxes,
    }


def op_acquire(
    root: str | Path,
    *,
    mode: str = "write",
    owner_id: str | None = None,
    scope: str = "*",
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    host_app: str = "cli",
    host_pid: int | None = None,
    stage: str | None = None,
    note: str = "",
    token: str | None = None,
    claim_handoff: str | None = None,
    state_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    if mode not in ("write", "read"):
        return 2, {"ok": False, "error_code": "INVALID_MODE", "error": f"不支持的锁模式：{mode}"}
    norm_scope = normalize_scope(scope)
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"
    events_path = sdir / "locks" / f"{ident['project_id']}.events.jsonl"
    eff_owner = (owner_id or os.environ.get("SHIP_SESSION_ID") or f"session-{os.getpid()}").strip()
    eff_pid = host_pid if host_pid is not None else os.getpid()
    pid_start = get_pid_start_time(eff_pid)
    ttl = max(1, int(ttl_seconds))

    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        _refresh_liveness(doc)

        # Reject any already-revoked token immediately
        rev_hit = _is_token_revoked(doc, token)
        if rev_hit is not None:
            return 1, {
                "ok": False,
                "action": "acquire",
                "error_code": "RULE_LOCK_FENCED",
                "error": (
                    f"[RULE_LOCK_FENCED] 令牌已在 fencing_epoch={rev_hit.get('revoked_epoch')} 被吊销"
                    f"（原因：{rev_hit.get('reason')}），禁止复活复用"
                ),
                "fencing_epoch": doc["fencing_epoch"],
            }

        # Read-only mode: lightweight observer, never blocks other readers, warns if active writer exists
        if mode == "read":
            read_tok = token if token and token in doc["readers"] else secrets.token_hex(16)
            ts = utc_now()
            doc["readers"][read_tok] = {
                "lease_token": read_tok,
                "owner_id": eff_owner,
                "host_app": host_app,
                "host_pid": eff_pid,
                "host_pid_start_time": pid_start,
                "mode": "read",
                "scope": norm_scope,
                "acquired_at": doc["readers"].get(read_tok, {}).get("acquired_at", ts),
                "last_heartbeat_at": ts,
                "ttl_seconds": ttl,
            }
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
            _update_repo_index(sdir, ident, doc)
            _append_event(events_path, {
                "ts": ts, "event": "acquire_read", "owner_id": eff_owner,
                "scope": norm_scope, "fencing_epoch": doc["fencing_epoch"],
            })
            overlapping_writers = [
                _public_writer_view(w) for w in doc["writers"].values()
                if scopes_overlap(w["scope"], norm_scope)
            ]
            warns = []
            if overlapping_writers:
                warns.append("当前项目存在活跃写锁，只读观察可能读到未提交中间态")
            siblings, repo_warns = _read_same_repo_siblings(sdir, ident)
            warns.extend(repo_warns)
            return 0, {
                "ok": True,
                "action": "acquire",
                "mode": "read",
                "project_id": ident["project_id"],
                "scope": norm_scope,
                "lease_token": read_tok,
                "fencing_epoch": doc["fencing_epoch"],
                "active_writers": overlapping_writers,
                "warnings": warns,
            }

        # Write mode: handle claim_handoff path first
        if claim_handoff:
            matched_scope = None
            matched_writer = None
            for sc, w in doc["writers"].items():
                hoff = w.get("handoff") or {}
                if w.get("status") == "HANDOFF_PENDING" and hoff.get("code") == claim_handoff:
                    matched_scope = sc
                    matched_writer = w
                    break
            if matched_writer is None or matched_scope is None:
                return 1, {
                    "ok": False,
                    "action": "acquire",
                    "error_code": "INVALID_HANDOFF_CODE",
                    "error": "交接码无效、已使用或已过期，请核对 status 或由原持锁者重新 handoff",
                }
            # Retire previous owner's token into revoked_tokens so old session cannot silently keep writing
            old_tok = matched_writer["lease_token"]
            new_epoch = int(doc["fencing_epoch"]) + 1
            doc["fencing_epoch"] = new_epoch
            doc["revoked_tokens"].append({
                "token": old_tok,
                "owner_id": matched_writer.get("owner_id"),
                "scope": matched_scope,
                "revoked_at": utc_now(),
                "revoked_epoch": new_epoch,
                "reason": f"handoff_claimed_by:{eff_owner}",
            })
            doc["revoked_tokens"] = doc["revoked_tokens"][-MAX_REVOKED_HISTORY:]
            new_tok = secrets.token_hex(16)
            ts = utc_now()
            doc["writers"][matched_scope] = {
                "lease_token": new_tok,
                "owner_id": eff_owner,
                "host_app": host_app,
                "host_pid": eff_pid,
                "host_pid_start_time": pid_start,
                "mode": "write",
                "scope": matched_scope,
                "stage": stage or matched_writer.get("stage"),
                "note": note or (matched_writer.get("handoff") or {}).get("note", ""),
                "status": "ACTIVE",
                "fencing_epoch": new_epoch,
                "acquired_at": ts,
                "last_heartbeat_at": ts,
                "ttl_seconds": ttl,
                "handoff": None,
            }
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
            _update_repo_index(sdir, ident, doc)
            _append_event(events_path, {
                "ts": ts, "event": "claim_handoff", "from_owner": matched_writer.get("owner_id"),
                "to_owner": eff_owner, "scope": matched_scope, "fencing_epoch": new_epoch,
            })
            sandbox = get_sandbox_dir(ident["project_id"], eff_owner)
            return 0, {
                "ok": True,
                "action": "acquire",
                "claimed_handoff": True,
                "mode": "write",
                "project_id": ident["project_id"],
                "scope": matched_scope,
                "owner_id": eff_owner,
                "lease_token": new_tok,
                "fencing_epoch": new_epoch,
                "sandbox_dir": str(sandbox),
                "previous_owner": matched_writer.get("owner_id"),
            }

        # Write mode: check idempotent re-acquire for exact same scope + owner + token
        existing_exact = doc["writers"].get(norm_scope)
        if (
            existing_exact is not None
            and token
            and existing_exact.get("lease_token") == token
            and existing_exact.get("owner_id") == eff_owner
            and existing_exact.get("status") in ("ACTIVE", "STALE_CANDIDATE")
        ):
            ts = utc_now()
            existing_exact["status"] = "ACTIVE"
            existing_exact["last_heartbeat_at"] = ts
            existing_exact["ttl_seconds"] = ttl
            existing_exact["host_pid"] = eff_pid
            existing_exact["host_pid_start_time"] = pid_start
            if stage:
                existing_exact["stage"] = stage
            if note:
                existing_exact["note"] = note
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
            _update_repo_index(sdir, ident, doc)
            sandbox = get_sandbox_dir(ident["project_id"], eff_owner)
            return 0, {
                "ok": True,
                "action": "acquire",
                "idempotent": True,
                "mode": "write",
                "project_id": ident["project_id"],
                "scope": norm_scope,
                "owner_id": eff_owner,
                "lease_token": token,
                "fencing_epoch": existing_exact["fencing_epoch"],
                "sandbox_dir": str(sandbox),
            }

        # Check overlapping scopes with ANY existing writer (ACTIVE / HANDOFF_PENDING / STALE_CANDIDATE)
        conflicts = [
            w for w in doc["writers"].values()
            if scopes_overlap(w["scope"], norm_scope)
        ]
        if conflicts:
            first = conflicts[0]
            dirty_hint = _dirty_git_hint(ident)
            st = first.get("status", "ACTIVE")
            if st == "HANDOFF_PENDING":
                err_code = "RULE_LOCK_HANDOFF_PENDING"
                msg = (
                    f"[RULE_LOCK_HANDOFF_PENDING] 项目锁处于交接挂起态（原持锁者 {first['owner_id']}，scope={first['scope']}），"
                    "请凭交接码执行 acquire --claim-handoff <code> 接管，严禁第三者插队"
                )
            elif st == "STALE_CANDIDATE":
                err_code = "RULE_LOCK_STALE"
                msg = (
                    f"[RULE_LOCK_STALE] 存在超时未释放写锁（STALE_CANDIDATE，原持锁者 {first['owner_id']}，"
                    f"scope={first['scope']}，pid_alive={first.get('pid_alive')}，超时 {first.get('overdue_seconds')}s"
                    + (f"，{dirty_hint}" if dirty_hint else "")
                    + "）；绝不静默夺锁，确认崩溃后请显式执行 recover --confirm-stale --reason \"...\""
                )
            else:
                err_code = "RULE_LOCK_CONFLICT"
                msg = (
                    f"[RULE_LOCK_CONFLICT] 另一活跃会话正持有重叠写锁（owner={first['owner_id']}，"
                    f"scope={first['scope']}，stage={first.get('stage') or '-'}，epoch={first.get('fencing_epoch')}）"
                )
            return 1, {
                "ok": False,
                "action": "acquire",
                "error_code": err_code,
                "error": msg,
                "project_id": ident["project_id"],
                "requested_scope": norm_scope,
                "conflicts": [_public_writer_view(c) for c in conflicts],
                "dirty_hint": dirty_hint,
            }

        # Grant new write lease
        new_epoch = int(doc["fencing_epoch"]) + 1
        doc["fencing_epoch"] = new_epoch
        new_tok = secrets.token_hex(16)
        ts = utc_now()
        doc["writers"][norm_scope] = {
            "lease_token": new_tok,
            "owner_id": eff_owner,
            "host_app": host_app,
            "host_pid": eff_pid,
            "host_pid_start_time": pid_start,
            "mode": "write",
            "scope": norm_scope,
            "stage": stage,
            "note": note,
            "status": "ACTIVE",
            "fencing_epoch": new_epoch,
            "acquired_at": ts,
            "last_heartbeat_at": ts,
            "ttl_seconds": ttl,
            "handoff": None,
        }
        doc["updated_at"] = ts
        _atomic_write_json(lock_path, doc)
        _update_repo_index(sdir, ident, doc)
        _append_event(events_path, {
            "ts": ts, "event": "acquire_write", "owner_id": eff_owner,
            "scope": norm_scope, "fencing_epoch": new_epoch, "stage": stage,
        })
        siblings, repo_warns = _read_same_repo_siblings(sdir, ident)
        sandbox = get_sandbox_dir(ident["project_id"], eff_owner)
        return 0, {
            "ok": True,
            "action": "acquire",
            "idempotent": False,
            "mode": "write",
            "project_id": ident["project_id"],
            "kind": ident["kind"],
            "canonical_root_label": ident["canonical_root_label"],
            "scope": norm_scope,
            "owner_id": eff_owner,
            "lease_token": new_tok,
            "fencing_epoch": new_epoch,
            "ttl_seconds": ttl,
            "sandbox_dir": str(sandbox),
            "same_repo_worktrees": siblings,
            "warnings": repo_warns,
        }


def op_heartbeat(
    root: str | Path,
    *,
    token: str,
    stage: str | None = None,
    note: str | None = None,
    ttl_seconds: int | None = None,
    state_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    if not token:
        return 2, {"ok": False, "error_code": "TOKEN_REQUIRED", "error": "heartbeat 必须提供 --token"}
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"

    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        _refresh_liveness(doc)
        rev_hit = _is_token_revoked(doc, token)
        if rev_hit is not None:
            return 1, {
                "ok": False,
                "action": "heartbeat",
                "error_code": "RULE_LOCK_FENCED",
                "error": f"[RULE_LOCK_FENCED] 令牌已被围栏吊销（revoked_epoch={rev_hit.get('revoked_epoch')}）",
            }
        # Match writer
        for sc, w in doc["writers"].items():
            if w.get("lease_token") == token:
                if w.get("status") == "HANDOFF_PENDING":
                    return 1, {
                        "ok": False,
                        "action": "heartbeat",
                        "error_code": "HANDOFF_PENDING",
                        "error": "当前锁处于交接挂起态，禁止续期",
                    }
                ts = utc_now()
                w["last_heartbeat_at"] = ts
                w["status"] = "ACTIVE"
                w["overdue_seconds"] = 0.0
                if stage is not None:
                    w["stage"] = stage
                if note is not None:
                    w["note"] = note
                if ttl_seconds is not None:
                    w["ttl_seconds"] = max(1, int(ttl_seconds))
                doc["updated_at"] = ts
                _atomic_write_json(lock_path, doc)
                return 0, {
                    "ok": True,
                    "action": "heartbeat",
                    "mode": "write",
                    "project_id": ident["project_id"],
                    "scope": sc,
                    "fencing_epoch": w["fencing_epoch"],
                    "last_heartbeat_at": ts,
                }
        # Match reader
        if token in doc["readers"]:
            ts = utc_now()
            doc["readers"][token]["last_heartbeat_at"] = ts
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
            return 0, {
                "ok": True,
                "action": "heartbeat",
                "mode": "read",
                "project_id": ident["project_id"],
                "last_heartbeat_at": ts,
            }
        return 1, {
            "ok": False,
            "action": "heartbeat",
            "error_code": "INVALID_TOKEN",
            "error": "令牌不匹配或锁已释放",
        }


def op_release(
    root: str | Path,
    *,
    token: str,
    clean_sandbox: bool = False,
    state_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    if not token:
        return 2, {"ok": False, "error_code": "TOKEN_REQUIRED", "error": "release 必须提供 --token"}
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"
    events_path = sdir / "locks" / f"{ident['project_id']}.events.jsonl"

    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        _refresh_liveness(doc)
        rev_hit = _is_token_revoked(doc, token)
        if rev_hit is not None:
            return 1, {
                "ok": False,
                "action": "release",
                "error_code": "RULE_LOCK_FENCED",
                "error": f"[RULE_LOCK_FENCED] 令牌已被吊销（epoch={rev_hit.get('revoked_epoch')}），禁止释放他人新锁",
            }
        for sc, w in list(doc["writers"].items()):
            if w.get("lease_token") == token:
                owner = w.get("owner_id")
                doc["writers"].pop(sc, None)
                ts = utc_now()
                doc["updated_at"] = ts
                _atomic_write_json(lock_path, doc)
                _update_repo_index(sdir, ident, doc)
                _append_event(events_path, {
                    "ts": ts, "event": "release_write", "owner_id": owner,
                    "scope": sc, "fencing_epoch": doc["fencing_epoch"],
                })
                cleaned_path = None
                if clean_sandbox and owner:
                    sb = get_work_root() / ident["project_id"] / sanitize_session_slug(owner)
                    if sb.is_dir() and not sb.is_symlink():
                        shutil.rmtree(sb, ignore_errors=True)
                        cleaned_path = str(sb)
                return 0, {
                    "ok": True,
                    "action": "release",
                    "mode": "write",
                    "project_id": ident["project_id"],
                    "scope": sc,
                    "owner_id": owner,
                    "cleaned_sandbox": cleaned_path,
                }
        if token in doc["readers"]:
            owner = doc["readers"].pop(token).get("owner_id")
            ts = utc_now()
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
            _update_repo_index(sdir, ident, doc)
            _append_event(events_path, {
                "ts": ts, "event": "release_read", "owner_id": owner,
                "fencing_epoch": doc["fencing_epoch"],
            })
            return 0, {
                "ok": True,
                "action": "release",
                "mode": "read",
                "project_id": ident["project_id"],
                "owner_id": owner,
            }
        return 1, {
            "ok": False,
            "action": "release",
            "error_code": "INVALID_TOKEN",
            "error": "错误令牌：拒绝释放不属于当前令牌的锁",
        }


def op_handoff(
    root: str | Path,
    *,
    token: str,
    to: str = "next-session",
    note: str = "",
    handoff_ttl_seconds: int = DEFAULT_HANDOFF_TTL_SECONDS,
    state_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    if not token:
        return 2, {"ok": False, "error_code": "TOKEN_REQUIRED", "error": "handoff 必须提供 --token"}
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"
    events_path = sdir / "locks" / f"{ident['project_id']}.events.jsonl"

    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        _refresh_liveness(doc)
        rev_hit = _is_token_revoked(doc, token)
        if rev_hit is not None:
            return 1, {
                "ok": False,
                "action": "handoff",
                "error_code": "RULE_LOCK_FENCED",
                "error": "[RULE_LOCK_FENCED] 已吊销令牌禁止发起交接",
            }
        for sc, w in doc["writers"].items():
            if w.get("lease_token") == token:
                code = "HO-" + secrets.token_hex(8)
                ts_epoch = utc_epoch()
                ts = datetime.fromtimestamp(ts_epoch, timezone.utc).isoformat()
                exp = datetime.fromtimestamp(ts_epoch + max(60, int(handoff_ttl_seconds)), timezone.utc).isoformat()
                w["status"] = "HANDOFF_PENDING"
                w["handoff"] = {
                    "code": code,
                    "to": to,
                    "note": note,
                    "created_at": ts,
                    "expires_at": exp,
                }
                doc["updated_at"] = ts
                _atomic_write_json(lock_path, doc)
                _update_repo_index(sdir, ident, doc)
                _append_event(events_path, {
                    "ts": ts, "event": "handoff", "owner_id": w.get("owner_id"),
                    "to": to, "scope": sc, "fencing_epoch": doc["fencing_epoch"],
                })
                return 0, {
                    "ok": True,
                    "action": "handoff",
                    "project_id": ident["project_id"],
                    "scope": sc,
                    "handoff_code": code,
                    "to": to,
                    "expires_at": exp,
                    "fencing_epoch": doc["fencing_epoch"],
                }
        return 1, {
            "ok": False,
            "action": "handoff",
            "error_code": "INVALID_TOKEN",
            "error": "令牌不匹配，无法发起交接",
        }


def op_recover(
    root: str | Path,
    *,
    confirm_stale: bool,
    reason: str,
    scope: str = "*",
    new_owner: str | None = None,
    host_app: str = "cli",
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    force_active: bool = False,
    state_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    if not confirm_stale:
        return 2, {
            "ok": False,
            "action": "recover",
            "error_code": "CONFIRM_STALE_REQUIRED",
            "error": "recover 必须显式传入 --confirm-stale 与 --reason，严禁静默夺锁",
        }
    if not (reason or "").strip() or len(reason.strip()) < 3:
        return 2, {
            "ok": False,
            "action": "recover",
            "error_code": "REASON_REQUIRED",
            "error": "recover 必须提供清晰的 --reason 说明原会话异常原因",
        }
    norm_scope = normalize_scope(scope)
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"
    events_path = sdir / "locks" / f"{ident['project_id']}.events.jsonl"

    with _project_flock(sdir, ident["project_id"]):
        doc = _read_lock_doc(lock_path, ident)
        _refresh_liveness(doc)
        targets = [
            (sc, w) for sc, w in doc["writers"].items()
            if scopes_overlap(sc, norm_scope)
        ]
        if not targets:
            return 1, {
                "ok": False,
                "action": "recover",
                "error_code": "NO_LOCK_TO_RECOVER",
                "error": "当前 scope 无待恢复写锁",
            }
        if not force_active:
            active_non_stale = [w for _, w in targets if w.get("status") != "STALE_CANDIDATE"]
            if active_non_stale:
                return 1, {
                    "ok": False,
                    "action": "recover",
                    "error_code": "LOCK_STILL_ACTIVE",
                    "error": (
                        f"写锁尚未超时（status={active_non_stale[0].get('status')}，"
                        f"owner={active_non_stale[0].get('owner_id')}），拒绝抢占活跃锁（如确已强制中断请显式加 --force-active）"
                    ),
                    "active_writers": [_public_writer_view(w) for w in active_non_stale],
                }

        new_epoch = int(doc["fencing_epoch"]) + 1
        doc["fencing_epoch"] = new_epoch
        ts = utc_now()
        revoked_summary = []
        for sc, w in targets:
            doc["writers"].pop(sc, None)
            doc["revoked_tokens"].append({
                "token": w["lease_token"],
                "owner_id": w.get("owner_id"),
                "scope": sc,
                "revoked_at": ts,
                "revoked_epoch": new_epoch,
                "reason": reason.strip(),
            })
            revoked_summary.append({"owner_id": w.get("owner_id"), "scope": sc})
        doc["revoked_tokens"] = doc["revoked_tokens"][-MAX_REVOKED_HISTORY:]

        new_token = None
        if new_owner and new_owner.strip():
            eff_owner = new_owner.strip()
            eff_pid = os.getpid()
            new_token = secrets.token_hex(16)
            doc["writers"][norm_scope] = {
                "lease_token": new_token,
                "owner_id": eff_owner,
                "host_app": host_app,
                "host_pid": eff_pid,
                "host_pid_start_time": get_pid_start_time(eff_pid),
                "mode": "write",
                "scope": norm_scope,
                "stage": None,
                "note": f"recovered: {reason.strip()}",
                "status": "ACTIVE",
                "fencing_epoch": new_epoch,
                "acquired_at": ts,
                "last_heartbeat_at": ts,
                "ttl_seconds": max(1, int(ttl_seconds)),
                "handoff": None,
            }

        doc["updated_at"] = ts
        _atomic_write_json(lock_path, doc)
        _update_repo_index(sdir, ident, doc)
        _append_event(events_path, {
            "ts": ts, "event": "recover", "scope": norm_scope,
            "new_owner": new_owner, "revoked": revoked_summary,
            "fencing_epoch": new_epoch, "reason": reason.strip(),
        })
        res = {
            "ok": True,
            "action": "recover",
            "project_id": ident["project_id"],
            "scope": norm_scope,
            "fencing_epoch": new_epoch,
            "revoked": revoked_summary,
            "reason": reason.strip(),
        }
        if new_token:
            res["lease_token"] = new_token
            res["owner_id"] = new_owner.strip()
            res["sandbox_dir"] = str(get_sandbox_dir(ident["project_id"], new_owner.strip()))
        return 0, res


def check_write_access(
    root: str | Path,
    *,
    token: str | None = None,
    owner_id: str | None = None,
    fencing_epoch: int | None = None,
    scope: str = "*",
    lock_policy: str = "smart",
    auto_heartbeat: bool = True,
    state_dir: Path | None = None,
) -> tuple[str, str | None, dict[str, Any]]:
    """Evaluate write permission for ship_guard.py / ship.py under smart | advisory | enforce modes.

    Returns:
        (decision, reason, meta) where decision in ("allow", "warn", "deny").
    """
    policy_mode = (lock_policy or "smart").strip().lower()
    if policy_mode not in ("smart", "advisory", "enforce"):
        policy_mode = "smart"
    norm_scope = normalize_scope(scope)
    sdir = get_state_dir(state_dir)
    ident = resolve_project_identity(root)
    lock_path = sdir / "locks" / f"{ident['project_id']}.json"

    with _project_flock(sdir, ident["project_id"]):
        if not lock_path.is_file():
            if policy_mode == "enforce":
                return (
                    "deny",
                    "[RULE_LOCK_REQUIRED] 当前策略 lockPolicy=enforce 要求写入前先执行 ship_lock.py acquire 获取写锁",
                    {"project_id": ident["project_id"], "state": "UNLOCKED"},
                )
            return ("allow", None, {"project_id": ident["project_id"], "state": "UNLOCKED"})

        doc = _read_lock_doc(lock_path, ident)
        changed = _refresh_liveness(doc)

        # 1. Hard-fence revoked tokens ALWAYS (regardless of smart/advisory/enforce!)
        rev_hit = _is_token_revoked(doc, token)
        if rev_hit is not None:
            if changed:
                _atomic_write_json(lock_path, doc)
            return (
                "deny",
                f"[RULE_LOCK_FENCED] 当前会话持有的写锁令牌已在 fencing_epoch={rev_hit.get('revoked_epoch')} 被吊销"
                f"（原因：{rev_hit.get('reason')}），已硬阻断旧会话复活写入！",
                {"project_id": ident["project_id"], "fencing_epoch": doc["fencing_epoch"]},
            )

        # 2. Hard-fence lagging fencing_epoch ALWAYS
        if fencing_epoch is not None and int(fencing_epoch) < int(doc["fencing_epoch"]):
            if changed:
                _atomic_write_json(lock_path, doc)
            return (
                "deny",
                f"[RULE_LOCK_FENCED] 当前会话围栏号（epoch={fencing_epoch}）落后于最新围栏（epoch={doc['fencing_epoch']}），"
                "已硬阻断过期会话复活写入！",
                {"project_id": ident["project_id"], "fencing_epoch": doc["fencing_epoch"]},
            )

        # 3. Check overlapping writers
        overlapping = [
            (sc, w) for sc, w in doc["writers"].items()
            if scopes_overlap(sc, norm_scope)
        ]
        if not overlapping:
            if changed:
                _atomic_write_json(lock_path, doc)
            if policy_mode == "enforce":
                return (
                    "deny",
                    "[RULE_LOCK_REQUIRED] 当前策略 lockPolicy=enforce 要求写入前先执行 ship_lock.py acquire 获取写锁",
                    {"project_id": ident["project_id"], "state": "UNLOCKED"},
                )
            return ("allow", None, {"project_id": ident["project_id"], "state": "UNLOCKED"})

        # Check if caller IS the legitimate holder of EVERY overlapping scope
        holder_matched = []
        foreign_conflicts = []
        for sc, w in overlapping:
            if w.get("status") == "HANDOFF_PENDING":
                foreign_conflicts.append(w)
                continue
            token_ok = bool(token and w.get("lease_token") == token)
            owner_ok = bool(not token and owner_id and w.get("owner_id") == owner_id and w.get("status") == "ACTIVE")
            if token_ok or owner_ok:
                holder_matched.append((sc, w))
            else:
                foreign_conflicts.append(w)

        if foreign_conflicts:
            if changed:
                _atomic_write_json(lock_path, doc)
            first = foreign_conflicts[0]
            st = first.get("status", "ACTIVE")
            if st == "HANDOFF_PENDING":
                reason = (
                    f"[RULE_LOCK_HANDOFF_PENDING] 项目锁处于未认领交接态（原持锁者 {first['owner_id']}，scope={first['scope']}），"
                    "请先用 acquire --claim-handoff <code> 认领后再写入"
                )
            elif st == "STALE_CANDIDATE":
                reason = (
                    f"[RULE_LOCK_STALE] 项目存在超时未恢复写锁（owner={first['owner_id']}，scope={first['scope']}），"
                    "请先确认原会话状态并执行 ship_lock.py recover --confirm-stale --reason \"...\""
                )
            else:
                reason = (
                    f"[RULE_LOCK_CONFLICT] 另一活跃会话（owner={first['owner_id']}，scope={first['scope']}，"
                    f"epoch={first.get('fencing_epoch')}）正持有本项目写锁，禁止并发写入"
                )
            decision = "warn" if policy_mode == "advisory" else "deny"
            return (decision, reason, {"project_id": ident["project_id"], "conflict": _public_writer_view(first)})

        # Caller is legitimate holder: auto-heartbeat seamlessly
        if auto_heartbeat and holder_matched:
            ts = utc_now()
            for _, w in holder_matched:
                w["last_heartbeat_at"] = ts
                w["status"] = "ACTIVE"
                w["overdue_seconds"] = 0.0
            doc["updated_at"] = ts
            _atomic_write_json(lock_path, doc)
        elif changed:
            _atomic_write_json(lock_path, doc)

        return (
            "allow",
            None,
            {
                "project_id": ident["project_id"],
                "state": "ACTIVE_WRITE",
                "fencing_epoch": doc["fencing_epoch"],
                "auto_heartbeated": auto_heartbeat,
            },
        )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ship_lock.py",
        description=(
            "SHIP 1.1.0 通用本地跨进程/跨会话项目写锁与运行时隔离工具（纯标准库）。"
            "支持 status / list / acquire / heartbeat / release / handoff / recover 七命令集。"
        ),
    )
    ap.add_argument("--state-dir", default=None, help="覆盖运行时状态目录（默认 ~/.local/state/ship，测试可用 /tmp）")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p_st = sub.add_parser("status", help="查看指定项目的锁状态、围栏号与同仓 worktree 信息")
    p_st.add_argument("--root", default=".", help="项目根目录路径")
    p_st.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("list", help="列出本机所有活跃/交接挂起/超时写锁及沙箱目录")
    p_ls.add_argument("--json", action="store_true")

    p_acq = sub.add_parser("acquire", help="申请读/写锁或凭 --claim-handoff 接管")
    p_acq.add_argument("--root", default=".")
    p_acq.add_argument("--mode", choices=["write", "read"], default="write")
    p_acq.add_argument("--owner", default=None, help="会话/持锁者标识")
    p_acq.add_argument("--scope", default="*", help="作用域（* 或 Monorepo 相对子路径）")
    p_acq.add_argument("--ttl", type=int, default=DEFAULT_TTL_SECONDS)
    p_acq.add_argument("--host-app", default="cli")
    p_acq.add_argument("--host-pid", type=int, default=None)
    p_acq.add_argument("--stage", default=None)
    p_acq.add_argument("--note", default="")
    p_acq.add_argument("--token", default=None, help="同会话幂等重入令牌")
    p_acq.add_argument("--claim-handoff", default=None, help="凭 handoff 签发的一次性交接码无缝接管")
    p_acq.add_argument("--json", action="store_true")

    p_hb = sub.add_parser("heartbeat", help="凭 --token 续期并刷新阶段")
    p_hb.add_argument("--root", default=".")
    p_hb.add_argument("--token", required=True)
    p_hb.add_argument("--stage", default=None)
    p_hb.add_argument("--note", default=None)
    p_hb.add_argument("--ttl", type=int, default=None)
    p_hb.add_argument("--json", action="store_true")

    p_rel = sub.add_parser("release", help="凭 --token 正常释放锁")
    p_rel.add_argument("--root", default=".")
    p_rel.add_argument("--token", required=True)
    p_rel.add_argument("--clean-sandbox", action="store_true", help="释放时同步清理本会话 /tmp/ship-work 沙箱")
    p_rel.add_argument("--json", action="store_true")

    p_ho = sub.add_parser("handoff", help="凭 --token 挂起交接并签发一次性交接码")
    p_ho.add_argument("--root", default=".")
    p_ho.add_argument("--token", required=True)
    p_ho.add_argument("--to", default="next-session")
    p_ho.add_argument("--note", default="")
    p_ho.add_argument("--handoff-ttl", type=int, default=DEFAULT_HANDOFF_TTL_SECONDS)
    p_ho.add_argument("--json", action="store_true")

    p_rec = sub.add_parser("recover", help="对 STALE_CANDIDATE 执行留痕围栏接管并吊销旧令牌")
    p_rec.add_argument("--root", default=".")
    p_rec.add_argument("--scope", default="*")
    p_rec.add_argument("--confirm-stale", action="store_true", help="必须显式确认原会话已超时/异常")
    p_rec.add_argument("--force-active", action="store_true", help="强制接管未超时活跃锁（仅确知进程中断时使用）")
    p_rec.add_argument("--reason", required=True, help="恢复接管原因（写入审计流水）")
    p_rec.add_argument("--owner", default=None, help="可选：接管后立即为新会话签发写锁")
    p_rec.add_argument("--host-app", default="cli")
    p_rec.add_argument("--ttl", type=int, default=DEFAULT_TTL_SECONDS)
    p_rec.add_argument("--json", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    sdir = Path(args.state_dir).expanduser().resolve() if args.state_dir else None

    if args.subcmd == "status":
        rep = op_status(args.root, state_dir=sdir)
        rc = 0
    elif args.subcmd == "list":
        rep = op_list(state_dir=sdir)
        rc = 0
    elif args.subcmd == "acquire":
        rc, rep = op_acquire(
            args.root,
            mode=args.mode,
            owner_id=args.owner,
            scope=args.scope,
            ttl_seconds=args.ttl,
            host_app=args.host_app,
            host_pid=args.host_pid,
            stage=args.stage,
            note=args.note,
            token=args.token,
            claim_handoff=args.claim_handoff,
            state_dir=sdir,
        )
    elif args.subcmd == "heartbeat":
        rc, rep = op_heartbeat(
            args.root,
            token=args.token,
            stage=args.stage,
            note=args.note,
            ttl_seconds=args.ttl,
            state_dir=sdir,
        )
    elif args.subcmd == "release":
        rc, rep = op_release(
            args.root,
            token=args.token,
            clean_sandbox=args.clean_sandbox,
            state_dir=sdir,
        )
    elif args.subcmd == "handoff":
        rc, rep = op_handoff(
            args.root,
            token=args.token,
            to=args.to,
            note=args.note,
            handoff_ttl_seconds=args.handoff_ttl,
            state_dir=sdir,
        )
    elif args.subcmd == "recover":
        rc, rep = op_recover(
            args.root,
            confirm_stale=args.confirm_stale,
            reason=args.reason,
            scope=args.scope,
            new_owner=args.owner,
            host_app=args.host_app,
            ttl_seconds=args.ttl,
            force_active=args.force_active,
            state_dir=sdir,
        )
    else:
        ap.print_help(sys.stderr)
        return 2

    if getattr(args, "json", False):
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        if rc == 0:
            print(json.dumps(rep, ensure_ascii=False))
        else:
            print(rep.get("error") or json.dumps(rep, ensure_ascii=False), file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
