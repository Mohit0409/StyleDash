#!/usr/bin/env python3
"""Builds the candidate files of V4Y-WATCHIDS-20261222 from the pinned live files in base/. Offline, deterministic.

    python -I -B make_candidate.py OUTDIR

Files that equal the commit's own version are read from COMMIT; files whose live version differs from the repository
(public styledash_shops.py; admin serve.py and admin.js after the 21 Dec round-2 release) get the SAME edits applied
to the live bytes. The admin copy of styledash_shops.py is built both ways and must be identical (proves the edits).
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = HERE / "base"
COMMIT = "638e9f6"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stop(message: str) -> None:
    sys.exit(f"STOP: {message}")


def show(path: str) -> bytes:
    return subprocess.run(["git", "show", f"{COMMIT}:{path}"], cwd=REPO, check=True, capture_output=True).stdout


def added_lines(old: bytes, new: bytes) -> list[str]:
    import difflib
    diff = difflib.unified_diff(old.decode("utf-8").splitlines(), new.decode("utf-8").splitlines(), lineterm="", n=0)
    return [line[1:] for line in diff if line.startswith("+") and not line.startswith("+++")]


def pinned(name: str, digest: str) -> bytes:
    data = (BASE / name).read_bytes()
    if sha(data) != digest:
        stop(f"base/{name} is not the pinned live file")
    return data


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        stop(f"edit '{label}': anchor found {text.count(old)} times")
    return text.replace(old, new)


def uniform_text(data: bytes, label: str) -> tuple[str, str]:
    """Text with LF only, and the line ending to restore. Refuses mixed endings."""
    crlf, lf = data.count(b"\r\n"), data.count(b"\n") - data.count(b"\r\n")
    if crlf and lf:
        stop(f"{label} has mixed line endings")
    return data.decode("utf-8").replace("\r\n", "\n"), "\r\n" if crlf else "\n"


# ---- the shared edits to styledash_shops.py (identical text for the admin and the public copy) -------------------
VALIDATORS = '''

def normalize_gtin(value: Any) -> str | None:
    """Barcode (GTIN-8/12/13/14) as digits, or None when blank.

    Raises ValueError for anything that is not digits of a valid length with a
    correct GS1 check digit; a wrong barcode must never reach Google.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Barcode must be text.")
    text = value.strip()
    if not text:
        return None
    if not text.isascii() or not text.isdigit() or len(text) not in (8, 12, 13, 14):
        raise ValueError("Barcode must be 8, 12, 13 or 14 digits.")
    if not text.strip("0"):
        raise ValueError("Barcode cannot be all zeros.")
    body, check = text[:-1], int(text[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    if (10 - total % 10) % 10 != check:
        raise ValueError("Barcode check digit is wrong.")
    return text


_MPN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,69}")
# Words typed because a form wanted a value; never a model number.  Keep in step with seo_catalog.
_MPN_PLACEHOLDERS = frozenset({
    "na", "n a", "n/a", "none", "null", "nil", "default", "unknown", "unspecified", "not specified",
    "not available", "tbd", "test", "sample", "model", "code",
})


def normalize_mpn(value: Any) -> str | None:
    """Manufacturer part number as typed (trimmed), or None when blank."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Model number must be text.")
    text = " ".join(value.split())
    if not text:
        return None
    if not _MPN_RE.fullmatch(text):
        raise ValueError("Model number may use letters, digits, space, - . / _ (up to 70 characters).")
    if text.casefold() in _MPN_PLACEHOLDERS or not text.strip(" 0./_-"):
        raise ValueError("Model number looks like a placeholder; leave it blank if the box has none.")
    return text
'''
MIGRATION = '''    @staticmethod
    def _migrate_product_identifiers(db: sqlite3.Connection) -> None:
        """Optional barcode (gtin) and manufacturer part number (mpn); existing products stay blank.

        Reversible: both columns are nullable and unused by older code
        (SQLite 3.35+: ALTER TABLE shop_product_submissions DROP COLUMN gtin / mpn).
        """
        now = iso(utc_now())
        db.execute("BEGIN IMMEDIATE")
        try:
            columns = {row["name"] for row in db.execute(
                "PRAGMA table_info(shop_product_submissions)"
            ).fetchall()}
            if "gtin" not in columns:
                db.execute("ALTER TABLE shop_product_submissions ADD COLUMN gtin TEXT")
            if "mpn" not in columns:
                db.execute("ALTER TABLE shop_product_submissions ADD COLUMN mpn TEXT")
            if db.execute(
                "SELECT 1 FROM shop_schema_migrations WHERE version=13"
            ).fetchone() is None:
                db.execute(
                    "INSERT INTO shop_schema_migrations(version,applied_at) VALUES(13,?)",
                    (now,),
                )
            db.commit()
        except Exception:
            db.rollback()
            raise

'''
HELPER = '''    @staticmethod
    def _identifier_fields(row: sqlite3.Row, *, admin: bool) -> dict[str, Any]:
        """gtin/mpn for a product DTO. Public output omits blanks (never an empty string)."""
        keys = row.keys()
        out: dict[str, Any] = {}
        for name in ("gtin", "mpn"):
            value = row[name] if name in keys else None
            value = value.strip() if isinstance(value, str) else None
            if value:
                out[name] = value
            elif admin:
                out[name] = None
        return out

'''
SETTER = '''    def admin_set_product_identifiers(
        self, admin_id: str, product_id: str, gtin: Any, mpn: Any
    ) -> dict[str, Any]:
        """Admin-only barcode and model number. Blank clears the value; invalid input is rejected."""
        try:
            new_gtin = normalize_gtin(gtin)
            new_mpn = normalize_mpn(mpn)
        except ValueError as error:
            raise SecurityError(400, str(error), "invalid_product_identifier") from error
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_admin(db, admin_id)
            current = db.execute(
                "SELECT * FROM shop_product_submissions WHERE id=?", (product_id,)
            ).fetchone()
            if current is None:
                raise SecurityError(404, "Product not found.", "product_not_found")
            if db.execute("SELECT 1 FROM admin_removed_shop_products WHERE product_id=?", (product_id,)).fetchone():
                raise SecurityError(409, "Removed product cannot be modified.", "product_removed")
            old = self._identifier_fields(current, admin=True)
            if old.get("gtin") != new_gtin or old.get("mpn") != new_mpn:
                db.execute(
                    "UPDATE shop_product_submissions SET gtin=?,mpn=?,updated_at=? WHERE id=?",
                    (new_gtin, new_mpn, iso(utc_now()), product_id),
                )
                self._audit_if_available(
                    db, admin_id, "shop_product_identifiers_updated", "shop_product",
                    product_id,
                    {"previousGtin": old.get("gtin"), "newGtin": new_gtin,
                     "previousMpn": old.get("mpn"), "newMpn": new_mpn},
                )
            db.commit()
            row = db.execute(
                "SELECT * FROM shop_product_submissions WHERE id=?", (product_id,)
            ).fetchone()
        return self._serialize_product(row, admin=True)

'''


def patch_shops(data: bytes, label: str) -> bytes:
    s, eol = uniform_text(data, label)
    a = 'def _row_customer_price_paise(row: sqlite3.Row) -> int:\n    return _customer_price_paise(row["price_paise"], _row_commission_override(row))\n'
    s = once(s, a, a + VALIDATORS, "validators")
    s = once(s, "            self._migrate_shop_gst(db)\n", "            self._migrate_shop_gst(db)\n            self._migrate_product_identifiers(db)\n", "migration call")
    s = once(s, "    @staticmethod\n    def _application_payload(", MIGRATION + "    @staticmethod\n    def _application_payload(", "migration")
    pub = '            "outsideNeemuchDeliveryAvailable": outside_neemuch_delivery,\n            "vendorId": row["application_id"],'
    s = once(s, pub, '            "outsideNeemuchDeliveryAvailable": outside_neemuch_delivery,\n            **ShopWorkflow._identifier_fields(row, admin=False),\n            "vendorId": row["application_id"],', "public fields")
    adm = ('            "exchangeAvailable": bool(row["exchange_available"]) if "exchange_available" in row.keys() else False,\n'
           '            "outsideNeemuchDeliveryEnabled": outside_neemuch_delivery,\n            "status": row["status"],')
    s = once(s, adm, adm.replace('            "status"', '            **ShopWorkflow._identifier_fields(row, admin=True),\n            "status"'), "admin fields")
    s = once(s, "    @staticmethod\n    def _serialize_product(", HELPER + "    @staticmethod\n    def _serialize_product(", "helper")
    s = once(s, "    def published_product_ids(self) -> set[str]:", SETTER + "    def published_product_ids(self) -> set[str]:", "setter")
    return s.replace("\n", eol).encode("utf-8")


ENDPOINT = '''            identifiers_match = re.fullmatch(r"/api/admin/shop-products/([^/]+)/identifiers", path)
            if identifiers_match:
                if not isinstance(payload, dict) or set(payload) != {"gtin", "mpn"}:
                    raise SecurityError(
                        400, "Supply only gtin and mpn (text or null).",
                        "invalid_product_identifier",
                    )
                product_id = unquote(identifiers_match.group(1))
                result = self._shops().admin_set_product_identifiers(
                    admin["id"], product_id, payload["gtin"], payload["mpn"]
                )
                self._json(200, {"success": True, "product": result}); return
'''


def patch_admin_serve(data: bytes) -> bytes:
    """Byte-level insertion (the file has a few CRLF lines, so no newline conversion)."""
    anchor = b'            if path == "/api/admin/shop-products/bulk-features":'
    if data.count(anchor) != 1:
        stop("admin serve.py: bulk-features anchor not unique")
    i = data.index(anchor)
    if data[i - 2:i] == b"\r\n":
        stop("admin serve.py: anchor line has CRLF")
    return data[:i] + ENDPOINT.encode("utf-8") + data[i:]


JS_FUNCTION = ''' async function editProductIdentifiers(button){
  const item=currentShopProducts.find(product=>product.id===button.dataset.id);
  if(!item)throw new Error('Product not found. Refresh and try again.');
  const values=await formDialog('Barcode and model number — never guess',[
    {name:'gtin',label:'Barcode (GTIN) from the box',type:'text',value:item.gtin||'',help:'8, 12, 13 or 14 digits with a correct check digit. Leave blank if the box has none.'},
    {name:'mpn',label:'Model number (MPN)',type:'text',value:item.mpn||'',help:'Exactly as printed on the product or box. Leave blank if unsure; blank values are not sent to Google.'},
  ],'Save barcode and model');if(!values)return;
  await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}/identifiers`,{method:'PATCH',body:JSON.stringify({gtin:(values.gtin||'').trim()||null,mpn:(values.mpn||'').trim()||null})});
  status(`Barcode and model saved for ${item.name}.`);
 }
'''


def patch_admin_js(data: bytes) -> bytes:
    s, eol = uniform_text(data, "admin.js")
    s = once(s, "async function editStoreProduct(button){", JS_FUNCTION + "async function editStoreProduct(button){", "dialog function")
    d = "    if(action==='edit-product-commission') await editProductCommission(button);\n"
    s = once(s, d, d + "    if(action==='edit-product-identifiers') await editProductIdentifiers(button);\n", "dispatch")
    b = '<button data-action="edit-product-commission" data-id="${escapeText(item.id)}">Set commission</button>'
    s = once(s, b, b + '<button class="secondary" data-action="edit-product-identifiers" data-id="${escapeText(item.id)}">Barcode / model</button>', "button")
    c = "${gstBadge(item.gst)}${item.tryAtHomeEnabled===true"
    s = once(s, c, "${gstBadge(item.gst)}${item.gtin||item.mpn?'<p class=\"muted\">'+(item.mpn?'Model '+escapeText(item.mpn):'')+(item.gtin&&item.mpn?' | ':'')+(item.gtin?'Barcode '+escapeText(item.gtin):'')+'</p>':''}${item.tryAtHomeEnabled===true", "card line")
    return s.replace("\n", eol).encode("utf-8")


def patch_admin_index(data: bytes) -> bytes:
    s, eol = uniform_text(data, "index.html")
    s = once(s, '<script src="/admin.js?v=admin-orders-20261219-r3" defer>', '<script src="/admin.js?v=watch-ids-20261222-r1" defer>', "admin.js version")
    return s.replace("\n", eol).encode("utf-8")


def build() -> dict[str, bytes]:
    rows = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in (BASE / "live-manifest.sha256").read_text().splitlines()}
    out: dict[str, bytes] = {}
    out["server/serve.py"] = show("scripts/termux-spa-server.py")
    out["server/seo_catalog.py"] = show("scripts/seo_catalog.py")
    out["server/watch_seo_titles.json"] = show("scripts/watch_seo_titles.json")
    out["admin/styledash_shops.py"] = show("scripts/styledash_shops.py")
    out["server/styledash_shops.py"] = patch_shops(pinned("server-styledash_shops.py", rows["server/styledash_shops.py"]), "server shops")
    out["admin/serve.py"] = patch_admin_serve(pinned("admin-serve.py", rows["admin/serve.py"]))
    out["admin/admin/admin.js"] = patch_admin_js(pinned("admin-admin.js", rows["admin/admin/admin.js"]))
    out["admin/admin/index.html"] = patch_admin_index(pinned("admin-index.html", rows["admin/admin/index.html"]))
    # proofs: the edit functions reproduce the committed files exactly
    if patch_shops(pinned("admin-styledash_shops.py", rows["admin/styledash_shops.py"]), "admin shops") != out["admin/styledash_shops.py"]:
        stop("the shops edits do not reproduce the committed admin copy")
    for server, repo_path in (("admin/serve.py", "scripts/termux-admin-server.py"), ("admin/admin/admin.js", "server/admin/admin.js")):
        before = subprocess.run(["git", "show", f"e2593e3:{repo_path}"], cwd=REPO, check=True, capture_output=True).stdout
        live = (BASE / {"admin/serve.py": "admin-serve.py", "admin/admin/admin.js": "admin-admin.js"}[server]).read_bytes()
        if added_lines(before, show(repo_path)) != added_lines(live, out[server]):
            stop(f"{server}: the lines added on top of the live file differ from the committed change")
    for server, data in out.items():
        if server in rows and sha(data) == rows[server]:
            stop(f"{server} is unchanged")
        if any(byte < 32 and byte not in (9, 10, 13) for byte in data):
            stop(f"{server} contains a control byte")
    return out


if __name__ == "__main__":
    files = build()
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for name, data in sorted(files.items()):
        print(sha(data), name)
        if dest:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(data)
