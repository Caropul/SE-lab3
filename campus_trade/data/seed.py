"""Idempotent demo data used by the desktop demo and the GUI screenshots."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from campus_trade.config import (
    DEMO_BUYER_A_PHONE,
    DEMO_BUYER_B_PHONE,
    DEMO_SELLER_PHONE,
)
from campus_trade.domain.enums import UserRole, UserStatus, ViolationLevel
from campus_trade.domain.models import Conversation, Product, ProductInput, User
from campus_trade.utils import new_id, to_iso, utcnow

if TYPE_CHECKING:
    from campus_trade.services.context import AppContext

_DEMO_EXTRA_SELLER_PHONE = "13800000004"


def _ensure_user(
    context: AppContext,
    phone: str,
    nickname: str,
    role: UserRole,
    *,
    campus: str | None = None,
    school: str | None = None,
    certified: bool = False,
) -> User:
    """Create a demo account if the phone is not registered yet."""
    with context.db.transaction() as connection:
        existing = context.users_repo.get_by_phone(connection, phone)
        if existing is not None:
            return existing
        user = User(
            user_id=new_id("usr"),
            phone=phone,
            nickname=nickname,
            role=role,
            campus=campus,
            school=school,
            is_certified=certified,
            status=UserStatus.ACTIVE,
            created_at=utcnow() - timedelta(days=40),
        )
        context.users_repo.insert(connection, user)
        return user


def _product(
    title: str,
    price: float,
    original_price: float | None,
    description: str,
    category: str,
    condition: str,
    campus: str,
    location: str,
    image: str,
) -> ProductInput:
    """Build a demo product payload."""
    return ProductInput(
        title=title,
        price=price,
        original_price=original_price,
        description=description,
        category=category,
        condition=condition,
        campus=campus,
        trade_location=location,
        images=(f"placeholder://{image}",),
    )


def seed_demo(context: AppContext) -> bool:
    """Insert a realistic demo dataset once.

    Args:
        context: Wired application context.

    Returns:
        True when data was created, False when the demo already existed.
    """
    seller = _ensure_user(
        context,
        DEMO_SELLER_PHONE,
        "林小满",
        UserRole.SELLER,
        campus="南京大学仙林校区",
        school="南京大学",
        certified=True,
    )
    buyer_a = _ensure_user(
        context, DEMO_BUYER_A_PHONE, "张三", UserRole.BUYER, campus="南京大学仙林校区"
    )
    buyer_b = _ensure_user(
        context, DEMO_BUYER_B_PHONE, "李四", UserRole.BUYER, campus="南京大学仙林校区"
    )
    other_seller = _ensure_user(
        context,
        _DEMO_EXTRA_SELLER_PHONE,
        "陈同学",
        UserRole.SELLER,
        campus="南京师范大学仙林校区",
        school="南京师范大学",
        certified=True,
    )
    admin = context.ensure_admin()
    if context.products.list_my_products(seller):
        return False

    mouse = context.products.create_product(
        seller,
        _product(
            "九成新 罗技 MX Master 3S 静音无线鼠标",
            189,
            459,
            "自用一年，功能完好，静音微动，配件齐全（接收器、充电线、收纳包）。"
            "南大仙林校区当面交易，图书馆附近可约。",
            "数码",
            "几乎全新",
            "南京大学仙林校区",
            "南大仙林校区 · 杜厦图书馆附近",
            "mouse",
        ),
    )
    context.products.admin_approve(admin, mouse.product_id)

    fridge = context.products.create_product(
        seller,
        _product(
            "【毕业出】宿舍小冰箱，制冷正常，可当面看货",
            120,
            None,
            "毕业清仓，小冰箱制冷正常，无异味。仅限校内自提，可现场通电验货。",
            "生活用品",
            "轻微使用痕迹",
            "南京大学仙林校区",
            "南大仙林校区 · 学生公寓区",
            "fridge",
        ),
    )
    context.products.admin_approve(admin, fridge.product_id)

    book = context.products.create_product(
        seller,
        _product(
            "张宇考研数学全套（九成新，无笔记）",
            45,
            None,
            "高数、线代、概率论全套，九成新无笔记，适合考研复习。",
            "书籍",
            "几乎全新",
            "南京大学仙林校区",
            "南大仙林校区 · 第三教学楼门口",
            "book",
        ),
    )
    context.products.admin_approve(admin, book.product_id)
    book_reservation = context.reservations.reserve(buyer_a, book.product_id)
    context.reservations.confirm(seller, book_reservation.reservation_id)

    lamp = context.products.create_product(
        seller,
        _product(
            "护眼台灯，三档调光，考研必备",
            30,
            None,
            "三档调光，无频闪，宿舍书桌使用合适，毕业低价出。",
            "生活用品",
            "轻微使用痕迹",
            "南京大学仙林校区",
            "南大仙林校区 · 学生公寓区",
            "lamp",
        ),
    )

    context.products.create_product(
        seller,
        _product(
            "全新未拆封机械键盘",
            260,
            None,
            "抽奖所得，红轴，全新未拆封，低价出。",
            "数码",
            "全新",
            "南京大学仙林校区",
            "南大仙林校区 · 杜厦图书馆附近",
            "keyboard",
        ),
        submit=False,
    )

    violation = context.products.create_product(
        seller,
        _product(
            "专业代写代考，包过，私聊",
            100,
            None,
            "专业团队代写代考，包过。",
            "其他",
            "全新",
            "南京大学仙林校区",
            "校内",
            "bad",
        ),
    )
    context.products.admin_approve(admin, violation.product_id)
    context.products.admin_violate(
        admin,
        violation.product_id,
        level=ViolationLevel.MINOR,
        reason="商品标题与描述涉嫌代写代考等违规服务",
    )

    bike = context.products.create_product(
        other_seller,
        _product(
            "捷安特山地车，毕业急出，送车锁",
            350,
            899,
            "骑了两年，刹车变速正常，送车锁。毕业急出，可当面试骑。",
            "运动户外",
            "明显使用痕迹",
            "南京师范大学仙林校区",
            "南师大仙林校区 · 东区食堂门口",
            "bike",
        ),
    )
    context.products.admin_approve(admin, bike.product_id)
    bike_reservation = context.reservations.reserve(buyer_b, bike.product_id)
    context.reservations.confirm(other_seller, bike_reservation.reservation_id)
    context.reservations.confirm_trade(other_seller, bike.product_id)
    context.reservations.confirm_trade(buyer_b, bike.product_id)

    # A pending edit demonstrates the revision workflow.
    context.products.update_product(
        seller,
        mouse.product_id,
        _product(
            "九成新 罗技 MX Master 3S 静音无线鼠标（可小刀）",
            179,
            459,
            "自用一年，功能完好，静音微动，配件齐全。临近毕业可小刀，"
            "南大仙林校区当面交易。",
            "数码",
            "几乎全新",
            "南京大学仙林校区",
            "南大仙林校区 · 杜厦图书馆附近",
            "mouse",
        ),
    )

    context.products.toggle_favorite(buyer_a, mouse.product_id)
    context.products.toggle_favorite(buyer_a, fridge.product_id)
    context.products.toggle_favorite(buyer_b, book.product_id)

    conversation = context.chat.start_conversation(buyer_a, mouse.product_id)
    context.chat.send_message(
        buyer_a,
        conversation.conversation_id,
        "同学你好，鼠标还在吗？我宿舍就在图书馆旁边，可以随时过去看。",
    )
    context.chat.send_message(
        seller,
        conversation.conversation_id,
        "在的～不过刚刚有一位同学先预约了，我正在和她约时间，还没有最终确认。",
    )
    context.chat.send_message(
        seller,
        conversation.conversation_id,
        "如果她今晚 8 点前没回复，我就放开，到时候第一时间跟你说～",
    )
    context.chat.send_message(
        buyer_a,
        conversation.conversation_id,
        "好的，那我先等着。配件都还在吗？能不能周末在杜厦图书馆门口当面看一下？",
    )
    context.chat.send_message(
        seller,
        conversation.conversation_id,
        "接收器、充电线、收纳包都在，盒子也留着。周六下午两点图书馆正门可以。",
    )

    _backdate(context, mouse, fridge, book, lamp, violation, bike, conversation)
    return True


def _backdate(
    context: AppContext,
    mouse: Product,
    fridge: Product,
    book: Product,
    lamp: Product,
    violation: Product,
    bike: Product,
    conversation: Conversation,
) -> None:
    """Give demo records natural-looking timestamps and counters."""
    now = utcnow()
    published_offsets = {
        mouse.product_id: (timedelta(hours=3), 236),
        fridge.product_id: (timedelta(days=1), 87),
        book.product_id: (timedelta(days=1, hours=3), 54),
        lamp.product_id: (timedelta(hours=2), 19),
        violation.product_id: (timedelta(hours=5), 7),
        bike.product_id: (timedelta(days=2), 102),
    }
    with context.db.transaction() as connection:
        for product_id, (offset, views) in published_offsets.items():
            moment = to_iso(now - offset)
            connection.execute(
                """
                UPDATE products
                   SET created_at = ?, updated_at = ?, published_at = ?,
                       view_count = ?
                 WHERE product_id = ?
                """,
                (moment, moment, moment, views, product_id),
            )
        message_offsets = [95, 90, 88, 20, 15]
        rows = connection.execute(
            """
            SELECT message_id FROM messages
             WHERE conversation_id = ?
             ORDER BY created_at ASC, rowid ASC
            """,
            (conversation.conversation_id,),
        ).fetchall()
        for row, minutes in zip(rows, message_offsets):
            connection.execute(
                "UPDATE messages SET created_at = ? WHERE message_id = ?",
                (to_iso(now - timedelta(minutes=minutes)), row["message_id"]),
            )
