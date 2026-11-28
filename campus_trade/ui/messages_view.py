"""Notification centre and private chat UI."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.domain.enums import ConversationStatus, ProductStatus
from campus_trade.domain.errors import DomainError
from campus_trade.domain.labels import notification_label
from campus_trade.domain.models import ChatMessage, Conversation, Notification, Product
from campus_trade.ui.dialogs import ReportDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import EmptyState, ScrollableFrame, clear_children, make_tree
from campus_trade.utils import relative_time

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class MessagesView(tk.Frame):
    """Two tabs: system notifications and buyer-seller chat."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the message centre."""
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._notifications: list[Notification] = []
        self._conversations: list[Conversation] = []
        self._active_conversation: Conversation | None = None
        self._build()
        self.refresh()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=24, pady=14)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="消息中心",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="系统通知与私聊分开显示；聊天记录不可删除",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        ttk.Button(
            header, text="刷新", style="Ghost.TButton", command=self.refresh
        ).pack(side="right")

        self.notebook = ttk.Notebook(wrapper)
        self.notebook.pack(fill="both", expand=True, pady=(12, 0))
        self.notifications_tab = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.chat_tab = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.notebook.add(self.notifications_tab, text="系统通知")
        self.notebook.add(self.chat_tab, text="私聊")
        self._build_notifications()
        self._build_chat()

    # ------------------------------------------------------------ notifications
    def _build_notifications(self) -> None:
        body = tk.Frame(self.notifications_tab, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, pady=(10, 0))
        left = tk.Frame(body, bg=COLORS["bg"])
        left.pack(side="left", fill="both", expand=False, padx=(0, 12))
        self.notification_frame, self.notification_tree = make_tree(
            left,
            (
                ("title", "通知", 300),
                ("kind", "类型", 120),
                ("time", "时间", 100),
                ("state", "状态", 70),
            ),
            height=15,
        )
        buttons = tk.Frame(left, bg=COLORS["bg"])
        buttons.pack(side="bottom", fill="x", pady=8)
        self.notification_frame.pack(fill="both", expand=True)
        self.notification_tree.tag_configure("unread", font=font(10, "bold"))
        self.notification_tree.bind(
            "<<TreeviewSelect>>", lambda _event: self._show_notification()
        )
        ttk.Button(
            buttons, text="标为已读", style="Secondary.TButton", command=self._mark_read
        ).pack(side="left")
        ttk.Button(
            buttons, text="全部已读", style="Ghost.TButton", command=self._mark_all_read
        ).pack(side="left", padx=6)

        right = tk.Frame(
            body,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        right.pack(side="right", fill="both", expand=True)
        self.notification_detail = tk.Frame(right, bg=COLORS["card"])
        self.notification_detail.pack(fill="both", expand=True, padx=20, pady=18)
        self._render_notification_placeholder()

    def _render_notification_placeholder(self) -> None:
        clear_children(self.notification_detail)
        tk.Label(
            self.notification_detail,
            text="选择左侧通知查看详情",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(11),
        ).pack(pady=80)

    def _show_notification(self) -> None:
        selection = self.notification_tree.selection()
        if not selection:
            return
        notification = next(
            (
                item
                for item in self._notifications
                if item.notification_id == selection[0]
            ),
            None,
        )
        if notification is None:
            return
        clear_children(self.notification_detail)
        kind_row = tk.Frame(self.notification_detail, bg=COLORS["card"])
        kind_row.pack(fill="x")
        tk.Label(
            kind_row,
            text=notification_label(notification.kind),
            bg=COLORS["primary_light"],
            fg=COLORS["primary_dark"],
            font=font(9, "bold"),
            padx=8,
            pady=3,
        ).pack(side="left")
        if notification.is_important:
            tk.Label(
                kind_row,
                text="重要",
                bg=COLORS["danger_light"],
                fg=COLORS["danger"],
                font=font(9, "bold"),
                padx=8,
                pady=3,
            ).pack(side="left", padx=6)
        tk.Label(
            self.notification_detail,
            text=notification.title,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(16, "bold"),
            anchor="w",
            wraplength=520,
            justify="left",
        ).pack(fill="x", pady=(12, 6))
        tk.Label(
            self.notification_detail,
            text=notification.content,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10),
            anchor="w",
            wraplength=520,
            justify="left",
        ).pack(fill="x")
        tk.Label(
            self.notification_detail,
            text=notification.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(12, 0))
        actions = tk.Frame(self.notification_detail, bg=COLORS["card"])
        actions.pack(fill="x", pady=(16, 0))
        if not notification.is_read:
            ttk.Button(
                actions,
                text="标为已读",
                style="Secondary.TButton",
                command=lambda: self._mark_one(notification),
            ).pack(side="left")
        if notification.related_product_id:
            ttk.Button(
                actions,
                text="查看关联商品",
                style="Primary.TButton",
                command=lambda: self.app.open_product(
                    notification.related_product_id, back="messages"
                ),
            ).pack(side="left", padx=8)

    def _mark_one(self, notification: Notification) -> None:
        self.app.perform(
            lambda: self.app.ctx.notifications.mark_read(
                self.app.current_user, notification.notification_id
            ),
            refresh=self.refresh,
        )

    def _mark_read(self) -> None:
        selection = self.notification_tree.selection()
        if not selection:
            return
        notification = next(
            (
                item
                for item in self._notifications
                if item.notification_id == selection[0]
            ),
            None,
        )
        if notification:
            self._mark_one(notification)

    def _mark_all_read(self) -> None:
        self.app.perform(
            lambda: self.app.ctx.notifications.mark_all_read(self.app.current_user),
            success="全部通知已标为已读",
            refresh=self.refresh,
        )

    # -------------------------------------------------------------------- chat
    def _build_chat(self) -> None:
        body = tk.Frame(self.chat_tab, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, pady=(10, 0))
        left = tk.Frame(body, bg=COLORS["bg"])
        left.pack(side="left", fill="both", expand=False, padx=(0, 12))
        self.conversation_frame, self.conversation_tree = make_tree(
            left,
            (
                ("who", "对方", 100),
                ("product", "商品", 190),
                ("last", "最后消息", 160),
                ("unread", "未读", 50),
            ),
            height=16,
        )
        self.conversation_frame.pack(fill="both", expand=True)
        self.conversation_tree.bind(
            "<<TreeviewSelect>>", lambda _event: self._open_selected_conversation()
        )
        self.chat_empty = EmptyState(
            left,
            "还没有私聊，从商品详情页向卖家发起咨询吧",
        )

        self.chat_panel = tk.Frame(
            body,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.chat_panel.pack(side="right", fill="both", expand=True)
        self.chat_header = tk.Frame(self.chat_panel, bg=COLORS["card"])
        self.chat_header.pack(fill="x", padx=18, pady=(12, 0))
        self.chat_footer = tk.Frame(self.chat_panel, bg=COLORS["card"])
        self.chat_footer.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        self.chat_scroll = ScrollableFrame(self.chat_panel, bg="#F7FAFA")
        self.chat_scroll.pack(fill="both", expand=True, padx=12, pady=8)
        self.chat_input = tk.Text(
            self.chat_footer,
            height=3,
            font=font(10),
            relief="solid",
            bd=1,
            highlightthickness=0,
            wrap="word",
        )
        self.send_button = ttk.Button(
            self.chat_footer,
            text="发送",
            style="Primary.TButton",
            command=self._send_message,
        )
        self.send_button.pack(side="right", padx=(8, 0), fill="y")
        self.chat_input.pack(side="left", fill="both", expand=True)
        self._render_chat_placeholder()

    def _render_chat_placeholder(self) -> None:
        clear_children(self.chat_header)
        tk.Label(
            self.chat_header,
            text="选择一个会话开始聊天",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(11),
            anchor="w",
        ).pack(fill="x", pady=6)
        clear_children(self.chat_scroll.inner)
        tk.Label(
            self.chat_scroll.inner,
            text="站内私聊不会暴露手机号，交易前请确认商品与对方身份。",
            bg="#F7FAFA",
            fg=COLORS["muted"],
            font=font(10),
        ).pack(pady=60)

    def _open_selected_conversation(self) -> None:
        selection = self.conversation_tree.selection()
        if not selection:
            return
        self._open_conversation(selection[0])

    def _open_conversation(self, conversation_id: str) -> None:
        try:
            conversation, messages, product = self.app.ctx.chat.open_conversation(
                self.app.current_user, conversation_id
            )
        except DomainError as exc:
            messagebox.showwarning("无法打开会话", str(exc), parent=self)
            return
        self._active_conversation = conversation
        self._render_chat(conversation, messages, product)
        self.app.refresh_badges()

    def _render_chat(
        self,
        conversation: Conversation,
        messages: list[ChatMessage],
        product: Product,
    ) -> None:
        clear_children(self.chat_header)
        other = (
            conversation.seller_nickname
            if conversation.buyer_id == self.app.current_user.user_id
            else conversation.buyer_nickname
        )
        tk.Label(
            self.chat_header,
            text=other,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(13, "bold"),
        ).pack(side="left")
        tk.Label(
            self.chat_header,
            text=conversation.product_title,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="left", padx=10)
        read_only = conversation.status is ConversationStatus.READONLY or product.status not in {
            ProductStatus.PUBLISHED,
            ProductStatus.RESERVED,
        }
        if read_only:
            tk.Label(
                self.chat_header,
                text="只读",
                bg=COLORS["danger_light"],
                fg=COLORS["danger"],
                font=font(9, "bold"),
                padx=8,
                pady=2,
            ).pack(side="right")
        clear_children(self.chat_scroll.inner)
        if not messages:
            tk.Label(
                self.chat_scroll.inner,
                text="还没有消息，打个招呼吧～",
                bg="#F7FAFA",
                fg=COLORS["muted"],
                font=font(10),
            ).pack(pady=40)
        for message in messages:
            self._render_bubble(message)
        self.chat_input.configure(state="disabled" if read_only else "normal")
        self.send_button.configure(state="disabled" if read_only else "normal")
        self.chat_scroll.scroll_to_bottom()

    def _render_bubble(self, message: ChatMessage) -> None:
        own = message.sender_id == self.app.current_user.user_id
        row = tk.Frame(self.chat_scroll.inner, bg="#F7FAFA")
        row.pack(fill="x", pady=5, padx=6)
        bubble_color = COLORS["primary"] if own else COLORS["card"]
        text_color = "white" if own else COLORS["text"]
        bubble = tk.Frame(
            row,
            bg=bubble_color,
            highlightbackground=COLORS["border"],
            highlightthickness=0 if own else 1,
        )
        bubble.pack(side="right" if own else "left", anchor="e" if own else "w")
        tk.Label(
            bubble,
            text=message.content,
            bg=bubble_color,
            fg=text_color,
            font=font(10),
            wraplength=310,
            justify="left",
            anchor="w",
            padx=12,
            pady=8,
        ).pack()
        meta = tk.Frame(row, bg="#F7FAFA")
        meta.pack(side="right" if own else "left", padx=6, anchor="s")
        tk.Label(
            meta,
            text=f"{message.sender_nickname} {message.created_at:%H:%M}",
            bg="#F7FAFA",
            fg=COLORS["muted"],
            font=font(7),
        ).pack(side="left")
        if not own:
            ttk.Button(
                meta,
                text="举报",
                style="Link.TButton",
                command=lambda mid=message.message_id: self._report_message(mid),
            ).pack(side="left")

    def _send_message(self) -> None:
        if self._active_conversation is None:
            return
        content = self.chat_input.get("1.0", "end").strip()
        if not content:
            return
        conversation_id = self._active_conversation.conversation_id
        self.app.perform(
            lambda: self.app.ctx.chat.send_message(
                self.app.current_user, conversation_id, content
            ),
            success="消息已发送",
            refresh=lambda: self._after_send(conversation_id),
        )
        self.chat_input.delete("1.0", "end")

    def _after_send(self, conversation_id: str) -> None:
        self.refresh()
        self._open_conversation(conversation_id)

    def _report_message(self, message_id: str) -> None:
        dialog = ReportDialog(self, "聊天消息")
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reports.report_message(
                self.app.current_user, message_id, dialog.result
            ),
            success="已提交举报，管理员会核实",
        )

    def start_product_chat(self, product_id: str) -> None:
        """Open (or create) the conversation for a product.

        Args:
            product_id: Product to discuss.
        """
        try:
            conversation = self.app.ctx.chat.start_conversation(
                self.app.current_user, product_id
            )
        except DomainError as exc:
            messagebox.showwarning("无法发起私聊", str(exc), parent=self)
            return
        self.notebook.select(self.chat_tab)
        self.refresh()
        self._open_conversation(conversation.conversation_id)

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        """Reload notification and conversation lists."""
        self._notifications = self.app.ctx.notifications.list_notifications(
            self.app.current_user, limit=100
        )
        for item in self.notification_tree.get_children():
            self.notification_tree.delete(item)
        for notification in self._notifications:
            self.notification_tree.insert(
                "",
                "end",
                iid=notification.notification_id,
                tags=("unread",) if not notification.is_read else (),
                values=(
                    notification.title,
                    notification_label(notification.kind),
                    relative_time(notification.created_at),
                    "未读" if not notification.is_read else "已读",
                ),
            )
        self._conversations = self.app.ctx.chat.list_conversations(
            self.app.current_user
        )
        for item in self.conversation_tree.get_children():
            self.conversation_tree.delete(item)
        for conversation in self._conversations:
            other = (
                conversation.seller_nickname
                if conversation.buyer_id == self.app.current_user.user_id
                else conversation.buyer_nickname
            )
            self.conversation_tree.insert(
                "",
                "end",
                iid=conversation.conversation_id,
                values=(
                    other,
                    conversation.product_title,
                    conversation.last_message[:40],
                    conversation.unread_count or "",
                ),
            )
        if self._conversations:
            self.chat_empty.pack_forget()
        elif not self.chat_empty.winfo_ismapped():
            self.chat_empty.pack(fill="both", expand=True, pady=20)
        if self._active_conversation is not None:
            self._open_conversation(self._active_conversation.conversation_id)
        self.app.refresh_badges()
