"""Internal team notes on outside-Neemuch delivery requests (admin service only).

Who is attending a request, and a comment thread per request, plus the list of team names the "attending" dropdown
offers. Everything lives in its own tables of the admin database: nothing is written into the order/payment state and
the public service never reads these tables, so customers cannot see any of it.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

MAX_TEAM_MEMBERS = 30
MAX_NAME_LENGTH = 40
MAX_COMMENT_LENGTH = 500
MAX_COMMENTS_PER_REQUEST = 100

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS delivery_team_members (
        position INTEGER PRIMARY KEY,
        name TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS delivery_request_attendance (
        request_id TEXT PRIMARY KEY,
        attendee TEXT NOT NULL,
        updated_by TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS delivery_request_comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id TEXT NOT NULL,
        body TEXT NOT NULL,
        author TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS delivery_request_comments_by_request
        ON delivery_request_comments (request_id, id)""",
)

# Control characters, DEL, the C1 block and the bidirectional override/isolate marks (they can make text read
# differently from what is stored). Emoji joiners and variation selectors stay allowed.
_FORBIDDEN_CODES = frozenset(
    set(range(0, 32)) | set(range(0x7F, 0xA0)) | {0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}
)


class DeliveryNotesError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _has_forbidden(text: str, allowed: str = "") -> bool:
    for char in text:
        code = ord(char)
        # Lone surrogates cannot be stored or sent back as UTF-8.
        if 0xD800 <= code <= 0xDFFF or (code in _FORBIDDEN_CODES and char not in allowed):
            return True
    return False


def clean_name(value: Any) -> str:
    if not isinstance(value, str):
        raise DeliveryNotesError(400, "A team name must be text.", "invalid_delivery_team_name")
    text = " ".join(value.split())
    if not text or len(text) > MAX_NAME_LENGTH or _has_forbidden(text):
        raise DeliveryNotesError(
            400, f"Each team name must be 1 to {MAX_NAME_LENGTH} characters.", "invalid_delivery_team_name"
        )
    return text


def clean_comment(value: Any) -> str:
    if not isinstance(value, str):
        raise DeliveryNotesError(400, "A comment must be text.", "invalid_delivery_comment")
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text or len(text) > MAX_COMMENT_LENGTH or _has_forbidden(text, allowed="\n\t"):
        raise DeliveryNotesError(
            400, f"Write a comment of 1 to {MAX_COMMENT_LENGTH} characters.", "invalid_delivery_comment"
        )
    return text


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeliveryNotesStore:
    def __init__(self, database: Path) -> None:
        self.database = Path(database)
        with self._transaction() as db:
            for statement in _SCHEMA:
                db.execute(statement)

    @contextmanager
    def _transaction(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        finally:
            db.close()

    # -------------------------------------------------------------- queries
    @staticmethod
    def _team(db: sqlite3.Connection) -> list[str]:
        return [row["name"] for row in db.execute("SELECT name FROM delivery_team_members ORDER BY position")]

    def overview(self) -> dict[str, Any]:
        """The team list and the notes of every request that has any, read in one consistent snapshot."""
        notes: dict[str, dict[str, Any]] = {}
        with self._transaction(write=False) as db:
            team = self._team(db)
            for row in db.execute("SELECT * FROM delivery_request_attendance"):
                entry = notes.setdefault(row["request_id"], empty_notes())
                entry.update(
                    attendee=row["attendee"], attendeeUpdatedBy=row["updated_by"], attendeeUpdatedAt=row["updated_at"]
                )
            for row in db.execute("SELECT * FROM delivery_request_comments ORDER BY id"):
                notes.setdefault(row["request_id"], empty_notes())["comments"].append(self._comment(row))
        return {"team": team, "notes": notes}

    @staticmethod
    def _comment(row: sqlite3.Row) -> dict[str, Any]:
        return {"id": row["id"], "body": row["body"], "author": row["author"], "createdAt": row["created_at"]}

    # ------------------------------------------------------------- mutation
    def set_team(self, names: Any, previous: Any = None) -> list[str]:
        """Replace the dropdown's name list. Requests already assigned to a removed name keep showing it."""
        if not isinstance(names, list) or len(names) > MAX_TEAM_MEMBERS:
            raise DeliveryNotesError(
                400, f"Provide up to {MAX_TEAM_MEMBERS} team names.", "invalid_delivery_team"
            )
        cleaned: list[str] = []
        seen: set[str] = set()
        for value in names:
            name = clean_name(value)
            if name.casefold() not in seen:
                seen.add(name.casefold())
                cleaned.append(name)
        with self._transaction() as db:
            # `previous` is the list the editor started from: never overwrite a change made by someone else meanwhile
            if previous is not None and previous != self._team(db):
                raise DeliveryNotesError(
                    409, "Someone else changed the team list. Check the saved names, then save again.",
                    "delivery_team_changed",
                )
            db.execute("DELETE FROM delivery_team_members")
            db.executemany(
                "INSERT INTO delivery_team_members (position, name) VALUES (?, ?)", list(enumerate(cleaned))
            )
        return cleaned

    def set_attendee(self, request_id: str, attendee: Any, admin_name: str) -> dict[str, Any]:
        """Record who is attending a request; an empty value clears it."""
        if not isinstance(attendee, str):
            raise DeliveryNotesError(400, "Choose who is attending.", "invalid_delivery_attendee")
        name = clean_name(attendee) if attendee.strip() else ""
        with self._transaction() as db:
            if not name:
                db.execute("DELETE FROM delivery_request_attendance WHERE request_id = ?", (request_id,))
                return {"attendee": "", "attendeeUpdatedBy": "", "attendeeUpdatedAt": ""}
            if name not in self._team(db):
                raise DeliveryNotesError(
                    409,
                    "That name is no longer in the team list. Refresh the page and choose again.",
                    "delivery_attendee_not_in_team",
                )
            now = _now()
            db.execute(
                "INSERT INTO delivery_request_attendance (request_id, attendee, updated_by, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(request_id) DO UPDATE SET attendee = excluded.attendee, "
                "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                (request_id, name, admin_name, now),
            )
        return {"attendee": name, "attendeeUpdatedBy": admin_name, "attendeeUpdatedAt": now}

    def add_comment(self, request_id: str, body: Any, admin_name: str) -> dict[str, Any]:
        text = clean_comment(body)
        with self._transaction() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM delivery_request_comments WHERE request_id = ?", (request_id,)
            ).fetchone()[0]
            if count >= MAX_COMMENTS_PER_REQUEST:
                raise DeliveryNotesError(
                    409,
                    f"This request already has {MAX_COMMENTS_PER_REQUEST} comments.",
                    "delivery_comment_limit",
                )
            cursor = db.execute(
                "INSERT INTO delivery_request_comments (request_id, body, author, created_at) VALUES (?, ?, ?, ?)",
                (request_id, text, admin_name, _now()),
            )
            row = db.execute(
                "SELECT * FROM delivery_request_comments WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            comment = self._comment(row)
        return comment


def empty_notes() -> dict[str, Any]:
    return {"attendee": "", "attendeeUpdatedBy": "", "attendeeUpdatedAt": "", "comments": []}
