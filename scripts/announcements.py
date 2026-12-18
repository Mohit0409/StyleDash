"""Offer pop-ups and anonymous push addresses for Vibe4You.

The admin service writes offers; the public service shows the current one and stores the browser push addresses
that customers choose to give.  Both services run as the same user and share one small SQLite file in the data root.

Offer alerts are tied to no customer: only the opaque push address the customer's own browser handed over after they
pressed "Get offer alerts" is stored.

Quote alerts are different and kept in their own table: a SIGNED-IN customer's push address is stored with their
account id, so that "your delivery quote is ready" reaches that customer and nobody else.  No name, phone number,
address, product or amount is stored here.  These addresses never receive offer notifications.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

DATABASE_NAME = "offer-notifications.sqlite"
TITLE_MAX = 60
BODY_MAX = 160
LINK_MAX = 200
DURATIONS_HOURS = (1, 6, 24, 72, 168)
MAX_SUBSCRIPTIONS = 100_000
KEEP_OFFERS = 60
PUSH_PER_DAY = 4
PUSH_STALE_SECONDS = 30 * 60
FAILURES_BEFORE_REMOVAL = 5
OFFER_ID_PATTERN = re.compile(r"^offer_[0-9a-f]{24}$")
ACCOUNT_DEVICES_MAX = 5           # per customer; the least recently linked make room
ACCOUNT_ALERTS_MAX = 20_000
NOTICE_TTL_SECONDS = 24 * 3600    # as long as the push service keeps the wake-up
SITE_HOSTS = frozenset({"vibe4you.in", "www.vibe4you.in"})
# Where a customer's browser sends push messages.  Pinned so a stored address can never make our server call
# an arbitrary host.
PUSH_HOST_EXACT = frozenset({
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "web.push.apple.com",
})
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")
ENDPOINT_MAX = 1500
_ENDPOINT_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9\-._~%!$&'()*+,;=:@/]*$")
_ENDPOINT_QUERY_PATTERN = re.compile(r"^[A-Za-z0-9\-._~%!$&'()*+,;=:@/?]*$")  # Edge/Windows addresses carry a ?token=

# Control characters, DEL, the C1 block and the bidirectional override/isolate marks (they can make text read
# differently from what is stored).  Emoji joiners and variation selectors stay allowed.
_FORBIDDEN_CODES = frozenset(
    set(range(0, 32)) | set(range(0x7F, 0xA0)) | {0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}
)


class OfferError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def clean_text(value: Any, label: str, limit: int, *, required: bool) -> str:
    if not isinstance(value, str):
        if value is None and not required:
            return ""
        raise OfferError(400, f"{label} must be text.", "invalid_offer_text")
    text = " ".join(value.split())
    if required and not text:
        raise OfferError(400, f"{label} is required.", "invalid_offer_text")
    if len(text) > limit or any(ord(char) in _FORBIDDEN_CODES for char in text):
        raise OfferError(400, f"{label} must be {limit} characters or fewer, without control characters.", "invalid_offer_text")
    return text


def clean_link(value: Any) -> str:
    """A page on this site, as a path ("/products?x=1"), or "" for no link.  Nothing else is accepted."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise OfferError(400, "The link must be text.", "invalid_offer_link")
    text = value.strip()
    bad = (
        len(text) > LINK_MAX
        or "\\" in text
        or any(ord(char) <= 32 or ord(char) in _FORBIDDEN_CODES for char in text)
    )
    if bad:
        raise OfferError(400, "The link is not valid.", "invalid_offer_link")
    if text.lower().startswith("https://"):
        parts = urlsplit(text)
        if parts.username or parts.password or parts.hostname not in SITE_HOSTS or parts.port not in (None, 443):
            raise OfferError(400, "The link must point to a page on vibe4you.in.", "invalid_offer_link")
        text = (parts.path or "/") + (f"?{parts.query}" if parts.query else "") + (f"#{parts.fragment}" if parts.fragment else "")
    if not text.startswith("/") or text.startswith("//"):
        raise OfferError(400, "The link must be a page on vibe4you.in, for example /products.", "invalid_offer_link")
    if re.match(r"^/(?:api|admin)(?:[/?#]|$)", text, re.IGNORECASE):
        raise OfferError(400, "The link is not valid.", "invalid_offer_link")
    return text


def clean_endpoint(value: Any) -> str:
    """A browser push address.  Only https addresses on the known push services are accepted."""
    bad = OfferError(400, "This push address is not accepted.", "invalid_push_endpoint")
    if not isinstance(value, str) or not value or len(value) > ENDPOINT_MAX:
        raise bad
    if any(ord(char) <= 32 or ord(char) >= 127 for char in value):
        raise bad
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise bad from None
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port not in (None, 443)
        or parts.fragment
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or not (host in PUSH_HOST_EXACT or host.endswith(PUSH_HOST_SUFFIXES))
        or parts.path in ("", "/")
        or not _ENDPOINT_PATH_PATTERN.fullmatch(parts.path)
        or not _ENDPOINT_QUERY_PATTERN.fullmatch(parts.query)
        or len(parts.path) + len(parts.query) < 8
    ):
        raise bad
    return value


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("ascii")).hexdigest()


