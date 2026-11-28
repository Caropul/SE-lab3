"""Home feed, search filters and favourites."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.config import (
    CAMPUS_INFO,
    CATEGORIES,
    CONDITIONS,
    SORT_OPTIONS,
)
from campus_trade.domain.enums import SortOrder
from campus_trade.domain.errors import DomainError
from campus_trade.domain.models import SearchFilter
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import EmptyState, ProductCard, ScrollableFrame, clear_children

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class BrowseView(tk.Frame):
    """Product discovery page with combined filters."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the browse page shell."""
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._page = 1
        self._page_size = 6
        self._build()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=28, pady=18)

        heading = tk.Frame(wrapper, bg=COLORS["bg"])
        heading.pack(fill="x")
        tk.Label(
            heading,
            text="发现好物",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            heading,
            text="校园里的闲置，在这里遇见新主人",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
            anchor="w",
        ).pack(side="left", padx=(14, 0), pady=(8, 0))
        self.count_label = tk.Label(
            heading,
            text="",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        )
        self.count_label.pack(side="right", pady=(8, 0))

        search_row = tk.Frame(
            wrapper,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        search_row.pack(fill="x", pady=(14, 10))
        tk.Label(
            search_row, text="🔍", bg=COLORS["card"], font=font(14)
        ).pack(side="left", padx=(14, 4), pady=8)
        self.var_keyword = tk.StringVar()
        keyword_entry = ttk.Entry(
            search_row, textvariable=self.var_keyword, font=font(11)
        )
        keyword_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=8)
        keyword_entry.bind("<Return>", lambda _event: self.search())
        ttk.Button(
            search_row, text="搜索", style="Primary.TButton", command=self.search
        ).pack(side="right", padx=8, pady=6)

        filter_row = tk.Frame(wrapper, bg=COLORS["bg"])
        filter_row.pack(fill="x", pady=(0, 10))
        self.var_category = tk.StringVar(value="全部分类")
        self.var_condition = tk.StringVar(value="全部成色")
        self.var_campus = tk.StringVar(value="全部校区")
        self.var_sort = tk.StringVar(value=SORT_OPTIONS["newest"])
        self.var_min_price = tk.StringVar()
        self.var_max_price = tk.StringVar()
        self._combo(filter_row, self.var_category, ("全部分类", *CATEGORIES), 10)
        self._combo(filter_row, self.var_condition, ("全部成色", *CONDITIONS), 10)
        self._combo(filter_row, self.var_campus, ("全部校区", *CAMPUS_INFO), 18)
        self._combo(filter_row, self.var_sort, tuple(SORT_OPTIONS.values()), 13)
        tk.Label(
            filter_row, text="价格", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        ).pack(side="left", padx=(12, 4))
        ttk.Entry(filter_row, textvariable=self.var_min_price, width=7).pack(
            side="left", padx=(0, 4)
        )
        tk.Label(
            filter_row, text="—", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        ).pack(side="left")
        ttk.Entry(filter_row, textvariable=self.var_max_price, width=7).pack(
            side="left", padx=(4, 8)
        )
        ttk.Button(
            filter_row, text="重置", style="Ghost.TButton", command=self.reset
        ).pack(side="left")

        self.scroll = ScrollableFrame(wrapper, bg=COLORS["bg"])
        self.scroll.pack(fill="both", expand=True)
        self.results = self.scroll.inner

        pager = tk.Frame(wrapper, bg=COLORS["bg"])
        pager.pack(fill="x", pady=(8, 0))
        self.page_label = tk.Label(
            pager, text="", bg=COLORS["bg"], fg=COLORS["muted"], font=font(10)
        )
        self.page_label.pack(side="left")
        self.next_button = ttk.Button(
            pager, text="下一页 ›", style="Ghost.TButton", command=self._next_page
        )
        self.next_button.pack(side="right")
        self.prev_button = ttk.Button(
            pager, text="‹ 上一页", style="Ghost.TButton", command=self._prev_page
        )
        self.prev_button.pack(side="right", padx=(0, 6))
        self.refresh()

    def _combo(
        self,
        parent: tk.Frame,
        variable: tk.StringVar,
        values: tuple[str, ...],
        width: int,
    ) -> None:
        combo = ttk.Combobox(
            parent,
            textvariable=variable,
            values=values,
            state="readonly",
            width=width,
        )
        combo.pack(side="left", padx=(0, 8))
        combo.bind("<<ComboboxSelected>>", lambda _event: self.search())

    def _criteria(self, page: int) -> SearchFilter:
        category = self.var_category.get()
        condition = self.var_condition.get()
        campus = self.var_campus.get()
        sort_label = self.var_sort.get()
        sort = next(
            (key for key, label in SORT_OPTIONS.items() if label == sort_label),
            "newest",
        )
        min_price = self._float_or_none(self.var_min_price.get())
        max_price = self._float_or_none(self.var_max_price.get())
        return SearchFilter(
            keyword=self.var_keyword.get().strip(),
            category=None if category == "全部分类" else category,
            condition=None if condition == "全部成色" else condition,
            campus=None if campus == "全部校区" else campus,
            min_price=min_price,
            max_price=max_price,
            sort=SortOrder(sort),
            page=page,
            page_size=self._page_size,
            viewer_campus=self.app.current_user.campus if self.app.current_user else None,
        )

    @staticmethod
    def _float_or_none(value: str) -> float | None:
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None

    def search(self) -> None:
        """Run the current search from page one."""
        self._page = 1
        self._load()

    def reset(self) -> None:
        """Clear every filter and reload the newest items."""
        self.var_keyword.set("")
        self.var_category.set("全部分类")
        self.var_condition.set("全部成色")
        self.var_campus.set("全部校区")
        self.var_sort.set(SORT_OPTIONS["newest"])
        self.var_min_price.set("")
        self.var_max_price.set("")
        self.search()

    def refresh(self) -> None:
        """Reload the current page (called when the view is shown)."""
        self._load()

    def _load(self) -> None:
        clear_children(self.results)
        try:
            result = self.app.ctx.search.search(
                self.app.current_user, self._criteria(self._page)
            )
        except DomainError as exc:
            messagebox.showwarning("搜索条件有误", str(exc), parent=self)
            return
        self._page = result.page
        self.count_label.configure(text=f"共 {result.total} 件好物")
        if not result.items:
            EmptyState(
                self.results,
                "没有找到符合条件的商品，换个关键词试试吧",
                action_text="清除筛选",
                command=self.reset,
            ).pack(fill="both", expand=True, pady=40)
        else:
            grid = tk.Frame(self.results, bg=COLORS["bg"])
            grid.pack(fill="both", expand=True)
            for index, product in enumerate(result.items):
                tile = ProductCard(
                    grid,
                    product,
                    command=lambda pid=product.product_id: self.app.open_product(pid),
                )
                tile.grid(
                    row=index // 3,
                    column=index % 3,
                    padx=(0 if index % 3 == 0 else 10, 0),
                    pady=(0, 12),
                    sticky="n",
                )
            for column in range(3):
                grid.columnconfigure(column, weight=1)
        self.page_label.configure(
            text=f"第 {result.page} / {result.pages} 页 · 共 {result.total} 件"
        )
        self.prev_button.configure(state="normal" if result.has_previous else "disabled")
        self.next_button.configure(state="normal" if result.has_next else "disabled")
        self.scroll.scroll_to_top()

    def _next_page(self) -> None:
        self._page += 1
        self._load()

    def _prev_page(self) -> None:
        self._page = max(1, self._page - 1)
        self._load()


