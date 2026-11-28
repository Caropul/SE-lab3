"""In-site private chat between buyers and sellers (REQ-013)."""

from __future__ import annotations

import sqlite3

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.social_repository import (
    ConversationRepository,
    MessageRepository,
)
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import ConversationStatus, ProductStatus
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import ChatMessage, Conversation, Product, User
from campus_trade.domain.validators import sanitise_text
from campus_trade.services.access import refresh_actor
from campus_trade.utils import new_id, utcnow

_MAX_MESSAGE_LENGTH = 500


class ChatService:
    """Text-only conversations bound to a product."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        products: ProductRepository,
        conversations: ConversationRepository,
        messages: MessageRepository,
        users: UserRepository,
    ) -> None:
        """Wire the chat service."""
        self._db = db
        self._config = config
        self._products = products
        self._conversations = conversations
        self._messages = messages
        self._users = users

    def start_conversation(self, actor: User, product_id: str) -> Conversation:
        """Open (or reuse) the buyer's thread about a product.

        Args:
            actor: Logged-in buyer.
            product_id: Product to discuss.

        Returns:
            The conversation.

        Raises:
            PermissionDeniedError: If the seller tries to chat with themselves.
            ConflictError: If the product no longer accepts new conversations.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在或已被删除")
            if product.seller_id == current.user_id:
                raise PermissionDeniedError("不能和自己私聊")
            if not product.can_start_conversation:
                raise ConflictError("商品已下架或已售出，无法发起新会话")
            conversation = self._conversations.get_or_create(
                connection,
                product_id=product_id,
                buyer_id=current.user_id,
                seller_id=product.seller_id,
                moment=moment,
            )
            self._conversations.mark_read(
                connection, conversation.conversation_id, current.user_id, moment
            )
            return conversation

    def list_conversations(self, actor: User) -> list[Conversation]:
        """Return all threads of the caller, newest activity first.

        Args:
            actor: Logged-in user.

        Returns:
            Conversation summaries with unread counters.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            return self._conversations.list_for_user(connection, current.user_id)

    def open_conversation(
        self, actor: User, conversation_id: str
    ) -> tuple[Conversation, list[ChatMessage], Product]:
        """Load a thread, its messages and the related product.

        Opening the thread marks it read for the caller and makes it read-only
        when the product has left the market.

        Args:
            actor: Participant of the thread.
            conversation_id: Conversation identifier.

        Returns:
            A tuple of conversation, messages and product.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            conversation = self._load_conversation(
                connection, current, conversation_id
            )
            product = self._products.get(connection, conversation.product_id)
            if product is None:
                raise NotFoundError("关联商品不存在")
            if product.status not in {ProductStatus.PUBLISHED, ProductStatus.RESERVED}:
                if conversation.status is not ConversationStatus.READONLY:
                    self._conversations.set_status(
                        connection, conversation_id, ConversationStatus.READONLY
                    )
                    conversation.status = ConversationStatus.READONLY
            self._conversations.mark_read(
                connection, conversation_id, current.user_id, moment
            )
            messages = self._messages.list_for_conversation(
                connection, conversation_id
            )
            return conversation, messages, product

    def send_message(
        self, actor: User, conversation_id: str, content: str
    ) -> ChatMessage:
        """Send a text message.

        Args:
            actor: Participant of the thread.
            conversation_id: Conversation identifier.
            content: Message body (1-500 characters).

        Returns:
            The stored message.

        Raises:
            ValidationError: If the message is empty or too long.
            ConflictError: If the product or conversation became read-only.
        """
        cleaned = sanitise_text(content, max_length=_MAX_MESSAGE_LENGTH)
        if not cleaned:
            raise ValidationError("消息内容不能为空")
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            conversation = self._load_conversation(
                connection, current, conversation_id
            )
            product = self._products.get(connection, conversation.product_id)
            if product is None:
                raise NotFoundError("关联商品不存在")
            if conversation.status is ConversationStatus.READONLY:
                raise ConflictError("该会话已结束，只能查看历史消息")
            if product.status not in {ProductStatus.PUBLISHED, ProductStatus.RESERVED}:
                self._conversations.set_status(
                    connection, conversation_id, ConversationStatus.READONLY
                )
                raise ConflictError("商品已下架或售出，会话已转为只读")
            message = ChatMessage(
                message_id=new_id("msg"),
                conversation_id=conversation_id,
                sender_id=current.user_id,
                content=cleaned,
                created_at=moment,
                is_reported=False,
                sender_nickname=current.nickname,
            )
            self._messages.add(connection, message)
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (moment.isoformat(), conversation_id),
            )
            self._conversations.mark_read(
                connection, conversation_id, current.user_id, moment
            )
            return message

    def unread_total(self, actor: User) -> int:
        """Count unread chat messages for the caller.

        Args:
            actor: Logged-in user.

        Returns:
            Number of unread messages across conversations.
        """
        with self._db.reader() as connection:
            return self._conversations.count_unread(connection, actor.user_id)

    def _load_conversation(
        self,
        connection: sqlite3.Connection,
        actor: User,
        conversation_id: str,
    ) -> Conversation:
        """Load a conversation and verify the caller participates in it."""
        try:
            conversation = self._conversations.get(
                connection, conversation_id, actor.user_id
            )
        except LookupError as exc:
            raise NotFoundError("会话不存在") from exc
        if actor.user_id not in {conversation.buyer_id, conversation.seller_id}:
            raise PermissionDeniedError("你不是该会话的参与者")
        return conversation
