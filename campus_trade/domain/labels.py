"""Human readable Chinese labels for domain enumerations.

Keeping the mapping in one module avoids scattered ``if status == ...`` blocks
in the UI and guarantees that every state has a consistent name.
"""

from __future__ import annotations

from campus_trade.domain.enums import (
    AuditAction,
    NotificationType,
    ProductStatus,
    ReportStatus,
    ReportTargetType,
    ReservationStatus,
    UserRole,
    ViolationLevel,
)

PRODUCT_STATUS_LABELS: dict[ProductStatus, str] = {
    ProductStatus.DRAFT: "草稿",
    ProductStatus.PENDING: "待审核",
    ProductStatus.PUBLISHED: "已发布",
    ProductStatus.RESERVED: "已预订",
    ProductStatus.OFFLINE: "已下架",
    ProductStatus.VIOLATED: "违规下架",
    ProductStatus.SOLD: "已售出",
    ProductStatus.DISPUTED: "交易待处理",
    ProductStatus.DELETED: "回收站",
}

RESERVATION_STATUS_LABELS: dict[ReservationStatus, str] = {
    ReservationStatus.PENDING: "待确认",
    ReservationStatus.CONFIRMED: "已确认",
    ReservationStatus.CANCELLED: "已取消",
    ReservationStatus.REJECTED: "已拒绝",
    ReservationStatus.COMPLETED: "已完成",
}

ROLE_LABELS: dict[UserRole, str] = {
    UserRole.BUYER: "买家",
    UserRole.SELLER: "卖家",
    UserRole.ADMIN: "管理员",
}

REPORT_STATUS_LABELS: dict[ReportStatus, str] = {
    ReportStatus.PENDING: "待处理",
    ReportStatus.RESOLVED: "已处理",
    ReportStatus.DISMISSED: "已驳回",
}

REPORT_TARGET_LABELS: dict[ReportTargetType, str] = {
    ReportTargetType.PRODUCT: "商品",
    ReportTargetType.MESSAGE: "消息",
    ReportTargetType.USER: "用户",
}

VIOLATION_LABELS: dict[ViolationLevel, str] = {
    ViolationLevel.MINOR: "轻微违规",
    ViolationLevel.SEVERE: "严重违规",
}

NOTIFICATION_LABELS: dict[NotificationType, str] = {
    NotificationType.RESERVATION_CREATED: "新的预约申请",
    NotificationType.RESERVATION_CONFIRMED: "预约已确认",
    NotificationType.RESERVATION_REJECTED: "预约被拒绝",
    NotificationType.RESERVATION_CANCELLED: "预约已取消",
    NotificationType.RESERVATION_REOPENED: "商品重新开放预约",
    NotificationType.PRODUCT_APPROVED: "商品审核通过",
    NotificationType.PRODUCT_REJECTED: "商品审核驳回",
    NotificationType.PRODUCT_VIOLATED: "商品违规处理",
    NotificationType.PRODUCT_RESTORED: "商品已恢复",
    NotificationType.TRADE_CONFIRM: "交易确认提醒",
    NotificationType.TRADE_COMPLETED: "交易已完成",
    NotificationType.TRADE_FROZEN: "交易已冻结",
    NotificationType.DISPUTE_RESOLVED: "纠纷处理结果",
    NotificationType.ADMIN_NOTICE: "管理员通知",
    NotificationType.CERTIFICATION: "认证通知",
    NotificationType.REPORT_RESULT: "举报处理结果",
}

AUDIT_ACTION_LABELS: dict[AuditAction, str] = {
    AuditAction.CERTIFY: "校园认证",
    AuditAction.ROLE_CHANGE: "角色变更",
    AuditAction.PHONE_REBIND: "换绑手机号",
    AuditAction.PRODUCT_SUBMIT: "提交商品审核",
    AuditAction.PRODUCT_APPROVE: "商品审核通过",
    AuditAction.PRODUCT_REJECT: "商品审核驳回",
    AuditAction.PRODUCT_OFFLINE: "卖家下架商品",
    AuditAction.PRODUCT_DELETE: "删除商品到回收站",
    AuditAction.PRODUCT_VIOLATE: "违规下架商品",
    AuditAction.PRODUCT_FORCE_DELETE: "强制删除商品",
    AuditAction.PRODUCT_RESTORE: "恢复商品",
    AuditAction.USER_BAN: "封禁用户",
    AuditAction.USER_UNBAN: "解封用户",
    AuditAction.TRADE_CONFIRM: "交易确认",
    AuditAction.TRADE_FROZEN: "交易超时冻结",
    AuditAction.DISPUTE_RESOLVE: "纠纷处理",
    AuditAction.VIEW_PRIVATE_CHAT: "查看被举报私聊",
    AuditAction.HANDLE_REPORT: "处理举报",
    AuditAction.RESERVATION_CONFIRM: "确认预约",
}


def product_status_label(status: ProductStatus | str) -> str:
    """Return the Chinese label for a product status.

    Args:
        status: Product status enum member or raw persisted value.

    Returns:
        A user-facing Chinese label.
    """
    return PRODUCT_STATUS_LABELS.get(ProductStatus(status), str(status))


def reservation_status_label(status: ReservationStatus | str) -> str:
    """Return the Chinese label for a reservation status."""
    return RESERVATION_STATUS_LABELS.get(ReservationStatus(status), str(status))


def role_label(role: UserRole | str) -> str:
    """Return the Chinese label for a user role."""
    return ROLE_LABELS.get(UserRole(role), str(role))


def notification_label(kind: NotificationType | str) -> str:
    """Return the Chinese label for a notification type."""
    return NOTIFICATION_LABELS.get(NotificationType(kind), "系统通知")


def audit_action_label(action: AuditAction | str) -> str:
    """Return the Chinese label for an audit action."""
    return AUDIT_ACTION_LABELS.get(AuditAction(action), str(action))
