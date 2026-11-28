"""Factories used across the test suite."""

from __future__ import annotations

from campus_trade.domain.enums import ProductStatus, ReservationStatus
from campus_trade.domain.models import Product, ProductInput, Reservation, User
from campus_trade.services.context import AppContext


def make_product(
    ctx: AppContext,
    seller: User,
    *,
    admin: User | None = None,
    submit: bool = True,
    approve: bool = True,
    title: str = "九成新机械键盘",
    price: float = 199.0,
    original_price: float | None = None,
    description: str = "自用键盘，功能完好，可在校内当面交易。",
    category: str = "数码",
    condition: str = "几乎全新",
    campus: str = "南京大学仙林校区",
    trade_location: str = "杜厦图书馆门口",
    images: tuple[str, ...] = ("placeholder://keyboard",),
) -> Product:
    """Create (and optionally publish) a product for a test."""
    payload = ProductInput(
        title=title,
        price=price,
        original_price=original_price,
        description=description,
        category=category,
        condition=condition,
        campus=campus,
        trade_location=trade_location,
        images=images,
    )
    product = ctx.products.create_product(seller, payload, submit=submit)
    if submit and approve:
        assert admin is not None, "approving a listing requires an administrator"
        product = ctx.products.admin_approve(admin, product.product_id)
    return product


def make_reserved(
    ctx: AppContext,
    seller: User,
    buyer: User,
    **product_kwargs: object,
) -> tuple[Product, Reservation]:
    """Create a published product and confirm one buyer's reservation."""
    product = make_product(ctx, seller, **product_kwargs)
    reservation = ctx.reservations.reserve(buyer, product.product_id)
    ctx.reservations.confirm(seller, reservation.reservation_id)
    reservations = ctx.reservations.list_mine(buyer)
    return get_product(ctx, product.product_id), reservations[0]


def get_product(ctx: AppContext, product_id: str) -> Product:
    """Read a product row bypassing visibility rules (test helper)."""
    with ctx.db.reader() as connection:
        product = ctx.products_repo.get(connection, product_id)
    assert product is not None
    return product


def status_of(ctx: AppContext, product_id: str) -> ProductStatus:
    """Return the persisted status of a product."""
    return get_product(ctx, product_id).status


def confirmed_reservation(
    ctx: AppContext,
    buyer: User,
    product_id: str,
) -> Reservation | None:
    """Return the confirmed reservation of a buyer for a product."""
    with ctx.db.reader() as connection:
        rows = ctx.reservations_repo.list_for_buyer(connection, buyer.user_id)
    for row in rows:
        if row.product_id == product_id and row.status is ReservationStatus.CONFIRMED:
            return row
    return None
