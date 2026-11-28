"""Visual theme for the Tkinter desktop client.

The palette follows the supplied mobile mock-ups: teal accent, white cards,
soft grey background and red prices.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from campus_trade.domain.enums import ProductStatus

FONT_FAMILY = "Microsoft YaHei UI"

COLORS: dict[str, str] = {
    "bg": "#F4F7F8",
    "card": "#FFFFFF",
    "sidebar": "#FFFFFF",
    "primary": "#00A6A6",
    "primary_dark": "#008787",
    "primary_light": "#E6F7F7",
    "text": "#1F2937",
    "muted": "#6B7280",
    "border": "#E5E7EB",
    "danger": "#E5484D",
    "danger_light": "#FDE8E8",
    "warning": "#D97706",
    "warning_light": "#FEF3C7",
    "success": "#15803D",
    "success_light": "#DCFCE7",
    "info": "#2563EB",
    "info_light": "#DBEAFE",
    "price": "#E5484D",
}

STATUS_STYLES: dict[str, tuple[str, str]] = {
    "草稿": (COLORS["muted"], "#F3F4F6"),
    "待审核": (COLORS["warning"], COLORS["warning_light"]),
    "修改待审核": (COLORS["warning"], COLORS["warning_light"]),
    "已发布": (COLORS["primary"], COLORS["primary_light"]),
    "已预订": (COLORS["info"], COLORS["info_light"]),
    "已下架": (COLORS["muted"], "#F3F4F6"),
    "违规下架": (COLORS["danger"], COLORS["danger_light"]),
    "已售出": (COLORS["success"], COLORS["success_light"]),
    "交易待处理": (COLORS["danger"], COLORS["danger_light"]),
    "回收站": (COLORS["muted"], "#F3F4F6"),
    "待确认": (COLORS["warning"], COLORS["warning_light"]),
    "已确认": (COLORS["success"], COLORS["success_light"]),
    "已取消": (COLORS["muted"], "#F3F4F6"),
    "已拒绝": (COLORS["danger"], COLORS["danger_light"]),
    "已完成": (COLORS["success"], COLORS["success_light"]),
    "待处理": (COLORS["warning"], COLORS["warning_light"]),
    "已处理": (COLORS["success"], COLORS["success_light"]),
    "已驳回": (COLORS["muted"], "#F3F4F6"),
    "卖家": (COLORS["primary"], COLORS["primary_light"]),
    "买家": (COLORS["info"], COLORS["info_light"]),
    "管理员": (COLORS["danger"], COLORS["danger_light"]),
    "已认证": (COLORS["primary"], COLORS["primary_light"]),
}


def font(size: int = 10, weight: str = "normal") -> tuple[str, int, str]:
    """Return a font tuple in the application font family.

    Args:
        size: Point size.
        weight: ``normal`` or ``bold``.

    Returns:
        A Tk font tuple.
    """
    return (FONT_FAMILY, size, weight)


def setup_theme(root: tk.Tk) -> ttk.Style:
    """Configure ttk styles used across every screen.

    Args:
        root: Root window.

    Returns:
        The configured style object.
    """
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=font(10), background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["card"])
    style.configure("Sidebar.TFrame", background=COLORS["sidebar"])
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure(
        "Title.TLabel",
        background=COLORS["bg"],
        foreground=COLORS["text"],
        font=font(20, "bold"),
    )
    style.configure(
        "Subtitle.TLabel",
        background=COLORS["bg"],
        foreground=COLORS["muted"],
        font=font(10),
    )
    style.configure(
        "CardTitle.TLabel",
        background=COLORS["card"],
        foreground=COLORS["text"],
        font=font(12, "bold"),
    )
    style.configure(
        "Primary.TButton",
        background=COLORS["primary"],
        foreground="white",
        borderwidth=0,
        focusthickness=0,
        padding=(16, 8),
        font=font(10, "bold"),
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLORS["primary_dark"]), ("disabled", "#B9DCDC")],
        foreground=[("disabled", "#F0FDFA")],
    )
    style.configure(
        "Secondary.TButton",
        background=COLORS["primary_light"],
        foreground=COLORS["primary_dark"],
        borderwidth=0,
        focusthickness=0,
        padding=(14, 7),
        font=font(10),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#D2F0F0")],
    )
    style.configure(
        "Ghost.TButton",
        background=COLORS["card"],
        foreground=COLORS["muted"],
        borderwidth=0,
        focusthickness=0,
        padding=(10, 6),
        font=font(10),
    )
    style.map("Ghost.TButton", background=[("active", "#F3F4F6")])
    style.configure(
        "Danger.TButton",
        background=COLORS["danger"],
        foreground="white",
        borderwidth=0,
        focusthickness=0,
        padding=(14, 7),
        font=font(10, "bold"),
    )
    style.map("Danger.TButton", background=[("active", "#C53030")])
    style.configure(
        "Link.TButton",
        background=COLORS["card"],
        foreground=COLORS["primary"],
        borderwidth=0,
        focusthickness=0,
        padding=(4, 2),
        font=font(10),
    )
    style.map("Link.TButton", background=[("active", COLORS["card"])])
    style.configure(
        "TEntry",
        fieldbackground="white",
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        padding=6,
    )
    style.configure(
        "TCombobox",
        fieldbackground="white",
        background="white",
        bordercolor=COLORS["border"],
        arrowcolor=COLORS["muted"],
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "white")],
        selectbackground=[("readonly", "white")],
        selectforeground=[("readonly", COLORS["text"])],
    )
    style.configure(
        "Treeview",
        background="white",
        fieldbackground="white",
        foreground=COLORS["text"],
        rowheight=34,
        borderwidth=0,
        font=font(10),
    )
    style.configure(
        "Treeview.Heading",
        background="#EFF6F6",
        foreground=COLORS["text"],
        font=font(10, "bold"),
        relief="flat",
        padding=(8, 6),
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["primary_light"])],
        foreground=[("selected", COLORS["text"])],
    )
    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0, tabmargins=(0, 4, 0, 0))
    style.configure(
        "TNotebook.Tab",
        background="#E9EFF0",
        foreground=COLORS["muted"],
        padding=(18, 8),
        font=font(10),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["card"])],
        foreground=[("selected", COLORS["primary_dark"])],
        font=[("selected", font(10, "bold"))],
    )
    style.configure("TSeparator", background=COLORS["border"])
    style.configure(
        "Vertical.TScrollbar",
        background="#D5DEDE",
        troughcolor=COLORS["bg"],
        borderwidth=0,
        arrowsize=12,
    )
    return style


def product_status_style(status: ProductStatus | str, label: str | None = None) -> tuple[str, str]:
    """Return foreground/background colours for a status badge.

    Args:
        status: Product status (kept for API symmetry).
        label: Chinese label to look up.

    Returns:
        A ``(foreground, background)`` pair.
    """
    key = label or str(status)
    return STATUS_STYLES.get(key, (COLORS["muted"], "#F3F4F6"))
