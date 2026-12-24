#!/usr/bin/env python3
"""Derives the TRUST deploy and preflight templates from the WATCHIDS ones in base/ by exact-match edits.

    python -I -B derive_templates.py        (called by build_package.py; prints nothing)

The pinned base files are the 22 December WATCHIDS scripts, reviewed and run on the real server. Every edit must match once.
Only what is specific to this release changes: the header, the code and migration checks, the post-checks, the install of
the renamed shop page files (borrowed from the 19 December OUTPOL script) and the names.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE / "base"
PINS = {
    "WATCHIDS_DEPLOY.template.sh": "43f394864d068fc3",
    "WATCHIDS_PREFLIGHT.template.sh": "cb414a3dd4b624dc",
}


def stop(message: str) -> None:
    sys.exit(f"STOP: {message}")


def read(name: str) -> str:
    raw = (BASE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest()[:16] != PINS[name] or b"\r" in raw:
        stop(f"base/{name} is not the pinned file")
    return raw.decode("utf-8")


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        stop(f"edit '{label}': anchor found {text.count(old)} times")
    return text.replace(old, new)


def between(text: str, start: str, end: str, new: str, label: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        stop(f"edit '{label}': markers not unique ({text.count(start)}, {text.count(end)})")
    a, b = text.index(start), text.index(end)
    if a >= b:
        stop(f"edit '{label}': markers out of order")
    return text[:a] + new + text[b:]


HEADER = """# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): guarded deploy and rollback.
# Derived by exact-match edits from the 22 December WATCHIDS release script. Installs on top of that release.
# Replaces 9 files with their manifest rows: public serve.py, styledash_shops.py, styledash_reviews.py and index.html;
# admin serve.py, styledash_shops.py, styledash_reviews.py, admin.js and the admin page. ADDS 56 renamed shop page files
# (server/assets/*-v4y-trust-r1.*; the old ones stay, so an open browser tab keeps working).
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# Starting the new code adds two NEW tables (authorised_dealer_settings, product_trust_info) and records schema markers 14 and
# 15. The change is first tried on a COPY of the fresh backup with the new code of both services. No order, invoice, price,
# product or review row is edited by the deploy. A rollback restores code only: the two empty tables stay (old code ignores them).
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/styledash_shops.py" "$extracted/admin/styledash_reviews.py" \
    "$extracted/server/serve.py" "$extracted/server/styledash_shops.py" "$extracted/server/styledash_reviews.py"
}
import_check_candidate() {
  local extracted="$1" marker role
  # both candidate servers import with the candidate shop and review code against the LIVE modules. Reads only (-B).
  # The live folder is searched AFTER the standard library.
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import styledash_shops, styledash_reviews
for module in (styledash_shops, styledash_reviews):
    assert os.path.realpath(module.__file__).startswith(os.path.realpath(extracted) + os.sep), module.__file__
shops = styledash_shops.ShopWorkflow
assert callable(shops.admin_set_product_trust_info) and callable(shops.admin_trust_gaps) and callable(shops.get_seller_details)
assert callable(shops.admin_set_authorised_dealer) and callable(styledash_reviews.ReviewWorkflow.eligibility)' "$extracted" "$APP_ROOT" "$role" || return 1
  done
  for marker in 'editProductTrustInfo' 'renderTrustGaps' 'renderDealers' 'photoLabels' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'TRUST_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  for marker in '/admin.js?v=product-trust-20261223-p3' 'data-tab="trust-gaps"' 'data-tab="dealers"' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/index.html" || { printf 'TRUST_IMPORT_CHECK=FAIL the admin page lacks %s\n' "$marker" >&2; return 1; }
  done
  for marker in '/api/admin/authorised-dealers' '/api/admin/trust-gaps' '/trust-info' ; do
    grep -qF -- "$marker" "$extracted/admin/serve.py" || { printf 'TRUST_IMPORT_CHECK=FAIL admin serve.py lacks the route %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- '/api/shop-products/seller' "$extracted/server/serve.py" || { printf 'TRUST_IMPORT_CHECK=FAIL public serve.py lacks the seller route\n' >&2; return 1; }
  storefront_check_candidate "$extracted"
}
# The shop page: every new file names only new files, nothing names an old one, the page loads the new main script.
storefront_check_candidate() {
  local extracted="$1"
  python3 -I - "$extracted" "@@MAIN_SCRIPT@@" <<'PY' || { printf 'TRUST_IMPORT_CHECK=FAIL the new shop page files are not consistent\n' >&2; return 1; }
import re, sys
from pathlib import Path
root, main = Path(sys.argv[1]) / "server", sys.argv[2]
assets = {p.name for p in (root / "assets").glob("*-v4y-trust-r1.*")}
assert len(assets) == 56 and main in assets, len(assets)
for name in sorted(assets):
    data = (root / "assets" / name).read_bytes()
    assert b"v4y-outpol-r1" not in data, name
    for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
        if b"v4y-trust-r1" in ref:
            assert ref.decode() in assets, (name, ref)
page = (root / "index.html").read_bytes()
assert ('src="/assets/' + main + '"').encode() in page and b"product-assurances" not in page
PY
}
# TRUST: the two new tables are created on a COPY of the backup taken moments ago, with the new code of both services, before
# anything live is touched. Prints counts only, never a product, review or customer value. The save-and-clear round trip runs
# on the copy and is discarded with it.
migration_check() {
  local extracted="$1" source="$2" role
  for role in server admin; do
    install -m 0600 -- "$source" "$extracted/rehearsal.db" || return 1
    "$APP_ROOT/venv/bin/python" -I -B -c 'import json, os, sqlite3, sys
from pathlib import Path
extracted, app, db_path, role = sys.argv[1:5]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import styledash_shops
    assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep)
    raw = sqlite3.connect(db_path)
    counts = lambda: {t: raw.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in ("shop_product_submissions", "vendor_applications", "product_reviews", "orders") if raw.execute("SELECT 1 FROM sqlite_master WHERE type=? AND name=?", ("table", t)).fetchone()}
    before = counts()
    products = before.get("shop_product_submissions")
    published_before = raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE status=?", ("PUBLISHED",)).fetchone()[0]
    tables_before = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))}
    kept_before = raw.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0] if "product_trust_info" in tables_before else 0
    raw.close()
    store = styledash_shops.ShopWorkflow(Path(db_path))
    store = styledash_shops.ShopWorkflow(Path(db_path))  # a second start must change nothing
    raw = sqlite3.connect(db_path)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))}
    assert {"authorised_dealer_settings", "product_trust_info"} <= tables
    assert counts() == before, "starting the new code changed a row count"
    assert raw.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0] == kept_before
    assert raw.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version IN (14, 15)").fetchone()[0] == 2
    admins = [r[0] for r in raw.execute("SELECT id FROM admin_users WHERE is_active=1 ORDER BY id")]
    pids = [r[0] for r in raw.execute("SELECT id FROM shop_product_submissions WHERE status=? AND id NOT IN (SELECT product_id FROM admin_removed_shop_products) ORDER BY id", ("PUBLISHED",))]
    raw.close()
    returned, not_whole = "n/a", "n/a"
    if role == "server":
        public = store.list_published_products()
        returned = len(public)
        text = json.dumps(public)
        assert "proofReference" not in text and "updated_by" not in text and "proof_reference" not in text, "a private field reached the public product"
        not_whole = sum(1 for p in public if isinstance(p.get("price"), (int, float)) and float(p["price"]) != int(p["price"]))
    else:
        assert admins and pids, "no admin or published product to try the trust information on"
        pid = pids[0]
        empty = {"warrantyPeriod": "", "warrantyType": "", "boxContents": "", "originalityConfirmed": False, "gstBillAvailable": False, "caseSize": "", "strapMaterial": "", "waterResistance": "", "movement": "", "photoLabels": {}}
        shown = store.admin_set_product_trust_info(admins[0], pid, dict(empty, warrantyPeriod="6 months", warrantyType="seller", boxContents="Box and manual"))
        assert shown["warrantyPeriod"] == "6 months" and shown["warrantyType"] == "seller"
        cleared = store.admin_set_product_trust_info(admins[0], pid, empty)
        assert cleared["warrantyPeriod"] == "" and cleared["warrantyType"] == ""
        raw = sqlite3.connect(db_path)
        assert raw.execute("SELECT COUNT(*) FROM product_trust_info WHERE product_id=?", (pid,)).fetchone()[0] == 0, "clearing did not remove the row"
        raw.close()
        try:
            store.admin_set_product_trust_info(admins[0], pid, dict(empty, warrantyType="invented"))
        except Exception as error:
            assert getattr(error, "code", "") == "invalid_product_trust_info"
        else:
            raise AssertionError("an invented warranty type was accepted")
        store.admin_trust_gaps(admins[0])
        store.admin_authorised_dealer_overview(admins[0])
