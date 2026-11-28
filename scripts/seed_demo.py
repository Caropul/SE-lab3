"""Seed the demo dataset into the default database without starting the GUI."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# pylint: disable=wrong-import-position
from campus_trade.config import AppConfig  # noqa: E402
from campus_trade.services.context import AppContext  # noqa: E402


def main() -> int:
    """Create the admin account and demo data when needed."""
    config = AppConfig(
        data_dir=PROJECT_ROOT / "data",
        db_path=PROJECT_ROOT / "data" / "campus_trade.db",
        use_demo_seed=True,
        dev_mode=True,
    )
    context = AppContext.build(config)
    with context.db.reader() as connection:
        users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        products = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    print(f"数据库：{config.db_path}")
    print(f"用户：{users}，商品：{products}")
    print("演示账号：林小满 13800000001 / 张三 13800000002 / 李四 13800000003")
    print("管理员：18800000000（验证码在开发模式的登录界面显示）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
