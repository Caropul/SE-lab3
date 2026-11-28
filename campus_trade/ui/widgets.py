"""Reusable Tkinter widgets: scroll areas, cards, badges and tables."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from tkinter import ttk
from typing import Any

from campus_trade.domain.models import Product
from campus_trade.domain.labels import product_status_label
from campus_trade.ui.theme import COLORS, font, product_status_style
from campus_trade.utils import format_price, relative_time

_IMAGE_COLORS = ("#E0F2F1", "#E8F0FE", "#FEF3C7", "#FCE7F3", "#EDE9FE", "#DCFCE7")


def clear_children(widget: tk.Misc) -> None:
    """Destroy every child widget of a container.

    Args:
        widget: Container to empty.
    """
    for child in widget.winfo_children():
        child.destroy()


class ScrollableFrame(tk.Frame):
    """A vertically scrollable frame with an internal content area."""

    def __init__(self, parent: tk.Misc, *, bg: str = COLORS["bg"]) -> None:
        """Create the canvas, scrollbar and inner frame."""
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview
        )
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window(
            (0, 0), window=self.inner, anchor="nw"
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner_configure(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event: tk.Event) -> None:
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_wheel(self, _event: tk.Event) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def scroll_to_top(self) -> None:
        """Reset the scroll position to the top."""
        self.canvas.yview_moveto(0)

    def scroll_to_bottom(self) -> None:
        """Move the scroll position to the newest content."""
        self.update_idletasks()
        self.canvas.yview_moveto(1.0)


def card(parent: tk.Misc, *, padding: int = 16) -> tuple[tk.Frame, tk.Frame]:
    """Create a white card with a subtle border.

    Args:
        parent: Parent widget.
        padding: Inner padding.

    Returns:
        A ``(card_frame, body_frame)`` tuple.
    """
    outer = tk.Frame(
        parent,
        bg=COLORS["card"],
        highlightbackground=COLORS["border"],
        highlightthickness=1,
        bd=0,
    )
    body = tk.Frame(outer, bg=COLORS["card"])
    body.pack(fill="both", expand=True, padx=padding, pady=padding)
    return outer, body


class StatusBadge(tk.Label):
    """Small coloured pill showing a status or role label."""

    def __init__(self, parent: tk.Misc, label: str, *, status: Any = None) -> None:
        """Render a label using the shared status colour map."""
        foreground, background = product_status_style(status, label)
        super().__init__(
            parent,
            text=label,
            fg=foreground,
            bg=background,
            font=font(9, "bold"),
            padx=8,
            pady=2,
        )


class StatCard(tk.Frame):
    """Clickable dashboard number."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        value: int,
        *,
        command: Callable[[], None] | None = None,
        accent: str = COLORS["primary"],
        hint: str = "",
    ) -> None:
        """Create a stat card.

        Args:
            parent: Parent widget.
            label: Caption.
            value: Number to show.
            command: Optional click callback.
            accent: Value colour.
            hint: Small hint under the number.
        """
        super().__init__(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            cursor="hand2" if command else "",
        )
        self._command = command
        tk.Frame(self, bg=accent, height=3).pack(fill="x")
        tk.Label(
            self,
            text=str(value),
            bg=COLORS["card"],
            fg=accent,
            font=font(22, "bold"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(
            self,
            text=label,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10),
            anchor="w",
        ).pack(fill="x", padx=14)
        if hint:
            tk.Label(
                self,
                text=hint,
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=font(8),
                anchor="w",
            ).pack(fill="x", padx=14, pady=(0, 6))
        self._bind_click(self)

    def _bind_click(self, widget: tk.Misc) -> None:
        widget.bind("<Button-1>", self._on_click)
        for child in widget.winfo_children():
            self._bind_click(child)

    def _on_click(self, _event: tk.Event) -> None:
        if self._command:
            self._command()


class ProductCard(tk.Frame):
    """Product tile used by the home feed and the favourites list."""

    def __init__(
        self,
        parent: tk.Misc,
        product: Product,
        *,
        command: Callable[[], None] | None = None,
        width: int = 310,
    ) -> None:
        """Build a product tile.

        Args:
            parent: Parent widget.
            product: Product to render.
            command: Callback invoked when the tile is clicked.
            width: Fixed card width in pixels.
        """
        super().__init__(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            width=width,
            height=315,
            cursor="hand2" if command else "",
        )
        self.pack_propagate(False)
        self._command = command
        self._image = self._make_image(product, width)
        self._image.pack(fill="x")
        status = StatusBadge(
            self,
            product_status_label(product.status),
            status=product.status,
        )
        status.place(x=10, y=10)
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True, padx=12, pady=10)
        tk.Label(
            body,
            text=product.title,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(11, "bold"),
            anchor="w",
            justify="left",
            wraplength=width - 50,
        ).pack(fill="x")
        price_row = tk.Frame(body, bg=COLORS["card"])
        price_row.pack(fill="x", pady=(8, 2))
        tk.Label(
            price_row,
            text=f"¥{format_price(product.price)}",
            bg=COLORS["card"],
            fg=COLORS["price"],
            font=font(16, "bold"),
        ).pack(side="left")
        if product.original_price:
            tk.Label(
                price_row,
                text=f"¥{format_price(product.original_price)}",
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=font(9),
            ).pack(side="left", padx=(6, 0), pady=(6, 0))
        meta = tk.Frame(body, bg=COLORS["card"])
        meta.pack(fill="x", pady=(4, 0))
        tk.Label(
            meta,
            text=f"{product.seller_nickname}  ✓已认证"
            if product.seller_certified
            else product.seller_nickname,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="left")
        tk.Label(
            meta,
            text=f"{product.campus.split('·')[0]} · {relative_time(product.published_at)}",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=font(8),
        ).pack(side="right")
        self._bind_click(self)

    def _make_image(self, product: Product, width: int) -> tk.Canvas:
        height = 150
        color = _IMAGE_COLORS[sum(product.product_id.encode()) % len(_IMAGE_COLORS)]
        canvas = tk.Canvas(
            self, bg=color, height=height, width=width, highlightthickness=0
        )
        canvas.create_text(
            width // 2,
            height // 2 - 8,
            text="[ 商品图 ]",
            fill="#7C8B8B",
            font=font(11),
        )
        canvas.create_text(
            width // 2,
            height // 2 + 18,
            text=f"{product.category} · {product.condition}",
            fill="#8FA0A0",
            font=font(8),
        )
        return canvas

    def _bind_click(self, widget: tk.Misc) -> None:
        if self._command:
            widget.bind("<Button-1>", lambda _event: self._command())
        for child in widget.winfo_children():
            self._bind_click(child)


