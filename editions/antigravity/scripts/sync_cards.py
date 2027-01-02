"""SHIP V1.0  SSOT consistency, open-source hygiene & skill size budget checker.
Supports both the internal development repository layout (`ship-development/ship-mac`) and
the exported public OSS distribution layout (`skills/ship`).
Validates:
1. stages.txt <-> skill-library/ 18 stage cards & skill-library/README.md
2. Relative Markdown links across the repository / exported bundle
3. .agents/ <-> integrations/antigravity/.agents/ mirror consistency
4. Open-source hygiene (zero hardcoded personal paths or forbidden version tags in reusable core files)
5. Skill size budget gate (prevents prompt/documentation bloat per SkillsBench compact-module findings)
"""
import argparse
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

CATEGORIES = [
    ("01-产品研究", ["intake", "research", "scope"]),
    ("02-品牌与设计", ["name", "brand", "ux"]),
    ("03-架构与开发", ["architecture", "plan", "build", "debug"]),
    ("04-精修与质量", ["polish", "audit", "verify"]),
    ("05-封板与交付", ["package", "seal", "publish", "clean"]),
    ("06-复盘与沉淀", ["learn"]),
]

EFFORT_LABELS = {"L": "低", "M": "中", "H": "高"}
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")

# Construct POSIX user-home prefix dynamically without hardcoding any username
HOME_PATH_RE = re.compile(r"/" + "Users" + r"/(?!Shared\b)[A-Za-z0-9._-]+")
# Only block unscheduled legacy phantom version tags; allow valid 1.1.0 / 2.0.0 tags
FORBIDDEN_VER_RE = re.compile(r"\b[Vv]" + "1" + r"\." + "5\b")
# Anti-regression guard against personal bot nicknames leaking into public sources (unicode-escaped)
PRIVATE_NICKNAME_RE = re.compile("\u7b97\u7b97")

# Relative core skill file budgets: (max_lines, max_utf8_bytes)
CORE_RELATIVE_BUDGETS: dict[str, tuple[int, int]] = {
    "SKILL.md": (80, 4500),
    "references/stages.txt": (18, 7500),
    "references/discipline.md": (90, 6500),
    "references/routing.md": (100, 8000),
    "references/iron-laws.md": (100, 7500),
    "references/dispatch.md": (90, 6500),
    "references/release.md": (90, 6500),
}
DEFAULT_REF_BUDGET = (100, 7500)
CORE_SKILL_TOTAL_BUDGET = (480, 48000)
AGENT_PROMPT_BUDGET = (45, 3500)
DOMAIN_PACK_DOC_BUDGET = (130, 9500)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def detect_layout(ship_root: Path) -> dict:
    """Detect internal repo layout vs exported OSS bundle layout (`skills/ship`)."""
    if (ship_root / "skills/ship/SKILL.md").is_file() and not (ship_root / "ship-development/ship-mac/SKILL.md").is_file():
        return {
            "mode": "oss",
            "skill_rel": "skills/ship",
            "cmd_token": "$ship",
            "packs_rel": "domain-packs",
            "tpl_agents_rel": "integrations/antigravity/.agents",
        }
    return {
        "mode": "repo",
        "skill_rel": "ship-development/ship-mac",
        "cmd_token": "$ship-mac",
        "packs_rel": "ship-development/domain-packs",
        "tpl_agents_rel": "ship-development/integrations/antigravity/.agents",
    }


