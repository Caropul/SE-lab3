"""Buyer reservation list and trade shortcuts."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.domain.enums import ProductStatus, ReservationStatus
from campus_trade.domain.labels import product_status_label, reservation_status_label
from campus_trade.domain.models import Reservation
from campus_trade.ui.dialogs import TextPromptDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import EmptyState, StatCard, make_tree
from campus_trade.utils import format_price

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class BuyerReservationsView(tk.Frame):
    """The buyer's applications and pending offline trades."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the reservations page."""
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._reservations: list[Reservation] = []
        self._filter_key: str | None = None
        self._build()
        self.refresh()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=24, pady=14)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="我的预约",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="线下交易需双方共同确认，平台不介入线上支付",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        ttk.Button(
            header, text="刷新", style="Ghost.TButton", command=self.refresh
        ).pack(side="right")
        self.stats_row = tk.Frame(wrapper, bg=COLORS["bg"])
        self.stats_row.pack(fill="x", pady=(12, 10))
        self.tree_frame, self.tree = make_tree(
            wrapper,
            (
                ("product", "商品", 300),
                ("price", "价格", 80),
                ("status", "预约状态", 90),
                ("product_status", "商品状态", 100),
                ("created", "申请时间", 120),
                ("note", "备注", 220),
            ),
            height=13,
        )
        actions = tk.Frame(wrapper, bg=COLORS["bg"])
        actions.pack(side="bottom", fill="x", pady=10)
        self.tree_frame.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _event: self._open_selected())
        ttk.Button(
            actions, text="查看商品", style="Secondary.TButton", command=self._open_selected
        ).pack(side="left")
        ttk.Button(
            actions, text="取消预约", style="Ghost.TButton", command=self._cancel
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="确认交易完成", style="Primary.TButton", command=self._confirm_trade
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="申请平台介入", style="Ghost.TButton", command=self._dispute
        ).pack(side="left", padx=6)
        self.empty = EmptyState(
            wrapper,
            "还没有预约记录，去首页看看心仪的商品吧",
            action_text="去首页",
            command=lambda: self.app.navigate("home"),
        )

    def refresh(self) -> None:
        """Reload buyer statistics and reservation rows."""
        for widget in self.stats_row.winfo_children():
            widget.destroy()
        stats = self.app.ctx.stats.buyer_stats(self.app.current_user)
        for index, item in enumerate(stats.items):
            StatCard(
                self.stats_row,
                item.label,
                item.value,
                accent=COLORS["primary"] if index == 0 else COLORS["info"],
                command=lambda key=item.key: self._set_filter(key),
            ).grid(
                row=0,
                column=index,
                sticky="nsew",
                padx=(0 if index == 0 else 8, 0),
            )
            self.stats_row.columnconfigure(index, weight=1)
        self._reservations = self.app.ctx.reservations.list_mine(self.app.current_user)
        self._render_rows()

    def _set_filter(self, key: str) -> None:
        """Filter the table by a clicked dashboard number."""
        self._filter_key = None if self._filter_key == key else key
        self._render_rows()

    def _filtered_reservations(self) -> list[Reservation]:
        """Return the rows matching the active dashboard filter."""
        if self._filter_key == "pending":
            return [
                item
                for item in self._reservations
                if item.status is ReservationStatus.PENDING
            ]
        if self._filter_key == "confirmed":
            return [
                item
                for item in self._reservations
                if item.status is ReservationStatus.CONFIRMED
            ]
        if self._filter_key == "trades":
            return [
                item
                for item in self._reservations
                if item.status is ReservationStatus.CONFIRMED
                and item.product_status is ProductStatus.RESERVED
            ]
        return self._reservations

    def _render_rows(self) -> None:
        """Render the current reservation table."""
        for item in self.tree.get_children():
            self.tree.delete(item)
        visible = self._filtered_reservations()
        for reservation in visible:
            self.tree.insert(
                "",
                "end",
                iid=reservation.reservation_id,
                values=(
                    reservation.product_title,
                    f"¥{format_price(reservation.product_price)}",
                    reservation_status_label(reservation.status),
                    product_status_label(reservation.product_status),
                    reservation.created_at.strftime("%m-%d %H:%M"),
                    reservation.note or "—",
                ),
            )
        if visible:
            self.empty.pack_forget()
        elif not self.empty.winfo_ismapped():
            self.empty.pack(fill="both", expand=True, pady=30)

    def _selected(self) -> Reservation | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("请选择预约", "请先选择一条预约记录", parent=self)
            return None
        reservation_id = selection[0]
        return next(
            (
                reservation
                for reservation in self._reservations
                if reservation.reservation_id == reservation_id
            ),
            None,
        )

    def _open_selected(self) -> None:
        reservation = self._selected()
        if reservation:
            self.app.open_product(reservation.product_id, back="reservations")

    def _cancel(self) -> None:
        reservation = self._selected()
        if reservation and messagebox.askyesno(
            "取消预约", "确定取消这条预约吗？", parent=self
        ):
            self.app.perform(
                lambda: self.app.ctx.reservations.cancel(
                    self.app.current_user, reservation.reservation_id
                ),
                success="预约已取消",
                refresh=self.refresh,
            )

    def _confirm_trade(self) -> None:
        reservation = self._selected()
        if reservation is None:
            return

        def action():
            return self.app.ctx.reservations.confirm_trade(
                self.app.current_user, reservation.product_id
            )

        def done(result) -> None:
            messagebox.showinfo("交易确认", result.message, parent=self)
            self.refresh()

        self.app.perform(action, refresh=None, on_success=done)

    def _dispute(self) -> None:
        reservation = self._selected()
        if reservation is None:
            return
        dialog = TextPromptDialog(
            self,
            "申请平台介入",
            "请说明交易中遇到的问题（至少 4 个字）。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reservations.request_dispute(
                self.app.current_user, reservation.product_id, dialog.result
            ),
            success="已申请平台介入",
            refresh=self.refresh,
        )
