"""Shared pytest fixtures: isolated database and ready-made accounts."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from campus_trade.config import CAMPUS_INFO, AppConfig
from campus_trade.domain.enums import UserRole, UserStatus
from campus_trade.domain.models import User
from campus_trade.services.context import AppContext
from campus_trade.utils import new_id, utcnow

DEFAULT_CAMPUS = "南京大学仙林校区"


@pytest.fixture(name="config")
def config_fixture() -> AppConfig:
    """Return a configuration backed by a throw-away SQLite file.

    The directory is created inside the workspace so that it remains writable
    under restrictive Windows sandboxes (the pytest tmpdir plugin is disabled
    in ``pyproject.toml`` for the same reason).
    """
    work_dir = Path(".tmp") / "pytest-work" / uuid.uuid4().hex
    work_dir.mkdir(parents=True, exist_ok=True)
    return AppConfig(
        data_dir=work_dir,
        db_path=work_dir / "test.db",
        dev_mode=True,
        use_demo_seed=False,
        code_ttl_seconds=300,
        code_rate_limit=5,
        code_rate_window_seconds=60,
        trade_timeout_hours=72,
    )


@pytest.fixture(name="ctx")
def context_fixture(config: AppConfig) -> AppContext:
    """Build a fully wired application context."""
    return AppContext.build(config)


@pytest.fixture(name="admin")
def admin_fixture(ctx: AppContext) -> User:
    """Return the bootstrap administrator."""
    with ctx.db.reader() as connection:
        user = ctx.users_repo.get_by_phone(connection, "18800000000")
    assert user is not None
    return user


@pytest.fixture(name="user_factory")
def user_factory_fixture(
    ctx: AppContext,
) -> Callable[..., User]:
    """Return a factory that inserts accounts directly for fast tests."""

    def make_user(
        phone: str,
        nickname: str,
        role: UserRole = UserRole.BUYER,
        *,
        certified: bool = False,
        campus: str | None = DEFAULT_CAMPUS,
    ) -> User:
        school = str(CAMPUS_INFO[campus]["school"]) if campus else None
        user = User(
            user_id=new_id("usr"),
            phone=phone,
            nickname=nickname,
            role=role,
            campus=campus,
            school=school,
            is_certified=certified,
            status=UserStatus.ACTIVE,
            created_at=utcnow(),
        )
        with ctx.db.transaction() as connection:
            ctx.users_repo.insert(connection, user)
        return user

    return make_user


@pytest.fixture(name="seller")
def seller_fixture(user_factory: Callable[..., User]) -> User:
    """Return a certified seller."""
    return user_factory(
        "13900000001", "卖家甲", UserRole.SELLER, certified=True
    )


@pytest.fixture(name="buyer")
def buyer_fixture(user_factory: Callable[..., User]) -> User:
    """Return a buyer."""
    return user_factory("13900000002", "买家甲", UserRole.BUYER)


@pytest.fixture(name="buyer2")
def buyer2_fixture(user_factory: Callable[..., User]) -> User:
    """Return a second buyer for competing-reservation scenarios."""
    return user_factory("13900000003", "买家乙", UserRole.BUYER)
