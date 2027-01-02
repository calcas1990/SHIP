"""SHIP 1.1.0 config-driven L0 safety & lifecycle hook executor.
Supports Antigravity Lifecycle Hooks (SessionStart, PreToolUse, Stop) via camelCase protojson
and OpenAI Codex Lifecycle Hooks (`--host codex`) via PreToolUse/SessionStart/Stop protocol,
as well as standalone file scanning. Uses `ship_policy.py` as the single Fail-Closed policy and
frozen-archive source of truth. Zero personal paths or private project names are hardcoded.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"
SCRIPT_DIR = Path(__file__).resolve().parent
SHIP_DEV_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ship_policy  # noqa: E402
try:
    import ship_lock  # noqa: E402
except ImportError:
    ship_lock = None  # type: ignore[assignment]

DEFAULT_POLICY = ship_policy.DEFAULT_POLICY

SECRET_PATTERNS = [
    ("OPENAI_OR_API_KEY", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("PRIVATE_KEY_PEM", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
]

PUBLISH_CMD_PATTERNS = [
    ("GIT_PUSH", re.compile(r"(?:^|[;&|]\s*|\s)git\s+push(?:\s|$)")),
    ("GH_RELEASE", re.compile(r"(?:^|[;&|]\s*|\s)gh\s+release\s+(?:create|upload|edit|delete)(?:\s|$)")),
    ("GH_REPO_PUBLIC", re.compile(r"(?:^|[;&|]\s*|\s)gh\s+repo\s+edit\b.*--visibility[\s=]+public\b")),
    ("PACKAGE_PUBLISH", re.compile(r"(?:^|[;&|]\s*|\s)(?:npm\s+publish|cargo\s+publish|twine\s+upload)(?:\s|$)")),
    ("APPLE_NOTARIZE", re.compile(r"(?:^|[;&|]\s*|\s)xcrun\s+notarytool\s+submit(?:\s|$)")),
]

FINDER_MUTATION_RE = re.compile(
    r"\bdefaults\s+(?:write|delete)\s+com\.apple\.finder\s+(?:ShowPathbar|ShowStatusBar)\b",
    re.IGNORECASE,
)

SYS_APP_WRITE_RE = re.compile(
    r"(?:(?:\brm|\bmv|\bcp|\brsync|\bditto|\binstall|\bchmod|\bcodesign)\b[^\n;|&]*/Applications/[^\s;|&]+\.app\b"
    r"|>\s*/Applications/[^\s;|&]+)",
)

APP_SUPPORT_WRITE_RE = re.compile(
    r"(?:\brm|\bmv|\bcp|\brsync|\btee)\b[^\n;|&]*Library/Application(?:\\ |\s+)Support/",
)

SHELL_MUTATE_VERBS_RE = re.compile(
    r"(?:\b(?:rm|mv|cp|mkdir|touch|chmod|chown|truncate|tee|git\s+(?:add|commit|checkout|switch|merge|rebase|reset|stash|cherry-pick|apply))\b"
    r"|\bsed\s+-i\b|\bperl\s+-[a-zA-Z]*i\b|>{1,2})"
)

LOCKFILE_CMD_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:cargo\s+update|pnpm\s+update|yarn\s+upgrade|swift\s+package\s+update"
    r"|npm\s+update|poetry\s+update|uv\s+lock\s+--upgrade)\b"
)


ALLOW_PUBLISH_INLINE_RE = re.compile(r"(?:^|[;&|]\s*|\benv\s+)SHIP_ALLOW_PUBLISH=1\s+")
PATCH_FILE_HEADER_RE = re.compile(r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$", re.MULTILINE)


def has_gitleaks() -> bool:
    if os.environ.get("SHIP_FORCE_NO_GITLEAKS") == "1":
        return False
    return shutil.which("gitleaks") is not None


def deep_merge_policy(base: dict, override: dict) -> dict:
    return ship_policy.deep_merge_policy(base, override)


def resolve_workspace(payload: dict) -> Path:
    ws_list = payload.get("workspacePaths") or []
    if ws_list:
        return Path(ws_list[0]).expanduser().resolve()
    cwd = payload.get("cwd")
    if cwd:
        return Path(cwd).expanduser().resolve()
    return Path.cwd().resolve()


def resolve_active_roots(payload: dict, workspace: Path) -> list[Path]:
    roots: list[Path] = [workspace.resolve()]
    cwd = payload.get("cwd")
    if cwd:
        try:
            cwd_resolved = Path(cwd).expanduser().resolve()
            if cwd_resolved not in roots:
                roots.append(cwd_resolved)
        except Exception:
            pass
    return roots


def load_policy_result(workspace: Path, explicit_profile: str | Path | None = None) -> ship_policy.PolicyLoadResult:
    return ship_policy.load_policy_result(workspace, explicit_profile=explicit_profile)


def load_policy(workspace: Path, explicit_profile: str | Path | None = None) -> dict:
    res = load_policy_result(workspace, explicit_profile=explicit_profile)
    if not res.is_ok:
        raise RuntimeError(f"[{res.error_code}] {res.error_detail}")
    return res.policy


def is_within(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def matches_frozen(rel_posix: str, patterns: list[str]) -> str | None:
    return ship_policy.matches_frozen(rel_posix, patterns)


def scan_secrets(text: str) -> str | None:
    if not text:
        return None
    for rule_name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            return rule_name
    return None


def check_target_path(
    raw_path: str,
    workspace: Path,
    policy: dict,
    artifact_dir: str | None = None,
    active_roots: list[Path] | None = None,
) -> tuple[str, str] | None:
    p = Path(raw_path).expanduser()
    if not p.is_absolute():
        target = (workspace / p).resolve()
    else:
        target = p.resolve()

    roots = active_roots if active_roots else [workspace.resolve()]

    # 1. System Applications & real user Application Support check
    target_str = target.as_posix()
    if target_str.startswith("/Applications/") or "/Library/Application Support/" in target_str:
        return (
            "deny",
            f"[RULE_SYSTEM_APP_TOUCH] 禁止修改宿主机应用程序或真实用户数据目录：{raw_path}",
        )

    # 2. Explicit protectedExternalDirs check (auto-allow active workspace / cwd itself; redacted rule ID)
    valid_ext_dirs = [
        ext for ext in policy.get("protectedExternalDirs", [])
        if isinstance(ext, str) and ext.strip() and "Example-" not in ext
    ]
    for idx, ext in enumerate(valid_ext_dirs, 1):
        ext_path = Path(ext).expanduser().resolve()
        if any(is_within(ar, ext_path) for ar in roots):
            continue
        if is_within(target, ext_path):
            return (
                "deny",
                f"[RULE_PROTECTED_EXTERNAL_PATH] 命中本地配置保护目录（零触碰隔离，规则 PRIV_DIR_#{idx:02d}）",
            )

    # 3. Inside workspace checks
    if is_within(target, workspace):
        rel_posix = target.relative_to(workspace).as_posix()
        frozen_hit = matches_frozen(rel_posix, policy.get("frozenPaths", []))
        if frozen_hit:
            return (
                "deny",
                f"[RULE_FROZEN_PATH] 命中只读冻结归档路径（{frozen_hit}），禁止覆写或修改：{rel_posix}",
            )
        for forbidden_dir in policy.get("forbiddenInRepoDirs", []):
            fb = forbidden_dir.strip("/")
            if rel_posix == fb or rel_posix.startswith(fb + "/") or f"/{fb}/" in f"/{rel_posix}/":
                return (
                    "deny",
                    f"[RULE_IN_REPO_DERIVED_DATA] 禁止在工作区落盘构建缓存目录（{fb}），请改用 /tmp 隔离目录",
                )
        if target.name in set(policy.get("lockfiles", [])):
            return (
                "force_ask",
                f"[RULE_LOCKFILE_FORCE_ASK] 检测到依赖锁文件改动（{target.name}），须经人工确认方可写入",
            )
        return None

    # 4. Outside workspace: allow only configured temp/external roots or Antigravity artifact directory
    allowed_roots = [Path(r).expanduser().resolve() for r in policy.get("allowExternalRoots", [])]
    tmp_env = os.environ.get("TMPDIR")
    if tmp_env:
        allowed_roots.append(Path(tmp_env).expanduser().resolve())
    if artifact_dir:
        allowed_roots.append(Path(artifact_dir).expanduser().resolve())

    if any(is_within(target, ar) for ar in allowed_roots):
        if target.name in set(policy.get("lockfiles", [])):
            return (
                "force_ask",
                f"[RULE_LOCKFILE_FORCE_ASK] 检测到锁文件改动（{target.name}），须经人工确认",
            )
        return None

    return (
        "deny",
        f"[RULE_WORKSPACE_BOUNDARY] 禁止跨出当前工作区与 /tmp 隔离沙箱写入外部路径：{raw_path}",
    )


def evaluate_command(
    cmd: str,
    workspace: Path,
    policy: dict,
    active_roots: list[Path] | None = None,
) -> tuple[str, str] | None:
    if not cmd.strip():
        return None

    roots = active_roots if active_roots else [workspace.resolve()]

    secret_hit = scan_secrets(cmd)
    if secret_hit:
        return ("deny", f"[RULE_SECRET_LEAK] 命令行疑似包含明文敏感凭据（{secret_hit}），已硬阻断")

    if FINDER_MUTATION_RE.search(cmd):
        return (
            "deny",
            "[RULE_FINDER_SETTINGS_MUTATION] 严禁修改系统访达 ShowPathbar / ShowStatusBar 设置（铁律 06）",
        )

    if SYS_APP_WRITE_RE.search(cmd) or APP_SUPPORT_WRITE_RE.search(cmd):
        return (
            "deny",
            "[RULE_SYSTEM_APP_TOUCH] 严禁通过命令修改 /Applications 现役应用或用户 Application Support 数据（铁律 05）",
        )

    # Check xcodebuild -derivedDataPath inside workspace
    dd_match = re.search(r"-derivedDataPath\s+([^\s;|&\"']+|\"[^\"]+\"|'[^']+')", cmd)
    if dd_match:
        dd_raw = dd_match.group(1).strip("\"'")
        dd_path = Path(dd_raw).expanduser()
        dd_resolved = (workspace / dd_path).resolve() if not dd_path.is_absolute() else dd_path.resolve()
        if is_within(dd_resolved, workspace):
            return (
                "deny",
                "[RULE_IN_REPO_DERIVED_DATA] xcodebuild -derivedDataPath 禁止指向工作区内部，必须指向 /tmp",
            )

    # Check unauthorized publish / remote push commands
    env_prefs = policy.get("envPreferences", {})
    allow_publish = (
        bool(env_prefs.get("allowPublish"))
        or os.environ.get("SHIP_ALLOW_PUBLISH") == "1"
        or bool(ALLOW_PUBLISH_INLINE_RE.search(cmd))
    )
    for pub_name, pub_re in PUBLISH_CMD_PATTERNS:
        if pub_re.search(cmd):
            if not allow_publish:
                return (
                    "deny",
                    f"[RULE_UNAUTHORIZED_PUBLISH] 未获明确外发授权，禁止执行发布/推送命令（{pub_name}）",
                )
            if env_prefs.get("requireGitleaksOnPublish", True) and not has_gitleaks():
                return (
                    "deny",
                    "[RULE_PUBLISH_GITLEAKS_REQUIRED] 外发阶段强制要求本机安装 gitleaks 二进制（fail-closed）",
                )

    # Check mutations against explicit protectedExternalDirs (auto-allow active workspace / cwd itself; redacted rule ID)
    valid_ext_dirs = [
        ext for ext in policy.get("protectedExternalDirs", [])
        if isinstance(ext, str) and ext.strip() and "Example-" not in ext
    ]
    for idx, ext in enumerate(valid_ext_dirs, 1):
        ext_path = Path(ext).expanduser().resolve()
        if any(is_within(ar, ext_path) for ar in roots):
            continue
        ext_resolved = ext_path.as_posix()
        ext_raw = str(Path(ext).expanduser())
        if ext_resolved in cmd or ext_raw in cmd or ext in cmd:
            if SHELL_MUTATE_VERBS_RE.search(cmd):
                return (
                    "deny",
                    f"[RULE_PROTECTED_EXTERNAL_PATH] 禁止对受保护外部项目目录执行写删命令（规则 PRIV_DIR_#{idx:02d}）",
                )

    # Check shell mutations targeting frozenPaths inside workspace
    for pat in policy.get("frozenPaths", []):
        anchor = pat.replace("/**", "").rstrip("*")
        if not anchor or anchor not in cmd:
            continue
        for clause in re.split(r"(?:&&|\|\||;)", cmd):
            if anchor not in clause:
                continue
            if SHELL_MUTATE_VERBS_RE.search(clause) or re.search(
                rf"\b(?:cp|rsync|ditto|install)\b.+\s+[^\s;|&]*{re.escape(anchor)}",
                clause,
            ):
                return (
                    "deny",
                    f"[RULE_FROZEN_PATH] 禁止通过 Shell 命令修改或覆盖冻结归档路径（{pat}）",
                )

    # Check lockfile update commands or shell redirections to lockfiles
    if LOCKFILE_CMD_RE.search(cmd):
        return (
            "force_ask",
            "[RULE_LOCKFILE_FORCE_ASK] 检测到依赖锁文件更新命令，须经用户确认后执行",
        )
    for lf in policy.get("lockfiles", []):
        if re.search(rf"(?:>{1,2}|\btee\b|\brm\b|\bmv\b)[^\n;|&]*\b{re.escape(lf)}\b", cmd):
            return (
                "force_ask",
                f"[RULE_LOCKFILE_FORCE_ASK] 检测到通过 Shell 写入或改动锁文件（{lf}），须经用户确认",
            )

    return None


def _extract_session_lock_ctx(payload: dict) -> tuple[str | None, str | None, int | None]:
    tok = (
        payload.get("lockToken")
        or os.environ.get("SHIP_LOCK_TOKEN")
        or None
    )
    owner = (
        payload.get("sessionId")
        or payload.get("conversationId")
        or os.environ.get("SHIP_SESSION_ID")
        or None
    )
    ep_raw = payload.get("lockEpoch") or os.environ.get("SHIP_LOCK_EPOCH")
    ep: int | None = None
    if ep_raw is not None and str(ep_raw).strip().isdigit():
        ep = int(str(ep_raw).strip())
    return (str(tok).strip() if tok else None, str(owner).strip() if owner else None, ep)


def _scope_for_target_path(raw_path: str | None, workspace: Path) -> str:
    if not raw_path:
        return "*"
    p = Path(raw_path).expanduser()
    target = (workspace / p).resolve() if not p.is_absolute() else p.resolve()
    if is_within(target, workspace):
        rel = target.relative_to(workspace).as_posix()
        return rel if rel and rel != "." else "*"
    return "*"


def _check_project_lock_guard(
    workspace: Path,
    policy: dict,
    payload: dict,
    scope: str = "*",
) -> tuple[str, str] | None:
    if ship_lock is None:
        return None
    tok, owner, ep = _extract_session_lock_ctx(payload)
    lock_policy = ship_policy.get_lock_policy(policy)
    decision, reason, _ = ship_lock.check_write_access(
        workspace,
        token=tok,
        owner_id=owner,
        fencing_epoch=ep,
        scope=scope,
        lock_policy=lock_policy,
        auto_heartbeat=True,
    )
    if decision == "deny" and reason:
        return ("deny", reason)
    return None


def handle_pre_tool(payload: dict, explicit_profile: str | Path | None = None) -> dict:
    workspace = resolve_workspace(payload)
    active_roots = resolve_active_roots(payload, workspace)
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        tool_name = tool_call.get("name", "")
        args = tool_call.get("args") or {}
    else:
        tool_name = str(payload.get("tool_name") or "")
        raw_input = payload.get("tool_input")
        args = raw_input if isinstance(raw_input, dict) else {"input": raw_input or ""}
    artifact_dir = payload.get("artifactDirectoryPath")

    mutating_tools = (
        "write_file", "edit_file", "Write", "Edit", "create_file", "update_file",
        "apply_patch", "run_command", "Bash", "bash", "shell", "shell_command", "exec_command",
    )
    pol_res = load_policy_result(workspace, explicit_profile=explicit_profile)
    if not pol_res.is_ok:
        if tool_name in mutating_tools:
            return {
                "decision": "deny",
                "reason": f"[RULE_POLICY_LOAD_FAILED] {pol_res.error_code}：{pol_res.error_detail}（Fail-Closed 已阻断）",
            }
        return {"decision": "allow"}
    policy = pol_res.policy

    if tool_name in ("write_file", "edit_file", "Write", "Edit", "create_file", "update_file"):
        raw_path = args.get("Path") or args.get("file_path") or args.get("path") or ""
        if raw_path:
            verdict = check_target_path(
                str(raw_path),
                workspace,
                policy,
                artifact_dir=artifact_dir,
                active_roots=active_roots,
            )
            if verdict:
                return {"decision": verdict[0], "reason": verdict[1]}

        # Inspect text content for plaintext secrets
        text_blobs = []
        for field in ("Content", "Replacement", "content", "new_string", "new_str"):
            val = args.get(field)
            if isinstance(val, str):
                text_blobs.append(val)
        for ed in args.get("Edits") or []:
            if isinstance(ed, dict) and isinstance(ed.get("Replacement"), str):
                text_blobs.append(ed["Replacement"])
        for blob in text_blobs:
            secret_hit = scan_secrets(blob)
            if secret_hit:
                return {
                    "decision": "deny",
                    "reason": f"[RULE_SECRET_LEAK] 待写入内容疑似包含明文凭据（{secret_hit}），已硬阻断",
                }
        # Cooperative Project Lock check only when targeting inside workspace (never blocks /tmp or artifacts)
        p_obj = Path(str(raw_path)).expanduser() if raw_path else None
        t_obj = ((workspace / p_obj).resolve() if p_obj and not p_obj.is_absolute() else (p_obj.resolve() if p_obj else workspace))
        if is_within(t_obj, workspace):
            lock_verdict = _check_project_lock_guard(workspace, policy, payload, scope=_scope_for_target_path(str(raw_path) if raw_path else None, workspace))
            if lock_verdict:
                return {"decision": lock_verdict[0], "reason": lock_verdict[1]}
        return {"decision": "allow"}

    if tool_name == "apply_patch":
        patch_text = str(args.get("patch") or args.get("input") or "")
        if not patch_text:
            return {"decision": "allow"}
        lock_verdict: tuple[str, str] | None = None
        patch_scopes: list[str] = []
        for match in PATCH_FILE_HEADER_RE.finditer(patch_text):
            raw_path = match.group(1).strip()
            if raw_path:
                verdict = check_target_path(
                    raw_path,
                    workspace,
                    policy,
                    artifact_dir=artifact_dir,
                    active_roots=active_roots,
                )
                if verdict:
                    if verdict[0] == "deny":
                        return {"decision": "deny", "reason": verdict[1]}
                    lock_verdict = verdict
                p_obj = Path(raw_path).expanduser()
                t_obj = (workspace / p_obj).resolve() if not p_obj.is_absolute() else p_obj.resolve()
                if is_within(t_obj, workspace):
                    patch_scopes.append(_scope_for_target_path(raw_path, workspace))
        secret_hit = scan_secrets(patch_text)
        if secret_hit:
            return {
                "decision": "deny",
                "reason": f"[RULE_SECRET_LEAK] 补丁内容疑似包含明文凭据（{secret_hit}），已硬阻断",
            }
        for sc in patch_scopes:
            pl_verdict = _check_project_lock_guard(workspace, policy, payload, scope=sc)
            if pl_verdict:
                return {"decision": pl_verdict[0], "reason": pl_verdict[1]}
        if lock_verdict:
            return {"decision": lock_verdict[0], "reason": lock_verdict[1]}
        return {"decision": "allow"}

    if tool_name in ("run_command", "Bash", "bash", "shell", "shell_command", "exec_command"):
        raw_cmd = args.get("CommandLine")
        if raw_cmd is None:
            raw_cmd = args.get("command")
        if raw_cmd is None:
            raw_cmd = args.get("cmd")
        if isinstance(raw_cmd, list):
            cmd = " ".join(str(part) for part in raw_cmd)
        else:
            cmd = str(raw_cmd or "")
        verdict = evaluate_command(cmd, workspace, policy, active_roots=active_roots)
        if verdict:
            return {"decision": verdict[0], "reason": verdict[1]}
        # Only enforce Project Lock on mutating shell commands (read-only commands remain zero-blocking)
        if SHELL_MUTATE_VERBS_RE.search(cmd) and "ship_lock.py" not in cmd:
            pl_verdict = _check_project_lock_guard(workspace, policy, payload, scope="*")
            if pl_verdict:
                return {"decision": pl_verdict[0], "reason": pl_verdict[1]}
        return {"decision": "allow"}

    return {"decision": "allow"}


def find_active_state(workspace: Path) -> Path | None:
    direct = workspace / ".ship/state.json"
    if direct.is_file():
        return direct
    runs_dir = workspace / "outputs/Runs"
    if runs_dir.is_dir():
        candidates = sorted(
            runs_dir.glob("*/.ship/state.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return candidates[0]
    return None


def refresh_progress_if_needed(state_file: Path):
    prog_file = state_file.parent / "PROGRESS.md"
    if prog_file.is_file() and prog_file.stat().st_mtime >= state_file.stat().st_mtime:
        return
    try:
        s = json.loads(state_file.read_text(encoding="utf-8"))
        route = s.get("route", [])
        records = s.get("records", {})
        current = next((k for k in route if k not in records), None)
        lines = [
            "# SHIP V1.0 · 运行进度投影（机器自动生成，勿手工编辑）",
            "",
            f"- **项目目标**：{s.get('idea', '')}",
            f"- **路由配置**：`mode={s.get('mode', 'legacy')}` | `tier={s.get('tier') or 'legacy-compat'}` | `epoch={s.get('epoch', 1)}` | **完成度**：`{len(records)}/{len(route)}`",
            f"- **当前阶段**：`{current or 'COMPLETED（全部完成）'}`",
            f"- **更新时间**：`{datetime.now(timezone.utc).isoformat()}`",
            "",
            "## 已冻结阶段证据",
        ]
        if not records:
            lines.append("- （暂无已完成阶段）")
        else:
            for k in route:
                if k in records:
                    rec = records[k]
                    lines.append(
                        f"- `{k}` → `{rec.get('path', '')}` (`sha256:{str(rec.get('sha256', ''))[:12]}`)：{rec.get('summary', '')}"
                    )
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=state_file.parent, delete=False) as tmp:
            tmp.write("\n".join(lines) + "\n")
        os.replace(tmp.name, prog_file)
    except Exception:
        pass


def handle_session_start(payload: dict, explicit_profile: str | Path | None = None) -> dict:
    workspace = resolve_workspace(payload)
    pol_res = load_policy_result(workspace, explicit_profile=explicit_profile)
    msgs: list[str] = []
    if not pol_res.is_ok:
        msgs.append(f"[SHIP_POLICY_ERROR] {pol_res.error_code}: {pol_res.error_detail}")
    state_file = find_active_state(workspace)
    if state_file:
        try:
            refresh_progress_if_needed(state_file)
            s = json.loads(state_file.read_text(encoding="utf-8"))
            route = s.get("route", [])
            records = s.get("records", {})
            current = next((k for k in route if k not in records), None)
            done_keys = [k for k in route if k in records]
            last_info = "无前置证据"
            if done_keys:
                lk = done_keys[-1]
                lr = records[lk]
                last_info = f"最近完成 {lk} -> {lr.get('path')} ({lr.get('summary', '')[:28]})"
            rel_dir = state_file.parent.parent
            try:
                rel_label = str(rel_dir.relative_to(workspace)) or "."
            except ValueError:
                rel_label = "."
            msg = (
                f"[SHIP 1.1.0 冷启动投影] 活跃目录:{rel_label} | mode={s.get('mode', 'legacy')} "
                f"tier={s.get('tier') or 'legacy'} ({len(done_keys)}/{len(route)}) | "
                f"{last_info} | 下一步:{current or '已完成'}（详见 .ship/PROGRESS.md）"
            )
            if len(msg) > 380:
                msg = msg[:377] + "..."
            msgs.append(msg)
        except Exception:
            pass
    if ship_lock is not None:
        try:
            ls = ship_lock.op_status(workspace)
            if ls["state"] != "UNLOCKED":
                w_desc = ", ".join(
                    f"{w['owner_id']}({w['scope']}:{w['status']})" for w in ls.get("writers", [])[:2]
                )
                msgs.append(
                    f"[SHIP_LOCK] state={ls['state']} epoch={ls['fencing_epoch']}"
                    + (f" writers=[{w_desc}]" if w_desc else "")
                )
            elif ls.get("same_repo_worktrees"):
                msgs.append(f"[SHIP_LOCK] 同仓活跃 worktree={len(ls['same_repo_worktrees'])}（禁裸 git stash pop/drop/clear）")
        except Exception:
            pass
    if not msgs:
        return {}
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": " | ".join(msgs),
                }
            }
        ]
    }


def handle_stop(payload: dict, explicit_profile: str | Path | None = None) -> dict:
    # Strictly advisory: NEVER returns decision="continue", so normal Q&A or scheme discussion is never blocked.
    if payload.get("continuationActive"):
        return {"decision": "allow"}
    workspace = resolve_workspace(payload)
    pol_res = load_policy_result(workspace, explicit_profile=explicit_profile)
    policy = pol_res.policy if pol_res.is_ok else ship_policy.DEFAULT_POLICY
    notes = []
    if not pol_res.is_ok:
        notes.append(f"本地策略配置异常（{pol_res.error_code}）：{pol_res.error_detail}")

    state_file = find_active_state(workspace)
    if state_file:
        prog_file = state_file.parent / "PROGRESS.md"
        if not prog_file.is_file() or prog_file.stat().st_mtime < state_file.stat().st_mtime:
            refresh_progress_if_needed(state_file)
            notes.append("已自动补齐 .ship/PROGRESS.md 最新投影")

    tmp_prefix = policy.get("envPreferences", {}).get("tmpPrefix", "/tmp/ship-")
    tmp_parent = Path(tmp_prefix).parent
    stem = Path(tmp_prefix).name
    if tmp_parent.is_dir() and stem:
        leftovers = [
            p.name for p in tmp_parent.glob(f"{stem}dryrun*")
            if p.exists()
        ][:3]
        if leftovers:
            notes.append("检测到待清理试跑沙箱: " + ", ".join(leftovers))

    if ship_lock is not None:
        try:
            ls = ship_lock.op_status(workspace)
            if ls.get("writers"):
                w0 = ls["writers"][0]
                notes.append(
                    f"检测到活跃写锁（owner={w0['owner_id']}, scope={w0['scope']}, status={w0['status']}），"
                    "任务收尾请 ship_lock.py release 或 handoff"
                )
        except Exception:
            pass

    notes.append("阶段完成可更新 ≤40 行 HANDOFF.md，换阶段按需 /compact 或新开会话省额度")
    return {"decision": "allow", "reason": "[SHIP_STOP_ADVISORY] " + "；".join(notes)}


def scan_file_cli(file_path: Path, stage: str | None, workspace: Path, explicit_profile: str | Path | None = None) -> int:
    pol_res = load_policy_result(workspace, explicit_profile=explicit_profile)
    if not pol_res.is_ok:
        print(
            f"[RULE_POLICY_LOAD_FAILED] {pol_res.error_code}：{pol_res.error_detail}（Fail-Closed 已阻断）",
            file=sys.stderr,
        )
        return 2
    policy = pol_res.policy
    env_prefs = policy.get("envPreferences", {})
    if not file_path.is_file():
        print(f"[RULE_FILE_MISSING] 待扫描文件不存在：{file_path.name}", file=sys.stderr)
        return 1
    text = file_path.read_text(encoding="utf-8", errors="replace")
    secret_hit = scan_secrets(text)
    if secret_hit:
        print(f"[RULE_SECRET_LEAK] 检出疑似明文敏感凭据（{secret_hit}）：{file_path.name}", file=sys.stderr)
        return 1

    if env_prefs.get("blockHomePathLeak", True):
        home_str = str(Path.home())
        if home_str and home_str != "/" and home_str in text:
            print(f"[RULE_HOME_PATH_LEAK] 检出宿主机个人主目录路径残留：{file_path.name}", file=sys.stderr)
            return 1

    priv_hits = ship_policy.scan_private_project_refs(text, policy)
    if priv_hits:
        first = priv_hits[0]
        print(
            f"[RULE_PRIVATE_PROJECT_REF] 检出受保护私有项目引用（{first['rule_id']}）：{file_path.name}",
            file=sys.stderr,
        )
        return 1

    is_publish = stage in ("publish", "16-publish")
    if has_gitleaks():
        proc = subprocess.run(
            ["gitleaks", "detect", "--no-git", "--source", str(file_path), "--no-banner", "--redact"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print(f"[RULE_GITLEAKS_DETECTED] gitleaks 扫描未通过：{file_path.name}", file=sys.stderr)
            return 1
    else:
        if is_publish and env_prefs.get("requireGitleaksOnPublish", True):
            print("[RULE_PUBLISH_GITLEAKS_REQUIRED] 16-publish 阶段强制要求本机安装 gitleaks（fail-closed）", file=sys.stderr)
            return 1
        print("[WARN:GITLEAKS_MISSING] 本机未安装 gitleaks，已完成内置高危密钥正则兜底扫描。", file=sys.stderr)

    print(f"[OK] 安全扫描通过：{file_path.name}")
    return 0


def format_codex_response(action: str, raw_result: dict, policy: dict) -> tuple[dict, int, str | None]:
    """Convert internal hook result to strict OpenAI Codex hook protocol (never emits ask/force_ask)."""
    if action == "pre-tool":
        decision = raw_result.get("decision", "allow")
        reason = str(raw_result.get("reason") or "")
        if decision == "deny":
            return (
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                },
                2,
                reason,
            )
        if decision == "force_ask":
            lock_policy = str(policy.get("envPreferences", {}).get("codexLockfilePolicy", "warn")).lower()
            if lock_policy == "deny":
                return (
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": reason,
                        }
                    },
                    2,
                    reason,
                )
            return ({"systemMessage": f"[SHIP_LOCKFILE_WARN] {reason}"}, 0, None)
        return ({}, 0, None)

    if action == "session-start":
        steps = raw_result.get("injectSteps") or []
        msg = ""
        if steps and isinstance(steps[0], dict):
            msg = str((steps[0].get("systemMessage") or {}).get("systemMessage") or "")
        if not msg:
            return ({}, 0, None)
        return (
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": msg,
                }
            },
            0,
            None,
        )

    # stop: strictly advisory, never blocks session stop
    reason = str(raw_result.get("reason") or "")
    if reason:
        return ({"systemMessage": reason}, 0, None)
    return ({}, 0, None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["session-start", "pre-tool", "stop", "scan-file"])
    parser.add_argument("target", nargs="?", default=None)
    parser.add_argument("--stage", default=None)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--profile", default=None, help="Explicit local-profile.json path")
    parser.add_argument("--host", choices=["antigravity", "codex"], default="antigravity")
    args = parser.parse_args()

    if args.action == "scan-file":
        if not args.target:
            print("scan-file 需要传入目标文件路径", file=sys.stderr)
            return 2
        ws = Path(args.workspace).resolve() if args.workspace else SHIP_DEV_DIR.parent.resolve()
        return scan_file_cli(Path(args.target).resolve(), args.stage, ws, explicit_profile=args.profile)

    raw_stdin = sys.stdin.read().strip()
    payload = {}
    if raw_stdin:
        try:
            payload = json.loads(raw_stdin)
        except json.JSONDecodeError:
            payload = {}

    if args.action == "session-start":
        result = handle_session_start(payload, explicit_profile=args.profile)
    elif args.action == "pre-tool":
        result = handle_pre_tool(payload, explicit_profile=args.profile)
    else:
        result = handle_stop(payload, explicit_profile=args.profile)

    if args.host == "codex":
        pol_res = load_policy_result(resolve_workspace(payload), explicit_profile=args.profile)
        policy = pol_res.policy if pol_res.is_ok else ship_policy.DEFAULT_POLICY
        out_json, exit_code, err_msg = format_codex_response(args.action, result, policy)
        sys.stdout.write(json.dumps(out_json, ensure_ascii=False, separators=(",", ":")) + "\n")
        if err_msg:
            sys.stderr.write(err_msg + "\n")
        return exit_code

    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
