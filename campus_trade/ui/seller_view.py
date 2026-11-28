"""Seller centre: listings, received reservations and statistics."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.domain.enums import ProductStatus
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import Product, Reservation
from campus_trade.domain.labels import product_status_label, reservation_status_label
from campus_trade.ui.dialogs import ProductFormDialog, TextPromptDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import (
    EmptyState,
    ScrollableFrame,
    StatCard,
    clear_children,
    make_tree,
)
from campus_trade.utils import format_price, relative_time

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp

_FILTERS = (
    "全部",
    "在售中",
    "草稿",
    "待审核",
    "已发布",
    "已预订",
    "已下架",
    "已售出",
    "违规下架",
    "被驳回",
    "回收站",
)


class SellerCenterView(tk.Frame):
    """Seller workspace with product, reservation and dashboard tabs."""

    def __init__(
        self,
        app: "MarketApp",
        *,
        initial_tab: str = "products",
        focus_product: str | None = None,
    ) -> None:
        """Build the seller centre.

        Args:
            app: Root application.
            initial_tab: ``products``, ``reservations`` or ``stats``.
            focus_product: Optional product to select after loading.
        """
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._products: list[Product] = []
        self._reservations: list[Reservation] = []
        self._focus_product = focus_product
        self._initial_tab = initial_tab
        self._filter = tk.StringVar(value="全部")
        self._build()
        self.refresh()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=24, pady=14)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="卖家中心",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="发布、管理商品并跟进每一笔预约",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        ttk.Button(
            header,
            text="＋ 发布商品",
            style="Primary.TButton",
            command=self._publish,
        ).pack(side="right", pady=4)
        ttk.Button(
            header,
            text="刷新",
            style="Ghost.TButton",
            command=self.refresh,
        ).pack(side="right", padx=6)

        self.notebook = ttk.Notebook(wrapper)
        self.notebook.pack(fill="both", expand=True, pady=(12, 0))
        self.products_tab = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.reservations_tab = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.stats_tab = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.notebook.add(self.products_tab, text="商品管理")
        self.notebook.add(self.reservations_tab, text="预约与交易")
        self.notebook.add(self.stats_tab, text="数据看板")
        self._build_products_tab()
        self._build_reservations_tab()
        self._build_stats_tab()
        if self._initial_tab == "reservations":
            self.notebook.select(self.reservations_tab)
        elif self._initial_tab == "stats":
            self.notebook.select(self.stats_tab)

    # -------------------------------------------------------------- products
    def _build_products_tab(self) -> None:
        filter_bar = tk.Frame(self.products_tab, bg=COLORS["bg"])
        filter_bar.pack(fill="x", pady=(10, 8))
        tk.Label(
            filter_bar, text="状态", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        ).pack(side="left", padx=(0, 6))
        combo = ttk.Combobox(
            filter_bar,
            textvariable=self._filter,
            values=_FILTERS,
            state="readonly",
            width=12,
        )
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _event: self._render_products())
        self.product_count = tk.Label(
            filter_bar, text="", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        )
        self.product_count.pack(side="left", padx=10)

        self.product_tree_frame, self.product_tree = make_tree(
            self.products_tab,
            (
                ("title", "商品", 300),
                ("price", "价格", 80),
                ("status", "状态", 100),
                ("views", "浏览", 60),
                ("favorites", "收藏", 60),
                ("updated", "更新时间", 120),
            ),
            height=11,
        )
        actions = tk.Frame(self.products_tab, bg=COLORS["bg"])
        actions.pack(side="bottom", fill="x", pady=8)
        self.product_tree_frame.pack(fill="both", expand=True)
        self.product_tree.bind("<Double-1>", lambda _event: self._open_selected())

        ttk.Button(
            actions, text="查看详情", style="Secondary.TButton", command=self._open_selected
        ).pack(side="left")
        ttk.Button(
            actions, text="编辑", style="Ghost.TButton", command=self._edit_selected
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="提交审核", style="Ghost.TButton", command=self._submit_selected
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="下架", style="Ghost.TButton", command=self._offline_selected
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="删除到回收站", style="Ghost.TButton", command=self._delete_selected
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="恢复", style="Ghost.TButton", command=self._restore_selected
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="彻底删除", style="Danger.TButton", command=self._purge_selected
        ).pack(side="right")

    def _render_products(self) -> None:
        for item in self.product_tree.get_children():
            self.product_tree.delete(item)
        selected = self._filter.get()
        visible = [product for product in self._products if self._matches(product, selected)]
        self.product_count.configure(text=f"共 {len(visible)} 件")
        for product in visible:
            self.product_tree.insert(
                "",
                "end",
                iid=product.product_id,
                values=(
                    product.title,
                    f"¥{format_price(product.price)}",
                    product.display_status_label,
                    product.view_count,
                    product.favorite_count,
                    relative_time(product.updated_at),
                ),
            )
        if self._focus_product and self.product_tree.exists(self._focus_product):
            self.product_tree.selection_set(self._focus_product)
            self.product_tree.see(self._focus_product)
            self._focus_product = None

    @staticmethod
    def _matches(product: Product, selected: str) -> bool:
        label = product.display_status_label
        if selected == "全部":
            return True
        if selected == "在售中":
            return product.status in {ProductStatus.PUBLISHED, ProductStatus.RESERVED}
        if selected == "待审核":
            return label in {"待审核", "修改待审核"}
        if selected == "被驳回":
            return product.status is ProductStatus.DRAFT and bool(product.reject_reason)
        return label == selected

    def _selected_product(self) -> Product | None:
        selection = self.product_tree.selection()
        if not selection:
            messagebox.showinfo("请选择商品", "请先在列表中选择一件商品", parent=self)
            return None
        product_id = selection[0]
        return next(
            (product for product in self._products if product.product_id == product_id),
            None,
        )

    def _open_selected(self) -> None:
        product = self._selected_product()
        if product:
            self.app.open_product(product.product_id, back="seller")

    def _publish(self) -> None:
        dialog = ProductFormDialog(self)
        if dialog.result is None:
            return
        result = dialog.result
        self.app.perform(
            lambda: self.app.ctx.products.create_product(
                self.app.current_user, result.payload, submit=result.submit
            ),
            success="商品已提交审核" if result.submit else "草稿已保存",
            refresh=self.refresh,
        )

    def _edit_selected(self) -> None:
        product = self._selected_product()
        if product is None:
            return
        dialog = ProductFormDialog(self, product)
        if dialog.result is None:
            return
        result = dialog.result

        def action():
            edited = self.app.ctx.products.update_product(
                self.app.current_user, product.product_id, result.payload
            )
            if result.submit and edited.status in {
                ProductStatus.DRAFT,
                ProductStatus.OFFLINE,
                ProductStatus.VIOLATED,
            }:
                edited = self.app.ctx.products.submit_for_review(
                    self.app.current_user, product.product_id
                )
            return edited

        self.app.perform(
            action,
            success="已提交审核" if result.submit else "草稿已保存",
            refresh=self.refresh,
        )

    def _submit_selected(self) -> None:
        product = self._selected_product()
        if product:
            self.app.perform(
                lambda: self.app.ctx.products.submit_for_review(
                    self.app.current_user, product.product_id
                ),
                success="已提交审核",
                refresh=self.refresh,
            )

    def _offline_selected(self) -> None:
        product = self._selected_product()
        if product and messagebox.askyesno("下架商品", "确定要下架该商品吗？", parent=self):
            self.app.perform(
                lambda: self.app.ctx.products.offline(
                    self.app.current_user, product.product_id
                ),
                success="商品已下架",
                refresh=self.refresh,
            )

    def _delete_selected(self) -> None:
        product = self._selected_product()
        if product and messagebox.askyesno(
            "删除商品", "商品将移入回收站，确定继续吗？", parent=self
        ):
            self.app.perform(
                lambda: self.app.ctx.products.delete_product(
                    self.app.current_user, product.product_id
                ),
                success="已移入回收站",
                refresh=self.refresh,
            )

    def _restore_selected(self) -> None:
        product = self._selected_product()
        if product:
            self.app.perform(
                lambda: self.app.ctx.products.restore_product(
                    self.app.current_user, product.product_id
                ),
                success="商品已恢复到草稿",
                refresh=self.refresh,
            )

    def _purge_selected(self) -> None:
        product = self._selected_product()
        if product and messagebox.askyesno(
            "彻底删除", "彻底删除后不可恢复，确定继续吗？", parent=self
        ):
            self.app.perform(
                lambda: self.app.ctx.products.purge_product(
                    self.app.current_user, product.product_id
                ),
                success="商品已彻底删除",
                refresh=self.refresh,
            )

    # ----------------------------------------------------------- reservations
    def _build_reservations_tab(self) -> None:
        tk.Label(
            self.reservations_tab,
            text="同一商品同时只能确认一位买家，确认后其他申请会自动关闭并通知。",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(10, 8))
        self.reservation_tree_frame, self.reservation_tree = make_tree(
            self.reservations_tab,
            (
                ("product", "商品", 280),
                ("buyer", "买家", 100),
                ("status", "预约状态", 90),
                ("product_status", "商品状态", 100),
                ("created", "申请时间", 120),
                ("note", "备注", 180),
            ),
            height=12,
        )
        actions = tk.Frame(self.reservations_tab, bg=COLORS["bg"])
        actions.pack(side="bottom", fill="x", pady=8)
        self.reservation_tree_frame.pack(fill="both", expand=True)
        self.reservation_tree.bind("<Double-1>", lambda _event: self._open_reservation_product())
        ttk.Button(
            actions, text="确认预约", style="Primary.TButton", command=self._confirm_reservation
        ).pack(side="left")
        ttk.Button(
            actions, text="拒绝申请", style="Ghost.TButton", command=self._reject_reservation
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="取消预约", style="Ghost.TButton", command=self._cancel_reservation
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="确认交易完成", style="Secondary.TButton", command=self._confirm_trade
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="申请平台介入", style="Ghost.TButton", command=self._request_dispute
        ).pack(side="left", padx=6)
        ttk.Button(
            actions, text="查看商品", style="Ghost.TButton", command=self._open_reservation_product
        ).pack(side="right")

    def _render_reservations(self) -> None:
        for item in self.reservation_tree.get_children():
            self.reservation_tree.delete(item)
        for reservation in self._reservations:
            self.reservation_tree.insert(
                "",
                "end",
                iid=reservation.reservation_id,
                values=(
                    reservation.product_title,
                    reservation.buyer_nickname,
                    reservation_status_label(reservation.status),
                    product_status_label(reservation.product_status),
                    reservation.created_at.strftime("%m-%d %H:%M"),
                    reservation.note or "—",
                ),
            )

    def _selected_reservation(self) -> Reservation | None:
        selection = self.reservation_tree.selection()
        if not selection:
            messagebox.showinfo("请选择预约", "请先在列表中选择一条预约", parent=self)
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

    def _confirm_reservation(self) -> None:
        reservation = self._selected_reservation()
        if reservation is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reservations.confirm(
                self.app.current_user, reservation.reservation_id
            ),
            success="已确认该买家，商品进入已预订状态",
            refresh=self.refresh,
        )

    def _reject_reservation(self) -> None:
        reservation = self._selected_reservation()
        if reservation and messagebox.askyesno("拒绝预约", "确定拒绝该预约申请吗？", parent=self):
            self.app.perform(
                lambda: self.app.ctx.reservations.reject(
                    self.app.current_user, reservation.reservation_id
                ),
                success="已拒绝该预约",
                refresh=self.refresh,
            )

    def _cancel_reservation(self) -> None:
        reservation = self._selected_reservation()
        if reservation and messagebox.askyesno(
            "取消预约",
            "取消后商品会重新开放，原申请不会自动恢复。确定继续吗？",
            parent=self,
        ):
            self.app.perform(
                lambda: self.app.ctx.reservations.cancel(
                    self.app.current_user, reservation.reservation_id
                ),
                success="预约已取消，商品重新开放",
                refresh=self.refresh,
            )

    def _confirm_trade(self) -> None:
        reservation = self._selected_reservation()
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

    def _request_dispute(self) -> None:
        reservation = self._selected_reservation()
        if reservation is None:
            return
        dialog = TextPromptDialog(
            self,
            "申请平台介入",
            "请说明需要平台核实的情况（至少 4 个字）。",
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

    def _open_reservation_product(self) -> None:
        reservation = self._selected_reservation()
        if reservation:
            self.app.open_product(reservation.product_id, back="seller")

    # ------------------------------------------------------------------ stats
    def _build_stats_tab(self) -> None:
        self.stats_scroll = ScrollableFrame(self.stats_tab, bg=COLORS["bg"])
        self.stats_scroll.pack(fill="both", expand=True, pady=(10, 0))

    def _render_stats(self) -> None:
        clear_children(self.stats_scroll.inner)
        stats = self.app.ctx.stats.seller_stats(self.app.current_user)
        tk.Label(
            self.stats_scroll.inner,
            text="经营数据",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(15, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))
        grid = tk.Frame(self.stats_scroll.inner, bg=COLORS["bg"])
        grid.pack(fill="x")
        for index, item in enumerate(stats.items):
            accent = COLORS["primary"]
            if item.key in {"violated", "rejected"}:
                accent = COLORS["danger"]
            elif item.key in {"pending", "views", "favorites", "reservations"}:
                accent = COLORS["warning"] if item.key == "pending" else COLORS["info"]
            StatCard(
                grid,
                item.label,
                item.value,
                accent=accent,
                command=lambda key=item.key: self._on_stat_clicked(key),
            ).grid(
                row=index // 4,
                column=index % 4,
                sticky="nsew",
                padx=(0 if index % 4 == 0 else 8, 0),
                pady=(0, 8),
            )
        for column in range(4):
            grid.columnconfigure(column, weight=1)
        tk.Label(
            self.stats_scroll.inner,
            text=(
                "说明：浏览与收藏为累计值；待审核包含新发布和修改待审核；"
                "数据严格限定为当前账号自己的商品。"
            ),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(12, 0))

    def _on_stat_clicked(self, key: str) -> None:
        mapping = {
            "on_sale": "在售中",
            "pending": "待审核",
            "offline": "已下架",
            "sold": "已售出",
            "rejected": "被驳回",
            "violated": "违规下架",
            "views": "全部",
            "favorites": "全部",
            "reservations": "全部",
        }
        if key == "reservations":
            self.notebook.select(self.reservations_tab)
            return
        self._filter.set(mapping.get(key, "全部"))
        self.notebook.select(self.products_tab)
        self._render_products()

    # ------------------------------------------------------------------ load
    def refresh(self) -> None:
        """Reload products, reservations and dashboard counters."""
        user = self.app.current_user
        if user is None:
            return
        if not user.is_certified and user.role.value != "admin":
            clear_children(self)
            EmptyState(
                self,
                "开通卖家权限后即可发布商品、管理预约",
                action_text="去完成校园认证",
                command=lambda: self.app.navigate("profile"),
            ).pack(fill="both", expand=True)
            return
        try:
            self._products = self.app.ctx.products.list_my_products(user)
            self._reservations = self.app.ctx.reservations.list_received(user)
        except DomainError as exc:
            messagebox.showwarning("无法加载卖家中心", str(exc), parent=self)
            return
        self._render_products()
        self._render_reservations()
        self._render_stats()
