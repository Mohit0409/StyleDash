#!/usr/bin/env python3
"""Derives the WATCHIDS deploy and preflight templates from the ADMR2 templates in base/ by exact-match edits.

    python -I -B derive_templates.py        writes templates/WATCHIDS_DEPLOY.template.sh and WATCHIDS_PREFLIGHT.template.sh

Every edit must match exactly once; the pinned base files must be the ones that were reviewed and deployed on 21 Dec.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE / "base"
OUT = HERE / "templates"
PINS = {
    "ADMR2_DEPLOY.template.sh": "7d481238d2bff354",
    "ADMR2_PREFLIGHT.template.sh": "c0984f7c3b15ed48",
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


HEADER = """# Vibe4You barcode and model number for products, watch title cleanup (V4Y-WATCHIDS-20261222): guarded deploy and rollback.
# Derived by exact-match edits from the 21 December admin release script (ADMR2). Installs on top of that release.
# Replaces 8 files with their manifest rows: public serve.py, seo_catalog.py, styledash_shops.py and watch_seo_titles.json;
# admin serve.py, styledash_shops.py, admin.js and the admin page. Nothing is added.
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards (r2), so a rollback after a crashed public service cannot leave the tunnel down.
# Starting the new code adds two empty columns to the product table (gtin, mpn) and records schema marker 13. The change is
# first tried on a COPY of the fresh backup with the new code of both services. No order, invoice, price or product value
# is edited by the deploy. A rollback restores code only: the two columns stay (the old code ignores them).
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
"""

PUBLIC_RESTART = """# The public service must be restarted to load the new code (customers wait a few seconds).
# WATCHIDS r2: the tunnel unit follows the public service, but starting a STOPPED or FAILED public service does NOT start the
# tunnel again (the 16 December manual-link attempts left it down; its r3 added this step). So after the public service is
# healthy the tunnel is started explicitly (idempotent) and must stay active for three checks in a row. This also covers the
# automatic rollback after a public service that crashed on the new code.
tunnel_steady() {
  local attempt streak=0
  for attempt in $(seq 1 30); do
    if systemctl is-active --quiet "$TUNNEL_UNIT"; then
      streak=$((streak + 1))
      [ "$streak" -ge 3 ] && return 0
    else
      streak=0
    fi
    sleep 1
  done
  return 1
}
tunnel_start() {
  systemctl start "$TUNNEL_UNIT" || { printf 'TUNNEL_START_FAILED: systemctl start %s\n' "$TUNNEL_UNIT" >&2; return 1; }
  tunnel_steady || { printf 'TUNNEL_START_FAILED: %s did not stay active\n' "$TUNNEL_UNIT" >&2; return 1; }
}
public_restart() {
  systemctl restart "$PUBLIC_UNIT" || return 1
  systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  local attempt
  for attempt in 1 2 3; do  # up to about 90 seconds for the storefront to load its catalogue
    if wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health; then
      tunnel_start
      return $?
    fi
    systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  done
  return 1
}
"""

CHECKS = r"""syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/styledash_shops.py" \
    "$extracted/server/serve.py" "$extracted/server/seo_catalog.py" "$extracted/server/styledash_shops.py" || return 1
  "$APP_ROOT/venv/bin/python" -I -B -c 'import json,sys;json.load(open(sys.argv[1], encoding="utf-8"))' "$extracted/server/watch_seo_titles.json"
}
import_check_candidate() {
  local extracted="$1" marker
  # both candidate servers import with the candidate shop code against the LIVE modules. Reads only (-B).
  # The live folder is searched AFTER the standard library.
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import styledash_shops
assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep), styledash_shops.__file__
assert callable(styledash_shops.normalize_gtin) and callable(styledash_shops.ShopWorkflow.admin_set_product_identifiers)
if role == "server":
    import seo_catalog
    assert os.path.realpath(seo_catalog.__file__).startswith(os.path.realpath(extracted) + os.sep), seo_catalog.__file__
    assert seo_catalog.valid_gtin("4006381333931") and not seo_catalog.valid_gtin("4006381333930")' "$extracted" "$APP_ROOT" server || return 1
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, sys
extracted, app = sys.argv[1], sys.argv[2]
sys.path.insert(0, extracted + "/admin")
sys.path.append(app + "/admin")
spec = importlib.util.spec_from_file_location("v4y_candidate_admin", extracted + "/admin/serve.py")
admin = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = admin
spec.loader.exec_module(admin)' "$extracted" "$APP_ROOT" || return 1
  for marker in 'edit-product-identifiers' '/api/admin/shop-products/' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'WATCHIDS_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- '/admin.js?v=watch-ids-20261222-r1' "$extracted/admin/admin/index.html" || { printf 'WATCHIDS_IMPORT_CHECK=FAIL the admin page does not name the new admin.js\n' >&2; return 1; }
  grep -qF -- '/identifiers' "$extracted/admin/serve.py" || { printf 'WATCHIDS_IMPORT_CHECK=FAIL admin serve.py lacks the identifiers route\n' >&2; return 1; }
  grep -qF -- 'product_gtin' "$extracted/server/serve.py" || { printf 'WATCHIDS_IMPORT_CHECK=FAIL public serve.py lacks the barcode feed code\n' >&2; return 1; }
}
# WATCHIDS: the two new columns are added to a COPY of the backup taken moments ago, with the new code of both services,
# before anything live is touched. Prints counts only, never a product or customer value. The barcode round trip runs on
# the copy and is discarded with it.
migration_check() {
  local extracted="$1" source="$2" role
  for role in server admin; do
    install -m 0600 -- "$source" "$extracted/rehearsal.db" || return 1
    "$APP_ROOT/venv/bin/python" -I -B -c 'import os, sqlite3, sys
from pathlib import Path
extracted, app, db_path, role = sys.argv[1:5]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import styledash_shops
    assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep)
    raw = sqlite3.connect(db_path)
    before = raw.execute("SELECT COUNT(*) FROM shop_product_submissions").fetchone()[0]
    published_before = raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE status=?", ("PUBLISHED",)).fetchone()[0]
    columns_before = {r[1] for r in raw.execute("PRAGMA table_info(shop_product_submissions)")}
    # A backup taken after an earlier attempt that was rolled back already has the columns, perhaps with saved values. That is
    # fine: starting the new code must then change nothing, and every saved value must still be there afterwards.
    saved_before = {name: raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE LENGTH(TRIM(" + name + ")) > 0").fetchone()[0] for name in ("gtin", "mpn") if name in columns_before}
    raw.close()
    store = styledash_shops.ShopWorkflow(Path(db_path))
    store = styledash_shops.ShopWorkflow(Path(db_path))  # a second start must change nothing
    raw = sqlite3.connect(db_path)
    info = {r[1]: r for r in raw.execute("PRAGMA table_info(shop_product_submissions)")}
    assert "gtin" in info and "mpn" in info and info["gtin"][3] == 0 and info["mpn"][3] == 0
    assert raw.execute("SELECT COUNT(*) FROM shop_product_submissions").fetchone()[0] == before
    saved_after = {name: raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE LENGTH(TRIM(" + name + ")) > 0").fetchone()[0] for name in ("gtin", "mpn")}
    assert saved_after == {name: saved_before.get(name, 0) for name in ("gtin", "mpn")}, "starting the new code changed a saved barcode or model number"
    assert raw.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version=13").fetchone()[0] == 1
    admins = [r[0] for r in raw.execute("SELECT id FROM admin_users WHERE is_active=1 ORDER BY id")]
    pids = [r[0] for r in raw.execute("SELECT id FROM shop_product_submissions WHERE status=? AND id NOT IN (SELECT product_id FROM admin_removed_shop_products) ORDER BY id", ("PUBLISHED",))]
    raw.close()
    # Only the shop builds public products. The admin code never does, and its category rules are older than the shop, so it
    # would refuse live products (for example Toys and Games) that the live admin never loads. The admin is tried on its own setter.
    public = store.list_published_products() if role == "server" else None
    if public is not None:
        assert all(isinstance(p.get(k, "x"), str) and p.get(k, "x").strip() for p in public for k in ("gtin", "mpn")), "a blank value leaked into the public product"
    returned = len(public) if public is not None else "n/a"
    if role == "admin":
        assert admins and pids, "no admin or published product to try the barcode on"
        pid = pids[0]
        shown = store.admin_set_product_identifiers(admins[0], pid, "4006381333931", "WATCHIDS-CHECK")
        assert shown["gtin"] == "4006381333931" and shown["mpn"] == "WATCHIDS-CHECK"
        store.admin_set_product_identifiers(admins[0], pid, "", "")
        raw = sqlite3.connect(db_path)
        stored = raw.execute("SELECT gtin, mpn FROM shop_product_submissions WHERE id=?", (pid,)).fetchone()
        raw.close()
        assert stored == (None, None), "clearing the barcode and model number did not empty them"
        try:
            store.admin_set_product_identifiers(admins[0], pid, "4006381333930", None)
        except Exception as error:
            assert getattr(error, "code", "") == "invalid_product_identifier"
        else:
            raise AssertionError("a wrong check digit was accepted")
except Exception as error:
    print("WATCHIDS_MIGRATION_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"WATCHIDS_MIGRATION_CHECK=OK role={role} products={before} published={published_before} public_returned={returned} columns_present_before={len(saved_before)} saved_values_kept={sum(saved_after.values())}")' \
      "$extracted" "$APP_ROOT" "$extracted/rehearsal.db" "$role" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
    rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
  done
}
"""

POST_CHECKS = r"""# All loopback, all read-only: every admin API request here is refused before anything is read.
db_has_identifier_columns() {
  python3 -I - "$DATA_ROOT/styledash.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=30)
try:
    columns = {row[1] for row in db.execute("PRAGMA table_info(shop_product_submissions)")}
    assert {"gtin", "mpn"} <= columns
    assert db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version=13").fetchone()[0] == 1
finally:
    db.close()
PY
}
public_json_has_no_blank_identifiers() {
  local body
  body="$(curl -sS --connect-timeout 2 --max-time 90 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/shop-products/published 2>/dev/null)" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"gtin":""'*|*'"mpn":""'*|*'"gtin":null'*|*'"mpn":null'*) return 1 ;; esac
}
feed_is_complete() {
  local body count
  body="$(curl -sS --connect-timeout 2 --max-time 120 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/google-merchant-feed.xml 2>/dev/null)" || return 1
  case "$body" in *'</rss>'*) ;; *) return 1 ;; esac
  count="$(grep -o '<item>' <<<"$body" | wc -l || true)"
  [ "$count" -ge 1000 ] || return 1
  case "$body" in *'<g:gtin></g:gtin>'*|*'<g:mpn></g:mpn>'*) return 1 ;; esac
}
private_files_stay_private() {
  local relative
  for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py; do
    [ "$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080/$relative")" = 404 ] || return 1
  done
  # the backslash bypass of the download guard stays closed (--path-as-is: curl must not tidy the address)
  for relative in 'serve.py/a%5C..%5C../..' 'a%5Cb/../watch_seo_titles.json'; do
    [ "$(http_code --path-as-is -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080/$relative")" = 404 ] || return 1
  done
}
post_checks() {
  pc 1 "the admin service is not active" systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  pc 2 "admin /api/admin/me did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  pc 3 "the barcode route did not answer 401 without a session" wait_code 401 -X PATCH -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/shop-products/check/identifiers || return 1
  pc 4 "the admin service does not serve the new index.html" served_matches http://127.0.0.1:8081/ admin/admin/index.html || return 1
  pc 5 "the admin service does not serve the new admin.js" served_matches http://127.0.0.1:8081/admin.js admin/admin/admin.js || return 1
  pc 6 "the admin service is not listening on 127.0.0.1:8081 only" admin_loopback_only || return 1
  pc 7 "public /api/health did not answer 200" wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
  pc 8 "public /api/health JSON was not ok" health_json_ok || return 1
  pc 9 "public site exposed /admin (expected 404)" wait_code 404 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/admin || return 1
  pc 10 "public site exposed the barcode route (expected 404)" wait_code 404 -X PATCH -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/admin/shop-products/check/identifiers || return 1
  pc 11 "the public service is not active" systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  pc 12 "the tunnel is not active, or did not stay active for three checks" tunnel_steady || return 1
  pc 13 "the public service did not restart onto the new code" not_same_pid "$PUBLIC_UNIT" "$public_pid_before" || return 1
  pc 14 "the product table lacks the new columns or the schema marker" db_has_identifier_columns || return 1
  pc 15 "the public product list did not answer, or carries a blank barcode or model number" public_json_has_no_blank_identifiers || return 1
  pc 16 "the Merchant feed is incomplete or carries an empty barcode or model number" feed_is_complete || return 1
  pc 17 "a private file or the download guard changed" private_files_stay_private || return 1
}
"""


def derive_deploy() -> str:
    t = read("ADMR2_DEPLOY.template.sh")
    t = between(t, "# Vibe4You admin Orders round 2 fixes", '# Run only with the owner', HEADER, "header")
    t = once(t, "admin_stopped=0\ncompleted=0\n", "admin_stopped=0\npublic_restarted=0\ncompleted=0\n", "variables")
    t = once(t, "# Data guard (unchanged from the R-OD1 package", PUBLIC_RESTART + "# Data guard (unchanged from the R-OD1 package", "public_restart")
    t = once(t, 'mkdir -m 700 -- "$snapshot" "$snapshot/admin" "$snapshot/admin/admin" "$snapshot/.migration"',
             'mkdir -m 700 -- "$snapshot" "$snapshot/admin" "$snapshot/admin/admin" "$snapshot/server" "$snapshot/.migration"', "snapshot dirs")
    t = between(t, "syntax_check_candidate() {", "reference_check_candidate() {", CHECKS, "candidate checks")
    t = once(t, "same_pid() { [ \"$(systemctl show \"$1\" -p MainPID --value)\" = \"$2\" ]; }\n",
             "not_same_pid() { [ -n \"$2\" ] && [ \"$2\" != 0 ] && [ \"$(systemctl show \"$1\" -p MainPID --value)\" != \"$2\" ]; }\n", "not_same_pid")
    t = between(t, "# All loopback, all read-only: every admin API request here is refused before anything is read.\npost_checks() {",
                "restore_snapshot() {", POST_CHECKS, "post checks")
    t = once(t, '  fsync_path "$APP_ROOT/admin/admin" || return 1\n}', '  fsync_path "$APP_ROOT/admin/admin" || return 1\n  fsync_path "$APP_ROOT/server" || return 1\n}', "fsync server")
    t = once(t, "  systemctl is-active --quiet \"$ADMIN_UNIT\" || return 1\n  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1\n  wait_code 200 -H",
             "  systemctl is-active --quiet \"$ADMIN_UNIT\" || return 1\n  systemctl is-active --quiet \"$PUBLIC_UNIT\" || return 1\n  tunnel_steady || return 1\n  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1\n  wait_code 200 -H", "verify restored: public active")
    t = once(t, "    elif ! verify_restored_snapshot \"$snapshot\"; then",
             "    elif [ \"$public_restarted\" -eq 1 ] && ! public_restart; then\n      printf 'ADMR2_AUTO_ROLLBACK=INCOMPLETE reason=restored_public_failed snapshot=%s\\n' \"$snapshot\" >&2\n    elif ! verify_restored_snapshot \"$snapshot\"; then", "rollback public restart")
    t = once(t, "printf 'ADMR2_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED public_service_and_tunnel_not_touched=yes\\n' >&2",
             "printf 'ADMR2_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED tunnel_follows_the_public_service=yes public_restarted_onto_new_code=%s\\n' \"$public_restarted\" >&2", "manual recovery text")
    t = once(t, '  orders_check_candidate "$tmp" || die "the new list rules fail on the live orders; nothing was changed"\n', "", "no orders check")
    t = once(t, 'import_check_candidate "$tmp" || die "candidate admin server cannot be imported against the live tree"',
             'import_check_candidate "$tmp" || die "a candidate server cannot be imported against the live tree"', "import check text")
    t = once(t, '  pass "fresh local, primary and secondary backup snapshot $backup_stamp"\n',
             '  pass "fresh local, primary and secondary backup snapshot $backup_stamp"\n'
             '  migration_check "$tmp" "$BACKUP_ROOT/$backup_stamp/styledash.db" || die "the new product code failed on a copy of the backup; nothing was changed"\n'
             '  pass "the product columns and the barcode round trip worked on a copy of backup $backup_stamp"\n', "migration call")
    t = once(t, 'pass "admin service stopped (the public service and the tunnel are not restarted)"',
             'pass "admin service stopped (the public service keeps serving until its own restart)"', "stop text")
    t = once(t, '  admin_start || die "admin service did not restart healthy"\n  pass "admin service restarted on the new code"\n',
             '  public_restarted=1\n  public_restart || die "public service did not restart healthy on the new code"\n'
             '  [ "$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)" != "$public_pid_before" ] || die "the public service did not restart onto the new code"\n'
             '  pass "public service restarted on the new code and answers its health check"\n'
             '  admin_start || die "admin service did not restart healthy"\n  pass "admin service restarted on the new code"\n', "restart both")
    t = once(t, "records_lost=no database_changed_by_deploy=no\\n'", "records_lost=no database_columns_added=gtin,mpn orders_changed=no product_values_changed=no\\n'", "success line")
    t = once(t, '  admin_start || die "admin service did not restart healthy after rollback"\n',
             '  admin_start || die "admin service did not restart healthy after rollback"\n  public_restarted=1\n  public_restart || die "public service did not restart healthy after rollback"\n', "rollback restart")
    t = once(t, "  public_pid_before=\"$(systemctl show \"$PUBLIC_UNIT\" -p MainPID --value)\"\n  tmp=\"$(mktemp -d /var/tmp/v4y-admr2-rollback", "  tmp=\"$(mktemp -d /var/tmp/v4y-admr2-rollback", "rollback pid line")
    t = t.replace("ADMR2", "WATCHIDS").replace("admr2", "watchids")
    for left in ("round 2", "Orders round"):
        if left in t:
            stop(f"leftover text: {left}")
    return t


def derive_preflight() -> str:
    t = read("ADMR2_PREFLIGHT.template.sh")
    t = once(t, "# Vibe4You admin Orders round 2 fixes (V4Y-ADMR2-20261219): READ-ONLY production preflight.",
             "# Vibe4You barcode and model number, watch titles (V4Y-WATCHIDS-20261222): READ-ONLY production preflight.", "title")
    t = between(t, 'echo "INFO  run-admin.sh verifies', '[ ! -e /run/v4y-admr2.lock ]',
                'echo "INFO  run-admin.sh verifies the WHOLE integrity manifest at every admin start: files and manifest rows must change together"\n'
                'echo "INFO  the deploy adds two empty columns (gtin, mpn) to the product table, tried first on a copy of the fresh backup"\n'
                'echo "INFO  BOTH services restart: public first, then admin; the tunnel follows the public service"\n'
                'echo "INFO  8 replaced files (public: serve.py, seo_catalog.py, styledash_shops.py, watch_seo_titles.json; admin: serve.py, styledash_shops.py, admin.js, index.html); nothing added"\n', "info lines")
    t = once(t, "[ ! -e /run/v4y-admr2.lock ]", "[ ! -e /run/v4y-watchids.lock ]", "lock")
    t = t.replace("ADMR2", "WATCHIDS")
    return t


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    (OUT / "WATCHIDS_DEPLOY.template.sh").write_bytes(derive_deploy().encode("utf-8"))
    (OUT / "WATCHIDS_PREFLIGHT.template.sh").write_bytes(derive_preflight().encode("utf-8"))
    print("templates written")
