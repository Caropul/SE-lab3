"""Multi-condition product search (REQ-008)."""

from __future__ import annotations

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.domain.models import PagedResult, Product, SearchFilter, User
from campus_trade.domain.validators import validate_search_filter
from campus_trade.utils import paginate


class SearchService:
    """Executes validated combined searches with paging."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        products: ProductRepository,
    ) -> None:
        """Wire the search service."""
        self._db = db
        self._config = config
        self._products = products

    def search(self, actor: User | None, criteria: SearchFilter) -> PagedResult[Product]:
        """Search publicly visible products.

        Only published and reserved listings are returned.  Drafts, pending,
        offline, violated, sold and deleted products never leak into results.

        Args:
            actor: Logged-in user, used to infer the distance origin.
            criteria: Raw combined filter.

        Returns:
            A page of matching products.

        Raises:
            ValidationError: If the filter is inconsistent.
        """
        cleaned = validate_search_filter(criteria)
        if cleaned.viewer_campus is None and actor is not None:
            cleaned.viewer_campus = actor.campus
        cleaned.page_size = cleaned.page_size or self._config.page_size
        with self._db.reader() as connection:
            items, total = self._products.search(connection, cleaned)
        safe_page, _offset = paginate(total, cleaned.page, cleaned.page_size)
        return PagedResult(
            items=items,
            total=total,
            page=safe_page,
            page_size=cleaned.page_size,
        )

    def latest(self, actor: User | None, *, limit: int = 8) -> list[Product]:
        """Return the newest published products for the home page.

        Args:
            actor: Optional viewer.
            limit: Maximum number of products.

        Returns:
            Newest visible products.
        """
        result = self.search(
            actor,
            SearchFilter(page=1, page_size=min(limit, self._config.page_size)),
        )
        return result.items
