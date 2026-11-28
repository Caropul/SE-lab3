"""Product, revision and view-tracking persistence."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta

from campus_trade.config import CAMPUS_INFO
from campus_trade.data.mappers import row_to_product, row_to_revision
from campus_trade.domain.enums import ProductStatus
from campus_trade.domain.models import Product, ProductInput, ProductRevision, SearchFilter
from campus_trade.utils import to_iso

_PRODUCT_SELECT = """
SELECT p.*,
       u.nickname AS seller_nickname,
       u.is_certified AS seller_certified,
       (SELECT COUNT(*) FROM favorites f WHERE f.product_id = p.product_id)
           AS favorite_count
  FROM products p
  JOIN users u ON u.user_id = p.seller_id
"""

_ALLOWED_FIELDS: frozenset[str] = frozenset(
    {
        "title",
        "price",
        "original_price",
        "description",
        "category",
        "item_condition",
        "campus",
        "school",
        "trade_location",
        "images",
        "status",
        "reject_reason",
        "violation_reason",
        "published_at",
        "deleted_at",
        "updated_at",
    }
)


class ProductRepository:
    """Queries and mutations for the ``products`` table."""

    def insert(self, connection: sqlite3.Connection, product: Product) -> None:
        """Insert a product row."""
        connection.execute(
            """
            INSERT INTO products (
                product_id, seller_id, title, price, original_price, description,
                category, item_condition, campus, school, trade_location, images,
                status, reject_reason, violation_reason, view_count,
                created_at, updated_at, published_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product.product_id,
                product.seller_id,
                product.title,
                product.price,
                product.original_price,
                product.description,
                product.category,
                product.condition,
                product.campus,
                product.school,
                product.trade_location,
                json.dumps(list(product.images), ensure_ascii=False),
                product.status.value,
                product.reject_reason,
                product.violation_reason,
                product.view_count,
                to_iso(product.created_at),
                to_iso(product.updated_at),
                to_iso(product.published_at),
                None,
            ),
        )

    def get(
        self, connection: sqlite3.Connection, product_id: str
    ) -> Product | None:
        """Fetch a product including its pending revision, if any."""
        row = connection.execute(
            f"{_PRODUCT_SELECT} WHERE p.product_id = ?", (product_id,)
        ).fetchone()
        if not row:
            return None
        product = row_to_product(row)
        revision = self.get_revision(connection, product_id)
        return replace(product, pending_revision=revision)

    def update_content(
        self,
        connection: sqlite3.Connection,
        product_id: str,
        payload: ProductInput,
        moment: datetime,
    ) -> None:
        """Overwrite the editable content columns of a product."""
        connection.execute(
            """
            UPDATE products
               SET title = ?, price = ?, original_price = ?, description = ?,
                   category = ?, item_condition = ?, campus = ?, school = ?,
                   trade_location = ?, images = ?, updated_at = ?
             WHERE product_id = ?
            """,
            (
                payload.title,
                payload.price,
                payload.original_price,
                payload.description,
                payload.category,
                payload.condition,
                payload.campus,
                CAMPUS_INFO[payload.campus]["school"],
                payload.trade_location,
                json.dumps(list(payload.images), ensure_ascii=False),
                to_iso(moment),
                product_id,
            ),
        )

    def update_fields(
        self,
        connection: sqlite3.Connection,
        product_id: str,
        *,
        expected_status: ProductStatus | None = None,
        **fields: object,
    ) -> bool:
        """Update selected columns with an optional compare-and-set guard.

        Args:
            connection: Active transaction.
            product_id: Product to update.
            expected_status: When supplied, the update only succeeds if the
                current status still equals this value (optimistic locking).
            **fields: Column/value pairs; unknown columns are rejected.

        Returns:
            True when exactly one row was updated.

        Raises:
            ValueError: If a caller tries to update an unknown column.
        """
        unknown = set(fields) - _ALLOWED_FIELDS
        if unknown:
            raise ValueError(f"Unsupported product fields: {sorted(unknown)}")
        assignments = [f"{column} = ?" for column in fields]
        values = list(fields.values())
        sql = f"UPDATE products SET {', '.join(assignments)} WHERE product_id = ?"
        params = [*values, product_id]
        if expected_status is not None:
            sql += " AND status = ?"
            params.append(expected_status.value)
        cursor = connection.execute(sql, params)
        return cursor.rowcount == 1

    def delete_permanently(
        self, connection: sqlite3.Connection, product_id: str
    ) -> None:
        """Hard delete a product and its dependent rows."""
        connection.execute(
            "DELETE FROM trade_confirmations WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM reservations WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM favorites WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM product_view_logs WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM messages WHERE conversation_id IN "
            "(SELECT conversation_id FROM conversations WHERE product_id = ?)",
            (product_id,),
        )
        connection.execute(
            "DELETE FROM conversation_reads WHERE conversation_id IN "
            "(SELECT conversation_id FROM conversations WHERE product_id = ?)",
            (product_id,),
        )
        connection.execute(
            "DELETE FROM conversations WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM product_revisions WHERE product_id = ?", (product_id,)
        )
        connection.execute(
            "DELETE FROM products WHERE product_id = ?", (product_id,)
        )

    def list_by_seller(
        self,
        connection: sqlite3.Connection,
        seller_id: str,
        statuses: tuple[ProductStatus, ...] | None = None,
    ) -> list[Product]:
        """Return all products owned by a seller, newest first."""
        params: list[object] = [seller_id]
        sql = f"{_PRODUCT_SELECT} WHERE p.seller_id = ?"
        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            sql += f" AND p.status IN ({placeholders})"
            params.extend(status.value for status in statuses)
        sql += " ORDER BY p.updated_at DESC"
        rows = connection.execute(sql, params).fetchall()
        products = [row_to_product(row) for row in rows]
        return self._attach_revisions(connection, products)

    def search(
        self,
        connection: sqlite3.Connection,
        criteria: SearchFilter,
    ) -> tuple[list[Product], int]:
        """Run a combined search restricted to publicly visible products.

        Args:
            connection: Active connection.
            criteria: Already validated search filter.

        Returns:
            A tuple of the page of products and the total match count.
        """
        clauses = ["p.status IN ('published', 'reserved')"]
        params: list[object] = []
        if criteria.keyword:
            clauses.append("(p.title LIKE ? OR p.description LIKE ?)")
            wildcard = f"%{criteria.keyword}%"
            params.extend([wildcard, wildcard])
        if criteria.category:
            clauses.append("p.category = ?")
            params.append(criteria.category)
        if criteria.condition:
            clauses.append("p.item_condition = ?")
            params.append(criteria.condition)
        if criteria.campus:
            clauses.append("p.campus = ?")
            params.append(criteria.campus)
        if criteria.school:
            clauses.append("p.school = ?")
            params.append(criteria.school)
        if criteria.min_price is not None:
            clauses.append("p.price >= ?")
            params.append(criteria.min_price)
        if criteria.max_price is not None:
            clauses.append("p.price <= ?")
            params.append(criteria.max_price)
        where = " AND ".join(clauses)
        count_row = connection.execute(
            f"SELECT COUNT(*) AS total FROM products p WHERE {where}", params
        ).fetchone()
        total = int(count_row["total"])
        order_sql, order_params = self._order_clause(criteria)
        offset = (criteria.page - 1) * criteria.page_size
        rows = connection.execute(
            f"""
            {_PRODUCT_SELECT}
             WHERE {where}
             ORDER BY {order_sql}
             LIMIT ? OFFSET ?
            """,
            [*params, *order_params, criteria.page_size, offset],
        ).fetchall()
        products = [row_to_product(row) for row in rows]
        return self._attach_revisions(connection, products), total

    def _order_clause(
        self, criteria: SearchFilter
    ) -> tuple[str, list[object]]:
        """Build the ORDER BY fragment for a search.

        Args:
            criteria: Validated filter with sorting preference.

        Returns:
            SQL fragment and its positional parameters.
        """
        if criteria.sort.value == "price_asc":
            return "p.price ASC, p.published_at DESC", []
        if criteria.sort.value == "price_desc":
            return "p.price DESC, p.published_at DESC", []
        if criteria.sort.value == "distance":
            viewer = criteria.viewer_campus or "南京大学仙林校区"
            origin = float(CAMPUS_INFO.get(viewer, {}).get("distance_km", 0.0))
            cases = " ".join(
                f"WHEN '{campus}' THEN {abs(float(info['distance_km']) - origin)}"
                for campus, info in CAMPUS_INFO.items()
            )
            return f"CASE p.campus {cases} ELSE 9999 END ASC, p.published_at DESC", []
        return "p.published_at DESC, p.created_at DESC", []

    def list_review_queue(self, connection: sqlite3.Connection) -> list[Product]:
        """Return pending new products and products with pending revisions."""
        rows = connection.execute(
            f"""
            {_PRODUCT_SELECT}
             WHERE p.status = 'pending'
                OR EXISTS (
                    SELECT 1 FROM product_revisions r
                     WHERE r.product_id = p.product_id
                )
            """
        ).fetchall()
        products = [row_to_product(row) for row in rows]
        products = self._attach_revisions(connection, products)
        products.sort(
            key=lambda item: (
                item.pending_revision.submitted_at
                if item.pending_revision
                else item.updated_at
            ),
            reverse=True,
        )
        return products

    def save_revision(
        self, connection: sqlite3.Connection, revision: ProductRevision
    ) -> None:
        """Insert or replace the pending edit of a product."""
        connection.execute(
            """
            INSERT INTO product_revisions (
                revision_id, product_id, title, price, original_price,
                description, category, item_condition, campus, school,
                trade_location, images, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (product_id) DO UPDATE SET
                revision_id = excluded.revision_id,
                title = excluded.title,
                price = excluded.price,
                original_price = excluded.original_price,
                description = excluded.description,
                category = excluded.category,
                item_condition = excluded.item_condition,
                campus = excluded.campus,
                school = excluded.school,
                trade_location = excluded.trade_location,
                images = excluded.images,
                submitted_at = excluded.submitted_at
            """,
            (
                revision.revision_id,
                revision.product_id,
                revision.title,
                revision.price,
                revision.original_price,
                revision.description,
                revision.category,
                revision.condition,
                revision.campus,
                revision.school,
                revision.trade_location,
                json.dumps(list(revision.images), ensure_ascii=False),
                to_iso(revision.submitted_at),
            ),
        )

    def get_revision(
        self, connection: sqlite3.Connection, product_id: str
    ) -> ProductRevision | None:
        """Fetch the pending edit for a product."""
        row = connection.execute(
            "SELECT * FROM product_revisions WHERE product_id = ?", (product_id,)
        ).fetchone()
        return row_to_revision(row) if row else None

    def delete_revision(
        self, connection: sqlite3.Connection, product_id: str
    ) -> None:
        """Remove a pending edit (after approval or rejection)."""
        connection.execute(
            "DELETE FROM product_revisions WHERE product_id = ?", (product_id,)
        )

    def _attach_revisions(
        self, connection: sqlite3.Connection, products: list[Product]
    ) -> list[Product]:
        """Efficiently attach pending revisions to a batch of products."""
        if not products:
            return []
        placeholders = ", ".join("?" for _ in products)
        rows = connection.execute(
            f"""
            SELECT * FROM product_revisions
             WHERE product_id IN ({placeholders})
            """,
            [product.product_id for product in products],
        ).fetchall()
        revisions = {row["product_id"]: row_to_revision(row) for row in rows}
        return [
            replace(product, pending_revision=revisions.get(product.product_id))
            for product in products
        ]

    def add_view_if_fresh(
        self,
        connection: sqlite3.Connection,
        product_id: str,
        viewer_key: str,
        moment: datetime,
        window_seconds: int,
    ) -> bool:
        """Increment the view counter unless the same viewer viewed recently.

        Args:
            connection: Active transaction.
            product_id: Viewed product.
            viewer_key: User identifier or anonymised session key.
            moment: Current time.
            window_seconds: De-duplication window.

        Returns:
            True when a new view was counted.
        """
        threshold = moment - timedelta(seconds=window_seconds)
        recent = connection.execute(
            """
            SELECT 1 FROM product_view_logs
             WHERE product_id = ? AND viewer_key = ? AND viewed_at >= ?
             LIMIT 1
            """,
            (product_id, viewer_key, to_iso(threshold)),
        ).fetchone()
        if recent:
            return False
        connection.execute(
            """
            INSERT INTO product_view_logs (product_id, viewer_key, viewed_at)
            VALUES (?, ?, ?)
            """,
            (product_id, viewer_key, to_iso(moment)),
        )
        connection.execute(
            "UPDATE products SET view_count = view_count + 1 WHERE product_id = ?",
            (product_id,),
        )
        return True

    def status_counts(
        self, connection: sqlite3.Connection, seller_id: str
    ) -> dict[str, int]:
        """Return per-status product counts for a seller."""
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS total
              FROM products
             WHERE seller_id = ?
             GROUP BY status
            """,
            (seller_id,),
        ).fetchall()
        return {str(row["status"]): int(row["total"]) for row in rows}

    def platform_status_count(
        self, connection: sqlite3.Connection, status: ProductStatus
    ) -> int:
        """Count products in a status across the whole platform."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM products WHERE status = ?",
            (status.value,),
        ).fetchone()
        return int(row["total"])

    def count_created_since(
        self, connection: sqlite3.Connection, since: datetime
    ) -> int:
        """Count products created at or after a timestamp."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM products WHERE created_at >= ?",
            (to_iso(since),),
        ).fetchone()
        return int(row["total"])

    def count_revisions(self, connection: sqlite3.Connection) -> int:
        """Count pending edit revisions."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM product_revisions"
        ).fetchone()
        return int(row["total"])

    def count_rejected_drafts(
        self, connection: sqlite3.Connection, seller_id: str
    ) -> int:
        """Count drafts returned to the seller with a rejection reason."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM products
             WHERE seller_id = ? AND status = 'draft'
               AND reject_reason IS NOT NULL
            """,
            (seller_id,),
        ).fetchone()
        return int(row["total"])

    def seller_totals(
        self, connection: sqlite3.Connection, seller_id: str
    ) -> dict[str, int]:
        """Return view, favourite and reservation totals for a seller."""
        row = connection.execute(
            """
            SELECT COALESCE(SUM(view_count), 0) AS views,
                   (SELECT COUNT(*)
                      FROM favorites f
                      JOIN products p2 ON p2.product_id = f.product_id
                     WHERE p2.seller_id = ?) AS favorites,
                   (SELECT COUNT(*)
                      FROM reservations r
                      JOIN products p3 ON p3.product_id = r.product_id
                     WHERE p3.seller_id = ?) AS reservations
              FROM products
             WHERE seller_id = ?
            """,
            (seller_id, seller_id, seller_id),
        ).fetchone()
        return {
            "views": int(row["views"]),
            "favorites": int(row["favorites"]),
            "reservations": int(row["reservations"]),
        }

    def pending_review_count(self, connection: sqlite3.Connection) -> int:
        """Count new listings plus pending edits awaiting review."""
        pending = self.platform_status_count(connection, ProductStatus.PENDING)
        return pending + self.count_revisions(connection)

    def count_revisions_for_seller(
        self, connection: sqlite3.Connection, seller_id: str
    ) -> int:
        """Count pending edits belonging to a seller."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM product_revisions r
              JOIN products p ON p.product_id = r.product_id
             WHERE p.seller_id = ?
            """,
            (seller_id,),
        ).fetchone()
        return int(row["total"])

    def list_by_status(
        self,
        connection: sqlite3.Connection,
        status: ProductStatus,
    ) -> list[Product]:
        """Return every product currently in a status."""
        rows = connection.execute(
            f"{_PRODUCT_SELECT} WHERE p.status = ? ORDER BY p.updated_at DESC",
            (status.value,),
        ).fetchall()
        products = [row_to_product(row) for row in rows]
        return self._attach_revisions(connection, products)

    def search_admin(
        self,
        connection: sqlite3.Connection,
        *,
        keyword: str = "",
        status: str | None = None,
        limit: int = 100,
    ) -> list[Product]:
        """Search products for moderation screens."""
        clauses: list[str] = []
        params: list[object] = []
        if keyword:
            clauses.append("(p.title LIKE ? OR p.product_id LIKE ?)")
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        if status:
            clauses.append("p.status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = connection.execute(
            f"{_PRODUCT_SELECT} {where} ORDER BY p.updated_at DESC LIMIT ?",
            [*params, limit],
        ).fetchall()
        return [row_to_product(row) for row in rows]
