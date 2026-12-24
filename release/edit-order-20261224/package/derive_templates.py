#!/usr/bin/env python3
"""Derives the EDITORDER deploy and preflight templates from the TRUST ones (which came from the WATCHIDS ones) by exact-match edits.

    python -I -B derive_templates.py        (called by build_package.py; prints nothing)

Only what is specific to this release changes: the header, the code checks, the check on a COPY of the backup, the post-checks and
the names.  Everything else (locks, backup, snapshot, data guard, manifest handling, isolation, restart order, automatic rollback,
manual rollback) is byte for byte what the owner already ran for the trust and seller releases."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import derive_trust  # noqa: E402

between, once, stop = derive_trust.between, derive_trust.once, derive_trust.stop

HEADER = """# Vibe4You admin: Edit Order, swap the product on an order that is not shipped yet (V4Y-EDITORDER-20261224): guarded deploy and rollback.
# Derived by exact-match edits from the 23 December trust release script. Installs on top of the seller-details release (manifest 375e33ad).
# Replaces 3 admin files with their manifest rows: serve.py, order_changes.py and admin/admin.js. ADDS no file.
# BOTH services restart, as in the releases before it: public first, then admin (the tunnel follows the public service and is also
# started explicitly afterwards, so a rollback after a crashed public service cannot leave the tunnel down).
# CODE ONLY: no table, column, product, order, review or setting is created, changed or deleted by the deploy. The new code is first
# checked against a COPY of the fresh backup. A rollback restores code only.
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/order_changes.py"
}
import_check_candidate() {
  local extracted="$1"
  # the candidate admin server imports with the candidate order code against the LIVE modules, and the live shop code has every
  # method the new order code calls. Reads only (-B). The live folder is searched AFTER the candidate folder.
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app = sys.argv[1], sys.argv[2]
sys.path.insert(0, extracted + "/admin")
sys.path.append(app + "/admin")
spec = importlib.util.spec_from_file_location("v4y_candidate_admin", extracted + "/admin/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import order_changes
assert os.path.realpath(order_changes.__file__).startswith(os.path.realpath(extracted) + os.sep), order_changes.__file__
assert callable(order_changes.OrderChanges.edit_product), "the order code has no edit_product"
assert callable(server.AdminApplication.edit_order_product), "the admin server has no edit_order_product"
sys.path.append(app + "/server")  # the live public module imports its sibling modules (seo_catalog, cashfree_payments, ...); the live admin adds this folder the same way
spec = importlib.util.spec_from_file_location("v4y_live_public", app + "/server/serve.py")
public = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = public
spec.loader.exec_module(public)
for name in ("refresh_shop_products", "product_snapshot", "_inventory", "_reserved_variant_ids", "_try_decrement_inventory", "_release_inventory"):
    assert callable(getattr(public.PaymentService, name, None)), "the live shop code lacks " + name' "$extracted" "$APP_ROOT" || { printf 'EDITORDER_IMPORT_CHECK=FAIL the candidate admin code does not load against the live modules\n' >&2; return 1; }
  grep -qF -- 'Edit Order' "$extracted/admin/admin/admin.js" || { printf 'EDITORDER_IMPORT_CHECK=FAIL the new admin page has no Edit Order button\n' >&2; return 1; }
  grep -qF -- '/api/admin/orders/([^/]+)/product' "$extracted/admin/serve.py" || { printf 'EDITORDER_IMPORT_CHECK=FAIL the new admin server has no product route\n' >&2; return 1; }
}
# EDITORDER: the code changes no table. The fresh backup is checked for soundness on a COPY, so a bad backup stops the deploy before
# anything live is touched. Prints counts only, never a product, order or customer value.
migration_check() {
  local extracted="$1" source="$2"
  install -m 0600 -- "$source" "$extracted/rehearsal.db" || return 1
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sqlite3, sys
db_path = sys.argv[1]
try:
    raw = sqlite3.connect("file:" + db_path + "?mode=ro", uri=True)
    assert raw.execute("PRAGMA quick_check").fetchone()[0] == "ok", "the backup copy is not a sound database"
    tables = [r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))]
    assert "admin_users" in tables, "the backup copy has no admin table"
    raw.close()
