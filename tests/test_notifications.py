"""Notification delivery, de-duplication and read-state tests (REQ-012)."""

from __future__ import annotations

from campus_trade.domain.enums import NotificationType
from campus_trade.services.context import AppContext
from tests.helpers import make_product


def test_duplicate_event_is_not_delivered_twice(
    ctx: AppContext, buyer
) -> None:
    """The same business event notifies a user only once."""
    with ctx.db.transaction() as connection:
        first = ctx.notifications.notify(
            connection,
            recipient_id=buyer.user_id,
            kind=NotificationType.ADMIN_NOTICE,
            title="测试通知",
            content="同一条事件只应出现一次",
            event_key="test:dedupe",
        )
        second = ctx.notifications.notify(
            connection,
            recipient_id=buyer.user_id,
            kind=NotificationType.ADMIN_NOTICE,
            title="测试通知",
            content="同一条事件只应出现一次",
            event_key="test:dedupe",
        )
    assert first is True
    assert second is False
    assert ctx.notifications.total_count(buyer) == 1


def test_unread_count_and_mark_read(ctx: AppContext, seller, admin, buyer) -> None:
    """Unread badges clear one notification at a time or all at once."""
    ctx.admin.send_notice(admin, buyer.user_id, "通知一", "内容一")
    ctx.admin.send_notice(admin, buyer.user_id, "通知二", "内容二")
    assert ctx.notifications.unread_count(buyer) == 2
    items = ctx.notifications.list_notifications(buyer, only_unread=True)
    assert ctx.notifications.mark_read(buyer, items[0].notification_id)
    assert ctx.notifications.unread_count(buyer) == 1
    assert ctx.notifications.mark_all_read(buyer) == 1
    assert ctx.notifications.unread_count(buyer) == 0


def test_notifications_are_not_deletable(ctx: AppContext) -> None:
    """The service and repository expose no deletion operation."""
    assert not hasattr(ctx.notifications, "delete")
    assert not hasattr(ctx.notifications_repo, "delete")


def test_mark_read_is_scoped_to_owner(
    ctx: AppContext, admin, buyer, buyer2
) -> None:
    """A user cannot mark somebody else's notification as read."""
    ctx.admin.send_notice(admin, buyer.user_id, "私有通知", "仅本人可见")
    item = ctx.notifications.list_notifications(buyer)[0]
    assert ctx.notifications.mark_read(buyer2, item.notification_id) is False
    assert ctx.notifications.unread_count(buyer) == 1


def test_notification_carries_navigation_target(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Approval notifications point back to the product."""
    product = make_product(ctx, seller, admin=admin)
    notes = ctx.notifications.list_notifications(seller)
    approved = next(
        item for item in notes if item.kind is NotificationType.PRODUCT_APPROVED
    )
    assert approved.related_product_id == product.product_id