class FavoritesView(tk.Frame):
    """The buyer's saved products."""

    def __init__(self, app: "MarketApp") -> None:
        """Build the favourites page."""
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._build()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=28, pady=18)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="我的收藏",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="先收藏，再慢慢决定",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        self.scroll = ScrollableFrame(wrapper, bg=COLORS["bg"])
        self.scroll.pack(fill="both", expand=True, pady=(14, 0))
        self.refresh()

    def refresh(self) -> None:
        """Reload favourite products."""
        clear_children(self.scroll.inner)
        favourites = self.app.ctx.products.list_favorites(self.app.current_user)
        if not favourites:
            EmptyState(
                self.scroll.inner,
                "还没有收藏任何商品，去首页逛逛吧",
                action_text="去首页",
                command=lambda: self.app.navigate("home"),
            ).pack(fill="both", expand=True, pady=60)
            return
        grid = tk.Frame(self.scroll.inner, bg=COLORS["bg"])
        grid.pack(fill="both", expand=True)
        for index, product in enumerate(favourites):
            tile = ProductCard(
                grid,
                product,
                command=lambda pid=product.product_id: self.app.open_product(pid, back="favorites"),
            )
            tile.grid(
                row=index // 3,
                column=index % 3,
                padx=(0 if index % 3 == 0 else 10, 0),
                pady=(0, 12),
                sticky="n",
            )
        for column in range(3):
            grid.columnconfigure(column, weight=1)