except Exception as error:
    print("TRUST_MIGRATION_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"TRUST_MIGRATION_CHECK=OK role={role} products={products} published={published_before} public_returned={returned} prices_not_whole_rupee={not_whole} trust_rows_kept={kept_before}")' \
      "$extracted" "$APP_ROOT" "$extracted/rehearsal.db" "$role" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
    rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
  done
}
"""

POST_HELPERS = r"""# All loopback, all read-only: every admin API request here is refused before anything is read.
db_has_trust_tables() {
  python3 -I - "$DATA_ROOT/styledash.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=30)
try:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"authorised_dealer_settings", "product_trust_info"} <= tables
    assert db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version IN (14, 15)").fetchone()[0] == 2
finally:
    db.close()
PY
}
public_json_is_clean() {
  local body
  body="$(curl -sS --connect-timeout 2 --max-time 90 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/shop-products/published 2>/dev/null)" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"gtin":""'*|*'"mpn":""'*|*'proofReference'*|*'proof_reference'*|*'updated_by'*) return 1 ;; esac
}
# the seller route exists on the shop and answers with its own JSON error, never the page or a server error
seller_route_is_live() {
  local body
  body="$(curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' 'http://127.0.0.1:8080/api/shop-products/seller?slug=release-check-no-such-product' 2>/dev/null)" || return 1
  case "$body" in *product_not_found*|*seller_details_unavailable*|*invalid_product_request*) return 0 ;; esac
  return 1
}
feed_is_complete() {
  local body count
  body="$(curl -sS --connect-timeout 2 --max-time 120 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/google-merchant-feed.xml 2>/dev/null)" || return 1
  case "$body" in *'</rss>'*) ;; *) return 1 ;; esac
  count="$(grep -o '<item>' <<<"$body" | wc -l || true)"
  [ "$count" -ge 1000 ] || return 1
  case "$body" in *'<g:gtin></g:gtin>'*|*'<g:mpn></g:mpn>'*) return 1 ;; esac
}
public_hash() {
  curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null | sha256sum | cut -d' ' -f1
}
# The shop serves the new page and every new page file byte for byte.
storefront_checks() {
  local relative
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'TRUST_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  # the home page is filled in by the server, so only the script it loads is compared
  grep -q -- "src=\"/assets/@@MAIN_SCRIPT@@\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)" || { printf 'TRUST_POSTCHECK_FAILED: the home page does not load the new main script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    case "$relative" in server/assets/*) ;; *) continue ;; esac
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'TRUST_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
}
"""

PRIVATE_OLD = "for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py; do"
PRIVATE_NEW = "for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py styledash_reviews.py; do"

POST_CHECKS_TAIL = (
    "  pc 14 \"the database lacks the two new tables or schema markers 14 and 15\" db_has_trust_tables || return 1\n"
    "  pc 15 \"the public product list did not answer, or carries a blank identifier or a private field\" public_json_is_clean || return 1\n"
    "  pc 16 \"the Merchant feed is incomplete or carries an empty barcode or model number\" feed_is_complete || return 1\n"
    "  pc 17 \"a private file or the download guard changed\" private_files_stay_private || return 1\n"
    "  pc 18 \"the shop page or one of its files is not served as released\" storefront_checks || return 1\n"
    "  pc 19 \"the seller route does not answer on the shop\" seller_route_is_live || return 1\n"
    "  pc 20 \"the dealer settings route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1\n"
    "  pc 21 \"the missing-trust-info route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/trust-gaps || return 1\n"
)


def derive_deploy() -> str:
    t = read("WATCHIDS_DEPLOY.template.sh")
    t = between(t, "# Vibe4You barcode and model number for products", "# Run only with the owner's exact", HEADER, "header")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "checks")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.",
                "private_files_stay_private() {", POST_HELPERS, "post helpers")
    t = once(t, PRIVATE_OLD, PRIVATE_NEW, "private files")
    t = once(t, 'wait_code 401 -X PATCH -H \'Origin: http://127.0.0.1:8081\' -H \'Content-Type: application/json\' --data \'{}\' http://127.0.0.1:8081/api/admin/shop-products/check/identifiers',
             'wait_code 401 -X PATCH -H \'Origin: http://127.0.0.1:8081\' -H \'Content-Type: application/json\' --data \'{}\' http://127.0.0.1:8081/api/admin/shop-products/check/trust-info', "pc 3 url")
    t = once(t, "the barcode route did not answer 401", "the trust-info route did not answer 401", "pc 3 text")
    t = once(t, "public site exposed the barcode route (expected 404)", "public site exposed the trust-info route (expected 404)", "pc 10 text")
    t = once(t, "http://127.0.0.1:8080/api/admin/shop-products/check/identifiers", "http://127.0.0.1:8080/api/admin/shop-products/check/trust-info", "pc 10 url")
    start = t.index('  pc 14 "the product table lacks')
    end = t.index('}\nrestore_snapshot() {')
    t = t[:start] + POST_CHECKS_TAIL + t[end:]
    t = once(t, 'atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$snapshot/admin/serve.py" # a new file copies its neighbour',
             '# a new file gets the owner and mode of its neighbour\n    case "$relative" in server/*) reference="$snapshot/server/index.html" ;; *) reference="$snapshot/admin/serve.py" ;; esac\n    atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$reference"', "install added files")
    t = once(t, '  fsync_path "$APP_ROOT/server" || return 1\n}\nverify_restored_snapshot() {',
             '  fsync_path "$APP_ROOT/server" || return 1\n  fsync_path "$APP_ROOT/server/assets" || return 1\n}\nverify_restored_snapshot() {', "fsync assets")
    t = once(t, 'pass "the product columns and the barcode round trip worked on a copy of backup $backup_stamp"',
             'pass "the two new tables and the trust-information round trip worked on a copy of backup $backup_stamp"', "pass text")
    t = once(t, "database_columns_added=gtin,mpn", "database_tables_added=authorised_dealer_settings,product_trust_info", "pass line")
    t = t.replace("the new product code failed on a copy of the backup", "the new shop code failed on a copy of the backup")
    t = t.replace("WATCHIDS", "TRUST").replace("watchids", "trust")
    return t


def derive_preflight() -> str:
    t = read("WATCHIDS_PREFLIGHT.template.sh")
    t = once(t, "# Vibe4You barcode and model number, watch titles (V4Y-WATCHIDS-20261222): READ-ONLY production preflight.",
             "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): READ-ONLY production preflight.", "header")
    t = once(t, 'echo "INFO  the deploy adds two empty columns (gtin, mpn) to the product table, tried first on a copy of the fresh backup"',
             'echo "INFO  the deploy adds two empty tables (authorised_dealer_settings, product_trust_info), tried first on a copy of the fresh backup"', "info db")
    t = once(t, 'echo "INFO  8 replaced files (public: serve.py, seo_catalog.py, styledash_shops.py, watch_seo_titles.json; admin: serve.py, styledash_shops.py, admin.js, index.html); nothing added"',
             'echo "INFO  9 replaced files (public: serve.py, styledash_shops.py, styledash_reviews.py, index.html; admin: serve.py, styledash_shops.py, styledash_reviews.py, admin.js, index.html); 56 shop page files added"', "info files")
    t = t.replace("WATCHIDS", "TRUST").replace("watchids", "trust")
    return t


if __name__ == "__main__":
    derive_deploy()
    derive_preflight()
