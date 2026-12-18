"""Private, loopback-only StyleDash administrator identity and operations."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

import pyotp
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

try:
    from styledash_security import (PASSWORD_MAX, PASSWORD_MIN, ClosingConnection, SecurityError, clean_text, iso, normalize_email, normalize_indian_phone, token_hash, utc_now)
except ModuleNotFoundError:
    from scripts.styledash_security import (PASSWORD_MAX, PASSWORD_MIN, ClosingConnection, SecurityError, clean_text, iso, normalize_email, normalize_indian_phone, token_hash, utc_now)

try:
    from styledash_shops import ShopWorkflow
except ModuleNotFoundError:
    from scripts.styledash_shops import ShopWorkflow


ADMIN_COOKIE = "styledash_admin_session"
CHALLENGE_COOKIE = "styledash_admin_challenge"
ADMIN_ABSOLUTE_HOURS = 8
ADMIN_IDLE_MINUTES = 30
CHALLENGE_MINUTES = 5
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@+-]{2,253}$")


class AdminStore:
    def __init__(self, path: Path, encryption_key: str) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.passwords = PasswordHasher(type=Type.ID)
        try:
            self.fernet = Fernet(encryption_key.encode("ascii"))
        except Exception as exc:
            raise RuntimeError("Invalid STYLEDASH_TOTP_ENCRYPTION_KEY") from exc
        self.csrf_key = hashlib.sha256(b"styledash-local-admin-csrf\0" + encryption_key.encode("ascii")).digest()
        self._migrate()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None, factory=ClosingConnection)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _migrate(self) -> None:
        with self.connect() as db:
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError("SQLite WAL mode is unavailable")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations(
                  version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS admin_users(
                  id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
                  is_active INTEGER NOT NULL DEFAULT 1, totp_enabled INTEGER NOT NULL DEFAULT 0,
                  encrypted_totp_secret BLOB NOT NULL, last_totp_counter INTEGER,
                  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS admin_sessions(
                  id TEXT PRIMARY KEY, admin_user_id TEXT NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
                  token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
                  idle_expires_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, revoked_at TEXT
                );
                CREATE INDEX IF NOT EXISTS admin_sessions_token_idx ON admin_sessions(token_hash);
                CREATE TABLE IF NOT EXISTS admin_login_challenges(
                  id TEXT PRIMARY KEY, admin_user_id TEXT NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
                  token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS admin_login_attempts(
                  id INTEGER PRIMARY KEY AUTOINCREMENT, username_hash TEXT NOT NULL, client_key TEXT NOT NULL,
                  stage TEXT NOT NULL, succeeded INTEGER NOT NULL, attempted_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS admin_attempt_lookup_idx
                  ON admin_login_attempts(username_hash,client_key,stage,attempted_at);
                CREATE TABLE IF NOT EXISTS admin_recovery_codes(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  admin_user_id TEXT NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
                  code_hash TEXT NOT NULL UNIQUE, used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS local_admin_audit_log(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  admin_user_id TEXT REFERENCES admin_users(id), action TEXT NOT NULL,
                  target_type TEXT, target_id TEXT, result TEXT NOT NULL,
                  metadata_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
                );
                """
            )
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(2,?)",
                (iso(utc_now()),),
            )
        self._secure_files()

    def _secure_files(self) -> None:
        for candidate in (self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")):
            if candidate.exists():
                candidate.chmod(0o600)

    @staticmethod
    def normalize_username(value: Any) -> str:
        if not isinstance(value, str):
            raise SecurityError(400, "Enter a valid administrator username.", "invalid_admin_username")
        username = value.strip().casefold()
        if not USERNAME_PATTERN.fullmatch(username):
            raise SecurityError(400, "Enter a valid administrator username.", "invalid_admin_username")
        return username

    @staticmethod
    def safe_admin(row: sqlite3.Row) -> dict[str, Any]:
        return {"id": row["id"], "username": row["username"]}

    @staticmethod
    def session_cookie(raw: str) -> str:
        return f"{ADMIN_COOKIE}={raw}; Path=/; Max-Age={ADMIN_ABSOLUTE_HOURS * 3600}; HttpOnly; SameSite=Strict"

    @staticmethod
    def challenge_cookie(raw: str) -> str:
        return f"{CHALLENGE_COOKIE}={raw}; Path=/; Max-Age={CHALLENGE_MINUTES * 60}; HttpOnly; SameSite=Strict"

    @staticmethod
    def clear_cookie(name: str) -> str:
        return f"{name}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"

    def csrf_token(self, raw_session: str) -> str:
        return hmac.new(self.csrf_key, raw_session.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_csrf(self, raw_session: str | None, supplied: str | None) -> None:
        if not raw_session or not supplied or not hmac.compare_digest(self.csrf_token(raw_session), supplied):
            raise SecurityError(403, "Administrator CSRF verification failed.", "admin_csrf_failed")

    def _audit(
        self, db: sqlite3.Connection, admin_id: str | None, action: str,
        target_type: str | None, target_id: str | None, result: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        db.execute(
            "INSERT INTO local_admin_audit_log(admin_user_id,action,target_type,target_id,result,metadata_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (admin_id, action, target_type, target_id, result, json.dumps(metadata or {}, separators=(",", ":")), iso(utc_now())),
        )

    def create_admin(self, username: str, password: str, secret: str, recovery_codes: list[str]) -> dict[str, Any]:
        normalized = self.normalize_username(username)
        if not 12 <= len(password) <= 256:
            raise SecurityError(400, "Administrator password must be 12–256 characters.", "weak_password")
        admin_id = "adm_" + secrets.token_hex(12)
        now = iso(utc_now())
        with self.connect() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO admin_users(id,username,password_hash,totp_enabled,encrypted_totp_secret,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                    (admin_id, normalized, self.passwords.hash(password), 1, self.fernet.encrypt(secret.encode("ascii")), now, now),
                )
                db.executemany(
                    "INSERT INTO admin_recovery_codes(admin_user_id,code_hash) VALUES(?,?)",
                    [(admin_id, token_hash(code.upper())) for code in recovery_codes],
                )
                self._audit(db, admin_id, "admin_created", "admin_user", admin_id, "success")
                row = db.execute("SELECT * FROM admin_users WHERE id=?", (admin_id,)).fetchone()
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                raise SecurityError(409, "That administrator username already exists.", "admin_exists") from None
        self._secure_files()
        return self.safe_admin(row)

    def begin_login(self, payload: dict[str, Any], client_key: str) -> str:
        try:
            username = self.normalize_username(payload.get("username"))
        except SecurityError:
            username = "invalid"
        password = payload.get("password")
        account_hash = token_hash(username)
        cutoff = iso(utc_now() - timedelta(minutes=15))
        with self.connect() as db:
            failures = db.execute(
                "SELECT COUNT(*) FROM admin_login_attempts WHERE succeeded=0 AND stage='password' AND attempted_at>=? AND (username_hash=? OR client_key=?)",
                (cutoff, account_hash, client_key),
            ).fetchone()[0]
            if failures >= 6:
                raise SecurityError(429, "Too many administrator login attempts.", "admin_login_rate_limited")
            admin = db.execute("SELECT * FROM admin_users WHERE username=?", (username,)).fetchone()
            valid = False
            if admin is not None and admin["is_active"] and isinstance(password, str) and len(password) <= 256:
                try:
                    valid = self.passwords.verify(admin["password_hash"], password)
                except (VerifyMismatchError, InvalidHashError):
                    valid = False
            db.execute(
                "INSERT INTO admin_login_attempts(username_hash,client_key,stage,succeeded,attempted_at) VALUES(?,?,?,?,?)",
                (account_hash, client_key, "password", int(valid), iso(utc_now())),
            )
            if not valid:
                self._audit(db, admin["id"] if admin else None, "admin_login_password", "admin_user", admin["id"] if admin else None, "failed")
                raise SecurityError(401, "Invalid administrator credentials.", "invalid_admin_credentials")
            raw = secrets.token_urlsafe(48)
            now = utc_now()
            db.execute("UPDATE admin_login_challenges SET used_at=? WHERE admin_user_id=? AND used_at IS NULL", (iso(now), admin["id"]))
            db.execute(
                "INSERT INTO admin_login_challenges(id,admin_user_id,token_hash,created_at,expires_at) VALUES(?,?,?,?,?)",
                (secrets.token_hex(16), admin["id"], token_hash(raw), iso(now), iso(now + timedelta(minutes=CHALLENGE_MINUTES))),
            )
            self._audit(db, admin["id"], "admin_login_password", "admin_user", admin["id"], "success")
        return raw

    def verify_totp(self, raw_challenge: str | None, code: Any, client_key: str) -> tuple[dict[str, Any], str, str]:
        if not raw_challenge or not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}|[A-Fa-f0-9]{12}", code):
            raise SecurityError(401, "Invalid administrator verification code.", "invalid_admin_totp")
        now = utc_now()
        with self.connect() as db:
            row = db.execute(
                "SELECT c.*,a.username,a.is_active,a.encrypted_totp_secret,a.last_totp_counter FROM admin_login_challenges c JOIN admin_users a ON a.id=c.admin_user_id WHERE c.token_hash=?",
                (token_hash(raw_challenge),),
            ).fetchone()
            if row is None or row["used_at"] or not row["is_active"] or iso(now) >= row["expires_at"]:
                raise SecurityError(401, "Administrator challenge expired.", "admin_challenge_expired")
            cutoff = iso(now - timedelta(minutes=10))
            failures = db.execute(
                "SELECT COUNT(*) FROM admin_login_attempts WHERE succeeded=0 AND stage='totp' AND attempted_at>=? AND (username_hash=? OR client_key=?)",
                (cutoff, token_hash(row["username"]), client_key),
            ).fetchone()[0]
            if failures >= 8:
                raise SecurityError(429, "Too many administrator verification attempts.", "admin_totp_rate_limited")
            verified = False
            counter = None
            recovery_id = None
            if code.isdigit():
                try:
                    secret = self.fernet.decrypt(row["encrypted_totp_secret"]).decode("ascii")
                except InvalidToken:
                    raise SecurityError(500, "Administrator verification is unavailable.", "admin_totp_unavailable") from None
                totp = pyotp.TOTP(secret)
                current = int(now.timestamp()) // totp.interval
                for candidate in range(current - 1, current + 2):
                    if totp.verify(code, for_time=candidate * totp.interval, valid_window=0):
                        counter = candidate
                        verified = row["last_totp_counter"] is None or candidate > row["last_totp_counter"]
                        break
            else:
                recovery = db.execute(
                    "SELECT id FROM admin_recovery_codes WHERE admin_user_id=? AND code_hash=? AND used_at IS NULL",
                    (row["admin_user_id"], token_hash(code.upper())),
                ).fetchone()
                if recovery:
                    verified = True
                    recovery_id = recovery["id"]
            db.execute(
                "INSERT INTO admin_login_attempts(username_hash,client_key,stage,succeeded,attempted_at) VALUES(?,?,?,?,?)",
                (token_hash(row["username"]), client_key, "totp", int(verified), iso(now)),
            )
            if not verified:
                self._audit(db, row["admin_user_id"], "admin_totp", "admin_user", row["admin_user_id"], "failed")
                raise SecurityError(401, "Invalid administrator verification code.", "invalid_admin_totp")
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE admin_login_challenges SET used_at=? WHERE id=?", (iso(now), row["id"]))
            if counter is not None:
                db.execute("UPDATE admin_users SET last_totp_counter=? WHERE id=?", (counter, row["admin_user_id"]))
            if recovery_id is not None:
                db.execute("UPDATE admin_recovery_codes SET used_at=? WHERE id=?", (iso(now), recovery_id))
            raw = secrets.token_urlsafe(48)
            session_id = secrets.token_hex(16)
            db.execute(
                "INSERT INTO admin_sessions(id,admin_user_id,token_hash,created_at,expires_at,idle_expires_at,last_seen_at) VALUES(?,?,?,?,?,?,?)",
                (session_id, row["admin_user_id"], token_hash(raw), iso(now), iso(now + timedelta(hours=ADMIN_ABSOLUTE_HOURS)), iso(now + timedelta(minutes=ADMIN_IDLE_MINUTES)), iso(now)),
            )
            self._audit(db, row["admin_user_id"], "admin_login", "admin_session", session_id, "success")
            db.commit()
        return {"id": row["admin_user_id"], "username": row["username"]}, raw, self.csrf_token(raw)

    def authenticate(self, raw_session: str | None) -> tuple[dict[str, Any], sqlite3.Row]:
        if not raw_session:
            raise SecurityError(401, "Administrator authentication required.", "admin_authentication_required")
        now = utc_now()
        with self.connect() as db:
            row = db.execute(
                "SELECT s.*,a.username,a.is_active FROM admin_sessions s JOIN admin_users a ON a.id=s.admin_user_id WHERE s.token_hash=?",
                (token_hash(raw_session),),
            ).fetchone()
            if row is None or row["revoked_at"] or not row["is_active"]:
                raise SecurityError(401, "Administrator authentication required.", "admin_authentication_required")
            if iso(now) >= row["expires_at"] or iso(now) >= row["idle_expires_at"]:
                db.execute("UPDATE admin_sessions SET revoked_at=? WHERE id=?", (iso(now), row["id"]))
                raise SecurityError(401, "Administrator session expired.", "admin_session_expired")
            db.execute(
                "UPDATE admin_sessions SET last_seen_at=?,idle_expires_at=? WHERE id=?",
                (iso(now), iso(now + timedelta(minutes=ADMIN_IDLE_MINUTES)), row["id"]),
            )
        return {"id": row["admin_user_id"], "username": row["username"]}, row

    def logout(self, raw_session: str | None) -> None:
        if raw_session:
            with self.connect() as db:
                row = db.execute("SELECT id,admin_user_id FROM admin_sessions WHERE token_hash=?", (token_hash(raw_session),)).fetchone()
                if row:
                    db.execute("UPDATE admin_sessions SET revoked_at=? WHERE id=?", (iso(utc_now()), row["id"]))
                    self._audit(db, row["admin_user_id"], "admin_logout", "admin_session", row["id"], "success")

    def customers(self, query: str = "") -> list[dict[str, Any]]:
        pattern = f"%{query.strip().casefold()[:100]}%"
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,email,name,phone,is_active,created_at FROM users "
                "WHERE lower(COALESCE(email,'')) LIKE ? OR lower(name) LIKE ? OR COALESCE(phone,'') LIKE ? "
                "ORDER BY created_at DESC,id DESC",
                (pattern, pattern, pattern),
            ).fetchall()
        return [{key: row[key] for key in row.keys()} for row in rows]

    def customers_page(
        self, query: str = "", page: int = 1, page_size: int = 50, status: str = "all"
    ) -> dict[str, Any]:
        """Page the entire customer directory; never silently truncate at 200."""
        if (
            isinstance(page, bool) or not isinstance(page, int) or page < 1
            or isinstance(page_size, bool) or page_size not in (25, 50, 100)
            or status not in ("all", "active", "disabled")
        ):
            raise SecurityError(
                400, "Invalid customer page, page size or status.",
                "invalid_customer_pagination",
            )
        search = query.strip().casefold()[:100]
        pattern = f"%{search}%"
        predicate = (
            "(lower(COALESCE(email,'')) LIKE ? OR lower(name) LIKE ? "
            "OR COALESCE(phone,'') LIKE ?)"
        )
        args: list[Any] = [pattern, pattern, pattern]
        if status != "all":
            predicate += " AND is_active=?"
            args.append(1 if status == "active" else 0)
        with self.connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) FROM users WHERE {predicate}", args
            ).fetchone()[0]
            total_pages = max(1, (total + page_size - 1) // page_size)
            page = min(page, total_pages)
            rows = db.execute(
                "SELECT id,email,name,phone,is_active,created_at FROM users "
                f"WHERE {predicate} ORDER BY created_at DESC,id DESC "
                "LIMIT ? OFFSET ?",
                (*args, page_size, (page - 1) * page_size),
            ).fetchall()
        return {
            "customers": [{key: row[key] for key in row.keys()} for row in rows],
            "pagination": {
                "page": page, "pageSize": page_size, "total": total,
                "totalPages": total_pages,
            },
        }

    def create_customer_account(self, admin_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict) or set(payload) - {"name", "email", "phone", "password"}:
            raise SecurityError(400, "Invalid store-owner account details.", "invalid_customer")
        name = clean_text(payload.get("name"), "name", 2, 80)
        email_value = payload.get("email")
        email = normalize_email(email_value) if isinstance(email_value, str) and email_value.strip() else None
        phone = normalize_indian_phone(payload.get("phone"))
        password = payload.get("password")
        if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
            raise SecurityError(400, f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters.", "weak_password")
        now = iso(utc_now())
        user_id = "usr_" + secrets.token_hex(12)
        phone_identity_id = "cai_" + secrets.token_hex(12)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if email and db.execute("SELECT 1 FROM users WHERE normalized_email=?", (email,)).fetchone():
                db.rollback()
                raise SecurityError(409, "An account with this email already exists.", "email_exists")
            if db.execute("SELECT 1 FROM users WHERE normalized_phone=?", (phone,)).fetchone():
                db.rollback()
                raise SecurityError(409, "An account with this mobile number already exists.", "phone_exists")
            if db.execute(
                "SELECT 1 FROM customer_auth_identities WHERE provider='phone' AND verified_phone=?",
                (phone,),
            ).fetchone():
                db.rollback()
                raise SecurityError(409, "An account with this mobile number already exists.", "phone_exists")
            db.execute(
                "INSERT INTO users(id,email,normalized_email,password_hash,name,phone,normalized_phone,role,is_active,created_at,updated_at,password_changed_at) "
                "VALUES(?,?,?,?,?,?,?,'customer',1,?,?,?)",
                (user_id, email, email, self.passwords.hash(password), name, phone, phone, now, now, now),
            )
            db.execute(
                "INSERT INTO customer_auth_identities(id,user_id,provider,provider_subject,verified_phone,created_at,last_used_at) "
                "VALUES(?,?,'phone',?,?,?,?)",
                (phone_identity_id, user_id, f"admin-pending:{user_id}", phone, now, now),
            )
            self._audit(
                db, admin_id, "customer_created", "customer", user_id, "success",
                {"source": "private_admin", "primary_sign_in": "phone_otp"},
            )
            db.commit()
            row = db.execute(
                "SELECT id,email,name,phone,is_active,created_at FROM users WHERE id=?",
                (user_id,),
            ).fetchone()
        self._secure_files()
        return {key: row[key] for key in row.keys()}

    def set_customer_password(self, admin_id: str, user_id: str, password: Any) -> dict[str, Any]:
        if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
            raise SecurityError(400, f"Password must be {PASSWORD_MIN}–{PASSWORD_MAX} characters.", "weak_password")
        now = iso(utc_now())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT id,role FROM users WHERE id=?", (user_id,)).fetchone()
            if user is None or user["role"] != "customer":
                db.rollback()
                raise SecurityError(404, "Customer not found.", "customer_not_found")
            db.execute(
                "UPDATE users SET password_hash=?,password_changed_at=?,updated_at=? WHERE id=?",
                (self.passwords.hash(password), now, now, user_id),
            )
            db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, user_id))
            self._audit(db, admin_id, "customer_password_reset", "customer", user_id, "success", {"source": "private_admin"})
            db.commit()
        return {"id": user_id, "passwordUpdated": True}

    def set_customer_active(self, admin_id: str, user_id: str, active: bool) -> dict[str, Any]:
        now = iso(utc_now())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE users SET is_active=?,updated_at=? WHERE id=?", (int(active), now, user_id)).rowcount
            if not changed:
                db.rollback()
                raise SecurityError(404, "Customer not found.", "customer_not_found")
            if not active:
                db.execute("UPDATE sessions SET revoked_at=? WHERE user_id=?", (now, user_id))
            self._audit(db, admin_id, "customer_enabled" if active else "customer_disabled", "customer", user_id, "success")
            db.commit()
        return {"id": user_id, "active": active}

    def vendor_applications(self, admin_id: str) -> list[dict[str, Any]]:
        return ShopWorkflow(self.path).admin_list_applications(admin_id)

    def review_vendor(
        self,
        admin_id: str,
        application_id: str,
        status: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Compatibility adapter for older private-admin callers.

        New HTTP handlers use ShopWorkflow directly with explicit uppercase
        transitions. The legacy approve action advances SUBMITTED through
        UNDER_REVIEW before approval, preserving the enforced state machine.
        """
        if status not in ("approved", "rejected"):
            raise SecurityError(400, "Invalid vendor decision.", "invalid_vendor_status")
        shops = ShopWorkflow(self.path)
        application = next(
            (
                item
                for item in shops.admin_list_applications(admin_id)
                if item["id"] == application_id
            ),
            None,
        )
        if application is None:
            raise SecurityError(404, "Shop application not found.", "vendor_application_not_found")
        if application["status"] == "SUBMITTED":
            shops.admin_transition_application(
                admin_id, application_id, "UNDER_REVIEW"
            )
        result = shops.admin_transition_application(
            admin_id, application_id, status.upper(), reason
        )
        self.record_action(
            admin_id,
            f"vendor_{status}",
            "vendor_application",
            application_id,
            "success",
        )
        return {
            "id": result["id"],
            "status": status,
            "updatedAt": result["updatedAt"],
        }

    def audit(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,admin_user_id,action,target_type,target_id,result,metadata_json,created_at FROM local_admin_audit_log ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
            try:
                from manual_order_accounts import merge_link_audit
            except ModuleNotFoundError:
                from scripts.manual_order_accounts import merge_link_audit
            return merge_link_audit(db, rows, limit)

    def record_action(
        self, admin_id: str, action: str, target_type: str, target_id: str, result: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self.connect() as db:
            self._audit(db, admin_id, action, target_type, target_id, result, metadata)


    # Private expense ledger; bills and audit records share the expense transaction.
    BUDGET_PARTNERS = {"mohit": "Mohit Jangde", "swapnil": "Swapnil Vyas"}
    BUDGET_CATEGORIES = ("Inventory", "Packaging", "Courier & delivery", "Advertising", "Website & software", "Equipment", "Travel", "Office & operations", "Other")
    BUDGET_BILL_MAX = 5 * 1024 * 1024

    def _budget_schema(self, db):
        db.execute("""CREATE TABLE IF NOT EXISTS admin_partner_expenses (
            id TEXT PRIMARY KEY, partner TEXT NOT NULL CHECK(partner IN ('mohit','swapnil')),
            expense_date TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL,
            amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
            bill BLOB, bill_type TEXT, request_digest TEXT NOT NULL,
            recorded_by TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS admin_partner_expenses_date ON admin_partner_expenses(expense_date, id)")

    def budget_list(self, month=""):
        import re
        from datetime import date
        if month:
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
                    raise ValueError()
                date.fromisoformat(month + "-01")
            except (ValueError, TypeError):
                raise SecurityError(400, "Choose a valid month.", "invalid_budget_month") from None
        where, args = (" WHERE substr(expense_date,1,7)=?", (month,)) if month else ("", ())
        with self.connect() as db:
            self._budget_schema(db)
            db.execute("BEGIN")
            totals = {key: 0 for key in self.BUDGET_PARTNERS}
            count = 0
            for row in db.execute("SELECT partner, SUM(amount_paise) AS amount, COUNT(*) AS count FROM admin_partner_expenses" + where + " GROUP BY partner", args):
                totals[row["partner"]] = row["amount"]
                count += row["count"]
            rows = db.execute("SELECT id, partner, expense_date, category, description, amount_paise, bill_type, recorded_by, created_at, request_digest AS revision FROM admin_partner_expenses" + where + " ORDER BY expense_date DESC, created_at DESC, id DESC LIMIT 500", args).fetchall()
            db.commit()
        return {"partners": self.BUDGET_PARTNERS, "categories": list(self.BUDGET_CATEGORIES),
                "totalPaise": sum(totals.values()), "partnerTotals": totals, "count": count,
                "expenses": [dict(row) for row in rows]}

    def _budget_values(self, payload):
        import base64
        import binascii
        import re
        from datetime import date, datetime, timedelta, timezone
        def invalid(message):
            return SecurityError(400, message, "invalid_budget_expense")
        partner, category = payload.get("partner"), payload.get("category")
        if not isinstance(partner, str) or partner not in self.BUDGET_PARTNERS:
            raise invalid("Select the paying partner.")
        if not isinstance(category, str) or category not in self.BUDGET_CATEGORIES:
            raise invalid("Select an expense category.")
        raw_date = payload.get("date")
        try:
            if not isinstance(raw_date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date):
                raise ValueError()
            expense_date = date.fromisoformat(raw_date)
            if expense_date > datetime.now(timezone(timedelta(hours=5, minutes=30))).date():
                raise ValueError()
        except ValueError:
            raise invalid("Enter a valid expense date, not in the future.") from None
        raw_amount = payload.get("amount")
        if not isinstance(raw_amount, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", raw_amount):
            raise invalid("Enter a valid INR amount, with at most two decimal places.")
        whole, _, fraction = raw_amount.partition(".")
        paise = int(whole) * 100 + int(fraction.ljust(2, "0"))
        if paise <= 0:
            raise invalid("Amount must be greater than zero.")
        description = payload.get("description")
        if not isinstance(description, str) or not 1 <= len(description.strip()) <= 500:
            raise invalid("Enter an expense description (1-500 characters).")
        description = description.strip()
        bill, bill_type = None, None
        encoded = payload.get("bill")
        if encoded is not None:
            if not isinstance(encoded, str) or len(encoded) > ((self.BUDGET_BILL_MAX + 2)//3)*4:
                raise SecurityError(413, "Bill must be at most 5 MB.", "budget_bill_too_large")
            try:
                bill = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise invalid("Invalid bill attachment.") from None
            if len(bill) > self.BUDGET_BILL_MAX:
                raise SecurityError(413, "Bill must be at most 5 MB.", "budget_bill_too_large")
            if bill.startswith(b"%PDF-"):
                bill_type = "pdf"
            elif bill.startswith(b"\x89PNG\r\n\x1a\n"):
                bill_type = "png"
            elif bill.startswith(b"\xff\xd8\xff"):
                bill_type = "jpg"
            else:
                raise invalid("Upload a PDF, PNG or JPEG bill.")
        return partner, raw_date, category, description, paise, bill, bill_type

    @staticmethod
    def _budget_digest(values):
        partner, raw_date, category, description, paise, bill, bill_type = values
        canonical = json.dumps([partner, raw_date, category, description, paise, bill_type, hashlib.sha256(bill or b"").hexdigest()], ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def budget_create(self, admin_id, payload):
        expense_id = payload.get("requestId")
        if not isinstance(expense_id, str) or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", expense_id):
            raise SecurityError(400, "Invalid expense request ID.", "invalid_budget_expense")
        values = self._budget_values(payload)
        partner, raw_date, category, description, paise, bill, bill_type = values
        digest = self._budget_digest(values)
        with self.connect() as db:
            self._budget_schema(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                previous = db.execute("SELECT request_digest, recorded_by FROM admin_partner_expenses WHERE id=?", (expense_id,)).fetchone()
                if previous:
                    if previous["request_digest"] != digest or previous["recorded_by"] != admin_id:
                        raise SecurityError(409, "Expense request ID is already in use.", "budget_request_conflict")
                else:
                    if db.execute("SELECT 1 FROM local_admin_audit_log WHERE action='partner_expense_deleted' AND target_type='partner_expense' AND target_id=? LIMIT 1", (expense_id,)).fetchone():
                        raise SecurityError(409, "This expense was deleted. Start a new expense to record it again.", "budget_request_conflict")
                    db.execute("INSERT INTO admin_partner_expenses VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (expense_id, partner, raw_date, category, description, paise, bill, bill_type, digest, admin_id, iso(utc_now())))
                    self._audit(db, admin_id, "partner_expense_created", "partner_expense", expense_id, "success",
                                {"partner": partner, "amountPaise": paise, "hasBill": bill is not None})
                db.commit()
            except Exception:
                db.rollback()
                raise
        return expense_id

    @staticmethod
    def _budget_snapshot(row):
        return {"partner": row["partner"], "date": row["expense_date"],
                "category": row["category"], "description": row["description"],
                "amountPaise": row["amount_paise"],
                "bill": ({"type": row["bill_type"], "size": len(row["bill"]),
                          "sha256": hashlib.sha256(row["bill"]).hexdigest()}
                         if row["bill"] is not None else None)}

    @staticmethod
    def _budget_check_revision(row, payload):
        revision = payload.get("revision")
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
            raise SecurityError(400, "Reload the expense before changing it.", "invalid_budget_revision")
        if not row:
            raise SecurityError(404, "Expense not found.", "budget_expense_missing")
        if not hmac.compare_digest(row["request_digest"], revision):
            raise SecurityError(409, "This expense changed. Cancel and reload Budget before trying again.", "budget_expense_conflict")

    def budget_update(self, admin_id, expense_id, payload):
        values = list(self._budget_values(payload))
        remove_bill = payload.get("removeBill", False)
        if not isinstance(remove_bill, bool) or (remove_bill and payload.get("bill") is not None):
            raise SecurityError(400, "Choose either a replacement bill or remove bill.", "invalid_budget_expense")
        with self.connect() as db:
            self._budget_schema(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("SELECT * FROM admin_partner_expenses WHERE id=?", (expense_id,)).fetchone()
                self._budget_check_revision(old, payload)
                if not remove_bill and payload.get("bill") is None:
                    values[5:7] = old["bill"], old["bill_type"]
                db.execute("UPDATE admin_partner_expenses SET partner=?, expense_date=?, category=?, description=?, amount_paise=?, bill=?, bill_type=?, request_digest=? WHERE id=?",
                           (*values, self._budget_digest(values), expense_id))
                new = db.execute("SELECT * FROM admin_partner_expenses WHERE id=?", (expense_id,)).fetchone()
                before, after = self._budget_snapshot(old), self._budget_snapshot(new)
                self._audit(db, admin_id, "partner_expense_updated", "partner_expense", expense_id, "success",
                            {"old": before, "new": after,
                             "changedFields": [key for key in before if before[key] != after[key]]})
                db.commit()
            except Exception:
                db.rollback()
                raise
        return expense_id

    def budget_delete(self, admin_id, expense_id, payload):
        with self.connect() as db:
            self._budget_schema(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("SELECT * FROM admin_partner_expenses WHERE id=?", (expense_id,)).fetchone()
                self._budget_check_revision(old, payload)
                # The stored bill is a BLOB on this row, so DELETE removes it too.
                db.execute("DELETE FROM admin_partner_expenses WHERE id=?", (expense_id,))
                self._audit(db, admin_id, "partner_expense_deleted", "partner_expense", expense_id, "success",
                            {"old": self._budget_snapshot(old), "new": None})
                db.commit()
            except Exception:
                db.rollback()
                raise

    def budget_bill(self, expense_id):
        with self.connect() as db:
            self._budget_schema(db)
            row = db.execute("SELECT bill, bill_type FROM admin_partner_expenses WHERE id=?", (expense_id,)).fetchone()
        if not row or row["bill"] is None:
            raise SecurityError(404, "Bill not found.", "budget_bill_missing")
        return row["bill"], row["bill_type"]

    def integrity(self) -> dict[str, Any]:
        with self.connect() as db:
            check = db.execute("PRAGMA integrity_check").fetchone()[0]
            migration = db.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]
        return {"database": check, "migrationVersion": migration}
