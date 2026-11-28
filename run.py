"""Desktop application entry point.

Usage examples::

    python run.py                  # start with the demo dataset (first run only)
    python run.py --empty          # start with an empty database and an admin account
    python run.py --data-dir D:\\demo

The administrator account is ``18800000000``.  In development mode the login
screen shows the generated verification code and offers one-click demo logins.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from campus_trade.config import AppConfig
from campus_trade.services.context import AppContext
from campus_trade.ui.app import MarketApp


def build_parser() -> argparse.ArgumentParser:
    """Create the command line parser.

    Returns:
        A configured argument parser.
    """
    parser = argparse.ArgumentParser(description="校园二手交易平台桌面版")
    parser.add_argument(
        "--empty",
        action="store_true",
        help="不加载演示数据，仅保留管理员账号",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="数据目录（默认项目根目录下的 data）",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="SQLite 数据库文件路径（覆盖 --data-dir）",
    )
    parser.add_argument(
        "--no-dev",
        action="store_true",
        help="关闭开发模式（不显示验证码）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Start the desktop application.

    Args:
        argv: Optional argument list (defaults to ``sys.argv``).

    Returns:
        Process exit code.
    """
    args = build_parser().parse_args(argv)
    data_dir = (args.data_dir or Path(__file__).resolve().parent / "data").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = (args.db or data_dir / "campus_trade.db").resolve()
    config = AppConfig(
        data_dir=data_dir,
        db_path=db_path,
        dev_mode=not args.no_dev,
        use_demo_seed=not args.empty,
    )
    logging.basicConfig(
        filename=str(data_dir / "app.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        encoding="utf-8",
    )
    try:
        context = AppContext.build(config)
        app = MarketApp(context)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        # Startup must fail with a readable message instead of a traceback window.
        logging.exception("Failed to start application")
        print(f"启动失败：{exc}", file=sys.stderr)
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
