"""SHIP 1.1.0 L0-11 controlled `18-learn` self-evolution gate CLI.
Enforces the 5-step human-gated loop:
  1. record   -> stage structured lesson candidate in `outputs/Lessons/`
  2. validate -> check mandatory schema, category taxonomy, secret scan & open-source de-privatization
  3. eval     -> run offline `evals/` regression suite inside a `/tmp` isolated clone (before/after)
  4. promote  -> require BOTH `eval` 100% green AND explicit human approval to merge into Knowledge-Base
                 or generate/apply a bounded skill patch, saving pre-merge SHA-256 snapshots
  5. rollback -> one-click byte-exact restoration from saved promotion snapshot

Uses `ship_policy.py` for Fail-Closed policy loading & frozen-archive SSOT, and `fcntl.flock`
to serialize Knowledge-Base index mutations across concurrent processes.
Strictly forbids autonomous rewriting of `SKILL.md` or core rules without `evals` green + human confirmation.
"""
import argparse
import contextlib
import difflib
import fcntl
import hashlib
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
DEFAULT_WORKSPACE = SHIP_DEV_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ship_policy  # noqa: E402

KB_CATEGORIES: dict[str, str] = {
    "01-Product-Research": "产品调研与需求边界",
    "02-Brand-Design": "品牌视觉与图标资产",
    "03-UI-UX": "交互体验与无障碍降级",
    "04-Architecture": "系统架构与高危边界探针",
    "05-Components": "可复用模块与接口设计",
    "06-Debugging": "故障定位与最小复现",
    "07-Testing": "隔离测试与验证矩阵",
    "08-Delivery": "构建封装、验签与封板",
    "09-AI-Orchestration": "多模型调度与子代理协同",
    "10-Cost-Optimization": "Token 预算与防空转优化",
    "11-Open-Source": "开源合规与单向脱敏快照",
    "12-Decisions": "关键技术取舍与架构决策",
}

VALID_VERIFICATION_STATUSES = {"single-project", "cross-project-verified", "eval-verified"}

# Only reject unscheduled legacy phantom version tags; allow valid 1.1.0 / 2.0.0 tags
FORBIDDEN_VER_RE = re.compile(r"\b[Vv]" + "1" + r"\." + "5\b")
MAC_HOME_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
LINUX_HOME_RE = re.compile(r"/" + "home" + r"/(?!runner\b|ubuntu\b|debian\b)[A-Za-z0-9._-]+")
PLACEHOLDER_RE = re.compile(r"(?:\[TODO\]|\[NEEDS CLARIFICATION\]|<待填>|<TODO>)", re.IGNORECASE)
CANDIDATE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")

DISALLOWED_AUTO_APPROVERS = {
    "auto", "bot", "agent", "ai", "system", "none", "null", "n/a", "na", "ok", "yes", "pass", "test", "stub",
}

ALLOWED_PATCH_PREFIXES = (
    "ship-development/ship-mac/",
    "ship-development/domain-packs/",
    "ship-development/Knowledge-Base/",
    "skills/ship/",
    "domain-packs/",
    "Knowledge-Base/",
)

REQUIRED_SECTIONS = (
    "## 1. 情境与计量",
    "## 2. 触发条件与根因",
    "## 3. 原做法 vs 改法与实测证据",
    "## 4. 适用边界、反例与回退方式",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write_text(target: Path, content: str):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as tmp:
        tmp.write(content)
    os.replace(tmp.name, target)


def atomic_write_bytes(target: Path, data: bytes):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("wb", dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, target)


def normalize_category(raw: str) -> str | None:
    clean = raw.strip()
    if clean in KB_CATEGORIES:
        return clean
    low = clean.lower()
    for key in KB_CATEGORIES:
        num, slug = key.split("-", 1)
        if low == num or low == slug.lower() or low == key.lower():
            return key
    return None


@contextlib.contextmanager
def kb_mutation_lock(workspace: Path):
    """Process-level exclusive flock for Knowledge-Base README and gate receipt writes."""
    lock_file = workspace / "outputs/Lessons/.kb.flock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def load_policy_checked(
    workspace: Path,
    explicit_profile: str | Path | None = None,
) -> ship_policy.PolicyLoadResult:
    return ship_policy.load_policy_result(workspace, explicit_profile=explicit_profile)


def matches_frozen(rel_posix: str, patterns: list[str]) -> str | None:
    return ship_policy.matches_frozen(rel_posix, patterns)


def scan_privacy_and_secrets_text(
    text: str,
    label: str,
    workspace: Path,
    secrets_script: Path,
    policy: dict,
    explicit_profile: str | Path | None = None,
) -> list[str]:
    """Return list of human-safe redacted privacy/secret violation reasons."""
    reasons: list[str] = []
    home_str = str(Path.home())
    if (home_str and home_str != "/" and home_str in text) or MAC_HOME_RE.search(text) or LINUX_HOME_RE.search(text):
        reasons.append(f"[HOME_PATH_LEAK] {label} 包含宿主机或个人主目录绝对路径")

    cur_user = os.environ.get("USER", "").strip()
    if cur_user and len(cur_user) >= 3 and re.search(rf"\b{re.escape(cur_user)}\b", text):
        reasons.append(f"[PERSONAL_USERNAME_LEAK] {label} 包含当前系统个人用户名")

    if FORBIDDEN_VER_RE.search(text):
        reasons.append(f"[FORBIDDEN_VERSION_TAG] {label} 包含非规划虚构版本标识")

    priv_hits = ship_policy.scan_private_project_refs(text, policy)
    if priv_hits:
        first = priv_hits[0]
        reasons.append(f"[PRIVATE_PROJECT_NAME] {label} 包含受保护私人项目引用（规则 {first['rule_id']}）")

    # Run L0-07 ship_secrets_scan.py on a temporary file in /tmp for full token/subscription/gitleaks check
    if secrets_script.is_file():
        tmp_base = "/tmp" if Path("/tmp").is_dir() else None
        with tempfile.TemporaryDirectory(prefix="ship-learn-scan-", dir=tmp_base) as td:
            sample = Path(td) / "candidate_scan.txt"
            sample.write_text(text, encoding="utf-8")
            cmd = [
                sys.executable, "-B", str(secrets_script),
                "--file", str(sample),
                "--workspace", str(workspace),
                "--json",
            ]
            if explicit_profile:
                cmd.extend(["--profile", str(explicit_profile)])
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                try:
                    rep = json.loads(proc.stdout)
                    for item in rep.get("findings", []):
                        reasons.append(f"[{item['rule']}] {label}: {item['detail']}")
                except Exception:
                    reasons.append(f"[SECRET_SCAN_BLOCKED] {label} 未通过 ship_secrets_scan 安全预检")
    return list(dict.fromkeys(reasons))


