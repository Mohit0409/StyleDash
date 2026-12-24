#!/usr/bin/env python3
"""Derives the SELLER deploy and preflight templates from the TRUST ones (which came from the WATCHIDS ones) by exact-match edits.

    python -I -B derive_templates.py        (called by build_package.py; prints nothing)

Only what is specific to this release changes: the header, the code checks, the check on a COPY of the backup, the post-checks and
the names.  Everything else (locks, backup, snapshot, data guard, manifest handling, isolation, restart order, automatic rollback,
manual rollback) is byte for byte what the owner already ran for the trust release."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import derive_trust  # noqa: E402

between, once, stop = derive_trust.between, derive_trust.once, derive_trust.stop

HEADER = """# Vibe4You: no shop name, address or phone on product pages (V4Y-SELLER-20261224): guarded deploy and rollback.
# Derived by exact-match edits from the 23 December trust release script. Installs on top of that release (manifest 0530dc19).
# Replaces 5 files with their manifest rows: public serve.py, styledash_shops.py, recommendations.py and index.html; admin
# styledash_shops.py. ADDS 57 files (the 56 shop page files renamed to *-v4y-seller-r1.* and the new Deals overlay). The old files stay,
# so an open browser tab keeps working and a rollback only has to put the old index.html back.
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# CODE ONLY: no table, column, product, order, review or setting is created, changed or deleted. The new code is first tried on a
# COPY of the fresh backup. A rollback restores code only.
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/server/serve.py" "$extracted/server/styledash_shops.py" "$extracted/server/recommendations.py" \
    "$extracted/admin/styledash_shops.py"
}
import_check_candidate() {
  local extracted="$1" role
  # both candidate servers import with the candidate shop code against the LIVE modules. Reads only (-B).
  # The live folder is searched AFTER the candidate folder.
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
os.environ.pop("STYLEDASH_SELLER_DETAILS_LINK", None)
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py" if role == "server" else app + "/admin/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import styledash_shops
assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep), styledash_shops.__file__
shops = styledash_shops.ShopWorkflow
assert shops._seller_link_enabled() is False, "the seller link must be off unless it is switched on"
os.environ["STYLEDASH_SELLER_DETAILS_LINK"] = "on"
assert shops._seller_link_enabled() is True
os.environ.pop("STYLEDASH_SELLER_DETAILS_LINK")
if role == "server":
    import recommendations
    assert os.path.realpath(recommendations.__file__).startswith(os.path.realpath(extracted) + os.sep), recommendations.__file__
    assert callable(server._public_product_without_shop) and callable(server._scrub_shop_text)
    shown = server._public_product_without_shop({"id": "x", "storeName": "Zed Shop", "storeSlug": "z", "vendorId": "v", "badge": "Local Shop",
                                                 "brand": "ZED SHOP", "tags": ["local-shop", "zed shop", "watch"], "shortDescription": "Nice. Sold by Zed Shop, Neemuch."})
    assert not ({"storeName", "storeSlug", "vendorId", "badge"} & set(shown)) and shown["brand"] == "" and shown["tags"] == ["watch"], shown
    assert shown["shortDescription"] == "Nice.", shown' "$extracted" "$APP_ROOT" "$role" || return 1
  done
  grep -qF -- '/api/shop-products/seller' "$extracted/server/serve.py" || { printf 'SELLER_IMPORT_CHECK=FAIL public serve.py lost the seller route (it must answer 404 while off)\n' >&2; return 1; }
  storefront_check_candidate "$extracted"
}
# The shop page: every new file names only new files, nothing names an old one, the page loads the new main script and overlay.
storefront_check_candidate() {
  local extracted="$1"
  python3 -I - "$extracted" "@@MAIN_SCRIPT@@" <<'PY' || { printf 'SELLER_IMPORT_CHECK=FAIL the new shop page files are not consistent\n' >&2; return 1; }
import re, sys
from pathlib import Path
root, main = Path(sys.argv[1]) / "server", sys.argv[2]
assets = {p.name for p in (root / "assets").glob("*-v4y-seller-r1.*")}
assert len(assets) == 56 and main in assets, len(assets)
assert (root / "assets" / "v4y-deals-20261224-r1.js").is_file()
for name in sorted(assets):
    data = (root / "assets" / name).read_bytes()
    assert b"v4y-trus" b"t-r1" not in data, name
    for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
        if b"v4y-seller-r1" in ref:
            assert ref.decode() in assets, (name, ref)
page = (root / "index.html").read_bytes()
assert ('src="/assets/' + main + '"').encode() in page
assert b'src="/assets/v4y-deals-20261224-r1.js"' in page and b"v4y-deals-20261129.js" not in page and b"v4y-trus" b"t-r1" not in page
overlay = (root / "assets" / "v4y-deals-20261224-r1.js").read_bytes()
assert b"item.storeName" not in overlay and b"v4y-store\", String" not in overlay
detail = (root / "assets" / [n for n in assets if n.startswith("ProductDetail-")][0]).read_bytes()
for gone in (b"v4y-seller-panel", b"Seller details", b"/api/shop-products/seller", b"sellerDetailsAvailable"):
    assert gone not in detail, gone
assert b"Sold and supported by Vibe4You, Neemuch" in detail
PY
}
# SELLER: the new code runs on a COPY of the backup taken moments ago, before anything live is touched. Prints counts only, never a
# product, review or customer value. Nothing is written to the copy by the checks below except the discarded start-up of the code.
migration_check() {
  local extracted="$1" source="$2" role
  for role in server admin; do
    install -m 0600 -- "$source" "$extracted/rehearsal.db" || return 1
    "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, json, os, re, sqlite3, sys
from pathlib import Path
extracted, app, db_path, role = sys.argv[1:5]
os.environ.pop("STYLEDASH_SELLER_DETAILS_LINK", None)
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import styledash_shops
    assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep)
    raw = sqlite3.connect(db_path)
    counts = lambda: {t: raw.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in ("shop_product_submissions", "vendor_applications", "product_reviews", "orders") if raw.execute("SELECT 1 FROM sqlite_master WHERE type=? AND name=?", ("table", t)).fetchone()}
    before = counts()
    tables_before = sorted(r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",)))
    raw.close()
    store = styledash_shops.ShopWorkflow(Path(db_path))
    raw = sqlite3.connect(db_path)
    assert counts() == before, "starting the new code changed a row count"
    assert sorted(r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))) == tables_before, "starting the new code changed the tables"
    admins = [r[0] for r in raw.execute("SELECT id FROM admin_users WHERE is_active=1 ORDER BY id")]
    raw.close()
    scrubbed = shop_left = 0
    published = 0
    if role == "server":
        public = store.list_published_products()
        assert public, "no published product"
        assert all("sellerDetailsAvailable" not in p for p in public), "the seller flag is still sent"
        try:
            store.get_seller_details(public[0]["slug"])
        except Exception as error:
            assert getattr(error, "code", "") == "seller_details_unavailable", error
        else:
            raise AssertionError("the seller route answered while the link is off")
        published = len(public)
        spec = importlib.util.spec_from_file_location("v4y_candidate_server", extracted + "/server/serve.py")
        server = importlib.util.module_from_spec(spec); sys.modules[spec.name] = server; spec.loader.exec_module(server)
        for product in public:
            shown = server._public_product_without_shop(product)
            assert not ({"storeName", "storeSlug", "vendorId", "badge"} & set(shown)), "a shop field survived"
            shop_name = " ".join(str(product.get("storeName") or "").split())
            shop = shop_name.casefold()
            assert " ".join(str(shown.get("brand") or "").split()).casefold() != shop or not shop
            # the contract of the display scrub: the name of the shop as a whole word (or its plural, or an @handle) is gone; a plain
            # lower-case phrase is kept when the name is written with capitals ("life time warranty" is not the shop "Life Time")
            leftover = re.compile(r"(?<![A-Za-z0-9])@?" + r"\s+".join(re.escape(w) for w in shop_name.split()) + r"(?:es|s)?(?![A-Za-z0-9])", re.IGNORECASE) if shop else None
            for key in ("description", "shortDescription"):
                for found in (leftover.finditer(str(shown.get(key) or "")) if leftover else ()):
                    if not (shop_name != shop_name.lower() and found.group(0).lstrip("@") == found.group(0).lstrip("@").lower()):
                        shop_left += 1
            scrubbed += 1
        assert shop_left == 0, "a shop name is left in a description"
        assert any(p.get("storeName") for p in public), "the product list lost its shop names (search and Deals need them)"
    else:
        assert admins, "no admin"
        assert store.admin_authorised_dealer_overview(admins[0])["sellerLinkEnabled"] is False
        raw = sqlite3.connect(db_path)
        published = raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE status=?", ("PUBLISHED",)).fetchone()[0]
        raw.close()
