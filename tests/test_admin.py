"""Moderation, bans, reports and audit-log tests (REQ-006/017)."""

from __future__ import annotations

import sqlite3

import pytest

from campus_trade.domain.enums import (
    NotificationType,
    ProductStatus,
    ReportStatus,
    UserRole,
    ViolationLevel,
)
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import ProductInput
from campus_trade.services.context import AppContext
from tests.helpers import get_product, make_product


def test_review_queue_requires_admin(ctx: AppContext, buyer) -> None:
    """Sellers and buyers cannot read the moderation queue."""
    with pytest.raises(PermissionDeniedError):
        ctx.products.review_queue(buyer)


def test_audit_record_contains_required_fields(
    ctx: AppContext, seller, admin
) -> None:
    """REQ-017 requires operator, action, target, before/after and result."""
    product = make_product(ctx, seller, admin=admin)
    logs = ctx.audit.list_logs(admin, keyword=product.product_id)
    assert logs.total >= 1
    record = next(log for log in logs.items if log.action == "product_approve")
    assert record.operator_id == admin.user_id
    assert record.target_type == "product"
    assert record.target_id == product.product_id
    assert record.before_state == "pending"
    assert record.after_state == "published"
    assert record.result == "success"


def test_audit_logs_are_append_only(ctx: AppContext, seller, admin) -> None:
    """The database triggers reject updates and deletes of audit rows."""
    make_product(ctx, seller, admin=admin)
    with pytest.raises(sqlite3.DatabaseError):
        with ctx.db.transaction() as connection:
            connection.execute("UPDATE audit_logs SET result = 'tampered'")
    with pytest.raises(sqlite3.DatabaseError):
        with ctx.db.transaction() as connection:
            connection.execute("DELETE FROM audit_logs")


def test_ban_user_removes_products_from_sale(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A ban stops seller permissions and hides published listings."""
    product = make_product(ctx, seller, admin=admin)
    banned = ctx.admin.ban_user(admin, seller.user_id, "多次发布违规商品")
    assert banned.status.value == "banned"
    assert get_product(ctx, product.product_id).status is ProductStatus.OFFLINE
    with pytest.raises(PermissionDeniedError):
        ctx.products.list_my_products(seller)
    with pytest.raises(NotFoundError):
        ctx.products.get_detail(buyer, product.product_id)


def test_unban_restores_account(ctx: AppContext, seller, admin) -> None:
    """Unbanning reactivates the account but does not republish products."""
    product = make_product(ctx, seller, admin=admin)
    ctx.admin.ban_user(admin, seller.user_id, "临时封禁测试")
    restored = ctx.admin.unban_user(admin, seller.user_id)
    assert restored.status.value == "active"
    assert get_product(ctx, product.product_id).status is ProductStatus.OFFLINE


def test_admin_cannot_ban_self_or_other_admin(
    ctx: AppContext, admin, user_factory
) -> None:
    """Administrator accounts are protected from bans."""
    with pytest.raises(ValidationError, match="自己"):
        ctx.admin.ban_user(admin, admin.user_id, "测试自我封禁")
    other_admin = user_factory(
        "13900000088", "管理员乙", UserRole.ADMIN, certified=True
    )
    with pytest.raises(PermissionDeniedError):
        ctx.admin.ban_user(admin, other_admin.user_id, "测试封禁管理员")


def test_ban_is_not_repeatable(ctx: AppContext, seller, admin) -> None:
    """A second ban request is a conflict, not a silent overwrite."""
    ctx.admin.ban_user(admin, seller.user_id, "违规行为一")
    with pytest.raises(ConflictError):
        ctx.admin.ban_user(admin, seller.user_id, "违规行为二")


def test_minor_violation_allows_seller_to_fix(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Minor violations move the listing to violated and allow rework."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.admin_violate(
        admin,
        product.product_id,
        level=ViolationLevel.MINOR,
        reason="商品分类填写错误",
    )
    assert get_product(ctx, product.product_id).status is ProductStatus.VIOLATED
    with pytest.raises(NotFoundError):
        ctx.products.get_detail(buyer, product.product_id)
    context = ctx.products.get_detail(seller, product.product_id)
    assert context.violation_reason == "商品分类填写错误"
    edited = ctx.products.update_product(
        seller,
        product.product_id,
        ProductInput(
            title=product.title,
            price=product.price,
            original_price=product.original_price,
            description=product.description + " 已重新选择正确分类。",
            category="生活用品",
            condition=product.condition,
            campus=product.campus,
            trade_location=product.trade_location,
            images=product.images,
        ),
    )
    assert edited.status is ProductStatus.DRAFT
    resubmitted = ctx.products.submit_for_review(seller, product.product_id)
    assert resubmitted.status is ProductStatus.PENDING


def test_severe_violation_deletes_product_but_keeps_evidence(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Severe violations irreversibly delete content but keep logs/notices."""
    product = make_product(ctx, seller, admin=admin, title="违禁商品")
    ctx.products.admin_violate(
        admin,
        product.product_id,
        level=ViolationLevel.SEVERE,
        reason="疑似诈骗，严重违规",
    )
    with ctx.db.reader() as connection:
        assert ctx.products_repo.get(connection, product.product_id) is None
    notes = ctx.notifications.list_notifications(seller)
    assert any(item.kind is NotificationType.PRODUCT_VIOLATED for item in notes)
    logs = ctx.audit.list_logs(admin, keyword=product.product_id)
    assert any(log.action == "product_force_delete" for log in logs.items)


def test_product_report_can_be_handled(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Reports are listed for admins and handling notifies the reporter."""
    product = make_product(ctx, seller, admin=admin)
    report = ctx.reports.report_product(buyer, product.product_id, "疑似虚假描述")
    pending = ctx.reports.list_reports(admin, status="pending")
    assert any(item.report_id == report.report_id for item in pending.items)
    with pytest.raises(ConflictError):
        ctx.reports.report_product(buyer, product.product_id, "重复举报")
    handled = ctx.reports.handle_report(
        admin, report.report_id, resolution="已下架并要求卖家整改"
    )
    assert handled.status is ReportStatus.RESOLVED
    notes = ctx.notifications.list_notifications(buyer)
    assert any(item.kind is NotificationType.REPORT_RESULT for item in notes)
    with pytest.raises(ConflictError):
        ctx.reports.handle_report(
            admin, report.report_id, resolution="再次处理"
        )


def test_reporter_cannot_report_own_product(
    ctx: AppContext, seller, admin
) -> None:
    """Self-reports are rejected to keep the queue meaningful."""
    product = make_product(ctx, seller, admin=admin)
    with pytest.raises(ValidationError, match="自己"):
        ctx.reports.report_product(seller, product.product_id, "我举报自己")


def test_admin_can_send_direct_notice(
    ctx: AppContext, admin, buyer
) -> None:
    """Administrators may send an important message to one user."""
    ctx.admin.send_notice(admin, buyer.user_id, "平台提醒", "请完善校园认证信息")
    notes = ctx.notifications.list_notifications(buyer)
    assert any(item.title == "平台提醒" for item in notes)
