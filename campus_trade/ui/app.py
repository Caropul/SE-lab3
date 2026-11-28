"""Application shell: window, navigation, session and error handling."""

from __future__ import annotations

import logging
import secrets
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from campus_trade.config import APP_NAME, APP_VERSION
from campus_trade.domain.enums import UserRole
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import User
from campus_trade.services.context import AppContext
from campus_trade.ui.admin_view import AdminView
from campus_trade.ui.browse_view import BrowseView, FavoritesView
from campus_trade.ui.buyer_view import BuyerReservationsView
from campus_trade.ui.login_view import LoginView
from campus_trade.ui.messages_view import MessagesView
from campus_trade.ui.product_detail import ProductDetailView
from campus_trade.ui.profile_view import ProfileView
from campus_trade.ui.seller_view import SellerCenterView
from campus_trade.ui.theme import COLORS, font, setup_theme

LOGGER = logging.getLogger(__name__)


class MarketApp(tk.Tk):
    """Root window that owns the session and swaps page frames."""

    def __init__(self, context: AppContext) -> None:
        """Create the desktop application.

        Args:
            context: Wired application services.
        """
        super().__init__()
        self.ctx = context
        self.current_user: User | None = None
        self.session_key = secrets.token_hex(8)
        self.current_page = "home"
        self._status_job: str | None = None
        self._page_frame: tk.Frame | None = None
        self.configure(bg=COLORS["bg"])
        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("1280x780")
        self.minsize(1120, 700)
        setup_theme(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show_login()

    # ------------------------------------------------------------------ login
    def show_login(self) -> None:
        """Show the phone login screen and clear the session."""
        self.current_user = None
        self.current_page = "login"
        self._clear_root()
        self.geometry("1180x720")
        login = LoginView(self)
        login.pack(fill="both", expand=True)
        self._page_frame = login

    def on_logged_in(self, user: User) -> None:
        """Enter the main shell after a successful login.

        Args:
            user: Authenticated account.
        """
        self.current_user = user
        self.geometry("1280x780")
        self._build_shell()
        self.navigate("home")
        self.set_status(f"欢迎回来，{user.nickname}")

    def on_guest(self) -> None:
        """Enter read-only guest mode (REQ-001).

        Guests may browse and search products; actions such as reserving,
        chatting or favouriting ask them to log in first.
        """
        self.current_user = None
        self.geometry("1280x780")
        self._build_shell()
        self.navigate("home")
        self.set_status("游客模式：登录后才能预约、收藏和私聊")

    def logout(self) -> None:
        """Return to the login screen."""
        if messagebox.askyesno("退出登录", "确定要退出当前账号吗？", parent=self):
            self.show_login()

    # ------------------------------------------------------------------- shell
    def _clear_root(self) -> None:
        for child in self.winfo_children():
            child.destroy()
        self._page_frame = None

    def _build_shell(self) -> None:
        self._clear_root()
        self.configure(bg=COLORS["bg"])
        self.sidebar = tk.Frame(
            self,
            bg=COLORS["sidebar"],
            width=216,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        right = tk.Frame(self, bg=COLORS["bg"])
        right.pack(side="right", fill="both", expand=True)
        self._build_topbar(right)
        self.content = tk.Frame(right, bg=COLORS["bg"])
        self.content.pack(fill="both", expand=True)
        self._build_statusbar(right)

    def _build_sidebar(self) -> None:
        brand = tk.Frame(self.sidebar, bg=COLORS["sidebar"])
        brand.pack(fill="x", padx=18, pady=(20, 12))
        tk.Label(
            brand,
            text="校园易物",
            bg=COLORS["sidebar"],
            fg=COLORS["primary_dark"],
            font=font(18, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            brand,
            text="CampusTrade",
            bg=COLORS["sidebar"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        ).pack(fill="x")
        tk.Frame(self.sidebar, bg=COLORS["border"], height=1).pack(
            fill="x", padx=16, pady=(8, 12)
        )
        self.nav_buttons: dict[str, tk.Button] = {}
        if self.current_user is None:
            items = [("home", "⌂", "首页")]
        else:
            items = [
                ("home", "⌂", "首页"),
                ("favorites", "♡", "我的收藏"),
                ("reservations", "▤", "我的预约"),
            ]
            if self.current_user.role is not UserRole.ADMIN:
                items.append(("seller", "◈", "卖家中心"))
            items.append(("messages", "✉", "消息中心"))
            if self.current_user.role is UserRole.ADMIN:
                items.append(("admin", "⚑", "管理工作台"))
            items.append(("profile", "☺", "个人中心"))
        for key, icon, label in items:
            button = tk.Button(
                self.sidebar,
                text=f"  {icon}   {label}",
                bg=COLORS["sidebar"],
                fg=COLORS["text"],
                activebackground=COLORS["primary_light"],
                activeforeground=COLORS["primary_dark"],
                relief="flat",
                bd=0,
                anchor="w",
                padx=20,
                pady=10,
                font=font(10),
                cursor="hand2",
                command=lambda page=key: self.navigate(page),
            )
            button.pack(fill="x", padx=10, pady=1)
            self.nav_buttons[key] = button

        bottom = tk.Frame(self.sidebar, bg=COLORS["sidebar"])
        bottom.pack(side="bottom", fill="x", padx=16, pady=16)
        tk.Frame(bottom, bg=COLORS["border"], height=1).pack(fill="x", pady=(0, 12))
        if self.current_user is not None:
            tk.Label(
                bottom,
                text=self.current_user.nickname,
                bg=COLORS["sidebar"],
                fg=COLORS["text"],
                font=font(10, "bold"),
                anchor="w",
            ).pack(fill="x")
            role = {
                UserRole.BUYER: "买家",
                UserRole.SELLER: "卖家",
                UserRole.ADMIN: "管理员",
            }[self.current_user.role]
            suffix = " · 已认证" if self.current_user.is_certified else ""
            tk.Label(
                bottom,
                text=f"{role}{suffix}",
                bg=COLORS["sidebar"],
                fg=COLORS["muted"],
                font=font(8),
                anchor="w",
            ).pack(fill="x")
        else:
            tk.Label(
                bottom,
                text="游客浏览",
                bg=COLORS["sidebar"],
                fg=COLORS["text"],
                font=font(10, "bold"),
                anchor="w",
            ).pack(fill="x")
            tk.Label(
                bottom,
                text="登录后可收藏、预约和私聊",
                bg=COLORS["sidebar"],
                fg=COLORS["muted"],
                font=font(8),
                anchor="w",
            ).pack(fill="x")
            ttk.Button(
                bottom,
                text="登录 / 注册",
                style="Primary.TButton",
                command=self.show_login,
            ).pack(fill="x", pady=(10, 0))
        tk.Button(
            bottom,
            text="退出登录" if self.current_user is not None else "返回登录页",
            bg=COLORS["sidebar"],
            fg=COLORS["danger"],
            activebackground=COLORS["sidebar"],
            relief="flat",
            bd=0,
            anchor="w",
            font=font(9),
            cursor="hand2",
            command=self.logout if self.current_user is not None else self.show_login,
        ).pack(fill="x", pady=(12, 0))

    def _build_topbar(self, parent: tk.Frame) -> None:
        topbar = tk.Frame(
            parent,
            bg=COLORS["card"],
            height=64,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        self.page_title = tk.Label(
            topbar,
            text="首页",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(15, "bold"),
            anchor="w",
        )
        self.page_title.pack(side="left", padx=24)
        self.page_subtitle = tk.Label(
            topbar,
            text="",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        )
        self.page_subtitle.pack(side="left", pady=(4, 0))
        self.badge_label = tk.Label(
            topbar,
            text="",
            bg=COLORS["card"],
            fg=COLORS["danger"],
            font=font(9, "bold"),
            cursor="hand2",
        )
        self.badge_label.pack(side="right", padx=(0, 18))
        self.badge_label.bind("<Button-1>", lambda _event: self.navigate("messages"))
        if self.current_user is not None:
            chip = tk.Frame(topbar, bg=COLORS["primary_light"])
            chip.pack(side="right", padx=(0, 18), pady=13)
            tk.Label(
                chip,
                text=f"{self.current_user.nickname} · {self.current_user.masked_phone}",
                bg=COLORS["primary_light"],
                fg=COLORS["primary_dark"],
                font=font(9, "bold"),
                padx=12,
                pady=5,
            ).pack()
        else:
            login_chip = tk.Label(
                topbar,
                text="游客 · 点击登录",
                bg=COLORS["primary_light"],
                fg=COLORS["primary_dark"],
                font=font(9, "bold"),
                padx=12,
                pady=5,
                cursor="hand2",
            )
            login_chip.pack(side="right", padx=(0, 18), pady=13)
            login_chip.bind("<Button-1>", lambda _event: self.show_login())

    def _build_statusbar(self, parent: tk.Frame) -> None:
        statusbar = tk.Frame(
            parent,
            bg=COLORS["card"],
            height=30,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        statusbar.pack(fill="x", side="bottom")
        statusbar.pack_propagate(False)
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(
            statusbar,
            textvariable=self.status_var,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        ).pack(side="left", padx=14)
        tk.Label(
            statusbar,
            text=f"SQLite · Python 3.13 · {APP_VERSION}",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
        ).pack(side="right", padx=14)

    # ------------------------------------------------------------------- pages
    def navigate(self, page: str, **kwargs: Any) -> tk.Frame:
        """Switch to a top-level page.

        Args:
            page: Page key (``home``, ``seller``, ``messages`` ...).
            **kwargs: Extra arguments forwarded to the page constructor.

        Returns:
            The created page frame.
        """
        if self.current_user is None and page not in {"home", "login"}:
            self.show_login()
            return self._page_frame or self
        page = "home" if page == "detail" else page
        if page == "home":
            view: tk.Frame = BrowseView(self)
        elif page == "favorites":
            view = FavoritesView(self)
        elif page == "reservations":
            view = BuyerReservationsView(self)
        elif page == "seller":
            view = SellerCenterView(
                self,
                initial_tab=kwargs.get("seller_tab", "products"),
                focus_product=kwargs.get("focus_product"),
            )
        elif page == "messages":
            view = MessagesView(self)
        elif page == "admin":
            view = AdminView(
                self,
                initial_tab=kwargs.get("admin_tab", "dashboard"),
                focus_product=kwargs.get("focus_product"),
            )
        elif page == "profile":
            view = ProfileView(self)
        else:
            view = BrowseView(self)
        self._swap(view, page)
        return view

    def open_product(self, product_id: str, back: str = "home") -> None:
        """Open a product detail page.

        Args:
            product_id: Product identifier.
            back: Page to return to.
        """
        view = ProductDetailView(self, product_id, back=back)
        self._swap(view, "detail", nav_page=None)
        self.page_title.configure(text="商品详情")
        self.page_subtitle.configure(text="")

    def open_chat(self, product_id: str) -> None:
        """Navigate to messages and open the product conversation.

        Args:
            product_id: Product to discuss.
        """
        view = self.navigate("messages")
        if isinstance(view, MessagesView):
            view.start_product_chat(product_id)

    def _swap(
        self,
        view: tk.Frame,
        page: str,
        *,
        nav_page: str | None = None,
    ) -> None:
        if self._page_frame is not None:
            self._page_frame.destroy()
        self._page_frame = view
        self.current_page = page
        view.pack(fill="both", expand=True)
        titles = {
            "home": ("首页", "浏览校园好物"),
            "favorites": ("我的收藏", "把心动留在这里"),
            "reservations": ("我的预约", "跟进每一笔线下交易"),
            "seller": ("卖家中心", "发布与管理你的闲置"),
            "messages": ("消息中心", "系统通知与私聊"),
            "admin": ("管理工作台", "审核与平台治理"),
            "profile": ("个人中心", "账号与认证"),
            "detail": ("商品详情", ""),
        }
        title, subtitle = titles.get(page, ("校园易物", ""))
        if hasattr(self, "page_title"):
            self.page_title.configure(text=title)
            self.page_subtitle.configure(text=subtitle)
        active = nav_page if nav_page is not None else page
        for key, button in self.nav_buttons.items():
            if key == active:
                button.configure(
                    bg=COLORS["primary_light"],
                    fg=COLORS["primary_dark"],
                    font=font(10, "bold"),
                )
            else:
                button.configure(
                    bg=COLORS["sidebar"], fg=COLORS["text"], font=font(10)
                )
        self.refresh_badges()

    # ---------------------------------------------------------------- actions
    def perform(
        self,
        func: Callable[[], Any],
        *,
        success: str | None = None,
        refresh: Callable[[], None] | None = None,
        on_success: Callable[[Any], None] | None = None,
    ) -> Any:
        """Run a service call and translate failures into clear dialogs.

        Args:
            func: Callable performing the use case.
            success: Optional status message shown after success.
            refresh: Optional refresh callback.
            on_success: Optional callback receiving the result.

        Returns:
            The callable's result, or ``None`` when it failed.
        """
        try:
            result = func()
        except DomainError as exc:
            messagebox.showwarning("操作未完成", str(exc), parent=self)
            self.set_status(str(exc))
            return None
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # The UI boundary must never crash the whole window; log and report.
            LOGGER.exception("Unhandled UI action failure")
            messagebox.showerror(
                "系统异常",
                f"操作过程中出现未预期的错误：{exc}\n请查看日志后重试。",
                parent=self,
            )
            return None
        if success:
            self.set_status(success)
        if on_success is not None:
            on_success(result)
        if refresh is not None:
            refresh()
        self.refresh_badges()
        return result

    def refresh_badges(self) -> None:
        """Update unread counters in the top bar."""
        if self.current_user is None or not hasattr(self, "badge_label"):
            return
        try:
            notifications = self.ctx.notifications.unread_count(self.current_user)
            messages = self.ctx.chat.unread_total(self.current_user)
        except DomainError:
            return
        parts = []
        if notifications:
            parts.append(f"🔔 {notifications}")
        if messages:
            parts.append(f"✉ {messages}")
        self.badge_label.configure(text="   ".join(parts))

    def set_status(self, message: str) -> None:
        """Show a transient message in the status bar.

        Args:
            message: Text to display.
        """
        if not hasattr(self, "status_var"):
            return
        self.status_var.set(message)
        if self._status_job is not None:
            self.after_cancel(self._status_job)
        self._status_job = self.after(6000, lambda: self.status_var.set("就绪"))

    def after_profile_change(self) -> None:
        """Reload the session user and rebuild the shell after certification."""
        if self.current_user is None:
            return
        with self.ctx.db.reader() as connection:
            user = self.ctx.users_repo.get(connection, self.current_user.user_id)
        if user is not None:
            self.current_user = user
        self._build_shell()
        self.navigate("profile")
        self.refresh_badges()

    def refresh_shell(self) -> None:
        """Rebuild the navigation shell and keep the current page."""
        page = self.current_page
        self._build_shell()
        self.navigate(page if page in {
            "home", "favorites", "reservations", "seller", "messages", "admin", "profile"
        } else "home")

    def _on_close(self) -> None:
        self.destroy()
