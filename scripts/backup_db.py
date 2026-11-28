"""Create a timestamped SQLite backup.

Usage::

    python scripts/backup_db.py
    python scripts/backup_db.py --db data/campus_trade.db --out data/backups

Schedule this script daily with Windows Task Scheduler to satisfy the
"daily backup" reliability requirement (REQ-021).  The script uses SQLite's
online backup API, so it can run while the desktop client is open.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# pylint: disable=wrong-import-position
from campus_trade.data.database import Database  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Run the backup and print the resulting path.

    Args:
        argv: Optional argument list.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description="备份校园易物 SQLite 数据库")
    parser.add_argument(
        "--db",
        type=Path,
        default=PROJECT_ROOT / "data" / "campus_trade.db",
        help="数据库文件路径",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "data" / "backups",
        help="备份目录",
    )
    args = parser.parse_args(argv)
    if not args.db.is_file():
        print(f"数据库不存在：{args.db}", file=sys.stderr)
        return 1
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = args.out / f"campus_trade_{timestamp}.db"
    path = Database(args.db).backup(destination)
    print(f"备份完成：{path}（{path.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
