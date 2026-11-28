"""Count source lines for the lab report.

Run from the project root::

    python scripts/count_lines.py

The script separates core layers, the hand-written Tkinter client, tests and
tooling.  GUI-designer generated code is zero because every widget is written
by hand.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def count_file(path: Path) -> tuple[int, int, int]:
    """Return ``(total, blank, comment)`` line counts for a file.

    Args:
        path: UTF-8 source file.

    Returns:
        Physical line count, blank line count and comment-only line count.
    """
    total = 0
    blank = 0
    comments = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        total += 1
        stripped = line.strip()
        if not stripped:
            blank += 1
        elif stripped.startswith("#"):
            comments += 1
    return total, blank, comments


def collect(paths: list[Path]) -> tuple[int, int, int, int]:
    """Aggregate counts for a set of files.

    Args:
        paths: Files to inspect.

    Returns:
        ``(files, total, blank, comment)`` counts.
    """
    files = 0
    total = 0
    blank = 0
    comments = 0
    for path in paths:
        if not path.is_file():
            continue
        file_total, file_blank, file_comments = count_file(path)
        files += 1
        total += file_total
        blank += file_blank
        comments += file_comments
    return files, total, blank, comments


def main() -> int:
    """Print a Markdown table of source line statistics."""
    core = sorted((PROJECT_ROOT / "campus_trade").rglob("*.py"))
    ui = [path for path in core if "ui" in path.parts]
    non_ui = [path for path in core if "ui" not in path.parts]
    tests = sorted((PROJECT_ROOT / "tests").rglob("*.py"))
    scripts = sorted((PROJECT_ROOT / "scripts").rglob("*.py"))
    entry = [PROJECT_ROOT / "run.py"]

    rows = [
        ("领域/数据/服务层", non_ui),
        ("Tkinter 界面层（手写）", ui),
        ("桌面入口", entry),
        ("单元测试", tests),
        ("工具脚本", scripts),
    ]
    print("| 范围 | 文件数 | 物理行 | 空行 | 注释行 | 有效代码行（约） |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    app_total = 0
    for label, paths in rows:
        files, total, blank, comments = collect(paths)
        code = total - blank - comments
        print(f"| {label} | {files} | {total} | {blank} | {comments} | {code} |")
        if label not in {"单元测试", "工具脚本"}:
            app_total += total
    files, total, blank, comments = collect(core + entry)
    print(
        f"| **应用合计** | {files} | {total} | {blank} | {comments} | {total - blank - comments} |"
    )
    print()
    print(f"应用（campus_trade + run.py）物理行总计：**{app_total}**")
    print("基于 GUI 设计工具自动生成的代码：0 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
