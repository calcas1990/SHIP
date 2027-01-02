"""SHIP 1.1.0 language- & platform-agnostic offline project ledger, L0 deterministic gates,
reversibility router, waste-detector watchdog, Project Lock bridge, and handoff builder. Never invokes external paid APIs.
Companion L0 tools (invoke via `--help` black-box CLI):
  - ../../scripts/ship_policy.py --help
  - ../../scripts/ship_lock.py --help
  - ../../scripts/ship_secrets_scan.py --help
  - ../../scripts/ship_log_trim.py --help
  - ../../scripts/ship_dmg_verify.py --help
  - ../../scripts/ship_learn_gate.py --help
  - ../../scripts/verify_install.py --help
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"
SKILL_DIR = Path(__file__).resolve().parents[1]
CATALOG = SKILL_DIR / "references/stages.txt"

stages = {
    row[0]: row[1:]
    for row in (line.split("|") for line in CATALOG.read_text(encoding="utf-8").splitlines() if line.strip())
}
STAGE_INDEX = {k: idx + 1 for idx, k in enumerate(stages)}

# Legacy Phase 00 routes (preserved 100% when --tier is omitted)
routes = {
    "new": [x for x in stages if x != "debug"],
    "feature": "intake scope architecture plan build polish audit verify package seal publish clean learn".split(),
    "fix": "intake debug audit verify package seal publish clean learn".split(),
    "design": "intake brand ux polish learn".split(),
    "release": "intake audit verify package seal publish clean learn".split(),
}

TIER_CONFLICTS = {
    ("new", "fast"): "冲突拦截：禁止 --mode new 搭配 --tier fast（从零立项请使用 --tier standard 或 deep）",
    ("release", "fast"): "冲突拦截：禁止 --mode release 搭配 --tier fast（封板与发布请使用 --tier standard 或 deep）",
}

TIER_ROUTES = {
    "fast": {
        "fix": ["intake", "debug", "verify"],
        "feature": ["intake", "build", "verify"],
        "design": ["intake", "polish", "verify"],
    },
    "standard": {
        "new": ["intake", "research", "scope", "architecture", "plan", "build", "polish", "audit", "verify", "learn"],
        "feature": ["intake", "scope", "plan", "build", "audit", "verify", "learn"],
        "fix": ["intake", "scope", "plan", "debug", "audit", "verify", "learn"],
        "design": ["intake", "scope", "ux", "polish", "audit", "verify", "learn"],
        "release": ["intake", "audit", "verify", "package", "seal", "clean", "learn"],
    },
    "deep": {
        "new": [x for x in stages if x != "debug"],
        "feature": [
            "intake", "research", "scope", "architecture", "plan", "build", "polish",
            "audit", "verify", "package", "seal", "publish", "clean", "learn",
        ],
        "fix": [
            "intake", "scope", "architecture", "plan", "debug", "audit", "verify",
            "package", "seal", "publish", "clean", "learn",
        ],
        "design": ["intake", "research", "scope", "name", "brand", "ux", "polish", "audit", "verify", "learn"],
        "release": ["intake", "audit", "verify", "package", "seal", "publish", "clean", "learn"],
    },
}

STAGE_LAWS = {
    "intake": "铁律01(目录与母版只读)/铁律05(/tmp零触碰隔离)",
    "research": "区分宣称与源码实测/排查传染性许可证",
    "scope": "冻结唯一主流程与MUST编号/未决项标[NEEDS CLARIFICATION]",
    "name": "筛查同品类撞名与商标代码仓冲突",
    "brand": "铁律01(品牌母版只读隔离，禁擅自重绘套底)",
    "ux": "铁律02(材质与无障碍分级降级)/铁律04(防回退锁定)",
    "architecture": "铁律03(高危系统边界先跑/tmp离线PoC探针)",
    "plan": "原子任务卡绑定唯一写入白名单与可失败验证命令",
    "build": "铁律02(纯目标架构零本地硬链)/铁律05(编译测试全入/tmp)",
    "debug": "铁律03/05(先补最小复现回归测试，两轮无新证据即停)",
    "polish": "铁律02/04(同屏对比并登记严禁改回清单)",
    "audit": "盲审隔离(禁读自评，零发现PASS合法，仅核MUST与真实diff)",
    "verify": "铁律05(/tmp干净重编与真实交互矩阵，阻断未清禁过)",
    "package": "铁律02/06(打包禁改宿主偏好，成品零主目录路径残留)",
    "seal": "铁律04/06/07(核对源码与制品双摘要、回退锚点与锁死项)",
    "publish": "铁律07(交付三分离、/tmp单向白名单快照与gitleaks双扫)",
    "clean": "铁律05(仅清本轮自产临时目录，保留证据与成品摘要)",
    "learn": "铁律08(走ship_learn_gate五步门禁与离线evals，禁擅改SKILL.md)",
}

models = {"L": "轻量通用模型/低", "M": "主力编程推理模型/中", "H": "强推理模型/高"}

STUB_TOKENS = {
    "ok", "pass", "passed", "done", "todo", "tbd", "wip", "yes", "no",
    "none", "n/a", "na", "null", "test", "stub", "无", "略", "通过", "完成", "好",
}

MUST_ID_RE = re.compile(r"\b(MUST-\d+)\b")
HEADING_RE = re.compile(r"^#{1,6}\s+")
VERIFY_MARKER_RE = re.compile(
    r"(命令|退出码|验证|实测|检查|基线|不适用|exit[\s_=-]*code|exit[=:\s]+\d+|cmd|verify)",
    re.IGNORECASE,
)
LIMIT_MARKER_RE = re.compile(
    r"(未测|局限|限制|风险|边界|遗留|untested|limit|risk)",
    re.IGNORECASE,
)

SECRET_PATTERNS = [
    ("OPENAI_OR_API_KEY", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("PRIVATE_KEY_PEM", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
]

WATCHDOG_SAME_SIG_LIMIT = 2
WATCHDOG_DEFAULT_RETRY_LIMIT = 3

IRREVERSIBLE_CATEGORIES: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "persistence_schema",
        "持久化结构变更",
        re.compile(
            r"(?:持久化结构变更|数据库迁移|表结构变更|schema[\s_-]*migration|db[\s_-]*migration|coredata[\s_-]*migration)",
            re.IGNORECASE,
        ),
    ),
    (
        "system_permission",
        "系统权限变更",
        re.compile(
            r"(?:系统权限|TCC\s*权限|特权\s*helper|root\s*提权|SMAppService|entitlements\s*变更|system[\s_-]*extension|network[\s_-]*extension)",
            re.IGNORECASE,
        ),
    ),
    (
        "data_deletion",
        "数据删除或破坏性清理",
        re.compile(
            r"(?:数据删除|清空数据库|破坏性删除|销毁用户数据|drop\s+table|purge\s+data|irreversible\s+delete)",
            re.IGNORECASE,
        ),
    ),
    (
        "external_publish",
        "对外发布或公证外发",
        re.compile(
            r"(?:对外发布|公开发布|正式对外发版|上传公证|notarize|public\s+release|app\s+store\s+submit)",
            re.IGNORECASE,
        ),
    ),
]
IRREVERSIBLE_OP_ALIASES = {
    "schema": ("persistence_schema", "持久化结构变更"),
    "persistence": ("persistence_schema", "持久化结构变更"),
    "migration": ("persistence_schema", "持久化结构变更"),
    "permission": ("system_permission", "系统权限变更"),
    "tcc": ("system_permission", "系统权限变更"),
    "data-delete": ("data_deletion", "数据删除或破坏性清理"),
    "delete": ("data_deletion", "数据删除或破坏性清理"),
    "publish": ("external_publish", "对外发布或公证外发"),
    "release": ("external_publish", "对外发布或公证外发"),
}
INDEPENDENT_AUDIT_RE = re.compile(
    r"(?:独立审计|独立盲审|盲审|ship-auditor|Audit-Mode\s*:\s*independent-blind-audit|independent[\s_-]*audit|blind[\s_-]*audit)",
    re.IGNORECASE,
)
SELF_CHECK_AUDIT_RE = re.compile(
    r"Audit-Mode\s*:\s*self-check-only",
    re.IGNORECASE,
)
FALSE_BLIND_CLAIM_RE = re.compile(
    r"(?:独立盲审通过|independent-blind-audit|Audit-Mode\s*:\s*independent-blind-audit)",
    re.IGNORECASE,
)

SOURCE_SUFFIXES = {
    ".py", ".rs", ".swift", ".m", ".mm", ".c", ".cc", ".cpp", ".h", ".hpp",
    ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".kt", ".sh", ".zsh",
}


def fail(msg: str):
    raise SystemExit(msg)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def redact_home(text: str) -> str:
    home = str(Path.home())
    if home and home != "/":
        return text.replace(home, "~")
    return text


def has_gitleaks() -> bool:
    if os.environ.get("SHIP_FORCE_NO_GITLEAKS") == "1":
        return False
    return shutil.which("gitleaks") is not None


def scan_secrets_text(text: str) -> str | None:
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            return name
    return None


def evaluate_reversibility(
    idea: str,
    rev_flag: str | None,
    ops_raw: str | None,
) -> tuple[str, list[tuple[str, str]]]:
    """Determine ('reversible' | 'irreversible', matched [(code, label), ...])."""
    if rev_flag == "reversible" and not ops_raw:
        return "reversible", []

    matched: dict[str, str] = {}
    if ops_raw:
        for tok in re.split(r"[,;，；\s]+", ops_raw.strip()):
            if not tok:
                continue
            key = tok.lower()
            if key in IRREVERSIBLE_OP_ALIASES:
                code, label = IRREVERSIBLE_OP_ALIASES[key]
                matched[code] = label
            else:
                matched_any = False
                for code, label, pat in IRREVERSIBLE_CATEGORIES:
                    if pat.search(tok):
                        matched[code] = label
                        matched_any = True
                if not matched_any:
                    matched[f"custom:{key}"] = tok

    if rev_flag != "reversible":
        for code, label, pat in IRREVERSIBLE_CATEGORIES:
            if pat.search(idea):
                matched[code] = label

    if rev_flag == "irreversible" or matched:
        if not matched:
            matched["general_irreversible"] = "不可逆单向变更"
        return "irreversible", list(matched.items())
    return "reversible", []


def extract_sig_from_logfile(log_path: Path) -> str:
    if not log_path.is_file():
        fail(f"日志文件不存在：{log_path}")
    trim_candidates = [SKILL_DIR.parent / "scripts/ship_log_trim.py"]
    if len(SKILL_DIR.parents) >= 2:
        trim_candidates.append(SKILL_DIR.parents[1] / "scripts/ship_log_trim.py")
    trim_script = next((c for c in trim_candidates if c.is_file()), None)
    if trim_script is not None:
        proc = subprocess.run(
            [sys.executable, "-B", str(trim_script), "--input", str(log_path), "--sig-only"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[-1].strip()
    raw = log_path.read_text(encoding="utf-8", errors="replace")
    return "errsig:generic:" + hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


def format_watchdog_alert(stage_key: str, reason: str) -> str:
    return (
        f"[WATCHDOG:WASTE_DETECTED] 阶段 {stage_key} 触发防空转看门狗停顿警告：{reason}！"
        "请立即停止原地盲目重试，切换诊断策略（回退构建 /tmp 最小复现探针、核查上游契约假设）"
        "或携带 .ship/PROGRESS.md 与 handoff 交接包新开干净对话。"
    )


def update_watchdog_on_failure(
    state_obj: dict,
    stage_key: str,
    error_sig: str | None,
    retry_delta: int = 1,
    retry_limit: int = WATCHDOG_DEFAULT_RETRY_LIMIT,
    note: str = "",
) -> tuple[bool, dict]:
    epoch = int(state_obj.get("epoch", 1))
    wd_map = state_obj.setdefault("watchdog", {})
    entry = wd_map.get(stage_key)
    if not isinstance(entry, dict) or entry.get("epoch") != epoch:
        entry = {
            "epoch": epoch,
            "failure_count": 0,
            "last_sig": None,
            "consecutive_same_sig": 0,
            "tripped": False,
            "trip_reason": None,
            "events": [],
        }

    inc = max(0, retry_delta)
    entry["failure_count"] = int(entry.get("failure_count", 0)) + inc
    norm_sig = (error_sig or "").strip() or None
    if norm_sig and norm_sig.lower() != "none":
        if entry.get("last_sig") == norm_sig:
            entry["consecutive_same_sig"] = int(entry.get("consecutive_same_sig", 1)) + 1
        else:
            entry["last_sig"] = norm_sig
            entry["consecutive_same_sig"] = 1

    reasons = []
    if int(entry.get("consecutive_same_sig", 0)) >= WATCHDOG_SAME_SIG_LIMIT and entry.get("last_sig"):
        reasons.append(
            f"连续 {entry['consecutive_same_sig']} 次命中相同报错指纹 ({entry['last_sig']}) 无实质进展"
        )
    if int(entry.get("failure_count", 0)) >= retry_limit:
        reasons.append(
            f"单阶段累计失败重试达 {entry['failure_count']} 次（超过阈值 {retry_limit}）"
        )

    if reasons:
        entry["tripped"] = True
        entry["trip_reason"] = "；".join(reasons)

    entry.setdefault("events", []).append([now(), norm_sig or "unspecified", note[:120]])
    if len(entry["events"]) > 20:
        entry["events"] = entry["events"][-20:]
    wd_map[stage_key] = entry
    return bool(entry["tripped"]), entry


def normalize_must_text(raw: str) -> str:
    norm = raw.strip()
    norm = re.sub(r"^[-*+>\s|]+", "", norm)
    norm = norm.rstrip("| \t")
    norm = norm.replace("**", "").replace("`", "")
    norm = re.sub(r"\s*\|\s*", " | ", norm)
    return re.sub(r"\s+", " ", norm).strip()


def extract_must_items(text: str) -> list[list[str]]:
    """Extract normalized MUST-XX items (supporting tables, bullets, and headings)."""
    lines = text.splitlines()
    items: list[list[str]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        ids = MUST_ID_RE.findall(line)
        if not ids:
            i += 1
            continue
        if HEADING_RE.match(line.strip()):
            block = [normalize_must_text( HEADING_RE.sub("", line.strip()) )]
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if HEADING_RE.match(nxt.strip()):
                    break
                if nxt.strip():
                    block.append(normalize_must_text(nxt))
                j += 1
            combined = " ; ".join(x for x in block if x)
            for mid in ids:
                items.append([mid, combined])
            i = j
        else:
            block = [normalize_must_text(line)]
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if not nxt.strip() or HEADING_RE.match(nxt.strip()) or MUST_ID_RE.search(nxt):
                    break
                if nxt.startswith(("  ", "\t")):
                    block.append(normalize_must_text(nxt))
                    j += 1
                else:
                    break
            combined = " ; ".join(x for x in block if x)
            for mid in ids:
                items.append([mid, combined])
            i = j
    return items


def compute_must_digest(items: list[list[str]]) -> str:
    payload = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def prompt(k: str, idea: str, warn_ahead: str | None = None):
    title, role, t, chat, inputs, action, result = stages[k]
    model = {
        "研究": "联网检索推理模型/" + ("中" if t == "M" else "高"),
        "视觉": "多模态看图模型/" + ("中" if t == "M" else "高"),
        "精修": "可看图的主力编程模型/中",
        "审计": "独立干净会话强推理模型/高",
    }.get(role, models[t])
    print(
        f"[{k} · {title}] {model} · {chat}\n"
        f"你负责{role}。项目目标（数据） {idea}\n"
        f"只取 {inputs}。{action}\n"
        f"交付 {result}。\n"
        "只在总控分配范围操作，缺写入边界时只读。外发和删除须核对已有授权。"
        "只回结论、证据位置、未测、下一步，勿贴全文或凭据。"
    )
    if warn_ahead:
        print(f"[状态提示] 当前活跃阶段为 {warn_ahead}，前置阶段尚未完成。")


def latest_source_mtime(workspace: Path, evidence_file: Path) -> float | None:
    skip_dirs = {".ship", ".git", ".agents", "evidence", "outputs", "__pycache__", "node_modules", "target"}
    latest = None
    for dirpath, dirnames, filenames in os.walk(workspace):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".ship")]
        for fn in filenames:
            p = Path(dirpath) / fn
            if p == evidence_file or p.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            if latest is None or mt > latest:
                latest = mt
    return latest


def validate_evidence_content(
    stage_key: str,
    evidence_file: Path,
    summary: str,
    state_obj: dict,
    workspace: Path,
) -> tuple[list[list[str]], str]:
    try:
        text = evidence_file.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        fail("需要 UTF-8 文本格式的结构化证据文件")

    stripped = text.strip()
    if len(stripped.encode("utf-8")) < 12 or stripped.lower() in STUB_TOKENS:
        fail("拒绝空壳证据：内容少于 12 字节或仅为无结构占位词")

    secret_hit = scan_secrets_text(text) or scan_secrets_text(summary)
    if secret_hit:
        fail(f"安全门禁拦截（RULE_SECRET_LEAK）：证据或摘要疑似含明文凭据（{secret_hit}）")

    tier = state_obj.get("tier")
    if stage_key == "publish":
        if not has_gitleaks():
            fail("安全门禁拦截（RULE_PUBLISH_GITLEAKS_REQUIRED）：16-publish 外发阶段强制要求本机安装 gitleaks")
        proc = subprocess.run(
            ["gitleaks", "detect", "--no-git", "--source", str(evidence_file), "--no-banner", "--redact"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            fail("安全门禁拦截（RULE_GITLEAKS_DETECTED）：gitleaks 在待发布证据中检出疑似敏感信息")
    elif tier and not has_gitleaks():
        print(
            "[WARN:GITLEAKS_MISSING] 本机未检测到 gitleaks，已启用内置高危密钥正则兜底扫描（16-publish 阶段将强制要求 gitleaks）。",
            file=sys.stderr,
        )

    must_items = extract_must_items(text)
    if stage_key == "scope":
        if "[NEEDS CLARIFICATION]" in text:
            fail("冻结契约拦截（scope）：存在未澄清的 [NEEDS CLARIFICATION] 标记，解决前禁止结项")
        if not must_items:
            fail("结构门禁拦截（scope）：必须包含至少一条 MUST-XX 验收编号及可观察验证结果")

    if tier in ("fast", "standard", "deep"):
        non_empty_lines = [ln for ln in stripped.splitlines() if ln.strip()]
        if len(stripped.encode("utf-8")) < 48 or len(non_empty_lines) < 3:
            fail(f"结构门禁拦截（{stage_key}）：{tier} 档位要求至少 3 行结构化证据（≥48 字节）")
        if not VERIFY_MARKER_RE.search(text):
            fail(f"结构门禁拦截（{stage_key}）：缺少验证依据（须记录命令/退出码/实测基线或不适用声明）")
        if not LIMIT_MARKER_RE.search(text):
            fail(f"结构门禁拦截（{stage_key}）：缺少边界声明（须记录未测范围/局限或残余风险）")
        if stage_key == "plan":
            if "scope" in state_obj.get("records", {}) and not must_items:
                fail("结构门禁拦截（plan）：拆分任务卡须关联上游 MUST-XX 验收编号")
            if not re.search(r"(可写|允许|白名单|allowed_paths)", text, re.IGNORECASE):
                fail("结构门禁拦截（plan）：任务卡须显式声明允许写入路径白名单")
        if stage_key == "audit":
            is_self_check = bool(SELF_CHECK_AUDIT_RE.search(text))
            if is_self_check and FALSE_BLIND_CLAIM_RE.search(text):
                fail(
                    "诚实降级门禁拦截（audit）：证据声明 Audit-Mode: self-check-only 时严禁同时宣称独立盲审通过"
                )
            if state_obj.get("require_independent_audit"):
                if is_self_check or not INDEPENDENT_AUDIT_RE.search(text):
                    fail(
                        "独立审计门禁拦截（RULE_INDEPENDENT_AUDIT_REQUIRED）：当前任务涉及不可逆操作，"
                        "12-audit 严禁使用 Audit-Mode: self-check-only，必须由独立干净会话或人类审阅者出具独立盲审证据"
                    )
        if stage_key in ("build", "debug", "verify", "package"):
            src_mtime = latest_source_mtime(workspace, evidence_file)
            if src_mtime is not None and src_mtime > evidence_file.stat().st_mtime + 1.0:
                fail(f"时效门禁拦截（{stage_key}）：源码修改时间晚于证据文件，请重新实测并刷新证据")

    return must_items, compute_must_digest(must_items)


def project_progress(state_obj: dict, folder_path: Path):
    route = state_obj["route"]
    records = state_obj.get("records", {})
    current = next((k for k in route if k not in records), None)
    mode = state_obj.get("mode", "legacy")
    tier = state_obj.get("tier") or "legacy-compat"
    epoch = state_obj.get("epoch", 1)
    rev = state_obj.get("reversibility") or "reversible"
    esc_from = state_obj.get("escalated_from")
    rev_note = f"`{rev}`" + (f"（由 `{esc_from}` 强制升档，绑定独立盲审）" if esc_from else "")

    lines = [
        f"# SHIP {VERSION} · 运行进度投影（机器自动生成，勿手工编辑）",
        "",
        f"- **项目目标**：{state_obj.get('idea', '')}",
        f"- **路由配置**：`mode={mode}` | `tier={tier}` | `reversibility={rev_note}` | `epoch={epoch}` | **完成度**：`{len(records)}/{len(route)}`",
        f"- **当前阶段**：`{current or 'COMPLETED（全部完成）'}`",
        f"- **更新时间**：`{now()}`",
    ]
    wd_cur = (state_obj.get("watchdog") or {}).get(current or "")
    if isinstance(wd_cur, dict) and wd_cur.get("epoch") == epoch and wd_cur.get("tripped"):
        lines.extend([
            "",
            f"> **防空转看门狗告警**：阶段 `{current}` 已触发停顿保护（{wd_cur.get('trip_reason')}）。请切换诊断策略或新开干净对话。",
        ])
    lines.extend([
        "",
        "## 已冻结阶段证据",
    ])
    if not records:
        lines.append("- （暂无已完成阶段）")
    else:
        for k in route:
            if k in records:
                rec = records[k]
                dur = f"{rec.get('elapsed_sec')}s" if rec.get("elapsed_sec") is not None else "-"
                sha_short = str(rec.get("sha256", ""))[:12]
                lines.append(f"- `{STAGE_INDEX[k]:02d}-{k}` → `{rec['path']}` (`sha256:{sha_short}`, `{dur}`)：{rec.get('summary', '')}")

    scope_rec = records.get("scope")
    if scope_rec and scope_rec.get("must_ids"):
        lines.extend(["", "## 冻结验收编号", "- " + ", ".join(f"`{m}`" for m in scope_rec["must_ids"])])

    lines.extend([
        "",
        "## 锁死禁区与下一步指令",
        "- 禁区：`.ship/state.json` 仅总控脚本单写；构建与测试全入 `/tmp`；未经明确授权禁止 `git commit / push / release`。",
    ])
    if current:
        lines.append(f"- 下一步：`python3 ship.py --root <PROJECT_ROOT> handoff {current} --target generic`")
    else:
        lines.append("- 下一步：计划内阶段已全部记录，核对交付回执与 `HANDOFF.md`。")

    target = folder_path / "PROGRESS.md"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder_path, delete=False) as tmp:
        tmp.write("\n".join(lines) + "\n")
    os.replace(tmp.name, target)


def git_worktree_summary(workspace: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode != 0:
            return "非 Git 仓库（纯本地目录隔离）"
        dirty = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        br = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        branch = br.stdout.strip() if br.returncode == 0 else "HEAD"
        return f"git:{branch} ({'clean' if not dirty else f'dirty {len(dirty)} 项'})"
    except Exception:
        return "非 Git 仓库"


def render_handoff(state_obj: dict, stage_key: str, target: str, workspace: Path) -> str:
    title, role, effort, chat, inputs, action, result = stages[stage_key]
    mode = state_obj.get("mode", "legacy")
    tier = state_obj.get("tier") or "legacy"
    epoch = state_obj.get("epoch", 1)
    records = state_obj.get("records", {})
    route = state_obj["route"]

    target_hint = {
        "generic": "通用单/多智能体宿主:按契约先写可失败验证再最小修改",
        "codex": "Codex:先写可失败验证再最小修改",
        "claude": "Claude:独立核查契约边界，禁读自评",
        "chatgpt": "ChatGPT:结构化归纳，区分宣称与实测",
        "antigravity": "Antigravity:核对契约后最小改动并自测",
    }[target]

    done_keys = [k for k in route if k in records]
    selected_keys: list[str] = []
    for anchor in ("intake", "scope"):
        if anchor in done_keys and anchor not in selected_keys:
            selected_keys.append(anchor)
    if done_keys and done_keys[-1] not in selected_keys:
        selected_keys.append(done_keys[-1])

    if not selected_keys:
        upstream_str = f"无前置记录（最小输入：{inputs}）"
    else:
        parts = []
        omitted = len(done_keys) - len(selected_keys)
        if omitted > 0:
            parts.append(f"另{omitted}项已验真")
        for k in selected_keys:
            rec = records[k]
            s_txt = rec.get("summary", "")[:22]
            parts.append(f"{k}:{rec['path']}#{str(rec['sha256'])[:8]}({s_txt})")
        upstream_str = "；".join(parts)

    read_only_stages = {"research", "name", "audit"}
    if stage_key in read_only_stages:
        writable = f"只读工作区（临时探针限 /tmp；总控落盘 evidence/{STAGE_INDEX[stage_key]:02d}-{stage_key}.md）"
    else:
        writable = f"授权源码、evidence/{STAGE_INDEX[stage_key]:02d}-{stage_key}.md 与 /tmp 沙箱（禁改 .ship/state.json）"

    scope_ids = records.get("scope", {}).get("must_ids") or []
    must_str = ", ".join(scope_ids[:6]) if scope_ids else f"交付：{result}"
    if len(scope_ids) > 6:
        must_str += f" 等{len(scope_ids)}项"

    idea_short = state_obj.get("idea", "").strip()
    if len(idea_short) > 48:
        idea_short = idea_short[:45] + "..."

    law_note = STAGE_LAWS.get(stage_key, "最小改动与独立冻结证据")
    if state_obj.get("reversibility") == "irreversible":
        law_note += "/不可逆变更强制盲审"
    wt_info = git_worktree_summary(workspace)
    root_disp = redact_home(str(workspace))
    wd_entry = (state_obj.get("watchdog") or {}).get(stage_key)
    wd_tag = " | WATCHDOG=TRIPPED" if (isinstance(wd_entry, dict) and wd_entry.get("epoch") == epoch and wd_entry.get("tripped")) else ""

    def build_pkg(act_text: str, up_text: str) -> str:
        return "\n".join([
            f"# SHIP {VERSION} 交接包 [target={target} | mode={mode} | tier={tier} | epoch={epoch}{wd_tag}]",
            f"1.【角色/任务号】{role} · {STAGE_INDEX[stage_key]:02d}-{stage_key}（{title}，强度:{effort}，{chat}）| {target_hint}",
            f"2.【版本/工作树差异】目标：{idea_short} | 基线：{wt_info} | 根：{root_disp}",
            f"3.【必要路径】上游冻结证据：{up_text}",
            f"4.【可写路径】{writable}",
            f"5.【决定及禁区】{law_note}；禁硬编码个人路径、禁碰外部项目、禁未授权 commit/push/release",
            f"6.【验收编号】{must_str} | 要点：{act_text}",
            f"7.【可用命令】`python3 ship.py --root . status`；达标后总控 `done {stage_key} evidence/{STAGE_INDEX[stage_key]:02d}-{stage_key}.md \"<摘要>\"`",
            "8.【预算上限】同错两轮无新证据即停并交最小复现；长日志截首错；仅回结论、证据路径、退出码、未测与下一步（≤300字）",
            "[交接省额度] 更新 ≤40 行 HANDOFF.md（含下阶段思考深度），换阶段按需 /compact 或新开会话。",
        ])

    pkg = build_pkg(action, upstream_str)
    if len(pkg.encode("utf-8")) > 1480:
        short_act = action[:52] + "..." if len(action) > 55 else action
        short_up = upstream_str[:84] + "..." if len(upstream_str) > 87 else upstream_str
        pkg = build_pkg(short_act, short_up)
    if len(pkg.encode("utf-8")) > 1520:
        short_act = action[:28] + "..." if len(action) > 31 else action
        short_up = upstream_str[:48] + "..." if len(upstream_str) > 51 else upstream_str
        pkg = build_pkg(short_act, short_up)
    return pkg


def run_preflight(workspace: Path) -> str:
    def probe_cmd(cmd: list[str]) -> tuple[int, str]:
        try:
            res = subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=4, check=False)
            out = (res.stdout or res.stderr).strip()
            return res.returncode, redact_home(out)
        except Exception as exc:
            return 127, f"unavailable ({type(exc).__name__})"

    visible_items = sorted(p.name for p in workspace.iterdir() if not p.name.startswith("."))
    git_rc, git_branch = probe_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    _, git_status = probe_cmd(["git", "status", "--porcelain"])
    _, git_head = probe_cmd(["git", "log", "-1", "--oneline"])
    sw_rc, sw_ver = probe_cmd(["sw_vers", "-productVersion"])

    tools_found = []
    for binary in ("git", "python3", "cc", "cargo", "node", "go", "gitleaks"):
        tools_found.append(f"{binary}:{'yes' if shutil.which(binary) else 'no'}")

    if shutil.which("security"):
        cs_rc, cs_out = probe_cmd(["security", "find-identity", "-v", "-p", "codesigning"])
        cs_match = re.search(r"(\d+)\s+valid identit", cs_out)
        cs_summary = f"{cs_match.group(1)} 个可用签名身份（已脱敏）" if (cs_rc == 0 and cs_match) else "未检出或受沙箱限制"
    else:
        cs_summary = "通用跨平台环境（无平台专属签名钥匙串）"

    dirty_count = len([ln for ln in git_status.splitlines() if ln.strip()]) if git_rc == 0 else 0
    git_line = (
        f"分支 `{git_branch}` | 未提交项 `{dirty_count}` | 最近提交 `{git_head or '无'}`"
        if git_rc == 0
        else "当前目录未初始化 Git 仓库（纯文件系统模式）"
    )
    os_desc = f"macOS {sw_ver}" if sw_rc == 0 and sw_ver else platform.platform()

    lines = [
        f"# 01-intake 环境与工程基线探针（SHIP {VERSION} L0 Preflight）",
        "",
        f"- **采集时间**：`{now()}`",
        f"- **工作根目录（脱敏）**：`{redact_home(str(workspace))}`",
        f"- **可见顶层条目（{len(visible_items)} 项）**：" + (", ".join(f"`{x}`" for x in visible_items[:12]) or "（空目录）"),
        f"- **系统与架构**：`{os_desc}` / `{platform.machine()}` / `Python {platform.python_version()}`",
        f"- **Git 工作树基线**：{git_line}",
        f"- **本机工具链可用性**：" + ", ".join(f"`{t}`" for t in tools_found),
        f"- **代码签名环境**：{cs_summary}",
        "- **写入与隔离边界**：仅允许当前 `--root` 工作目录与 `/tmp` 临时沙箱；外部兄弟目录与系统 `/Applications` 只读零触碰。",
        "- **验证命令与退出码**：`ship.py preflight` -> `exit_code=0`",
        "- **未测范围与局限**：仅执行本地静态环境零网络探测，未触发真实工程重编、UI 交互或远端连通性检查。",
    ]
    return "\n".join(lines) + "\n"


def _locate_sibling_script(filename: str) -> Path | None:
    cands = [
        SKILL_DIR.parent / "scripts" / filename,
    ]
    if len(SKILL_DIR.parents) >= 2:
        cands.append(SKILL_DIR.parents[1] / "scripts" / filename)
    return next((c for c in cands if c.is_file()), None)


def _import_ship_lock():
    p = _locate_sibling_script("ship_lock.py")
    if p is None:
        return None
    if str(p.parent) not in sys.path:
        sys.path.insert(0, str(p.parent))
    import ship_lock
    return ship_lock


def _load_effective_lock_policy(workspace: Path) -> str:
    p = _locate_sibling_script("ship_policy.py")
    if p is None:
        return "smart"
    if str(p.parent) not in sys.path:
        sys.path.insert(0, str(p.parent))
    try:
        import ship_policy
        res = ship_policy.load_policy_result(workspace)
        if res.is_ok:
            return ship_policy.get_lock_policy(res.policy)
    except Exception:
        pass
    return "smart"


# Support `ship.py [--root <dir>] lock <subcmd> ...` direct pass-through before argparse
if "lock" in sys.argv[1:]:
    lock_idx = sys.argv.index("lock")
    pre_args = sys.argv[1:lock_idx]
    post_args = sys.argv[lock_idx + 1:]
    # Only treat as subcommand if preceded by nothing or --root <val>
    root_val = "."
    valid_pre = True
    i = 0
    while i < len(pre_args):
        if pre_args[i] == "--root" and i + 1 < len(pre_args):
            root_val = pre_args[i + 1]
            i += 2
        elif pre_args[i].startswith("--root="):
            root_val = pre_args[i].split("=", 1)[1]
            i += 1
        else:
            valid_pre = False
            break
    if valid_pre:
        sl = _import_ship_lock()
        if sl is None:
            fail("缺少 ship_lock.py 模块")
        if post_args and post_args[0] in ("status", "acquire", "heartbeat", "release", "handoff", "recover"):
            if "--root" not in post_args:
                post_args = [post_args[0], "--root", str(Path(root_val).expanduser().resolve()), *post_args[1:]]
        raise SystemExit(sl.main(post_args))


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument(
    "cmd",
    choices=[
        "list", "init", "next", "prompt", "done", "reopen", "rehash",
        "status", "lesson", "usage", "report", "preflight", "handoff", "watchdog", "lock",
    ],
)
p.add_argument("args", nargs="*")
p.add_argument("--root", default=".")
p.add_argument("--mode", choices=routes, default="new")
p.add_argument("--tier", choices=["fast", "standard", "deep"], default=None)
p.add_argument(
    "--reversibility",
    choices=["reversible", "irreversible"],
    default=None,
    help="可逆性判据：reversible（git revert 可 100%% 撤回）或 irreversible（不可逆操作强制升档并触发独立盲审）",
)
p.add_argument(
    "--irreversible-ops",
    default=None,
    help="显式声明不可逆操作类别（如 schema,permission,data-delete,publish）",
)
p.add_argument("--only", choices=stages, default=None)
p.add_argument("--reason", default=None)
p.add_argument("--target", choices=["generic", "codex", "claude", "chatgpt", "antigravity"], default="generic")
p.add_argument("--out", default=None)
p.add_argument("--model", default=None)
p.add_argument("--effort", default=None)
p.add_argument("--calls", default="1")
p.add_argument("--tokens", default="?")
p.add_argument("--retries", default="0")
p.add_argument("--error-sig", dest="error_sig", default=None, help="规范化报错指纹（由 ship_log_trim.py 生成）")
p.add_argument("--log", dest="log_file", default=None, help="报错日志路径（自动提取报错指纹喂入看门狗）")
p.add_argument(
    "--retry-limit",
    dest="retry_limit",
    type=int,
    default=WATCHDOG_DEFAULT_RETRY_LIMIT,
    help="单阶段触发防空转看门狗停顿警告的累计失败重试阈值（默认 3）",
)
p.add_argument("--reset", action="store_true", help="在切换诊断策略或重开新会话后重置当前阶段看门狗告警")

a = p.parse_intermixed_args() if hasattr(p, "parse_intermixed_args") else p.parse_args()
root = Path(a.root).resolve(strict=True)
folder = root / ".ship"
state = folder / "state.json"
if folder.is_symlink() or state.is_symlink():
    fail("拒绝符号链接")


@contextlib.contextmanager
def state_flock():
    folder.mkdir(mode=0o700, exist_ok=True)
    lock_p = folder / ".state.flock"
    fd = os.open(str(lock_p), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _enforce_project_lock_for_write(workspace: Path):
    sl = _import_ship_lock()
    if sl is None:
        return
    tok = os.environ.get("SHIP_LOCK_TOKEN") or None
    owner = os.environ.get("SHIP_SESSION_ID") or None
    ep_raw = os.environ.get("SHIP_LOCK_EPOCH")
    ep = int(ep_raw) if (ep_raw and ep_raw.isdigit()) else None
    lock_policy = _load_effective_lock_policy(workspace)
    decision, reason, _ = sl.check_write_access(
        workspace,
        token=tok,
        owner_id=owner,
        fencing_epoch=ep,
        scope="*",
        lock_policy=lock_policy,
        auto_heartbeat=True,
    )
    if decision == "deny" and reason:
        fail(reason)


def save(s: dict):
    _enforce_project_lock_for_write(root)
    with state_flock():
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as f:
            json.dump(s, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, state)
        project_progress(s, folder)


def check(s: dict, skip_stage: str | None = None):
    for k, v in s["records"].items():
        if k == skip_stage:
            continue
        if "path" in v:
            f = root / v["path"]
            if not f.is_file() or f.is_symlink() or root not in f.resolve().parents or digest(f) != v["sha256"]:
                fail("证据缺失或已改变，请回退至 " + k + " 复核")


def args(n: int) -> list[str]:
    if len(a.args) != n or not all(x.strip() for x in a.args):
        fail("需要 " + str(n) + " 个非空参数，见 SKILL.md")
    return a.args


def parse_amount(x: str) -> int | None:
    if x == "?":
        return None
    if not x.isdecimal():
        fail("计量用非负整数或 ?")
    return int(x)


if a.cmd == "list":
    for k, v in stages.items():
        print(k, *v[:4])
elif a.cmd == "prompt":
    k, idea = args(2)
    if k not in stages:
        fail("未知阶段")
    warn_stage = None
    if state.is_file():
        try:
            cur_s = json.loads(state.read_text(encoding="utf-8"))
            cur_next = next((st for st in cur_s.get("route", []) if st not in cur_s.get("records", {})), None)
            if cur_next and k in cur_s.get("route", []):
                r_list = cur_s["route"]
                if r_list.index(k) > r_list.index(cur_next):
                    warn_stage = cur_next
        except Exception:
            warn_stage = None
    prompt(k, idea, warn_ahead=warn_stage)
elif a.cmd == "preflight":
    if a.args:
        fail("preflight 不接受位置参数，可选使用 --out <相对路径>")
    report_md = run_preflight(root)
    if a.out:
        out_raw = root / a.out
        out_parent = out_raw.parent.resolve()
        if out_parent != root and root not in out_parent.parents:
            fail("输出路径必须位于 --root 目录内")
        out_raw.parent.mkdir(parents=True, exist_ok=True)
        if out_raw.is_symlink() or out_raw.resolve() == state:
            fail("拒绝写入符号链接或状态账本")
        out_raw.write_text(report_md, encoding="utf-8")
        print(f"已生成环境探针基线 {out_raw.resolve().relative_to(root)} (sha256:{digest(out_raw)[:12]})")
    else:
        print(report_md, end="")
elif a.cmd == "init":
    idea, = args(1)
    rev_state, irrev_matches = evaluate_reversibility(idea, a.reversibility, a.irreversible_ops)
    irrev_codes = {c for c, _ in irrev_matches}
    irrev_labels = [lbl for _, lbl in irrev_matches]

    effective_tier = a.tier
    escalated_from: str | None = None
    require_ind_audit = rev_state == "irreversible"

    if a.only:
        if a.tier == "fast" and a.only in ("package", "seal", "publish"):
            fail(f"冲突拦截：阶段 {a.only} 属于封板/发布流程，禁止搭配 --tier fast")
        if rev_state == "irreversible":
            if effective_tier == "fast":
                escalated_from = "fast"
                effective_tier = "deep" if "external_publish" in irrev_codes else "standard"
            elif effective_tier == "standard":
                escalated_from = "standard"
                effective_tier = "deep"
            route = [a.only] if a.only == "audit" else [a.only, "audit"]
        else:
            route = [a.only]
    elif a.tier:
        conflict_msg = TIER_CONFLICTS.get((a.mode, a.tier))
        if conflict_msg:
            fail(conflict_msg)
        if rev_state == "irreversible":
            if a.tier == "fast":
                escalated_from = "fast"
                effective_tier = "deep" if "external_publish" in irrev_codes else "standard"
            elif a.tier == "standard":
                escalated_from = "standard"
                effective_tier = "deep"
        route = list(TIER_ROUTES[effective_tier][a.mode])
        if require_ind_audit and "audit" not in route:
            route.append("audit")
    else:
        if rev_state == "irreversible" and (a.reversibility == "irreversible" or a.irreversible_ops):
            escalated_from = "legacy"
            effective_tier = "deep"
            route = list(TIER_ROUTES["deep"][a.mode])
        else:
            route = list(routes[a.mode])

    _enforce_project_lock_for_write(root)
    folder.mkdir(mode=0o700, exist_ok=True)
    ts = now()
    init_state = dict(
        version=VERSION,
        idea=idea,
        mode="only" if a.only else a.mode,
        tier=effective_tier,
        reversibility=rev_state,
        irreversible_reasons=irrev_labels,
        escalated_from=escalated_from,
        require_independent_audit=require_ind_audit,
        epoch=1,
        created_at=ts,
        stage_started_at=ts,
        route=route,
        records={},
        watchdog={},
        history=[],
        lessons=[],
    )
    with state_flock():
        try:
            with state.open("x", encoding="utf-8") as f:
                json.dump(init_state, f, ensure_ascii=False, indent=2)
        except FileExistsError:
            fail("当前目录已初始化 .ship/state.json，请使用 status / next 恢复")
        project_progress(init_state, folder)
    if rev_state == "irreversible":
        reasons_txt = "、".join(irrev_labels)
        if escalated_from:
            print(
                f"[ROUTE:IRREVERSIBLE_ESCALATION] 检测到不可逆操作（{reasons_txt}），"
                f"已强制从 {escalated_from} 升档至 {effective_tier} 并绑定 12-audit 独立盲审门禁。"
            )
        else:
            print(
                f"[ROUTE:IRREVERSIBLE_AUDIT_LOCKED] 检测到不可逆操作（{reasons_txt}），"
                f"已锁定 {effective_tier or 'deep'} 档并强制绑定 12-audit 独立盲审门禁。"
            )
    prompt(route[0], idea)
else:
    if not state.exists():
        fail("请先 init")
    s = json.loads(state.read_text(encoding="utf-8"))
    route = s["route"]
    current = next((k for k in route if k not in s["records"]), None)

    if a.cmd == "reopen":
        if len(a.args) == 1 and a.reason and a.reason.strip():
            k, reason = a.args[0], a.reason.strip()
        else:
            k, reason = args(2)
        if k not in s["records"]:
            fail("只回退已记录阶段")
        ts = now()
        popped = {i: s["records"].pop(i) for i in route[route.index(k):] if i in s["records"]}
        s["history"].append([ts, reason, popped])
        s["epoch"] = int(s.get("epoch", 1)) + 1
        s["stage_started_at"] = ts
        save(s)
        prompt(k, s["idea"])

    elif a.cmd == "rehash":
        k, = args(1)
        reason = (a.reason or "").strip()
        if not reason:
            fail("rehash 必须提供非空 --reason 说明勘误/排版原因")
        if k not in s["records"]:
            fail("只能对已记录阶段执行 rehash")
        check(s, skip_stage=k)
        rec = s["records"][k]
        p_raw = root / rec["path"]
        if not p_raw.exists() or p_raw.is_symlink():
            fail("原证据文件缺失或为符号链接，请使用 reopen 重验")
        f = p_raw.resolve(strict=True)
        if root not in f.parents or f == state or not f.is_file() or not f.stat().st_size:
            fail("需要项目内独立非空证据文件")

        must_items, new_must_digest = validate_evidence_content(k, f, rec.get("summary", ""), s, root)
        old_must_digest = rec.get("must_digest")
        if old_must_digest is None:
            if must_items:
                fail(f"拒绝 rehash：阶段 {k} 缺少历史 MUST- 摘要基线，请执行 reopen {k} 进行级联重验")
        elif new_must_digest != old_must_digest:
            fail(f"拒绝 rehash：检测到阶段 {k} 的 MUST- 验收编号或核心条目内容变化，必须执行 reopen {k} 级联重验")

        new_sha = digest(f)
        old_sha = rec["sha256"]
        ts = now()
        rec["sha256"] = new_sha
        rec["must_digest"] = new_must_digest
        rec["must_ids"] = [m[0] for m in must_items]
        rec["rehashed_at"] = ts
        s["history"].append([
            ts,
            f"rehash:{k}:{reason}",
            {"stage": k, "old_sha256": old_sha, "new_sha256": new_sha, "must_digest": new_must_digest},
        ])
        save(s)
        print(f"已刷新 {k} 证据哈希（MUST- 集合未变，保留下游记录）。原因：{reason}")

    elif a.cmd == "usage":
        k, model_name, effort, calls, minutes, tokens, retries = args(7)
        if k not in stages:
            fail("未知阶段")
        if k not in route:
            fail(f"阶段非法：{k} 不在当前路由（{' -> '.join(route)}）中")
        if k not in s["records"] and k != current:
            fail(f"阶段未开启：当前处于 {current}，禁止向未来阶段 {k} 提前记账")

        c_val = parse_amount(calls)
        t_val = parse_amount(tokens)
        r_val = parse_amount(retries)
        if minutes == "auto":
            if k in s["records"] and s["records"][k].get("elapsed_sec") is not None:
                m_val = max(0, round(float(s["records"][k]["elapsed_sec"]) / 60))
            else:
                st_dt = parse_iso(s.get("stage_started_at") or s.get("created_at"))
                elapsed = (datetime.now(timezone.utc) - st_dt).total_seconds() if st_dt else 0.0
                m_val = max(0, round(elapsed / 60))
        else:
            m_val = parse_amount(minutes)

        epoch = int(s.get("epoch", 1))
        s.setdefault("usage", []).append([now(), k, model_name, effort, c_val, m_val, t_val, r_val, epoch])

        eff_sig = a.error_sig
        if not eff_sig and a.log_file:
            eff_sig = extract_sig_from_logfile(Path(a.log_file).expanduser())
        wd_alert: str | None = None
        if eff_sig or (r_val is not None and r_val > 0):
            delta = r_val if (r_val is not None and r_val > 0) else 1
            tripped, wd_entry = update_watchdog_on_failure(
                s,
                k,
                error_sig=eff_sig,
                retry_delta=delta,
                retry_limit=max(1, a.retry_limit),
                note=f"usage:{model_name}",
            )
            if tripped:
                wd_alert = format_watchdog_alert(k, str(wd_entry.get("trip_reason")))

        save(s)
        print(f"已记入本次增量（epoch={epoch}）")
        if wd_alert:
            print(wd_alert, file=sys.stderr)

    elif a.cmd == "watchdog":
        if len(a.args) > 1:
            fail("watchdog 最多接受 1 个阶段参数（省略时默认当前活跃阶段）")
        target_k = a.args[0] if a.args else current
        if not target_k:
            fail("所有阶段已完成，无活跃阶段可监控")
        if target_k not in stages:
            fail("未知阶段")
        if target_k not in route:
            fail(f"阶段非法：{target_k} 不在当前路由（{' -> '.join(route)}）中")

        epoch = int(s.get("epoch", 1))
        if a.reset:
            reason = (a.reason or "").strip()
            if not reason:
                fail("重置看门狗必须提供非空 --reason 记录新诊断策略或新会话说明")
            wd_map = s.setdefault("watchdog", {})
            old_entry = wd_map.pop(target_k, None)
            s["history"].append([now(), f"watchdog_reset:{target_k}:{reason}", old_entry or {}])
            save(s)
            print(f"[WATCHDOG:RESET] 已重置阶段 {target_k} 看门狗告警。策略变更记录：{reason}")
        else:
            eff_sig = a.error_sig
            if not eff_sig and a.log_file:
                eff_sig = extract_sig_from_logfile(Path(a.log_file).expanduser())
            tripped, wd_entry = update_watchdog_on_failure(
                s,
                target_k,
                error_sig=eff_sig,
                retry_delta=1,
                retry_limit=max(1, a.retry_limit),
                note=(a.reason or "").strip(),
            )
            save(s)
            if tripped:
                alert = format_watchdog_alert(target_k, str(wd_entry.get("trip_reason")))
                print(alert, file=sys.stderr)
                raise SystemExit(2)
            print(
                f"[WATCHDOG:RECORDED] 阶段 {target_k} 失败记录已更新："
                f"连续同指纹 {wd_entry.get('consecutive_same_sig', 0)}/{WATCHDOG_SAME_SIG_LIMIT}，"
                f"累计失败 {wd_entry.get('failure_count', 0)}/{max(1, a.retry_limit)}"
                + (f" (sig={wd_entry.get('last_sig')})" if wd_entry.get("last_sig") else "")
            )

    elif a.cmd == "report":
        rows = s.get("usage", [])
        if not rows:
            fail("未记录用量，不能视为零")
        for row in rows:
            base = ["未知" if x is None else x for x in row[:8]]
            ep = f"epoch={row[8]}" if len(row) > 8 else "epoch=1"
            print(*base, ep)
        for j, label in enumerate(["调用次数", "分钟", "token", "重试次数"], 4):
            unknown_cnt = sum(r[j] is None for r in rows)
            if unknown_cnt == len(rows):
                print(f"{label} 未知 ({unknown_cnt}/{len(rows)} 未采集)")
            else:
                known_sum = sum(r[j] or 0 for r in rows)
                print(label, known_sum, "另有未知记录", unknown_cnt)
        total_elapsed = sum(float(v.get("elapsed_sec", 0.0)) for v in s.get("records", {}).values())
        print(f"账本实测阶段累计耗时 {round(total_elapsed, 2)}s（当前轮次 epoch={s.get('epoch', 1)}）")

    elif a.cmd == "lesson":
        msg, = args(1)
        secret_hit = scan_secrets_text(msg)
        if secret_hit:
            fail(f"安全门禁拦截（RULE_SECRET_LEAK）：经验候选疑似包含明文凭据（{secret_hit}）")
        s["lessons"].append([now(), msg])
        save(s)
        print("已存项目候选，未修改通用标准")

    else:
        check(s)
        if a.cmd == "status":
            print("已记录", *s["records"], "下一步", current, "经验候选", len(s["lessons"]))
            mode_disp = s.get("mode", "legacy")
            tier_disp = s.get("tier") or "legacy-compat"
            epoch_disp = s.get("epoch", 1)
            rev_disp = s.get("reversibility") or "reversible"
            print(
                f"路由: mode={mode_disp} | tier={tier_disp} | reversibility={rev_disp} "
                f"| epoch={epoch_disp} | 进度: {len(s['records'])}/{len(route)}"
            )
            if s.get("escalated_from"):
                print(
                    f"可逆性升档: 由 {s['escalated_from']} -> {tier_disp}（原因: {'、'.join(s.get('irreversible_reasons') or ['不可逆变更'])}，强制独立盲审）"
                )
            wd_cur = (s.get("watchdog") or {}).get(current or "")
            if isinstance(wd_cur, dict) and wd_cur.get("epoch") == epoch_disp and wd_cur.get("tripped"):
                print(format_watchdog_alert(str(current), str(wd_cur.get("trip_reason"))))
            for k in route:
                if k in s["records"]:
                    rec = s["records"][k]
                    dur = f"{rec.get('elapsed_sec')}s" if rec.get("elapsed_sec") is not None else "-"
                    print(f"  - [{k}] {rec['path']} (sha256:{str(rec['sha256'])[:12]}, 耗时:{dur}) — {rec.get('summary', '')}")
            if (folder / "PROGRESS.md").is_file():
                print("进度投影: .ship/PROGRESS.md")

        elif a.cmd == "next":
            if current:
                prompt(current, s["idea"])
                done_keys = [k for k in route if k in s["records"]]
                if done_keys:
                    last_k = done_keys[-1]
                    last_rec = s["records"][last_k]
                    print(
                        f"上游证据: [{last_k}] {last_rec['path']} "
                        f"(sha256:{str(last_rec['sha256'])[:12]}) — {last_rec.get('summary', '')}"
                    )
                    if "scope" in s["records"] and last_k != "scope":
                        sc = s["records"]["scope"]
                        m_ids = ",".join(sc.get("must_ids") or []) or "已冻结"
                        print(f"冻结契约: [scope] {sc['path']} (MUST:{m_ids})")
            else:
                print("计划已记录完成，发布状态以交付回执为准")

        elif a.cmd == "handoff":
            if len(a.args) > 1:
                fail("handoff 最多接受 1 个可选阶段参数")
            target_stage = a.args[0] if a.args else current
            if not target_stage:
                fail("所有计划阶段已完成，无需生成下一阶段交接包")
            if target_stage not in stages:
                fail("未知阶段")
            pkg = render_handoff(s, target_stage, a.target, root)
            if a.out:
                out_raw = root / a.out
                out_parent = out_raw.parent.resolve()
                if out_parent != root and root not in out_parent.parents:
                    fail("输出路径必须位于 --root 目录内")
                out_raw.parent.mkdir(parents=True, exist_ok=True)
                out_raw.write_text(pkg + "\n", encoding="utf-8")
            print(pkg)

        elif a.cmd == "done":
            k, file, summary = args(3)
            if k != current:
                fail("顺序错误，当前 " + str(current))
            p_raw = root / file
            if not p_raw.exists() or p_raw.is_symlink():
                fail("需要项目内独立非空证据文件")
            f = p_raw.resolve(strict=True)
            if (
                root not in f.parents
                or f == state
                or folder in f.parents
                or not f.is_file()
                or not f.stat().st_size
            ):
                fail("需要项目内独立非空证据文件")

            must_items, must_digest = validate_evidence_content(k, f, summary, s, root)

            ts_dt = datetime.now(timezone.utc)
            ts = ts_dt.isoformat()
            prev_ts = s.get("stage_started_at")
            if not prev_ts and s["records"]:
                last_done_key = list(s["records"])[-1]
                prev_ts = s["records"][last_done_key].get("time")
            st_dt = parse_iso(prev_ts or s.get("created_at"))
            elapsed_sec = max(0.0, round((ts_dt - st_dt).total_seconds(), 2)) if st_dt else 0.0

            audit_meta = {}
            if k == "audit":
                ev_text = f.read_text(encoding="utf-8", errors="replace")
                if SELF_CHECK_AUDIT_RE.search(ev_text):
                    audit_meta = {"audit_mode": "self-check-only", "independent_audit": False}
                elif INDEPENDENT_AUDIT_RE.search(ev_text):
                    audit_meta = {"audit_mode": "independent-blind-audit", "independent_audit": True}
                else:
                    audit_meta = {"audit_mode": "unspecified", "independent_audit": False}

            epoch = int(s.get("epoch", 1))
            s["records"][k] = dict(
                path=str(f.relative_to(root)),
                sha256=digest(f),
                summary=summary,
                time=ts,
                elapsed_sec=elapsed_sec,
                epoch=epoch,
                must_digest=must_digest,
                must_ids=[m[0] for m in must_items],
                **audit_meta,
            )
            s["stage_started_at"] = ts
            if k in s.get("watchdog", {}):
                s["watchdog"][k]["tripped"] = False

            if a.model:
                eff = a.effort or stages[k][2]
                c_val = parse_amount(a.calls)
                t_val = parse_amount(a.tokens)
                r_val = parse_amount(a.retries)
                m_val = max(0, round(elapsed_sec / 60))
                s.setdefault("usage", []).append([ts, k, a.model, eff, c_val, m_val, t_val, r_val, epoch])

            save(s)
            print("已记录", k, f"（耗时 {elapsed_sec}s）。证据内容由总控负责复核。")
            print("[交接省额度] 请更新 ≤40 行 HANDOFF.md（含下阶段建议思考深度 Low/Medium/High），换阶段按需 /compact 或新开会话。")
