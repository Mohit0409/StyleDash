"""Rig for the admin browser check. TEST DATA ONLY (temporary folder). Prints `READY {json}` and runs until stdin closes.

    python dealer_rig.py        (the admin server only accepts Host 127.0.0.1:8081, so that port must be free)
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for folder in (ROOT, ROOT / "scripts"):
    sys.path.insert(0, str(folder))

import pyotp  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from server.tests import test_dealer_http as base  # noqa: E402
from scripts.styledash_admin import AdminStore  # noqa: E402
from scripts.styledash_security import SecurityStore  # noqa: E402
from scripts.styledash_shops import ShopWorkflow  # noqa: E402


def main() -> None:
    folder = Path(tempfile.mkdtemp(prefix="dealer-rig-"))
    data = folder / "data"
    data.mkdir()
    database = data / "styledash.db"
    key = Fernet.generate_key().decode()
    security = SecurityStore(database, key)
    secret = pyotp.random_base32()
    AdminStore(database, key).create_admin("local-owner", "long administrator password 123", secret, ["ABCDEF123456"])
    db = sqlite3.connect(database)
    admin_id = db.execute("SELECT id FROM admin_users WHERE username='local-owner'").fetchone()[0]
    for user_id, email in (("user-a", "a@example.test"), ("user-b", "b@example.test")):
        db.execute("INSERT INTO users(id,email,password_hash,name,phone,role,is_active,email_verified,created_at,updated_at,password_changed_at)"
                   " VALUES(?,?,?,?,?,'customer',1,1,'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')",
                   (user_id, email, "x", "Owner " + user_id, "+919876543210"))
    db.commit(); db.close()
    shops = ShopWorkflow(database)
    holder = type("H", (), {})()
    holder.shops, holder.admin_id = shops, admin_id
    publish = base.DealerHttpTests.publish
    a, _ = publish(holder, "user-a", "Time Shop", "Casio Watch One", "Casio")
    publish(holder, "user-a", "Time Shop", "Titan Watch One", "Titan") if False else None
    b, _ = publish(holder, "user-b", "Cover Corner", "Phone Cover One", "Cover Corner")
    db = sqlite3.connect(database)
    db.execute("UPDATE vendor_applications SET phone='',email='' WHERE id=?", (b["id"],))
    db.commit(); db.close()
    os.environ["STYLEDASH_PUBLIC_ORIGIN"] = "https://styledash.test"
    os.environ["STYLEDASH_TRUST_LOOPBACK_PROXY"] = "1"
    web = folder / "web"; web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    service = base.PUBLIC.PaymentService(base.CATALOG, base.SETTINGS, data, security_store=security)
    public = base.PUBLIC.create_server("127.0.0.1", 0, web, base.CATALOG, base.SETTINGS, data, service=service)
    admin = base.ADMIN.create_admin_server("127.0.0.1", 8081, database, key, base.CATALOG, base.SETTINGS, data, ROOT / "server/admin", folder / "backups")
    for server in (public, admin):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print("READY " + json.dumps({"totpSecret": secret, "publicPort": public.server_address[1], "shopA": a["id"], "shopB": b["id"]}), flush=True)
    try:
        sys.stdin.read()
    finally:
        public.shutdown(); admin.shutdown(); shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