def _now() -> int:
    return int(time.time())


class OfferStore:
    def __init__(self, root: Path | str) -> None:
        self.path = Path(root) / DATABASE_NAME
        self._cache_lock = threading.Lock()
        self._cache: tuple[float, dict[str, Any] | None] | None = None
        with self._db():
            pass

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS offers ("
                "id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, link TEXT NOT NULL, sound INTEGER NOT NULL,"
                "created_at INTEGER NOT NULL, ends_at INTEGER NOT NULL, stopped_at INTEGER, created_by TEXT NOT NULL,"
                "push_state TEXT NOT NULL DEFAULT 'none', push_target INTEGER NOT NULL DEFAULT 0,"
                "push_sent INTEGER NOT NULL DEFAULT 0, push_gone INTEGER NOT NULL DEFAULT 0,"
                "push_failed INTEGER NOT NULL DEFAULT 0, push_started_at INTEGER, push_finished_at INTEGER)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS subscriptions ("
                "hash TEXT PRIMARY KEY, endpoint TEXT NOT NULL, created_at INTEGER NOT NULL, failures INTEGER NOT NULL DEFAULT 0)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS account_alerts ("
                "hash TEXT PRIMARY KEY, endpoint TEXT NOT NULL, user_id TEXT NOT NULL, session_hash TEXT NOT NULL,"
                "created_at INTEGER NOT NULL, failures INTEGER NOT NULL DEFAULT 0, notice_at INTEGER)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS account_alerts_user ON account_alerts(user_id)")
            yield db
        finally:
            db.close()

    def _forget_cache(self) -> None:
        with self._cache_lock:
            self._cache = None

    # ---- offers -------------------------------------------------------------------------------------------------

    def publish(self, title: Any, body: Any, link: Any, sound: Any, hours: Any, admin_id: str, now: int | None = None) -> dict[str, Any]:
        title_text = clean_text(title, "The title", TITLE_MAX, required=True)
        body_text = clean_text(body, "The message", BODY_MAX, required=True)
        link_text = clean_link(link)
        if not isinstance(sound, bool):
            raise OfferError(400, "Sound must be on or off.", "invalid_offer_sound")
        if isinstance(hours, bool) or hours not in DURATIONS_HOURS:
            raise OfferError(400, "Choose how long the offer is shown.", "invalid_offer_duration")
        stamp = _now() if now is None else now
        offer_id = "offer_" + secrets.token_hex(12)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                # One offer at a time: a new offer replaces the one customers currently see.
                db.execute("UPDATE offers SET stopped_at=? WHERE stopped_at IS NULL AND ends_at>?", (stamp, stamp))
                db.execute(
                    "INSERT INTO offers (id,title,body,link,sound,created_at,ends_at,created_by) VALUES (?,?,?,?,?,?,?,?)",
                    (offer_id, title_text, body_text, link_text, 1 if sound else 0, stamp, stamp + hours * 3600, str(admin_id)),
                )
                db.execute(
                    "DELETE FROM offers WHERE id NOT IN (SELECT id FROM offers ORDER BY created_at DESC, rowid DESC LIMIT ?)",
                    (KEEP_OFFERS,),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._forget_cache()
        return self._admin_row(self.get(offer_id), stamp)

    def get(self, offer_id: str) -> sqlite3.Row | None:
        with self._db() as db:
            return db.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()

    def _admin_row(self, row: Any, now: int) -> dict[str, Any]:
        record = dict(row)
        if record["stopped_at"] is not None:
            status = "stopped"
        elif record["ends_at"] <= now:
            status = "ended"
        else:
            status = "showing"
        return {
            "id": record["id"],
            "title": record["title"],
            "body": record["body"],
            "link": record["link"],
            "sound": bool(record["sound"]),
            "createdAt": record["created_at"],
            "endsAt": record["ends_at"],
            "status": status,
            "push": {
                "state": record["push_state"],
                "target": record["push_target"],
                "sent": record["push_sent"],
                "gone": record["push_gone"],
                "failed": record["push_failed"],
            },
        }

    def admin_list(self, now: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
        stamp = _now() if now is None else now
        with self._db() as db:
            rows = db.execute("SELECT * FROM offers ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
        return [self._admin_row(row, stamp) for row in rows]

    def stop(self, offer_id: str, now: int | None = None) -> dict[str, Any]:
        stamp = _now() if now is None else now
        if not isinstance(offer_id, str) or OFFER_ID_PATTERN.fullmatch(offer_id) is None:
            raise OfferError(404, "Offer not found.", "offer_not_found")
        with self._db() as db:
            row = db.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
            if row is None:
                raise OfferError(404, "Offer not found.", "offer_not_found")
            db.execute("UPDATE offers SET stopped_at=? WHERE id=? AND stopped_at IS NULL", (stamp, offer_id))
        self._forget_cache()
        return self._admin_row(self.get(offer_id), stamp)

    def current(self, now: int | None = None) -> dict[str, Any] | None:
        """The offer customers see right now, with only the fields the storefront needs."""
        stamp = _now() if now is None else now
        with self._cache_lock:
            cached = self._cache
        # A short cache keeps a burst of page loads from each opening the file; the admin side clears its own copy.
        if now is None and cached is not None and time.monotonic() - cached[0] < 2:
            return cached[1]
        with self._db() as db:
            row = db.execute(
                "SELECT id,title,body,link,sound,ends_at FROM offers WHERE stopped_at IS NULL AND ends_at>? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (stamp,),
            ).fetchone()
        offer = None if row is None else {
            "id": row[0], "title": row[1], "body": row[2], "link": row[3], "sound": bool(row[4]), "endsAt": row[5],
        }
        if now is None:
            with self._cache_lock:
                self._cache = (time.monotonic(), offer)
        return offer

    # ---- push key -----------------------------------------------------------------------------------------------

    def public_key(self) -> str | None:
        with self._db() as db:
            row = db.execute("SELECT value FROM meta WHERE key='vapid_public'").fetchone()
        return None if row is None else row[0]

    def set_public_key(self, value: str) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO meta (key,value) VALUES ('vapid_public',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (value,),
            )

    # ---- subscriptions ------------------------------------------------------------------------------------------

    def add_subscription(self, endpoint: Any, now: int | None = None) -> bool:
        address = clean_endpoint(endpoint)
        digest = endpoint_hash(address)
        stamp = _now() if now is None else now
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                known = db.execute("SELECT 1 FROM subscriptions WHERE hash=?", (digest,)).fetchone() is not None
                if not known and db.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] >= MAX_SUBSCRIPTIONS:
                    raise OfferError(503, "Offer alerts are full right now.", "push_full")
                db.execute(
                    "INSERT INTO subscriptions (hash,endpoint,created_at,failures) VALUES (?,?,?,0) "
                    "ON CONFLICT(hash) DO UPDATE SET failures=0",
                    (digest, address, stamp),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return not known

    def remove_subscription(self, endpoint: Any) -> bool:
        address = clean_endpoint(endpoint)
        with self._db() as db:
            db.execute("DELETE FROM account_alerts WHERE hash=?", (endpoint_hash(address),))
            return db.execute("DELETE FROM subscriptions WHERE hash=?", (endpoint_hash(address),)).rowcount > 0

    def subscription_count(self) -> int:
        with self._db() as db:
            return int(db.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0])

    def subscription_batch(self, after: str, size: int) -> list[tuple[str, str]]:
        with self._db() as db:
            return [(row[0], row[1]) for row in db.execute(
                "SELECT hash,endpoint FROM subscriptions WHERE hash>? ORDER BY hash LIMIT ?", (after, size)
            ).fetchall()]

    def drop_subscription(self, digest: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM subscriptions WHERE hash=?", (digest,))

    def note_delivery(self, digest: str, ok: bool) -> None:
        with self._db() as db:
            if ok:
                db.execute("UPDATE subscriptions SET failures=0 WHERE hash=? AND failures<>0", (digest,))
            else:
                db.execute("UPDATE subscriptions SET failures=failures+1 WHERE hash=?", (digest,))
                db.execute("DELETE FROM subscriptions WHERE hash=? AND failures>=?", (digest, FAILURES_BEFORE_REMOVAL))

    # ---- quote alerts: a signed-in customer's own devices -------------------------------------------------------

    def link_account(self, endpoint: Any, user_id: str, session_hash: str, now: int | None = None) -> None:
        """Remember that this browser belongs to this signed-in customer.  A later sign-in on it takes it over."""
        address = clean_endpoint(endpoint)
        digest = endpoint_hash(address)
        stamp = _now() if now is None else now
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                known = db.execute("SELECT 1 FROM account_alerts WHERE hash=?", (digest,)).fetchone() is not None
                if not known and db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] >= ACCOUNT_ALERTS_MAX:
                    raise OfferError(503, "Alerts are full right now.", "push_full")
                db.execute(
                    "INSERT INTO account_alerts (hash,endpoint,user_id,session_hash,created_at) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(hash) DO UPDATE SET "
                    "notice_at=CASE WHEN user_id=excluded.user_id THEN notice_at ELSE NULL END,"
                    "user_id=excluded.user_id, session_hash=excluded.session_hash, created_at=excluded.created_at, failures=0",
                    (digest, address, str(user_id), str(session_hash), stamp),
                )
                db.execute(
                    "DELETE FROM account_alerts WHERE user_id=? AND hash NOT IN (SELECT hash FROM account_alerts "
                    "WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?)",
                    (str(user_id), str(user_id), ACCOUNT_DEVICES_MAX),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def unlink_session(self, session_hash: str) -> None:
        """Signing out stops alerts to that browser."""
        with self._db() as db:
            db.execute("DELETE FROM account_alerts WHERE session_hash=?", (str(session_hash),))

    def move_session(self, old_hash: str, new_hash: str) -> None:
        """The same browser was given a new sign-in (password change)."""
        with self._db() as db:
            db.execute("UPDATE account_alerts SET session_hash=? WHERE session_hash=?", (str(new_hash), str(old_hash)))

    def erase_account(self, user_id: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM account_alerts WHERE user_id=?", (str(user_id),))

    def flag_notice(self, user_id: str, now: int | None = None) -> list[tuple[str, str]]:
        """Mark "a quote is waiting" on the customer's devices and return them, to be woken."""
        stamp = _now() if now is None else now
        with self._db() as db:
            db.execute("UPDATE account_alerts SET notice_at=? WHERE user_id=?", (stamp, str(user_id)))
            return [(row[0], row[1]) for row in db.execute(
                "SELECT hash,endpoint FROM account_alerts WHERE user_id=? ORDER BY hash", (str(user_id),)
            ).fetchall()]

    def take_notice(self, endpoint: Any, now: int | None = None) -> bool:
        """True once, for the browser a quote wake-up was just sent to."""
        address = clean_endpoint(endpoint)
        stamp = _now() if now is None else now
        with self._db() as db:
            return db.execute(
                "UPDATE account_alerts SET notice_at=NULL WHERE hash=? AND notice_at>?",
                (endpoint_hash(address), stamp - NOTICE_TTL_SECONDS),
            ).rowcount > 0

    def drop_account_device(self, digest: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM account_alerts WHERE hash=?", (digest,))

    def note_account_delivery(self, digest: str, ok: bool) -> None:
        with self._db() as db:
            if ok:
                db.execute("UPDATE account_alerts SET failures=0 WHERE hash=? AND failures<>0", (digest,))
            else:
                db.execute("UPDATE account_alerts SET failures=failures+1 WHERE hash=?", (digest,))
                db.execute("DELETE FROM account_alerts WHERE hash=? AND failures>=?", (digest, FAILURES_BEFORE_REMOVAL))

    # ---- sending a notification for an offer --------------------------------------------------------------------

    def claim_push(self, offer_id: str, now: int | None = None) -> int:
        """Reserve the one notification an offer may send.  Returns how many devices will be tried."""
        stamp = _now() if now is None else now
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT push_state,stopped_at,ends_at FROM offers WHERE id=?", (offer_id,)).fetchone()
                if row is None:
                    raise OfferError(404, "Offer not found.", "offer_not_found")
                if row[1] is not None or row[2] <= stamp:
                    raise OfferError(409, "This offer is not showing any more.", "offer_not_showing")
                if row[0] != "none":
                    raise OfferError(409, "A notification was already sent for this offer.", "push_already_sent")
                db.execute(
                    "UPDATE offers SET push_state='failed', push_finished_at=? WHERE push_state='sending' AND push_started_at<?",
                    (stamp, stamp - PUSH_STALE_SECONDS),
                )
                if db.execute("SELECT 1 FROM offers WHERE push_state='sending'").fetchone() is not None:
                    raise OfferError(409, "Another notification is still being sent.", "push_in_progress")
                today = db.execute(
                    "SELECT COUNT(*) FROM offers WHERE push_state<>'none' AND push_started_at>=?", (stamp - 86400,)
                ).fetchone()[0]
                if today >= PUSH_PER_DAY:
                    raise OfferError(429, f"At most {PUSH_PER_DAY} notifications can be sent in 24 hours.", "push_daily_limit")
                target = int(db.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0])
                if target == 0:
                    raise OfferError(409, "No customer has turned on offer alerts yet.", "no_subscribers")
                db.execute(
                    "UPDATE offers SET push_state='sending', push_started_at=?, push_target=? WHERE id=?",
                    (stamp, target, offer_id),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return target

    def finish_push(self, offer_id: str, sent: int, gone: int, failed: int, state: str = "done", now: int | None = None) -> None:
        with self._db() as db:
            db.execute(
                "UPDATE offers SET push_state=?, push_sent=?, push_gone=?, push_failed=?, push_finished_at=? WHERE id=?",
                (state, sent, gone, failed, _now() if now is None else now, offer_id),
            )
