"""Reservation flows and concurrency guarantees (REQ-009/010/015)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from campus_trade.domain.enums import (
    NotificationType,
    ProductStatus,
    ReservationStatus,
)
from campus_trade.domain.errors import (
    ConflictError,
    PermissionDeniedError,
)
from campus_trade.services.context import AppContext
from tests.helpers import get_product, make_product


def _notes(ctx: AppContext, user, kind: NotificationType) -> list:
    """Return notifications of a given kind for a user."""
    return [
        item
        for item in ctx.notifications.list_notifications(user)
        if item.kind is kind
    ]


def test_reserve_creates_pending_application(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A buyer application stays pending and notifies the seller."""
    product = make_product(ctx, seller, admin=admin)
    reservation = ctx.reservations.reserve(buyer, product.product_id, "周六下午可以")
    assert reservation.status is ReservationStatus.PENDING
    assert reservation.note == "周六下午可以"
    assert _notes(ctx, seller, NotificationType.RESERVATION_CREATED)


def test_multiple_buyers_may_apply_for_the_same_product(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """The product stays published while several buyers compete."""
    product = make_product(ctx, seller, admin=admin)
    ctx.reservations.reserve(buyer, product.product_id)
    ctx.reservations.reserve(buyer2, product.product_id)
    with ctx.db.reader() as connection:
        active = ctx.reservations_repo.count_active_for_product(
            connection, product.product_id
        )
    assert active == 2
    assert get_product(ctx, product.product_id).status is ProductStatus.PUBLISHED


def test_seller_confirmation_locks_product_and_cancels_others(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """Only one application survives a seller confirmation."""
    product = make_product(ctx, seller, admin=admin)
    first = ctx.reservations.reserve(buyer, product.product_id)
    ctx.reservations.reserve(buyer2, product.product_id)
    confirmed = ctx.reservations.confirm(seller, first.reservation_id)
    assert confirmed.status is ReservationStatus.CONFIRMED
    assert get_product(ctx, product.product_id).status is ProductStatus.RESERVED
    with ctx.db.reader() as connection:
        rows = ctx.reservations_repo.list_for_product(
            connection, product.product_id
        )
    statuses = {row.buyer_id: row.status for row in rows}
    assert statuses[buyer.user_id] is ReservationStatus.CONFIRMED
    assert statuses[buyer2.user_id] is ReservationStatus.CANCELLED
    assert _notes(ctx, buyer2, NotificationType.RESERVATION_REJECTED)


def test_buyer_can_cancel_pending_application(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A pending application can be withdrawn by its buyer."""
    product = make_product(ctx, seller, admin=admin)
    reservation = ctx.reservations.reserve(buyer, product.product_id)
    cancelled = ctx.reservations.cancel(buyer, reservation.reservation_id)
    assert cancelled.status is ReservationStatus.CANCELLED
    assert get_product(ctx, product.product_id).status is ProductStatus.PUBLISHED


def test_seller_cancel_reopens_product_and_invites_previous_applicants(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """Cancelling a confirmed deal releases the item and notifies losers."""
    product = make_product(ctx, seller, admin=admin)
    first = ctx.reservations.reserve(buyer, product.product_id)
    ctx.reservations.reserve(buyer2, product.product_id)
    ctx.reservations.confirm(seller, first.reservation_id)
    ctx.reservations.cancel(seller, first.reservation_id)
    assert get_product(ctx, product.product_id).status is ProductStatus.PUBLISHED
    reopened = _notes(ctx, buyer2, NotificationType.RESERVATION_REOPENED)
    assert reopened
    assert "重新" in reopened[0].title


def test_reservation_of_own_product_is_forbidden(
    ctx: AppContext, seller, admin
) -> None:
    """Sellers cannot reserve their own items."""
    product = make_product(ctx, seller, admin=admin)
    with pytest.raises(PermissionDeniedError, match="自己"):
        ctx.reservations.reserve(seller, product.product_id)


def test_duplicate_active_application_is_rejected(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """One buyer cannot hold two active applications for one product."""
    product = make_product(ctx, seller, admin=admin)
    ctx.reservations.reserve(buyer, product.product_id)
    with pytest.raises(ConflictError, match="重复"):
        ctx.reservations.reserve(buyer, product.product_id)


def test_seller_can_reject_application(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Rejected applications notify the buyer and keep the item on sale."""
    product = make_product(ctx, seller, admin=admin)
    reservation = ctx.reservations.reserve(buyer, product.product_id)
    ctx.reservations.reject(seller, reservation.reservation_id)
    assert get_product(ctx, product.product_id).status is ProductStatus.PUBLISHED
    assert _notes(ctx, buyer, NotificationType.RESERVATION_REJECTED)


def test_buyer_cannot_confirm_reservation(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Only the seller can confirm an application."""
    product = make_product(ctx, seller, admin=admin)
    reservation = ctx.reservations.reserve(buyer, product.product_id)
    with pytest.raises(PermissionDeniedError):
        ctx.reservations.confirm(buyer, reservation.reservation_id)


def test_second_confirmation_conflicts(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """After the first confirmation the other applications are closed."""
    product = make_product(ctx, seller, admin=admin)
    first = ctx.reservations.reserve(buyer, product.product_id)
    second = ctx.reservations.reserve(buyer2, product.product_id)
    ctx.reservations.confirm(seller, first.reservation_id)
    with pytest.raises(ConflictError):
        ctx.reservations.confirm(seller, second.reservation_id)


def test_ten_concurrent_confirmations_only_one_wins(
    ctx: AppContext, seller, admin, user_factory
) -> None:
    """REQ-015: concurrent confirmations must never create dirty state."""
    product = make_product(ctx, seller, admin=admin)
    reservations = []
    for index in range(10):
        buyer = user_factory(f"1391000{index:04d}", f"并发买家{index}")
        reservations.append(ctx.reservations.reserve(buyer, product.product_id))
    reservation_ids = [item.reservation_id for item in reservations]

    def attempt(reservation_id: str) -> bool:
        try:
            ctx.reservations.confirm(seller, reservation_id)
            return True
        except ConflictError:
            return False

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, reservation_ids))

    assert sum(results) == 1
    assert get_product(ctx, product.product_id).status is ProductStatus.RESERVED
    with ctx.db.reader() as connection:
        confirmed = connection.execute(
            """
            SELECT COUNT(*) AS total FROM reservations
             WHERE product_id = ? AND status = 'confirmed'
            """,
            (product.product_id,),
        ).fetchone()
        assert confirmed["total"] == 1
        dirty = connection.execute(
            """
            SELECT COUNT(*) AS total FROM reservations
             WHERE product_id = ? AND status = 'pending'
            """,
            (product.product_id,),
        ).fetchone()
        assert dirty["total"] == 0
