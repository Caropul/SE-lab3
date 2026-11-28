"""Login / registration screen."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.config import DEMO_ACCOUNTS, DEMO_CODE_HINT
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import CodeTicket, User
from campus_trade.ui.theme import COLORS, font

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class LoginView(tk.Frame):
    """Phone + verification code entry with one-click demo accounts."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the login screen."""
        super().__init__(app, bg=COLORS["bg"])
        self.app = app
        self._ticket: CodeTicket | None = None
        self._build()

    def _build(self) -> None:
        brand = tk.Frame(self, bg="#0E6E6E")
        brand.place(relx=0, rely=0, relwidth=0.46, relheight=1)
        tk.Label(
            brand,
            text="校园易物",
            bg="#0E6E6E",
            fg="white",
            font=font(34, "bold"),
            anchor="w",
        ).pack(fill="x", padx=54, pady=(92, 0))
        tk.Label(
            brand,
            text="CampusTrade · 可信的校园二手交易",
            bg="#0E6E6E",
            fg="#C8F0EF",
            font=font(12),
            anchor="w",
            wraplength=440,
            justify="left",
        ).pack(fill="x", padx=56, pady=(8, 30))
        features = (
            ("🔎", "多条件搜索", "按分类、价格、校区、成色快速找到好物"),
            ("🤝", "预约锁单", "卖家确认后锁定商品，避免一物多卖"),
            ("🛡", "平台守护", "校园认证、审核留痕、举报与审计全流程"),
            ("💬", "站内私聊", "不暴露手机号，交易沟通更安心"),
        )
        for icon, title, description in features:
            row = tk.Frame(brand, bg="#0E6E6E")
            row.pack(fill="x", padx=54, pady=10)
            tk.Label(
                row, text=icon, bg="#0E6E6E", fg="white", font=font(18)
            ).pack(side="left", padx=(0, 12))
            text = tk.Frame(row, bg="#0E6E6E")
            text.pack(side="left", fill="x", expand=True)
            tk.Label(
                text,
                text=title,
                bg="#0E6E6E",
                fg="white",
                font=font(11, "bold"),
                anchor="w",
            ).pack(fill="x")
            tk.Label(
                text,
                text=description,
                bg="#0E6E6E",
                fg="#B5E4E4",
                font=font(9),
                anchor="w",
                wraplength=430,
                justify="left",
            ).pack(fill="x")
        tk.Label(
            brand,
            text="软件工程实验三 · Python / Tkinter / SQLite",
            bg="#0E6E6E",
            fg="#9AD6D6",
            font=font(9),
            anchor="w",
        ).pack(side="bottom", fill="x", padx=56, pady=28)

        right = tk.Frame(self, bg=COLORS["bg"])
        right.place(relx=0.46, rely=0, relwidth=0.54, relheight=1)
        box = tk.Frame(
            right,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        box.place(relx=0.5, rely=0.5, anchor="center", width=490, height=650)
        inner = tk.Frame(box, bg=COLORS["card"])
        inner.pack(fill="both", expand=True, padx=38, pady=30)
        tk.Label(
            inner,
            text="手机号登录 / 注册",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(20, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text="未注册的手机号验证通过后将自动创建买家账号",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            wraplength=400,
            justify="left",
        ).pack(fill="x", pady=(6, 22))

        tk.Label(
            inner,
            text="手机号",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        self.var_phone = tk.StringVar()
        phone_entry = ttk.Entry(inner, textvariable=self.var_phone, font=font(12))
        phone_entry.pack(fill="x", ipady=4)
        phone_entry.focus_set()
        phone_entry.bind("<Return>", lambda _event: self._login())

        tk.Label(
            inner,
            text="验证码",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(16, 4))
        code_row = tk.Frame(inner, bg=COLORS["card"])
        code_row.pack(fill="x")
        self.var_code = tk.StringVar()
        code_entry = ttk.Entry(code_row, textvariable=self.var_code, font=font(12))
        code_entry.pack(side="left", fill="x", expand=True, ipady=4)
        code_entry.bind("<Return>", lambda _event: self._login())
        ttk.Button(
            code_row,
            text="获取验证码",
            style="Secondary.TButton",
            command=self._send_code,
        ).pack(side="right", padx=(8, 0))

        self.var_hint = tk.StringVar(value=DEMO_CODE_HINT)
        tk.Label(
            inner,
            textvariable=self.var_hint,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
            wraplength=340,
            justify="left",
        ).pack(fill="x", pady=(8, 8))

        ttk.Button(
            inner,
            text="登录 / 注册",
            style="Primary.TButton",
            command=self._login,
        ).pack(fill="x", ipady=5, pady=(8, 16))
        ttk.Separator(inner, orient="horizontal").pack(fill="x", pady=(2, 12))
        tk.Label(
            inner,
            text="演示账号一键登录（开发模式）",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        demo_row = tk.Frame(inner, bg=COLORS["card"])
        demo_row.pack(fill="x")
        for index, (phone, nickname, role) in enumerate(DEMO_ACCOUNTS):
            ttk.Button(
                demo_row,
                text=f"{nickname}·{role}",
                style="Ghost.TButton",
                command=lambda p=phone: self._quick_login(p),
            ).grid(row=index // 2, column=index % 2, sticky="ew", padx=2, pady=2)
        demo_row.columnconfigure(0, weight=1)
        demo_row.columnconfigure(1, weight=1)
        ttk.Button(
            inner,
            text="先随便看看（游客浏览）",
            style="Link.TButton",
            command=self.app.on_guest,
        ).pack(pady=(14, 0))

    def _send_code(self) -> None:
        phone = self.var_phone.get().strip()
        try:
            ticket = self.app.ctx.auth.request_code(phone)
        except DomainError as exc:
            messagebox.showwarning("无法获取验证码", str(exc), parent=self)
            return
        self._ticket = ticket
        if ticket.debug_code:
            self.var_code.set(ticket.debug_code)
            self.var_hint.set(
                f"开发模式验证码：{ticket.debug_code}（{ticket.ttl_seconds} 秒内有效，已自动填入）"
            )
        else:
            self.var_hint.set("验证码已发送，请留意短信")

    def _login(self) -> None:
        phone = self.var_phone.get().strip()
        code = self.var_code.get().strip()
        try:
            user = self.app.ctx.auth.login(phone, code)
        except DomainError as exc:
            messagebox.showwarning("登录失败", str(exc), parent=self)
            return
        self.app.on_logged_in(user)

    def _quick_login(self, phone: str) -> None:
        try:
            ticket = self.app.ctx.auth.request_code(phone)
            if not ticket.debug_code:
                messagebox.showinfo(
                    "演示模式",
                    "当前不是开发模式，请手动输入收到的验证码。",
                    parent=self,
                )
                self.var_phone.set(phone)
                return
            user: User = self.app.ctx.auth.login(phone, ticket.debug_code)
        except DomainError as exc:
            messagebox.showwarning("演示登录失败", str(exc), parent=self)
            return
        self.app.on_logged_in(user)