def parse_stages(stages_file: Path) -> list[list[str]]:
    if not stages_file.is_file():
        raise ValueError(f"缺少阶段定义表：{stages_file}")
    rows = []
    for idx, line in enumerate(stages_file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split("|")
        if len(parts) != 8 or not all(x.strip() for x in parts):
            raise ValueError(f"stages.txt 第 {idx} 行字段数不为 8 或存在空字段")
        rows.append(parts)
    if len(rows) != 18 or len({r[0] for r in rows}) != 18:
        raise ValueError(f"stages.txt 必须包含 18 个唯一阶段代号（当前 {len(rows)}）")
    return rows


def render_card(num: int, row: list[str], skill_rel: str = "ship-development/ship-mac", cmd_token: str = "$ship-mac") -> str:
    code, title, role, effort, chat, inputs, action, result = row
    eff_zh = EFFORT_LABELS[effort]
    return (
        f"# {num:02d}　{title}\n\n"
        f"{role}　/　推理强度 {eff_zh}　/　会话安排 {chat}\n\n"
        f"## 调用\n\n"
        f"`{cmd_token} {code} 只处理本阶段，按当前项目的目标与授权执行。`\n\n"
        f"## 可直接交接的任务\n\n"
        f"你负责{role}。先检查{inputs}。{action}\n\n"
        f"## 验收与交接\n\n"
        f"交回{result}。注明版本、证据、未测范围、风险和下一步。无明确写入范围时只读，不因阶段名称自动获得上传或清理权限。\n\n"
        f"[返回分类索引](../README.md)　·　[调度规则](../../{skill_rel}/references/dispatch.md)　·　[发布边界](../../{skill_rel}/references/release.md)\n"
    )


def render_index(rows_by_code: dict[str, tuple[int, list[str]]], cmd_token: str = "$ship-mac") -> str:
    lines = [
        "# SHIP  ·  18 个阶段",
        "",
        "在已启用 SHIP 的对话里使用下面的指令。每张卡也可单独交给其他 AI。执行前核对实际工程、工作边界和授权。此处为 1.0 的分类索引。",
    ]
    for cat_dir, codes in CATEGORIES:
        lines.extend(["", f"## {cat_dir}"])
        for code in codes:
            num, row = rows_by_code[code]
            title = row[1]
            lines.extend(["", f"[{num:02d}　{title}]({cat_dir}/{num:02d}-{code}-{title}.md)　·　`{cmd_token} {code}`"])
    return "\n".join(lines) + "\n"


def check_or_sync_cards(ship_root: Path, sync: bool = False) -> list[str]:
    errors = []
    layout = detect_layout(ship_root)
    skill_rel = layout["skill_rel"]
    cmd_token = layout["cmd_token"]
    stages_file = ship_root / skill_rel / "references/stages.txt"
    lib_dir = ship_root / "skill-library"
    try:
        rows = parse_stages(stages_file)
    except ValueError as exc:
        return [str(exc)]

    rows_by_code = {r[0]: (idx + 1, r) for idx, r in enumerate(rows)}
    cat_codes = [c for _, codes in CATEGORIES for c in codes]
    if cat_codes != [r[0] for r in rows]:
        errors.append("stages.txt 顺序与 skill-library 六大分类顺序不一致")
        return errors

    expected_files: set[Path] = set()
    for cat_dir, codes in CATEGORIES:
        folder = lib_dir / cat_dir
        if sync:
            folder.mkdir(parents=True, exist_ok=True)
        for code in codes:
            num, row = rows_by_code[code]
            card_path = folder / f"{num:02d}-{code}-{row[1]}.md"
            expected_files.add(card_path)
            expected_text = render_card(num, row, skill_rel=skill_rel, cmd_token=cmd_token)
            if sync:
                card_path.write_text(expected_text, encoding="utf-8")
            else:
                if not card_path.is_file():
                    errors.append(f"缺少阶段卡：{card_path.relative_to(ship_root)}")
                elif card_path.read_text(encoding="utf-8") != expected_text:
                    errors.append(f"阶段卡内容与 stages.txt 漂移：{card_path.relative_to(ship_root)}")

    if sync:
        for existing in lib_dir.glob("*/*.md"):
            if existing not in expected_files:
                existing.unlink()
    else:
        for existing in lib_dir.glob("*/*.md"):
            if existing not in expected_files:
                errors.append(f"存在多余未登记阶段卡：{existing.relative_to(ship_root)}")

    index_path = lib_dir / "README.md"
    expected_index = render_index(rows_by_code, cmd_token=cmd_token)
    if sync:
        index_path.write_text(expected_index, encoding="utf-8")
    else:
        if not index_path.is_file():
            errors.append("缺少 skill-library/README.md")
        elif index_path.read_text(encoding="utf-8") != expected_index:
            errors.append("skill-library/README.md 与 stages.txt 不一致")

    return errors


def check_markdown_links(ship_root: Path) -> list[str]:
    errors = []
    skip_prefixes = ("outputs/Releases/", "outputs/Lessons/.snapshots/", ".ship/")
    for md_file in sorted(ship_root.rglob("*.md")):
        rel = md_file.relative_to(ship_root).as_posix()
        if any(rel.startswith(p) for p in skip_prefixes):
            continue
        in_fence = False
        for lineno, line in enumerate(md_file.read_text(encoding="utf-8").splitlines(), 1):
            if FENCE_RE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for match in MD_LINK_RE.finditer(line):
                target_raw = match.group(1).strip()
                if not target_raw or target_raw.startswith(("#", "http://", "https://", "mailto:", "file://", "customization://", "conversation://")):
                    continue
                clean = target_raw.split("#", 1)[0].split("?", 1)[0].strip()
                if not clean:
                    continue
                resolved = (md_file.parent / clean).resolve()
                if not resolved.exists():
                    errors.append(f"断链 {rel}:{lineno} -> {target_raw}")
                elif resolved != ship_root and ship_root not in resolved.parents:
                    errors.append(f"越界链接 {rel}:{lineno} -> {target_raw}")
    return errors


def check_or_sync_integrations(ship_root: Path, sync: bool = False) -> list[str]:
    errors = []
    layout = detect_layout(ship_root)
    live_dir = ship_root / ".agents"
    tpl_dir = ship_root / layout["tpl_agents_rel"]

    if sync:
        if not tpl_dir.is_dir():
            return [f"缺少集成模板源目录：{tpl_dir.relative_to(ship_root)}"]
        for src in sorted(tpl_dir.rglob("*")):
            if src.is_dir() or src.name == ".DS_Store":
                continue
            rel = src.relative_to(tpl_dir)
            dst = live_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return []

    if not tpl_dir.is_dir() or not live_dir.is_dir():
        if not tpl_dir.is_dir():
            errors.append(f"缺少 {layout['tpl_agents_rel']} 模板目录")
        if not live_dir.is_dir():
            errors.append("缺少根目录 .agents 原生挂载目录")
        return errors

    def collect(base: Path) -> dict[str, Path]:
        out = {}
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.name not in (".DS_Store", "local-profile.json"):
                out[p.relative_to(base).as_posix()] = p
        return out

    tpl_files = collect(tpl_dir)
    live_files = collect(live_dir)
    required = {
        "skills.json",
        "hooks.json",
        "agents/ship-auditor.md",
        "agents/ship-researcher.md",
        "agents/ship-builder.md",
    }
    for req in sorted(required):
        if req not in tpl_files:
            errors.append(f"集成模板缺少必要文件：{req}")
        if req not in live_files:
            errors.append(f".agents 缺少必要文件：{req}")

    for rel_key in sorted(set(tpl_files) | set(live_files)):
        if rel_key not in tpl_files:
            errors.append(f".agents 存在未同步至模板的额外文件：{rel_key}")
        elif rel_key not in live_files:
            errors.append(f".agents 缺少模板中的文件：{rel_key}")
        elif sha256_file(tpl_files[rel_key]) != sha256_file(live_files[rel_key]):
            errors.append(f".agents/{rel_key} 与 {layout['tpl_agents_rel']}/{rel_key} 摘要不一致")

    return errors


def check_open_source_hygiene(ship_root: Path) -> list[str]:
    errors = []
    layout = detect_layout(ship_root)
    if layout["mode"] == "oss":
        scan_roots = [ship_root]
    else:
        scan_roots = [
            ship_root / "ship-development/ship-mac",
            ship_root / "ship-development/scripts",
            ship_root / "ship-development/domain-packs",
            ship_root / "ship-development/evals",
            ship_root / "ship-development/Knowledge-Base",
            ship_root / "ship-development/integrations",
            ship_root / "ship-development/templates",
            ship_root / "ship-development/tests",
            ship_root / "skill-library",
            ship_root / ".agents",
        ]
    current_user = os.environ.get("USER", "").strip()
    text_exts = {".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".gitignore", ".tmpl"}

    for base in scan_roots:
        if not base.exists():
            continue
        files = [base] if base.is_file() else sorted(base.rglob("*"))
        for f in files:
            if not f.is_file() or f.name == ".DS_Store" or "__pycache__" in f.parts or ".git" in f.parts:
                continue
            if f.suffix.lower() not in text_exts and f.name not in (".gitignore", "LICENSE"):
                continue
            rel = f.relative_to(ship_root).as_posix()
            text = f.read_text(encoding="utf-8", errors="replace")
            if HOME_PATH_RE.search(text):
                errors.append(f"开源洁净度拦截（硬编码个人主目录路径）：{rel}")
            if current_user and len(current_user) >= 3 and re.search(rf"\b{re.escape(current_user)}\b", text):
                errors.append(f"开源洁净度拦截（包含当前系统用户名）：{rel}")
            if FORBIDDEN_VER_RE.search(text):
                errors.append(f"版本号锁定拦截（出现非规划虚构版本标识）：{rel}")
            if PRIVATE_NICKNAME_RE.search(text):
                errors.append(f"开源洁净度拦截（检出禁止回流的私人角色昵称）：{rel}")

    return errors


def measure_doc(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    lines = len(raw.decode("utf-8", errors="replace").splitlines())
    return lines, len(raw)


def check_skill_size_budgets(ship_root: Path) -> tuple[list[str], list[dict]]:
    """Enforce compact skill/reference line & byte budgets so docs never bloat into encyclopedias."""
    errors: list[str] = []
    metrics: list[dict] = []
    layout = detect_layout(ship_root)
    skill_rel = layout["skill_rel"]
    packs_rel = layout["packs_rel"]
    is_full_repo = (ship_root / skill_rel / "scripts").is_dir()

    core_total_lines = 0
    core_total_bytes = 0

    expected_budget_map = {
        f"{skill_rel}/{sub}": lim for sub, lim in CORE_RELATIVE_BUDGETS.items()
    }

    # 1. Explicit core skill files
    for rel_posix, (max_lines, max_bytes) in expected_budget_map.items():
        fpath = ship_root / rel_posix
        if not fpath.is_file():
            if is_full_repo:
                errors.append(f"[SKILL_BUDGET_MISSING] 缺少核心技能文档：{rel_posix}")
            continue
        lines, size_b = measure_doc(fpath)
        core_total_lines += lines
        core_total_bytes += size_b
        metrics.append({
            "file": rel_posix,
            "lines": lines,
            "max_lines": max_lines,
            "bytes": size_b,
            "max_bytes": max_bytes,
        })
        if lines > max_lines or size_b > max_bytes:
            errors.append(
                f"[SKILL_BUDGET_EXCEEDED] 技能体积预算超标：{rel_posix} "
                f"（当前 {lines} 行 / {size_b}B，上限 {max_lines} 行 / {max_bytes}B）"
            )

    # 2. Any additional reference files under <skill>/references/
    refs_dir = ship_root / skill_rel / "references"
    if refs_dir.is_dir():
        for extra in sorted(refs_dir.rglob("*")):
            if not extra.is_file() or extra.name == ".DS_Store":
                continue
            rel_posix = extra.relative_to(ship_root).as_posix()
            if rel_posix in expected_budget_map:
                continue
            max_lines, max_bytes = DEFAULT_REF_BUDGET
            lines, size_b = measure_doc(extra)
            core_total_lines += lines
            core_total_bytes += size_b
            metrics.append({
                "file": rel_posix,
                "lines": lines,
                "max_lines": max_lines,
                "bytes": size_b,
                "max_bytes": max_bytes,
            })
            if lines > max_lines or size_b > max_bytes:
                errors.append(
                    f"[SKILL_BUDGET_EXCEEDED] 新增引用文档体积超标：{rel_posix} "
                    f"（当前 {lines} 行 / {size_b}B，上限 {max_lines} 行 / {max_bytes}B）"
                )

    # 3. Aggregate core skill bundle budget
    max_tot_lines, max_tot_bytes = CORE_SKILL_TOTAL_BUDGET
    total_label = "TOTAL(ship core docs)" if layout["mode"] == "oss" else "TOTAL(ship-mac core docs)"
    metrics.append({
        "file": total_label,
        "lines": core_total_lines,
        "max_lines": max_tot_lines,
        "bytes": core_total_bytes,
        "max_bytes": max_tot_bytes,
    })
    if core_total_lines > max_tot_lines or core_total_bytes > max_tot_bytes:
        errors.append(
            f"[SKILL_BUDGET_EXCEEDED] 核心技能文档总包体积超标："
            f"当前 {core_total_lines} 行 / {core_total_bytes}B，总上限 {max_tot_lines} 行 / {max_tot_bytes}B"
        )

    # 4. Subagent prompts under .agents/agents/
    agents_dir = ship_root / ".agents/agents"
    if agents_dir.is_dir():
        max_lines, max_bytes = AGENT_PROMPT_BUDGET
        for ag_file in sorted(agents_dir.glob("*.md")):
            rel_posix = ag_file.relative_to(ship_root).as_posix()
            lines, size_b = measure_doc(ag_file)
            metrics.append({
                "file": rel_posix,
                "lines": lines,
                "max_lines": max_lines,
                "bytes": size_b,
                "max_bytes": max_bytes,
            })
            if lines > max_lines or size_b > max_bytes:
                errors.append(
                    f"[SKILL_BUDGET_EXCEEDED] 子代理提示词体积超标：{rel_posix} "
                    f"（当前 {lines} 行 / {size_b}B，上限 {max_lines} 行 / {max_bytes}B）"
                )

    # 5. Optional domain packs markdown docs
    packs_dir = ship_root / packs_rel
    if packs_dir.is_dir():
        max_lines, max_bytes = DOMAIN_PACK_DOC_BUDGET
        for dp_doc in sorted(packs_dir.rglob("*.md")):
            rel_posix = dp_doc.relative_to(ship_root).as_posix()
            lines, size_b = measure_doc(dp_doc)
            metrics.append({
                "file": rel_posix,
                "lines": lines,
                "max_lines": max_lines,
                "bytes": size_b,
                "max_bytes": max_bytes,
            })
            if lines > max_lines or size_b > max_bytes:
                errors.append(
                    f"[SKILL_BUDGET_EXCEEDED] 领域包文档体积超标：{rel_posix} "
                    f"（当前 {lines} 行 / {size_b}B，上限 {max_lines} 行 / {max_bytes}B）"
                )

    return errors, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="SHIP repository or exported OSS bundle root")
    parser.add_argument("--check", action="store_true", help="Run all SSOT, hygiene & skill size budget checks")
    parser.add_argument("--sync-cards", action="store_true", help="Regenerate 18 cards & index from stages.txt")
    parser.add_argument("--sync-integrations", action="store_true", help="Sync integrations template to .agents/")
    parser.add_argument("--report-budgets", action="store_true", help="Print skill size budget utilization table")
    args = parser.parse_args()

    if args.root:
        ship_root = Path(args.root).resolve()
    else:
        parent2 = Path(__file__).resolve().parents[1]
        ship_root = parent2 if (parent2 / "skills/ship/SKILL.md").is_file() else Path(__file__).resolve().parents[2]

    if args.sync_cards:
        errs = check_or_sync_cards(ship_root, sync=True)
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] 已从 stages.txt 同步 18 张阶段卡与分类索引")

    if args.sync_integrations:
        errs = check_or_sync_integrations(ship_root, sync=True)
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] 已从 integrations/antigravity 同步 .agents 原生配置")

    if args.report_budgets:
        _, metrics = check_skill_size_budgets(ship_root)
        for m in metrics:
            pct = round(m["bytes"] * 100.0 / m["max_bytes"], 1) if m["max_bytes"] else 0.0
            print(
                f"[BUDGET] {m['file']}: {m['lines']}/{m['max_lines']} lines | "
                f"{m['bytes']}/{m['max_bytes']} bytes ({pct}%)"
            )

    if args.check or not (args.sync_cards or args.sync_integrations or args.report_budgets):
        all_errors = []
        all_errors.extend(check_or_sync_cards(ship_root, sync=False))
        all_errors.extend(check_markdown_links(ship_root))
        all_errors.extend(check_or_sync_integrations(ship_root, sync=False))
        all_errors.extend(check_open_source_hygiene(ship_root))
        budget_errs, _ = check_skill_size_budgets(ship_root)
        all_errors.extend(budget_errs)
        if all_errors:
            for e in all_errors:
                print(f"[FAIL] {e}", file=sys.stderr)
            return 1
        print("[OK] SSOT 18 阶段卡、Markdown 相对链接、Antigravity 镜像、开源洁净度与技能体积预算校验全部通过")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
