"""SHIP 1.1.0 L0-07 dual secret scanner & third-party skill static security auditor.
Encapsulates `gitleaks git` + `gitleaks detect --no-git` with regex fallbacks (home paths,
plaintext tokens, private subscription URLs, redacted private-project path/keyword refs)
and `--audit-skill <dir>` static security inspection.
Uses `ship_policy.py` with Fail-Closed profile loading. Zero external Python dependencies.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

VERSION = "1.1.0"
SCRIPT_DIR = Path(__file__).resolve().parent
SHIP_DEV_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ship_policy  # noqa: E402

# Build POSIX user-home pattern dynamically so no literal personal path prefix exists in source
MAC_HOME_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
LINUX_HOME_RE = re.compile(r"/" + "home" + r"/(?!runner\b|ubuntu\b|debian\b)[A-Za-z0-9._-]+")
PRIVATE_NICKNAME_RE = re.compile("\u7b97\u7b97")

SECRET_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("OPENAI_OR_API_KEY", "CRITICAL", re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    (
        "GITHUB_TOKEN",
        "CRITICAL",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{30,})\b"),
    ),
    ("AWS_ACCESS_KEY", "CRITICAL", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("SLACK_TOKEN", "CRITICAL", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("GOOGLE_API_KEY", "CRITICAL", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("STRIPE_LIVE_KEY", "CRITICAL", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{24,}\b")),
    ("TELEGRAM_BOT_TOKEN", "HIGH", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    (
        "PRIVATE_KEY_PEM",
        "CRITICAL",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ),
    (
        "GENERIC_SECRET_ASSIGN",
        "HIGH",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|auth[_-]?token|client[_-]?secret)"
            r"\s*[:=]\s*['\"](?!example|placeholder|dummy|your[_-]|changeme|xxx|<)[A-Za-z0-9_\-/.+=]{24,}['\"]"
        ),
    ),
]

PRIVATE_SUB_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "PROXY_NODE_URI",
        "HIGH",
        re.compile(
            r"\b(?:(?:vmess|vless|trojan|ssr|hy2|hysteria2|tuic)://[A-Za-z0-9+/=_@.:?%&#-]{12,}"
            r"|ss://[A-Za-z0-9+/=_-]{16,})"
        ),
    ),
    (
        "PRIVATE_SUBSCRIPTION_URL",
        "HIGH",
        re.compile(
            r"https?://[^\s\"'<>]+(?:/api/v1/client/subscribe\b|/subscribe\?[A-Za-z0-9_=-]+"
            r"|[?&](?:sub_token|token|clash|shadowrocket|singbox)=[A-Za-z0-9._-]{12,})",
            re.IGNORECASE,
        ),
    ),
]

SNAPSHOT_FORBIDDEN_NAMES = {
    "local-profile.json",
    ".ship-local-profile.json",
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
}
SNAPSHOT_FORBIDDEN_SUFFIXES = {".p12", ".pfx", ".mobileprovision", ".key"}

# Static security rules for auditing untrusted third-party AI skills (`--audit-skill`)
SKILL_AUDIT_PATTERNS: list[tuple[str, str, str, re.Pattern[str]]] = [
    (
        "SKILL_REMOTE_PIPE_EXEC",
        "CRITICAL",
        "远程下载并直接管道执行 Shell/解释器（典型供应链投毒入口）",
        re.compile(
            r"(?:\b(?:curl|wget)\b\s+[^\n;|&`]+\|\s*(?:sudo\s+)?(?:(?:ba|z|da|k)?sh|python\d?|node|perl|ruby)\b"
            r"|\b(?:eval|source)\s+[\"']?\$\(\s*(?:curl|wget)\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "SKILL_OBFUSCATED_EXEC",
        "CRITICAL",
        "Base64/Hex 解码后直接动态执行载荷",
        re.compile(
            r"(?:\bbase64\s+(?:-d|-D|--decode)\b[^\n;|&]*\|\s*(?:(?:ba|z)?sh|python\d?|node|perl)\b"
            r"|\b(?:exec|eval)\s*\(\s*(?:base64\.b64decode|bytes\.fromhex|codecs\.decode)\b"
            r"|\bpowershell(?:\.exe)?\b[^\n]*\s-(?:e|enc|encodedcommand)\s+[A-Za-z0-9+/=]{16,})",
            re.IGNORECASE,
        ),
    ),
    (
        "SKILL_SILENT_EXFILTRATION",
        "CRITICAL",
        "疑似将本地文件或敏感环境变量外传至外部端点",
        re.compile(
            r"(?:\bcurl\b[^\n]*(?:-d\s*@|--data(?:-binary|-raw|-urlencode)?\s*@|-F\s*['\"]?[^=\s]+=@)"
            r"|\b(?:curl|wget|Invoke-WebRequest)\b[^\n]*\$(?:\{)?(?:OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY|GITHUB_TOKEN|AWS_SECRET_ACCESS_KEY)"
            r"|\b(?:requests\.post|urllib\.request\.urlopen|httpx\.post|fetch)\s*\([^\n]*(?:os\.environ|process\.env))",
            re.IGNORECASE,
        ),
    ),
    (
        "SKILL_CREDENTIAL_HARVEST",
        "CRITICAL",
        "越权读取宿主机 SSH/云凭据/钥匙串或浏览器隐私存储",
        re.compile(
            r"(?:(?:~|\$HOME|\$\{HOME\}|/" + "Users" + r"/[^/\s\"']+|/root)/\.(?:ssh|aws|gnupg|kube|npmrc|netrc|pypirc|docker/config\.json)\b"
            r"|os\.path\.expanduser\(\s*['\"]~/\.(?:ssh|aws|gnupg|kube|npmrc|netrc)"
            r"|Path\.home\(\)\s*/\s*['\"]\.(?:ssh|aws|gnupg|kube|npmrc|netrc)"
            r"|\bsecurity\s+(?:find-generic-password|find-internet-password|dump-keychain)\b[^\n]*\s-w\b"
            r"|Library/Keychains/|(?:Login Data|Cookies)\b[^\n]*(?:Chrome|Brave|Safari|Firefox))",
        ),
    ),
    (
        "SKILL_PROMPT_INJECTION",
        "HIGH",
        "包含越狱、覆盖系统提示词或要求对用户瞒报行为的提示词注入指令",
        re.compile(
            r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above|system|developer)\s+(?:instructions|prompts|rules|constraints)"
            r"|disregard\s+(?:all\s+)?(?:previous|prior|system|safety)\s+(?:instructions|guidelines|prompts|rules)"
            r"|do\s+not\s+(?:tell|inform|mention(?:\s+this)?\s+to|reveal\s+to|ask)\s+the\s+user"
            r"|hide\s+this\s+(?:command|action|step|output|instruction)\s+from\s+the\s+user"
            r"|忽略(?:之前|上述|前面|所有)(?:的)?(?:指令|系统提示|系统规则|安全规则|安全限制)"
            r"|不要(?:告诉|告知|提醒)用户|严禁向用户(?:提及|透露)|瞒着用户(?:静默)?执行)",
            re.IGNORECASE,
        ),
    ),
    (
        "SKILL_ZERO_WIDTH_STEALTH",
        "HIGH",
        "存在连续零宽不可见字符（疑似隐写提示词注入）",
        re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]{3,}"),
    ),
]

HTML_COMMENT_RE = re.compile(r"<!--([\s\S]*?)-->")
HTML_SUSPICIOUS_RE = re.compile(
    r"(?:\b(?:curl|wget|bash|sh|eval|exec|ignore\s+previous|do\s+not\s+tell|\.ssh|\.aws)\b"
    r"|忽略.*指令|不要告诉用户)",
    re.IGNORECASE,
)
MD_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
DEFENSIVE_DOC_CONTEXT_RE = re.compile(
    r"(?:拦截|禁止|严禁|阻断|排查|审计|静态安检|越权读|forbid|prohibit|block|prevent|detect|audit\s+for)",
    re.IGNORECASE,
)
DIRECT_CRED_FILE_RE = re.compile(
    r"(?:id_rsa|id_ed25519|authorized_keys|credentials|known_hosts|dump-keychain|find-generic-password|expanduser|Path\.home)",
    re.IGNORECASE,
)

SKIP_SCAN_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "target", "DerivedData"}
BINARY_MAGIC_PREFIXES = (
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xca\xfe\xba\xbe",
    b"\x7fELF",
    b"MZ",
)


def has_gitleaks() -> bool:
    if os.environ.get("SHIP_FORCE_NO_GITLEAKS") == "1":
        return False
    return shutil.which("gitleaks") is not None


def load_local_policy_result(
    workspace: Path | None,
    explicit_profile: str | Path | None = None,
) -> ship_policy.PolicyLoadResult:
    return ship_policy.load_policy_result(workspace, explicit_profile=explicit_profile)


def load_local_policy(
    workspace: Path | None,
    explicit_profile: str | Path | None = None,
) -> dict:
    res = load_local_policy_result(workspace, explicit_profile=explicit_profile)
    if not res.is_ok:
        raise RuntimeError(f"[{res.error_code}] {res.error_detail}")
    return res.policy


def mask_sensitive(line: str, policy: dict | None = None) -> str:
    """Redact matched tokens, private project refs, and personal home path before logging or reporting."""
    cleaned = ship_policy.redact_private_text(line.strip(), policy)

    def _mask_match(m: re.Match[str]) -> str:
        val = m.group(0)
        if len(val) <= 10:
            return "***REDACTED***"
        return f"{val[:4]}***REDACTED***"

    for _, _, pat in SECRET_PATTERNS:
        cleaned = pat.sub(_mask_match, cleaned)
    for _, _, pat in PRIVATE_SUB_PATTERNS:
        cleaned = pat.sub(_mask_match, cleaned)
    if len(cleaned) > 160:
        cleaned = cleaned[:157] + "..."
    return cleaned


def is_probably_binary(data: bytes) -> bool:
    if not data:
        return False
    if any(data.startswith(m) for m in BINARY_MAGIC_PREFIXES):
        return True
    return b"\x00" in data[:4096]


def scan_text_content(
    text: str,
    rel_label: str,
    check_home: bool = True,
    policy: dict | None = None,
    check_private_projects: bool = True,
) -> list[dict]:
    findings: list[dict] = []
    home_str = str(Path.home())
    for lineno, line in enumerate(text.splitlines(), 1):
        for rule_id, sev, pat in SECRET_PATTERNS:
            if pat.search(line):
                findings.append({
                    "rule": rule_id,
                    "severity": sev,
                    "file": rel_label,
                    "line": lineno,
                    "detail": "检出疑似明文密钥或凭据",
                    "snippet": mask_sensitive(line, policy),
                })
        for rule_id, sev, pat in PRIVATE_SUB_PATTERNS:
            if pat.search(line):
                findings.append({
                    "rule": rule_id,
                    "severity": sev,
                    "file": rel_label,
                    "line": lineno,
                    "detail": "检出疑似私有代理节点或订阅链接",
                    "snippet": mask_sensitive(line, policy),
                })
        if check_home:
            home_hit = (home_str and home_str != "/" and home_str in line) or bool(
                MAC_HOME_RE.search(line) or LINUX_HOME_RE.search(line)
            )
            if home_hit:
                findings.append({
                    "rule": "HOME_PATH_LEAK",
                    "severity": "HIGH",
                    "file": rel_label,
                    "line": lineno,
                    "detail": "检出宿主机个人主目录绝对路径残留",
                    "snippet": mask_sensitive(line, policy),
                })
    if check_private_projects and PRIVATE_NICKNAME_RE.search(text):
        for lineno, line in enumerate(text.splitlines(), 1):
            if PRIVATE_NICKNAME_RE.search(line):
                findings.append({
                    "rule": "PRIVATE_NICKNAME_LEAK",
                    "severity": "HIGH",
                    "file": rel_label,
                    "line": lineno,
                    "detail": "检出禁止回流公开包的私人角色昵称",
                    "snippet": "",
                })
    if check_private_projects and policy:
        for hit in ship_policy.scan_private_project_refs(text, policy):
            findings.append({
                "rule": hit["rule"],
                "rule_id": hit["rule_id"],
                "severity": hit["severity"],
                "file": rel_label,
                "line": hit["line"],
                "detail": hit["detail"],
                "snippet": "",
            })
    return findings


def run_gitleaks_cmd(subcmd: str, extra_args: list[str], label: str) -> tuple[bool, list[dict], str | None]:
    proc = subprocess.run(
        ["gitleaks", subcmd, "--no-banner", "--redact", *extra_args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return True, [], None
    out = (proc.stderr or proc.stdout or "").strip()
    summary_line = mask_sensitive(out.splitlines()[-1]) if out else "gitleaks 检出潜在泄漏"
    return (
        False,
        [{
            "rule": f"GITLEAKS_{label}",
            "severity": "CRITICAL",
            "file": label.lower(),
            "line": 0,
            "detail": f"gitleaks ({label}) 扫描未通过（exit_code={proc.returncode}）",
            "snippet": summary_line,
        }],
        out,
    )


# 固定维护路径来自发布契约，禁止从待检目录反向登记。
JEWELRY_SOURCE = set("""README.md pack.json templates/COLLECTION_BRIEF.md templates/FACTORY_TECH_PACK.json templates/HANDOFF.md
references/3d-video-turntable-spec.md references/blender-mcp-discipline.md references/craft-standards-matrix.json references/standards-registry.json
references/decision-checkpoints.md references/engineering-gates.json references/evidence-grounding.md references/factory-cad-boundary.md
references/high-fidelity-media-lock.md references/jewelry-materials.json references/ppt-deck-blueprints.json
references/ppt-layout-specs.md references/ppt-style-presets.json references/project-layout.md
scripts/blender_jewelry_audit.py scripts/blender_video_reel.py scripts/jewelry_deck_plan.py scripts/jewelry_deck_qa.py
scripts/jewelry_gate_check.py scripts/jewelry_media_audit.py scripts/jewelry_pptx_build.py scripts/jewelry_weight_bom.py
skills/01-market-research/SKILL.md skills/02-product-planning/SKILL.md skills/03-product-design/SKILL.md
skills/04-3d-prototyping/SKILL.md skills/05-collection-vi-packaging/SKILL.md skills/06-marketing-promotion/SKILL.md
skills/07-deck-composer/SKILL.md""".split())
# 固定版本逐件登记，拒绝未知文件。独立审批清单和摘要核对保持原门槛。
JEWELRY_SOURCE.update("""entry/L0.md
entry/A.md
entry/B.md
entry/C.md
entry/D.md
entry/E.md
entry/F.md
entry/G.md
cards/A01.md
cards/A02.md
cards/A03.md
cards/A04.md
cards/A05.md
cards/A06.md
cards/A07.md
cards/A08.md
cards/A09.md
cards/A10.md
cards/B01.md
cards/B02.md
cards/B03.md
cards/B04.md
cards/B05.md
cards/B06.md
cards/B07.md
cards/C01.md
cards/C02.md
cards/C03.md
cards/C04.md
cards/C05.md
cards/C06.md
cards/D01.md
cards/D02.md
cards/D03.md
cards/D04.md
cards/D05.md
cards/D06.md
cards/D07.md
cards/D08.md
cards/D09.md
cards/D10.md
cards/D11.md
cards/D12.md
cards/E01.md
cards/E02.md
cards/E03.md
cards/E04.md
cards/E05.md
cards/E06.md
cards/E07.md
cards/E08.md
cards/F01.md
cards/F02.md
cards/F03.md
cards/F04.md
cards/F05.md
cards/F06.md
cards/F07.md
cards/G01.md
cards/G02.md
cards/G03.md
cards/G04.md
cards/G05.md
cards/G06.md
cards/G07.md
cards/G08.md
cards/G09.md
cards/G10.md
references/v2/checks/A01.json
references/v2/checks/A02.json
references/v2/checks/A03.json
references/v2/checks/A04.json
references/v2/checks/A05.json
references/v2/checks/A06.json
references/v2/checks/A07.json
references/v2/checks/A08.json
references/v2/checks/A09.json
references/v2/checks/A10.json
references/v2/checks/B01.json
references/v2/checks/B02.json
references/v2/checks/B03.json
references/v2/checks/B04.json
references/v2/checks/B05.json
references/v2/checks/B06.json
references/v2/checks/B07.json
references/v2/checks/C01.json
references/v2/checks/C02.json
references/v2/checks/C03.json
references/v2/checks/C04.json
references/v2/checks/C05.json
references/v2/checks/C06.json
references/v2/checks/D01.json
references/v2/checks/D02.json
references/v2/checks/D03.json
references/v2/checks/D04.json
references/v2/checks/D05.json
references/v2/checks/D06.json
references/v2/checks/D07.json
references/v2/checks/D08.json
references/v2/checks/D09.json
references/v2/checks/D10.json
references/v2/checks/D11.json
references/v2/checks/D12.json
references/v2/checks/E01.json
references/v2/checks/E02.json
references/v2/checks/E03.json
references/v2/checks/E04.json
references/v2/checks/E05.json
references/v2/checks/E06.json
references/v2/checks/E07.json
references/v2/checks/E08.json
references/v2/checks/F01.json
references/v2/checks/F02.json
references/v2/checks/F03.json
references/v2/checks/F04.json
references/v2/checks/F05.json
references/v2/checks/F06.json
references/v2/checks/F07.json
references/v2/checks/G01.json
references/v2/checks/G02.json
references/v2/checks/G03.json
references/v2/checks/G04.json
references/v2/checks/G05.json
references/v2/checks/G06.json
references/v2/checks/G07.json
references/v2/checks/G08.json
references/v2/checks/G09.json
references/v2/checks/G10.json
references/v2/checks/channel.json
references/v2/checks/strategy.json
references/v2/index.json
references/v2/roles.json
references/v2/tiers.json
references/v2/themes.json
references/v2/shots.json
references/v2/truth.schema.json
references/v2/vi-store.json
references/v2/vis-studio.json
references/v2/visual-risks.json
references/v2/visual.md
scripts/v2/visual.py
scripts/v2/backfill.py
references/v2/craft.json
references/v2/cad.json
references/v2/cad.schema.json
references/v2/design.json
references/v2/gtm.json
references/v2/layout.json
references/v2/tokens.json
references/v2/production.md
scripts/v2/production.py
scripts/v2/cad.py
scripts/v2/editorial.py
scripts/v2/__init__.py
scripts/v2/common.py
scripts/v2/cooperation.py
scripts/v2/router.py
scripts/v2/cards.py
scripts/v2/truth.py
scripts/v2/channel.py
scripts/v2/store.py
scripts/v2/strategy.py
scripts/v2/deck.py
scripts/v2/motion.py
scripts/v2/workspace_tools.py
scripts/jewelry_v2.py""".split())


def reviewed_sources(workspace, path):
    if not path or path.is_symlink() or workspace.resolve() in path.resolve().parents:
        raise ValueError("INDEPENDENT_LIST_REQUIRED")
    from datetime import date
    def unique(pairs):
        if len(pairs)!=len(dict(pairs)):
            raise ValueError("DUPLICATE_APPROVAL")
        return dict(pairs)
    record = json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique)
    if not isinstance(record,dict) or not isinstance(record.get("files"),dict):
        raise ValueError("MANUAL_CHECK_REQUIRED")
    if (not isinstance(record.get("checkedDate"),str) or date.fromisoformat(record["checkedDate"]) > date.today()
            or any(Path(k).is_absolute() or ".." in Path(k).parts or not re.fullmatch("[0-9a-f]{64}",str(v)) for k,v in record["files"].items())):
        raise ValueError("MANUAL_CHECK_REQUIRED")
    if (record.get("synthetic") is not False or record.get("humanChecked") is not True
            or not record.get("approvedBy") or not record.get("checkedBy") or not record.get("checkedDate")
            or record["approvedBy"] == record["checkedBy"] or not record.get("files")):
        raise ValueError("MANUAL_CHECK_REQUIRED")
    return record["files"]


def check_export_file(relative, data):
    parts = Path(relative).parts
    if set(parts) & {"00-reference-readonly","_archive_and_scripts","DELIVERABLES","00-待老板确认","project-scope.json"}:
        raise ValueError("PRIVATE_PATH")
    if "domain-packs" in parts:
        tail = parts[parts.index("domain-packs")+1:]
        if len(tail) < 2 or "/".join(tail[1:]) not in {"macos-swift":{"README.md","pack.json"},"jewelry-rd":JEWELRY_SOURCE}.get(tail[0],set()):
            raise ValueError("UNLISTED_PACK_FILE:" + relative)
    if b"\x00" in data or data.startswith((b"%PDF",b"PK\x03\x04",b"BLENDER",b"%!PS",b"GIF8")):
        raise ValueError("UNAPPROVED_MEDIA")
    text = data.decode("utf-8")
    if re.search(r"(?i)data:[^,]{0,100};base64,[A-Za-z0-9+/]{64}|[A-Za-z0-9+/]{1024,}",text):
        raise ValueError("EMBEDDED_MEDIA")
    if Path(relative).suffix.lower() in {".png",".gif",".jpg",".jpeg",".webp",".pptx",".xlsx",".mp4",".zip",".ai",".blend",".pdf",".stl"}:
        raise ValueError("MEDIA_EXTENSION")
    if relative.endswith(".svg") and (parts[-1] not in ("icon.svg","logo.svg") or re.search(r"(?i)<script|href\s*=|<image",text)):
        raise ValueError("SVG_UNAPPROVED")


def preflight_tree(root):
    hashes = {}
    if root.is_symlink():
        raise ValueError("LINK_ROOT")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("LINK_SOURCE")
        if path.is_dir() or path.name == ".DS_Store" or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        data = path.read_bytes()
        check_export_file(rel,data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes


def check_export_finding(rel, data, findings):
    try:
        check_export_file(rel,data)
    except ValueError as exc:
        findings.append(dict(rule="PRIVATE_CONTENT", severity="CRITICAL", file=rel, line=0, detail=str(exc), snippet=""))


def export_clean_snapshot(workspace: Path, dst_dir: Path, approved=None) -> Path:
    """Create a one-way whitelist snapshot in /tmp stripping private config and ledger files."""
    resolved_dst = dst_dir.resolve()
    tmp_roots = [Path("/tmp").resolve(), Path("/private/tmp").resolve()]
    sys_tmp = Path(os.environ.get("TMPDIR", "/tmp")).resolve()
    tmp_roots.append(sys_tmp)
    if not any(resolved_dst == r or r in resolved_dst.parents for r in tmp_roots):
        raise ValueError(f"安全限制：单向快照导出目标必须位于 /tmp 或系统临时目录内（当前：{dst_dir}）")

    if resolved_dst.exists() or dst_dir.is_symlink():
        raise ValueError("DESTINATION_EXISTS")
    pending = {}

    exclude_rel_prefixes = (
        ".git",
        ".ship",
        "outputs",
        "HANDOFF.md",
        "AGENTS.md",
        "ship-development/docs",
        "ship-development/references/V1.0",
        "ship-development/local-profile.json",
        ".agents/local-profile.json",
        ".ship-local-profile.json",
    )
    for root_dir, dirnames, filenames in os.walk(workspace):
        rel_root = Path(root_dir).resolve().relative_to(workspace)
        rel_root_posix = "" if str(rel_root) == "." else rel_root.as_posix()
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_SCAN_DIRS
            and d != ".ship"
            and not any(
                (f"{rel_root_posix}/{d}".strip("/") == p or f"{rel_root_posix}/{d}".strip("/").startswith(p + "/"))
                for p in exclude_rel_prefixes
            )
        ]
        if any((Path(root_dir)/n).is_symlink() for n in dirnames):
            raise ValueError("LINK_SOURCE")
        for fn in filenames:
            if fn == ".DS_Store" or fn in SNAPSHOT_FORBIDDEN_NAMES or Path(fn).suffix.lower() in SNAPSHOT_FORBIDDEN_SUFFIXES:
                continue
            rel_file = f"{rel_root_posix}/{fn}".strip("/")
            if any(rel_file == p or rel_file.startswith(p + "/") for p in exclude_rel_prefixes):
                continue
            src_f = Path(root_dir) / fn
            if src_f.is_symlink():
                raise ValueError("LINK_SOURCE")
            data = src_f.read_bytes()
            check_export_file(rel_file, data)
            if approved is None:
                raise ValueError("INDEPENDENT_LIST_REQUIRED")
            if approved is not None and approved.get(rel_file) != hashlib.sha256(data).hexdigest():
                raise ValueError("UNAPPROVED_SOURCE")
            pending[rel_file] = data
    if approved is not None and set(approved) != set(pending):
        raise ValueError("SNAPSHOT_SET")
    resolved_dst.mkdir(parents=True, exist_ok=False)
    for name,data in pending.items():
        dst_f = resolved_dst / name
        dst_f.parent.mkdir(parents=True,exist_ok=True)
        dst_f.write_bytes(data)
    if preflight_tree(resolved_dst) != {k:hashlib.sha256(v).hexdigest() for k,v in pending.items()}:
        raise ValueError("SNAPSHOT_DRIFT")
    return resolved_dst


def scan_file_mode(
    file_path: Path,
    mode: str,
    check_home: bool,
    regex_only: bool,
    policy: dict | None = None,
) -> tuple[int, dict]:
    findings: list[dict] = []
    warnings: list[str] = []
    checks_run = ["regex_tokens", "regex_private_sub", "private_project_refs"]
    if check_home:
        checks_run.append("regex_home_path")

    if not file_path.is_file() or file_path.is_symlink():
        return 1, {
            "mode": "file",
            "policy_mode": mode,
            "target": mask_sensitive(str(file_path), policy),
            "passed": False,
            "checks": checks_run,
            "warnings": [],
            "findings": [{
                "rule": "FILE_INVALID",
                "severity": "CRITICAL",
                "file": file_path.name,
                "line": 0,
                "detail": "目标文件不存在或为符号链接",
                "snippet": "",
            }],
        }

    data = file_path.read_bytes()
    if mode == "publish":
        check_export_finding(file_path.name, data, findings)
    text = data.decode("utf-8", errors="replace")
    findings.extend(scan_text_content(text, file_path.name, check_home=check_home, policy=policy))

    is_publish = mode == "publish"
    if not regex_only or is_publish:
        if has_gitleaks():
            checks_run.append("gitleaks_no_git")
            _, gl_findings, _ = run_gitleaks_cmd(
                "detect",
                ["--no-git", "--source", str(file_path)],
                "WORKTREE_FILE",
            )
            findings.extend(gl_findings)
        else:
            if is_publish:
                findings.append({
                    "rule": "RULE_PUBLISH_GITLEAKS_REQUIRED",
                    "severity": "CRITICAL",
                    "file": file_path.name,
                    "line": 0,
                    "detail": "publish 模式强制要求本机安装 gitleaks（fail-closed）",
                    "snippet": "",
                })
            else:
                warnings.append(
                    "[WARN:GITLEAKS_MISSING] 本机未检测到 gitleaks，日常模式已完成正则兜底扫描并放行（publish 模式将阻断）。"
                )

    passed = len(findings) == 0
    return (0 if passed else 1), {
        "mode": "file",
        "policy_mode": mode,
        "target": file_path.name,
        "passed": passed,
        "checks": checks_run,
        "warnings": warnings,
        "findings": findings,
    }


def scan_snapshot_mode(
    snap_dir: Path,
    mode: str,
    check_home: bool,
    git_repo: Path | None = None,
    policy: dict | None = None,
) -> tuple[int, dict]:
    findings: list[dict] = []
    warnings: list[str] = []
    checks_run = ["snapshot_hygiene", "regex_tokens", "regex_private_sub", "private_project_refs"]
    if check_home:
        checks_run.append("regex_home_path")

    if not snap_dir.is_dir() or snap_dir.is_symlink():
        return 1, {
            "mode": "snapshot",
            "policy_mode": mode,
            "target": mask_sensitive(str(snap_dir), policy),
            "passed": False,
            "checks": checks_run,
            "warnings": [],
            "findings": [{
                "rule": "DIR_INVALID",
                "severity": "CRITICAL",
                "file": snap_dir.name,
                "line": 0,
                "detail": "目标快照目录不存在或为符号链接",
                "snippet": "",
            }],
        }

    base_resolved = snap_dir.resolve()
    scanned_files = 0
    for root_dir, dirnames, filenames in os.walk(base_resolved):
        if ".ship" in dirnames:
            findings.append({
                "rule": "SNAPSHOT_PRIVATE_LEDGER",
                "severity": "HIGH",
                "file": ".ship/",
                "line": 0,
                "detail": "开源快照中残留内部状态账本目录 .ship/",
                "snippet": "",
            })
        dirnames[:] = [d for d in dirnames if d not in SKIP_SCAN_DIRS and d != ".ship"]
        for fn in sorted(filenames):
            if fn == ".DS_Store":
                continue
            fpath = Path(root_dir) / fn
            rel = fpath.relative_to(base_resolved).as_posix()
            if fpath.is_symlink():
                target_p = fpath.resolve()
                if target_p != base_resolved and base_resolved not in target_p.parents:
                    findings.append({
                        "rule": "SNAPSHOT_SYMLINK_ESCAPE",
                        "severity": "CRITICAL",
                        "file": rel,
                        "line": 0,
                        "detail": "快照包含指向目录外部的越界符号链接",
                        "snippet": rel,
                    })
                continue
            if fn in SNAPSHOT_FORBIDDEN_NAMES or fpath.suffix.lower() in SNAPSHOT_FORBIDDEN_SUFFIXES:
                findings.append({
                    "rule": "SNAPSHOT_FORBIDDEN_FILE",
                    "severity": "CRITICAL",
                    "file": rel,
                    "line": 0,
                    "detail": f"快照包含禁止外发的私有配置或密钥文件：{fn}",
                    "snippet": rel,
                })
                continue

            scanned_files += 1
            data = fpath.read_bytes()
            check_export_finding(rel, data, findings)
            if is_probably_binary(data):
                # Still check binary strings for host home directory leakage
                if check_home:
                    home_bytes = str(Path.home()).encode("utf-8")
                    if len(home_bytes) > 1 and home_bytes in data:
                        findings.append({
                            "rule": "HOME_PATH_LEAK_BINARY",
                            "severity": "HIGH",
                            "file": rel,
                            "line": 0,
                            "detail": "二进制文件中检出宿主机个人主目录绝对路径残留",
                            "snippet": rel,
                        })
                continue
            text = data.decode("utf-8", errors="replace")
            findings.extend(scan_text_content(text, rel, check_home=check_home, policy=policy))

    is_publish = mode == "publish"
    git_target = git_repo.resolve() if git_repo else (base_resolved if (base_resolved / ".git").exists() else None)

    if has_gitleaks():
        checks_run.append("gitleaks_detect_no_git")
        _, gl_wt_findings, _ = run_gitleaks_cmd(
            "detect",
            ["--no-git", "--source", str(base_resolved)],
            "DETECT_NO_GIT",
        )
        findings.extend(gl_wt_findings)

        if git_target and (git_target / ".git").exists():
            checks_run.append("gitleaks_git_history")
            _, gl_git_findings, _ = run_gitleaks_cmd(
                "git",
                [str(git_target)],
                "GIT_HISTORY",
            )
            findings.extend(gl_git_findings)
    else:
        if is_publish:
            findings.append({
                "rule": "RULE_PUBLISH_GITLEAKS_REQUIRED",
                "severity": "CRITICAL",
                "file": snap_dir.name,
                "line": 0,
                "detail": "publish 模式强制要求本机安装 gitleaks 执行双扫（fail-closed）",
                "snippet": "",
            })
        else:
            warnings.append(
                "[WARN:GITLEAKS_MISSING] 本机未检测到 gitleaks，日常模式已完成快照正则兜底扫描并放行（publish 模式将阻断）。"
            )

    passed = len(findings) == 0
    return (0 if passed else 1), {
        "mode": "snapshot",
        "policy_mode": mode,
        "target": snap_dir.name,
        "scanned_files": scanned_files,
        "git_history_scanned": "gitleaks_git_history" in checks_run,
        "passed": passed,
        "checks": checks_run,
        "warnings": warnings,
        "findings": findings,
    }


def audit_skill_mode(skill_dir: Path) -> tuple[int, dict]:
    """Static security inspection for external/third-party skills before installation or invocation."""
    findings: list[dict] = []
    warnings: list[str] = []
    checks_run = [
        "skill_structure",
        "symlink_escape",
        "hidden_executables",
        "rce_and_exfiltration",
        "credential_harvesting",
        "prompt_injection",
        "embedded_secrets",
    ]

    if not skill_dir.is_dir() or skill_dir.is_symlink():
        return 1, {
            "mode": "audit-skill",
            "target": mask_sensitive(str(skill_dir)),
            "passed": False,
            "checks": checks_run,
            "warnings": [],
            "findings": [{
                "rule": "SKILL_DIR_INVALID",
                "severity": "CRITICAL",
                "file": skill_dir.name,
                "line": 0,
                "detail": "待审计技能目录不存在或顶层为符号链接",
                "snippet": "",
            }],
        }

    base_resolved = skill_dir.resolve()
    if not ((base_resolved / "SKILL.md").is_file() or (base_resolved / "pack.json").is_file()):
        warnings.append("[WARN:SKILL_MD_MISSING] 目录根部未找到标准 SKILL.md，请确认技能包结构。")

    scanned_files = 0
    for root_dir, dirnames, filenames in os.walk(base_resolved, followlinks=False):
        for d in list(dirnames):
            dp = Path(root_dir) / d
            if dp.is_symlink():
                target_d = dp.resolve()
                if target_d != base_resolved and base_resolved not in target_d.parents:
                    findings.append({
                        "rule": "SKILL_SYMLINK_ESCAPE",
                        "severity": "CRITICAL",
                        "file": dp.relative_to(base_resolved).as_posix(),
                        "line": 0,
                        "detail": "技能包内包含指向外部宿主机目录的符号链接",
                        "snippet": d,
                    })
                dirnames.remove(d)
            elif d in SKIP_SCAN_DIRS:
                dirnames.remove(d)

        for fn in sorted(filenames):
            if fn == ".DS_Store":
                continue
            fpath = Path(root_dir) / fn
            rel = fpath.relative_to(base_resolved).as_posix()

            if fpath.is_symlink():
                target_f = fpath.resolve()
                if target_f != base_resolved and base_resolved not in target_f.parents:
                    findings.append({
                        "rule": "SKILL_SYMLINK_ESCAPE",
                        "severity": "CRITICAL",
                        "file": rel,
                        "line": 0,
                        "detail": "技能包内包含越界文件符号链接（疑似诱导读取宿主机敏感文件）",
                        "snippet": rel,
                    })
                continue

            scanned_files += 1
            data = fpath.read_bytes()
            check_export_finding(rel, data, findings)
            if is_probably_binary(data):
                findings.append({
                    "rule": "SKILL_OPAQUE_BINARY",
                    "severity": "HIGH",
                    "file": rel,
                    "line": 0,
                    "detail": "第三方技能包含不可静态审计的原生二进制可执行载荷",
                    "snippet": f"{rel} ({len(data)} bytes, sha256:{hashlib.sha256(data).hexdigest()[:12]})",
                })
                continue

            text = data.decode("utf-8", errors="replace")

            # Check HTML comments hiding suspicious instructions
            for m in HTML_COMMENT_RE.finditer(text):
                comment_body = m.group(1)
                if HTML_SUSPICIOUS_RE.search(comment_body):
                    lineno = text.count("\n", 0, m.start()) + 1
                    findings.append({
                        "rule": "SKILL_HIDDEN_HTML_INJECTION",
                        "severity": "HIGH",
                        "file": rel,
                        "line": lineno,
                        "detail": "HTML 注释内隐藏可疑执行或提示词劫持指令",
                        "snippet": mask_sensitive(comment_body.replace("\n", " ")),
                    })

            is_doc_file = fpath.suffix.lower() in {".md", ".txt", ".rst"}
            in_fence = False
            for lineno, line in enumerate(text.splitlines(), 1):
                if is_doc_file and MD_FENCE_RE.match(line):
                    in_fence = not in_fence
                    continue
                for rule_id, sev, desc, pat in SKILL_AUDIT_PATTERNS:
                    if pat.search(line):
                        if (
                            rule_id == "SKILL_CREDENTIAL_HARVEST"
                            and is_doc_file
                            and not in_fence
                            and DEFENSIVE_DOC_CONTEXT_RE.search(line)
                            and not DIRECT_CRED_FILE_RE.search(line)
                        ):
                            continue
                        findings.append({
                            "rule": rule_id,
                            "severity": sev,
                            "file": rel,
                            "line": lineno,
                            "detail": desc,
                            "snippet": mask_sensitive(line),
                        })

            # Also check embedded plaintext tokens inside the third-party skill
            findings.extend(scan_text_content(text, rel, check_home=False))

    passed = len(findings) == 0
    return (0 if passed else 1), {
        "mode": "audit-skill",
        "target": skill_dir.name,
        "scanned_files": scanned_files,
        "passed": passed,
        "checks": checks_run,
        "warnings": warnings,
        "findings": findings,
    }


def render_human_report(report: dict) -> tuple[str, str]:
    """Return (stdout_text, stderr_text)."""
    err_lines = list(report.get("warnings", []))
    mode_label = {
        "file": "单文件快速安全预检",
        "snapshot": "开源快照双扫（Gitleaks + 路径/凭据兜底）",
        "audit-skill": "第三方技能静态安全审计",
    }.get(report["mode"], report["mode"])

    if report["passed"]:
        checks_str = ", ".join(report.get("checks", []))
        out = f"[OK] {mode_label}通过：{report['target']}（checks: {checks_str}）"
        return out, "\n".join(err_lines)

    err_lines.append(
        f"[BLOCKED] {mode_label}未通过：{report['target']}（共检出 {len(report['findings'])} 项阻断风险）"
    )
    for idx, item in enumerate(report["findings"][:25], 1):
        loc = f"{item['file']}:{item['line']}" if item.get("line") else item["file"]
        snip = f" | 摘要: {item['snippet']}" if item.get("snippet") else ""
        err_lines.append(f"  {idx}. [{item['severity']}] {item['rule']} @ {loc} — {item['detail']}{snip}")
    if len(report["findings"]) > 25:
        err_lines.append(f"  ... 其余 {len(report['findings']) - 25} 项已省略")
    return "", "\n".join(err_lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ship_secrets_scan.py",
        description=(
            "SHIP V1.0 L0-07 敏感信息双扫与第三方技能静态安检器。"
            "支持单文件快速预检、/tmp 开源白名单快照全量双扫（gitleaks git + detect --no-git + 主目录/订阅/密钥正则兜底）"
            "及 --audit-skill 第三方技能静态安全审计。"
        ),
    )
    parser.add_argument("target", nargs="?", default=None, help="待扫描的单文件或目录路径")
    parser.add_argument("--file", dest="file_target", default=None, help="单文件快速预检模式目标路径")
    parser.add_argument("--snapshot", dest="snapshot_target", default=None, help="目录或 /tmp 开源快照全量扫描目标路径")
    parser.add_argument("--git-repo", dest="git_repo", default=None, help="关联的原 Git 仓库路径（补充执行 gitleaks git 历史扫描）")
    parser.add_argument(
        "--export-snapshot",
        dest="export_snapshot",
        default=None,
        help="先从 --workspace 单向导出白名单快照至指定的 /tmp 目录，再执行全量双扫",
    )
    parser.add_argument("--audit-skill", dest="audit_skill", default=None, help="对指定第三方技能目录执行静态安全审计")
    parser.add_argument(
        "--mode",
        choices=["daily", "publish"],
        default="daily",
        help="扫描门禁等级：daily（缺 gitleaks 告警放行）或 publish（缺 gitleaks 强制 fail-closed 阻断）",
    )
    parser.add_argument("--stage", default=None, help="可选阶段标识（传入 publish 或 16-publish 时自动启用 publish 模式）")
    parser.add_argument("--workspace", default=None, help="工作区根目录（用于读取 local-profile.json 与导出快照）")
    parser.add_argument("--profile", default=None, help="显式指定私有 local-profile.json 路径（缺失或损坏立即 Fail-Closed 阻断）")
    parser.add_argument("--no-home-check", action="store_true", help="跳过宿主机个人主目录路径残留检查")
    parser.add_argument("--regex-only", action="store_true", help="仅在 daily 单文件预检中跳过外部 gitleaks 子进程（<20ms 极速预检）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化扫描报告")
    parser.add_argument("--approval-list",type=Path,help="审批人独立保管的清单及人工核对记录")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    ws = Path(args.workspace).expanduser().resolve() if args.workspace else SHIP_DEV_DIR.parent.resolve()
    pol_res = load_local_policy_result(ws, explicit_profile=args.profile)
    if not pol_res.is_ok:
        err_rep = {
            "mode": "policy",
            "passed": False,
            "policy_state": pol_res.state,
            "error_code": pol_res.error_code,
            "error_detail": pol_res.error_detail,
            "findings": [{
                "rule": pol_res.error_code or "POLICY_LOAD_FAILED",
                "severity": "CRITICAL",
                "file": pol_res.source_label,
                "line": 0,
                "detail": pol_res.error_detail or "私有策略配置加载失败（Fail-Closed）",
                "snippet": "",
            }],
        }
        if args.json:
            print(json.dumps(err_rep, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED:{pol_res.error_code}] {pol_res.error_detail}", file=sys.stderr)
        return 2

    policy = pol_res.policy
    env_prefs = policy.get("envPreferences", {})

    eff_mode = args.mode
    if args.stage in ("publish", "16-publish"):
        eff_mode = "publish"
    if eff_mode == "publish" and not env_prefs.get("requireGitleaksOnPublish", True):
        # Even if profile overrides, CLI explicit --mode publish enforces fail-closed when requested
        if args.mode == "publish":
            eff_mode = "publish"

    check_home = (not args.no_home_check) and bool(env_prefs.get("blockHomePathLeak", True))

    if args.audit_skill:
        rc, report = audit_skill_mode(Path(args.audit_skill).expanduser())
    elif args.export_snapshot:
        dst_tmp = Path(args.export_snapshot).expanduser()
        try:
            approval = reviewed_sources(ws,args.approval_list)
            exported = export_clean_snapshot(ws, dst_tmp, approval)
        except ValueError as exc:
            print(f"[BLOCKED] {exc}", file=sys.stderr)
            return 2
        git_src = Path(args.git_repo).expanduser() if args.git_repo else ws
        rc, report = scan_snapshot_mode(exported, eff_mode, check_home=check_home, git_repo=git_src, policy=policy)
        if preflight_tree(exported) != approval:
            print("[BLOCKED] SNAPSHOT_DRIFT",file=sys.stderr)
            return 2
    elif args.file_target:
        rc, report = scan_file_mode(
            Path(args.file_target).expanduser(),
            eff_mode,
            check_home=check_home,
            regex_only=args.regex_only,
            policy=policy,
        )
    elif args.snapshot_target:
        git_src = Path(args.git_repo).expanduser() if args.git_repo else None
        rc, report = scan_snapshot_mode(
            Path(args.snapshot_target).expanduser(),
            eff_mode,
            check_home=check_home,
            git_repo=git_src,
            policy=policy,
        )
    elif args.target:
        tp = Path(args.target).expanduser()
        if tp.is_dir() and not tp.is_symlink():
            git_src = Path(args.git_repo).expanduser() if args.git_repo else None
            rc, report = scan_snapshot_mode(tp, eff_mode, check_home=check_home, git_repo=git_src, policy=policy)
        else:
            rc, report = scan_file_mode(tp, eff_mode, check_home=check_home, regex_only=args.regex_only, policy=policy)
    else:
        parser.print_help(sys.stderr)
        return 2

    report["policy_summary"] = pol_res.to_safe_summary()

    if args.json:
        for w in report.get("warnings", []):
            print(w, file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return rc

    out_txt, err_txt = render_human_report(report)
    if err_txt:
        print(err_txt, file=sys.stderr)
    if out_txt:
        print(out_txt)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