except Exception as error:
    print("SELLER_MIGRATION_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"SELLER_MIGRATION_CHECK=OK role={role} published={published} answers_checked={scrubbed} shop_names_left=0 rows_and_tables_changed=no")' \
      "$extracted" "$APP_ROOT" "$extracted/rehearsal.db" "$role" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
    rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
  done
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
# the product list (search, Deals, shop pages) still carries the shop fields; one product answer and its related answer carry none
product_answers_name_no_shop() {
  local list pick slug detail similar
  list="$(fetch_public /api/shop-products/published)" || return 1
  slug="$(python3 -I -c 'import json, sys
products = json.load(sys.stdin)["products"]
row = next(p for p in products if p.get("storeName") and p.get("storeSlug") and p.get("vendorId") and p.get("variants"))
print(row["slug"])' <<<"$list")" || return 1
  detail="$(fetch_public "/api/shop-products/published?slug=$slug")" || return 1
  similar="$(fetch_public "/api/shop-products/similar?slug=$slug&limit=8")" || return 1
  # the answers are read from files: a whole product list is far too large to pass as a command-line argument
  local one two
  one="$(mktemp)" && two="$(mktemp)" || return 1
  printf '%s' "$detail" >"$one"; printf '%s' "$similar" >"$two"
  python3 -I -c 'import json, sys
keys = {"storeName", "storeSlug", "vendorId", "badge"}
product = json.load(open(sys.argv[1], encoding="utf-8"))["product"]
related = json.load(open(sys.argv[2], encoding="utf-8"))["products"]
assert not keys & set(product), "the single-product answer names a shop"
assert related and all(not keys & set(item) for item in related), "a related answer names a shop"' "$one" "$two"
  local status=$?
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
  local body code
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
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'SELLER_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  # the home page is filled in by the server, so only the script it loads is compared
  grep -q -- "src=\"/assets/@@MAIN_SCRIPT@@\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)" || { printf 'SELLER_POSTCHECK_FAILED: the home page does not load the new main script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    case "$relative" in server/assets/*) ;; *) continue ;; esac
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'SELLER_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
}
"""

POST_CHECKS_TAIL = (
    "  pc 14 \"the single-product or related-products answer still names a shop, or the product list lost its shop fields\" product_answers_name_no_shop || return 1\n"
    "  pc 15 \"the public product list did not answer, or carries a blank identifier, a private field or the seller flag\" public_json_is_clean || return 1\n"
    "  pc 16 \"the Merchant feed is incomplete or carries an empty barcode or model number\" feed_is_complete || return 1\n"
    "  pc 17 \"a private file or the download guard changed\" private_files_stay_private || return 1\n"
    "  pc 18 \"the shop page or one of its files is not served as released\" storefront_checks || return 1\n"
    "  pc 19 \"the seller route is not switched off\" seller_route_is_off || return 1\n"
    "  pc 20 \"the Deals offers still carry a shop name, or did not answer\" recommendations_name_no_shop || return 1\n"
    "  pc 21 \"the dealer settings route did not answer 401 without a session\" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1\n"
)


def derive_deploy() -> str:
    t = derive_trust.derive_deploy()
    t = between(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223)", "# Run only with the owner's exact", HEADER, "header")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "checks")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.",
                "private_files_stay_private() {", POST_HELPERS, "post helpers")
    # this release does not replace the admin page or admin.js: they are only checked to be served
    for number, what, old_line, new_line in (
            (4, "the admin page", 'served_matches http://127.0.0.1:8081/ admin/admin/index.html', 'wait_code 200 http://127.0.0.1:8081/'),
            (5, "admin.js", 'served_matches http://127.0.0.1:8081/admin.js admin/admin/admin.js', 'wait_code 200 http://127.0.0.1:8081/admin.js')):
        t = once(t, old_line, new_line, f"pc {number}")
    t = once(t, "the admin service does not serve the new index.html", "the admin service does not serve its page", "pc 4 text")
    t = once(t, "the admin service does not serve the new admin.js", "the admin service does not serve admin.js", "pc 5 text")
    start = t.index('  pc 14 "the database lacks')
    end = t.index('}\nrestore_snapshot() {')
    t = t[:start] + POST_CHECKS_TAIL + t[end:]
    t = once(t, 'pass "the two new tables and the trust-information round trip worked on a copy of backup $backup_stamp"',
             'pass "the new code worked on a copy of backup $backup_stamp: no shop field in a product answer, list unchanged, no row changed"', "pass text")
    t = once(t, "database_tables_added=authorised_dealer_settings,product_trust_info", "database_changed=no", "pass line")
    # the names of this release
    t = t.replace("TRUST", "SELLER").replace("v4y-trust", "v4y-seller")
    return t


def derive_preflight() -> str:
    t = derive_trust.derive_preflight()
    t = once(t, "# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): READ-ONLY production preflight.",
             "# Vibe4You: no shop name, address or phone on product pages (V4Y-SELLER-20261224): READ-ONLY production preflight.", "header")
    t = once(t, 'echo "INFO  the deploy adds two empty tables (authorised_dealer_settings, product_trust_info), tried first on a copy of the fresh backup"',
             'echo "INFO  the deploy changes NO table, row or setting; the new code is tried first on a copy of the fresh backup"', "info db")
    t = once(t, 'echo "INFO  9 replaced files (public: serve.py, styledash_shops.py, styledash_reviews.py, index.html; admin: serve.py, styledash_shops.py, styledash_reviews.py, admin.js, index.html); 56 shop page files added"',
             'echo "INFO  5 replaced files (public: serve.py, styledash_shops.py, recommendations.py, index.html; admin: styledash_shops.py); 57 shop page files added (the old ones stay)"', "info files")
    t = t.replace("TRUST", "SELLER").replace("v4y-trust", "v4y-seller")
    return t


if __name__ == "__main__":
    derive_deploy()
    derive_preflight()
