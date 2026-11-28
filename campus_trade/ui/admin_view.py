"""Administrator workbench: reviews, reports, penalties, users and audit."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from campus_trade.domain.enums import (
    AuditAction,
    ReportStatus,
    ReportTargetType,
    UserRole,
    ViolationLevel,
)
from campus_trade.domain.errors import DomainError
from campus_trade.domain.labels import (
    AUDIT_ACTION_LABELS,
    REPORT_STATUS_LABELS,
    REPORT_TARGET_LABELS,
    audit_action_label,
    product_status_label,
    role_label,
)
from campus_trade.domain.models import (
    AuditLog,
    Product,
    Report,
    User,
)
from campus_trade.ui.dialogs import ReportedChatDialog, TextPromptDialog
from campus_trade.ui.theme import COLORS, font
from campus_trade.ui.widgets import (
    ScrollableFrame,
    StatCard,
    clear_children,
    make_tree,
)
from campus_trade.utils import format_price, relative_time

if TYPE_CHECKING:
    from campus_trade.ui.app import MarketApp


class AdminView(tk.Frame):
    """Platform operations console."""

    def __init__(
        self,
        app: "MarketApp",
        *,
        initial_tab: str = "dashboard",
        focus_product: str | None = None,
    ) -> None:
        """Build the admin console.

        Args:
            app: Root application.
            initial_tab: Tab key to open.
            focus_product: Optional product to select in the review queue.
        """
        super().__init__(app.content, bg=COLORS["bg"])
        self.app = app
        self._reviews: list[Product] = []
        self._reports: list[Report] = []
        self._violations: list[Product] = []
        self._disputes: list[Product] = []
        self._users: list[User] = []
        self._logs: list[AuditLog] = []
        self._audit_page = 1
        self._audit_action: str | None = None
        self._focus_product = focus_product
        self._initial_tab = initial_tab
        self._build()
        self.refresh()

    def _build(self) -> None:
        wrapper = tk.Frame(self, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=24, pady=14)
        header = tk.Frame(wrapper, bg=COLORS["bg"])
        header.pack(fill="x")
        tk.Label(
            header,
            text="管理工作台",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(22, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="审核、举报、违规处理与审计留痕",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(10),
        ).pack(side="left", padx=12, pady=(8, 0))
        ttk.Button(
            header, text="刷新", style="Ghost.TButton", command=self.refresh
        ).pack(side="right")

        self.notebook = ttk.Notebook(wrapper)
        self.notebook.pack(fill="both", expand=True, pady=(12, 0))
        self.tab_dashboard = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_reviews = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_reports = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_disputes = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_users = tk.Frame(self.notebook, bg=COLORS["bg"])
        self.tab_audit = tk.Frame(self.notebook, bg=COLORS["bg"])
        for tab, title in (
            (self.tab_dashboard, "工作台"),
            (self.tab_reviews, "商品审核"),
            (self.tab_reports, "举报处理"),
            (self.tab_disputes, "违规与纠纷"),
            (self.tab_users, "用户管理"),
            (self.tab_audit, "审计日志"),
        ):
            self.notebook.add(tab, text=title)
        self._build_dashboard()
        self._build_reviews()
        self._build_reports()
        self._build_disputes()
        self._build_users()
        self._build_audit()
        self._select_initial_tab()

    def _select_initial_tab(self) -> None:
        mapping = {
            "dashboard": self.tab_dashboard,
            "reviews": self.tab_reviews,
            "reports": self.tab_reports,
            "disputes": self.tab_disputes,
            "users": self.tab_users,
            "audit": self.tab_audit,
        }
        self.notebook.select(mapping.get(self._initial_tab, self.tab_dashboard))

    # --------------------------------------------------------------- dashboard
    def _build_dashboard(self) -> None:
        self.dashboard_scroll = ScrollableFrame(self.tab_dashboard, bg=COLORS["bg"])
        self.dashboard_scroll.pack(fill="both", expand=True, pady=(10, 0))

    def _render_dashboard(self) -> None:
        clear_children(self.dashboard_scroll.inner)
        stats = self.app.ctx.stats.admin_stats(self.app.current_user)
        tk.Label(
            self.dashboard_scroll.inner,
            text="平台运营概览",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(15, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))
        grid = tk.Frame(self.dashboard_scroll.inner, bg=COLORS["bg"])
        grid.pack(fill="x")
        for index, item in enumerate(stats.items):
            StatCard(
                grid,
                item.label,
                item.value,
                accent=(
                    COLORS["danger"]
                    if item.key in {"reports", "disputes"}
                    else COLORS["primary"]
                ),
                command=lambda key=item.key: self._on_stat_clicked(key),
            ).grid(
                row=index // 3,
                column=index % 3,
                sticky="nsew",
                padx=(0 if index % 3 == 0 else 10, 0),
                pady=(0, 10),
            )
        for column in range(3):
            grid.columnconfigure(column, weight=1)
        actions = tk.Frame(self.dashboard_scroll.inner, bg=COLORS["bg"])
        actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            actions,
            text="检查超时交易并冻结",
            style="Danger.TButton",
            command=self._freeze_overdue,
        ).pack(side="left")
        tk.Label(
            actions,
            text="超过 72 小时未双方确认的已预订商品会冻结，等待管理员核实。",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="left", padx=10)
        tk.Label(
            self.dashboard_scroll.inner,
            text=(
                "数据权限说明：待审核包含新发布与修改待审核；"
                "所有管理操作都会写入不可篡改的审计日志。"
            ),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(18, 0))

    def _on_stat_clicked(self, key: str) -> None:
        mapping = {
            "admin_reviews": self.tab_reviews,
            "admin_reports": self.tab_reports,
            "admin_violations": self.tab_disputes,
            "admin_disputes": self.tab_disputes,
            "admin_users": self.tab_users,
            "admin_products": self.tab_reviews,
        }
        self.notebook.select(mapping.get(key, self.tab_dashboard))

    # ----------------------------------------------------------------- reviews
    def _build_reviews(self) -> None:
        buttons = tk.Frame(self.tab_reviews, bg=COLORS["bg"])
        buttons.pack(side="bottom", fill="x", pady=8)
        body = tk.Frame(self.tab_reviews, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, pady=(10, 0))
        self.review_tree_frame, self.review_tree = make_tree(
            body,
            (
                ("kind", "类型", 90),
                ("title", "商品", 330),
                ("seller", "卖家", 100),
                ("price", "价格", 80),
                ("time", "提交时间", 120),
            ),
            height=8,
        )
        self.review_tree_frame.pack(fill="both", expand=True)
        self.review_tree.bind("<<TreeviewSelect>>", lambda _event: self._show_review())
        detail = tk.Frame(
            body,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        detail.pack(fill="both", expand=True, pady=(10, 0))
        self.review_detail = tk.Text(
            detail,
            height=7,
            font=font(10),
            bg=COLORS["card"],
            relief="flat",
            highlightthickness=0,
            wrap="word",
        )
        self.review_detail.pack(fill="both", expand=True, padx=16, pady=12)
        ttk.Button(
            buttons, text="审核通过", style="Primary.TButton", command=self._approve
        ).pack(side="left")
        ttk.Button(
            buttons, text="驳回并说明原因", style="Danger.TButton", command=self._reject
        ).pack(side="left", padx=8)
        tk.Label(
            buttons,
            text="驳回原因会通过站内通知发送给卖家",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="left", padx=8)

    def _render_reviews(self) -> None:
        for item in self.review_tree.get_children():
            self.review_tree.delete(item)
        for product in self._reviews:
            kind = "修改审核" if product.pending_revision else "新发布"
            submitted = (
                product.pending_revision.submitted_at
                if product.pending_revision
                else product.updated_at
            )
            self.review_tree.insert(
                "",
                "end",
                iid=product.product_id,
                values=(
                    kind,
                    product.title,
                    product.seller_nickname,
                    f"¥{format_price(product.price)}",
                    relative_time(submitted),
                ),
            )
        if self._focus_product and self.review_tree.exists(self._focus_product):
            self.review_tree.selection_set(self._focus_product)
            self.review_tree.see(self._focus_product)
            self._focus_product = None
            self._show_review()
        self.review_detail.configure(state="normal")
        self.review_detail.delete("1.0", "end")
        self.review_detail.insert("1.0", "选择一条待审核商品查看完整内容。")
        self.review_detail.configure(state="disabled")
        children = self.review_tree.get_children()
        if children and not self.review_tree.selection():
            self.review_tree.selection_set(children[0])
            self._show_review()

    def _show_review(self) -> None:
        selection = self.review_tree.selection()
        if not selection:
            return
        product = next(
            (item for item in self._reviews if item.product_id == selection[0]),
            None,
        )
        if product is None:
            return
        revision = product.pending_revision
        if revision is not None:
            original = (
                f"¥{format_price(revision.original_price)}"
                if revision.original_price
                else "—"
            )
            images = ", ".join(
                "占位图" if item.startswith("placeholder://") else item
                for item in revision.images
            )
            lines = [
                "【修改待审核】以下为新内容，审核通过前线上仍展示旧版本。",
                "",
                f"标题：{revision.title}",
                f"价格：¥{format_price(revision.price)}　原价：{original}",
                f"分类：{revision.category}　成色：{revision.condition}",
                f"校区：{revision.school} · {revision.campus}",
                f"交易地点：{revision.trade_location}",
                f"图片：{images}",
                "",
                f"描述：{revision.description}",
            ]
        else:
            original = (
                f"¥{format_price(product.original_price)}"
                if product.original_price
                else "—"
            )
            images = ", ".join(
                "占位图" if item.startswith("placeholder://") else item
                for item in product.images
            )
            lines = [
                "【新发布待审核】",
                "",
                f"标题：{product.title}",
                f"价格：¥{format_price(product.price)}　原价：{original}",
                f"分类：{product.category}　成色：{product.condition}",
                f"校区：{product.school} · {product.campus}",
                f"交易地点：{product.trade_location}",
                f"图片：{images}",
                "",
                f"描述：{product.description}",
            ]
        self.review_detail.configure(state="normal")
        self.review_detail.delete("1.0", "end")
        self.review_detail.insert("1.0", "\n".join(lines))
        self.review_detail.configure(state="disabled")

    def _selected_review(self) -> Product | None:
        selection = self.review_tree.selection()
        if not selection:
            messagebox.showinfo("请选择商品", "请先选择一条待审核商品", parent=self)
            return None
        return next(
            (item for item in self._reviews if item.product_id == selection[0]),
            None,
        )

    def _approve(self) -> None:
        product = self._selected_review()
        if product:
            self.app.perform(
                lambda: self.app.ctx.products.admin_approve(
                    self.app.current_user, product.product_id
                ),
                success="审核通过",
                refresh=self.refresh,
            )

    def _reject(self) -> None:
        product = self._selected_review()
        if product is None:
            return
        dialog = TextPromptDialog(
            self,
            "驳回商品",
            "请填写具体驳回原因，卖家会在通知中看到该内容。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.products.admin_reject(
                self.app.current_user, product.product_id, dialog.result
            ),
            success="已驳回并通知卖家",
            refresh=self.refresh,
        )

    # ----------------------------------------------------------------- reports
    def _build_reports(self) -> None:
        buttons = tk.Frame(self.tab_reports, bg=COLORS["bg"])
        buttons.pack(side="bottom", fill="x", pady=8)
        body = tk.Frame(self.tab_reports, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, pady=(10, 0))
        self.report_tree_frame, self.report_tree = make_tree(
            body,
            (
                ("target", "举报对象", 260),
                ("type", "类型", 80),
                ("reporter", "举报人", 90),
                ("reason", "理由", 280),
                ("time", "时间", 100),
                ("status", "状态", 80),
            ),
            height=9,
        )
        self.report_tree_frame.pack(fill="both", expand=True)
        self.report_tree.bind("<<TreeviewSelect>>", lambda _event: self._show_report())
        detail = tk.Frame(
            body,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        detail.pack(fill="both", expand=True, pady=(10, 0))
        self.report_detail = tk.Text(
            detail,
            height=5,
            font=font(10),
            bg=COLORS["card"],
            relief="flat",
            highlightthickness=0,
            wrap="word",
        )
        self.report_detail.pack(fill="both", expand=True, padx=16, pady=12)
        ttk.Button(
            buttons,
            text="查看消息上下文",
            style="Secondary.TButton",
            command=self._view_context,
        ).pack(side="left")
        ttk.Button(
            buttons, text="违规下架商品", style="Danger.TButton", command=self._violate_from_report
        ).pack(side="left", padx=6)
        ttk.Button(
            buttons, text="处理完成", style="Primary.TButton", command=self._resolve_report
        ).pack(side="left", padx=6)
        ttk.Button(
            buttons, text="驳回举报", style="Ghost.TButton", command=self._dismiss_report
        ).pack(side="left", padx=6)

    def _render_reports(self) -> None:
        for item in self.report_tree.get_children():
            self.report_tree.delete(item)
        for report in self._reports:
            self.report_tree.insert(
                "",
                "end",
                iid=report.report_id,
                values=(
                    report.target_summary or report.target_id,
                    REPORT_TARGET_LABELS.get(report.target_type, "对象"),
                    report.reporter_nickname,
                    report.reason,
                    relative_time(report.created_at),
                    REPORT_STATUS_LABELS.get(report.status, ""),
                ),
            )
        children = self.report_tree.get_children()
        if children and not self.report_tree.selection():
            self.report_tree.selection_set(children[0])
            self._show_report()

    def _show_report(self) -> None:
        selection = self.report_tree.selection()
        if not selection:
            return
        report = next(
            (item for item in self._reports if item.report_id == selection[0]),
            None,
        )
        if report is None:
            return
        lines = [
            f"举报人：{report.reporter_nickname}",
            f"对象类型：{REPORT_TARGET_LABELS.get(report.target_type, '')}",
            f"对象摘要：{report.target_summary or report.target_id}",
            f"理由：{report.reason}",
            f"状态：{REPORT_STATUS_LABELS.get(report.status, '')}",
        ]
        if report.resolution:
            lines.append(f"处理说明：{report.resolution}")
        self.report_detail.configure(state="normal")
        self.report_detail.delete("1.0", "end")
        self.report_detail.insert("1.0", "\n".join(lines))
        self.report_detail.configure(state="disabled")

    def _selected_report(self) -> Report | None:
        selection = self.report_tree.selection()
        if not selection:
            messagebox.showinfo("请选择举报", "请先选择一条举报记录", parent=self)
            return None
        return next(
            (item for item in self._reports if item.report_id == selection[0]),
            None,
        )

    def _view_context(self) -> None:
        report = self._selected_report()
        if report is None:
            return
        if report.target_type is not ReportTargetType.MESSAGE:
            messagebox.showinfo("提示", "该举报不是消息举报，无聊天上下文可查看", parent=self)
            return
        try:
            context = self.app.ctx.reports.view_reported_chat(
                self.app.current_user, report.report_id
            )
        except DomainError as exc:
            messagebox.showwarning("无法查看", str(exc), parent=self)
            return
        ReportedChatDialog(self, context)

    def _resolve_report(self) -> None:
        report = self._selected_report()
        if report is None:
            return
        dialog = TextPromptDialog(
            self,
            "处理举报",
            "请填写处理结果，会通过站内通知发送给举报人。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reports.handle_report(
                self.app.current_user, report.report_id, resolution=dialog.result
            ),
            success="举报已处理",
            refresh=self.refresh,
        )

    def _dismiss_report(self) -> None:
        report = self._selected_report()
        if report is None:
            return
        dialog = TextPromptDialog(
            self,
            "驳回举报",
            "请填写驳回理由。",
            initial="经核实未发现违规",
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reports.handle_report(
                self.app.current_user,
                report.report_id,
                resolution=dialog.result,
                dismiss=True,
            ),
            success="举报已驳回",
            refresh=self.refresh,
        )

    def _violate_from_report(self) -> None:
        report = self._selected_report()
        if report is None or not report.product_id:
            messagebox.showinfo("提示", "该举报没有关联商品", parent=self)
            return
        dialog = TextPromptDialog(
            self,
            "违规下架",
            "请填写违规原因（至少 4 个字），将通知卖家整改。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.products.admin_violate(
                self.app.current_user,
                report.product_id,
                level=ViolationLevel.MINOR,
                reason=dialog.result,
            ),
            success="商品已违规下架并通知卖家",
            refresh=self.refresh,
        )

    # --------------------------------------------------------- violations
    def _build_disputes(self) -> None:
        body = tk.Frame(self.tab_disputes, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, pady=(10, 0))

        upper = tk.Frame(body, bg=COLORS["bg"])
        upper.pack(fill="both", expand=True)
        tk.Label(
            upper,
            text="违规商品（轻微违规，等待卖家整改）",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(11, "bold"),
            anchor="w",
        ).pack(fill="x")
        violation_actions = tk.Frame(upper, bg=COLORS["bg"])
        violation_actions.pack(side="bottom", fill="x", pady=(4, 6))
        self.violation_frame, self.violation_tree = make_tree(
            upper,
            (
                ("title", "商品", 360),
                ("seller", "卖家", 120),
                ("price", "价格", 80),
                ("reason", "违规原因", 300),
            ),
            height=5,
        )
        self.violation_frame.pack(fill="both", expand=True, pady=(4, 0))
        ttk.Button(
            violation_actions,
            text="查看商品",
            style="Ghost.TButton",
            command=self._open_violation,
        ).pack(side="left")
        ttk.Button(
            violation_actions,
            text="严重违规 · 强制删除",
            style="Danger.TButton",
            command=self._force_delete,
        ).pack(side="left", padx=8)

        lower = tk.Frame(body, bg=COLORS["bg"])
        lower.pack(fill="both", expand=True, pady=(10, 0))
        tk.Label(
            lower,
            text="交易待处理（单方确认超时 / 申请介入）",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(11, "bold"),
            anchor="w",
        ).pack(fill="x")
        dispute_actions = tk.Frame(lower, bg=COLORS["bg"])
        dispute_actions.pack(side="bottom", fill="x", pady=(4, 6))
        self.dispute_frame, self.dispute_tree = make_tree(
            lower,
            (
                ("title", "商品", 320),
                ("seller", "卖家", 110),
                ("buyer", "买家", 110),
                ("price", "价格", 80),
                ("status", "状态", 100),
            ),
            height=5,
        )
        self.dispute_frame.pack(fill="both", expand=True, pady=(4, 0))
        ttk.Button(
            dispute_actions,
            text="判定交易完成",
            style="Primary.TButton",
            command=lambda: self._resolve_dispute(True),
        ).pack(side="left")
        ttk.Button(
            dispute_actions,
            text="释放商品重新上架",
            style="Secondary.TButton",
            command=lambda: self._resolve_dispute(False),
        ).pack(side="left", padx=8)
        ttk.Button(
            dispute_actions,
            text="查看商品",
            style="Ghost.TButton",
            command=self._open_dispute,
        ).pack(side="left", padx=8)

    def _render_disputes(self) -> None:
        for item in self.violation_tree.get_children():
            self.violation_tree.delete(item)
        for product in self._violations:
            self.violation_tree.insert(
                "",
                "end",
                iid=product.product_id,
                values=(
                    product.title,
                    product.seller_nickname,
                    f"¥{format_price(product.price)}",
                    product.violation_reason or "—",
                ),
            )
        for item in self.dispute_tree.get_children():
            self.dispute_tree.delete(item)
        for product in self._disputes:
            self.dispute_tree.insert(
                "",
                "end",
                iid=product.product_id,
                values=(
                    product.title,
                    product.seller_nickname,
                    "—",
                    f"¥{format_price(product.price)}",
                    product_status_label(product.status),
                ),
            )

    def _open_violation(self) -> None:
        selection = self.violation_tree.selection()
        if selection:
            self.app.open_product(selection[0], back="admin")

    def _open_dispute(self) -> None:
        selection = self.dispute_tree.selection()
        if selection:
            self.app.open_product(selection[0], back="admin")

    def _force_delete(self) -> None:
        selection = self.violation_tree.selection()
        if not selection:
            messagebox.showinfo("请选择商品", "请先选择一件违规商品", parent=self)
            return
        dialog = TextPromptDialog(
            self,
            "强制删除商品",
            "严重违规将永久删除商品且不可恢复，请填写原因。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.products.admin_violate(
                self.app.current_user,
                selection[0],
                level=ViolationLevel.SEVERE,
                reason=dialog.result,
            ),
            success="商品已强制删除，处理记录已留痕",
            refresh=self.refresh,
        )

    def _resolve_dispute(self, mark_sold: bool) -> None:
        selection = self.dispute_tree.selection()
        if not selection:
            messagebox.showinfo("请选择商品", "请先选择一条待处理交易", parent=self)
            return
        dialog = TextPromptDialog(
            self,
            "纠纷处理",
            "请填写核实结果，会通知买卖双方并写入审计日志。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.reservations.resolve_dispute(
                self.app.current_user,
                selection[0],
                mark_sold=mark_sold,
                resolution=dialog.result,
            ),
            success="纠纷已处理",
            refresh=self.refresh,
        )

    def _freeze_overdue(self) -> None:
        self.app.perform(
            lambda: self.app.ctx.reservations.freeze_overdue(self.app.current_user),
            success="超时交易检查完成",
            refresh=self.refresh,
        )

    # ------------------------------------------------------------------ users
    def _build_users(self) -> None:
        search_bar = tk.Frame(self.tab_users, bg=COLORS["bg"])
        search_bar.pack(fill="x", pady=(10, 6))
        self.var_user_keyword = tk.StringVar()
        entry = ttk.Entry(search_bar, textvariable=self.var_user_keyword, width=30)
        entry.pack(side="left")
        entry.bind("<Return>", lambda _event: self._load_users())
        ttk.Button(
            search_bar, text="搜索", style="Secondary.TButton", command=self._load_users
        ).pack(side="left", padx=6)
        self.user_tree_frame, self.user_tree = make_tree(
            self.tab_users,
            (
                ("nickname", "昵称", 140),
                ("phone", "手机号", 140),
                ("role", "角色", 90),
                ("campus", "校区", 180),
                ("status", "状态", 90),
                ("created", "注册时间", 140),
            ),
            height=13,
        )
        actions = tk.Frame(self.tab_users, bg=COLORS["bg"])
        actions.pack(side="bottom", fill="x", pady=8)
        self.user_tree_frame.pack(fill="both", expand=True)
        ttk.Button(
            actions, text="封禁账号", style="Danger.TButton", command=self._ban_user
        ).pack(side="left")
        ttk.Button(
            actions, text="解封账号", style="Secondary.TButton", command=self._unban_user
        ).pack(side="left", padx=8)
        tk.Label(
            actions,
            text="封禁后卖家的在售商品会下架，已预订商品进入待处理。",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
        ).pack(side="left", padx=8)

    def _render_users(self) -> None:
        for item in self.user_tree.get_children():
            self.user_tree.delete(item)
        for user in self._users:
            self.user_tree.insert(
                "",
                "end",
                iid=user.user_id,
                values=(
                    user.nickname,
                    user.phone,
                    role_label(user.role),
                    user.campus or "—",
                    "正常" if user.status.value == "active" else "已封禁",
                    user.created_at.strftime("%Y-%m-%d"),
                ),
            )

    def _load_users(self) -> None:
        try:
            result = self.app.ctx.admin.list_users(
                self.app.current_user,
                keyword=self.var_user_keyword.get().strip(),
                page_size=100,
            )
        except DomainError as exc:
            messagebox.showwarning("加载失败", str(exc), parent=self)
            return
        self._users = result.items
        self._render_users()

    def _selected_user(self) -> User | None:
        selection = self.user_tree.selection()
        if not selection:
            messagebox.showinfo("请选择用户", "请先选择一个用户", parent=self)
            return None
        return next((user for user in self._users if user.user_id == selection[0]), None)

    def _ban_user(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        dialog = TextPromptDialog(
            self,
            "封禁账号",
            f"确定封禁「{user.nickname}」吗？请填写原因。",
            multiline=True,
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.admin.ban_user(
                self.app.current_user, user.user_id, dialog.result
            ),
            success="账号已封禁",
            refresh=self.refresh,
        )

    def _unban_user(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        dialog = TextPromptDialog(
            self,
            "解封账号",
            f"确定解封「{user.nickname}」吗？可填写备注。",
            initial="申诉通过，恢复账号",
        )
        if dialog.result is None:
            return
        self.app.perform(
            lambda: self.app.ctx.admin.unban_user(
                self.app.current_user, user.user_id, dialog.result
            ),
            success="账号已解封",
            refresh=self.refresh,
        )

    # ------------------------------------------------------------------ audit
    def _build_audit(self) -> None:
        filter_bar = tk.Frame(self.tab_audit, bg=COLORS["bg"])
        filter_bar.pack(fill="x", pady=(10, 6))
        tk.Label(
            filter_bar, text="操作类型", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        ).pack(side="left", padx=(0, 6))
        actions = ["全部操作", *AUDIT_ACTION_LABELS.values()]
        self.var_audit_action = tk.StringVar(value="全部操作")
        combo = ttk.Combobox(
            filter_bar,
            textvariable=self.var_audit_action,
            values=actions,
            state="readonly",
            width=18,
        )
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _event: self._load_audit(1))
        ttk.Button(
            filter_bar,
            text="刷新",
            style="Ghost.TButton",
            command=lambda: self._load_audit(self._audit_page),
        ).pack(side="left", padx=6)
        self.audit_tree_frame, self.audit_tree = make_tree(
            self.tab_audit,
            (
                ("time", "时间", 130),
                ("operator", "操作人", 100),
                ("action", "操作", 140),
                ("target", "对象", 200),
                ("states", "前后状态", 180),
                ("reason", "原因", 260),
            ),
            height=13,
        )
        pager = tk.Frame(self.tab_audit, bg=COLORS["bg"])
        pager.pack(side="bottom", fill="x", pady=8)
        self.audit_tree_frame.pack(fill="both", expand=True)
        self.audit_page_label = tk.Label(
            pager, text="", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        )
        self.audit_page_label.pack(side="left")
        self.audit_next = ttk.Button(
            pager, text="下一页 ›", style="Ghost.TButton", command=self._next_audit
        )
        self.audit_next.pack(side="right")
        self.audit_prev = ttk.Button(
            pager, text="‹ 上一页", style="Ghost.TButton", command=self._prev_audit
        )
        self.audit_prev.pack(side="right", padx=6)

    def _load_audit(self, page: int) -> None:
        label = self.var_audit_action.get()
        action = None
        if label != "全部操作":
            action = next(
                (key for key, text in AUDIT_ACTION_LABELS.items() if text == label),
                None,
            )
            action = action.value if isinstance(action, AuditAction) else action
        self._audit_action = action
        try:
            result = self.app.ctx.audit.list_logs(
                self.app.current_user,
                action=action,
                page=page,
                page_size=30,
            )
        except DomainError as exc:
            messagebox.showwarning("加载审计日志失败", str(exc), parent=self)
            return
        self._audit_page = result.page
        self._logs = result.items
        for item in self.audit_tree.get_children():
            self.audit_tree.delete(item)
        for log in self._logs:
            states = f"{log.before_state or '—'} → {log.after_state or '—'}"
            self.audit_tree.insert(
                "",
                "end",
                iid=log.log_id,
                values=(
                    log.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    log.operator_nickname,
                    audit_action_label(log.action),
                    f"{log.target_type}:{log.target_id}",
                    states,
                    log.reason or "—",
                ),
            )
        self.audit_page_label.configure(
            text=f"第 {result.page} / {result.pages} 页 · 共 {result.total} 条"
        )
        self.audit_prev.configure(state="normal" if result.has_previous else "disabled")
        self.audit_next.configure(state="normal" if result.has_next else "disabled")

    def _next_audit(self) -> None:
        self._load_audit(self._audit_page + 1)

    def _prev_audit(self) -> None:
        self._load_audit(max(1, self._audit_page - 1))

    # ----------------------------------------------------------------- refresh
    def refresh(self) -> None:
        """Reload every admin dataset."""
        user = self.app.current_user
        if user is None or user.role is not UserRole.ADMIN:
            return
        try:
            self._reviews = self.app.ctx.products.review_queue(user)
            self._reports = self.app.ctx.reports.list_reports(
                user, status=ReportStatus.PENDING.value, page_size=100
            ).items
            self._violations = self.app.ctx.admin.list_violations(user)
            self._disputes = self.app.ctx.reservations.list_disputes(user)
            self._users = self.app.ctx.admin.list_users(user, page_size=100).items
        except DomainError as exc:
            messagebox.showwarning("无法加载管理数据", str(exc), parent=self)
            return
        self._render_dashboard()
        self._render_reviews()
        self._render_reports()
        self._render_disputes()
        self._render_users()
        self._load_audit(self._audit_page)
