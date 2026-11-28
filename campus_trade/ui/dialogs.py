"""Modal dialogs: product editor, reason prompts and chat context."""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox, ttk

from campus_trade.config import CAMPUS_INFO, CATEGORIES, CONDITIONS
from campus_trade.domain.models import (
    Product,
    ProductInput,
    ReportedChatContext,
)
from campus_trade.ui.theme import COLORS, font


class ModalDialog(tk.Toplevel):
    """Base modal window centered over its parent."""

    def __init__(self, parent: tk.Misc, title: str, *, width: int = 520, height: int = 420) -> None:
        """Create a modal window.

        Args:
            parent: Parent window.
            title: Window title.
            width: Initial width.
            height: Initial height.
        """
        super().__init__(parent)
        self.title(title)
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self._width = width
        self._height = height
        self.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.grab_set()
        self.bind("<Escape>", lambda _event: self.destroy())

    def wait(self) -> None:
        """Block until the dialog closes."""
        self.wait_window(self)


class TextPromptDialog(ModalDialog):
    """Prompt for a short text or a multi-line reason."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        prompt: str,
        *,
        initial: str = "",
        multiline: bool = False,
        confirm_text: str = "确定",
    ) -> None:
        """Build the prompt dialog."""
        super().__init__(
            parent, title, width=520, height=300 if multiline else 220
        )
        self.result: str | None = None
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True, padx=18, pady=18)
        tk.Label(
            body,
            text=prompt,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10),
            anchor="w",
            wraplength=460,
            justify="left",
        ).pack(fill="x")
        if multiline:
            self._text = tk.Text(
                body,
                height=5,
                font=font(10),
                relief="solid",
                bd=1,
                highlightthickness=0,
            )
            self._text.pack(fill="both", expand=True, pady=(10, 0))
            self._text.insert("1.0", initial)
            self._text.focus_set()
        else:
            self._var = tk.StringVar(value=initial)
            entry = ttk.Entry(body, textvariable=self._var)
            entry.pack(fill="x", pady=(10, 0))
            entry.focus_set()
            self._text = None
        buttons = tk.Frame(body, bg=COLORS["card"])
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(
            buttons, text="取消", style="Ghost.TButton", command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons,
            text=confirm_text,
            style="Primary.TButton",
            command=self._on_confirm,
        ).pack(side="right", padx=(0, 8))
        self.wait()

    def _on_confirm(self) -> None:
        if self._text is not None:
            self.result = self._text.get("1.0", "end").strip()
        else:
            self.result = self._var.get().strip()
        self.destroy()


@dataclass(slots=True)
class ProductFormResult:
    """Outcome of the product editor."""

    payload: ProductInput
    submit: bool


class ProductFormDialog(ModalDialog):
    """Create or edit a listing."""

    def __init__(self, parent: tk.Misc, product: Product | None = None) -> None:
        """Build the editor prefilled from an existing product."""
        super().__init__(
            parent,
            "编辑商品" if product else "发布商品",
            width=760,
            height=720,
        )
        self.result: ProductFormResult | None = None
        self._product = product
        source = (
            product.pending_revision.to_input()
            if product and product.pending_revision
            else None
        )
        if source is None and product is not None:
            source = ProductInput(
                title=product.title,
                price=product.price,
                original_price=product.original_price,
                description=product.description,
                category=product.category,
                condition=product.condition,
                campus=product.campus,
                trade_location=product.trade_location,
                images=product.images,
            )
        self._source = source
        self._build()

    def _build(self) -> None:  # pylint: disable=too-many-statements
        header = tk.Frame(self, bg=COLORS["primary"], height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="编辑商品信息" if self._product else "发布一件闲置好物",
            bg=COLORS["primary"],
            fg="white",
            font=font(15, "bold"),
            anchor="w",
        ).pack(side="left", padx=22)
        if self._product is not None and self._product.status.value == "published":
            tk.Label(
                header,
                text="修改后将重新审核，审核期间旧内容继续展示",
                bg=COLORS["primary"],
                fg="#D8F5F5",
                font=font(9),
            ).pack(side="right", padx=22)

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=22, pady=16)
        left = tk.Frame(body, bg=COLORS["bg"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        right = tk.Frame(body, bg=COLORS["bg"])
        right.pack(side="right", fill="both", expand=True, padx=(12, 0))

        self.var_title = tk.StringVar(value=self._source.title if self._source else "")
        self.var_price = tk.StringVar(
            value=str(self._source.price) if self._source else ""
        )
        self.var_original = tk.StringVar(
            value=(
                str(self._source.original_price)
                if self._source and self._source.original_price
                else ""
            )
        )
        self.var_category = tk.StringVar(
            value=self._source.category if self._source else CATEGORIES[0]
        )
        self.var_condition = tk.StringVar(
            value=self._source.condition if self._source else CONDITIONS[1]
        )
        self.var_campus = tk.StringVar(
            value=self._source.campus if self._source else "南京大学仙林校区"
        )
        self.var_location = tk.StringVar(
            value=self._source.trade_location if self._source else ""
        )
        images = ", ".join(self._source.images) if self._source else ""
        self.var_images = tk.StringVar(value=images or "placeholder://demo")

        self._field(left, "标题 *", self.var_title)
        row = tk.Frame(left, bg=COLORS["bg"])
        row.pack(fill="x", pady=(0, 10))
        price_frame = tk.Frame(row, bg=COLORS["bg"])
        price_frame.pack(side="left", expand=True, fill="x", padx=(0, 6))
        tk.Label(
            price_frame, text="价格 *", bg=COLORS["bg"], fg=COLORS["text"],
            font=font(9, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 4))
        ttk.Entry(price_frame, textvariable=self.var_price).pack(fill="x")
        original_frame = tk.Frame(row, bg=COLORS["bg"])
        original_frame.pack(side="right", expand=True, fill="x", padx=(6, 0))
        tk.Label(
            original_frame, text="原价（可选）", bg=COLORS["bg"], fg=COLORS["text"],
            font=font(9, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 4))
        ttk.Entry(original_frame, textvariable=self.var_original).pack(fill="x")

        self._combo(left, "分类 *", self.var_category, list(CATEGORIES))
        self._combo(left, "成色 *", self.var_condition, list(CONDITIONS))
        self._combo(left, "校区 *", self.var_campus, list(CAMPUS_INFO))
        self._field(left, "交易地点 *", self.var_location)
        self._field(left, "图片路径（逗号分隔，最多 6 张）", self.var_images)

        tk.Label(
            right,
            text="商品描述 *",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        self.text_description = tk.Text(
            right,
            height=8,
            font=font(10),
            relief="solid",
            bd=1,
            highlightthickness=0,
            wrap="word",
        )
        self.text_description.pack(fill="both", expand=True)
        if self._source:
            self.text_description.insert("1.0", self._source.description)
        tk.Label(
            right,
            text=(
                "提示：请勿填写手机号、微信号等联系方式，平台统一通过站内私聊沟通。"
                "图片可填写本地路径；演示时可直接使用 placeholder:// 占位图。"
            ),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(8),
            wraplength=320,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

        footer = tk.Frame(self, bg=COLORS["card"], height=64)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        ttk.Button(
            footer, text="取消", style="Ghost.TButton", command=self.destroy
        ).pack(side="right", padx=(0, 16), pady=14)
        ttk.Button(
            footer,
            text="保存修改并提交审核" if self._is_published_edit() else "提交审核",
            style="Primary.TButton",
            command=lambda: self._on_submit(True),
        ).pack(side="right", padx=(0, 8), pady=14)
        if not self._is_published_edit():
            ttk.Button(
                footer,
                text="保存草稿",
                style="Secondary.TButton",
                command=lambda: self._on_submit(False),
            ).pack(side="right", padx=(0, 8), pady=14)

    def _is_published_edit(self) -> bool:
        return self._product is not None and self._product.status.value == "published"

    def _field(self, parent: tk.Frame, label: str, variable: tk.StringVar) -> None:
        row = tk.Frame(parent, bg=COLORS["bg"])
        row.pack(fill="x", pady=(0, 10))
        tk.Label(
            row,
            text=label,
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        ttk.Entry(row, textvariable=variable).pack(fill="x")

    def _combo(
        self, parent: tk.Frame, label: str, variable: tk.StringVar, values: list[str]
    ) -> None:
        row = tk.Frame(parent, bg=COLORS["bg"])
        row.pack(fill="x", pady=(0, 10))
        tk.Label(
            row,
            text=label,
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        combo = ttk.Combobox(
            row, textvariable=variable, values=values, state="readonly"
        )
        combo.pack(fill="x")

    def _on_submit(self, submit: bool) -> None:
        try:
            price = float(self.var_price.get())
            original = (
                float(self.var_original.get().strip())
                if self.var_original.get().strip()
                else None
            )
        except ValueError:
            messagebox.showwarning("价格格式错误", "价格必须是数字", parent=self)
            return
        images = tuple(
            item.strip()
            for item in self.var_images.get().split(",")
            if item.strip()
        )
        payload = ProductInput(
            title=self.var_title.get().strip(),
            price=price,
            original_price=original,
            description=self.text_description.get("1.0", "end").strip(),
            category=self.var_category.get(),
            condition=self.var_condition.get(),
            campus=self.var_campus.get(),
            trade_location=self.var_location.get().strip(),
            images=images,
        )
        self.result = ProductFormResult(payload=payload, submit=submit)
        self.destroy()


class ReportDialog(ModalDialog):
    """Collect a report reason."""

    _REASONS = (
        "虚假描述 / 图文不符",
        "疑似诈骗",
        "违禁商品",
        "引导站外交易",
        "骚扰或辱骂",
        "其他",
    )

    def __init__(self, parent: tk.Misc, target_name: str) -> None:
        """Build the report form."""
        super().__init__(parent, "举报", width=500, height=320)
        self.result: str | None = None
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True, padx=20, pady=18)
        tk.Label(
            body,
            text=f"举报对象：{target_name}",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(10, "bold"),
            anchor="w",
        ).pack(fill="x")
        self.var_reason = tk.StringVar(value=self._REASONS[0])
        combo = ttk.Combobox(
            body,
            textvariable=self.var_reason,
            values=list(self._REASONS),
            state="readonly",
        )
        combo.pack(fill="x", pady=(10, 8))
        self.text_detail = tk.Text(
            body,
            height=4,
            font=font(10),
            relief="solid",
            bd=1,
            highlightthickness=0,
        )
        self.text_detail.pack(fill="both", expand=True)
        buttons = tk.Frame(body, bg=COLORS["card"])
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(
            buttons, text="取消", style="Ghost.TButton", command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="提交举报",
            style="Danger.TButton",
            command=self._submit,
        ).pack(side="right", padx=(0, 8))
        self.wait()

    def _submit(self) -> None:
        detail = self.text_detail.get("1.0", "end").strip()
        reason = self.var_reason.get()
        if detail:
            reason = f"{reason}：{detail}"
        self.result = reason
        self.destroy()


class ReportedChatDialog(ModalDialog):
    """Read-only view of reported messages, opened only by administrators."""

    def __init__(self, parent: tk.Misc, context: ReportedChatContext) -> None:
        """Render report details and the full conversation."""
        super().__init__(
            parent, "被举报消息上下文", width=720, height=600
        )
        header = tk.Frame(self, bg=COLORS["danger"], height=58)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="管理员查看被举报私聊（本次查看已写入审计日志）",
            bg=COLORS["danger"],
            fg="white",
            font=font(11, "bold"),
            anchor="w",
        ).pack(side="left", padx=20)
        info = tk.Frame(self, bg=COLORS["card"])
        info.pack(fill="x", padx=16, pady=10)
        tk.Label(
            info,
            text=(
                f"举报人：{context.report.reporter_nickname}　"
                f"理由：{context.report.reason}　商品：{context.product.title}"
            ),
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=font(9),
            anchor="w",
            wraplength=660,
            justify="left",
        ).pack(fill="x")
        transcript = tk.Text(
            self,
            height=16,
            font=font(10),
            bg="#FBFDFD",
            relief="solid",
            bd=1,
            highlightthickness=0,
            wrap="word",
        )
        transcript.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        for message in context.messages:
            marker = "【被举报】" if message.message_id == context.message.message_id else ""
            transcript.insert(
                "end",
                f"{message.sender_nickname}  {message.created_at:%m-%d %H:%M}\n"
                f"  {marker}{message.content}\n\n",
            )
        transcript.configure(state="disabled")
        ttk.Button(
            self, text="关闭", style="Primary.TButton", command=self.destroy
        ).pack(pady=(0, 14))
        self.wait()


class TextViewDialog(ModalDialog):
    """Simple read-only text viewer."""

    def __init__(self, parent: tk.Misc, title: str, content: str) -> None:
        """Display text in a scrollable read-only widget."""
        super().__init__(parent, title, width=620, height=460)
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True, padx=16, pady=16)
        text = tk.Text(
            body,
            font=font(10),
            bg=COLORS["card"],
            relief="flat",
            highlightthickness=0,
            wrap="word",
        )
        text.pack(fill="both", expand=True)
        text.insert("1.0", content)
        text.configure(state="disabled")
        ttk.Button(
            body, text="关闭", style="Primary.TButton", command=self.destroy
        ).pack(pady=(10, 0))
        self.wait()
