from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from styledash_security import SecurityError, clean_text
except ModuleNotFoundError:
    from scripts.styledash_security import SecurityError, clean_text

REVIEWABLE_ORDER_STATUSES = {"delivered", "return_requested", "returned"}
REVIEW_SORTS = {"newest", "highest", "lowest"}


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        result = super().__exit__(exc_type, exc_value, traceback)
        self.close()
        return result


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ReviewWorkflow:
    """Verified product and local-store reviews backed by the customer SQLite database."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5, factory=ClosingConnection)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def _migrate(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS review_schema_migrations(
                  version INTEGER PRIMARY KEY,
                  applied_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS product_reviews(
                  id TEXT PRIMARY KEY,
                  product_id TEXT NOT NULL,
                  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  order_id TEXT NOT NULL,
                  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                  title TEXT,
                  comment TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'published'
                    CHECK(status IN ('published','hidden')),
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(user_id, product_id)
                );
                CREATE INDEX IF NOT EXISTS product_reviews_product_idx
                  ON product_reviews(product_id, status, created_at DESC);
                CREATE INDEX IF NOT EXISTS product_reviews_user_idx
                  ON product_reviews(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS store_reviews(
                  id TEXT PRIMARY KEY,
                  store_id TEXT NOT NULL REFERENCES vendor_applications(id) ON DELETE CASCADE,
                  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  order_id TEXT NOT NULL,
                  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                  title TEXT,
                  comment TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','published','rejected','hidden')),
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(user_id, store_id)
                );
                CREATE INDEX IF NOT EXISTS store_reviews_store_idx
                  ON store_reviews(store_id, status, created_at DESC);
                CREATE INDEX IF NOT EXISTS store_reviews_user_idx
                  ON store_reviews(user_id, created_at DESC);
                """
            )
            db.execute(
                "INSERT OR IGNORE INTO review_schema_migrations(version,applied_at) VALUES(1,?)",
                (_now(),),
            )
            db.execute(
                "INSERT OR IGNORE INTO review_schema_migrations(version,applied_at) VALUES(2,?)",
                (_now(),),
            )
            db.commit()
            self._migrate_store_review_moderation(db)
            self._migrate_store_review_rollback_compatibility(db)
            self._migrate_open_reviews(db)

    @staticmethod
    def _migrate_store_review_moderation(db: sqlite3.Connection) -> None:
        """Upgrade the original public-only store-review status model safely.

        Version 2 stored only ``published`` and ``hidden``. Rebuild the
        small, isolated table inside one transaction while preserving review
        ownership and timestamps. SQLite cannot widen a CHECK constraint in
        place. ``published`` remains the durable approved value so an
        emergency rollback to the v2 application remains functional.
        """
        if db.execute(
            "SELECT 1 FROM review_schema_migrations WHERE version=3"
        ).fetchone() is not None:
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("DROP INDEX IF EXISTS store_reviews_store_idx")
            db.execute("DROP INDEX IF EXISTS store_reviews_user_idx")
            db.execute("ALTER TABLE store_reviews RENAME TO store_reviews_pre_moderation")
            db.execute(
                """CREATE TABLE store_reviews(
                  id TEXT PRIMARY KEY,
                  store_id TEXT NOT NULL REFERENCES vendor_applications(id) ON DELETE CASCADE,
                  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  order_id TEXT NOT NULL,
                  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                  title TEXT,
                  comment TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','published','rejected','hidden')),
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(user_id, store_id)
                )"""
            )
            db.execute(
                """INSERT INTO store_reviews(
                     id,store_id,user_id,order_id,rating,title,comment,status,created_at,updated_at
                   )
                   SELECT id,store_id,user_id,order_id,rating,title,comment,
                     CASE status
                       WHEN 'published' THEN 'published'
                       WHEN 'approved' THEN 'published'
                       WHEN 'rejected' THEN 'rejected'
                       WHEN 'hidden' THEN 'hidden'
                       ELSE 'pending'
                     END,
                     created_at,updated_at
                   FROM store_reviews_pre_moderation"""
            )
            db.execute("DROP TABLE store_reviews_pre_moderation")
            db.execute(
                "CREATE INDEX store_reviews_store_idx ON store_reviews(store_id, status, created_at DESC)"
            )
            db.execute(
                "CREATE INDEX store_reviews_user_idx ON store_reviews(user_id, created_at DESC)"
            )
            db.execute(
                "INSERT INTO review_schema_migrations(version,applied_at) VALUES(3,?)",
                (_now(),),
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def _migrate_store_review_rollback_compatibility(db: sqlite3.Connection) -> None:
        """Restore the durable v2 approved-state contract after the v3 rollout.

        Version 3 used ``approved`` as a new stored value. The last safe
        rollback code still reads and writes ``published``. This v4 migration
        maps the v3 value back to ``published`` and keeps the moderation queue
        states, so rollback remains usable without restoring or losing data.
        """
        if db.execute(
            "SELECT 1 FROM review_schema_migrations WHERE version=4"
        ).fetchone() is not None:
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("DROP INDEX IF EXISTS store_reviews_store_idx")
            db.execute("DROP INDEX IF EXISTS store_reviews_user_idx")
            db.execute("ALTER TABLE store_reviews RENAME TO store_reviews_pre_rollback_compatibility")
            db.execute(
                """CREATE TABLE store_reviews(
                  id TEXT PRIMARY KEY,
                  store_id TEXT NOT NULL REFERENCES vendor_applications(id) ON DELETE CASCADE,
                  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  order_id TEXT NOT NULL,
                  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                  title TEXT,
                  comment TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','published','rejected','hidden')),
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  UNIQUE(user_id, store_id)
                )"""
            )
            db.execute(
                """INSERT INTO store_reviews(
                     id,store_id,user_id,order_id,rating,title,comment,status,created_at,updated_at
                   )
                   SELECT id,store_id,user_id,order_id,rating,title,comment,
                     CASE status WHEN 'approved' THEN 'published' ELSE status END,
                     created_at,updated_at
                   FROM store_reviews_pre_rollback_compatibility"""
            )
            db.execute("DROP TABLE store_reviews_pre_rollback_compatibility")
            db.execute(
                "CREATE INDEX store_reviews_store_idx ON store_reviews(store_id, status, created_at DESC)"
            )
            db.execute(
                "CREATE INDEX store_reviews_user_idx ON store_reviews(user_id, created_at DESC)"
            )
            db.execute(
                "INSERT INTO review_schema_migrations(version,applied_at) VALUES(4,?)",
                (_now(),),
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def _product_id(value: Any) -> str:
        if not isinstance(value, str):
            raise SecurityError(400, "Invalid product.", "invalid_product")
        product_id = value.strip()
        if not product_id or len(product_id) > 128 or "/" in product_id:
            raise SecurityError(400, "Invalid product.", "invalid_product")
        return product_id

    @staticmethod
    def _store_id(value: Any) -> str:
        if not isinstance(value, str):
            raise SecurityError(400, "Invalid local store.", "invalid_store")
        store_id = value.strip()
        if not store_id or len(store_id) > 128 or "/" in store_id:
            raise SecurityError(400, "Invalid local store.", "invalid_store")
        return store_id

    @staticmethod
    def _rating(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            raise SecurityError(400, "Choose a rating from 1 to 5 stars.", "invalid_rating")
        return value

    @staticmethod
    def _title(value: Any) -> str | None:
        if value in (None, ""):
            return None
        return clean_text(value, "review title", 2, 80)

    @staticmethod
    def _comment(value: Any) -> str:
        return clean_text(value, "review comment", 3, 1000)

    @staticmethod
    def _display_name(name: Any) -> str:
        parts = str(name or "Vibe4You customer").strip().split()
        if not parts:
            return "Vibe4You customer"
        if len(parts) == 1:
            return parts[0][:40]
        return f"{parts[0][:30]} {parts[-1][0].upper()}."

    def _public_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "productId": row["product_id"],
            "userName": self._display_name(row["user_name"]),
            "rating": row["rating"],
            "title": row["title"],
            "comment": row["comment"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "verifiedPurchase": bool(row["order_id"]),
            "status": self._store_review_api_status(row["status"]),
            "hasPhoto": bool(row["photo_webp"]),
            "photoUrl": f"/api/review-photo/{row['id']}" if row["status"] == "published" and row["photo_webp"] else None,
        }

    def _owned_row(self, review_id: str, user_id: str) -> sqlite3.Row:
        if not isinstance(review_id, str) or not review_id or len(review_id) > 64:
            raise SecurityError(404, "Review not found.", "review_not_found")
        with self.connect() as db:
            row = db.execute(
                """SELECT r.*,u.name AS user_name FROM product_reviews r
                   JOIN users u ON u.id=r.user_id
                   WHERE r.id=? AND r.user_id=?""",
                (review_id, user_id),
            ).fetchone()
        if row is None:
            raise SecurityError(404, "Review not found.", "review_not_found")
        return row

    def _qualifying_order(self, payment_store: Any, user_id: str, product_id: str) -> dict[str, Any] | None:
        with payment_store.lock:
            orders = list(payment_store.state.get("orders", {}).values())
        eligible = []
        for order in orders:
            if order.get("userId") != user_id or order.get("status") not in REVIEWABLE_ORDER_STATUSES:
                continue
            if order.get("isPaymentTestOrder") or order.get("fulfillmentRequired") is False:
                continue
            if any(item.get("productId") == product_id for item in order.get("items", [])):
                eligible.append(order)
        return max(eligible, key=lambda order: order.get("updatedAt") or order.get("createdAt") or "", default=None)

    def _qualifying_store_order(self, payment_store: Any, user_id: str, store_id: str) -> dict[str, Any] | None:
        """Only an immutable, server-created order item can qualify a store review."""
        with payment_store.lock:
            orders = list(payment_store.state.get("orders", {}).values())
        eligible = []
        for order in orders:
            if order.get("userId") != user_id or order.get("status") not in REVIEWABLE_ORDER_STATUSES:
                continue
            if order.get("isPaymentTestOrder") or order.get("fulfillmentRequired") is False:
                continue
            if any(item.get("storeId") == store_id for item in order.get("items", [])):
                eligible.append(order)
        return max(eligible, key=lambda order: order.get("updatedAt") or order.get("createdAt") or "", default=None)

    def summaries(self, product_ids: list[str]) -> dict[str, dict[str, Any]]:
        unique: list[str] = []
        for value in product_ids:
            product_id = self._product_id(value)
            if product_id not in unique:
                unique.append(product_id)
        if not unique or len(unique) > 64:
            raise SecurityError(400, "Invalid product selection.", "invalid_product")
        placeholders = ",".join("?" for _ in unique)
        with self.connect() as db:
            rows = db.execute(
                f"""SELECT product_id,COUNT(*) AS review_count,AVG(rating) AS average_rating
                    FROM product_reviews
                    WHERE status='published' AND product_id IN ({placeholders})
                    GROUP BY product_id""",
                unique,
            ).fetchall()
        result = {product_id: {"rating": 0, "reviewCount": 0} for product_id in unique}
        for row in rows:
            result[row["product_id"]] = {
                "rating": round(float(row["average_rating"]), 1),
                "reviewCount": int(row["review_count"]),
            }
        return result

    def list_product(self, product_id: str, sort: str = "newest") -> dict[str, Any]:
        product_id = self._product_id(product_id)
        if sort not in REVIEW_SORTS:
            raise SecurityError(400, "Invalid review sort.", "invalid_review_sort")
        ordering = {
            "newest": "r.created_at DESC",
            "highest": "r.rating DESC,r.created_at DESC",
            "lowest": "r.rating ASC,r.created_at DESC",
        }[sort]
        with self.connect() as db:
            stats = db.execute(
                """SELECT COUNT(*) AS review_count,AVG(rating) AS average_rating
                   FROM product_reviews WHERE product_id=? AND status='published'""",
                (product_id,),
            ).fetchone()
            distribution_rows = db.execute(
                """SELECT rating,COUNT(*) AS review_count FROM product_reviews
                   WHERE product_id=? AND status='published' GROUP BY rating""",
                (product_id,),
            ).fetchall()
            rows = db.execute(
                f"""SELECT r.*,u.name AS user_name FROM product_reviews r
                    JOIN users u ON u.id=r.user_id
                    WHERE r.product_id=? AND r.status='published'
                    ORDER BY {ordering} LIMIT 100""",
                (product_id,),
            ).fetchall()
        reviews = [self._public_row(row) for row in rows]
        count = int(stats["review_count"] or 0)
        rating = round(float(stats["average_rating"]), 1) if count else 0
        distribution = {str(stars): 0 for stars in range(5, 0, -1)}
        for row in distribution_rows:
            distribution[str(row["rating"])] = int(row["review_count"])
        return {
            "productId": product_id,
            "rating": rating,
            "reviewCount": count,
            "distribution": distribution,
            "reviews": reviews,
        }

    def eligibility(self, payment_store: Any, user_id: str, product_id: str) -> dict[str, Any]:
        product_id = self._product_id(product_id)
        order = self._qualifying_order(payment_store, user_id, product_id)
        with self.connect() as db:
            existing = db.execute(
                """SELECT r.*,u.name AS user_name FROM product_reviews r
                   JOIN users u ON u.id=r.user_id
                   WHERE r.user_id=? AND r.product_id=?""",
                (user_id, product_id),
            ).fetchone()
        return {
            # Only a customer with a delivered order for this product can write or edit a review.
            "eligible": order is not None,
            "orderId": order.get("id") if order else None,
            "existingReview": self._public_row(existing) if existing is not None else None,
            "reason": None if order is not None else "delivered_purchase_required",
        }

    def create(self, payment_store: Any, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        product_id = self._product_id(payload.get("productId"))
        # Checked on the server, before anything else: no delivered order for this product, no review.
        order = self._qualifying_order(payment_store, user_id, product_id)
        if order is None:
            raise SecurityError(403, "Only customers who have received this product can review it.", "delivered_purchase_required")
        rating = self._rating(payload.get("rating"))
        title = self._title(payload.get("title"))
        comment = self._comment(payload.get("comment"))
        photo = self._photo_blob(payload.get("photoDataUrl"))
        review_id = f"rev_{secrets.token_hex(12)}"
        now = _now()
        try:
            with self.connect() as db:
                db.execute(
                    """INSERT INTO product_reviews(
                       id,product_id,user_id,order_id,rating,title,comment,status,created_at,updated_at,photo_webp
                       ) VALUES(?,?,?,?,?,?,?,'pending',?,?,?)""",
                    (review_id, product_id, user_id, order["id"], rating, title, comment, now, now, photo),
                )
                db.commit()
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise SecurityError(409, "You have already reviewed this product.", "review_exists") from exc
            raise
        return self.get_owned(review_id, user_id)

    def get_owned(self, review_id: str, user_id: str) -> dict[str, Any]:
        return self._public_row(self._owned_row(review_id, user_id))

    def edit(self, user_id: str, review_id: str, payload: dict[str, Any], payment_store: Any = None) -> dict[str, Any]:
        existing = self._owned_row(review_id, user_id)
        order = self._qualifying_order(payment_store, user_id, existing["product_id"]) if payment_store is not None else None
        if payment_store is not None and order is None:
            raise SecurityError(403, "Only customers who have received this product can review it.", "delivered_purchase_required")
        photo = self._updated_photo(existing, payload)
        rating = self._rating(payload.get("rating"))
        title = self._title(payload.get("title"))
        comment = self._comment(payload.get("comment"))
        with self.connect() as db:
            db.execute(
                """UPDATE product_reviews
                   SET rating=?,title=?,comment=?,photo_webp=?,status='pending',updated_at=?,
                       order_id=CASE WHEN order_id='' AND ?<>'' THEN ? ELSE order_id END
                   WHERE id=? AND user_id=?""",
                (rating, title, comment, photo, _now(), order["id"] if order else "", order["id"] if order else "", review_id, user_id),
            )
            db.commit()
        return self.get_owned(review_id, user_id)

    def delete(self, user_id: str, review_id: str) -> None:
        self._owned_row(review_id, user_id)
        with self.connect() as db:
            db.execute(
                "DELETE FROM product_reviews WHERE id=? AND user_id=?",
                (review_id, user_id),
            )
            db.commit()

    def _store_owned_row(self, review_id: str, user_id: str) -> sqlite3.Row:
        if not isinstance(review_id, str) or not review_id or len(review_id) > 64:
            raise SecurityError(404, "Store review not found.", "store_review_not_found")
        with self.connect() as db:
            row = db.execute(
                """SELECT r.*,u.name AS user_name FROM store_reviews r
                   JOIN users u ON u.id=r.user_id
                   WHERE r.id=? AND r.user_id=?""",
                (review_id, user_id),
            ).fetchone()
        if row is None:
            raise SecurityError(404, "Store review not found.", "store_review_not_found")
        return row

    def _public_store_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"], "storeId": row["store_id"],
            # Store reviews must never expose a customer identity. Product
            # reviews predate this endpoint; do not extend that disclosure to
            # a new public store-level index.
            "userName": "Verified local customer" if row["order_id"] else "Vibe4You customer", "rating": row["rating"],
            "title": row["title"], "comment": row["comment"],
            "status": self._store_review_api_status(row["status"]),
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            "verifiedPurchase": bool(row["order_id"]),
            "hasPhoto": bool(row["photo_webp"]),
            "photoUrl": f"/api/review-photo/{row['id']}" if row["status"] == "published" and row["photo_webp"] else None,
        }

    @staticmethod
    def _store_review_api_status(status: Any) -> str:
        # Keep the historical database value for rollback compatibility while
        # presenting the clearer moderation term to current clients.
        return "approved" if status == "published" else str(status)

    def _store_owner_id(self, db: sqlite3.Connection, store_id: str) -> str | None:
        row = db.execute(
            "SELECT submitted_by_user_id FROM vendor_applications WHERE id=?", (store_id,)
        ).fetchone()
        if row is None:
            raise SecurityError(404, "Local store not found.", "store_not_found")
        return row["submitted_by_user_id"]

    def _store_review_draft(self, payload: Any, *, include_store: bool) -> tuple[str | None, int, str | None, str]:
        allowed = {"rating", "title", "comment", "photoDataUrl", "removePhoto"} | ({"storeId"} if include_store else set())
        if not isinstance(payload, dict) or set(payload) - allowed:
            raise SecurityError(400, "Invalid local store review fields.", "invalid_store_review")
        return (
            self._store_id(payload.get("storeId")) if include_store else None,
            self._rating(payload.get("rating")), self._title(payload.get("title")),
            self._comment(payload.get("comment")),
        )

    def list_store(self, store_id: str, sort: str = "newest") -> dict[str, Any]:
        store_id = self._store_id(store_id)
        if sort not in REVIEW_SORTS:
            raise SecurityError(400, "Invalid review sort.", "invalid_review_sort")
        ordering = {
            "newest": "r.created_at DESC", "highest": "r.rating DESC,r.created_at DESC",
            "lowest": "r.rating ASC,r.created_at DESC",
        }[sort]
        with self.connect() as db:
            self._store_owner_id(db, store_id)
            stats = db.execute(
                """SELECT COUNT(*) AS review_count,AVG(rating) AS average_rating
                   FROM store_reviews WHERE store_id=? AND status='published'""", (store_id,)
            ).fetchone()
            distribution_rows = db.execute(
                """SELECT rating,COUNT(*) AS review_count FROM store_reviews
                   WHERE store_id=? AND status='published' GROUP BY rating""", (store_id,)
            ).fetchall()
            rows = db.execute(
                f"""SELECT r.*,u.name AS user_name FROM store_reviews r
                    JOIN users u ON u.id=r.user_id
                    WHERE r.store_id=? AND r.status='published'
                    ORDER BY {ordering} LIMIT 100""", (store_id,)
            ).fetchall()
        count = int(stats["review_count"] or 0)
        distribution = {str(stars): 0 for stars in range(5, 0, -1)}
        for row in distribution_rows:
            distribution[str(row["rating"])] = int(row["review_count"])
        return {
            "storeId": store_id,
            "rating": round(float(stats["average_rating"]), 1) if count else 0,
            "reviewCount": count, "distribution": distribution,
            "reviews": [self._public_store_row(row) for row in rows],
        }

    def store_eligibility(self, payment_store: Any, user_id: str, store_id: str) -> dict[str, Any]:
        store_id = self._store_id(store_id)
        order = self._qualifying_store_order(payment_store, user_id, store_id)
        with self.connect() as db:
            owner_id = self._store_owner_id(db, store_id)
            existing = db.execute(
                """SELECT r.*,u.name AS user_name FROM store_reviews r
                   JOIN users u ON u.id=r.user_id WHERE r.user_id=? AND r.store_id=?""",
                (user_id, store_id),
            ).fetchone()
        owner = owner_id == user_id
        return {
            "eligible": not owner,
            "orderId": order.get("id") if order else None,
            "existingReview": self._public_store_row(existing) if existing is not None else None,
            "reason": "own_store_review_forbidden" if owner else None,
        }

    def create_store(self, payment_store: Any, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        store_id, rating, title, comment = self._store_review_draft(payload, include_store=True)
        assert store_id is not None
        order = self._qualifying_store_order(payment_store, user_id, store_id)
        photo = self._photo_blob(payload.get("photoDataUrl"))
        review_id, now = f"store_rev_{secrets.token_hex(12)}", _now()
        try:
            with self.connect() as db:
                if self._store_owner_id(db, store_id) == user_id:
                    raise SecurityError(403, "Store owners cannot review their own local store.", "own_store_review_forbidden")
                db.execute(
                    """INSERT INTO store_reviews(id,store_id,user_id,order_id,rating,title,comment,status,created_at,updated_at,photo_webp)
                       VALUES(?,?,?,?,?,?,?,'pending',?,?,?)""",
                    (review_id, store_id, user_id, order["id"] if order else "", rating, title, comment, now, now, photo),
                )
                db.commit()
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise SecurityError(409, "You have already reviewed this local store.", "store_review_exists") from exc
            raise
        return self.get_owned_store(review_id, user_id)

    def get_owned_store(self, review_id: str, user_id: str) -> dict[str, Any]:
        return self._public_store_row(self._store_owned_row(review_id, user_id))

    def edit_store(self, user_id: str, review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self._store_owned_row(review_id, user_id)
        photo = self._updated_photo(existing, payload)
        _unused, rating, title, comment = self._store_review_draft(payload, include_store=False)
        with self.connect() as db:
            db.execute(
                """UPDATE store_reviews
                   SET rating=?,title=?,comment=?,photo_webp=?,status='pending',updated_at=?
                   WHERE id=? AND user_id=?""",
                (rating, title, comment, photo, _now(), review_id, user_id),
            )
            db.commit()
        return self.get_owned_store(review_id, user_id)

    def delete_store(self, user_id: str, review_id: str) -> None:
        self._store_owned_row(review_id, user_id)
        with self.connect() as db:
            db.execute("DELETE FROM store_reviews WHERE id=? AND user_id=?", (review_id, user_id))
            db.commit()

    def admin_list_store_reviews(self, admin_id: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            if db.execute("SELECT 1 FROM admin_users WHERE id=?", (admin_id,)).fetchone() is None:
                raise SecurityError(403, "Administrator access is required.", "admin_required")
            rows = db.execute(
                """SELECT r.*,a.shop_name,u.name AS user_name,u.email AS user_email
                   FROM store_reviews r JOIN vendor_applications a ON a.id=r.store_id
                   JOIN users u ON u.id=r.user_id
                   ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END,r.updated_at DESC LIMIT 500"""
            ).fetchall()
        return [{
            **self._public_store_row(row), "status": self._store_review_api_status(row["status"]), "storeName": row["shop_name"],
            "customerName": self._display_name(row["user_name"]), "customerEmail": row["user_email"],
        } for row in rows]

    def moderate_store_review(self, admin_id: str, review_id: str, status: Any) -> dict[str, Any]:
        if not isinstance(review_id, str) or not review_id or len(review_id) > 64:
            raise SecurityError(404, "Store review not found.", "store_review_not_found")
        target = str(status or "").strip().lower()
        if target not in {"approved", "rejected", "hidden"}:
            raise SecurityError(400, "Invalid store review status.", "invalid_store_review_status")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM admin_users WHERE id=?", (admin_id,)).fetchone() is None:
                raise SecurityError(403, "Administrator access is required.", "admin_required")
            row = db.execute("SELECT * FROM store_reviews WHERE id=?", (review_id,)).fetchone()
            if row is None:
                raise SecurityError(404, "Store review not found.", "store_review_not_found")
            storage_status = "published" if target == "approved" else target
            db.execute("UPDATE store_reviews SET status=?,updated_at=? WHERE id=?", (storage_status, _now(), review_id))
            db.commit()
        return {"id": review_id, "storeId": row["store_id"], "status": target}

    @staticmethod
    def _migrate_open_reviews(db: sqlite3.Connection) -> None:
        if db.execute("SELECT 1 FROM review_schema_migrations WHERE version=5").fetchone():
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("""CREATE TABLE product_reviews_open_v5(
                id TEXT PRIMARY KEY, product_id TEXT NOT NULL,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                order_id TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                title TEXT, comment TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                  CHECK(status IN ('pending','published','rejected','hidden')),
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(user_id,product_id)
            )""")
            db.execute("""INSERT INTO product_reviews_open_v5
                (id,product_id,user_id,order_id,rating,title,comment,status,created_at,updated_at)
                SELECT id,product_id,user_id,order_id,rating,title,comment,status,created_at,updated_at
                FROM product_reviews""")
            db.execute("DROP TABLE product_reviews")
            db.execute("ALTER TABLE product_reviews_open_v5 RENAME TO product_reviews")
            db.execute("CREATE INDEX product_reviews_product_idx ON product_reviews(product_id,status,created_at DESC)")
            db.execute("CREATE INDEX product_reviews_user_idx ON product_reviews(user_id,created_at DESC)")
            db.execute("ALTER TABLE product_reviews ADD COLUMN photo_webp BLOB")
            db.execute("ALTER TABLE store_reviews ADD COLUMN photo_webp BLOB")
            db.execute("INSERT INTO review_schema_migrations(version,applied_at) VALUES(5,?)", (_now(),))
            db.commit()
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def _photo_blob(data: Any) -> bytes | None:
        """Validate WebP chunks and strip incidental browser ICC color metadata."""
        import base64
        import struct
        if data in (None, ""):
            return None
        if not isinstance(data, str) or not data.startswith("data:image/webp;base64,") or len(data) > 250000:
            raise SecurityError(400, "Choose one photo under 180 KB.", "invalid_review_photo")
        try:
            photo = base64.b64decode(data.split(",", 1)[1], validate=True)
        except (ValueError, __import__("binascii").Error):
            raise SecurityError(400, "Invalid review photo.", "invalid_review_photo") from None
        if (len(photo) < 30 or len(photo) > 180000 or photo[:4] != b"RIFF"
                or photo[8:12] != b"WEBP" or struct.unpack_from("<I", photo, 4)[0] + 8 != len(photo)):
            raise SecurityError(400, "Invalid WebP review photo.", "invalid_review_photo")
        position, chunks = 12, []
        while position < len(photo):
            if position + 8 > len(photo):
                raise SecurityError(400, "Malformed WebP photo.", "invalid_review_photo")
            name = photo[position:position+4]
            size = struct.unpack_from("<I", photo, position+4)[0]
            end = position + 8 + size + (size % 2)
            if end > len(photo):
                raise SecurityError(400, "Malformed WebP photo.", "invalid_review_photo")
            chunks.append((name, photo[position+8:position+8+size]))
            if len(chunks) > 3:
                raise SecurityError(400, "Unsupported WebP photo.", "invalid_review_photo")
            position = end
        names = [name for name, _value in chunks]
        if names not in ([b"VP8 "], [b"VP8X", b"VP8 "], [b"VP8X", b"ICCP", b"VP8 "]):
            raise SecurityError(400, "Unsupported WebP photo.", "invalid_review_photo")
        if names[0] == b"VP8X":
            flags = chunks[0][1][0] if len(chunks[0][1]) == 10 else 255
            if flags not in (0, 0x20) or (b"ICCP" in names) != bool(flags & 0x20):
                raise SecurityError(400, "Unsupported WebP photo metadata.", "invalid_review_photo")
            if b"ICCP" in names and len(chunks[1][1]) > 16384:
                raise SecurityError(400, "Unsupported color profile.", "invalid_review_photo")
        frame = chunks[-1][1]
        if len(frame) < 10 or frame[3:6] != b"\x9d\x01\x2a":
            raise SecurityError(400, "Invalid WebP frame.", "invalid_review_photo")
        width = struct.unpack_from("<H", frame, 6)[0] & 0x3fff
        height = struct.unpack_from("<H", frame, 8)[0] & 0x3fff
        if not (1 <= width <= 1600 and 1 <= height <= 1600):
            raise SecurityError(400, "Review photo dimensions are unsupported.", "invalid_review_photo")
        # Store a simple WebP with only the VP8 image frame. No customer metadata.
        padding = b"\0" if len(frame) & 1 else b""
        chunk = b"VP8 " + struct.pack("<I", len(frame)) + frame + padding
        return b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"WEBP" + chunk


    @classmethod
    def _updated_photo(cls, existing: sqlite3.Row, payload: dict[str, Any]) -> bytes | None:
        if payload.get("removePhoto") is True:
            return None
        if "photoDataUrl" in payload:
            return cls._photo_blob(payload["photoDataUrl"])
        return existing["photo_webp"]

    @staticmethod
    def _admin_guard(db: sqlite3.Connection, admin_id: str) -> None:
        if db.execute("SELECT 1 FROM admin_users WHERE id=?", (admin_id,)).fetchone() is None:
            raise SecurityError(403, "Administrator access is required.", "admin_required")

    def admin_list_product_reviews(self, admin_id: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            self._admin_guard(db, admin_id)
            rows = db.execute("""SELECT r.*,u.name AS user_name,u.email AS user_email
                FROM product_reviews r JOIN users u ON u.id=r.user_id
                ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.updated_at DESC LIMIT 500""").fetchall()
        return [{**self._public_row(row),
            "customerName": self._display_name(row["user_name"]),
            "customerEmail": row["user_email"]} for row in rows]

    def moderate_product_review(self, admin_id: str, review_id: str, status: Any) -> dict[str, Any]:
        target = str(status or "").strip().lower()
        if target not in {"approved","rejected","hidden"}:
            raise SecurityError(400, "Invalid product review status.", "invalid_review_status")
        with self.connect() as db:
            self._admin_guard(db, admin_id)
            row = db.execute("SELECT id,product_id FROM product_reviews WHERE id=?", (review_id,)).fetchone()
            if row is None:
                raise SecurityError(404, "Review not found.", "review_not_found")
            db.execute("UPDATE product_reviews SET status=?,updated_at=? WHERE id=?",
                       ("published" if target == "approved" else target, _now(), review_id))
            db.commit()
        return {"id": review_id,"productId":row["product_id"],"status":target}

    def review_photo(self, review_id: str, admin_id: str | None = None) -> bytes:
        if not isinstance(review_id, str) or len(review_id) > 64 or not review_id:
            raise SecurityError(404, "Photo not found.", "photo_not_found")
        table = "store_reviews" if review_id.startswith("store_rev_") else "product_reviews"
        with self.connect() as db:
            if admin_id is not None:
                self._admin_guard(db, admin_id)
            row = db.execute(f"SELECT status,photo_webp FROM {table} WHERE id=?", (review_id,)).fetchone()
        if row is None or not row["photo_webp"] or (admin_id is None and row["status"] != "published"):
            raise SecurityError(404, "Photo not found.", "photo_not_found")
        return row["photo_webp"]