except Exception as error:
    print("EDITORDER_MIGRATION_CHECK=FAIL " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"EDITORDER_MIGRATION_CHECK=OK tables={len(tables)} database_changed=no")' "$extracted/rehearsal.db" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
  rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
}
"""

POST_HELPERS = r"""# All loopback, all read-only: every admin API request here is refused before anything is read.
# The shop is not changed by this release; these checks show that restarting it again left it as it was.
fetch_public() {
  curl -sS --connect-timeout 2 --max-time 90 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null
}
public_json_is_clean() {
  local body
  body="$(fetch_public /api/shop-products/published)" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"gtin":""'*|*'"mpn":""'*|*'proofReference'*|*'proof_reference'*|*'updated_by'*|*'sellerDetailsAvailable'*) return 1 ;; esac
}
# one product answer and its related answer carry no shop field (the product list still does: search, Deals and shop pages need it).
# The answers are read from files: a whole product list is far too large to pass as a command-line argument.
product_answers_name_no_shop() {
  local list slug detail similar one two status
  list="$(fetch_public /api/shop-products/published)" || return 1
  slug="$(python3 -I -c 'import json, sys
products = json.load(sys.stdin)["products"]
row = next(p for p in products if p.get("storeName") and p.get("storeSlug") and p.get("vendorId") and p.get("variants"))
print(row["slug"])' <<<"$list")" || return 1
  detail="$(fetch_public "/api/shop-products/published?slug=$slug")" || return 1
  similar="$(fetch_public "/api/shop-products/similar?slug=$slug&limit=8")" || return 1
  one="$(mktemp)" && two="$(mktemp)" || return 1
  printf '%s' "$detail" >"$one"; printf '%s' "$similar" >"$two"
  python3 -I -c 'import json, sys
keys = {"storeName", "storeSlug", "vendorId", "badge"}
product = json.load(open(sys.argv[1], encoding="utf-8"))["product"]
related = json.load(open(sys.argv[2], encoding="utf-8"))["products"]
assert not keys & set(product), "the single-product answer names a shop"
assert related and all(not keys & set(item) for item in related), "a related answer names a shop"' "$one" "$two"
  status=$?
  rm -f "$one" "$two"
  return $status
}
recommendations_name_no_shop() {
  local list id body
  list="$(fetch_public /api/shop-products/published)" || return 1
  id="$(python3 -I -c 'import json, sys
print(next(p["id"] for p in json.load(sys.stdin)["products"] if p.get("variants")))' <<<"$list")" || return 1
  body="$(fetch_public "/api/recommendations?for=$id&limit=10")" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *storeName*) return 1 ;; esac
}
# the seller route answers 404 seller_details_unavailable for every product while the link is off
seller_route_is_off() {
  local body
  body="$(fetch_public '/api/shop-products/seller?slug=release-check-no-such-product')" || return 1
  case "$body" in *seller_details_unavailable*) return 0 ;; esac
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
# the shop home page still loads the seller-release main script
shop_home_is_current() {
  grep -q -- "src=\"/assets/index-MMTPd8z_-v4y-seller-r1.js\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)"
}
"""

POST_CHECKS_TAIL = (
    "  pc 14 \"the admin service did not restart onto the new code\" not_same_pid \"$ADMIN_UNIT\" \"$admin_pid_before\" || return 1\n"
    "  pc 15 \"the order product route did not answer 401 without a session\" wait_code 401 -X PATCH -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/release-check-no-such-order/product || return 1\n"
    "  pc 16 \"the public product list did not answer, or carries a blank identifier, a private field or the seller flag\" public_json_is_clean || return 1\n"
    "  pc 17 \"the Merchant feed is incomplete or carries an empty barcode or model number\" feed_is_complete || return 1\n"
    "  pc 18 \"a private file or the download guard changed\" private_files_stay_private || return 1\n"
    "  pc 19 \"the single-product or related-products answer names a shop, or the product list lost its shop fields\" product_answers_name_no_shop || return 1\n"
    "  pc 20 \"the seller route is not switched off\" seller_route_is_off || return 1\n"
    "  pc 21 \"the Deals offers carry a shop name, or did not answer\" recommendations_name_no_shop || return 1\n"
    "  pc 22 \"the shop home page does not load the seller-release main script\" shop_home_is_current || return 1\n"
    "  pc 23 \"the dealer settings route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1\n"
)


def derive_deploy() -> str:
    t = derive_trust.derive_deploy()
    t = between(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223)", "# Run only with the owner's exact", HEADER, "header")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "checks")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.",
                "private_files_stay_private() {", POST_HELPERS, "post helpers")
    # the admin page (index.html) is not replaced: it is only checked to be served; admin.js is replaced and compared byte for byte
    t = once(t, 'served_matches http://127.0.0.1:8081/ admin/admin/index.html', 'wait_code 200 http://127.0.0.1:8081/', "pc 4")
    t = once(t, "the admin service does not serve the new index.html", "the admin service does not serve its page", "pc 4 text")
    start = t.index('  pc 14 "the database lacks')
    end = t.index('}\nrestore_snapshot() {')
    t = t[:start] + POST_CHECKS_TAIL + t[end:]
    # the admin process id before the deploy, to prove the admin service restarted onto the new code
    t = once(t, 'public_pid_before=""\ntunnel_pid_before=""\n', 'public_pid_before=""\ntunnel_pid_before=""\nadmin_pid_before=""\n', "pid declaration")
    t = once(t, '  [ -n "$tunnel_pid_before" ] && [ "$tunnel_pid_before" != 0 ] || die "tunnel is not running"\n',
             '  [ -n "$tunnel_pid_before" ] && [ "$tunnel_pid_before" != 0 ] || die "tunnel is not running"\n'
             '  admin_pid_before="$(systemctl show "$ADMIN_UNIT" -p MainPID --value)"\n'
             '  [ -n "$admin_pid_before" ] && [ "$admin_pid_before" != 0 ] || die "admin service is not running"\n', "admin pid")
    t = once(t, 'pass "the two new tables and the trust-information round trip worked on a copy of backup $backup_stamp"',
             'pass "the new admin code loads against the live modules, and backup $backup_stamp is a sound database"', "pass text")
    t = once(t, "database_tables_added=authorised_dealer_settings,product_trust_info", "database_changed=no", "pass line")
    # the names of this release
    t = t.replace("TRUST", "EDITORDER").replace("v4y-trust", "v4y-editorder")
    return t


def derive_preflight() -> str:
    t = derive_trust.derive_preflight()
    t = once(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): READ-ONLY production preflight.",
             "# Vibe4You admin: Edit Order (V4Y-EDITORDER-20261224): READ-ONLY production preflight.", "header")
    t = once(t, 'echo "INFO  the deploy adds two empty tables (authorised_dealer_settings, product_trust_info), tried first on a copy of the fresh backup"',
             'echo "INFO  the deploy changes NO table, row or setting; the new admin code is checked first against the live modules and a copy of the fresh backup"', "info db")
    t = once(t, 'echo "INFO  9 replaced files (public: serve.py, styledash_shops.py, styledash_reviews.py, index.html; admin: serve.py, styledash_shops.py, styledash_reviews.py, admin.js, index.html); 56 shop page files added"',
             'echo "INFO  3 replaced admin files (serve.py, order_changes.py, admin.js); no file is added"', "info files")
    t = t.replace("TRUST", "EDITORDER").replace("v4y-trust", "v4y-editorder")
    return t


if __name__ == "__main__":
    derive_deploy()
    derive_preflight()
