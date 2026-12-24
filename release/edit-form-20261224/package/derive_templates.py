#!/usr/bin/env python3
"""Derives the EDITFORM deploy and preflight templates from the TRUST ones (which came from the WATCHIDS ones) by exact-match edits.

    python -I -B derive_templates.py        (called by build_package.py; prints nothing)

Only what is specific to this release changes: the header, the code checks, the check on a COPY of the backup, the post-checks and
the names.  Everything else (locks, backup, snapshot, data guard, manifest handling, isolation, restart order, automatic rollback,
manual rollback, the install of added files and of the renamed shop page files) is what the owner already ran for the trust,
seller and Edit Order releases."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import derive_trust  # noqa: E402

between, once, stop = derive_trust.between, derive_trust.once, derive_trust.stop

HEADER = """# Vibe4You admin: one Edit form, new-product pricing with a pending balance (V4Y-EDITFORM-20261224): guarded deploy and rollback.
# Derived by exact-match edits from the 23 December trust release script. Installs on top of the Edit Order release (manifest 683df751).
# Replaces 12 files with their manifest rows: admin serve.py, order_changes.py, order_list.py, order_profit.py, receipt_pdf.py,
# admin.js and the admin page; public serve.py, receipt_pdf.py and index.html; cashfree_payments.py in admin/ and in server/. ADDS 58 files: order_money.py in admin/ and in
# server/, and the 56 shop page files renamed to *-v4y-editform-r1.* (the old ones stay, so an open browser tab keeps working).
# BOTH services restart: public first, then admin (the tunnel follows the public service and is also started explicitly afterwards,
# so a rollback after a crashed public service cannot leave the tunnel down).
# CODE ONLY: no table, column, product, order, review or setting is created, changed or deleted by the deploy. The new code is first
# checked against the live modules and a COPY of the fresh backup. A rollback restores code only (see the runbook for orders that
# were edited, or got a balance payment, after the deploy).
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/order_changes.py" "$extracted/admin/order_list.py" "$extracted/admin/order_profit.py" \
    "$extracted/admin/receipt_pdf.py" "$extracted/admin/order_money.py" "$extracted/server/serve.py" "$extracted/server/receipt_pdf.py" \
    "$extracted/server/order_money.py" "$extracted/admin/cashfree_payments.py" "$extracted/server/cashfree_payments.py"
}
import_check_candidate() {
  local extracted="$1" role marker
  # both candidate servers import with the candidate order code against the LIVE modules (the live folder is searched AFTER the
  # candidate folder), and the money rules give the figures they should on a made-up order. Reads only (-B).
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
sys.path.append(app + "/server")  # the admin server loads the public module, which imports its sibling modules from this folder
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import order_money
assert os.path.realpath(order_money.__file__).startswith(os.path.realpath(extracted) + os.sep), order_money.__file__
repriced = {"grandTotal": 1296, "amount": 119600, "paymentStatus": "paid", "paymentMethod": "external_upi", "moneyAdjusted": True, "status": "placed", "externalPayment": {"amountPaise": 119600}}
shown = order_money.summary(repriced)
assert (shown["totalPaise"], shown["paidPaise"], shown["pendingPaise"], shown["toReturnPaise"]) == (129600, 119600, 10000, 0), shown
assert order_money.customer_view(repriced) == {"totalPaise": 129600, "paidPaise": 119600, "pendingPaise": 10000, "toReturnPaise": 0}
assert order_money.summary({"grandTotal": 1196, "amount": 119600, "paymentStatus": "paid", "status": "placed"}) is None, "an order that was never repriced must not change"
if role == "admin":
    import order_changes
    assert os.path.realpath(order_changes.__file__).startswith(os.path.realpath(extracted) + os.sep), order_changes.__file__
    for name in ("preview", "edit", "record_balance_payment", "record_customer_return", "edit_product", "edit_address"):
        assert callable(getattr(order_changes.OrderChanges, name, None)), "the order code lacks " + name
    for name in ("edit_order", "edit_order_preview", "record_order_balance_payment", "record_order_customer_return"):
        assert callable(getattr(server.AdminApplication, name, None)), "the admin server lacks " + name
else:
    for name in ("order_for_display", "order_for_customer", "_public_order"):
        assert callable(getattr(server.PaymentService, name, None)), "the shop code lacks " + name' "$extracted" "$APP_ROOT" "$role" || { printf 'EDITFORM_IMPORT_CHECK=FAIL the candidate %s code does not load against the live modules\n' "$role" >&2; return 1; }
  done
  for marker in 'record-balance-payment' 'record-customer-return' 'edit-preview' 'acknowledgePendingBalance' 'Update to current price'; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'EDITFORM_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- 'edit-form-20261224-r1' "$extracted/admin/admin/index.html" || { printf 'EDITFORM_IMPORT_CHECK=FAIL the admin page does not load the new admin.js\n' >&2; return 1; }
  for marker in '/api/admin/orders/([^/]+)/edit-preview' '/api/admin/orders/([^/]+)/edit"' '/api/admin/orders/([^/]+)/balance-payments' '/api/admin/orders/([^/]+)/customer-returns'; do
    grep -qF -- "$marker" "$extracted/admin/serve.py" || { printf 'EDITFORM_IMPORT_CHECK=FAIL the admin server lacks the route %s\n' "$marker" >&2; return 1; }
  done
  cmp -s -- "$extracted/admin/order_money.py" "$extracted/server/order_money.py" || { printf 'EDITFORM_IMPORT_CHECK=FAIL the two order_money.py copies differ\n' >&2; return 1; }
  storefront_check_candidate "$extracted"
}
# The shop page: every new file names only new files, nothing names an old one, the page loads the new main script, and the two
# customer order pages show what was paid and what is pending.
storefront_check_candidate() {
  local extracted="$1"
  python3 -I - "$extracted" "@@MAIN_SCRIPT@@" <<'PY' || { printf 'EDITFORM_IMPORT_CHECK=FAIL the new shop page files are not consistent\n' >&2; return 1; }
import re, sys
from pathlib import Path
root, main = Path(sys.argv[1]) / "server", sys.argv[2]
assets = {p.name for p in (root / "assets").glob("*-v4y-editform-r1.*")}
assert len(assets) == 56 and main in assets, len(assets)
for name in sorted(assets):
    data = (root / "assets" / name).read_bytes()
    assert b"v4y-sell" b"er-r1" not in data, name
    for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
        if b"v4y-editform-r1" in ref:
            assert ref.decode() in assets, (name, ref)
page = (root / "index.html").read_bytes()
assert ('src="/assets/' + main + '"').encode() in page and b"v4y-sell" b"er-r1" not in page
assert b"v4y-deals-20261224-r1.js" in page
for prefix in ("Orders-", "OrderTracking-"):
    data = (root / "assets" / [n for n in assets if n.startswith(prefix)][0]).read_bytes()
    assert b"Paid so far" in data and b"Still to pay" in data and b"paymentSummary" in data, prefix
PY
}
# EDITFORM: the code changes no table. The fresh backup is checked for soundness on a COPY, so a bad backup stops the deploy before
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
    print("EDITFORM_MIGRATION_CHECK=FAIL " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"EDITFORM_MIGRATION_CHECK=OK tables={len(tables)} database_changed=no")' "$extracted/rehearsal.db" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
  rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
}
"""

POST_HELPERS = r"""# All loopback, all read-only: every admin API request here is refused before anything is read.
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
public_hash() {
  curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null | sha256sum | cut -d' ' -f1
}
# The shop serves the new page and every new page file byte for byte.
storefront_checks() {
  local relative
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'EDITFORM_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  # the home page is filled in by the server, so only the script it loads is compared
  grep -q -- "src=\"/assets/@@MAIN_SCRIPT@@\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)" || { printf 'EDITFORM_POSTCHECK_FAILED: the home page does not load the new main script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    case "$relative" in server/assets/*) ;; *) continue ;; esac
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'EDITFORM_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
}
# the customer's own order list asks for a sign-in (nothing is read), and the admin order routes do not exist on the public port
customer_orders_need_a_session() {
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/orders 2>/dev/null)" || return 1
  [ "$code" = 401 ]
}
"""

POST_CHECKS_TAIL = (
    "  pc 14 \"the admin service did not restart onto the new code\" not_same_pid \"$ADMIN_UNIT\" \"$admin_pid_before\" || return 1\n"
    "  pc 15 \"the Edit route did not answer 401 without a session\" wait_code 401 -X PATCH -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/release-check-no-such-order/edit || return 1\n"
    "  pc 16 \"the Edit preview route did not answer 401 without a session\" wait_code 401 -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/release-check-no-such-order/edit-preview || return 1\n"
    "  pc 17 \"the balance payment route did not answer 401 without a session\" wait_code 401 -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/release-check-no-such-order/balance-payments || return 1\n"
    "  pc 18 \"the customer return route did not answer 401 without a session\" wait_code 401 -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/release-check-no-such-order/customer-returns || return 1\n"
    "  pc 19 \"the public site exposed the admin Edit route (expected 404)\" wait_code 404 -X PATCH -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/admin/orders/release-check-no-such-order/edit || return 1\n"
    "  pc 20 \"the customer order list did not answer 401 without a session\" customer_orders_need_a_session || return 1\n"
    "  pc 21 \"the public product list did not answer, or carries a blank identifier, a private field or the seller flag\" public_json_is_clean || return 1\n"
    "  pc 22 \"the Merchant feed is incomplete or carries an empty barcode or model number\" feed_is_complete || return 1\n"
    "  pc 23 \"a private file or the download guard changed\" private_files_stay_private || return 1\n"
    "  pc 24 \"the single-product or related-products answer names a shop, or the product list lost its shop fields\" product_answers_name_no_shop || return 1\n"
    "  pc 25 \"the seller route is not switched off\" seller_route_is_off || return 1\n"
    "  pc 26 \"the Deals offers carry a shop name, or did not answer\" recommendations_name_no_shop || return 1\n"
    "  pc 27 \"the shop page or one of its files is not served as released\" storefront_checks || return 1\n"
    "  pc 28 \"the dealer settings route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1\n"
)


def derive_deploy() -> str:
    t = derive_trust.derive_deploy()
    t = between(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223)", "# Run only with the owner's exact", HEADER, "header")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "checks")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.",
                "private_files_stay_private() {", POST_HELPERS, "post helpers")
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
             'pass "the new order code loads against the live modules and gives the right figures, and backup $backup_stamp is a sound database"', "pass text")
    t = once(t, "database_tables_added=authorised_dealer_settings,product_trust_info", "database_changed=no", "pass line")
    # the names of this release
    t = t.replace("TRUST", "EDITFORM").replace("v4y-trust", "v4y-editform")
    return t


def derive_preflight() -> str:
    t = derive_trust.derive_preflight()
    t = once(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): READ-ONLY production preflight.",
             "# Vibe4You admin: one Edit form, pending balance (V4Y-EDITFORM-20261224): READ-ONLY production preflight.", "header")
    t = once(t, 'echo "INFO  the deploy adds two empty tables (authorised_dealer_settings, product_trust_info), tried first on a copy of the fresh backup"',
             'echo "INFO  the deploy changes NO table, row or setting; the new code is checked first against the live modules and a copy of the fresh backup"', "info db")
    t = once(t, 'echo "INFO  9 replaced files (public: serve.py, styledash_shops.py, styledash_reviews.py, index.html; admin: serve.py, styledash_shops.py, styledash_reviews.py, admin.js, index.html); 56 shop page files added"',
             'echo "INFO  12 replaced files (admin: serve.py, order_changes.py, order_list.py, order_profit.py, receipt_pdf.py, cashfree_payments.py, admin.js, index.html; public: serve.py, receipt_pdf.py, cashfree_payments.py, index.html); 58 files added (order_money.py in admin and server, 56 shop page files)"', "info files")
    t = t.replace("TRUST", "EDITFORM").replace("v4y-trust", "v4y-editform")
    return t


if __name__ == "__main__":
    derive_deploy()
    derive_preflight()
