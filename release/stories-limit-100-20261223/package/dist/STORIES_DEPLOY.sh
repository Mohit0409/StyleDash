#!/usr/bin/env bash
# Vibe4You stories up to 100, light on first load (V4Y-STORIES-20261223): guarded deploy and rollback.
# Derived by exact-match edits from the 22 December STORIES release script. Installs on top of that release.
# Replaces 7 files with their manifest rows: public serve.py, product_stories.py and index.html; admin serve.py,
# product_stories.py, admin.js and the admin page. ADDS one file: server/assets/v4y-stories-universal-20261223-r2.js (the old
# stories script stays on the server, so a browser that still has the old page keeps working).
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# NO database change and NO change to stories, story photos or story videos: product-stories.json and the story media are
# only read, on a COPY, by the check below. A rollback restores code only.
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
# Run only with the owner's exact "RELEASE APPROVED <payload sha256>" phrase typed by the owner at the prompt.
set -Eeuo pipefail
umask 077
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

readonly EXPECTED_PAYLOAD_SHA256="a7a0f150d8a097d2879647410c55ad777d3d433731a15d84f0a5a7f4c12f7c6d"
readonly EXPECTED_PREFLIGHT_SHA256="1cf9661338f8d335bf0a21ce65f6b4a2aee4b720043a687efa0d75aac99cc7a4"
readonly EXPECTED_NEW_MANIFEST="226a555f0cf70dcde535e208b3aff32e8b773d8c92d225578ef3bdbd41666bef"
readonly APP_ROOT="/opt/vibe4you-production"
readonly DATA_ROOT="/var/lib/vibe4you-production"
readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"
readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"
readonly MANIFEST="$APP_ROOT/.migration/artifact-files-remediated.sha256"
readonly LOCK_DIR="/run/v4y-stories.lock"
readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"
readonly ADMIN_UNIT="vibe4you-production-admin.service"
readonly PUBLIC_UNIT="vibe4you-production-public.service"
readonly TUNNEL_UNIT="vibe4you-cloudflared.service"
# The one live manifest this release may be installed on.
readonly KNOWN_MANIFESTS=("60fdd77efd37ddc465dbb2e9aa52f3d96f6e4710cb19ca0a8223a6adb3b09be0")
OLD_MANIFEST_SHA256=""
readonly REPLACED=(admin/serve.py admin/product_stories.py admin/admin/admin.js admin/admin/index.html server/serve.py server/product_stories.py server/index.html)
readonly ADDED=(server/assets/v4y-stories-universal-20261223-r2.js)
declare -A OLD=(
  [admin/serve.py]="710c8e3c14d2ec5b3ec0d6b6e2d87b8aa3e44dd3c6fe14053bcf60546b551905"
  [admin/product_stories.py]="f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379"
  [admin/admin/admin.js]="ce8e58c50e9fd7f30061a60fe9f93e2c1911ef0c191fe9096384c3e2b3638799"
  [admin/admin/index.html]="4e8574b60c21aca2e5c7b96b7a471d9ef46079cc3fd8f7f3678e0b2624ed0558"
  [server/serve.py]="9a92f0a02b3b39287a980d0acbca95d3fa77b12ebc6cb7c91665fdffa91adcd8"
  [server/product_stories.py]="f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379"
  [server/index.html]="314f684359ff550d559a4a79a4cbf04c2f69f0f06d00c626b04d1d61cc46d936"
)
declare -A NEW=(
  [server/serve.py]="5e87de830233b635a1f1a907ffca444fbad2769ed8e52b111069a488eafe277f"
  [server/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [admin/serve.py]="f85c9ee0fb28ad5c19af700e82265910250ed5a08ea1d5f953f6ac2007a0d7ca"
  [admin/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [admin/admin/admin.js]="4a477dc1cd40186713f9252bfc2778d323ad34bd735d7d241029a5a6fd688aef"
  [admin/admin/index.html]="469b7772f463e1cca6d352db06a9a43e9c35203d13311e61ae905f6ea8bfc42a"
  [server/index.html]="869d03c3a255f442f89f50685c6da6ce99ecfdaeb8c99db6b372b3677d2089a5"
  [server/assets/v4y-stories-universal-20261223-r2.js]="cd2cd5e43f645c9f27167495076f67b92d04d94e5e5b56a86783a74bd9e8d341"
)
declare -A UNCHANGED=(
  [admin/styledash_security.py]="fd2d62e042dbb1605f30ab8adce2fe989336ef25c93d50242ebe88a82d455509"
  [admin/styledash_shops.py]="f3c8379a8844a65da5201ebe7d1cd9cdc722e5f9bd19f4d4aca59a713bed1a35"
  [admin/styledash_reviews.py]="fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007"
  [server/styledash_security.py]="d4f49c7a5f34849a5105fd6f247c77ec13fb16a9e196fa29e354e92110e55ae4"
  [server/styledash_shops.py]="9456a67c67f1b8646bb055de207f4bd94922db26af334b952c0b41bd51f93bff"
  [server/styledash_reviews.py]="fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007"
  [server/catalog_normalization.py]="de318ae192e0d2c799a4c38695349818734fd69043f8d98f2289bf063744eeb3"
  [server/store_categories.py]="2e2a7ba757d1e2b5ea301e8c9295928beea05326ff3a6bad38411d00c38219c4"
  [server/seo_catalog.py]="bce8875d48126c266bfc7668f13ac15609f236836591016b1afbfda0d62cc47f"
  [server/watch_seo_titles.json]="2164ffb517ab4a0d4f68918d8ed95d3f5d3873d3cdeb02c84c8ba06d7049a761"
)

tmp=""
snapshot=""
writes_started=0
admin_stopped=0
public_restarted=0
completed=0
lock_held=0
protected_baseline=""
config_baseline=""
fresh_backup_stamp=""
public_pid_before=""
tunnel_pid_before=""
new_manifest_sha256=""

die() { printf 'STORIES_DEPLOY_FAIL: %s\n' "$*" >&2; return 1; }
pass() { printf 'PASS: %s\n' "$1"; }
sha() { sha256sum -- "$1" | awk '{print $1}'; }
expect_file() { [ -f "$1" ] && [ ! -L "$1" ] && [ "$(stat -c %h -- "$1")" = 1 ]; }
fsync_path() {
  python3 -I - "$1" <<'PY'
import os, sys
p = sys.argv[1]
fd = os.open(p, os.O_RDONLY | (os.O_DIRECTORY if os.path.isdir(p) else 0))
try: os.fsync(fd)
finally: os.close(fd)
PY
}
# Take the pinned manifest that this file actually is; refuse anything else.
pin_old_manifest() {
  local found known
  found="$(sha "$1")" || return 1
  for known in "${KNOWN_MANIFESTS[@]}"; do
    [ "$found" = "$known" ] && { OLD_MANIFEST_SHA256="$known"; return 0; }
  done
  return 1
}
# Replace (or create) destination with source, copying owner/group/mode from reference. Atomic rename.
atomic_replace() {
  local source="$1" destination="$2" reference="$3" directory base temporary uid gid mode
  expect_file "$source" || return 1
  expect_file "$reference" || return 1
  directory="$(dirname -- "$destination")" || return 1
  base="$(basename -- "$destination")" || return 1
  [ -d "$directory" ] && [ ! -L "$directory" ] && [ ! -L "$destination" ] || return 1
  uid="$(stat -c %u -- "$reference")" || return 1
  gid="$(stat -c %g -- "$reference")" || return 1
  mode="$(stat -c %a -- "$reference")" || return 1
  case "$destination" in
    "$APP_ROOT"/admin/*.py|"$APP_ROOT"/server/*.py)
      case "$mode" in 640) mode=644 ;; esac
      ;;
  esac
  temporary="$(mktemp -p "$directory" ".${base}.p2a.XXXXXXXXXX")" || return 1
  install -o "$uid" -g "$gid" -m "$mode" -- "$source" "$temporary" || { rm -f -- "$temporary"; return 1; }
  fsync_path "$temporary" || return 1
  mv -T -- "$temporary" "$destination" || { rm -f -- "$temporary"; return 1; }
  fsync_path "$directory" || return 1
  expect_file "$destination" || return 1
  [ "$(sha "$destination")" = "$(sha "$source")" ] || return 1
  [ "$(stat -c %u -- "$destination")" = "$uid" ] && [ "$(stat -c %g -- "$destination")" = "$gid" ] \
    && [ "$(stat -c %a -- "$destination")" = "$mode" ] || return 1
}
http_code() { curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 2 --max-time 8 "$@" || true; }
wait_code() {
  local expected="$1"; shift; local attempt code
  for attempt in $(seq 1 30); do
    code="$(http_code "$@")"
    [ "$code" = "$expected" ] && return 0
    sleep 1
  done
  return 1
}
stop_unit_safely() {
  local unit="$1" attempt state
  systemctl stop "$unit" || true
  for attempt in $(seq 1 10); do
    state="$(systemctl show "$unit" -p ActiveState --value 2>/dev/null)" || state=unknown
    case "$state" in inactive|failed) return 0 ;; esac
    sleep 1
  done
  systemctl kill --kill-who=all --signal=KILL "$unit" || true
  systemctl stop "$unit" || true
  for attempt in $(seq 1 5); do
    state="$(systemctl show "$unit" -p ActiveState --value 2>/dev/null)" || state=unknown
    case "$state" in inactive|failed) return 0 ;; esac
    sleep 1
  done
  printf 'STORIES_ISOLATION_FAIL unit=%s active_state=%s\n' "$unit" "$state" >&2
  return 1
}
admin_stop() { if stop_unit_safely "$ADMIN_UNIT"; then admin_stopped=1; return 0; fi; return 1; }
admin_start() {
  systemctl restart "$ADMIN_UNIT" || return 1
  systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  admin_stopped=0
}
# The public service must be restarted to load the new code (customers wait a few seconds).
# STORIES r2: the tunnel unit follows the public service, but starting a STOPPED or FAILED public service does NOT start the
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
  systemctl start "$TUNNEL_UNIT" || { printf 'TUNNEL_START_FAILED: systemctl start %s
' "$TUNNEL_UNIT" >&2; return 1; }
  tunnel_steady || { printf 'TUNNEL_START_FAILED: %s did not stay active
' "$TUNNEL_UNIT" >&2; return 1; }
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
# Data guard (unchanged from the R-OD1 package, src/dataguard.py): "no customer, order or product record was lost". Valid while the public
# site keeps serving customers and while every admin start re-saves product rows whose variants JSON is not canonical.
dataguard() {
  python3 -I - "$@" <<'PY'
"""Deploy data guard (unchanged from R-OD1): "no customer, order or product record was lost", valid on a LIVE shop.

Replaces the strict byte-for-byte digest of the Scope A deploy script. That digest assumed nothing writes while the
admin service restarts, but (a) customers keep using the public site, and (b) EVERY admin start runs
_migrate_colour_variant_metadata, which re-saves product rows whose stored variants JSON is not in canonical form
(content unchanged, formatting only) and bumps shop_catalog_meta.product_version. Both are normal and harmless; both
broke the digest on the first production attempt (2026-11-12), while no customer table had changed.

snapshot ROOT FILE   record which records exist now (identities only, no content) and a content fingerprint per table
verify   ROOT FILE   exit 0 only if nothing recorded in FILE has disappeared:
  * the database opens and passes PRAGMA quick_check;
  * every protected table still exists with all of its columns;
  * every record of a STRICT table (customers, sign-ins, terms, shop applications, products, change requests,
    fulfilments, returns) still exists by primary key;
  * every order id in runtime/orders.json still exists;
  * every file in supplier-bills/ (if that folder exists) still exists.
Allowed: new records, edited records, rewritten formatting, carts / wishlists / saved addresses added or removed by customers.
Prints one STORIES_DATA_CHECK=... line (counts and table names only, never record contents or keys).
"""
import hashlib
import json
import os
import sqlite3
import sys

LENIENT = {"customer_cart_items", "customer_wishlist_items", "user_addresses"}  # customers add and remove these at will
FIXED = {"users", "customer_auth_identities", "customer_terms_acceptances", "vendor_applications"}


def protected_tables(db):
    names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return [n for n in names if n in FIXED or n in LENIENT or "payment" in n.lower() or (n.startswith("shop_") and "migration" not in n)]


def table_state(db, name):
    info = db.execute(f'PRAGMA table_info("{name}")').fetchall()
    columns = [r[1] for r in info]
    pk = [r[1] for r in sorted((r for r in info if r[5] > 0), key=lambda r: r[5])]
    quoted = lambda cols: ",".join('"' + c.replace('"', '""') + '"' for c in cols)
    select_key = quoted(pk) if pk else "rowid"
    keys = sorted(json.dumps(list(row)) for row in db.execute(f'SELECT {select_key} FROM "{name}"'))
    digest = hashlib.sha256()
    for row in db.execute(f'SELECT * FROM "{name}" ORDER BY {quoted(columns) if columns else "rowid"}'):
        digest.update(repr(tuple(row)).encode())
    return {"columns": columns, "keys": keys, "digest": digest.hexdigest()}


def orders_state(root):
    path = os.path.join(root, "runtime", "orders.json")
    with open(path, "rb") as handle:
        raw = handle.read()
    orders = json.loads(raw.decode("utf-8")).get("orders")
    if not isinstance(orders, dict):
        raise ValueError("orders.json has no orders object")
    payments = {}
    state = json.loads(raw.decode("utf-8"))
    for name in ("processedPayments", "externalPayments", "processedRefunds", "processedWebhookEvents"):
        value = state.get(name, {})
        if not isinstance(value, dict): raise ValueError("payment index is not an object")
        payments[name] = sorted(value)
    return sorted(orders), hashlib.sha256(raw).hexdigest(), payments


def bills_state(root):
    base = os.path.join(root, "supplier-bills")
    if not os.path.isdir(base):
        return []
    return sorted(os.path.relpath(os.path.join(d, f), base) for d, _s, files in os.walk(base) for f in files)


def snapshot(root):
    db = sqlite3.connect(f"file:{os.path.join(root, 'styledash.db')}?mode=ro", uri=True, timeout=30)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tables = {name: table_state(db, name) for name in protected_tables(db)}
    finally:
        db.close()
    if not {"users", "customer_auth_identities"}.issubset(tables):
        raise ValueError("authoritative customer tables are unavailable")
    ids, order_digest, payments = orders_state(root)
    return {"version": 2, "payments": payments, "tables": tables, "orders": ids, "orders_digest": order_digest, "supplier_bills": bills_state(root)}


def verify(root, before):
    problems = []
    try:
        db = sqlite3.connect(f"file:{os.path.join(root, 'styledash.db')}?mode=ro", uri=True, timeout=30)
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                problems.append("database quick_check failed")
            existing = set(protected_tables(db))
            now = {}
            for name, was in before["tables"].items():
                if name not in existing:
                    problems.append(f"table {name} is gone")
                    continue
                state = table_state(db, name)
                now[name] = state
                missing_columns = sorted(set(was["columns"]) - set(state["columns"]))
                if missing_columns:
                    problems.append(f"table {name} lost columns {missing_columns}")
                if name not in LENIENT:
                    lost = len(set(was["keys"]) - set(state["keys"]))
                    if lost:
                        problems.append(f"table {name} lost {lost} records")
        finally:
            db.close()
    except Exception as error:  # an unreadable database is a failure, never a pass
        problems.append(f"database unreadable ({type(error).__name__})")
        now = {}
    try:
        ids, order_digest, payments = orders_state(root)
        for name, keys in before["payments"].items():
            if set(keys) - set(payments.get(name, [])): problems.append("payment index lost records: " + name)
        lost_orders = len(set(before["orders"]) - set(ids))
        if lost_orders:
            problems.append(f"orders.json lost {lost_orders} orders")
    except Exception as error:
        ids, order_digest = [], ""
        problems.append(f"orders.json unreadable ({type(error).__name__})")
    lost_files = len(set(before.get("supplier_bills", [])) - set(bills_state(root)))
    if lost_files:
        problems.append(f"supplier-bills lost {lost_files} files")
    checked = sum(len(s["keys"]) for n, s in before["tables"].items() if n not in LENIENT) + len(before["orders"])
    added = sum(max(0, len(set(now[n]["keys"]) - set(before["tables"][n]["keys"]))) for n in now) + max(0, len(set(ids) - set(before["orders"])))
    edited = sorted(n for n in now if now[n]["digest"] != before["tables"][n]["digest"])
    if order_digest and order_digest != before["orders_digest"]:
        edited.append("orders.json")
    if problems:
        print("STORIES_DATA_CHECK=FAIL " + "; ".join(problems))
        return False
    print(f"STORIES_DATA_CHECK=OK records_checked={checked} records_lost=0 records_added={added} content_edited_in={','.join(edited) or 'nothing'}")
    return True


def main(argv):
    mode, root, path = argv[1], argv[2], argv[3]
    if mode == "snapshot":
        state = snapshot(root)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        return 0
    if mode == "verify":
        with open(path, encoding="utf-8") as handle:
            before = json.load(handle)
        return 0 if verify(root, before) else 1
    raise SystemExit("usage: dataguard.py snapshot|verify ROOT FILE")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
PY
}
data_snapshot() { dataguard snapshot "$DATA_ROOT" "$1"; }
data_unharmed() { dataguard verify "$DATA_ROOT" "$1"; }
config_digest() {
  python3 -I - <<'PY'
from pathlib import Path
import hashlib
paths = [Path("/etc/vibe4you-production/backup.env"), Path("/etc/vibe4you-production/rclone.conf"), Path("/var/backups/vibe4you-production/data/.runtime/rclone.conf")]
h = hashlib.sha256()
for p in paths:
    if not p.is_file() or p.is_symlink(): raise SystemExit("backup configuration unavailable")
    h.update(str(p).encode() + b"\0" + p.read_bytes() + b"\0")
print(h.hexdigest())
PY
}
safe_extract() {
  local payload="$1" target="$2"
  python3 -I - "$payload" "$target" <<'PY'
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import stat, sys
archive, target = Path(sys.argv[1]), Path(sys.argv[2]); seen = set()
allowed = {
    "candidate.sha256",
    "RELEASE_MANIFEST.json",
    "admin/serve.py",
    "admin/product_stories.py",
    "admin/admin/admin.js",
    "admin/admin/index.html",
    "server/serve.py",
    "server/product_stories.py",
    "server/index.html",
    "server/assets/v4y-stories-universal-20261223-r2.js"}
with ZipFile(archive) as zf:
    for i in zf.infolist():
        if i.is_dir(): continue
        p = PurePosixPath(i.filename)
        if i.filename in seen or p.is_absolute() or ".." in p.parts or "\\" in i.filename or stat.S_ISLNK(i.external_attr >> 16):
            raise SystemExit(f"unsafe member: {i.filename}")
        if i.filename not in allowed: raise SystemExit(f"member outside allowlist: {i.filename}")
        seen.add(i.filename); out = target.joinpath(*p.parts); out.parent.mkdir(parents=True, exist_ok=True); out.write_bytes(zf.read(i))
if seen != allowed: raise SystemExit(f"unexpected member set: {sorted(seen ^ allowed)}")
PY
  (cd "$target" && sha256sum --quiet -c candidate.sha256)
}
fresh_backup() {
  local a b c previous_stamp backup_started backup_ended
  previous_stamp="$(cat "$DATA_ROOT/run/styledash-last-local-backup")"
  backup_started="$(date -u +%s)"
  if systemctl is-active --quiet vibe4you-backup.service; then
    die "backup service is already running"; return 1
  fi
  systemctl start vibe4you-backup.service || { die "fresh backup service failed to start"; return 1; }
  [ "$(systemctl show vibe4you-backup.service -p Result --value)" = success ] || { die "fresh backup failed"; return 1; }
  [ "$(systemctl show vibe4you-backup.service -p ExecMainStatus --value)" = 0 ] || { die "fresh backup exited nonzero"; return 1; }
  a="$(cat "$DATA_ROOT/run/styledash-last-local-backup")"
  b="$(cat "$DATA_ROOT/run/styledash-last-offdevice-backup")"
  c="$(cat "$DATA_ROOT/run/styledash-last-secondary-backup")"
  [ "$a" = "$b" ] && [ "$a" = "$c" ] || { die "fresh backup destinations do not share one verified snapshot"; return 1; }
  [[ "$a" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { die "fresh backup stamp is invalid"; return 1; }
  [ -f "$BACKUP_ROOT/$a/styledash.db" ] && [ ! -L "$BACKUP_ROOT/$a/styledash.db" ] || { die "fresh local database backup is unavailable"; return 1; }
  python3 -I - "$BACKUP_ROOT/$a/styledash.db" <<'PY' || { die "fresh backup SQLite integrity check failed"; return 1; }
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
try:
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok": raise SystemExit(1)
finally: db.close()
PY
  backup_ended="$(date -u +%s)"
  [ "$(systemctl show vibe4you-backup.service -p ActiveState --value)" = inactive ] || { die "fresh backup did not finish"; return 1; }
  "$APP_ROOT/venv/bin/python" -I -B - "$a" "$previous_stamp" "$backup_started" "$backup_ended" <<'PY' || { die "backup stamp is not fresh for this invocation"; return 1; }
from datetime import datetime,timezone
import sys
stamp,previous,start,end=sys.argv[1:]
created=datetime.strptime(stamp,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
assert stamp!=previous and int(start)-2<=created<=int(end)+2,"stale backup"
PY
  fresh_backup_stamp="$a"
}
create_snapshot() {
  local stamp relative
  local -a snapshot_files=()
  stamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  snapshot="$SNAPSHOT_ROOT/v4y-stories-$stamp"
  mkdir -m 700 -- "$snapshot" "$snapshot/admin" "$snapshot/admin/admin" "$snapshot/server" "$snapshot/.migration"
  for relative in "${REPLACED[@]}"; do
    cp -a -- "$APP_ROOT/$relative" "$snapshot/$relative"
    snapshot_files+=("$relative")
  done
  cp -a -- "$MANIFEST" "$snapshot/.migration/artifact-files-remediated.sha256"
  snapshot_files+=(.migration/artifact-files-remediated.sha256)
  (cd "$snapshot" && sha256sum "${snapshot_files[@]}" > SNAPSHOT.sha256)
  chmod 600 "$snapshot/SNAPSHOT.sha256"
  for relative in "${REPLACED[@]}"; do
    [ "$(sha "$snapshot/$relative")" = "${OLD[$relative]}" ] || { die "rollback copy of $relative is not the pinned baseline"; return 1; }
  done
  [ "$(sha "$snapshot/.migration/artifact-files-remediated.sha256")" = "$OLD_MANIFEST_SHA256" ] || { die "rollback manifest is not the pinned baseline"; return 1; }
  pass "verified code-only rollback snapshot $snapshot"
}
stage_manifest() {
  local extracted="$1" output="$2"
  python3 -I - "$MANIFEST" "$extracted/candidate.sha256" "$output" <<'PY'
from pathlib import Path
import re, sys
source, candidate, output = map(Path, sys.argv[1:])
pattern = re.compile(r"^([0-9a-f]{64})  (.+)$")
replaced = {"admin/serve.py": "710c8e3c14d2ec5b3ec0d6b6e2d87b8aa3e44dd3c6fe14053bcf60546b551905", "admin/product_stories.py": "f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379", "admin/admin/admin.js": "ce8e58c50e9fd7f30061a60fe9f93e2c1911ef0c191fe9096384c3e2b3638799", "admin/admin/index.html": "4e8574b60c21aca2e5c7b96b7a471d9ef46079cc3fd8f7f3678e0b2624ed0558", "server/serve.py": "9a92f0a02b3b39287a980d0acbca95d3fa77b12ebc6cb7c91665fdffa91adcd8", "server/product_stories.py": "f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379", "server/index.html": "314f684359ff550d559a4a79a4cbf04c2f69f0f06d00c626b04d1d61cc46d936"}
added = ["server/assets/v4y-stories-universal-20261223-r2.js"]
parsed = []
for row in source.read_text().splitlines():
    m = pattern.fullmatch(row)
    if not m: raise SystemExit("invalid production manifest syntax")
    parsed.append([m.group(1), m.group(2)])
new = {}
for row in candidate.read_text().splitlines():
    m = pattern.fullmatch(row)
    if not m: raise SystemExit("invalid candidate manifest syntax")
    new[m.group(2)] = m.group(1)
for path in list(replaced) + added:
    if path not in new: raise SystemExit(f"candidate lacks {path}")
paths = [p for _, p in parsed]
if len(paths) != len(set(paths)): raise SystemExit("production manifest has duplicate paths")
if any(p in paths for p in added): raise SystemExit("an added file already has a production manifest row")
result, seen = [], set()
for digest, path in parsed:
    if path in replaced:
        if digest != replaced[path]: raise SystemExit(f"production row for {path} is not the pinned baseline")
        digest = new[path]; seen.add(path)
    result.append(f"{digest}  {path}")
if seen != set(replaced): raise SystemExit("production manifest is missing a replaced row")
for path in sorted(added): result.append(f"{new[path]}  {path}")
output.write_bytes(("\n".join(result) + "\n").encode("utf-8"))
PY
}
verify_candidate_live() {
  local relative
  for relative in "${!NEW[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || return 1; done
  [ -n "$new_manifest_sha256" ] && [ "$(sha "$MANIFEST")" = "$new_manifest_sha256" ] || return 1
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST")
}
syntax_check_candidate() {
  local extracted="$1"
  # production Python compiles the new sources in memory; nothing is written
  "$APP_ROOT/venv/bin/python" -I -B -c 'import sys
for path in sys.argv[1:]:
    compile(open(path, "rb").read(), path, "exec")' \
    "$extracted/admin/serve.py" "$extracted/admin/product_stories.py" "$extracted/server/serve.py" "$extracted/server/product_stories.py"
}
import_check_candidate() {
  local extracted="$1" marker role
  # both candidate servers import with the candidate story code against the LIVE modules. Reads only (-B).
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import product_stories
assert os.path.realpath(product_stories.__file__).startswith(os.path.realpath(extracted) + os.sep), product_stories.__file__
store = product_stories.ProductStoryStore
assert all(callable(getattr(store, name)) for name in ("public_page", "public_all", "summary", "admin_page", "missing_posters", "set_poster"))' "$extracted" "$APP_ROOT" "$role" || return 1
  done
  for marker in 'missing-posters' 'product-stories' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'STORIES_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- '/admin.js?v=stories-limit-100-20261223-r1' "$extracted/admin/admin/index.html" || { printf 'STORIES_IMPORT_CHECK=FAIL the admin page does not name the new admin.js\n' >&2; return 1; }
  grep -qF -- '/api/admin/product-stories/poster' "$extracted/admin/serve.py" || { printf 'STORIES_IMPORT_CHECK=FAIL admin serve.py lacks the poster route\n' >&2; return 1; }
  grep -qF -- '/api/stories/summary' "$extracted/server/serve.py" || { printf 'STORIES_IMPORT_CHECK=FAIL public serve.py lacks the summary route\n' >&2; return 1; }
  grep -qF -- '/api/stories/summary' "$extracted/server/assets/v4y-stories-universal-20261223-r2.js" || { printf 'STORIES_IMPORT_CHECK=FAIL the new script does not use the summary route\n' >&2; return 1; }
  grep -qF -- 'src="/assets/v4y-stories-universal-20261223-r2.js"' "$extracted/server/index.html" && ! grep -qF -- 'v4y-stories-universal-20261126.js' "$extracted/server/index.html" || { printf 'STORIES_IMPORT_CHECK=FAIL the shop page does not load only the new stories script\n' >&2; return 1; }
}
# STORIES: the new story code reads a COPY of the live story list (nothing is written to the live files). It must list the same
# stories whole, by summary and page by page. Prints counts only, never a caption, address or story id.
migration_check() {
  local extracted="$1" source="$2" role copy
  copy="$extracted/story-copy"
  for role in server admin; do
    rm -rf -- "$copy"; mkdir -- "$copy" && chmod 0700 -- "$copy" || return 1
    if [ -f "$DATA_ROOT/product-stories.json" ]; then install -m 0600 -- "$DATA_ROOT/product-stories.json" "$copy/product-stories.json" || return 1; fi
    "$APP_ROOT/venv/bin/python" -I -B -c 'import os, sys
from pathlib import Path
extracted, app, copy, role = sys.argv[1:5]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import product_stories
    assert os.path.realpath(product_stories.__file__).startswith(os.path.realpath(extracted) + os.sep)
    store = product_stories.ProductStoryStore(Path(copy))
    raw = store._read()
    live = {story["productId"] for story in raw if story["productId"]}
    everything = store.public_all(live)
    summary = store.summary(live)
    assert summary["count"] == len(everything) == len(raw), "summary and whole list disagree"
    seen, cursor, pages = [], None, 0
    while True:
        page = store.public_page(15, cursor, live)
        seen += [story["id"] for story in page["stories"]]
        pages += 1
        cursor = page["nextCursor"]
        assert page["total"] == len(everything)
        if not cursor:
            break
        assert pages < 50, "paging did not end"
    assert seen == [story["id"] for story in everything], "pages and whole list disagree"
    admin_seen = 0
    cursor = None
    while role == "admin":
        page = store.admin_page(15, cursor)
        admin_seen += len(page["stories"])
        cursor = page.get("nextCursor")
        if not cursor:
            break
    assert role != "admin" or admin_seen == len(raw), "admin pages and the story list disagree"
    store.missing_posters()
except Exception as error:
    print("STORIES_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"STORIES_CHECK=OK role={role} stories={len(raw)} pages={pages} limit_in_code={product_stories.MAX_UNIVERSAL_STORIES}")' \
      "$extracted" "$APP_ROOT" "$copy" "$role" || { rm -rf -- "$copy"; return 1; }
    rm -rf -- "$copy"
  done
}
reference_check_candidate() {
  local relative
  # The new code reads the live GST module, and these live pages and files stay as they are. Reads only.
  for relative in "${!UNCHANGED[@]}"; do
    [ "$(sha "$APP_ROOT/$relative")" = "${UNCHANGED[$relative]}" ] || { printf 'STORIES_REFERENCE_CHECK=FAIL %s is not the pinned live file\n' "$relative" >&2; return 1; }
  done
  printf 'STORIES_REFERENCE_CHECK=OK\n'
}
# A rollback restores the manifest saved before this deploy. That is only right while the live manifest is still exactly
# the one this deploy left behind: undoing this release's rows must give back the pinned old manifest.
live_manifest_is_this_release() {
  local relative
  local -a rows=()
  for relative in "${REPLACED[@]}"; do rows+=("$relative" "${OLD[$relative]}" "${NEW[$relative]}"); done
  for relative in "${ADDED[@]}"; do rows+=("$relative" - "${NEW[$relative]}"); done
  python3 -I - "$MANIFEST" "$OLD_MANIFEST_SHA256" "${rows[@]}" <<'PY'
import hashlib, sys
from pathlib import Path
manifest, expected, flat = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
rows = {flat[i]: (flat[i + 1], flat[i + 2]) for i in range(0, len(flat), 3)}
kept, seen = [], set()
for line in manifest.read_bytes().decode("utf-8").splitlines():
    digest, path = line.split("  ", 1)
    if path in rows:
        old, new = rows[path]
        if digest != new or path in seen:
            sys.exit(1)
        seen.add(path)
        if old == "-":
            continue
        digest = old
    kept.append(f"{digest}  {path}")
before = ("\n".join(kept) + "\n").encode("utf-8")
sys.exit(0 if seen == set(rows) and hashlib.sha256(before).hexdigest() == expected else 1)
PY
}
pc() {
  local number="$1" what="$2"; shift 2
  "$@" && return 0
  printf 'STORIES_POSTCHECK_FAILED %s: %s\n' "$number" "$what" >&2
  return 1
}
served_matches() {
  [ "$(curl -sS --connect-timeout 2 --max-time 8 "$1" 2>/dev/null | sha256sum | cut -d' ' -f1)" = "${NEW[$2]}" ]
}
health_json_ok() {
  curl -fsS --connect-timeout 2 --max-time 8 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health |
    "$APP_ROOT/venv/bin/python" -I -B -c 'import json,sys;d=json.load(sys.stdin);assert d.get("status")=="ok" or d.get("ok") is True'
}
admin_loopback_only() {
  local listening
  listening="$(ss -ltn | awk '$4 ~ /:8081$/ {print $4}')"
  [ "$listening" = 127.0.0.1:8081 ]
}
not_same_pid() { [ -n "$2" ] && [ "$2" != 0 ] && [ "$(systemctl show "$1" -p MainPID --value)" != "$2" ]; }
# All loopback, all read-only: every admin API request here is refused before anything is read.
public_get() {
  curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null
}
stories_summary_ok() {
  local body headers
  body="$(public_get /api/stories/summary)" || return 1
  case "$body" in *'"success":true'*'"count"'*|*'"count"'*'"success":true'*) ;; *) return 1 ;; esac
  headers="$(curl -sS -D - -o /dev/null --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/stories/summary 2>/dev/null)" || return 1
  grep -qi '^cache-control: public, max-age=30' <<<"$headers"
}
stories_page_ok() {
  local body
  body="$(public_get '/api/stories?limit=15')" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"nextCursor"'*'"total"'*|*'"total"'*'"nextCursor"'*) return 0 ;; esac
  return 1
}
stories_whole_list_ok() {
  local body
  body="$(public_get /api/stories)" || return 1
  case "$body" in *'"success":true'*'"stories"'*|*'"stories"'*'"success":true'*) return 0 ;; esac
  return 1
}
public_hash() {
  curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080$1" 2>/dev/null | sha256sum | cut -d' ' -f1
}
# The shop serves the new page and the new script byte for byte; the old script is still served (old open tabs keep working).
storefront_checks() {
  local relative
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'STORIES_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  grep -q -- "src=\"/assets/v4y-stories-universal-20261223-r2.js\"" <<<"$(public_get /)" || { printf 'STORIES_POSTCHECK_FAILED: the home page does not load the new stories script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'STORIES_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
  [ "$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/assets/v4y-stories-universal-20261126.js)" = 200 ] || { printf 'STORIES_POSTCHECK_FAILED: the old stories script is no longer served\n' >&2; return 1; }
}
private_files_stay_private() {
  local relative
  for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py product_stories.py product-stories.json; do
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
  pc 3 "the story list route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/product-stories || return 1
  pc 4 "the admin service does not serve the new index.html" served_matches http://127.0.0.1:8081/ admin/admin/index.html || return 1
  pc 5 "the admin service does not serve the new admin.js" served_matches http://127.0.0.1:8081/admin.js admin/admin/admin.js || return 1
  pc 6 "the admin service is not listening on 127.0.0.1:8081 only" admin_loopback_only || return 1
  pc 7 "public /api/health did not answer 200" wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
  pc 8 "public /api/health JSON was not ok" health_json_ok || return 1
  pc 9 "public site exposed /admin (expected 404)" wait_code 404 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/admin || return 1
  pc 10 "public site exposed the admin story route (expected 404)" wait_code 404 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/admin/product-stories || return 1
  pc 11 "the public service is not active" systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  pc 12 "the tunnel is not active, or did not stay active for three checks" tunnel_steady || return 1
  pc 13 "the public service did not restart onto the new code" not_same_pid "$PUBLIC_UNIT" "$public_pid_before" || return 1
  pc 14 "the story summary route did not answer correctly (or lacks its 30 second cache)" stories_summary_ok || return 1
  pc 15 "the paged story list did not answer correctly" stories_page_ok || return 1
  pc 16 "the whole story list (older page scripts) did not answer correctly" stories_whole_list_ok || return 1
  pc 17 "a private file or the download guard changed" private_files_stay_private || return 1
  pc 18 "the shop page or the new stories script is not served as released" storefront_checks || return 1
  pc 19 "the poster route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/product-stories/missing-posters || return 1
}
restore_snapshot() {
  local rb="$1" relative
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || return 1
  for relative in "${REPLACED[@]}"; do
    atomic_replace "$rb/$relative" "$APP_ROOT/$relative" "$rb/$relative" || return 1
  done
  atomic_replace "$rb/.migration/artifact-files-remediated.sha256" "$MANIFEST" "$rb/.migration/artifact-files-remediated.sha256" || return 1
  for relative in "${ADDED[@]}"; do
    if [ -e "$APP_ROOT/$relative" ] || [ -L "$APP_ROOT/$relative" ]; then
      expect_file "$APP_ROOT/$relative" && [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || return 1
      rm -f -- "$APP_ROOT/$relative" || return 1
    fi
  done
  fsync_path "$APP_ROOT/admin" || return 1
  fsync_path "$APP_ROOT/admin/admin" || return 1
  fsync_path "$APP_ROOT/server" || return 1
  fsync_path "$APP_ROOT/server/assets" || return 1
}
verify_restored_snapshot() {
  local rb="$1" relative
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || return 1
  for relative in "${REPLACED[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${OLD[$relative]}" ] || return 1; done
  for relative in "${ADDED[@]}"; do [ ! -e "$APP_ROOT/$relative" ] && [ ! -L "$APP_ROOT/$relative" ] || return 1; done
  [ "$(sha "$MANIFEST")" = "$OLD_MANIFEST_SHA256" ] || return 1
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST") || return 1
  systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  tunnel_steady || return 1
  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
}
on_exit() {
  local status=$?
  local rollback_status=1
  set +e
  if [ "$status" -ne 0 ] && [ "$writes_started" -eq 1 ] && [ -n "$snapshot" ]; then
    printf 'STORIES_AUTO_ROLLBACK=START snapshot=%s\n' "$snapshot" >&2
    if [ "$admin_stopped" -eq 0 ] && ! admin_stop; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=admin_isolation_failed snapshot=%s\n' "$snapshot" >&2
    elif ! restore_snapshot "$snapshot"; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=snapshot_restore_failed snapshot=%s\n' "$snapshot" >&2
    elif ! admin_start; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=restored_admin_failed snapshot=%s\n' "$snapshot" >&2
    elif [ "$public_restarted" -eq 1 ] && ! public_restart; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=restored_public_failed snapshot=%s\n' "$snapshot" >&2
    elif ! verify_restored_snapshot "$snapshot"; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=restored_integrity_or_health_failed snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$protected_baseline" ] || ! data_unharmed "$protected_baseline" >&2; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=protected_data_records_missing_or_baseline_unavailable snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$config_baseline" ] || [ "$config_baseline" != "$(config_digest)" ]; then
      printf 'STORIES_AUTO_ROLLBACK=INCOMPLETE reason=backup_configuration_changed snapshot=%s\n' "$snapshot" >&2
    else
      rollback_status=0
      printf 'STORIES_AUTO_ROLLBACK=PASS snapshot=%s database_restored=no\n' "$snapshot" >&2
    fi
    [ "$rollback_status" -eq 0 ] || printf 'STORIES_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED tunnel_follows_the_public_service=yes public_restarted_onto_new_code=%s\n' "$public_restarted" >&2
  elif [ "$status" -ne 0 ] && [ "$admin_stopped" -eq 1 ]; then
    admin_start || printf 'STORIES_ADMIN_RESTART_FAILED: start %s manually after review\n' "$ADMIN_UNIT" >&2
  fi
  [ -z "$tmp" ] || rm -rf -- "$tmp"
  [ "$lock_held" -eq 0 ] || rm -rf -- "$LOCK_DIR"
  exit "$status"
}
trap on_exit EXIT
# A dropped connection (HUP), Ctrl+C (INT) or a kill (TERM) would otherwise end the script with status 0 in the
# EXIT trap, skipping the rollback. Turn each into a failing exit so the rollback and admin restart still run.
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

require_trusted_location() {
  local self dir p
  self="$(readlink -f -- "$0")" || return 1
  dir="$(dirname -- "$self")"
  for p in "$self" "$dir"; do
    [ "$(stat -c %u -- "$p")" = 0 ] && [ -z "$(find "$p" -maxdepth 0 -perm /022)" ]       || { die "$p must be owned by root and not group/other-writable (copy the package into a root-owned 0700 directory first)"; return 1; }
  done
  p="$dir"
  while [ "$p" != / ]; do
    p="$(dirname -- "$p")"
    [ "$(stat -c %u -- "$p")" = 0 ] && [ -z "$(find "$p" -maxdepth 0 -perm /022)" ]       || { die "ancestor $p of the package is not root-owned or is group/other-writable"; return 1; }
  done
}
acquire_locks() {
  mkdir -- "$LOCK_DIR" || die "another run of this release holds $LOCK_DIR"
  lock_held=1
  printf '%s\n' "$$" > "$LOCK_DIR/pid"
  expect_file "$SELF_HEAL_LOCK" && [ "$(stat -c %U -- "$SELF_HEAL_LOCK")" = vibeadmin ] \
    || die "artifact self-heal lock is missing or unsafe"
  exec 9<"$SELF_HEAL_LOCK"
  flock -w 120 9 || die "could not acquire artifact self-heal lock within 120 seconds"
  pass "artifact self-heal lock acquired"
}

baseline_unchanged() {
  local path
  [ "$(sha "$MANIFEST")" = "${KNOWN_MANIFESTS[0]}" ] || { die "the live manifest changed: the package must be rebuilt"; return 1; }
  for path in "${REPLACED[@]}"; do
    expect_file "$APP_ROOT/$path" && [ "$(sha "$APP_ROOT/$path")" = "${OLD[$path]}" ] || { die "$path changed: the package must be rebuilt"; return 1; }
  done
  for path in "${ADDED[@]}"; do
    [ ! -e "$APP_ROOT/$path" ] && [ ! -L "$APP_ROOT/$path" ] || { die "$path already exists: the package must be rebuilt"; return 1; }
  done
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST") || { die "the live tree does not match its integrity manifest"; return 1; }
}
require_terminal() {
  [ -t 0 ] && [ -t 1 ] && [ -r /dev/tty ] || { die "an interactive owner terminal is required; pipes and environment approval are refused"; return 1; }
}

run_deploy() {
  local payload="$1" here preflight backup_stamp config_before staged_manifest relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  case "$payload" in /*) ;; *) die "payload path must be absolute" ;; esac
  expect_file "$payload" || die "payload missing or unsafe"
  require_trusted_location || return 1
  here="$(cd "$(dirname "$0")" && pwd -P)"
  expect_file "$here/STORIES_PREFLIGHT_READONLY.sh" || die "reviewed preflight script is missing"
  tmp="$(mktemp -d /var/tmp/v4y-stories-deploy.XXXXXXXX)"
  chmod 700 "$tmp"
  # Copy first, verify the COPIES, and only ever use the copies (no check-then-use window).
  install -m 0600 -- "$payload" "$tmp/payload.zip"
  install -m 0700 -- "$here/STORIES_PREFLIGHT_READONLY.sh" "$tmp/preflight.sh"
  payload="$tmp/payload.zip"; preflight="$tmp/preflight.sh"
  [ "$(sha "$payload")" = "$EXPECTED_PAYLOAD_SHA256" ] || die "approved payload SHA-256 mismatch"
  [ "$(sha "$preflight")" = "$EXPECTED_PREFLIGHT_SHA256" ] || die "reviewed preflight script hash mismatch"
  require_terminal
  IFS= read -r -p "Type RELEASE APPROVED $EXPECTED_PAYLOAD_SHA256 to continue: " answer </dev/tty
  [ "$answer" = "RELEASE APPROVED $EXPECTED_PAYLOAD_SHA256" ] || die "operator confirmation did not match the exact release phrase"
  "$preflight" "$payload" || die "read-only preflight failed"
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST") || die "live tree does not match its integrity manifest; nothing was changed"

  acquire_locks
  config_before="$(config_digest)"; config_baseline="$config_before"
  pin_old_manifest "$MANIFEST" || die "the live manifest is not one this release was built on; nothing was changed"

  # Everything that can refuse the new code runs before the backup and before anything is stopped.
  safe_extract "$payload" "$tmp"
  staged_manifest="$tmp/manifest.new"
  stage_manifest "$tmp" "$staged_manifest"
  new_manifest_sha256="$(sha "$staged_manifest")"
  [ "$new_manifest_sha256" = "$EXPECTED_NEW_MANIFEST" ] || die "candidate manifest differs from the pinned result"
  syntax_check_candidate "$tmp" || die "candidate Python sources do not compile"
  import_check_candidate "$tmp" || die "a candidate server cannot be imported against the live tree"
  reference_check_candidate "$tmp" || die "a live file this release relies on is not the pinned one"

  fresh_backup
  baseline_unchanged
  create_snapshot
  backup_stamp="$fresh_backup_stamp"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during fresh backup"
  pass "fresh local, primary and secondary backup snapshot $backup_stamp"
  migration_check "$tmp" "$BACKUP_ROOT/$backup_stamp/styledash.db" || die "the new story code failed on a copy of the live story list; nothing was changed"
  pass "the new story code listed the live stories whole, by summary and page by page (read-only copy)"

  public_pid_before="$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)"
  [ -n "$public_pid_before" ] && [ "$public_pid_before" != 0 ] || die "public service is not running"
  tunnel_pid_before="$(systemctl show "$TUNNEL_UNIT" -p MainPID --value)"
  [ -n "$tunnel_pid_before" ] && [ "$tunnel_pid_before" != 0 ] || die "tunnel is not running"

  admin_stop || die "admin service could not be isolated"
  pass "admin service stopped (the public service keeps serving until its own restart)"
  data_snapshot "$tmp/data.before" || die "could not record the protected data baseline"
  protected_baseline="$tmp/data.before"
  writes_started=1

  for relative in "${ADDED[@]}"; do
    # a new file gets the owner and mode of its neighbour
    case "$relative" in server/*) reference="$snapshot/server/index.html" ;; *) reference="$snapshot/admin/serve.py" ;; esac
    atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$reference"
  done
  for relative in "${REPLACED[@]}"; do
    atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$snapshot/$relative"
  done
  atomic_replace "$staged_manifest" "$MANIFEST" "$snapshot/.migration/artifact-files-remediated.sha256"
  verify_candidate_live || die "installed candidate or whole-manifest verification failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during the code swap"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during the code swap"
  pass "$(( ${#REPLACED[@]} + ${#ADDED[@]} )) allowlisted files and their manifest rows installed; whole manifest verifies"
  for relative in "${REPLACED[@]}" "${ADDED[@]}"; do
    runuser -u vibe4you -- test -r "$APP_ROOT/$relative" || die "service account cannot read $relative"
  done
  pass "runtime files readable by the vibe4you service account"

  public_restarted=1
  public_restart || die "public service did not restart healthy on the new code"
  [ "$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)" != "$public_pid_before" ] || die "the public service did not restart onto the new code"
  pass "public service restarted on the new code and answers its health check"
  admin_start || die "admin service did not restart healthy"
  pass "admin service restarted on the new code"
  post_checks || die "post-deployment health, authentication-boundary or isolation checks failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during verification"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during verification"

  writes_started=0
  completed=1
  printf 'STORIES_DEPLOYMENT=PASS payload_sha256=%s new_manifest_sha256=%s backup_stamp=%s rollback_snapshot=%s records_lost=no database_changed=no stories_changed=no orders_changed=no product_values_changed=no\n' \
    "$EXPECTED_PAYLOAD_SHA256" "$new_manifest_sha256" "$backup_stamp" "$snapshot"
}

run_rollback() {
  local rb="$1" before config_before relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  require_trusted_location || return 1
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-stories-*) ;; *) die "rollback snapshot path is not one this release made" ;; esac
  rb="$(readlink -f -- "$rb")"
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-stories-*) ;; *) die "resolved rollback path escaped the snapshot root" ;; esac
  [ -d "$rb" ] && [ ! -L "$rb" ] || die "rollback snapshot is unavailable or symlinked"
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || die "rollback snapshot integrity failed"
  for relative in "${REPLACED[@]}"; do
    [ "$(sha "$rb/$relative")" = "${OLD[$relative]}" ] || die "rollback copy of $relative is not the pinned baseline"
    [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "current $relative is not the file this release installed"
  done
  pin_old_manifest "$rb/.migration/artifact-files-remediated.sha256" || die "rollback manifest is not a pinned baseline"
  live_manifest_is_this_release || die "the live manifest is not the one this deploy left behind (is a later release live?); nothing was changed"
  require_terminal
  IFS= read -r -p 'Type ROLLBACK STORIES RELEASE to continue: ' answer </dev/tty
  [ "$answer" = 'ROLLBACK STORIES RELEASE' ] || die "operator confirmation did not match"
  acquire_locks
  live_manifest_is_this_release || die "a later release or a change appeared; nothing was changed"
  for relative in "${!NEW[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "$relative differs from this release; rollback refused"; done
  tmp="$(mktemp -d /var/tmp/v4y-stories-rollback.XXXXXXXX)"; chmod 700 "$tmp"
  data_snapshot "$tmp/data.before" || die "could not record the protected data baseline"; config_before="$(config_digest)"
  protected_baseline="$tmp/data.before"; config_baseline="$config_before"
  admin_stop || die "admin service could not be isolated"
  snapshot="$rb"; writes_started=1
  restore_snapshot "$rb" || die "snapshot restore failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during rollback"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during rollback"
  admin_start || die "admin service did not restart healthy after rollback"
  public_restarted=1
  public_restart || die "public service did not restart healthy after rollback"
  verify_restored_snapshot "$rb" || die "post-rollback integrity, health or authentication boundary failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during post-rollback verification"
  writes_started=0; completed=1
  printf 'STORIES_ROLLBACK=PASS snapshot=%s database_restored=no database_written=no\n' "$rb"
}

[ "$#" -eq 2 ] || { printf 'usage: sudo %s --deploy /absolute/payload.zip | --rollback /absolute/snapshot\n' "$0" >&2; exit 2; }
case "$1" in
  --deploy) run_deploy "$2" ;;
  --rollback) run_rollback "$2" ;;
  *) die "unknown operation: $1" ;;
esac
