"""Profile, campus certification and phone rebinding."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.config import CAMPUS_CODES, DEMO_CAMPUS_CODE
from campus_trade.domain.enums import CodePurpose, UserRole
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import User
from campus_trade.ui.dialogs import ModalDialog, TextPromptDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import ScrollableFrame, StatusBadge, clear_children

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class RebindPhoneDialog(ModalDialog):
    """Two-step phone rebinding dialog."""

    def __init__(self, app: "MarketApp", parent: tk.Misc) -> None:
        """Build the rebind form with a code request button."""
        super().__init__(parent, "换绑手机号", width=500, height=330)
        self.app = app
        self.result: User | None = None
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True, padx=20, pady=18)
        tk.Label(
            body,
            text="新手机号",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        self.var_phone = tk.StringVar()
        ttk.Entry(body, textvariable=self.var_phone).pack(fill="x")
        tk.Label(
            body,
            text="验证码",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(12, 4))
        row = tk.Frame(body, bg=COLORS["card"])
        row.pack(fill="x")
        self.var_code = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_code).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(
            row,
            text="获取验证码",
            style="Secondary.TButton",
            command=self._send_code,
        ).pack(side="right", padx=(8, 0))
        self.hint = tk.Label(
            body,
            text="换绑后旧手机号将无法登录",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        )
        self.hint.pack(fill="x", pady=(8, 0))
        buttons = tk.Frame(body, bg=COLORS["card"])
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(
            buttons, text="取消", style="Ghost.TButton", command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text="确认换绑", style="Primary.TButton", command=self._confirm
        ).pack(side="right", padx=(0, 8))
        self.wait()

    def _send_code(self) -> None:
        try:
            ticket = self.app.ctx.auth.request_code(
                self.var_phone.get().strip(), purpose=CodePurpose.REBIND
            )
        except DomainError as exc:
            messagebox.showwarning("无法获取验证码", str(exc), parent=self)
            return
        if ticket.debug_code:
            self.var_code.set(ticket.debug_code)
            self.hint.configure(
                text=f"开发模式验证码：{ticket.debug_code}（已自动填入）"
            )
        else:
            self.hint.configure(text="验证码已发送")

    def _confirm(self) -> None:
        try:
            user = self.app.ctx.auth.rebind_phone(
                self.app.current_user,
                self.var_phone.get().strip(),
                self.var_code.get().strip(),
            )
        except DomainError as exc:
            messagebox.showwarning("换绑失败", str(exc), parent=self)
            return
        self.result = user
        self.destroy()


class ProfileView(tk.Frame):
    """Account overview, certification and security settings."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the profile page."""
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._build()
        self.refresh()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=24, pady=14)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="个人中心",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="管理你的认证信息与账号安全",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        self.scroll = ScrollableFrame(wrapper, bg=COLORS["bg"])
        self.scroll.pack(fill="both", expand=True, pady=(12, 0))

    def refresh(self) -> None:
        """Rebuild the profile body from the current session user."""
        clear_children(self.scroll.inner)
        user = self.app.current_user
        if user is None:
            return
        content = tk.Frame(self.scroll.inner, bg=COLORS["bg"])
        content.pack(fill="both", expand=True)
        left = tk.Frame(content, bg=COLORS["bg"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        right = tk.Frame(content, bg=COLORS["bg"])
        right.pack(side="right", fill="both", expand=True, padx=(12, 0))
        self._account_card(left, user)
        self._certification_card(right, user)
        self._security_card(left, user)
        self._stats_card(right, user)

    def _card(self, parent: tk.Frame) -> tk.Frame:
        outer = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        outer.pack(fill="x", pady=(0, 12))
        inner = tk.Frame(outer, bg=COLORS["card"])
        inner.pack(fill="x", padx=20, pady=18)
        return inner

    def _account_card(self, parent: tk.Frame, user: User) -> None:
        card = self._card(parent)
        row = tk.Frame(card, bg=COLORS["card"])
        row.pack(fill="x")
        tk.Label(
            row,
            text=user.nickname[:1] or "?",
            bg="#B7E4E4",
            fg=COLORS["primary_dark"],
            font=font(22, "bold"),
            width=3,
            height=1,
        ).pack(side="left", padx=(0, 14), ipady=8)
        info = tk.Frame(row, bg=COLORS["card"])
        info.pack(side="left", fill="x", expand=True)
        name_row = tk.Frame(info, bg=COLORS["card"])
        name_row.pack(fill="x")
        tk.Label(
            name_row,
            text=user.nickname,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(15, "bold"),
        ).pack(side="left")
        role_label = {
            UserRole.BUYER: "买家",
            UserRole.SELLER: "卖家",
            UserRole.ADMIN: "管理员",
        }[user.role]
        StatusBadge(name_row, role_label, status=role_label).pack(
            side="left", padx=8
        )
        if user.is_certified:
            StatusBadge(name_row, "已认证", status="已发布").pack(side="left")
        tk.Label(
            info,
            text=user.masked_phone,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(4, 0))
        tk.Label(
            info,
            text=f"{user.school or '未认证'} · {user.campus or '未选择校区'}",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x")
        ttk.Button(
            card,
            text="修改昵称",
            style="Ghost.TButton",
            command=self._edit_nickname,
        ).pack(anchor="w", pady=(12, 0))

    def _certification_card(self, parent: tk.Frame, user: User) -> None:
        card = self._card(parent)
        tk.Label(
            card,
            text="校园认证",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(12, "bold"),
            anchor="w",
        ).pack(fill="x")
        if user.is_certified:
            tk.Label(
                card,
                text=(
                    f"已通过 {user.school} · {user.campus} 认证，"
                    "可以在校园内发布二手商品。"
                ),
                bg=COLORS["success_light"],
                fg=COLORS["success"],
                font=font(9),
                anchor="w",
                padx=10,
                pady=8,
                wraplength=420,
                justify="left",
            ).pack(fill="x", pady=(8, 10))
            tk.Label(
                card,
                text="如需更换校区，可输入新校区的认证码重新认证。",
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=font(9),
                anchor="w",
            ).pack(fill="x")
        else:
            tk.Label(
                card,
                text="完成认证后才能发布商品。认证信息只展示学校与校区。",
                bg=COLORS["warning_light"],
                fg=COLORS["warning"],
                font=font(9),
                anchor="w",
                padx=10,
                pady=8,
                wraplength=420,
                justify="left",
            ).pack(fill="x", pady=(8, 10))
        row = tk.Frame(card, bg=COLORS["card"])
        row.pack(fill="x", pady=(8, 0))
        self.var_campus_code = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_campus_code).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(
            row,
            text="提交认证",
            style="Primary.TButton",
            command=self._certify,
        ).pack(side="right", padx=(8, 0))
        tk.Label(
            card,
            text=f"演示认证码：{DEMO_CAMPUS_CODE}（南大仙林）",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(6, 0))
        codes = "；".join(f"{code}" for code in list(CAMPUS_CODES)[:4])
        tk.Label(
            card,
            text=f"可用认证码：{codes}",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
            wraplength=420,
            justify="left",
        ).pack(fill="x", pady=(2, 0))

    def _security_card(self, parent: tk.Frame, user: User) -> None:
        card = self._card(parent)
        tk.Label(
            card,
            text="账号安全",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(12, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            card,
            text=f"登录手机号：{user.masked_phone}（数据库不保存明文验证码）",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(6, 8))
        row = tk.Frame(card, bg=COLORS["card"])
        row.pack(fill="x")
        ttk.Button(
            row, text="换绑手机号", style="Secondary.TButton", command=self._rebind
        ).pack(side="left")
        ttk.Button(
            row, text="退出登录", style="Ghost.TButton", command=self.app.logout
        ).pack(side="left", padx=8)

    def _stats_card(self, parent: tk.Frame, user: User) -> None:
        card = self._card(parent)
        tk.Label(
            card,
            text="我的数据",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(12, "bold"),
            anchor="w",
        ).pack(fill="x")
        try:
            if user.is_certified and user.role is not UserRole.ADMIN:
                stats = self.app.ctx.stats.seller_stats(user)
                entries = [(item.label, item.value) for item in stats.items[:4]]
            else:
                stats = self.app.ctx.stats.buyer_stats(user)
                entries = [(item.label, item.value) for item in stats.items]
        except DomainError:
            entries = []
        for label, value in entries:
            row = tk.Frame(card, bg=COLORS["card"])
            row.pack(fill="x", pady=3)
            tk.Label(
                row,
                text=label,
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=font(9),
            ).pack(side="left")
            tk.Label(
                row,
                text=str(value),
                bg=COLORS["card"],
                fg=COLORS["primary"],
                font=font(12, "bold"),
            ).pack(side="right")
        ttk.Button(
            card,
            text="前往卖家中心",
            style="Link.TButton",
            command=lambda: self.app.navigate("seller"),
        ).pack(anchor="w", pady=(10, 0))

    def _edit_nickname(self) -> None:
        dialog = TextPromptDialog(
            self,
            "修改昵称",
            "请输入新的昵称（2-20 个字符）",
            initial=self.app.current_user.nickname,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.users.update_nickname(
                self.app.current_user, dialog.result
            ),
            success="昵称已更新",
            refresh=self.app.after_profile_change,
        )

    def _certify(self) -> None:
        code = self.var_campus_code.get().strip()
        self.app.perform(
            lambda: self.app.ctx.users.certify(self.app.current_user, code),
            success="认证通过，已开通卖家权限",
            refresh=self.app.after_profile_change,
        )

    def _rebind(self) -> None:
        dialog = RebindPhoneDialog(self.app, self)
        if dialog.result is None:
            return
        self.app.after_profile_change()
        messagebox.showinfo("换绑成功", "新的手机号已生效", parent=self.app)
