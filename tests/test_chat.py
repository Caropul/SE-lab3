"""Private chat and message-reporting tests (REQ-013)."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import ConversationStatus, ProductStatus
from campus_trade.domain.errors import (
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.services.context import AppContext
from tests.helpers import make_product, make_reserved


def test_buyer_starts_conversation_and_exchanges_messages(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Both participants can send text messages in a product thread."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    ctx.chat.send_message(buyer, conversation.conversation_id, "同学你好，还在吗？")
    ctx.chat.send_message(seller, conversation.conversation_id, "在的，可以面交。")
    _conversation, messages, _product = ctx.chat.open_conversation(
        buyer, conversation.conversation_id
    )
    assert [message.content for message in messages] == [
        "同学你好，还在吗？",
        "在的，可以面交。",
    ]


def test_unread_counter_and_mark_read(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Unread chat messages are counted until the thread is opened."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    ctx.chat.send_message(seller, conversation.conversation_id, "在的，可以面交。")
    assert ctx.chat.unread_total(buyer) == 1
    ctx.chat.open_conversation(buyer, conversation.conversation_id)
    assert ctx.chat.unread_total(buyer) == 0


def test_seller_cannot_chat_with_self(ctx: AppContext, seller, admin) -> None:
    """A seller cannot open a conversation about their own product."""
    product = make_product(ctx, seller, admin=admin)
    with pytest.raises(PermissionDeniedError, match="自己"):
        ctx.chat.start_conversation(seller, product.product_id)


def test_outsider_cannot_open_conversation(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """Conversation access is limited to its two participants."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    with pytest.raises(PermissionDeniedError):
        ctx.chat.open_conversation(buyer2, conversation.conversation_id)


def test_admin_cannot_browse_private_chat_freely(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """REQ-013: administrators need a report to access private messages."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    with pytest.raises(PermissionDeniedError):
        ctx.chat.open_conversation(admin, conversation.conversation_id)


def test_conversation_becomes_readonly_after_sale(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Sold products keep history readable but reject new messages."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    ctx.reservations.confirm_trade(seller, product.product_id)
    ctx.reservations.confirm_trade(buyer, product.product_id)
    with pytest.raises(ConflictError, match="只读|售出"):
        ctx.chat.send_message(buyer, conversation.conversation_id, "还在吗")
    reloaded, _messages, _product = ctx.chat.open_conversation(
        buyer, conversation.conversation_id
    )
    assert reloaded.status is ConversationStatus.READONLY


def test_conversation_becomes_readonly_after_offline(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Offline products also close their conversations."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    ctx.products.offline(seller, product.product_id)
    with pytest.raises(ConflictError):
        ctx.chat.send_message(buyer, conversation.conversation_id, "还能买吗")


def test_empty_message_is_rejected(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Blank messages do not create chat records."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    with pytest.raises(ValidationError):
        ctx.chat.send_message(buyer, conversation.conversation_id, "   ")


def test_report_message_creates_audited_context(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A reported message can only be inspected through the report flow."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    message = ctx.chat.send_message(
        seller, conversation.conversation_id, "加我微信私下转账，便宜点"
    )
    report = ctx.reports.report_message(buyer, message.message_id, "引导站外交易")
    context = ctx.reports.view_reported_chat(admin, report.report_id)
    assert context.message.message_id == message.message_id
    assert context.product.product_id == product.product_id
    with ctx.db.reader() as connection:
        rows = connection.execute(
            "SELECT action, target_id FROM audit_logs WHERE action = 'view_private_chat'"
        ).fetchall()
    assert any(row["target_id"] == report.report_id for row in rows)


def test_non_admin_cannot_view_reported_chat(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Only administrators can open reported message context."""
    product = make_product(ctx, seller, admin=admin)
    conversation = ctx.chat.start_conversation(buyer, product.product_id)
    message = ctx.chat.send_message(
        seller, conversation.conversation_id, "线下交易请先转账"
    )
    report = ctx.reports.report_message(buyer, message.message_id, "疑似诈骗")
    with pytest.raises(PermissionDeniedError):
        ctx.reports.view_reported_chat(buyer, report.report_id)


def test_chat_records_have_no_delete_api(ctx: AppContext) -> None:
    """Users must not be able to delete chat history."""
    assert not hasattr(ctx.chat, "delete_message")
    assert not hasattr(ctx.messages_repo, "delete")
    assert not hasattr(ctx.conversations_repo, "delete")
