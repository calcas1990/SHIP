"""SHIP V1.0  L0-09 cross-platform-friendly optional macOS delivery artifact verifier.
Gracefully skips on non-macOS hosts or non-App/DMG/Mach-O deliverables so the core workflow
never hard-couples to macOS. Read-only checks: pure target Mach-O arch (e.g. arm64), zero
package-manager dylib/rpath hardlinks, `codesign --strict`, `hdiutil verify`, zero host home-path
residue in binaries/resources, Finder ShowPathbar/ShowStatusBar zero mutation, and SHA256SUMS.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"

SINGLE_ARCH_MAGICS = {
    b"\xfe\xed\xfa\xcf",  # MH_MAGIC_64
    b"\xcf\xfa\xed\xfe",  # MH_CIGAM_64
    b"\xfe\xed\xfa\xce",  # MH_MAGIC
    b"\xce\xfa\xed\xfe",  # MH_CIGAM
}
FAT_MAGICS = {
    b"\xca\xfe\xba\xbe",  # FAT_MAGIC
    b"\xbe\xba\xfe\xca",  # FAT_CIGAM
    b"\xca\xfe\xba\xbf",  # FAT_MAGIC_64
    b"\xbf\xba\xfe\xca",  # FAT_CIGAM_64
}

# Build dynamic patterns without hardcoding any personal username path literal
MAC_HOME_BYTES_RE = re.compile(rb"/" + b"Users" + rb"/(?!Shared\b)[A-Za-z0-9._-]{2,}/")
MAC_HOME_STR_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")

FORBIDDEN_LINK_PREFIXES = (
    "/opt/homebrew/",
    "/usr/local/",
    "/opt/local/",
    "/opt/anaconda",
    "/opt/miniconda",
    "/nix/store/",
    "/" + "Users/",
    "/" + "home/",
)


def effective_platform() -> str:
    override = os.environ.get("SHIP_SIMULATE_PLATFORM", "").strip()
    return override if override else platform.system()


def find_apple_tool(name: str) -> str | None:
    """Prefer /usr/bin/<tool> on macOS to avoid Conda/Homebrew LLVM binary shadowing."""
    sys_bin = Path("/usr/bin") / name
    if sys_bin.is_file() and os.access(sys_bin, os.X_OK):
        return str(sys_bin)
    return shutil.which(name)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def redact_home(text: str) -> str:
    home = str(Path.home())
    out = text
    if home and home != "/":
        out = out.replace(home, "~")
    return MAC_HOME_STR_RE.sub("/Users/<REDACTED>", out)


def read_finder_bars() -> dict[str, dict[str, object]]:
    defaults_bin = find_apple_tool("defaults")
    state: dict[str, dict[str, object]] = {}
    for key in ("ShowPathbar", "ShowStatusBar"):
        if not defaults_bin:
            state[key] = {"rc": -1, "value": "unavailable"}
            continue
        proc = subprocess.run(
            [defaults_bin, "read", "com.apple.finder", key],
            capture_output=True,
            text=True,
            check=False,
        )
        state[key] = {"rc": proc.returncode, "value": proc.stdout.strip()}
    return state


def verify_sha256sums(target: Path, sums_file: Path) -> list[dict]:
    findings: list[dict] = []
    if not sums_file.is_file():
        return [{
            "rule": "SHA256SUMS_MISSING",
            "detail": f"指定的 SHA256SUMS 文件不存在：{sums_file.name}",
            "target": sums_file.name,
        }]

    entries: dict[str, str] = {}
    for lineno, raw in enumerate(sums_file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not m:
            findings.append({
                "rule": "SHA256SUMS_FORMAT_INVALID",
                "detail": f"SHA256SUMS 第 {lineno} 行格式非法",
                "target": sums_file.name,
            })
            continue
        digest_hex, rel_name = m.group(1).lower(), m.group(2).strip()
        entries[rel_name] = digest_hex
        entries[Path(rel_name).name] = digest_hex

    if target.is_file():
        actual = sha256_file(target)
        expected = entries.get(target.name)
        if expected is None:
            try:
                rel_to_sums = target.resolve().relative_to(sums_file.resolve().parent).as_posix()
                expected = entries.get(rel_to_sums)
            except ValueError:
                expected = None
        if expected is None:
            findings.append({
                "rule": "SHA256SUMS_ENTRY_NOT_FOUND",
                "detail": f"SHA256SUMS 中未找到目标产物条目：{target.name}",
                "target": target.name,
            })
        elif actual != expected:
            findings.append({
                "rule": "SHA256SUMS_MISMATCH",
                "detail": f"SHA-256 摘要不匹配：期望 {expected[:16]}...，实测 {actual[:16]}...",
                "target": target.name,
            })
    return findings


def is_macho_file(path: Path, lipo_bin: str | None) -> tuple[bool, list[str]]:
    if not path.is_file() or path.is_symlink():
        return False, []
    try:
        with path.open("rb") as f:
            magic = f.read(4)
    except OSError:
        return False, []

    if magic not in SINGLE_ARCH_MAGICS and magic not in FAT_MAGICS:
        return False, []

    if not lipo_bin:
        return (magic in SINGLE_ARCH_MAGICS), []

    proc = subprocess.run([lipo_bin, "-archs", str(path)], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        # 0xCAFEBABE can be a Java .class file rather than a Universal Mach-O
        return False, []
    archs = [a.strip() for a in proc.stdout.strip().split() if a.strip()]
    return bool(archs), archs


def inspect_macho_links(path: Path, rel_label: str, otool_bin: str, home_str: str) -> list[dict]:
    findings: list[dict] = []
    proc_l = subprocess.run([otool_bin, "-L", str(path)], capture_output=True, text=True, check=False)
    if proc_l.returncode != 0:
        findings.append({
            "rule": "OTOOL_FAILED",
            "detail": f"otool -L 解析失败（exit_code={proc_l.returncode}）",
            "target": rel_label,
        })
        return findings

    lines = proc_l.stdout.splitlines()
    # Skip line 0 (header naming the inspected file itself; note dylibs also print LC_ID_DYLIB on line 1)
    for raw in lines[1:]:
        dep = raw.strip().split(" (", 1)[0].strip()
        if not dep:
            continue
        bad_hit = any(dep.startswith(pfx) for pfx in FORBIDDEN_LINK_PREFIXES) or (
            bool(home_str) and home_str != "/" and home_str in dep
        )
        if bad_hit:
            findings.append({
                "rule": "FORBIDDEN_DYLIB_HARDLINK",
                "detail": f"检出本地包管理器或个人路径动态库硬链：{redact_home(dep)}",
                "target": rel_label,
            })

    # Also check LC_RPATH entries in `otool -l`
    proc_r = subprocess.run([otool_bin, "-l", str(path)], capture_output=True, text=True, check=False)
    if proc_r.returncode == 0:
        r_lines = proc_r.stdout.splitlines()
        for idx, ln in enumerate(r_lines):
            if "cmd LC_RPATH" in ln:
                for sub in r_lines[idx + 1 : idx + 5]:
                    m = re.match(r"^\s*path\s+(.+?)\s+\(offset\s+\d+\)", sub)
                    if m:
                        rp = m.group(1).strip()
                        if any(rp.startswith(pfx) for pfx in FORBIDDEN_LINK_PREFIXES) or (
                            bool(home_str) and home_str != "/" and home_str in rp
                        ):
                            findings.append({
                                "rule": "FORBIDDEN_RPATH",
                                "detail": f"检出本地绝对路径 LC_RPATH：{redact_home(rp)}",
                                "target": rel_label,
                            })
    return findings


def scan_file_home_residue(path: Path, rel_label: str, home_str: str) -> list[dict]:
    findings: list[dict] = []
    if not path.is_file() or path.is_symlink():
        return findings
    try:
        data = path.read_bytes()
    except OSError:
        return findings

    hit = False
    if home_str and home_str != "/":
        hb_utf8 = home_str.encode("utf-8")
        hb_utf16 = home_str.encode("utf-16le")
        if hb_utf8 in data or hb_utf16 in data:
            hit = True
    if not hit and MAC_HOME_BYTES_RE.search(data):
        hit = True

    if hit:
        findings.append({
            "rule": "HOME_PATH_RESIDUE",
            "detail": "二进制或资源文件中检出宿主机用户主目录绝对路径残留（需配置 -ffile-prefix-map / --remap-path-prefix）",
            "target": rel_label,
        })
    return findings


def inspect_tree(
    scan_root: Path,
    expected_archs: set[str],
    skip_codesign: bool,
) -> tuple[int, int, list[dict]]:
    """Inspect an .app bundle, mounted DMG root, directory, or standalone Mach-O binary.
    Returns (macho_count, app_count, findings).
    """
    lipo_bin = find_apple_tool("lipo")
    otool_bin = find_apple_tool("otool")
    codesign_bin = find_apple_tool("codesign")
    home_str = str(Path.home())

    findings: list[dict] = []
    macho_count = 0
    app_bundles: list[Path] = []

    if scan_root.is_file():
        is_m, archs = is_macho_file(scan_root, lipo_bin)
        if not is_m:
            return 0, 0, []
        macho_count = 1
        rel = scan_root.name
        if set(archs) != expected_archs:
            findings.append({
                "rule": "MACHO_ARCH_MISMATCH",
                "detail": f"架构不符：期望 {sorted(expected_archs)}，实测 {archs}",
                "target": rel,
            })
        if otool_bin:
            findings.extend(inspect_macho_links(scan_root, rel, otool_bin, home_str))
        findings.extend(scan_file_home_residue(scan_root, rel, home_str))
        if not skip_codesign and codesign_bin:
            cs = subprocess.run(
                [codesign_bin, "--verify", "--strict", "--verbose=2", str(scan_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            if cs.returncode != 0:
                err_msg = redact_home((cs.stderr or cs.stdout or "").strip().splitlines()[-1] if (cs.stderr or cs.stdout) else "签名校验未通过")
                findings.append({
                    "rule": "CODESIGN_STRICT_FAILED",
                    "detail": f"codesign --strict 未通过：{err_msg}",
                    "target": rel,
                })
        return macho_count, 0, findings

    if scan_root.suffix.lower() == ".app":
        app_bundles.append(scan_root)

    for root_dir, dirnames, filenames in os.walk(scan_root, followlinks=False):
        for d in sorted(dirnames):
            dp = Path(root_dir) / d
            if dp.suffix.lower() == ".app" and not dp.is_symlink():
                # Record top-level .app bundles (codesign --deep covers nested bundles)
                if not any(parent in app_bundles for parent in dp.parents):
                    app_bundles.append(dp)
        for fn in sorted(filenames):
            if fn == ".DS_Store":
                continue
            fp = Path(root_dir) / fn
            if fp.is_symlink():
                continue
            rel = fp.relative_to(scan_root).as_posix()
            findings.extend(scan_file_home_residue(fp, rel, home_str))

            is_m, archs = is_macho_file(fp, lipo_bin)
            if is_m:
                macho_count += 1
                if set(archs) != expected_archs:
                    findings.append({
                        "rule": "MACHO_ARCH_MISMATCH",
                        "detail": f"Mach-O 架构不符：期望 {sorted(expected_archs)}，实测 {archs}",
                        "target": rel,
                    })
                if otool_bin:
                    findings.extend(inspect_macho_links(fp, rel, otool_bin, home_str))

    if not skip_codesign and codesign_bin:
        for app in app_bundles:
            rel_app = app.name if app == scan_root else app.relative_to(scan_root).as_posix()
            cs = subprocess.run(
                [codesign_bin, "--verify", "--deep", "--strict", "--verbose=2", str(app)],
                capture_output=True,
                text=True,
                check=False,
            )
            if cs.returncode != 0:
                raw_err = (cs.stderr or cs.stdout or "").strip()
                tail = redact_home(raw_err.splitlines()[-1]) if raw_err else "codesign --strict 校验失败"
                findings.append({
                    "rule": "CODESIGN_STRICT_FAILED",
                    "detail": f"应用包严格签名校验未通过：{tail}",
                    "target": rel_app,
                })

    return macho_count, len(app_bundles), findings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ship_dmg_verify.py",
        description=(
            "SHIP V1.0 L0-09 跨平台友好的 macOS 可选交付成品只读体检器。"
            "非 macOS 环境或非 App/DMG/Mach-O 产物时优雅跳过；macOS 产物在场时只读校验纯目标架构、"
            "零本地包管理器硬链、codesign --strict、hdiutil verify、零主目录路径残留、Finder 双栏零变化及 SHA256SUMS。"
        ),
    )
    parser.add_argument("artifact", nargs="?", default=None, help="待核验的 .dmg / .app / Mach-O 或构建产物路径")
    parser.add_argument("--arch", default="arm64", help="期望的 Mach-O 目标架构（默认 arm64；通用二进制可传 arm64,x86_64）")
    parser.add_argument("--sha256sums", default=None, help="关联的 SHA256SUMS 校验清单路径")
    parser.add_argument("--save-finder-baseline", default=None, help="仅采集当前 Finder ShowPathbar/ShowStatusBar 只读快照至指定 JSON 文件")
    parser.add_argument("--finder-baseline", default=None, help="传入打包前采集的 Finder 快照 JSON，校验打包前后零变化")
    parser.add_argument("--skip-codesign", action="store_true", help="跳过 codesign --strict 校验（仅限未签名本地调试夹具）")
    parser.add_argument("--require-macos-artifact", action="store_true", help="严格要求目标必须为 macOS 产物（禁止非 App 产物优雅跳过）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化体检报告")
    return parser


def emit(report: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = report["status"]
        if status == "SKIPPED":
            print(f"[SKIP:{report['skip_reason']}] {report['message']}")
        elif status == "PASSED":
            checks_txt = ", ".join(report.get("checks", []))
            print(
                f"[OK] macOS 成品交付只读体检通过：{report['target']} "
                f"(apps={report.get('app_count', 0)}, mach_o={report.get('macho_count', 0)}, checks=[{checks_txt}])"
            )
        else:
            print(
                f"[BLOCKED] macOS 成品交付体检未通过：{report['target']}（共 {len(report['findings'])} 项问题）",
                file=sys.stderr,
            )
            for idx, item in enumerate(report["findings"], 1):
                print(f"  {idx}. [{item['rule']}] {item['target']} — {item['detail']}", file=sys.stderr)
    return 0 if report["status"] in ("PASSED", "SKIPPED") else 1


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    plat = effective_platform()

    if args.save_finder_baseline:
        out_p = Path(args.save_finder_baseline).expanduser()
        if plat != "Darwin":
            payload = {"platform": plat, "skipped": True, "bars": {}}
        else:
            payload = {"platform": plat, "skipped": False, "bars": read_finder_bars()}
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not args.artifact:
            print(f"[OK] 已保存 Finder 双栏只读基线快照：{redact_home(str(out_p))}")
            return 0

    if not args.artifact:
        parser.print_help(sys.stderr)
        return 2

    target = Path(args.artifact).expanduser()
    if not target.exists():
        return emit(
            {
                "status": "FAILED",
                "target": target.name,
                "platform": plat,
                "findings": [{"rule": "ARTIFACT_NOT_FOUND", "target": target.name, "detail": "目标交付产物不存在"}],
            },
            args.json,
        )

    findings: list[dict] = []
    checks_done: list[str] = []

    if args.sha256sums:
        checks_done.append("sha256sums")
        findings.extend(verify_sha256sums(target, Path(args.sha256sums).expanduser()))

    # Graceful cross-platform skip on non-macOS hosts
    if plat != "Darwin":
        if findings:
            return emit(
                {"status": "FAILED", "target": target.name, "platform": plat, "checks": checks_done, "findings": findings},
                args.json,
            )
        return emit(
            {
                "status": "SKIPPED",
                "skip_reason": "NON_MACOS",
                "target": target.name,
                "platform": plat,
                "checks": checks_done,
                "message": f"当前运行环境为 {plat}（非 macOS），已优雅跳过 Mach-O / codesign / hdiutil / Finder 专属体检；通用内核无需强耦合 macOS。",
            },
            args.json,
        )

    expected_archs = {x.strip() for x in args.arch.split(",") if x.strip()}
    finder_before = read_finder_bars()
    if args.finder_baseline:
        fb_path = Path(args.finder_baseline).expanduser()
        if fb_path.is_file():
            try:
                saved = json.loads(fb_path.read_text(encoding="utf-8"))
                if not saved.get("skipped") and saved.get("bars"):
                    finder_before = saved["bars"]
            except Exception:
                findings.append({
                    "rule": "FINDER_BASELINE_INVALID",
                    "target": fb_path.name,
                    "detail": "无法解析传入的 Finder 基线快照 JSON",
                })

    volumes_dir = Path("/Volumes")
    volumes_before = set(os.listdir(volumes_dir)) if volumes_dir.is_dir() else set()

    is_dmg = target.is_file() and target.suffix.lower() == ".dmg"
    macho_count = 0
    app_count = 0

    if is_dmg:
        hdiutil_bin = find_apple_tool("hdiutil")
        if not hdiutil_bin:
            findings.append({"rule": "HDIUTIL_MISSING", "target": target.name, "detail": "未找到系统 /usr/bin/hdiutil"})
        else:
            checks_done.append("hdiutil_verify")
            hv = subprocess.run([hdiutil_bin, "verify", str(target)], capture_output=True, text=True, check=False)
            if hv.returncode != 0:
                raw_hv = (hv.stderr or hv.stdout or "").strip()
                tail_hv = redact_home(raw_hv.splitlines()[-1]) if raw_hv else "镜像损坏或校验失败"
                findings.append({
                    "rule": "HDIUTIL_VERIFY_FAILED",
                    "target": target.name,
                    "detail": f"hdiutil verify 未通过：{tail_hv}",
                })
            else:
                tmp_base = "/tmp" if Path("/tmp").is_dir() else tempfile.gettempdir()
                mnt_dir = Path(tempfile.mkdtemp(prefix="ship-dmg-mnt-", dir=tmp_base))
                attached = False
                try:
                    att = subprocess.run(
                        [
                            hdiutil_bin, "attach",
                            "-readonly", "-nobrowse", "-noverify", "-noautoopen",
                            "-mountpoint", str(mnt_dir),
                            str(target),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if att.returncode != 0:
                        findings.append({
                            "rule": "HDIUTIL_ATTACH_FAILED",
                            "target": target.name,
                            "detail": "只读挂载 DMG 失败",
                        })
                    else:
                        attached = True
                        checks_done.extend(["macho_arch", "dylib_hardlinks", "home_path_residue"])
                        if not args.skip_codesign:
                            checks_done.append("codesign_strict")
                        m_cnt, a_cnt, tree_findings = inspect_tree(
                            mnt_dir,
                            expected_archs=expected_archs,
                            skip_codesign=args.skip_codesign,
                        )
                        macho_count += m_cnt
                        app_count += a_cnt
                        findings.extend(tree_findings)
                        if macho_count == 0 and app_count == 0:
                            findings.append({
                                "rule": "DMG_EMPTY_PAYLOAD",
                                "target": target.name,
                                "detail": "DMG 镜像内未检出任何 .app 应用包或 Mach-O 可执行文件",
                            })
                finally:
                    if attached:
                        det = subprocess.run(
                            [hdiutil_bin, "detach", str(mnt_dir)],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if det.returncode != 0:
                            subprocess.run(
                                [hdiutil_bin, "detach", "-force", str(mnt_dir)],
                                capture_output=True,
                                text=True,
                                check=False,
                            )
                    if mnt_dir.exists():
                        shutil.rmtree(mnt_dir, ignore_errors=True)
    else:
        m_cnt, a_cnt, tree_findings = inspect_tree(
            target,
            expected_archs=expected_archs,
            skip_codesign=args.skip_codesign,
        )
        macho_count += m_cnt
        app_count += a_cnt

        # Non-App / non-Mach-O deliverable graceful skip (e.g. Python wheel, web zip, pure source bundle)
        if macho_count == 0 and app_count == 0 and target.suffix.lower() != ".app":
            if args.require_macos_artifact:
                findings.append({
                    "rule": "NOT_MACOS_ARTIFACT",
                    "target": target.name,
                    "detail": "目标并非 .dmg / .app 或 Mach-O 二进制产物",
                })
            elif not findings:
                return emit(
                    {
                        "status": "SKIPPED",
                        "skip_reason": "NON_APP_ARTIFACT",
                        "target": target.name,
                        "platform": plat,
                        "checks": checks_done,
                        "message": f"目标产物 {target.name} 非 macOS App / DMG / Mach-O 二进制，已优雅跳过 macOS 二进制与镜像专属校验。",
                    },
                    args.json,
                )
        else:
            checks_done.extend(["macho_arch", "dylib_hardlinks", "home_path_residue"])
            if not args.skip_codesign:
                checks_done.append("codesign_strict")
            findings.extend(tree_findings)

    # Verify Finder ShowPathbar / ShowStatusBar zero mutation and /Volumes zero residue
    checks_done.append("finder_bars_unchanged")
    finder_after = read_finder_bars()
    for bar_key in ("ShowPathbar", "ShowStatusBar"):
        if finder_before.get(bar_key) != finder_after.get(bar_key):
            findings.append({
                "rule": "FINDER_PREFS_MUTATED",
                "target": f"com.apple.finder:{bar_key}",
                "detail": f"检测到 Finder {bar_key} 设置前后发生变化（前={finder_before.get(bar_key)}, 后={finder_after.get(bar_key)}），违反铁律 06",
            })

    if volumes_dir.is_dir():
        checks_done.append("volumes_clean")
        volumes_after = set(os.listdir(volumes_dir))
        leaked_vols = sorted(volumes_after - volumes_before)
        if leaked_vols:
            findings.append({
                "rule": "VOLUMES_MOUNT_RESIDUE",
                "target": "/Volumes",
                "detail": "体检结束后 /Volumes 存在新增未卸载挂载点：" + ", ".join(leaked_vols),
            })

    status = "PASSED" if not findings else "FAILED"
    return emit(
        {
            "status": status,
            "target": target.name,
            "platform": plat,
            "expected_archs": sorted(expected_archs),
            "app_count": app_count,
            "macho_count": macho_count,
            "checks": checks_done,
            "findings": findings,
        },
        args.json,
    )


if __name__ == "__main__":
    raise SystemExit(main())
