"""Product finite-state machine (REQ-004).

All product status changes must pass through :func:`ensure_transition`, which
keeps the legal paths defined by the UML state diagram in one place and makes
illegal transitions impossible to introduce accidentally in a service.
"""

from __future__ import annotations

from campus_trade.domain.enums import ProductStatus
from campus_trade.domain.errors import IllegalStateTransitionError
from campus_trade.domain.labels import product_status_label

ALLOWED_TRANSITIONS: dict[ProductStatus, frozenset[ProductStatus]] = {
    ProductStatus.DRAFT: frozenset({ProductStatus.PENDING, ProductStatus.DELETED}),
    ProductStatus.PENDING: frozenset(
        {
            ProductStatus.PUBLISHED,
            ProductStatus.DRAFT,
            ProductStatus.DELETED,
        }
    ),
    ProductStatus.PUBLISHED: frozenset(
        {
            ProductStatus.PENDING,
            ProductStatus.RESERVED,
            ProductStatus.OFFLINE,
            ProductStatus.VIOLATED,
            ProductStatus.DELETED,
        }
    ),
    ProductStatus.RESERVED: frozenset(
        {
            ProductStatus.PUBLISHED,
            ProductStatus.SOLD,
            ProductStatus.DISPUTED,
            ProductStatus.DELETED,
        }
    ),
    ProductStatus.OFFLINE: frozenset(
        {ProductStatus.DRAFT, ProductStatus.PENDING, ProductStatus.DELETED}
    ),
    ProductStatus.VIOLATED: frozenset({ProductStatus.DRAFT, ProductStatus.DELETED}),
    ProductStatus.SOLD: frozenset({ProductStatus.PUBLISHED, ProductStatus.DELETED}),
    ProductStatus.DISPUTED: frozenset(
        {ProductStatus.SOLD, ProductStatus.PUBLISHED, ProductStatus.DELETED}
    ),
    ProductStatus.DELETED: frozenset({ProductStatus.DRAFT}),
}

EDITABLE_STATES: frozenset[ProductStatus] = frozenset(
    {
        ProductStatus.DRAFT,
        ProductStatus.OFFLINE,
        ProductStatus.VIOLATED,
    }
)

PUBLIC_STATES: frozenset[ProductStatus] = frozenset(
    {
        ProductStatus.PUBLISHED,
        ProductStatus.RESERVED,
    }
)

TERMINAL_STATES: frozenset[ProductStatus] = frozenset({ProductStatus.SOLD})


def can_transition(current: ProductStatus, target: ProductStatus) -> bool:
    """Check whether a transition is part of the state machine.

    Args:
        current: Current product status.
        target: Desired product status.

    Returns:
        True when the transition is allowed.
    """
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def ensure_transition(
    current: ProductStatus,
    target: ProductStatus,
    *,
    message: str | None = None,
) -> None:
    """Validate a transition or raise a descriptive conflict error.

    Args:
        current: Current product status.
        target: Desired product status.
        message: Optional user-facing override.

    Raises:
        IllegalStateTransitionError: If the transition is not allowed.
    """
    if not can_transition(current, target):
        raise IllegalStateTransitionError(
            product_status_label(current),
            product_status_label(target),
            message,
        )


def transition_path(start: ProductStatus, end: ProductStatus) -> list[ProductStatus] | None:
    """Breadth-first search for the shortest legal path between two states.

    The helper is used by tests and documentation to prove that a legal path
    exists for every scenario described in the state diagram.

    Args:
        start: Starting status.
        end: Target status.

    Returns:
        The shortest list of statuses including both endpoints, or ``None``.
    """
    if start is end:
        return [start]
    queue: list[list[ProductStatus]] = [[start]]
    visited: set[ProductStatus] = {start}
    while queue:
        path = queue.pop(0)
        for neighbour in ALLOWED_TRANSITIONS.get(path[-1], frozenset()):
            if neighbour in visited:
                continue
            if neighbour is end:
                return [*path, neighbour]
            visited.add(neighbour)
            queue.append([*path, neighbour])
    return None
