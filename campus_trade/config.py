"""Application configuration for the campus second-hand trading platform.

The module centralises every tunable constant so that services never hard-code
policy values.  Values can be overridden through environment variables, which
makes the application convenient to test and to deploy.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

APP_NAME: Final[str] = "校园易物 CampusTrade"
APP_VERSION: Final[str] = "1.0.0"

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR: Final[Path] = PROJECT_ROOT / "data"
DEFAULT_DB_NAME: Final[str] = "campus_trade.db"

# Business policy -----------------------------------------------------------
PHONE_PATTERN: Final[str] = r"^1[3-9]\d{9}$"
VERIFICATION_CODE_LENGTH: Final[int] = 6
CODE_TTL_SECONDS: Final[int] = 300
CODE_RATE_LIMIT: Final[int] = 5
CODE_RATE_WINDOW_SECONDS: Final[int] = 60

MAX_IMAGES: Final[int] = 6
MAX_IMAGE_BYTES: Final[int] = 5 * 1024 * 1024
MAX_TITLE_LENGTH: Final[int] = 60
MIN_TITLE_LENGTH: Final[int] = 2
MAX_DESCRIPTION_LENGTH: Final[int] = 2000
MAX_PRICE: Final[float] = 999_999.0

VIEW_DEDUPE_SECONDS: Final[int] = 30 * 60
TRADE_CONFIRM_TIMEOUT_HOURS: Final[int] = 72
RECYCLE_RETENTION_DAYS: Final[int] = 30
DEFAULT_PAGE_SIZE: Final[int] = 8
MAX_PAGE_SIZE: Final[int] = 50

# Demo / seed account -------------------------------------------------------
ADMIN_PHONE: Final[str] = "18800000000"
ADMIN_NICKNAME: Final[str] = "平台管理员"
DEMO_CODE_HINT: Final[str] = "开发模式下验证码会直接显示在界面上"

DEMO_SELLER_PHONE: Final[str] = "13800000001"
DEMO_BUYER_A_PHONE: Final[str] = "13800000002"
DEMO_BUYER_B_PHONE: Final[str] = "13800000003"
DEMO_CAMPUS_CODE: Final[str] = "NJU-XL-2024"
DEMO_ACCOUNTS: Final[tuple[tuple[str, str, str], ...]] = (
    (DEMO_SELLER_PHONE, "林小满", "卖家"),
    (DEMO_BUYER_A_PHONE, "张三", "买家"),
    (DEMO_BUYER_B_PHONE, "李四", "买家"),
    (ADMIN_PHONE, ADMIN_NICKNAME, "管理员"),
)

# Reference data ------------------------------------------------------------
CAMPUS_INFO: Final[dict[str, dict[str, object]]] = {
    "南京大学仙林校区": {"school": "南京大学", "distance_km": 0.0},
    "南京师范大学仙林校区": {"school": "南京师范大学", "distance_km": 3.2},
    "南京大学鼓楼校区": {"school": "南京大学", "distance_km": 18.5},
    "东南大学九龙湖校区": {"school": "东南大学", "distance_km": 22.0},
    "南京航空航天大学将军路校区": {"school": "南京航空航天大学", "distance_km": 28.4},
}

CAMPUS_CODES: Final[dict[str, str]] = {
    "NJU-XL-2024": "南京大学仙林校区",
    "NJU-GL-2024": "南京大学鼓楼校区",
    "NJUPT-XL-2024": "南京师范大学仙林校区",
    "SEU-JLH-2024": "东南大学九龙湖校区",
    "NUAA-JJL-2024": "南京航空航天大学将军路校区",
}

CATEGORIES: Final[tuple[str, ...]] = (
    "数码",
    "书籍",
    "生活用品",
    "美妆",
    "运动户外",
    "其他",
)

CONDITIONS: Final[tuple[str, ...]] = (
    "全新",
    "几乎全新",
    "轻微使用痕迹",
    "明显使用痕迹",
)

SORT_OPTIONS: Final[dict[str, str]] = {
    "newest": "最新发布",
    "price_asc": "价格从低到高",
    "price_desc": "价格从高到低",
    "distance": "距离最近",
}


@dataclass(slots=True)
class AppConfig:
    """Runtime configuration.

    Attributes:
        data_dir: Directory that stores the SQLite database and uploads.
        db_path: Absolute path of the SQLite database file.
        code_ttl_seconds: Lifetime of a verification code.
        code_rate_limit: Maximum number of code requests inside the window.
        code_rate_window_seconds: Length of the verification-code rate window.
        view_dedupe_seconds: Window used to de-duplicate product views.
        trade_timeout_hours: Hours before a one-sided trade confirmation freezes.
        page_size: Default page size for list queries.
        dev_mode: When true the verification code is echoed to the caller.
        use_demo_seed: Whether to load demo data on first start.
    """

    data_dir: Path = field(default_factory=lambda: DEFAULT_DATA_DIR)
    db_path: Path | None = None
    code_ttl_seconds: int = CODE_TTL_SECONDS
    code_rate_limit: int = CODE_RATE_LIMIT
    code_rate_window_seconds: int = CODE_RATE_WINDOW_SECONDS
    view_dedupe_seconds: int = VIEW_DEDUPE_SECONDS
    trade_timeout_hours: int = TRADE_CONFIRM_TIMEOUT_HOURS
    page_size: int = DEFAULT_PAGE_SIZE
    dev_mode: bool = True
    use_demo_seed: bool = False

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        if self.db_path is None:
            self.db_path = self.data_dir / DEFAULT_DB_NAME
        self.db_path = Path(self.db_path)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "AppConfig":
        """Build a configuration from environment variables.

        Returns:
            An ``AppConfig`` instance using ``CAMPUS_TRADE_*`` overrides.
        """
        data_dir = Path(os.environ.get("CAMPUS_TRADE_DATA_DIR", DEFAULT_DATA_DIR))
        db_name = os.environ.get("CAMPUS_TRADE_DB_NAME", DEFAULT_DB_NAME)
        dev_mode = os.environ.get("CAMPUS_TRADE_DEV_MODE", "1") != "0"
        return cls(
            data_dir=data_dir,
            db_path=data_dir / db_name,
            dev_mode=dev_mode,
            use_demo_seed=os.environ.get("CAMPUS_TRADE_DEMO", "0") == "1",
        )
