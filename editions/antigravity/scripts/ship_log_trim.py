"""SHIP V1.0  L0-08 build/test long log trimmer & normalized error signature generator.
Parses xcodebuild, swift test, cargo, pytest, and vitest outputs; writes full raw log to /tmp;
emits strictly < 120 lines (first substantive error block + 25 lines before/after + warning summary)
along with a deterministic `Error-Signature` for the SHIP Waste Detector watchdog.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
MAX_TOTAL_LINES = 119  # Strictly < 120 lines
DEFAULT_CONTEXT_LINES = 25

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
MAC_HOME_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
LINUX_HOME_RE = re.compile(r"/" + "home" + r"/(?!runner\b|ubuntu\b|debian\b)[A-Za-z0-9._-]+")

FALSE_POSITIVE_ERR_RE = re.compile(
    r"(?:\b0\s+(?:errors?|failures?|failed)\b"
    r"|\berrors?\s*[:=]\s*(?:0|none|false|nil)\b"
    r"|\.\.\.\s*ok\s*$"
    r"|\bPASSED\b)",
    re.IGNORECASE,
)

TOOL_ERROR_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "xcodebuild": [
        re.compile(r":\d+(?::\d+)?:\s*(?:fatal\s+)?error:\s+\S+"),
        re.compile(r"^(?:clang|swiftc|ld|xcodebuild|libtool):\s*(?:fatal\s+)?error:\s+\S+", re.IGNORECASE),
        re.compile(r"^Undefined symbols for architecture\b"),
        re.compile(r"^Test Case\s+'[^']+'\s+failed\b"),
        re.compile(r"^\s*[✘✖✕]\s+Test\b.*\bfailed\b"),
    ],
    "swift": [
        re.compile(r":\d+(?::\d+)?:\s*(?:fatal\s+)?error:\s+\S+"),
        re.compile(r"^error:\s+(?!build stopped|terminated)\S+", re.IGNORECASE),
        re.compile(r"^Test Case\s+'[^']+'\s+failed\b"),
        re.compile(r"^\s*[✘✖✕]\s+Test\b.*\bfailed\b"),
        re.compile(r"Fatal error:\s+\S+"),
    ],
    "cargo": [
        re.compile(r"^error(?:\[E\d+\])?:\s+(?!aborting due to|could not compile)\S+"),
        re.compile(r"^thread\s+'[^']+'\s+panicked at\b"),
        re.compile(r"^error:\s+could not compile\b"),
    ],
    "pytest": [
        re.compile(r"^E\s+\S+"),
        re.compile(r"^ERROR\s+collecting\s+\S+"),
        re.compile(r"^(?:SyntaxError|ImportError|ModuleNotFoundError|IndentationError):\s+\S+"),
        re.compile(r"^FAILED\s+\S+"),
    ],
    "vitest": [
        re.compile(r"^\s*(?:FAIL|⎯+\s*Failed)\s+\S+"),
        re.compile(r"\berror\s+TS\d+:\s+\S+"),
        re.compile(r"^\s*(?:AssertionError|TypeError|ReferenceError|SyntaxError|RangeError|Error):\s+\S+"),
    ],
    "generic": [
        re.compile(r":\d+(?::\d+)?:\s*(?:fatal\s+)?error:\s+\S+", re.IGNORECASE),
        re.compile(r"^error(?:\[[A-Z0-9_-]+\])?:\s+\S+", re.IGNORECASE),
        re.compile(r"^E\s+\S+"),
        re.compile(
            r"\b(?:AssertionError|TypeError|ValueError|RuntimeError|SyntaxError|ImportError|panic|fatal error):\s+\S+",
            re.IGNORECASE,
        ),
        re.compile(r"^\*\*\s*(?:BUILD|TEST|ARCHIVE)\s+FAILED\s*\*\*"),
    ],
}

WARNING_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r":\d+(?::\d+)?:\s*warning:\s+(.+)", re.IGNORECASE),
    re.compile(r"^warning(?:\[[^\]]+\])?:\s+(.+)", re.IGNORECASE),
    re.compile(r"\b([A-Z][A-Za-z0-9_]*Warning:\s+.+)"),
    re.compile(r"^\s*WARN(?:\s+|\s*[:|-]\s*)(.+)"),
]

WARNING_IGNORE_RE = re.compile(
    r"(?:\b\d+\s+warnings?\s+generated\b|^warning:\s+`[^`]+`\s+\([^)]+\)\s+generated\s+\d+\s+warning)",
    re.IGNORECASE,
)


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def redact_home(text: str) -> str:
    home = str(Path.home())
    out = text
    if home and home != "/":
        out = out.replace(home, "~")
    out = MAC_HOME_RE.sub("/Users/<USER>", out)
    out = LINUX_HOME_RE.sub("/home/<USER>", out)
    return out


def detect_tool(lines: list[str]) -> str:
    sample = "\n".join(lines[:250] + lines[-120:])
    if "** BUILD FAILED **" in sample or "xcodebuild" in sample or "Command SwiftCompile" in sample:
        return "xcodebuild"
    if "=== test session starts ===" in sample or "=== FAILURES ===" in sample or re.search(r"\bpytest\b", sample):
        return "pytest"
    if re.search(r"(?m)^error\[E\d+\]:", sample) or re.search(r"(?m)^\s*Compiling\s+\S+\s+v\d+\.", sample):
        return "cargo"
    if re.search(r"\bVITEST\b", sample, re.IGNORECASE) or re.search(r"(?m)^\s*RUN\s+v\d+\.", sample) or "error TS" in sample:
        return "vitest"
    if "Building for debugging" in sample or "Test Suite '" in sample or "✘ Test " in sample:
        return "swift"
    return "generic"


def normalize_for_signature(line: str) -> str:
    s = redact_home(strip_ansi(line)).strip()
    # Replace temp paths and build directories
    s = re.sub(r"(?:/private)?/tmp/[^\s:'\")\]]+", "<TMP>", s)
    s = re.sub(r"(?:/private)?/var/folders/[^\s:'\")\]]+", "<TMP>", s)
    # Replace absolute paths keeping basename for stable cross-directory fingerprinting
    s = re.sub(r"(?:~|/[^\s:'\"()]+)+/([A-Za-z0-9._-]+\.[A-Za-z0-9]+)", r"\1", s)
    # Replace ISO dates, clock timestamps, durations, hex pointers, PIDs, and line:col numbers
    s = re.sub(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b", "<TS>", s)
    s = re.sub(r"\b\d{2}:\d{2}:\d{2}(?:\.\d+)?\b", "<TS>", s)
    s = re.sub(r"\b0x[0-9a-fA-F]{5,}\b", "<ADDR>", s)
    s = re.sub(r":\d+(?::\d+)?\b", ":<LOC>", s)
    s = re.sub(r"\bline\s+\d+\b", "line <LOC>", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def find_first_error_block(clean_lines: list[str], tool: str) -> tuple[int | None, int | None, str | None]:
    """Return (start_idx, end_idx_inclusive, core_signature_line)."""
    patterns = TOOL_ERROR_PATTERNS.get(tool, []) + TOOL_ERROR_PATTERNS["generic"]

    anchor_idx: int | None = None
    for idx, line in enumerate(clean_lines):
        stripped = line.strip()
        if not stripped or FALSE_POSITIVE_ERR_RE.search(stripped):
            continue
        if any(p.search(line) for p in patterns):
            anchor_idx = idx
            break

    if anchor_idx is None:
        return None, None, None

    # Expand contiguous diagnostic detail block slightly (capped to 6 lines so budget stays < 120)
    end_idx = anchor_idx
    max_end = min(len(clean_lines) - 1, anchor_idx + 5)
    while end_idx < max_end:
        nxt = clean_lines[end_idx + 1]
        if not nxt.strip():
            break
        if (
            nxt.startswith((" ", "\t", "|", "E "))
            or re.match(r"^\s*(?:-->|\d+\s*\||[~^]+|note:|help:)", nxt)
            or any(p.search(nxt) for p in patterns[:2])
        ):
            end_idx += 1
        else:
            break

    core_line = clean_lines[anchor_idx].strip()
    # For vitest FAIL headers, attach the immediate assertion message line if present nearby
    if tool == "vitest" and core_line.startswith("FAIL"):
        for probe in clean_lines[anchor_idx + 1 : min(len(clean_lines), anchor_idx + 12)]:
            ps = probe.strip()
            if re.match(r"^(?:AssertionError|TypeError|ReferenceError|SyntaxError|Error|×|✕):", ps) or "AssertionError" in ps:
                core_line = f"{core_line} | {ps}"
                break

    return anchor_idx, end_idx, core_line


def collect_warnings(clean_lines: list[str]) -> tuple[int, list[tuple[str, int]]]:
    counts: Counter[str] = Counter()
    total = 0
    for line in clean_lines:
        if WARNING_IGNORE_RE.search(line):
            continue
        for pat in WARNING_PATTERNS:
            m = pat.search(line)
            if m:
                total += 1
                msg = normalize_for_signature(m.group(1))
                if len(msg) > 96:
                    msg = msg[:93] + "..."
                counts[msg] += 1
                break
    return total, counts.most_common(4)


def write_raw_log_to_tmp(raw_text: str, custom_out: str | None) -> Path:
    allowed_roots = [
        Path("/tmp").resolve(),
        Path("/private/tmp").resolve(),
        Path(tempfile.gettempdir()).resolve(),
    ]
    if custom_out:
        out_path = Path(custom_out).expanduser()
        parent_res = out_path.parent.resolve()
        if not any(parent_res == r or r in parent_res.parents for r in allowed_roots):
            raise ValueError(f"安全门禁：全量原始日志落盘路径必须位于 /tmp 或系统临时目录（当前：{custom_out}）")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(raw_text, encoding="utf-8")
        return out_path

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    sha8 = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:8]
    try:
        script_dir = Path(__file__).resolve().parent
        if str(script_dir) not in sys.path:
            sys.path.insert(0, str(script_dir))
        import ship_lock
        out_path = ship_lock.isolated_work_path(Path.cwd(), f"ship-log-{ts}-{sha8}.log")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(raw_text, encoding="utf-8")
        return out_path
    except Exception:
        tmp_base = Path("/tmp") if Path("/tmp").is_dir() else Path(tempfile.gettempdir())
        out_path = tmp_base / f"ship-log-{ts}-{sha8}-{os.getpid()}.log"
        out_path.write_text(raw_text, encoding="utf-8")
        return out_path


def process_log(
    raw_text: str,
    tool_arg: str = "auto",
    context_lines: int = DEFAULT_CONTEXT_LINES,
    raw_out: str | None = None,
) -> dict:
    raw_path = write_raw_log_to_tmp(raw_text, raw_out)
    raw_lines = raw_text.splitlines()
    clean_lines = [strip_ansi(ln) for ln in raw_lines]

    detected_tool = detect_tool(clean_lines) if tool_arg == "auto" else tool_arg
    err_start, err_end, core_line = find_first_error_block(clean_lines, detected_tool)
    warn_total, top_warnings = collect_warnings(clean_lines)

    if core_line is not None and err_start is not None and err_end is not None:
        norm_err = normalize_for_signature(core_line)
        sig_hash = hashlib.sha256(f"{detected_tool}|{norm_err.lower()}".encode("utf-8")).hexdigest()[:16]
        err_sig = f"errsig:{detected_tool}:{sig_hash}"
        ctx_start = max(0, err_start - context_lines)
        ctx_end = min(len(clean_lines), err_end + 1 + context_lines)
        snippet_lines = [
            f"{'>' if err_start <= idx <= err_end else ' '} L{idx + 1:04d}: {redact_home(clean_lines[idx])}"
            for idx in range(ctx_start, ctx_end)
        ]
    else:
        norm_err = ""
        err_sig = "none"
        tail_start = max(0, len(clean_lines) - min(30, context_lines))
        snippet_lines = [
            f"  L{idx + 1:04d}: {redact_home(clean_lines[idx])}"
            for idx in range(tail_start, len(clean_lines))
        ]

    header_lines = [
        f"[SHIP L0-08 日志截断器] tool={detected_tool} | total_lines={len(clean_lines)} | warnings={warn_total}",
        f"Raw-Log: {raw_path}",
        f"Error-Signature: {err_sig}",
    ]
    if norm_err:
        header_lines.append(f"First-Error-Line: {err_start + 1} | Normalized: {norm_err[:120]}")
        header_lines.append(f"--- 首个实质错误块（前后 {context_lines} 行上下文） ---")
    else:
        header_lines.append("--- 未检出明确报错锚点（展示日志尾部摘要） ---")

    warn_lines = [f"--- 警告汇总（共 {warn_total} 条） ---"]
    if warn_total == 0:
        warn_lines.append("  （0 条警告）")
    else:
        for msg, cnt in top_warnings:
            warn_lines.append(f"  - [{cnt}x] {msg}")

    # Assemble while strictly enforcing total line count < 120
    reserved = len(header_lines) + len(warn_lines)
    max_snippet = max(10, MAX_TOTAL_LINES - reserved)
    if len(snippet_lines) > max_snippet:
        trimmed_count = len(snippet_lines) - (max_snippet - 1)
        snippet_lines = snippet_lines[: max_snippet - 1] + [
            f"  ... [已收起尾部 {trimmed_count} 行以严守 <120 行上下文预算，完整输出见 {raw_path}]"
        ]

    rendered_lines = header_lines + snippet_lines + warn_lines
    assert len(rendered_lines) < 120, f"Output exceeded 120-line budget: {len(rendered_lines)}"

    return {
        "tool": detected_tool,
        "raw_log_path": str(raw_path),
        "total_lines": len(clean_lines),
        "output_lines": len(rendered_lines),
        "first_error_line": (err_start + 1) if err_start is not None else None,
        "error_signature": err_sig,
        "normalized_error": norm_err,
        "warning_count": warn_total,
        "top_warnings": [{"message": m, "count": c} for m, c in top_warnings],
        "rendered": "\n".join(rendered_lines),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ship_log_trim.py",
        description=(
            "SHIP V1.0 L0-08 编译与测试长日志截断器（支持 xcodebuild / swift / cargo / pytest / vitest）。"
            "全量原日志保存至 /tmp，终端输出严格 < 120 行（首个错误块 + 前后 25 行上下文 + 警告汇总）及规范化 Error-Signature。"
        ),
    )
    parser.add_argument("logfile", nargs="?", default=None, help="待截断的日志文件路径（省略时从 stdin 读取或配合 --cmd）")
    parser.add_argument("--input", dest="input_file", default=None, help="显式指定待解析日志文件路径")
    parser.add_argument(
        "--tool",
        choices=["auto", "xcodebuild", "swift", "cargo", "pytest", "vitest", "generic"],
        default="auto",
        help="指定构建/测试工具类型（默认 auto 自动识别）",
    )
    parser.add_argument(
        "--context",
        type=int,
        default=DEFAULT_CONTEXT_LINES,
        help="首错块前后保留的上下文行数（默认 25，总输出恒受 <120 行上限约束）",
    )
    parser.add_argument("--raw-out", default=None, help="指定 /tmp 下的全量原始日志保存路径")
    parser.add_argument("--sig-only", action="store_true", help="仅输出一行规范化 Error-Signature（供脚本管道使用）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化截断结果与报错指纹")
    parser.add_argument(
        "--run",
        nargs=argparse.REMAINDER,
        default=None,
        help="直接执行给定构建/测试命令并捕获截断其输出（透传该命令退出码）",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    cmd_exit_code = 0
    src_file = args.input_file or args.logfile

    if args.run:
        cmd_list = args.run[1:] if (args.run and args.run[0] == "--") else args.run
        if not cmd_list:
            print("使用 --run 时必须提供要执行的命令", file=sys.stderr)
            return 2
        proc = subprocess.run(cmd_list, capture_output=True, text=True, check=False)
        raw_text = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        cmd_exit_code = proc.returncode
    elif src_file:
        fp = Path(src_file).expanduser()
        if not fp.is_file():
            print(f"[ERROR] 日志文件不存在：{src_file}", file=sys.stderr)
            return 2
        raw_text = fp.read_text(encoding="utf-8", errors="replace")
    elif not sys.stdin.isatty():
        raw_text = sys.stdin.read()
    else:
        parser.print_help(sys.stderr)
        return 2

    ctx = max(1, min(args.context, 40))
    try:
        result = process_log(raw_text, tool_arg=args.tool, context_lines=ctx, raw_out=args.raw_out)
    except ValueError as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 2

    if args.sig_only:
        print(result["error_signature"])
    elif args.json:
        payload = dict(result)
        payload.pop("rendered", None)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(result["rendered"])

    return cmd_exit_code


if __name__ == "__main__":
    raise SystemExit(main())