def parse_candidate_metadata(text: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in text.splitlines()[:30]:
        m = re.match(r"^\s*-\s*\*\*([A-Za-z0-9_-]+)\*\*\s*[:：]\s*(.+?)\s*$", line)
        if m:
            key = m.group(1).strip()
            val = m.group(2).strip().strip("`")
            meta[key] = val
    h1 = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if h1:
        meta.setdefault("Title", h1.group(1).strip())
    return meta


def validate_candidate_structure(text: str) -> tuple[list[str], dict[str, str]]:
    errors: list[str] = []
    meta = parse_candidate_metadata(text)
    for req_key in ("Candidate-ID", "Date", "Category", "Stage", "Verification-Status", "Evidence-Ref"):
        if not meta.get(req_key):
            errors.append(f"缺少必填元数据字段 `- **{req_key}**: ...`")

    cid = meta.get("Candidate-ID", "")
    if cid and not CANDIDATE_ID_RE.match(cid):
        errors.append(f"Candidate-ID 格式非法：{cid}")

    cat_raw = meta.get("Category", "")
    norm_cat = normalize_category(cat_raw) if cat_raw else None
    if not norm_cat:
        errors.append(f"Category 非法（必须归属 12 类标准知识库目录之一）：{cat_raw or '<空>'}")
    else:
        meta["Category"] = norm_cat

    v_status = meta.get("Verification-Status", "")
    if v_status and v_status not in VALID_VERIFICATION_STATUSES:
        errors.append(
            f"Verification-Status 非法（允许值: {', '.join(sorted(VALID_VERIFICATION_STATUSES))}）：{v_status}"
        )

    if PLACEHOLDER_RE.search(text):
        errors.append("包含未完成的占位符（[TODO] 或 [NEEDS CLARIFICATION]）")

    for idx, sec in enumerate(REQUIRED_SECTIONS):
        pos = text.find(sec)
        if pos < 0:
            errors.append(f"缺少标准复盘章节：{sec}")
            continue
        next_pos = len(text)
        for nxt_sec in REQUIRED_SECTIONS[idx + 1:]:
            p2 = text.find(nxt_sec, pos + len(sec))
            if p2 >= 0:
                next_pos = min(next_pos, p2)
                break
        body = text[pos + len(sec):next_pos].strip()
        if len(body.encode("utf-8")) < 16:
            errors.append(f"章节内容过短或为空壳：{sec}")

    return errors, meta


def resolve_candidate_path(workspace: Path, raw_ref: str) -> Path:
    p = Path(raw_ref).expanduser()
    if p.is_file():
        return p.resolve()
    ws_rel = (workspace / raw_ref)
    if ws_rel.is_file():
        return ws_rel.resolve()
    stem = raw_ref[:-3] if raw_ref.endswith(".md") else raw_ref
    by_id = workspace / "outputs/Lessons" / f"{stem}.md"
    return by_id.resolve()


def gate_receipt_path(workspace: Path, candidate_id: str) -> Path:
    return workspace / "outputs/Lessons/.gate" / f"{candidate_id}.json"


def resolve_kb_root(workspace: Path) -> Path:
    if (workspace / "ship-development/Knowledge-Base").is_dir():
        return workspace / "ship-development/Knowledge-Base"
    if (workspace / "Knowledge-Base").is_dir():
        return workspace / "Knowledge-Base"
    return workspace / "ship-development/Knowledge-Base"


def resolve_engine_scripts(workspace: Path) -> tuple[Path, Path, Path]:
    """Locate secrets_scan, sync_cards, and run_evals in Repo or OSS workspace, or fallback to SHIP_DEV_DIR."""
    sec_cands = [
        workspace / "ship-development/scripts/ship_secrets_scan.py",
        workspace / "scripts/ship_secrets_scan.py",
        SCRIPT_DIR / "ship_secrets_scan.py",
    ]
    sync_cands = [
        workspace / "ship-development/scripts/sync_cards.py",
        workspace / "scripts/sync_cards.py",
        SCRIPT_DIR / "sync_cards.py",
    ]
    eval_cands = [
        workspace / "ship-development/evals/run_evals.py",
        workspace / "evals/run_evals.py",
        SHIP_DEV_DIR / "evals/run_evals.py",
    ]
    sec = next((p for p in sec_cands if p.is_file()), sec_cands[-1])
    sync = next((p for p in sync_cands if p.is_file()), sync_cands[-1])
    ev = next((p for p in eval_cands if p.is_file()), eval_cands[-1])
    return sec, sync, ev


def validate_patch_args(
    workspace: Path,
    patch_target: str | None,
    patch_file: str | None,
    secrets_script: Path,
    policy: dict,
    explicit_profile: str | Path | None = None,
) -> tuple[list[str], str | None, Path | None, str | None]:
    if not patch_target and not patch_file:
        return [], None, None, None
    if not (patch_target and patch_file):
        return ["使用技能/规则补丁时必须同时传入 --patch-target 与 --patch-file"], None, None, None

    rel_target = patch_target.strip().lstrip("/")
    if ".." in Path(rel_target).parts:
        return [f"--patch-target 禁止路径穿越：{patch_target}"], None, None, None
    if not any(rel_target.startswith(pfx) for pfx in ALLOWED_PATCH_PREFIXES):
        return [
            f"--patch-target 超出受控范围（仅允许 {', '.join(ALLOWED_PATCH_PREFIXES)}）：{rel_target}"
        ], None, None, None

    frozen_hit = matches_frozen(rel_target, policy.get("frozenPaths", []))
    if frozen_hit:
        return [f"--patch-target 命中只读冻结保护路径（{frozen_hit}）：{rel_target}"], None, None, None

    pf = Path(patch_file).expanduser().resolve()
    if not pf.is_file() or pf.is_symlink():
        return [f"--patch-file 不存在或为符号链接：{patch_file}"], None, None, None

    patch_text = pf.read_text(encoding="utf-8", errors="replace")
    priv_errs = scan_privacy_and_secrets_text(
        patch_text, f"patch({pf.name})", workspace, secrets_script, policy, explicit_profile=explicit_profile
    )
    if priv_errs:
        return priv_errs, None, None, None

    return [], rel_target, pf, sha256_file(pf)


def render_candidate_markdown(data: dict[str, str]) -> str:
    cid = data["id"]
    title = data["title"]
    cat = data["category"]
    date_str = data.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stage = data.get("stage") or "18-learn"
    v_status = data.get("verification_status") or "eval-verified"
    ev_ref = data.get("evidence_ref") or "evidence/18-learn.md"
    tags = data.get("tags") or cat.split("-", 1)[-1].lower()
    return (
        f"# {cid} · {title}\n\n"
        f"- **Candidate-ID**: `{cid}`\n"
        f"- **Date**: `{date_str}`\n"
        f"- **Category**: `{cat}`\n"
        f"- **Stage**: `{stage}`\n"
        f"- **Verification-Status**: `{v_status}`\n"
        f"- **Evidence-Ref**: `{ev_ref}`\n"
        f"- **Tags**: `{tags}`\n\n"
        f"## 1. 情境与计量\n\n"
        f"{data['context'].strip()}\n\n"
        f"## 2. 触发条件与根因\n\n"
        f"{data['trigger'].strip()}\n\n"
        f"## 3. 原做法 vs 改法与实测证据\n\n"
        f"- **原做法与代价**：{data['before'].strip()}\n"
        f"- **改法与验证证据**：{data['after'].strip()}\n\n"
        f"## 4. 适用边界、反例与回退方式\n\n"
        f"{data['boundary'].strip()}\n"
    )


def update_category_index_content(existing_md: str, meta: dict[str, str], filename: str) -> str:
    cid = meta["Candidate-ID"]
    raw_title = meta.get("Title", cid)
    short_title = raw_title.split("·", 1)[-1].strip() if "·" in raw_title else raw_title
    row = (
        f"| [{cid}]({filename}) | `{meta['Date']}` | {short_title} "
        f"| `{meta['Verification-Status']}` | `{meta['Stage']}` |"
    )
    lines = existing_md.splitlines()
    placeholder = "| _暂无已晋级条目_ | `-` | 待真实项目通过 `18-learn` 门禁后自动登记 | `-` | `-` |"
    out_lines = []
    inserted = False
    for ln in lines:
        if ln.strip() == placeholder:
            out_lines.append(row)
            inserted = True
        elif f"[{cid}]({filename})" in ln:
            out_lines.append(row)
            inserted = True
        else:
            out_lines.append(ln)
    if not inserted:
        out_lines.append(row)
    return "\n".join(out_lines) + "\n"


def update_root_kb_readme_count(kb_root: Path):
    root_readme = kb_root / "README.md"
    if not root_readme.is_file():
        return
    lines = root_readme.read_text(encoding="utf-8").splitlines()
    new_lines = []
    for ln in lines:
        matched_cat = None
        for cat_key in KB_CATEGORIES:
            if f"[{cat_key}]({cat_key}/README.md)" in ln:
                matched_cat = cat_key
                break
        if matched_cat:
            cat_dir = kb_root / matched_cat
            cnt = len([
                p for p in cat_dir.glob("*.md")
                if p.name not in ("README.md", "_TEMPLATE.md")
            ]) if cat_dir.is_dir() else 0
            parts = [x.strip() for x in ln.strip("|").split("|")]
            if len(parts) == 4:
                parts[3] = f"`{cnt}`"
                ln = "| " + " | ".join(parts) + " |"
        new_lines.append(ln)
    atomic_write_text(root_readme, "\n".join(new_lines) + "\n")


def copy_sandbox_for_eval(src_root: Path, sandbox_root: Path):
    """Create an isolated lightweight clone of core SHIP directories in /tmp for candidate regression eval."""
    is_oss = (src_root / "skills/ship/SKILL.md").is_file()
    if is_oss:
        rels = ("skills", "domain-packs", "scripts", "evals", "Knowledge-Base", "skill-library", "integrations", "templates", ".agents")
        for rel_dir in rels:
            s_dir = src_root / rel_dir
            if not s_dir.exists():
                continue
            shutil.copytree(
                s_dir,
                sandbox_root / rel_dir,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
                dirs_exist_ok=True,
            )
        for root_f in ("plugin.json", "hooks.json", "LICENSE", "README.md", "README.zh-CN.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "local-profile.example.json"):
            sf = src_root / root_f
            if sf.is_file():
                shutil.copy2(sf, sandbox_root / root_f)
        for extra_dir in ("agents", "assets"):
            ed = src_root / extra_dir
            if ed.is_dir():
                shutil.copytree(ed, sandbox_root / extra_dir, dirs_exist_ok=True)
        return

    base_source = src_root if (src_root / "ship-development/ship-mac").is_dir() else DEFAULT_WORKSPACE
    for rel_dir in ("ship-development", "skill-library", ".agents"):
        s_dir = src_root / rel_dir if (src_root / rel_dir).exists() else (base_source / rel_dir)
        if not s_dir.exists():
            continue
        shutil.copytree(
            s_dir,
            sandbox_root / rel_dir,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
            dirs_exist_ok=True,
        )


def cmd_record(args: argparse.Namespace, workspace: Path, policy: dict) -> int:
    secrets_script, _, _ = resolve_engine_scripts(workspace)
    if args.from_json:
        payload = json.loads(Path(args.from_json).expanduser().read_text(encoding="utf-8"))
    else:
        missing = [
            k for k in ("title", "category", "context", "trigger", "before", "after", "boundary")
            if not getattr(args, k, None) or not str(getattr(args, k)).strip()
        ]
        if missing:
            print(f"[BLOCKED:SCHEMA_MISSING] record 缺少必填参数：{', '.join('--' + m for m in missing)}", file=sys.stderr)
            return 2
        payload = {
            "id": args.candidate_id,
            "title": args.title,
            "category": args.category,
            "stage": args.stage,
            "verification_status": args.verification_status,
            "evidence_ref": args.evidence_ref,
            "tags": args.tags,
            "context": args.context,
            "trigger": args.trigger,
            "before": args.before,
            "after": args.after,
            "boundary": args.boundary,
        }

    cid = (payload.get("id") or "").strip() or datetime.now(timezone.utc).strftime("LES-%Y%m%d-%H%M%S")
    if not CANDIDATE_ID_RE.match(cid):
        print(f"[BLOCKED:INVALID_ID] 候选编号格式非法：{cid}", file=sys.stderr)
        return 2
    norm_cat = normalize_category(str(payload.get("category", "")))
    if not norm_cat:
        print(
            f"[BLOCKED:INVALID_CATEGORY] 未知知识库分类：{payload.get('category')}（允许 01..12 标准分类）",
            file=sys.stderr,
        )
        return 2
    v_status = str(payload.get("verification_status") or "eval-verified").strip()
    if v_status not in VALID_VERIFICATION_STATUSES:
        print(f"[BLOCKED:INVALID_STATUS] 非法验证状态：{v_status}", file=sys.stderr)
        return 2

    payload["id"] = cid
    payload["category"] = norm_cat
    payload["verification_status"] = v_status
    md_text = render_candidate_markdown(payload)

    # Immediate privacy & secret gate before writing anything into outputs/Lessons/
    priv_reasons = scan_privacy_and_secrets_text(
        md_text, cid, workspace, secrets_script, policy, explicit_profile=args.profile
    )
    if priv_reasons:
        print(f"[BLOCKED:PRIVACY_OR_SECRET] 拒绝记录带私密或违规信息的经验候选：{cid}", file=sys.stderr)
        for r in priv_reasons:
            print(f"  - {r}", file=sys.stderr)
        return 1

    struct_errs, _ = validate_candidate_structure(md_text)
    if struct_errs:
        print(f"[BLOCKED:SCHEMA_INVALID] 候选结构不符合复盘规范：{cid}", file=sys.stderr)
        for e in struct_errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    out_path = workspace / "outputs/Lessons" / f"{cid}.md"
    if out_path.exists() and not args.overwrite:
        print(f"[BLOCKED:ALREADY_EXISTS] 候选文件已存在（如需覆盖请加 --overwrite）：{out_path.name}", file=sys.stderr)
        return 1

    atomic_write_text(out_path, md_text)
    receipt = {
        "candidate_id": cid,
        "candidate_path": out_path.relative_to(workspace).as_posix(),
        "candidate_sha256": sha256_file(out_path),
        "category": norm_cat,
        "status": "RECORDED",
        "validated": False,
        "eval_passed": False,
        "recorded_at": utc_now(),
    }
    atomic_write_text(gate_receipt_path(workspace, cid), json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    if args.json:
        print(json.dumps({"passed": True, "action": "record", **receipt}, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] Step 1/5 (record) 已登记脱敏经验候选：{receipt['candidate_path']} (category={norm_cat})")
    return 0


def run_validation_core(
    workspace: Path,
    cand_path: Path,
    patch_target: str | None,
    patch_file: str | None,
    policy: dict,
    explicit_profile: str | Path | None = None,
) -> tuple[bool, list[str], dict]:
    secrets_script, _, _ = resolve_engine_scripts(workspace)
    if not cand_path.is_file() or cand_path.is_symlink():
        return False, [f"候选文件不存在或为符号链接：{cand_path.name}"], {}

    text = cand_path.read_text(encoding="utf-8", errors="replace")
    priv_errs = scan_privacy_and_secrets_text(
        text, cand_path.name, workspace, secrets_script, policy, explicit_profile=explicit_profile
    )
    struct_errs, meta = validate_candidate_structure(text)
    patch_errs, norm_pt, pf_resolved, pf_sha = validate_patch_args(
        workspace, patch_target, patch_file, secrets_script, policy, explicit_profile=explicit_profile
    )

    all_errs = [*priv_errs, *struct_errs, *patch_errs]
    if all_errs:
        return False, all_errs, meta

    cid = meta["Candidate-ID"]
    cand_sha = sha256_file(cand_path)
    rcp_path = gate_receipt_path(workspace, cid)
    prev = {}
    if rcp_path.is_file():
        try:
            prev = json.loads(rcp_path.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    same_artifacts = (
        prev.get("candidate_sha256") == cand_sha
        and prev.get("patch_target") == norm_pt
        and prev.get("patch_sha256") == pf_sha
    )
    receipt = {
        **prev,
        "candidate_id": cid,
        "candidate_path": (
            cand_path.relative_to(workspace).as_posix()
            if workspace in cand_path.parents
            else cand_path.name
        ),
        "candidate_sha256": cand_sha,
        "category": meta["Category"],
        "meta": meta,
        "patch_target": norm_pt,
        "patch_sha256": pf_sha,
        "validated": True,
        "validated_at": utc_now(),
        "eval_passed": bool(prev.get("eval_passed")) if same_artifacts else False,
        "status": prev.get("status", "VALIDATED") if same_artifacts else "VALIDATED",
    }
    atomic_write_text(rcp_path, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    return True, [], receipt


def cmd_validate(args: argparse.Namespace, workspace: Path, policy: dict) -> int:
    cand_path = resolve_candidate_path(workspace, args.candidate)
    ok, errs, receipt = run_validation_core(
        workspace, cand_path, args.patch_target, args.patch_file, policy, explicit_profile=args.profile
    )
    if not ok:
        if args.json:
            print(json.dumps({"passed": False, "action": "validate", "errors": errs}, ensure_ascii=False, indent=2))
        else:
            tag = "[BLOCKED:PRIVACY_OR_SECRET]" if any(
                k in " ".join(errs) for k in ("LEAK", "TOKEN", "KEY", "SUBSCRIPTION", "PRIVATE_PROJECT", "FORBIDDEN_VERSION", "GITLEAKS")
            ) else "[BLOCKED:VALIDATION_FAILED]"
            print(f"{tag} Step 2/5 (validate) 未通过：{cand_path.name}", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"passed": True, "action": "validate", **receipt}, ensure_ascii=False, indent=2))
    else:
        print(
            f"[OK] Step 2/5 (validate) 结构与开源级去私化校验通过：{receipt['candidate_id']} "
            f"(sha256:{receipt['candidate_sha256'][:12]})"
        )
    return 0


def cmd_eval(args: argparse.Namespace, workspace: Path, policy: dict) -> int:
    cand_path = resolve_candidate_path(workspace, args.candidate)
    ok, errs, receipt = run_validation_core(
        workspace, cand_path, args.patch_target, args.patch_file, policy, explicit_profile=args.profile
    )
    if not ok:
        if args.json:
            print(json.dumps({"passed": False, "action": "eval", "stage": "validate", "errors": errs}, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED:PRIVACY_OR_SECRET_OR_SCHEMA] eval 前置校验未通过：{cand_path.name}", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        return 1

    _, _, eval_runner = resolve_engine_scripts(workspace)
    if not eval_runner.is_file():
        print(f"[BLOCKED:EVAL_RUNNER_MISSING] 缺少离线评测器：{eval_runner}", file=sys.stderr)
        return 1

    cid = receipt["candidate_id"]
    cat = receipt["category"]
    meta = receipt["meta"]
    tmp_base = "/tmp" if Path("/tmp").is_dir() else None

    with tempfile.TemporaryDirectory(prefix="ship-learn-eval-", dir=tmp_base) as td:
        sandbox = Path(td).resolve()
        copy_sandbox_for_eval(workspace, sandbox)

        # Stage candidate KB entry inside sandbox copy
        sb_kb_root = resolve_kb_root(sandbox)
        sb_cat_dir = sb_kb_root / cat
        sb_cat_dir.mkdir(parents=True, exist_ok=True)
        sb_entry = sb_cat_dir / f"{cid}.md"
        sb_entry.write_text(cand_path.read_text(encoding="utf-8"), encoding="utf-8")
        sb_cat_readme = sb_cat_dir / "README.md"
        if sb_cat_readme.is_file():
            sb_cat_readme.write_text(
                update_category_index_content(sb_cat_readme.read_text(encoding="utf-8"), meta, f"{cid}.md"),
                encoding="utf-8",
            )

        # Stage optional skill/rule patch inside sandbox copy (never mutating live workspace!)
        if receipt.get("patch_target") and args.patch_file:
            pf = Path(args.patch_file).expanduser().resolve()
            sb_target = sandbox / receipt["patch_target"]
            sb_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pf, sb_target)

        proc = subprocess.run(
            [sys.executable, "-B", str(eval_runner), "--ship-root", str(sandbox), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )

    try:
        eval_rep = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except Exception:
        eval_rep = {"passed": False, "raw_stderr": proc.stderr}

    passed = proc.returncode == 0 and bool(eval_rep.get("passed"))
    receipt["eval_passed"] = passed
    receipt["eval_at"] = utc_now()
    receipt["eval_candidate_sha256"] = receipt["candidate_sha256"]
    receipt["eval_patch_target"] = receipt.get("patch_target")
    receipt["eval_patch_sha256"] = receipt.get("patch_sha256")
    receipt["eval_summary"] = {
        "total": eval_rep.get("total", 0),
        "passed_count": eval_rep.get("passed_count", 0),
        "failed_count": eval_rep.get("failed_count", 0),
        "elapsed_ms": eval_rep.get("elapsed_ms", 0),
    }
    receipt["status"] = "EVAL_PASSED" if passed else "EVAL_FAILED"
    atomic_write_text(gate_receipt_path(workspace, cid), json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")

    if args.json:
        print(json.dumps({"passed": passed, "action": "eval", "receipt": receipt, "eval_report": eval_rep}, ensure_ascii=False, indent=2))
        return 0 if passed else 1

    if not passed:
        failed_items = [r for r in eval_rep.get("results", []) if not r.get("passed")]
        print(
            f"[BLOCKED:EVAL_REGRESSION] Step 3/5 (eval) 离线回归集未通过："
            f"{eval_rep.get('passed_count', 0)}/{eval_rep.get('total', 0)} 通过，已硬性阻断晋级！",
            file=sys.stderr,
        )
        for fi in failed_items:
            print(f"  - [FAIL] {fi['id']}: {fi['detail']}", file=sys.stderr)
        return 1

    print(
        f"[OK] Step 3/5 (eval) 离线回归对照全绿：{eval_rep['passed_count']}/{eval_rep['total']} 通过 "
        f"（耗时 {eval_rep['elapsed_ms']}ms，可由人类审批后执行 promote）"
    )
    return 0


def cmd_promote(args: argparse.Namespace, workspace: Path, policy: dict) -> int:
    # Gate 1: Explicit Human Approval check (strictly non-bypassable)
    approver = (args.human_approved_by or "").strip()
    note = (args.approval_note or "").strip()
    if (
        len(approver) < 2
        or approver.lower() in DISALLOWED_AUTO_APPROVERS
        or len(note) < 4
        or note.lower() in DISALLOWED_AUTO_APPROVERS
    ):
        print(
            "[BLOCKED:HUMAN_APPROVAL_REQUIRED] 严禁未经人类显式确认自动入库或改写技能规则！"
            "请提供有效的 --human-approved-by 与 --approval-note。",
            file=sys.stderr,
        )
        return 1

    cand_path = resolve_candidate_path(workspace, args.candidate)
    if not cand_path.is_file() or cand_path.is_symlink():
        print(f"[BLOCKED:CANDIDATE_MISSING] 候选文件不存在：{args.candidate}", file=sys.stderr)
        return 1

    # Gate 2: Re-verify privacy, secrets & schema right before promotion (prevent post-eval tampering)
    secrets_script, sync_script, _ = resolve_engine_scripts(workspace)
    cand_text = cand_path.read_text(encoding="utf-8", errors="replace")
    priv_errs = scan_privacy_and_secrets_text(
        cand_text, cand_path.name, workspace, secrets_script, policy, explicit_profile=args.profile
    )
    struct_errs, meta = validate_candidate_structure(cand_text)
    patch_errs, norm_pt, pf_resolved, pf_sha = validate_patch_args(
        workspace, args.patch_target, args.patch_file, secrets_script, policy, explicit_profile=args.profile
    )
    if priv_errs or struct_errs or patch_errs:
        print("[BLOCKED:PRIVACY_OR_SECRET] promote 前置安全/结构复检未通过，拒绝入库：", file=sys.stderr)
        for e in [*priv_errs, *struct_errs, *patch_errs]:
            print(f"  - {e}", file=sys.stderr)
        return 1

    if args.mode in ("skill-patch", "apply-skill-patch") and not (norm_pt and pf_resolved):
        print(f"[BLOCKED:PATCH_ARGS_REQUIRED] 模式 {args.mode} 必须提供 --patch-target 与 --patch-file", file=sys.stderr)
        return 1

    cid = meta["Candidate-ID"]
    cand_sha = sha256_file(cand_path)
    rcp_path = gate_receipt_path(workspace, cid)
    if not rcp_path.is_file():
        print(
            f"[BLOCKED:EVAL_NOT_PASSED] 候选 {cid} 尚未执行 validate 与离线 eval，禁止越级 promote！",
            file=sys.stderr,
        )
        return 1

    receipt = json.loads(rcp_path.read_text(encoding="utf-8"))
    # Gate 3: Offline evals MUST be 100% green on the exact SHA-256 of candidate & patch
    eval_ok = (
        bool(receipt.get("eval_passed"))
        and receipt.get("eval_candidate_sha256") == cand_sha
        and receipt.get("eval_patch_target") == norm_pt
        and receipt.get("eval_patch_sha256") == pf_sha
    )
    if not eval_ok:
        print(
            f"[BLOCKED:EVAL_NOT_PASSED] 候选 {cid} 未通过离线 evals 或文件内容在评测后发生变化，已硬阻断合入！",
            file=sys.stderr,
        )
        return 1

    # Prepare transactional snapshot for 1-click byte-exact rollback
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    promo_id = f"PRM-{cid}-{ts_slug}"
    snap_dir = workspace / "outputs/Lessons/.snapshots" / promo_id
    backup_root = snap_dir / "backup"
    backup_root.mkdir(parents=True, exist_ok=True)

    modified_backups: list[dict] = []
    created_files: list[str] = []

    def backup_or_mark_target(target_file: Path):
        rel = target_file.relative_to(workspace).as_posix()
        if target_file.is_file():
            orig_sha = sha256_file(target_file)
            b_dst = backup_root / rel
            b_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target_file, b_dst)
            modified_backups.append({"path": rel, "sha256": orig_sha})
        else:
            if rel not in created_files:
                created_files.append(rel)

    cat = meta["Category"]
    kb_root = resolve_kb_root(workspace)
    cat_dir = kb_root / cat
    cat_dir.mkdir(parents=True, exist_ok=True)

    # Execute promotion according to mode under exclusive KB flock
    with kb_mutation_lock(workspace):
        if args.mode in ("kb", "apply-skill-patch"):
            kb_entry = cat_dir / f"{cid}.md"
            backup_or_mark_target(kb_entry)
            atomic_write_text(kb_entry, cand_text)

            cat_readme = cat_dir / "README.md"
            if cat_readme.is_file():
                backup_or_mark_target(cat_readme)
                updated_idx = update_category_index_content(cat_readme.read_text(encoding="utf-8"), meta, f"{cid}.md")
                atomic_write_text(cat_readme, updated_idx)

            root_kb_readme = kb_root / "README.md"
            if root_kb_readme.is_file():
                backup_or_mark_target(root_kb_readme)
                update_root_kb_readme_count(kb_root)

        if args.mode == "skill-patch" and norm_pt and pf_resolved:
            orig_target = workspace / norm_pt
            old_lines = orig_target.read_text(encoding="utf-8").splitlines(keepends=True) if orig_target.is_file() else []
            new_lines = pf_resolved.read_text(encoding="utf-8").splitlines(keepends=True)
            diff_text = "".join(
                difflib.unified_diff(
                    old_lines,
                    new_lines,
                    fromfile=f"a/{norm_pt}",
                    tofile=f"b/{norm_pt}",
                )
            )
            patch_out = workspace / "outputs/Lessons/patches" / f"{cid}.patch"
            backup_or_mark_target(patch_out)
            atomic_write_text(patch_out, diff_text)

        elif args.mode == "apply-skill-patch" and norm_pt and pf_resolved:
            live_target = workspace / norm_pt
            backup_or_mark_target(live_target)
            atomic_write_bytes(live_target, pf_resolved.read_bytes())

        manifest = {
            "promotion_id": promo_id,
            "candidate_id": cid,
            "category": cat,
            "mode": args.mode,
            "patch_target": norm_pt,
            "human_approved_by": approver,
            "approval_note": note,
            "promoted_at": utc_now(),
            "rolled_back": False,
            "modified_files": modified_backups,
            "created_files": created_files,
        }
        atomic_write_text(snap_dir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

        # Post-merge sanity check if workspace is a full SHIP tree
        if (workspace / "ship-development/ship-mac/scripts").is_dir() and sync_script.is_file():
            chk = subprocess.run(
                [sys.executable, "-B", str(sync_script), "--root", str(workspace), "--check"],
                capture_output=True,
                text=True,
                check=False,
            )
            if chk.returncode != 0:
                # Auto-abort and restore snapshot immediately on post-merge check failure
                _restore_manifest(workspace, snap_dir, manifest)
                print(f"[BLOCKED:POST_PROMOTE_CHECK_FAILED] 合入后一致性/体积校验失败，已自动回滚：\n{chk.stderr}", file=sys.stderr)
                return 1

        receipt["status"] = "PROMOTED"
        receipt["last_promotion_id"] = promo_id
        receipt["promoted_at"] = manifest["promoted_at"]
        receipt["human_approved_by"] = approver
        receipt["approval_note"] = note
        atomic_write_text(rcp_path, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")

    if args.json:
        print(json.dumps({"passed": True, "action": "promote", **manifest}, ensure_ascii=False, indent=2))
    else:
        print(
            f"[OK] Step 4/5 (promote) 已完成受控晋级：{promo_id} (mode={args.mode}, approved_by={approver})\n"
            f"  一键回滚命令：python3 ship-development/scripts/ship_learn_gate.py --workspace \"{workspace}\" rollback --promotion-id {promo_id}"
        )
    return 0


def _restore_manifest(workspace: Path, snap_dir: Path, manifest: dict):
    backup_root = snap_dir / "backup"
    # 1. Verify backup integrity before touching workspace
    for item in manifest.get("modified_files", []):
        b_file = backup_root / item["path"]
        if not b_file.is_file() or sha256_file(b_file) != item["sha256"]:
            raise RuntimeError(f"快照备份文件缺失或哈希损坏：{item['path']}")

    # 2. Restore modified files byte-for-byte
    for item in manifest.get("modified_files", []):
        b_file = backup_root / item["path"]
        dst = workspace / item["path"]
        atomic_write_bytes(dst, b_file.read_bytes())
        if sha256_file(dst) != item["sha256"]:
            raise RuntimeError(f"恢复后目标文件 SHA-256 校验不一致：{item['path']}")

    # 3. Remove newly created files
    for rel_created in manifest.get("created_files", []):
        c_path = workspace / rel_created
        if c_path.is_file() or c_path.is_symlink():
            c_path.unlink()


def cmd_rollback(args: argparse.Namespace, workspace: Path, _policy: dict | None = None) -> int:
    snaps_root = workspace / "outputs/Lessons/.snapshots"
    if not snaps_root.is_dir():
        print("[BLOCKED:NO_SNAPSHOTS] 当前工作区不存在任何可回滚的晋级快照", file=sys.stderr)
        return 1

    with kb_mutation_lock(workspace):
        promo_id = args.promotion_id
        if args.latest and not promo_id:
            manifests = sorted(snaps_root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            active = []
            for mp in manifests:
                try:
                    m_obj = json.loads(mp.read_text(encoding="utf-8"))
                    if not m_obj.get("rolled_back"):
                        active.append(m_obj["promotion_id"])
                except Exception:
                    pass
            if not active:
                print("[BLOCKED:NO_ACTIVE_PROMOTION] 没有尚未回滚的活跃晋级记录", file=sys.stderr)
                return 1
            promo_id = active[0]

        if not promo_id:
            print("[BLOCKED:MISSING_ID] 请指定 --promotion-id <ID> 或 --latest", file=sys.stderr)
            return 2

        snap_dir = snaps_root / promo_id
        manifest_file = snap_dir / "manifest.json"
        if not manifest_file.is_file():
            print(f"[BLOCKED:SNAPSHOT_NOT_FOUND] 找不到晋级快照：{promo_id}", file=sys.stderr)
            return 1

        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        if manifest.get("rolled_back"):
            print(f"[BLOCKED:ALREADY_ROLLED_BACK] 晋级事务 {promo_id} 已处于回滚完成状态", file=sys.stderr)
            return 1

        try:
            _restore_manifest(workspace, snap_dir, manifest)
        except Exception as exc:
            print(f"[BLOCKED:ROLLBACK_FAILED] 回滚异常：{exc}", file=sys.stderr)
            return 1

        manifest["rolled_back"] = True
        manifest["rolled_back_at"] = utc_now()
        atomic_write_text(manifest_file, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

        rcp_path = gate_receipt_path(workspace, manifest["candidate_id"])
        if rcp_path.is_file():
            try:
                rcp = json.loads(rcp_path.read_text(encoding="utf-8"))
                rcp["status"] = "ROLLED_BACK"
                rcp["rolled_back_at"] = manifest["rolled_back_at"]
                atomic_write_text(rcp_path, json.dumps(rcp, ensure_ascii=False, indent=2) + "\n")
            except Exception:
                pass

    if args.json:
        print(json.dumps({"passed": True, "action": "rollback", **manifest}, ensure_ascii=False, indent=2))
    else:
        print(
            f"[OK] Step 5/5 (rollback) 已一键逐字节无损回滚：{promo_id} "
            f"（恢复 {len(manifest.get('modified_files', []))} 项，清理新建 {len(manifest.get('created_files', []))} 项）"
        )
    return 0


def cmd_status(args: argparse.Namespace, workspace: Path, _policy: dict | None = None) -> int:
    gate_dir = workspace / "outputs/Lessons/.gate"
    items = []
    if gate_dir.is_dir():
        for p in sorted(gate_dir.glob("*.json")):
            try:
                items.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                pass
    if args.json:
        print(json.dumps({"candidates": items}, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] 18-learn 候选池共 {len(items)} 项记录")
        for it in items:
            print(
                f"  - {it.get('candidate_id')} [{it.get('category')}] "
                f"status={it.get('status')} validated={it.get('validated')} eval_passed={it.get('eval_passed')}"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ship_learn_gate.py",
        description=(
            "SHIP V1.0 L0-11 `18-learn` 自我进化五步验证门禁（record -> validate -> eval -> promote -> rollback）。"
            "严禁未经离线 evals 全绿与人类显式确认自动入库或改写 SKILL.md 与核心规则。"
        ),
    )
    parser.add_argument("--workspace", default=None, help="目标 SHIP 工作区根目录（默认当前仓库根）")
    parser.add_argument("--profile", default=None, help="显式指定私有 local-profile.json 路径（缺失或损坏立即 Fail-Closed）")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_rec = sub.add_parser("record", help="Step 1: 记录结构化脱敏经验候选至 outputs/Lessons/")
    p_rec.add_argument("--id", dest="candidate_id", default=None, help="候选唯一编号（如 LES-20261229-01）")
    p_rec.add_argument("--title", default=None, help="简明经验标题")
    p_rec.add_argument("--category", default=None, help="12 类标准知识库主分类（如 06-Debugging）")
    p_rec.add_argument("--stage", default="18-learn", help="关联阶段代号")
    p_rec.add_argument("--verification-status", default="eval-verified", choices=sorted(VALID_VERIFICATION_STATUSES))
    p_rec.add_argument("--evidence-ref", default="evidence/18-learn.md", help="关联冻结证据相对路径")
    p_rec.add_argument("--tags", default=None, help="逗号分隔的检索标签")
    p_rec.add_argument("--context", default=None, help="情境、模型、耗时与重试计量")
    p_rec.add_argument("--trigger", default=None, help="触发条件与底层根因")
    p_rec.add_argument("--before", default=None, help="原做法与返工代价")
    p_rec.add_argument("--after", default=None, help="改法与实测验证证据")
    p_rec.add_argument("--boundary", default=None, help="适用条件、反例与回退方式")
    p_rec.add_argument("--from-json", default=None, help="从 JSON 文件批量读取候选字段")
    p_rec.add_argument("--overwrite", action="store_true", help="允许覆盖同名未晋级候选草稿")
    p_rec.add_argument("--json", action="store_true", help="输出 JSON 回执")

    p_val = sub.add_parser("validate", help="Step 2: 执行结构完整性校验与开源级去私化/密钥扫描")
    p_val.add_argument("--candidate", required=True, help="候选 ID 或 Markdown 文件路径")
    p_val.add_argument("--patch-target", default=None, help="可选：拟更新的受控技能/规则相对路径")
    p_val.add_argument("--patch-file", default=None, help="可选：拟替换的新版规则文件路径")
    p_val.add_argument("--json", action="store_true", help="输出 JSON 回执")

    p_ev = sub.add_parser("eval", help="Step 3: 在 /tmp 隔离副本上运行离线 evals 回归集对照")
    p_ev.add_argument("--candidate", required=True, help="候选 ID 或 Markdown 文件路径")
    p_ev.add_argument("--patch-target", default=None, help="可选：拟评测的受控技能/规则相对路径")
    p_ev.add_argument("--patch-file", default=None, help="可选：拟评测的新版规则文件路径")
    p_ev.add_argument("--json", action="store_true", help="输出 JSON 回执")

    p_prm = sub.add_parser("promote", help="Step 4: 经 eval 全绿 + 人类显式确认后合入知识库或输出/应用补丁（保留快照）")
    p_prm.add_argument("--candidate", required=True, help="候选 ID 或 Markdown 文件路径")
    p_prm.add_argument("--human-approved-by", default=None, help="必填：人工确认者标识（严禁填 auto/bot）")
    p_prm.add_argument("--approval-note", default=None, help="必填：人工审批意见与依据")
    p_prm.add_argument("--mode", choices=["kb", "skill-patch", "apply-skill-patch"], default="kb")
    p_prm.add_argument("--patch-target", default=None, help="技能补丁目标相对路径")
    p_prm.add_argument("--patch-file", default=None, help="技能补丁候选文件路径")
    p_prm.add_argument("--json", action="store_true", help="输出 JSON 回执")

    p_rb = sub.add_parser("rollback", help="Step 5: 凭快照 ID 或 --latest 一键逐字节无损回滚")
    p_rb.add_argument("--promotion-id", default=None, help="promote 输出的快照事务 ID")
    p_rb.add_argument("--latest", action="store_true", help="回滚最近一次尚未回滚的晋级事务")
    p_rb.add_argument("--json", action="store_true", help="输出 JSON 回执")

    p_st = sub.add_parser("status", help="查看当前工作区 18-learn 候选池与门禁状态")
    p_st.add_argument("--json", action="store_true", help="输出 JSON 状态")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    workspace = Path(args.workspace).expanduser().resolve() if args.workspace else DEFAULT_WORKSPACE

    pol_res = load_policy_checked(workspace, explicit_profile=args.profile)
    if not pol_res.is_ok:
        if getattr(args, "json", False):
            print(json.dumps({
                "passed": False,
                "action": args.subcmd,
                "policy_state": pol_res.state,
                "error_code": pol_res.error_code,
                "error_detail": pol_res.error_detail,
            }, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED:{pol_res.error_code}] {pol_res.error_detail}", file=sys.stderr)
        return 2

    dispatch = {
        "record": cmd_record,
        "validate": cmd_validate,
        "eval": cmd_eval,
        "promote": cmd_promote,
        "rollback": cmd_rollback,
        "status": cmd_status,
    }
    return dispatch[args.subcmd](args, workspace, pol_res.policy)


if __name__ == "__main__":
    raise SystemExit(main())
