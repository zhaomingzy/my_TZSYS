"""Maintain traceable, generated portions of the project knowledge base.

The script deliberately updates only content between the AUTO GENERATED markers.
Everything outside those markers remains owned by a human author.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
AUTO_START = "<!-- AUTO GENERATED START -->"
AUTO_END = "<!-- AUTO GENERATED END -->"
SOURCE_SUFFIXES = {".py", ".ps1", ".mjs", ".sql"}
SKIP_PARTS = {".git", ".venv", "__pycache__", "build", "dist", "release", "data", "vendor", "staging"}


def project_files():
    """Return tracked-source candidates while excluding generated/runtime trees."""
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        if any(part in SKIP_PARTS for part in path.relative_to(ROOT).parts):
            continue
        files.append(path)
    return sorted(files, key=lambda item: item.relative_to(ROOT).as_posix().lower())


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def replace_auto_block(path: Path, generated: str, heading: str = "自动维护区域") -> bool:
    """Replace one generated block, preserving every manually maintained byte."""
    original = read_text(path) if path.exists() else f"# {path.stem}\n"
    block = f"{AUTO_START}\n{generated.rstrip()}\n{AUTO_END}"
    pattern = re.compile(re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), re.DOTALL)
    if pattern.search(original):
        updated = pattern.sub(lambda _match: block, original, count=1)
    else:
        updated = f"{original.rstrip()}\n\n## {heading}\n\n{block}\n"
    if updated == original:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def render_tree() -> str:
    grouped = defaultdict(list)
    for path in project_files():
        rel = relative(path)
        parent = str(Path(rel).parent).replace(".", "项目根目录")
        grouped[parent].append(Path(rel).name)
    lines = ["```text"]
    for parent in sorted(grouped, key=str.lower):
        lines.append(f"{parent}/")
        lines.extend(f"  - {name}" for name in grouped[parent])
    lines.append("```")
    return "\n".join(lines)


def python_symbols():
    symbols = []
    imports = defaultdict(set)
    for path in project_files():
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(read_text(path), filename=str(path))
        except SyntaxError as error:
            symbols.append((relative(path), "解析失败", f"{error.msg} (第 {error.lineno} 行)"))
            continue
        names = []
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                kind = "类" if isinstance(node, ast.ClassDef) else "函数"
                names.append(f"{kind} `{node.name}`")
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("src"):
                imports[relative(path)].add(node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("src"):
                        imports[relative(path)].add(alias.name)
        if names:
            symbols.append((relative(path), "；".join(names), ""))
    return symbols, imports


def render_code_index() -> str:
    symbols, imports = python_symbols()
    lines = ["本区由 `python scripts/update_project_docs.py` 生成；不要在标记内手工编辑。", "", "### 目录与文件索引", "", render_tree(), "", "### 核心类与函数", ""]
    lines.append("| 文件 | 公共符号 |")
    lines.append("|---|---|")
    lines.extend(f"| `{path}` | {names} |" for path, names, _ in symbols)
    lines.extend(["", "### 本地 Python 依赖", ""])
    if imports:
        lines.append("| 文件 | 依赖模块 |")
        lines.append("|---|---|")
        lines.extend(f"| `{path}` | {', '.join(f'`{item}`' for item in sorted(values))} |" for path, values in sorted(imports.items()))
    else:
        lines.append("未检测到 `src` 内部导入。")
    return "\n".join(lines)


def schema_tables():
    schema = read_text(ROOT / "db_schema.sql")
    pattern = re.compile(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+(\w+)\s*\((.*?)\);", re.IGNORECASE | re.DOTALL)
    tables = []
    for table, body in pattern.findall(schema):
        columns = []
        for raw_line in body.splitlines():
            line = raw_line.strip().rstrip(",")
            if not line or line.upper().startswith(("FOREIGN KEY", "UNIQUE", "CHECK", "CONSTRAINT", "PRIMARY KEY")):
                continue
            match = re.match(r"(\w+)\s+([^\s,]+)", line)
            if match:
                columns.append(f"`{match.group(1)}` {match.group(2)}")
        tables.append((table, columns))
    return tables


def render_database_inventory() -> str:
    tables = schema_tables()
    lines = ["此清单从 `db_schema.sql` 提取，用于发现 Schema 变化；迁移决策和字段业务含义仍由人工维护。", "", f"- 检测到 **{len(tables)}** 张建表语句。", "", "| 表 | 检测到的字段 |", "|---|---|"]
    for table, columns in tables:
        display = "<br>".join(columns) or "（未解析字段）"
        lines.append(f"| `{table}` | {display} |")
    return "\n".join(lines)


def render_interface_inventory() -> str:
    symbols, _ = python_symbols()
    interfaces = [(path, names) for path, names, _ in symbols if path.startswith(("src/services/", "src/models/", "src/runtime_paths.py"))]
    lines = ["以下为 Python 内部调用面，不代表对外 HTTP API。参数、返回值与业务语义由本文件人工章节维护。", "", "| 模块 | 可调用入口 |", "|---|---|"]
    lines.extend(f"| `{path}` | {names} |" for path, names in interfaces)
    return "\n".join(lines)


def render_knowledge_status(document_role: str, paths: list[str]) -> str:
    """Provide every core document a traceable, non-destructive update point."""
    return "\n".join([
        f"生成日期：{date.today().isoformat()}",
        f"- 文档角色：{document_role}",
        "- 自动维护范围：仅更新本标记区；业务结论、版本决策和验收记录保留为人工内容。",
        f"- 当前待提交业务相关变更：{len(paths)} 个；详见 [开发摘要](开发摘要.md)。",
        "- 事实基线：`main.py`、`src/`、`db_schema.sql`、`tests/` 与构建脚本。",
    ])


def git_output(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-c", "core.quotePath=false", *args],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
        ).rstrip("\r\n")
    except (OSError, subprocess.CalledProcessError):
        return ""


def changed_files(staged: bool) -> list[str]:
    args = ["diff", "--cached", "--name-status"] if staged else ["diff", "--name-status", "HEAD"]
    result = []
    for line in git_output(*args).splitlines():
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            result.append(parts[-1].replace("\\", "/"))
    if staged:
        return sorted(set(result))
    for line in git_output("status", "--porcelain=1", "--untracked-files=all").splitlines():
        if len(line) < 4:
            continue
        path = line[3:].replace("\\", "/")
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[-1]
        result.append(path)
    return sorted(set(result))


def relevant_changes(staged: bool) -> list[str]:
    ignored_prefixes = ("docs/", ".githooks/")
    ignored_files = {
        "CHANGELOG.md", "AI_CONTEXT.md", "PROJECT_CONTEXT.md",
        "scripts/update_project_docs.py",
    }
    ignored_suffixes = {".xlsx", ".xls", ".docx", ".pdf", ".lnk", ".ini"}
    # Recovery scratch files are intentionally left outside the knowledge-base
    # signal until their owner decides whether they belong in the project.
    ignored_name_prefixes = ("temp_",)
    return [
        path
        for path in changed_files(staged)
        if not path.startswith(ignored_prefixes)
        and path not in ignored_files
        and Path(path).suffix.lower() not in ignored_suffixes
        and not Path(path).name.lower().startswith(ignored_name_prefixes)
    ]


def classify_changes(paths: list[str]) -> list[str]:
    categories = []
    if any(path == "db_schema.sql" or path.startswith("src/models/db_") for path in paths):
        categories.append("数据库模型或迁移实现")
    if any(path.startswith(("src/services/", "src/models/", "src/runtime_paths.py")) for path in paths):
        categories.append("内部接口或业务服务")
    if any(path.startswith(("src/views/", "src/qt_app/", "main")) for path in paths):
        categories.append("桌面端功能或界面")
    if any(path.startswith(("scripts/", "packaging/", "requirements")) for path in paths):
        categories.append("工程化、依赖或交付链路")
    if any(path.startswith("tests/") for path in paths):
        categories.append("自动化测试")
    return categories or ["项目结构或维护资料"]


def render_change_summary(paths: list[str]) -> str:
    categories = classify_changes(paths)
    files = paths or ["本次未检测到业务、Schema、接口或工程文件变化。"]
    lines = [f"生成日期：{date.today().isoformat()}", "", "### 变更类型", ""]
    lines.extend(f"- {item}" for item in categories)
    lines.extend(["", "### 变更文件", ""])
    lines.extend(f"- `{item}`" if item != files[0] or paths else f"- {item}" for item in files)
    lines.extend(["", "### 文档维护提示", "", "- 自动索引已根据当前工作树刷新。", "- 业务规则、字段释义、版本号和验收结论需由负责人补充到人工维护区域。"])
    return "\n".join(lines)


def render_project_context(paths: list[str], staged: bool) -> str:
    # During pre-commit, HEAD is the parent of the commit being created.  For a
    # normal post-commit refresh/check, HEAD^ is that same documented baseline.
    revision = "HEAD" if staged else "HEAD^"
    head = git_output("rev-parse", "--short", revision) or git_output("rev-parse", "--short", "HEAD") or "尚无 Git 提交"
    lines = [
        "以下信息由工具生成，帮助 AI 判断当前代码基线；业务判断以人工维护章节为准。",
        "",
        f"- 当前 Git 基线：`{head}`",
        f"- Python 源文件：{len([path for path in project_files() if path.suffix == '.py'])} 个",
        f"- 数据表：{len(schema_tables())} 张（来自 `db_schema.sql`）",
        f"- 待提交业务相关文件：{len(paths)} 个",
        "",
        "最近变更摘要：",
    ]
    lines.extend(f"- `{path}`" for path in paths[:20]) if paths else lines.append("- 当前未检测到业务相关变更。")
    return "\n".join(lines)


def render_changelog(paths: list[str]) -> str:
    lines = [f"更新日期：{date.today().isoformat()}", "", "### 待发布变更摘要", ""]
    for category in classify_changes(paths):
        lines.append(f"- {category}")
    lines.extend(["", "### 涉及文件", ""])
    lines.extend(f"- `{path}`" for path in paths) if paths else lines.append("- 当前无待发布的业务相关变更。")
    lines.extend(["", "发布时请将本区内容人工整理到对应版本标题下；该动作不由脚本自动完成。"])
    return "\n".join(lines)


def ensure_changelog() -> Path:
    path = ROOT / "CHANGELOG.md"
    if not path.exists():
        path.write_text(
            "# 变更记录\n\n"
            "本文件记录项目的长期演进。自动工具仅维护“待发布”自动区域；已发布版本由人工归档，避免覆盖发布说明。\n\n"
            "## [Unreleased]\n\n"
            f"{AUTO_START}\n{AUTO_END}\n\n"
            "## 已发布版本\n\n"
            "- 暂无人工归档的发布记录。\n",
            encoding="utf-8",
            newline="\n",
        )
    return path


def update(staged: bool, check: bool) -> int:
    changed = relevant_changes(staged)
    operations = [
        (DOCS / "01-产品设计文档.md", render_knowledge_status("产品定位、目标用户与业务流程", changed), "自动维护：知识库状态"),
        (DOCS / "02-架构设计文档.md", render_knowledge_status("系统、技术架构与演进边界", changed), "自动维护：知识库状态"),
        (DOCS / "06-代码索引.md", render_code_index(), "自动维护区域"),
        (DOCS / "03-数据库设计文档.md", render_database_inventory(), "自动生成：Schema 清单"),
        (DOCS / "04-模块设计文档.md", render_knowledge_status("功能模块、职责与依赖关系", changed), "自动维护：知识库状态"),
        (DOCS / "05-接口文档.md", render_interface_inventory(), "自动生成：内部接口索引"),
        (DOCS / "07-部署文档.md", render_knowledge_status("开发、运行、部署与交付链路", changed), "自动维护：知识库状态"),
        (DOCS / "08-开发规范.md", render_knowledge_status("代码、Git 与 AI 协作规范", changed), "自动维护：知识库状态"),
        (DOCS / "09-项目待办清单.md", render_knowledge_status("当前任务、优先级与后续规划", changed), "自动维护：知识库状态"),
        (DOCS / "10-项目上下文.md", render_project_context(changed, staged), "自动生成：当前工程基线"),
        (ROOT / "PROJECT_CONTEXT.md", render_project_context(changed, staged), "自动维护区域"),
        (DOCS / "开发摘要.md", render_change_summary(changed), "自动生成：本次开发摘要"),
        (ensure_changelog(), render_changelog(changed), "待发布自动摘要"),
    ]
    stale = []
    for path, generated, heading in operations:
        before = read_text(path) if path.exists() else ""
        marker_present = AUTO_START in before and AUTO_END in before
        if check:
            expected = before
            block = f"{AUTO_START}\n{generated.rstrip()}\n{AUTO_END}"
            if marker_present:
                expected = re.sub(
                    re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END),
                    lambda _match: block,
                    before,
                    count=1,
                    flags=re.DOTALL,
                )
            else:
                expected = f"{before.rstrip()}\n\n## {heading}\n\n{block}\n"
            if expected != before:
                stale.append(relative(path))
        else:
            replace_auto_block(path, generated, heading)
    if check and stale:
        print("项目知识库需要更新：" + ", ".join(stale))
        return 1
    print("项目知识库已更新。" if not check else "项目知识库已是最新状态。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="根据 Git 暂存区生成本次提交摘要")
    parser.add_argument("--check", action="store_true", help="仅检查自动区域是否过期，不写文件")
    args = parser.parse_args()
    return update(staged=args.staged, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
