"""Product detail page with role-aware actions and trade controls."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.domain.enums import ProductStatus
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import Product, TradeStatus
from campus_trade.domain.labels import product_status_label
from campus_trade.domain.validators import mask_contact_info
from campus_trade.ui.dialogs import ProductFormDialog, ReportDialog, TextPromptDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import ScrollableFrame, StatusBadge, clear_children
from campus_trade.utils import format_price, relative_time

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp

_IMAGE_COLORS = ("#E0F2F1", "#E8F0FE", "#FEF3C7", "#FCE7F3", "#EDE9FE", "#DCFCE7")


class ProductDetailView(tk.Frame):
    """Full product detail with purchase, chat and management actions."""

    def __init__(self, app: "MarketApp", product_id: str, back: str = "home") -> None:
        """Create the detail page.

        Args:
            app: Root application.
            product_id: Product to display.
            back: Navigation target for the back button.
        """
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self.product_id = product_id
        self.back = back
        self.product: Product | None = None
        self._photo: tk.PhotoImage | None = None
        self._build_shell()
        self.refresh()

    def _build_shell(self) -> None:
        top = tk.Frame(self, bg=COLORS["bg"])
        top.pack(fill="x", padx=28, pady=(16, 0))
        ttk.Button(
            top,
            text="‹ 返回",
            style="Ghost.TButton",
            command=lambda: self.app.navigate(self.back),
        ).pack(side="left")
        self.action_host = tk.Frame(self, bg=COLORS["bg"])
        self.action_host.pack(side="bottom", fill="x", padx=28, pady=(0, 10))
        self.scroll = ScrollableFrame(self, bg=COLORS["bg"])
        self.scroll.pack(fill="both", expand=True, padx=20, pady=(4, 4))

    def refresh(self) -> None:
        """Reload the product and rebuild the page body."""
        clear_children(self.scroll.inner)
        clear_children(self.action_host)
        try:
            product = self.app.ctx.products.get_detail(
                self.app.current_user,
                self.product_id,
                viewer_key=self.app.session_key,
            )
        except DomainError as exc:
            self._render_error(str(exc))
            return
        self.product = product
        self._render(product)
        self.scroll.scroll_to_top()

    def _render_error(self, message: str) -> None:
        clear_children(self.action_host)
        box = tk.Frame(self.scroll.inner, bg=COLORS["bg"])
        box.pack(fill="both", expand=True, pady=80)
        tk.Label(
            box, text="😕", bg=COLORS["bg"], fg=COLORS["muted"], font=font(32)
        ).pack()
        tk.Label(
            box,
            text=message,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(12),
        ).pack(pady=(10, 16))
        ttk.Button(
            box,
            text="返回",
            style="Secondary.TButton",
            command=lambda: self.app.navigate(self.back),
        ).pack()

    def _render(self, product: Product) -> None:
        user = self.app.current_user
        is_owner = user is not None and product.seller_id == user.user_id
        is_admin = user is not None and user.role.value == "admin"
        body = tk.Frame(self.scroll.inner, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=8)

        status_row = tk.Frame(body, bg=COLORS["bg"])
        status_row.pack(fill="x", pady=(0, 8))
        display_label = (
            product.display_status_label
            if is_owner or is_admin
            else product_status_label(product.status)
        )
        StatusBadge(
            status_row, display_label, status=product.status
        ).pack(side="left")
        tk.Label(
            status_row,
            text=(
                f"浏览 {product.view_count} · 收藏 {product.favorite_count}"
                if is_owner or is_admin
                else f"收藏 {product.favorite_count}"
            ),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="right", pady=4)

        main = tk.Frame(body, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        left = tk.Frame(main, bg=COLORS["bg"])
        left.pack(side="left", fill="both", expand=False, padx=(0, 16))
        right = tk.Frame(main, bg=COLORS["bg"])
        right.pack(side="right", fill="both", expand=True)
        self._render_image(left, product, display_label)
        self._render_info(right, product, is_owner=is_owner, is_admin=is_admin)
        self._render_seller(body, product, is_owner=is_owner)
        self._render_description(body, product)
        self._render_actions(
            self.action_host, product, is_owner=is_owner, is_admin=is_admin
        )

    def _render_image(self, parent: tk.Frame, product: Product, label: str) -> None:
        holder = tk.Frame(
            parent,
            bg=COLORS["card"],
            width=390,
            height=390,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        holder.pack()
        holder.pack_propagate(False)
        loaded = False
        if product.cover_image and not product.cover_image.startswith("placeholder://"):
            path = Path(product.cover_image)
            if path.is_file():
                try:
                    self._photo = tk.PhotoImage(file=str(path))
                    label = tk.Label(holder, image=self._photo, bg="#EEF6F6")
                    label.pack(fill="both", expand=True)
                    loaded = True
                except tk.TclError:
                    loaded = False
        if not loaded:
            color = _IMAGE_COLORS[
                sum(product.product_id.encode()) % len(_IMAGE_COLORS)
            ]
            canvas = tk.Canvas(
                holder, bg=color, highlightthickness=0, width=388, height=388
            )
            canvas.pack(fill="both", expand=True)
            canvas.create_text(
                194,
                172,
                text="[ 商品实物图 ]",
                fill="#7C8B8B",
                font=font(15),
            )
            canvas.create_text(
                194,
                208,
                text=f"{product.category} · {product.condition}",
                fill="#8FA0A0",
                font=font(10),
            )
        badge = StatusBadge(holder, label, status=product.status)
        badge.place(x=12, y=12)
        if len(product.images) > 1:
            tk.Label(
                holder,
                text=f"共 {len(product.images)} 张图",
                bg="#000000",
                fg="white",
                font=font(8),
                padx=6,
                pady=2,
            ).place(relx=0.97, rely=0.95, anchor="se")

    def _render_info(
        self, parent: tk.Frame, product: Product, *, is_owner: bool, is_admin: bool
    ) -> None:
        card = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=COLORS["card"])
        inner.pack(fill="both", expand=True, padx=20, pady=18)
        price_row = tk.Frame(inner, bg=COLORS["card"])
        price_row.pack(fill="x")
        tk.Label(
            price_row,
            text=f"¥{format_price(product.price)}",
            bg=COLORS["card"],
            fg=COLORS["price"],
            font=font(28, "bold"),
        ).pack(side="left")
        if product.original_price:
            tk.Label(
                price_row,
                text=f"¥{format_price(product.original_price)}",
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=font(10),
            ).pack(side="left", padx=(8, 0), pady=(10, 0))
        tk.Label(
            price_row,
            text=relative_time(product.published_at or product.created_at),
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="right", pady=(12, 0))
        tk.Label(
            inner,
            text=product.title,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(19, "bold"),
            anchor="w",
            wraplength=560,
            justify="left",
        ).pack(fill="x", pady=(10, 8))
        tags = tk.Frame(inner, bg=COLORS["card"])
        tags.pack(fill="x", pady=(0, 8))
        for text in (
            product.condition,
            product.category,
            f"{product.school}·{product.campus}",
        ):
            tk.Label(
                tags,
                text=text,
                bg="#F3F6F6",
                fg=COLORS["muted"],
                font=font(9),
                padx=8,
                pady=3,
            ).pack(side="left", padx=(0, 6))
        if product.status is ProductStatus.RESERVED:
            self._alert(
                inner,
                "该商品已被预订，交易完成前不可重复预约",
                COLORS["info_light"],
                COLORS["info"],
            )
        elif product.status is ProductStatus.SOLD:
            self._alert(
                inner,
                "该商品已完成交易，私聊会话只读",
                COLORS["success_light"],
                COLORS["success"],
            )
        elif product.status is ProductStatus.DISPUTED:
            self._alert(
                inner,
                "交易待处理：管理员正在核实，请勿线下交付",
                COLORS["danger_light"],
                COLORS["danger"],
            )
        if product.reject_reason:
            self._alert(
                inner,
                f"审核驳回原因：{product.reject_reason}",
                COLORS["danger_light"],
                COLORS["danger"],
            )
        if product.violation_reason:
            self._alert(
                inner,
                f"违规处理原因：{product.violation_reason}",
                COLORS["danger_light"],
                COLORS["danger"],
            )
        if is_owner and product.pending_revision:
            self._alert(
                inner,
                "你提交的修改正在审核中，当前页面仍展示原已发布内容",
                COLORS["warning_light"],
                COLORS["warning"],
            )
        info = tk.Frame(inner, bg=COLORS["card"])
        info.pack(fill="x", pady=(4, 0))
        tk.Label(
            info,
            text=f"📍 {product.trade_location}",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10),
            anchor="w",
        ).pack(fill="x", pady=2)
        tk.Label(
            info,
            text=f"🕒 发布于 {product.published_at:%Y-%m-%d %H:%M}"
            if product.published_at
            else "🕒 尚未发布",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=2)
        if is_owner or is_admin:
            trade = self._trade_status(product)
            if trade is not None and product.status in {
                ProductStatus.RESERVED,
                ProductStatus.DISPUTED,
            }:
                self._render_trade_box(inner, trade)

    def _alert(self, parent: tk.Frame, text: str, background: str, foreground: str) -> None:
        tk.Label(
            parent,
            text=text,
            bg=background,
            fg=foreground,
            font=font(9),
            anchor="w",
            padx=10,
            pady=6,
            wraplength=540,
            justify="left",
        ).pack(fill="x", pady=(0, 8))

    def _trade_status(self, product: Product) -> TradeStatus | None:
        try:
            return self.app.ctx.reservations.trade_status(
                self.app.current_user, product.product_id
            )
        except DomainError:
            return None

    def _render_trade_box(
        self, parent: tk.Frame, trade: TradeStatus
    ) -> None:
        box = tk.Frame(
            parent,
            bg="#F8FBFB",
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        box.pack(fill="x", pady=(10, 0))
        tk.Label(
            box,
            text="交易确认",
            bg="#F8FBFB",
            fg=COLORS["text"],
            font=font(10, "bold"),
            anchor="w",
        ).pack(fill="x", padx=10, pady=(8, 2))
        if trade.confirmations:
            for confirmation in trade.confirmations:
                label = "卖家" if confirmation.role == "seller" else "买家"
                tk.Label(
                    box,
                    text=(
                        f"✓ {label} {confirmation.nickname} 已确认 · "
                        f"{confirmation.confirmed_at:%m-%d %H:%M}"
                    ),
                    bg="#F8FBFB",
                    fg=COLORS["success"],
                    font=font(9),
                    anchor="w",
                ).pack(fill="x", padx=10)
        else:
            tk.Label(
                box,
                text="双方尚未确认交易完成",
                bg="#F8FBFB",
                fg=COLORS["muted"],
                font=font(9),
                anchor="w",
            ).pack(fill="x", padx=10)
        row = tk.Frame(box, bg="#F8FBFB")
        row.pack(fill="x", padx=10, pady=8)
        if trade.can_confirm and trade.product_status is ProductStatus.RESERVED:
            ttk.Button(
                row,
                text="我已确认交易完成",
                style="Primary.TButton",
                command=self._confirm_trade,
            ).pack(side="left")
            ttk.Button(
                row,
                text="申请平台介入",
                style="Ghost.TButton",
                command=self._request_dispute,
            ).pack(side="left", padx=6)
        elif trade.product_status is ProductStatus.DISPUTED:
            tk.Label(
                row,
                text="已申请介入，管理员核实后才能继续",
                bg="#F8FBFB",
                fg=COLORS["danger"],
                font=font(9),
            ).pack(side="left")

    def _render_seller(self, parent: tk.Frame, product: Product, *, is_owner: bool) -> None:
        card = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        card.pack(fill="x", pady=(14, 0))
        inner = tk.Frame(card, bg=COLORS["card"])
        inner.pack(fill="x", padx=18, pady=12)
        avatar = tk.Label(
            inner,
            text=product.seller_nickname[:1] or "?",
            bg="#B7E4E4",
            fg=COLORS["primary_dark"],
            font=font(16, "bold"),
            width=3,
            height=1,
        )
        avatar.pack(side="left", padx=(0, 12), ipady=6)
        info = tk.Frame(inner, bg=COLORS["card"])
        info.pack(side="left", fill="x", expand=True)
        name_row = tk.Frame(info, bg=COLORS["card"])
        name_row.pack(fill="x")
        tk.Label(
            name_row,
            text=product.seller_nickname,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(11, "bold"),
        ).pack(side="left")
        if product.seller_certified:
            StatusBadge(name_row, "已认证", status="已发布").pack(side="left", padx=6)
        tk.Label(
            info,
            text=f"{product.school} · {product.campus}",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))
        if not is_owner and self.app.current_user is not None:
            ttk.Button(
                inner,
                text="🚩 举报商品",
                style="Ghost.TButton",
                command=self._report,
            ).pack(side="right")

    def _render_description(self, parent: tk.Frame, product: Product) -> None:
        card = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        card.pack(fill="x", pady=(12, 0))
        inner = tk.Frame(card, bg=COLORS["card"])
        inner.pack(fill="x", padx=18, pady=14)
        tk.Label(
            inner,
            text="商品详情",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(11, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text=mask_contact_info(product.description),
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10),
            anchor="w",
            justify="left",
            wraplength=900,
        ).pack(fill="x", pady=(6, 0))
        tk.Label(
            inner,
            text=f"交易地点：{product.trade_location}（仅展示校内大致位置）",
            bg="#F7FAFA",
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            padx=10,
            pady=8,
        ).pack(fill="x", pady=(10, 0))

    def _render_actions(
        self, parent: tk.Frame, product: Product, *, is_owner: bool, is_admin: bool
    ) -> None:
        user = self.app.current_user
        action_card = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        action_card.pack(fill="x", pady=(14, 8))
        inner = tk.Frame(action_card, bg=COLORS["card"])
        inner.pack(fill="x", padx=18, pady=12)
        if is_owner:
            self._owner_actions(inner, product)
        elif user is not None:
            self._buyer_actions(inner, product, is_admin=is_admin)
        else:
            ttk.Button(
                inner,
                text="登录后预约 / 私聊",
                style="Primary.TButton",
                command=self.app.show_login,
            ).pack(side="left")
        tk.Label(
            inner,
            text="平台不介入线上支付，请在校内公共场所当面交易",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
        ).pack(side="right")

    def _buyer_actions(self, parent: tk.Frame, product: Product, *, is_admin: bool) -> None:
        favourite = self.app.ctx.products.is_favorite(self.app.current_user, product.product_id)
        ttk.Button(
            parent,
            text="♥ 已收藏" if favourite else "♡ 收藏",
            style="Secondary.TButton" if favourite else "Ghost.TButton",
            command=self._toggle_favorite,
        ).pack(side="left")
        can_chat = product.can_start_conversation
        ttk.Button(
            parent,
            text="💬 私聊卖家",
            style="Secondary.TButton",
            command=self._open_chat,
            state="normal" if can_chat else "disabled",
        ).pack(side="left", padx=8)
        can_reserve = (
            product.status is ProductStatus.PUBLISHED
            and product.seller_id != self.app.current_user.user_id
        )
        ttk.Button(
            parent,
            text="📅 预约购买",
            style="Primary.TButton",
            command=self._reserve,
            state="normal" if can_reserve else "disabled",
        ).pack(side="left", padx=(0, 8))
        if is_admin:
            ttk.Button(
                parent,
                text="管理员处理",
                style="Danger.TButton",
                command=self._admin_actions,
            ).pack(side="left", padx=8)

    def _owner_actions(self, parent: tk.Frame, product: Product) -> None:
        if product.status is ProductStatus.VIOLATED:
            ttk.Button(
                parent,
                text="修改违规商品",
                style="Primary.TButton",
                command=self._edit,
            ).pack(side="left", padx=(0, 8))
        elif product.status in {ProductStatus.DRAFT, ProductStatus.OFFLINE}:
            ttk.Button(
                parent,
                text="编辑商品",
                style="Secondary.TButton",
                command=self._edit,
            ).pack(side="left", padx=(0, 8))
            if not product.pending_revision:
                ttk.Button(
                    parent,
                    text="提交审核",
                    style="Primary.TButton",
                    command=self._submit,
                ).pack(side="left", padx=(0, 8))
        elif product.status is ProductStatus.PUBLISHED:
            ttk.Button(
                parent,
                text="编辑商品",
                style="Secondary.TButton",
                command=self._edit,
            ).pack(side="left", padx=(0, 8))
            ttk.Button(
                parent,
                text="下架商品",
                style="Ghost.TButton",
                command=self._offline,
            ).pack(side="left", padx=(0, 8))
        if product.status not in {
            ProductStatus.RESERVED,
            ProductStatus.SOLD,
            ProductStatus.DELETED,
        }:
            ttk.Button(
                parent,
                text="删除到回收站",
                style="Ghost.TButton",
                command=self._delete,
            ).pack(side="left", padx=(0, 8))
        ttk.Button(
            parent,
            text="查看预约列表",
            style="Secondary.TButton",
            command=self._show_reservations,
        ).pack(side="left", padx=(0, 8))

    # ----------------------------------------------------------- action impl
    def _toggle_favorite(self) -> None:
        self.app.perform(
            lambda: self.app.ctx.products.toggle_favorite(
                self.app.current_user, self.product_id
            ),
            success="收藏状态已更新",
            refresh=self.refresh,
        )

    def _open_chat(self) -> None:
        self.app.open_chat(self.product_id)

    def _reserve(self) -> None:
        dialog = TextPromptDialog(
            self,
            "预约购买",
            "给卖家留一句话（可选），例如方便交易的时间。",
            initial="你好，我想预约这件商品，方便约个时间当面看看吗？",
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reservations.reserve(
                self.app.current_user, self.product_id, dialog.result
            ),
            success="预约申请已提交，等待卖家确认",
            refresh=self.refresh,
        )

    def _report(self) -> None:
        dialog = ReportDialog(self, self.product.title if self.product else "商品")
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reports.report_product(
                self.app.current_user, self.product_id, dialog.result
            ),
            success="举报已提交，管理员会尽快处理",
        )

    def _confirm_trade(self) -> None:
        def action():
            result = self.app.ctx.reservations.confirm_trade(
                self.app.current_user, self.product_id
            )
            return result

        def done(result) -> None:
            messagebox.showinfo("交易确认", result.message, parent=self)
            self.refresh()

        self.app.perform(action, refresh=None, on_success=done)

    def _request_dispute(self) -> None:
        dialog = TextPromptDialog(
            self,
            "申请平台介入",
            "请说明需要平台核实的情况，管理员会在工作台处理。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reservations.request_dispute(
                self.app.current_user, self.product_id, dialog.result
            ),
            success="已申请平台介入，商品进入待处理状态",
            refresh=self.refresh,
        )

    def _edit(self) -> None:
        if self.product is None:
            return
        dialog = ProductFormDialog(self, self.product)
        if dialog.result is None:
            return
        result = dialog.result

        def action():
            product = self.app.ctx.products.update_product(
                self.app.current_user, self.product_id, result.payload
            )
            if result.submit and product.status in {
                ProductStatus.DRAFT,
                ProductStatus.OFFLINE,
                ProductStatus.VIOLATED,
            }:
                product = self.app.ctx.products.submit_for_review(
                    self.app.current_user, self.product_id
                )
            return product

        self.app.perform(
            action,
            success="商品已保存" if not result.submit else "已提交审核",
            refresh=self.refresh,
        )

    def _submit(self) -> None:
        self.app.perform(
            lambda: self.app.ctx.products.submit_for_review(
                self.app.current_user, self.product_id
            ),
            success="已提交审核，请耐心等待",
            refresh=self.refresh,
        )

    def _offline(self) -> None:
        if not messagebox.askyesno("下架商品", "确定要下架该商品吗？", parent=self):
            return
        self.app.perform(
            lambda: self.app.ctx.products.offline(
                self.app.current_user, self.product_id
            ),
            success="商品已下架",
            refresh=self.refresh,
        )

    def _delete(self) -> None:
        if not messagebox.askyesno(
            "删除商品", "商品将移入回收站，可在 30 天内恢复。继续？", parent=self
        ):
            return
        self.app.perform(
            lambda: self.app.ctx.products.delete_product(
                self.app.current_user, self.product_id
            ),
            success="商品已移入回收站",
            refresh=self.refresh,
        )

    def _show_reservations(self) -> None:
        self.app.navigate("seller", seller_tab="reservations", focus_product=self.product_id)

    def _admin_actions(self) -> None:
        self.app.navigate("admin", admin_tab="reviews", focus_product=self.product_id)