def make_tree(
    parent: tk.Misc,
    columns: Iterable[tuple[str, str, int]],
    *,
    height: int = 12,
) -> tuple[tk.Frame, ttk.Treeview]:
    """Create a Treeview with headings and a vertical scrollbar.

    Args:
        parent: Parent widget.
        columns: ``(key, heading, width)`` triples.
        height: Number of visible rows.

    Returns:
        A ``(container, tree)`` tuple.
    """
    frame = tk.Frame(parent, bg=COLORS["card"])
    tree = ttk.Treeview(
        frame,
        columns=[key for key, _heading, _width in columns],
        show="headings",
        height=height,
        selectmode="browse",
    )
    for key, heading, width in columns:
        tree.heading(key, text=heading)
        tree.column(key, width=width, anchor="w", stretch=True)
    scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    return frame, tree


class EmptyState(tk.Frame):
    """Friendly empty placeholder with an optional reset action."""

    def __init__(
        self,
        parent: tk.Misc,
        message: str,
        *,
        action_text: str = "",
        command: Callable[[], None] | None = None,
    ) -> None:
        """Render an empty state."""
        super().__init__(parent, bg=COLORS["bg"])
        tk.Label(
            self,
            text="🗂",
            font=(font(28)[0], 36),
            bg=COLORS["bg"],
            fg="#B9C6C6",
        ).pack(pady=(40, 8))
        tk.Label(
            self,
            text=message,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(11),
        ).pack()
        if action_text and command:
            ttk.Button(
                self, text=action_text, style="Secondary.TButton", command=command
            ).pack(pady=14)


def labeled_row(
    parent: tk.Misc,
    label: str,
    *,
    required: bool = False,
    bg: str = COLORS["card"],
) -> tk.Frame:
    """Create a form row container with a label above it.

    Args:
        parent: Parent widget.
        label: Field label.
        required: Whether to show a red asterisk.
        bg: Row background.

    Returns:
        The row frame to which an input can be packed.
    """
    row = tk.Frame(parent, bg=bg)
    text = f"{label} *" if required else label
    tk.Label(
        row,
        text=text,
        bg=bg,
        fg=COLORS["text"] if not required else COLORS["danger"],
        font=font(9, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(0, 4))
    return row
